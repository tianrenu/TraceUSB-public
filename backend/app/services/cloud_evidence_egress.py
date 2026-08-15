from __future__ import annotations

from dataclasses import dataclass
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from typing import Any, Literal
from uuid import uuid4

from sqlmodel import Session, select

from app.application.agent_runtime import contains_runtime_secret_value
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.db.migrations.runner import ensure_case_schema
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    CloudEvidenceAuthorizationRecord,
    CloudEvidenceTransferRecord,
    EvidenceRecord,
    InvestigationRunRecord,
    utc_now,
)
from app.db.session import create_sqlite_engine
from app.domain.codex_responses import (
    CodexFunctionCall,
    CodexFunctionCallOutput,
    CodexResponsesRequest,
)
from app.services.audit import mirror_existing_audit_event
from app.services.cases import safe_case_dir, validate_case_id
from app.services.evidence_gate import open_verified_text_evidence


CLOUD_EVIDENCE_POLICY_VERSION = "traceusb.cloud_evidence_egress.v1"
CLOUD_EVIDENCE_TOOL_NAME = "evidence_excerpt_share"
MAX_AUTHORIZATION_EVIDENCE_IDS = 100
MAX_EXCERPT_BYTES = 3_072
MAX_TOTAL_BYTES = 65_536
MAX_AUTHORIZATION_TTL = timedelta(hours=24)
MAX_TEXT_CHARS = 2_000
DATA_CATEGORIES = frozenset(
    {
        "security_log",
        "network_capture_text",
        "host_triage_text",
        "event_record_text",
        "configuration_text",
        "customer_note",
        "other_text",
    }
)
_BINARY_SOURCE_TYPES = frozenset(
    {
        "archive",
        "disk_image",
        "executable",
        "memory_image",
        "office_document",
        "packet_capture",
        "pcap",
        "pcapng",
        "windows_event_log",
        "windows_evtx",
    }
)


class CloudEvidenceEgressError(RuntimeError):
    code = "cloud_evidence_egress_failed"


class CloudEvidenceScopeInvalid(CloudEvidenceEgressError):
    code = "cloud_evidence_scope_invalid"


class CloudEvidenceAuthorizationUnavailable(CloudEvidenceEgressError):
    code = "cloud_evidence_authorization_unavailable"


class CloudEvidenceTransferConflict(CloudEvidenceEgressError):
    code = "cloud_evidence_transfer_conflict"


class CloudEvidenceOutcomeUnknown(CloudEvidenceEgressError):
    code = "cloud_evidence_outcome_unknown"


@dataclass(frozen=True, slots=True)
class CloudEvidenceEgressLease:
    transfer_id: str
    inject_raw: bool
    provider_content: str
    evidence_id: str
    data_category: str
    byte_start: int
    byte_length: int
    excerpt_sha256: str


@dataclass(frozen=True, slots=True)
class CloudEvidenceGatewayRewrite:
    payload: dict[str, Any]
    newly_sending_transfer_ids: tuple[str, ...]


