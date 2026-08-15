from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import unicodedata
from typing import Any
from uuid import uuid4

from sqlmodel import select

from app.core.config import get_action_policy_profile
from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, utc_now
from app.db.session import create_session
from app.services.audit import mirror_existing_audit_event
from app.services.case_read import CaseReadNotFound, case_read_only_session
from app.services.cases import safe_case_dir


SCHEMA_VERSION = "traceusb.case_bootstrap.v1"
AUDIT_ACTION = "case.bootstrap.completed"

_READ_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_audit_log": False,
    "calls_llm": False,
    "executes_command": False,
    "creates_evidence": False,
    "creates_confirmed_fact": False,
}

_WRITE_SIDE_EFFECTS = {
    "writes_case_db": True,
    "writes_audit_log": True,
    "calls_llm": False,
    "executes_command": False,
    "creates_evidence": False,
    "creates_confirmed_fact": False,
}


class CaseBootstrapAuthorityError(RuntimeError):
    """Raised when the latest durable bootstrap Audit is malformed."""


def read_case_bootstrap(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    with case_read_only_session(runtime, case_id) as session:
        record = session.exec(
            select(AuditEventRecord)
            .where(
                AuditEventRecord.case_id == case_id,
                AuditEventRecord.action_type == AUDIT_ACTION,
            )
            .order_by(
                AuditEventRecord.created_at.desc(),
                AuditEventRecord.audit_id.desc(),
            )
            .limit(1)
        ).first()

    if record is None:
        return {
            "schema_version": SCHEMA_VERSION,
            "case_id": case_id,
            "status": "pending",
            "completed": False,
            "bootstrap": None,
            "side_effects": dict(_READ_SIDE_EFFECTS),
        }
    bootstrap = _bootstrap_from_audit(record)
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "status": "completed",
        "completed": True,
        "bootstrap": bootstrap,
        "side_effects": dict(_READ_SIDE_EFFECTS),
    }


def complete_case_bootstrap(
    runtime: RuntimePaths,
    case_id: str,
    *,
    operator_label: str,
    authorization_basis: str,
    authorized_target_scope: str,
    investigation_objective: str,
    authorization_confirmed: bool,
) -> dict[str, Any]:
    normalized = _normalize_request(
        operator_label=operator_label,
        authorization_basis=authorization_basis,
        authorized_target_scope=authorized_target_scope,
        investigation_objective=investigation_objective,
        authorization_confirmed=authorization_confirmed,
    )
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir() or not db_path.is_file():
        raise CaseReadNotFound(f"Case database not found: {case_id}")

    policy_profile = get_action_policy_profile(runtime.config_dir).value
    digest_payload = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "operator_label": normalized["operator_label"],
        "authorization_basis": normalized["authorization_basis"],
        "authorized_target_scope": normalized["authorized_target_scope"],
        "investigation_objective": normalized["investigation_objective"],
        "authorization_confirmed": True,
        "action_policy_profile": policy_profile,
    }
    payload_sha256 = hashlib.sha256(
        _canonical_json(digest_payload).encode("utf-8")
    ).hexdigest()

    replayed = False
    with create_session(db_path) as session:
        try:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            latest = session.exec(
                select(AuditEventRecord)
                .where(
                    AuditEventRecord.case_id == case_id,
                    AuditEventRecord.action_type == AUDIT_ACTION,
                )
                .order_by(
                    AuditEventRecord.created_at.desc(),
                    AuditEventRecord.audit_id.desc(),
                )
                .limit(1)
            ).first()
            if latest is not None and _audit_payload_sha256(latest) == payload_sha256:
                record = latest
                replayed = True
            else:
                now = utc_now()
                bootstrap_id = f"CBT-{uuid4().hex}"
                audit_id = f"AUD-{uuid4().hex}"
                details = {
                    **digest_payload,
                    "bootstrap_id": bootstrap_id,
                    "payload_sha256": payload_sha256,
                    "completed_at": _iso(now),
                    "workflow_state_only": True,
                    "confirmed_fact": False,
                    "side_effects": dict(_WRITE_SIDE_EFFECTS),
                }
                record = AuditEventRecord(
                    audit_id=audit_id,
                    case_id=case_id,
                    action_type=AUDIT_ACTION,
                    target=case_id,
                    details_json=_canonical_json(details),
                    created_at=now,
                )
                session.add(record)
            session.commit()
            session.refresh(record)
            record_snapshot = {
                "audit_id": record.audit_id,
                "case_id": record.case_id,
                "action_type": record.action_type,
                "target": record.target,
                "details_json": record.details_json,
                "created_at": record.created_at,
            }
        except Exception:
            session.rollback()
            raise

    # DB is the durable authority.  An exact retry finds the same latest digest
    # and reaches this mirror repair path without inserting a duplicate Audit.
    mirror_existing_audit_event(case_dir, record_snapshot["audit_id"])
    bootstrap = _bootstrap_from_audit(AuditEventRecord(**record_snapshot))
    bootstrap["replayed"] = replayed
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "status": "completed",
        "completed": True,
        "bootstrap": bootstrap,
        "side_effects": dict(_WRITE_SIDE_EFFECTS),
    }