class CloudEvidenceEgressService:
    def __init__(self, runtime: RuntimePaths):
        self.runtime = runtime

    def create_authorization(
        self,
        *,
        case_id: str,
        authorization_source: str,
        authorization_source_ref: str,
        operator_label: str,
        allowed_data_categories: list[str],
        allowed_evidence_ids: list[str],
        expires_at: datetime,
        max_excerpt_bytes: int = MAX_EXCERPT_BYTES,
        max_total_bytes: int = MAX_TOTAL_BYTES,
    ) -> dict[str, Any]:
        validate_case_id(case_id)
        case_dir, db_path = self._case_database(case_id)
        now = utc_now()
        source = _bounded_text(authorization_source, "authorization_source")
        source_ref = _bounded_text(
            authorization_source_ref,
            "authorization_source_ref",
        )
        label = _bounded_text(operator_label, "operator_label")
        categories = _canonical_categories(allowed_data_categories)
        evidence_ids = _canonical_ids(allowed_evidence_ids)
        expires = _aware_utc(expires_at)
        if expires <= now or expires - now > MAX_AUTHORIZATION_TTL:
            raise CloudEvidenceScopeInvalid(
                "Cloud Evidence authorization expiry must be within 24 hours."
            )
        if (
            type(max_excerpt_bytes) is not int
            or not 1 <= max_excerpt_bytes <= MAX_EXCERPT_BYTES
            or type(max_total_bytes) is not int
            or not max_excerpt_bytes <= max_total_bytes <= MAX_TOTAL_BYTES
        ):
            raise CloudEvidenceScopeInvalid("Cloud Evidence byte bounds are invalid.")
        self._reject_secrets(
            {
                "authorization_source": source,
                "authorization_source_ref": source_ref,
                "operator_label": label,
            }
        )

        authorization_id = f"CEA-{uuid4().hex}"
        audit_id = _audit_id("authorization-created", authorization_id)
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                existing = session.exec(
                    select(EvidenceRecord).where(
                        EvidenceRecord.case_id == case_id,
                        EvidenceRecord.evidence_id.in_(evidence_ids),
                    )
                ).all()
                by_id = {item.evidence_id: item for item in existing}
                if set(by_id) != set(evidence_ids):
                    raise CloudEvidenceScopeInvalid(
                        "Authorization Evidence scope is not entirely current-Case."
                    )
                for evidence_id in evidence_ids:
                    allowed = _allowed_categories_for_source(by_id[evidence_id].source_type)
                    if not set(categories).intersection(allowed):
                        raise CloudEvidenceScopeInvalid(
                            "Authorization category is incompatible with Evidence source type."
                        )
                record = CloudEvidenceAuthorizationRecord(
                    authorization_id=authorization_id,
                    case_id=case_id,
                    policy_version=CLOUD_EVIDENCE_POLICY_VERSION,
                    status="active",
                    authorization_source=source,
                    authorization_source_ref=source_ref,
                    operator_label=label,
                    allowed_data_categories_json=_canonical_json(categories),
                    allowed_evidence_ids_json=_canonical_json(evidence_ids),
                    max_excerpt_bytes=max_excerpt_bytes,
                    max_total_bytes=max_total_bytes,
                    bytes_committed=0,
                    create_audit_id=audit_id,
                    valid_from=now,
                    expires_at=expires,
                    created_at=now,
                    updated_at=now,
                )
                session.add(record)
                session.add(
                    _audit_record(
                        audit_id,
                        case_id,
                        "cloud.evidence.authorization_created",
                        authorization_id,
                        _authorization_audit_details(record),
                    )
                )
                session.commit()
        finally:
            engine.dispose()
        mirror_existing_audit_event(case_dir, audit_id)
        return self.get_authorization(case_id, authorization_id)

    def revoke_authorization(
        self,
        *,
        case_id: str,
        authorization_id: str,
        operator_label: str,
        reason: str,
    ) -> dict[str, Any]:
        validate_case_id(case_id)
        case_dir, db_path = self._case_database(case_id)
        label = _bounded_text(operator_label, "operator_label")
        bounded_reason = _bounded_text(reason, "reason")
        self._reject_secrets({"operator_label": label, "reason": bounded_reason})
        audit_id = _audit_id("authorization-revoked", authorization_id)
        now = utc_now()
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                record = session.get(
                    CloudEvidenceAuthorizationRecord,
                    authorization_id,
                )
                if record is None or record.case_id != case_id:
                    raise CloudEvidenceAuthorizationUnavailable(
                        "Cloud Evidence authorization was not found."
                    )
                if record.status == "revoked":
                    session.rollback()
                    return _authorization_payload(record)
                if record.status != "active":
                    raise CloudEvidenceAuthorizationUnavailable(
                        "Cloud Evidence authorization is not active."
                    )
                record.status = "revoked"
                record.revoked_at = now
                record.updated_at = now
                record.revoke_audit_id = audit_id
                session.add(record)
                details = _authorization_audit_details(record)
                details.update(
                    {
                        "operator_label": label,
                        "reason": bounded_reason,
                        "self_declared_operator": True,
                    }
                )
                session.add(
                    _audit_record(
                        audit_id,
                        case_id,
                        "cloud.evidence.authorization_revoked",
                        authorization_id,
                        details,
                    )
                )
                session.commit()
        finally:
            engine.dispose()
        mirror_existing_audit_event(case_dir, audit_id)
        return self.get_authorization(case_id, authorization_id)

    def list_authorizations(self, case_id: str) -> list[dict[str, Any]]:
        validate_case_id(case_id)
        _case_dir, db_path = self._case_database(case_id)
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                rows = session.exec(
                    select(CloudEvidenceAuthorizationRecord)
                    .where(CloudEvidenceAuthorizationRecord.case_id == case_id)
                    .order_by(CloudEvidenceAuthorizationRecord.created_at)
                ).all()
                return [_authorization_payload(item) for item in rows]
        finally:
            engine.dispose()

    def get_authorization(
        self,
        case_id: str,
        authorization_id: str,
    ) -> dict[str, Any]:
        validate_case_id(case_id)
        _case_dir, db_path = self._case_database(case_id)
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                record = session.get(
                    CloudEvidenceAuthorizationRecord,
                    authorization_id,
                )
                if record is None or record.case_id != case_id:
                    raise CloudEvidenceAuthorizationUnavailable(
                        "Cloud Evidence authorization was not found."
                    )
                return _authorization_payload(record)
        finally:
            engine.dispose()

    def prepare_transfer(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        authorization_id: str,
        evidence_id: str,
        data_category: str,
        byte_start: int,
        byte_length: int,
        purpose: str,
    ) -> dict[str, Any]:
        validate_case_id(case_id)
        case_dir, db_path = self._case_database(case_id)
        category = _category(data_category)
        bounded_purpose = _bounded_text(purpose, "purpose")
        if (
            type(byte_start) is not int
            or byte_start < 0
            or type(byte_length) is not int
            or not 1 <= byte_length <= MAX_EXCERPT_BYTES
        ):
            raise CloudEvidenceScopeInvalid("Evidence excerpt byte range is invalid.")
        self._reject_secrets({"purpose": bounded_purpose})

        with open_verified_text_evidence(
            self.runtime,
            case_id,
            evidence_id,
        ) as (evidence, stream):
            if category not in _allowed_categories_for_source(evidence.source_type):
                raise CloudEvidenceScopeInvalid(
                    "Evidence source type is incompatible with the requested category."
                )
            if byte_start + byte_length > evidence.size:
                raise CloudEvidenceScopeInvalid(
                    "Evidence excerpt range exceeds the current Evidence."
                )
            stream.seek(byte_start)
            excerpt = stream.read(byte_length)
            if len(excerpt) != byte_length:
                raise CloudEvidenceScopeInvalid("Evidence excerpt could not be read exactly.")
            _decode_excerpt(excerpt)
            excerpt_sha256 = sha256(excerpt).hexdigest()
            evidence_sha256 = evidence.sha256

        transfer_id = _transfer_id(case_id, tool_call_id)
        audit_id = _audit_id("transfer-prepared", transfer_id)
        now = utc_now()
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                existing = session.get(CloudEvidenceTransferRecord, transfer_id)
                if existing is not None:
                    if not _transfer_matches(
                        existing,
                        case_id=case_id,
                        run_id=run_id,
                        tool_call_id=tool_call_id,
                        authorization_id=authorization_id,
                        evidence_id=evidence_id,
                        evidence_sha256=evidence_sha256,
                        data_category=category,
                        byte_start=byte_start,
                        byte_length=byte_length,
                        excerpt_sha256=excerpt_sha256,
                        purpose=bounded_purpose,
                    ):
                        raise CloudEvidenceTransferConflict(
                            "Cloud Evidence ToolCall replay does not match its transfer."
                        )
                    session.rollback()
                    return _transfer_payload(existing)
                run = session.get(InvestigationRunRecord, run_id)
                call = session.get(AgentToolCallRecord, tool_call_id)
                if (
                    run is None
                    or run.case_id != case_id
                    or call is None
                    or call.case_id != case_id
                    or call.run_id != run_id
                    or call.tool_name != CLOUD_EVIDENCE_TOOL_NAME
                ):
                    raise CloudEvidenceScopeInvalid(
                        "Transfer is not bound to the current durable Runtime ToolCall."
                    )
                authorization = self._active_authorization(
                    session,
                    case_id,
                    authorization_id,
                    now,
                )
                allowed_evidence = _json_string_list(
                    authorization.allowed_evidence_ids_json
                )
                allowed_categories = _json_string_list(
                    authorization.allowed_data_categories_json
                )
                if (
                    evidence_id not in allowed_evidence
                    or category not in allowed_categories
                    or byte_length > authorization.max_excerpt_bytes
                ):
                    raise CloudEvidenceScopeInvalid(
                        "Transfer is outside the active authorization scope."
                    )
                record = CloudEvidenceTransferRecord(
                    transfer_id=transfer_id,
                    case_id=case_id,
                    authorization_id=authorization_id,
                    run_id=run_id,
                    tool_call_id=tool_call_id,
                    evidence_id=evidence_id,
                    evidence_sha256=evidence_sha256,
                    data_category=category,
                    byte_start=byte_start,
                    byte_length=byte_length,
                    excerpt_sha256=excerpt_sha256,
                    purpose=bounded_purpose,
                    status="prepared",
                    committed_bytes=0,
                    prepare_audit_id=audit_id,
                    created_at=now,
                )
                session.add(record)
                session.add(
                    _audit_record(
                        audit_id,
                        case_id,
                        "cloud.evidence.transfer_prepared",
                        transfer_id,
                        _transfer_audit_details(record),
                    )
                )
                session.commit()
        finally:
            engine.dispose()
        mirror_existing_audit_event(case_dir, audit_id)
        return self.get_transfer(case_id, transfer_id)

    def begin_transfer(
        self,
        *,
        case_id: str,
        run_id: str,
        transfer_id: str,
    ) -> CloudEvidenceEgressLease:
        validate_case_id(case_id)
        case_dir, db_path = self._case_database(case_id)
        record = self._load_transfer(case_id, transfer_id)
        if record.run_id != run_id:
            raise CloudEvidenceTransferConflict(
                "Cloud Evidence transfer is not bound to this Run."
            )
        if record.status != "prepared":
            return _replay_lease(record)

        with open_verified_text_evidence(
            self.runtime,
            case_id,
            record.evidence_id,
        ) as (evidence, stream):
            if evidence.sha256.lower() != record.evidence_sha256.lower():
                raise CloudEvidenceTransferConflict(
                    "Cloud Evidence changed after transfer preparation."
                )
            stream.seek(record.byte_start)
            excerpt = stream.read(record.byte_length)
            if (
                len(excerpt) != record.byte_length
                or sha256(excerpt).hexdigest().lower()
                != record.excerpt_sha256.lower()
            ):
                raise CloudEvidenceTransferConflict(
                    "Cloud Evidence excerpt changed after transfer preparation."
                )
            excerpt_text = _decode_excerpt(excerpt)
            self._reject_secrets({"excerpt": excerpt_text})

        audit_id = _audit_id("transfer-sending", transfer_id)
        now = utc_now()
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                current = session.get(CloudEvidenceTransferRecord, transfer_id)
                if (
                    current is None
                    or current.case_id != case_id
                    or current.run_id != run_id
                ):
                    raise CloudEvidenceTransferConflict(
                        "Cloud Evidence transfer authority is unavailable."
                    )
                if current.status != "prepared":
                    session.rollback()
                    return _replay_lease(current)
                authorization = self._active_authorization(
                    session,
                    case_id,
                    current.authorization_id,
                    now,
                )
                if (
                    current.evidence_id
                    not in _json_string_list(authorization.allowed_evidence_ids_json)
                    or current.data_category
                    not in _json_string_list(
                        authorization.allowed_data_categories_json
                    )
                    or current.byte_length > authorization.max_excerpt_bytes
                    or authorization.bytes_committed + current.byte_length
                    > authorization.max_total_bytes
                ):
                    raise CloudEvidenceScopeInvalid(
                        "Cloud Evidence transfer no longer fits authorization scope."
                    )
                authorization.bytes_committed += current.byte_length
                authorization.updated_at = now
                current.status = "sending"
                current.committed_bytes = current.byte_length
                current.sending_at = now
                current.send_audit_id = audit_id
                session.add(authorization)
                session.add(current)
                session.add(
                    _audit_record(
                        audit_id,
                        case_id,
                        "cloud.evidence.transfer_sending",
                        transfer_id,
                        _transfer_audit_details(current),
                    )
                )
                session.commit()
        finally:
            engine.dispose()
        try:
            mirror_existing_audit_event(case_dir, audit_id)
        except Exception as exc:
            self.mark_outcome_unknown(
                case_id=case_id,
                run_id=run_id,
                transfer_id=transfer_id,
                reason="audit_mirror_uncertain_before_provider_send",
            )
            raise CloudEvidenceOutcomeUnknown(
                "Cloud Evidence transfer audit became uncertain."
            ) from exc
        return CloudEvidenceEgressLease(
            transfer_id=transfer_id,
            inject_raw=True,
            provider_content=_provider_excerpt_envelope(record, excerpt_text),
            evidence_id=record.evidence_id,
            data_category=record.data_category,
            byte_start=record.byte_start,
            byte_length=record.byte_length,
            excerpt_sha256=record.excerpt_sha256,
        )

    def mark_provider_accepted(
        self,
        *,
        case_id: str,
        run_id: str,
        transfer_id: str,
    ) -> dict[str, Any]:
        return self._terminalize_transfer(
            case_id=case_id,
            run_id=run_id,
            transfer_id=transfer_id,
            status="sent",
            action_type="cloud.evidence.transfer_sent",
            reason="provider_stream_started",
        )

    def mark_outcome_unknown(
        self,
        *,
        case_id: str,
        run_id: str,
        transfer_id: str,
        reason: str,
    ) -> dict[str, Any]:
        return self._terminalize_transfer(
            case_id=case_id,
            run_id=run_id,
            transfer_id=transfer_id,
            status="outcome_unknown",
            action_type="cloud.evidence.transfer_outcome_unknown",
            reason=_bounded_text(reason, "reason"),
        )

    def get_transfer(self, case_id: str, transfer_id: str) -> dict[str, Any]:
        return _transfer_payload(self._load_transfer(case_id, transfer_id))

    def list_transfers(self, case_id: str) -> list[dict[str, Any]]:
        validate_case_id(case_id)
        _case_dir, db_path = self._case_database(case_id)
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                rows = session.exec(
                    select(CloudEvidenceTransferRecord)
                    .where(CloudEvidenceTransferRecord.case_id == case_id)
                    .order_by(CloudEvidenceTransferRecord.created_at)
                ).all()
                return [_transfer_payload(item) for item in rows]
        finally:
            engine.dispose()

    def _terminalize_transfer(
        self,
        *,
        case_id: str,
        run_id: str,
        transfer_id: str,
        status: Literal["sent", "outcome_unknown"],
        action_type: str,
        reason: str,
    ) -> dict[str, Any]:
        validate_case_id(case_id)
        case_dir, db_path = self._case_database(case_id)
        audit_id = _audit_id(f"transfer-{status}", transfer_id)
        now = utc_now()
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                record = session.get(CloudEvidenceTransferRecord, transfer_id)
                if (
                    record is None
                    or record.case_id != case_id
                    or record.run_id != run_id
                ):
                    raise CloudEvidenceTransferConflict(
                        "Cloud Evidence transfer authority is unavailable."
                    )
                if record.status == status:
                    session.rollback()
                    return _transfer_payload(record)
                if record.status != "sending":
                    raise CloudEvidenceTransferConflict(
                        "Cloud Evidence transfer is not in provider-send state."
                    )
                record.status = status
                record.sent_at = now
                session.add(record)
                details = _transfer_audit_details(record)
                details["reason"] = reason
                session.add(
                    _audit_record(
                        audit_id,
                        case_id,
                        action_type,
                        transfer_id,
                        details,
                    )
                )
                session.commit()
        finally:
            engine.dispose()
        mirror_existing_audit_event(case_dir, audit_id)
        return self.get_transfer(case_id, transfer_id)

    def _active_authorization(
        self,
        session: Session,
        case_id: str,
        authorization_id: str,
        now: datetime,
    ) -> CloudEvidenceAuthorizationRecord:
        record = session.get(CloudEvidenceAuthorizationRecord, authorization_id)
        if (
            record is None
            or record.case_id != case_id
            or record.policy_version != CLOUD_EVIDENCE_POLICY_VERSION
            or record.status != "active"
            or _aware_utc(record.valid_from) > now
            or _aware_utc(record.expires_at) <= now
        ):
            raise CloudEvidenceAuthorizationUnavailable(
                "Cloud Evidence authorization is unavailable."
            )
        return record

    def _load_transfer(
        self,
        case_id: str,
        transfer_id: str,
    ) -> CloudEvidenceTransferRecord:
        validate_case_id(case_id)
        _case_dir, db_path = self._case_database(case_id)
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                record = session.get(CloudEvidenceTransferRecord, transfer_id)
                if record is None or record.case_id != case_id:
                    raise CloudEvidenceTransferConflict(
                        "Cloud Evidence transfer was not found."
                    )
                return record
        finally:
            engine.dispose()

    def _case_database(self, case_id: str):
        case_dir = safe_case_dir(self.runtime, case_id)
        db_path = case_dir / "case.db"
        if not db_path.is_file():
            raise CloudEvidenceScopeInvalid("Case database was not found.")
        ensure_case_schema(self.runtime, case_id)
        return case_dir, db_path

    def _reject_secrets(self, value: Any) -> None:
        serialized = _canonical_json(value)
        if contains_runtime_secret_value(
            serialized,
            secret_values=get_minimax_api_key_values(self.runtime.config_dir),
        ):
            raise CloudEvidenceScopeInvalid(
                "Cloud Evidence authority metadata contains a protected secret."
            )


class CloudEvidenceGatewayEgress:
    """One-shot provider-payload substitution for managed Evidence excerpts."""

    def __init__(self, runtime: RuntimePaths, *, case_id: str, run_id: str):
        validate_case_id(case_id)
        self._case_id = case_id
        self._run_id = run_id
        self._service = CloudEvidenceEgressService(runtime)

    def prepare(
        self,
        request: CodexResponsesRequest,
        provider_payload: dict[str, Any],
    ) -> CloudEvidenceGatewayRewrite:
        share_calls: dict[str, bool] = {}
        outputs: dict[str, str] = {}
        for item in request.input:
            if isinstance(item, CodexFunctionCall):
                share_calls[item.call_id] = (
                    item.name == CLOUD_EVIDENCE_TOOL_NAME
                    and item.namespace in {None, "traceusb", "mcp__traceusb"}
                )
            elif isinstance(item, CodexFunctionCallOutput):
                outputs[item.call_id] = item.output

        replacements: dict[str, str] = {}
        newly_sending: list[str] = []
        for call_id, is_share in share_calls.items():
            if not is_share or call_id not in outputs:
                continue
            transfer_id = _prepared_transfer_id(outputs[call_id])
            if transfer_id is None:
                continue
            lease = self._service.begin_transfer(
                case_id=self._case_id,
                run_id=self._run_id,
                transfer_id=transfer_id,
            )
            replacements[call_id] = lease.provider_content
            if lease.inject_raw:
                newly_sending.append(transfer_id)

        rewritten = deepcopy(provider_payload)
        replaced: set[str] = set()
        for message in rewritten.get("messages", []):
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            blocks = content if isinstance(content, list) else [content]
            for block in blocks:
                if (
                    not isinstance(block, dict)
                    or block.get("type") != "tool_result"
                ):
                    continue
                call_id = block.get("tool_use_id")
                replacement = replacements.get(call_id)
                if replacement is None:
                    continue
                block["content"] = replacement
                replaced.add(call_id)
        if replaced != set(replacements):
            for transfer_id in newly_sending:
                self._service.mark_outcome_unknown(
                    case_id=self._case_id,
                    run_id=self._run_id,
                    transfer_id=transfer_id,
                    reason="provider_payload_substitution_failed",
                )
            raise CloudEvidenceTransferConflict(
                "Prepared Cloud Evidence output was not found in provider payload."
            )
        return CloudEvidenceGatewayRewrite(
            payload=rewritten,
            newly_sending_transfer_ids=tuple(newly_sending),
        )

    def mark_provider_accepted(self, transfer_ids: tuple[str, ...]) -> None:
        for transfer_id in transfer_ids:
            self._service.mark_provider_accepted(
                case_id=self._case_id,
                run_id=self._run_id,
                transfer_id=transfer_id,
            )

    def mark_outcome_unknown(
        self,
        transfer_ids: tuple[str, ...],
        *,
        reason: str,
    ) -> None:
        for transfer_id in transfer_ids:
            try:
                self._service.mark_outcome_unknown(
                    case_id=self._case_id,
                    run_id=self._run_id,
                    transfer_id=transfer_id,
                    reason=reason,
                )
            except CloudEvidenceTransferConflict:
                continue