def _normalize_request(
    *,
    operator_label: object,
    authorization_basis: object,
    authorized_target_scope: object,
    investigation_objective: object,
    authorization_confirmed: object,
) -> dict[str, Any]:
    if authorization_confirmed is not True:
        raise ValueError("authorization_confirmed must be true.")
    return {
        "operator_label": _normalize_text(
            operator_label,
            field_name="operator_label",
            maximum=120,
            multiline=False,
        ),
        "authorization_basis": _normalize_text(
            authorization_basis,
            field_name="authorization_basis",
            maximum=1000,
            multiline=True,
        ),
        "authorized_target_scope": _normalize_text(
            authorized_target_scope,
            field_name="authorized_target_scope",
            maximum=4000,
            multiline=True,
        ),
        "investigation_objective": _normalize_text(
            investigation_objective,
            field_name="investigation_objective",
            maximum=4000,
            multiline=True,
        ),
        "authorization_confirmed": True,
    }


def _normalize_text(
    value: object,
    *,
    field_name: str,
    maximum: int,
    multiline: bool,
) -> str:
    if type(value) is not str:
        raise ValueError(f"{field_name} must be a string.")
    candidate = value.replace("\r\n", "\n").replace("\r", "\n") if multiline else value
    normalized = unicodedata.normalize("NFC", candidate).strip()
    if not 1 <= len(normalized) <= maximum:
        raise ValueError(f"{field_name} must contain 1-{maximum} characters.")
    for character in normalized:
        category = unicodedata.category(character)
        if multiline and character in {"\n", "\t"}:
            continue
        if category in {"Cc", "Cf", "Cs"}:
            raise ValueError(f"{field_name} contains a forbidden control character.")
    return normalized


def _bootstrap_from_audit(record: AuditEventRecord) -> dict[str, Any]:
    try:
        details = json.loads(record.details_json)
        if not isinstance(details, dict):
            raise TypeError
        required_strings = (
            "bootstrap_id",
            "operator_label",
            "authorization_basis",
            "authorized_target_scope",
            "investigation_objective",
            "action_policy_profile",
            "payload_sha256",
            "completed_at",
        )
        if any(
            type(details.get(key)) is not str or not details[key]
            for key in required_strings
        ):
            raise ValueError
        if details.get("schema_version") != SCHEMA_VERSION:
            raise ValueError
        if details.get("case_id") != record.case_id:
            raise ValueError
        if details.get("authorization_confirmed") is not True:
            raise ValueError
        if details.get("workflow_state_only") is not True:
            raise ValueError
        if details.get("confirmed_fact") is not False:
            raise ValueError
        expected_digest = hashlib.sha256(
            _canonical_json(
                {
                    "schema_version": SCHEMA_VERSION,
                    "case_id": record.case_id,
                    "operator_label": details["operator_label"],
                    "authorization_basis": details["authorization_basis"],
                    "authorized_target_scope": details["authorized_target_scope"],
                    "investigation_objective": details["investigation_objective"],
                    "authorization_confirmed": True,
                    "action_policy_profile": details["action_policy_profile"],
                }
            ).encode("utf-8")
        ).hexdigest()
        if details["payload_sha256"] != expected_digest:
            raise ValueError
    except (AttributeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise CaseBootstrapAuthorityError(
            "The latest Case bootstrap authority is invalid."
        ) from exc

    return {
        "bootstrap_id": details["bootstrap_id"],
        "operator_label": details["operator_label"],
        "authorization_basis": details["authorization_basis"],
        "authorized_target_scope": details["authorized_target_scope"],
        "investigation_objective": details["investigation_objective"],
        "authorization_confirmed": True,
        "action_policy_profile": details["action_policy_profile"],
        "payload_sha256": details["payload_sha256"],
        "completed_at": details["completed_at"],
        "workflow_state_only": True,
        "confirmed_fact": False,
        "audit": {
            "audit_id": record.audit_id,
            "action_type": AUDIT_ACTION,
        },
        "replayed": False,
    }


def _audit_payload_sha256(record: AuditEventRecord) -> str:
    try:
        details = json.loads(record.details_json)
    except (TypeError, json.JSONDecodeError):
        return ""
    if not isinstance(details, dict):
        return ""
    value = details.get("payload_sha256")
    return value if type(value) is str else ""


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


__all__ = [
    "AUDIT_ACTION",
    "CaseBootstrapAuthorityError",
    "SCHEMA_VERSION",
    "complete_case_bootstrap",
    "read_case_bootstrap",
]