def _allowed_categories_for_source(source_type: str) -> frozenset[str]:
    normalized = str(source_type or "").strip().lower()
    if not normalized or normalized in _BINARY_SOURCE_TYPES:
        return frozenset()
    if "customer" in normalized or normalized in {"note", "customer_note"}:
        return frozenset({"customer_note"})
    if "event" in normalized or "evtx" in normalized:
        return frozenset({"event_record_text"})
    if any(token in normalized for token in ("config", "policy", "setting")):
        return frozenset({"configuration_text"})
    if any(
        token in normalized
        for token in ("triage", "process", "service", "host", "endpoint")
    ):
        return frozenset({"host_triage_text"})
    if any(token in normalized for token in ("pcap_text", "packet_text", "flow_text")):
        return frozenset({"network_capture_text"})
    if any(
        token in normalized
        for token in ("log", "firewall", "proxy", "dns", "auth", "network", "nat")
    ):
        return frozenset({"security_log"})
    return frozenset({"other_text"})


def _canonical_categories(values: list[str]) -> list[str]:
    if not isinstance(values, list):
        raise CloudEvidenceScopeInvalid("Authorization categories must be a list.")
    normalized = sorted(set(values))
    if not normalized or len(normalized) > len(DATA_CATEGORIES):
        raise CloudEvidenceScopeInvalid("Authorization categories are empty or too broad.")
    if any(value not in DATA_CATEGORIES for value in normalized):
        raise CloudEvidenceScopeInvalid("Authorization category is unsupported.")
    return normalized


def _category(value: str) -> str:
    if value not in DATA_CATEGORIES:
        raise CloudEvidenceScopeInvalid("Cloud Evidence data category is unsupported.")
    return value


def _canonical_ids(values: list[str]) -> list[str]:
    if not isinstance(values, list):
        raise CloudEvidenceScopeInvalid("Authorization Evidence IDs must be a list.")
    normalized = sorted(set(values))
    if (
        not normalized
        or len(normalized) > MAX_AUTHORIZATION_EVIDENCE_IDS
        or len(normalized) != len(values)
        or any(
            not isinstance(value, str)
            or not value
            or len(value) > 256
            for value in normalized
        )
    ):
        raise CloudEvidenceScopeInvalid("Authorization Evidence scope is invalid.")
    return normalized


def _bounded_text(value: str, field: str) -> str:
    if not isinstance(value, str):
        raise CloudEvidenceScopeInvalid(f"{field} must be text.")
    normalized = value.strip()
    if not normalized or len(normalized) > MAX_TEXT_CHARS:
        raise CloudEvidenceScopeInvalid(f"{field} is empty or too long.")
    return normalized


def _aware_utc(value: datetime) -> datetime:
    if not isinstance(value, datetime):
        raise CloudEvidenceScopeInvalid("Cloud Evidence timestamp is invalid.")
    if value.tzinfo is None:
        raise CloudEvidenceScopeInvalid("Cloud Evidence timestamp must include timezone.")
    return value.astimezone(timezone.utc)


def _decode_excerpt(value: bytes) -> str:
    try:
        text = value.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise CloudEvidenceScopeInvalid(
            "Evidence excerpt must be complete UTF-8 text."
        ) from exc
    if "\x00" in text:
        raise CloudEvidenceScopeInvalid("Evidence excerpt contains binary NUL bytes.")
    return text


def _transfer_id(case_id: str, tool_call_id: str) -> str:
    digest = sha256(f"{case_id}\0{tool_call_id}".encode("utf-8")).hexdigest()
    return f"CET-{digest[:32]}"


def _audit_id(stage: str, authority_id: str) -> str:
    digest = sha256(f"{stage}\0{authority_id}".encode("utf-8")).hexdigest()
    return f"AUD-{digest[:32]}"


def _audit_record(
    audit_id: str,
    case_id: str,
    action_type: str,
    target: str,
    details: dict[str, Any],
) -> AuditEventRecord:
    return AuditEventRecord(
        audit_id=audit_id,
        case_id=case_id,
        action_type=action_type,
        target=target,
        details_json=_canonical_json(details),
        created_at=utc_now(),
    )


def _authorization_audit_details(
    record: CloudEvidenceAuthorizationRecord,
) -> dict[str, Any]:
    return {
        "case_id": record.case_id,
        "authorization_id": record.authorization_id,
        "policy_version": record.policy_version,
        "status": record.status,
        "authorization_source": record.authorization_source,
        "authorization_source_ref": record.authorization_source_ref,
        "operator_label": record.operator_label,
        "self_declared_operator": True,
        "allowed_data_categories": _json_string_list(
            record.allowed_data_categories_json
        ),
        "allowed_evidence_ids": _json_string_list(record.allowed_evidence_ids_json),
        "max_excerpt_bytes": record.max_excerpt_bytes,
        "max_total_bytes": record.max_total_bytes,
        "expires_at": _aware_utc(record.expires_at).isoformat(),
        "raw_excerpt_in_audit": False,
    }


def _transfer_audit_details(record: CloudEvidenceTransferRecord) -> dict[str, Any]:
    return {
        "case_id": record.case_id,
        "authorization_id": record.authorization_id,
        "transfer_id": record.transfer_id,
        "run_id": record.run_id,
        "tool_call_id": record.tool_call_id,
        "evidence_id": record.evidence_id,
        "evidence_sha256": record.evidence_sha256,
        "data_category": record.data_category,
        "byte_start": record.byte_start,
        "byte_length": record.byte_length,
        "excerpt_sha256": record.excerpt_sha256,
        "purpose_sha256": sha256(record.purpose.encode("utf-8")).hexdigest(),
        "status": record.status,
        "raw_excerpt_in_audit": False,
    }


def _authorization_payload(
    record: CloudEvidenceAuthorizationRecord,
) -> dict[str, Any]:
    return {
        **_authorization_audit_details(record),
        "bytes_committed": record.bytes_committed,
        "remaining_bytes": max(0, record.max_total_bytes - record.bytes_committed),
        "valid_from": _aware_utc(record.valid_from).isoformat(),
        "created_at": _aware_utc(record.created_at).isoformat(),
        "updated_at": _aware_utc(record.updated_at).isoformat(),
        "revoked_at": (
            _aware_utc(record.revoked_at).isoformat()
            if record.revoked_at is not None
            else None
        ),
        "create_audit_id": record.create_audit_id,
        "revoke_audit_id": record.revoke_audit_id,
        "authenticated_identity": False,
    }


def _transfer_payload(record: CloudEvidenceTransferRecord) -> dict[str, Any]:
    return {
        **_transfer_audit_details(record),
        "purpose": record.purpose,
        "committed_bytes": record.committed_bytes,
        "prepare_audit_id": record.prepare_audit_id,
        "send_audit_id": record.send_audit_id,
        "created_at": _aware_utc(record.created_at).isoformat(),
        "sending_at": (
            _aware_utc(record.sending_at).isoformat()
            if record.sending_at is not None
            else None
        ),
        "sent_at": (
            _aware_utc(record.sent_at).isoformat()
            if record.sent_at is not None
            else None
        ),
        "raw_excerpt_in_payload": False,
    }


def _replay_lease(record: CloudEvidenceTransferRecord) -> CloudEvidenceEgressLease:
    return CloudEvidenceEgressLease(
        transfer_id=record.transfer_id,
        inject_raw=False,
        provider_content=(
            "[TraceUSB managed Evidence excerpt was already processed; "
            f"transfer_id={record.transfer_id}; status={record.status}; "
            "raw bytes were not injected again.]"
        ),
        evidence_id=record.evidence_id,
        data_category=record.data_category,
        byte_start=record.byte_start,
        byte_length=record.byte_length,
        excerpt_sha256=record.excerpt_sha256,
    )


def _provider_excerpt_envelope(
    record: CloudEvidenceTransferRecord,
    excerpt_text: str,
) -> str:
    metadata = {
        "transfer_id": record.transfer_id,
        "evidence_id": record.evidence_id,
        "data_category": record.data_category,
        "byte_start": record.byte_start,
        "byte_length": record.byte_length,
        "excerpt_sha256": record.excerpt_sha256,
        "purpose": record.purpose,
    }
    return (
        "[TRACEUSB_AUTHORIZED_EVIDENCE_EXCERPT]\n"
        f"METADATA={_canonical_json(metadata)}\n"
        "RAW_UTF8_BEGIN\n"
        f"{excerpt_text}\n"
        "RAW_UTF8_END\n"
        "[/TRACEUSB_AUTHORIZED_EVIDENCE_EXCERPT]"
    )


def _transfer_matches(
    record: CloudEvidenceTransferRecord,
    **expected: Any,
) -> bool:
    return all(getattr(record, key) == value for key, value in expected.items())


def _json_string_list(value: str) -> list[str]:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise CloudEvidenceTransferConflict(
            "Cloud Evidence authority JSON is invalid."
        ) from exc
    if (
        not isinstance(parsed, list)
        or any(not isinstance(item, str) or not item for item in parsed)
        or len(parsed) != len(set(parsed))
    ):
        raise CloudEvidenceTransferConflict(
            "Cloud Evidence authority list is invalid."
        )
    return parsed


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _prepared_transfer_id(output: str) -> str | None:
    try:
        parsed = json.loads(output)
    except (TypeError, json.JSONDecodeError) as exc:
        raise CloudEvidenceTransferConflict(
            "Managed Evidence ToolOutcome JSON is invalid."
        ) from exc
    if not isinstance(parsed, dict):
        raise CloudEvidenceTransferConflict(
            "Managed Evidence ToolOutcome must be an object."
        )
    details = parsed.get("details")
    if (
        parsed.get("tool_name") != CLOUD_EVIDENCE_TOOL_NAME
        or not isinstance(details, dict)
    ):
        raise CloudEvidenceTransferConflict(
            "Managed Evidence ToolOutcome authority is invalid."
        )
    if details.get("content_type") == "cloud_evidence_excerpt_rejected":
        return None
    transfer_id = details.get("transfer_id")
    if (
        details.get("content_type") != "cloud_evidence_excerpt_prepared"
        or details.get("raw_excerpt_in_outcome") is not False
        or not isinstance(transfer_id, str)
        or re.fullmatch(r"CET-[0-9a-f]{32}", transfer_id) is None
    ):
        raise CloudEvidenceTransferConflict(
            "Managed Evidence ToolOutcome transfer authority is invalid."
        )
    return transfer_id


__all__ = [
    "CLOUD_EVIDENCE_POLICY_VERSION",
    "CLOUD_EVIDENCE_TOOL_NAME",
    "CloudEvidenceAuthorizationUnavailable",
    "CloudEvidenceEgressError",
    "CloudEvidenceEgressLease",
    "CloudEvidenceGatewayEgress",
    "CloudEvidenceGatewayRewrite",
    "CloudEvidenceEgressService",
    "CloudEvidenceOutcomeUnknown",
    "CloudEvidenceScopeInvalid",
    "CloudEvidenceTransferConflict",
    "DATA_CATEGORIES",
    "MAX_AUTHORIZATION_TTL",
    "MAX_EXCERPT_BYTES",
    "MAX_TOTAL_BYTES",
]
