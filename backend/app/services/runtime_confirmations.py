from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping

from sqlmodel import select

from app.application.agent_runtime import contains_runtime_secret_value
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.db.models import (
    AgentConfirmationRecord,
    AgentToolCallRecord,
    AuditEventRecord,
    InvestigationRunRecord,
    utc_now,
)
from app.db.session import create_session
from app.domain.investigation_runs import (
    ToolCallStatus,
    ToolCategory,
    ToolOutcome,
    canonical_json,
)
from app.services.audit import mirror_existing_audit_event
from app.services.case_read import case_read_only_session
from app.services.cases import safe_case_dir
from app.services.evidence_gate import EvidenceGate
from app.services.investigation_store import SQLiteRuntimeProjectionStore


CONFIRMATION_REQUEST_TOOL = "confirmation_request"
CONFIRMATION_STATUS_READ_TOOL = "confirmation_status_read"
CONFIRMATION_REQUEST_ACTION = "agent.confirmation.requested"
CONFIRMATION_RESOLVED_ACTION = "agent.confirmation.resolved"
CONFIRMATION_SCHEMA_VERSION = "traceusb.runtime_confirmation.v1"
MAX_CONFIRMATION_EVIDENCE_IDS = 20
MAX_CONFIRMATION_LIST_ITEMS = 50
CONFIRMATION_DECISIONS = frozenset({"approved", "rejected"})


class RuntimeConfirmationError(RuntimeError):
    """Base Runtime confirmation failure."""


class RuntimeConfirmationValidationError(RuntimeConfirmationError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class RuntimeConfirmationConflict(RuntimeConfirmationError):
    """Confirmation state or durable authority conflicts."""


class RuntimeConfirmationOrphaned(RuntimeConfirmationError):
    """Confirmation source authority is explicitly missing."""


class RuntimeConfirmationOutcomeUnknown(RuntimeConfirmationError):
    """A confirmation mutation committed but its mirror outcome is uncertain."""


class RuntimeConfirmationResolutionUnknown(RuntimeConfirmationOutcomeUnknown):
    def __init__(self, confirmation_id: str, decision: str):
        super().__init__(
            "Confirmation decision committed, but Audit mirror repair is pending."
        )
        self.confirmation_id = confirmation_id
        self.decision = decision
        self.code = "confirmation_resolved_audit_mirror_failed"


class RuntimeConfirmationService:
    def __init__(
        self,
        runtime: RuntimePaths,
        *,
        store: SQLiteRuntimeProjectionStore | None = None,
        evidence_gate: EvidenceGate | None = None,
    ):
        self._runtime = runtime
        self._store = store or SQLiteRuntimeProjectionStore(runtime)
        self._evidence_gate = evidence_gate or EvidenceGate(runtime)
        homes = {
            Path(item.traceusb_home).resolve(strict=False)
            for item in (runtime, self._store.runtime, self._evidence_gate.runtime)
        }
        if len(homes) != 1:
            raise ValueError(
                "Runtime Confirmation authorities must share TRACEUSB_HOME."
            )
        self._authority_home = homes.pop()

    def request(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        normalized = _request_arguments(arguments)
        self._reject_secrets(normalized, secret_values)
        self._validate_runtime_context(
            case_id=case_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            arguments=normalized,
            tool_name=CONFIRMATION_REQUEST_TOOL,
            category=ToolCategory.WRITE_CASE,
        )
        evidence_ids = self._validated_evidence_refs(
            case_id,
            tool_call_id,
            normalized["evidence_ids"],
        )
        confirmation_id = _confirmation_id(
            case_id,
            run_id,
            tool_call_id,
            normalized,
        )
        request_audit_id = _request_audit_id(confirmation_id)
        record = AgentConfirmationRecord(
            confirmation_id=confirmation_id,
            case_id=case_id,
            source_run_id=run_id,
            source_tool_call_id=tool_call_id,
            question=normalized["question"],
            context=normalized["context"],
            requested_action=normalized["requested_action"],
            evidence_ids_json=canonical_json(evidence_ids),
            status="pending",
            decision_note="",
            request_audit_id=request_audit_id,
            resolve_audit_id="",
        )
        audit_details = _request_audit_details(record)
        case_dir = safe_case_dir(self._runtime, case_id)
        created = False
        with create_session(case_dir / "case.db") as session:
            try:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                existing = session.get(AgentConfirmationRecord, confirmation_id)
                source_existing = session.exec(
                    select(AgentConfirmationRecord).where(
                        AgentConfirmationRecord.case_id == case_id,
                        AgentConfirmationRecord.source_tool_call_id == tool_call_id,
                    )
                ).first()
                if existing is None:
                    if source_existing is not None:
                        raise RuntimeConfirmationConflict(
                            "Runtime ToolCall already owns a different Confirmation."
                        )
                    session.add(record)
                    created = True
                else:
                    _require_same_request(existing, record)
                    record = AgentConfirmationRecord.model_validate(
                        existing.model_dump()
                    )
                audit = session.get(AuditEventRecord, request_audit_id)
                if audit is None:
                    session.add(
                        AuditEventRecord(
                            audit_id=request_audit_id,
                            case_id=case_id,
                            action_type=CONFIRMATION_REQUEST_ACTION,
                            target=confirmation_id,
                            details_json=canonical_json(audit_details),
                            created_at=record.created_at,
                        )
                    )
                elif not _audit_matches(
                    audit,
                    case_id=case_id,
                    action_type=CONFIRMATION_REQUEST_ACTION,
                    target=confirmation_id,
                    details=audit_details,
                ):
                    raise RuntimeConfirmationConflict(
                        "Deterministic Confirmation request Audit conflicts."
                    )
                session.commit()
                session.refresh(record)
                record = AgentConfirmationRecord.model_validate(
                    record.model_dump()
                )
            except Exception:
                session.rollback()
                raise
        try:
            mirror_existing_audit_event(case_dir, request_audit_id)
        except Exception as exc:
            raise RuntimeConfirmationOutcomeUnknown(
                "Confirmation request committed, but Audit mirroring failed."
            ) from exc
        return {
            "confirmation": _request_confirmation_payload(record),
            "evidence_refs": evidence_ids,
            "audit_id": request_audit_id,
            "created": created,
        }

    def status_read(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        normalized = _status_arguments(arguments)
        self._reject_secrets(normalized, secret_values)
        self._validate_runtime_context(
            case_id=case_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            arguments=normalized,
            tool_name=CONFIRMATION_STATUS_READ_TOOL,
            category=ToolCategory.READ,
        )
        try:
            record, evidence_ids = self._load_verified_authority(
                case_id,
                normalized["confirmation_id"],
                evidence_tool_call_id=tool_call_id,
            )
        except RuntimeConfirmationOrphaned as exc:
            return {
                "confirmation": {
                    "schema_version": CONFIRMATION_SCHEMA_VERSION,
                    "confirmation_id": normalized["confirmation_id"],
                    "status": "orphaned",
                    "advisory_only": True,
                    "confirmed_fact": False,
                    "workflow_state_not_confirmed_fact": True,
                    "diagnostic": "source_authority_missing",
                },
                "evidence_refs": [],
                "audit_refs": [],
                "orphaned": True,
                "diagnostic": str(exc),
            }
        return {
            "confirmation": _current_confirmation_payload(record),
            "evidence_refs": evidence_ids,
            "audit_refs": [
                record.request_audit_id,
                *([record.resolve_audit_id] if record.resolve_audit_id else []),
            ],
            "orphaned": False,
        }

    def get(self, *, case_id: str, confirmation_id: str) -> dict[str, Any]:
        normalized_id = _confirmation_identifier(confirmation_id)
        try:
            record, evidence_ids = self._load_verified_authority(
                case_id,
                normalized_id,
                evidence_tool_call_id=None,
            )
        except RuntimeConfirmationOrphaned as exc:
            return {
                "confirmation": {
                    "schema_version": CONFIRMATION_SCHEMA_VERSION,
                    "confirmation_id": normalized_id,
                    "status": "orphaned",
                    "advisory_only": True,
                    "confirmed_fact": False,
                    "workflow_state_not_confirmed_fact": True,
                    "diagnostic": "source_authority_missing",
                },
                "evidence_refs": [],
                "audit_refs": [],
                "orphaned": True,
                "diagnostic": str(exc),
            }
        return {
            "confirmation": _current_confirmation_payload(record),
            "evidence_refs": evidence_ids,
            "audit_refs": [
                record.request_audit_id,
                *([record.resolve_audit_id] if record.resolve_audit_id else []),
            ],
            "orphaned": False,
        }

    def list(self, *, case_id: str, limit: int = 20) -> dict[str, Any]:
        bounded_limit = max(1, min(int(limit), MAX_CONFIRMATION_LIST_ITEMS))
        with case_read_only_session(self._runtime, case_id) as session:
            records = list(
                session.exec(
                    select(AgentConfirmationRecord)
                    .where(AgentConfirmationRecord.case_id == case_id)
                    .order_by(
                        AgentConfirmationRecord.created_at.desc(),
                        AgentConfirmationRecord.confirmation_id.desc(),
                    )
                    .limit(bounded_limit)
                ).all()
            )
        items: list[dict[str, Any]] = []
        invalid_count = 0
        for candidate in records:
            try:
                verified, _evidence_ids = self._load_verified_authority(
                    case_id,
                    candidate.confirmation_id,
                    evidence_tool_call_id=None,
                )
                items.append(_current_confirmation_payload(verified))
            except RuntimeConfirmationOrphaned:
                items.append(
                    {
                        "schema_version": CONFIRMATION_SCHEMA_VERSION,
                        "confirmation_id": candidate.confirmation_id,
                        "status": "orphaned",
                        "source_run_id": candidate.source_run_id,
                        "source_tool_call_id": candidate.source_tool_call_id,
                        "advisory_only": True,
                        "confirmed_fact": False,
                        "workflow_state_not_confirmed_fact": True,
                        "diagnostic": "source_authority_missing",
                    }
                )
            except RuntimeConfirmationError:
                invalid_count += 1
        return {
            "schema_version": CONFIRMATION_SCHEMA_VERSION,
            "case_id": case_id,
            "confirmations": items,
            "invalid_count": invalid_count,
            "advisory_only": True,
            "confirmed_fact": False,
        }

    def resolve(
        self,
        *,
        case_id: str,
        confirmation_id: str,
        decision: str,
        note: str = "",
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        normalized_id = _confirmation_identifier(confirmation_id)
        normalized_decision = _decision(decision)
        normalized_note = _bounded_text(note, "note", maximum=2_000, allow_empty=True)
        self._reject_secrets(
            {
                "confirmation_id": normalized_id,
                "decision": normalized_decision,
                "note": normalized_note,
            },
            secret_values,
        )
        case_dir = safe_case_dir(self._runtime, case_id)
        resolve_audit_id = _resolve_audit_id(normalized_id)
        already_resolved = False
        with create_session(case_dir / "case.db") as session:
            try:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                # The source Run/ToolCall/Audit authority must be revalidated only
                # after the write lock is held. Otherwise a concurrent writer could
                # tamper with source authority between a preflight read and the
                # durable operator decision.
                self._load_verified_authority(
                    case_id,
                    normalized_id,
                    evidence_tool_call_id=None,
                )
                record = session.get(AgentConfirmationRecord, normalized_id)
                if record is None or record.case_id != case_id:
                    raise RuntimeConfirmationValidationError(
                        "confirmation_not_found",
                        "Confirmation was not found in the current Case.",
                    )
                if record.status == "pending":
                    record.status = normalized_decision
                    record.decision_note = normalized_note
                    record.resolve_audit_id = resolve_audit_id
                    record.resolved_at = utc_now()
                    session.add(record)
                elif record.status in CONFIRMATION_DECISIONS:
                    if (
                        record.status != normalized_decision
                        or record.decision_note != normalized_note
                        or record.resolve_audit_id != resolve_audit_id
                        or record.resolved_at is None
                    ):
                        raise RuntimeConfirmationConflict(
                            "Confirmation was already resolved with a different decision."
                        )
                    already_resolved = True
                else:
                    raise RuntimeConfirmationConflict(
                        "Confirmation status cannot be resolved."
                    )

                details = _resolve_audit_details(record)
                existing_audit = session.get(AuditEventRecord, resolve_audit_id)
                if existing_audit is None:
                    session.add(
                        AuditEventRecord(
                            audit_id=resolve_audit_id,
                            case_id=case_id,
                            action_type=CONFIRMATION_RESOLVED_ACTION,
                            target=normalized_id,
                            details_json=canonical_json(details),
                            created_at=record.resolved_at,
                        )
                    )
                elif not _audit_matches(
                    existing_audit,
                    case_id=case_id,
                    action_type=CONFIRMATION_RESOLVED_ACTION,
                    target=normalized_id,
                    details=details,
                ):
                    raise RuntimeConfirmationConflict(
                        "Deterministic Confirmation resolution Audit conflicts."
                    )
                session.commit()
                session.refresh(record)
                record = AgentConfirmationRecord.model_validate(record.model_dump())
            except Exception:
                session.rollback()
                raise
        try:
            mirror_existing_audit_event(case_dir, resolve_audit_id)
        except Exception as exc:
            raise RuntimeConfirmationResolutionUnknown(
                normalized_id,
                normalized_decision,
            ) from exc
        return {
            "confirmation": _current_confirmation_payload(record),
            "evidence_refs": _record_evidence_ids(record),
            "audit_refs": [record.request_audit_id, resolve_audit_id],
            "already_resolved": already_resolved,
            "continuation_message": (
                f"Operator resolved confirmation {normalized_id} as "
                f"{normalized_decision}. Call confirmation_status_read for this ID "
                "before taking follow-up action."
            ),
        }

    def _load_verified_authority(
        self,
        case_id: str,
        confirmation_id: str,
        *,
        evidence_tool_call_id: str | None,
    ) -> tuple[AgentConfirmationRecord, list[str]]:
        with case_read_only_session(self._runtime, case_id) as session:
            record = session.get(AgentConfirmationRecord, confirmation_id)
            if record is None or record.case_id != case_id:
                raise RuntimeConfirmationValidationError(
                    "confirmation_not_found",
                    "Confirmation was not found in the current Case.",
                )
            record = AgentConfirmationRecord.model_validate(record.model_dump())
            source_run = session.get(InvestigationRunRecord, record.source_run_id)
            source_call = session.get(
                AgentToolCallRecord,
                record.source_tool_call_id,
            )
            request_audit = session.get(AuditEventRecord, record.request_audit_id)
            resolve_audit = (
                session.get(AuditEventRecord, record.resolve_audit_id)
                if record.resolve_audit_id
                else None
            )
        if source_run is None or source_call is None or request_audit is None:
            raise RuntimeConfirmationOrphaned(
                "Confirmation source Run, ToolCall, or request Audit is missing."
            )
        if (
            source_run.case_id != case_id
            or source_run.run_id != record.source_run_id
            or source_call.case_id != case_id
            or source_call.run_id != record.source_run_id
            or source_call.tool_call_id != record.source_tool_call_id
            or source_call.tool_name != CONFIRMATION_REQUEST_TOOL
            or source_call.tool_version != "1.0.0"
            or source_call.category != ToolCategory.WRITE_CASE.value
            or source_call.status != ToolCallStatus.COMPLETED.value
        ):
            raise RuntimeConfirmationConflict(
                "Confirmation source authority conflicts."
            )
        try:
            source_arguments_raw = json.loads(source_call.input_json)
            source_arguments = _request_arguments(source_arguments_raw)
        except (
            TypeError,
            ValueError,
            json.JSONDecodeError,
            RuntimeConfirmationValidationError,
        ) as exc:
            raise RuntimeConfirmationConflict(
                "Confirmation source ToolCall input is invalid."
            ) from exc
        canonical_source_input = canonical_json(source_arguments)
        if (
            source_call.input_json != canonical_source_input
            or source_call.input_sha256
            != sha256(canonical_source_input.encode("utf-8")).hexdigest()
            or record.confirmation_id
            != _confirmation_id(
                case_id,
                record.source_run_id,
                record.source_tool_call_id,
                source_arguments,
            )
            or record.question != source_arguments["question"]
            or record.context != source_arguments["context"]
            or record.requested_action != source_arguments["requested_action"]
            or _record_evidence_ids(record)
            != sorted(set(source_arguments["evidence_ids"]))
            or record.request_audit_id != _request_audit_id(record.confirmation_id)
        ):
            raise RuntimeConfirmationConflict(
                "Confirmation source ToolCall input conflicts."
            )
        try:
            source_outcome = ToolOutcome.model_validate_json(source_call.outcome_json)
        except Exception as exc:
            raise RuntimeConfirmationConflict(
                "Confirmation source ToolOutcome is invalid."
            ) from exc
        expected_request = _request_confirmation_payload(record)
        if (
            source_outcome.status is not ToolCallStatus.COMPLETED
            or source_outcome.details.get("content_type")
            != "operator_confirmation_request"
            or source_outcome.details.get("confirmation") != expected_request
            or source_outcome.evidence_refs != _record_evidence_ids(record)
            or source_outcome.audit_refs != [record.request_audit_id]
        ):
            raise RuntimeConfirmationConflict(
                "Confirmation source ToolOutcome conflicts."
            )
        if not _audit_matches(
            request_audit,
            case_id=case_id,
            action_type=CONFIRMATION_REQUEST_ACTION,
            target=record.confirmation_id,
            details=_request_audit_details(record),
        ):
            raise RuntimeConfirmationConflict(
                "Confirmation request Audit conflicts."
            )
        if record.status == "pending":
            if record.resolve_audit_id or record.resolved_at is not None:
                raise RuntimeConfirmationConflict(
                    "Pending Confirmation has resolution metadata."
                )
        elif record.status in CONFIRMATION_DECISIONS:
            if (
                not record.resolve_audit_id
                or record.resolved_at is None
                or resolve_audit is None
                or not _audit_matches(
                    resolve_audit,
                    case_id=case_id,
                    action_type=CONFIRMATION_RESOLVED_ACTION,
                    target=record.confirmation_id,
                    details=_resolve_audit_details(record),
                )
            ):
                raise RuntimeConfirmationConflict(
                    "Confirmation resolution authority conflicts."
                )
        else:
            raise RuntimeConfirmationConflict("Confirmation status is invalid.")
        try:
            evidence_ids = self._validated_evidence_refs(
                case_id,
                evidence_tool_call_id or record.source_tool_call_id,
                _record_evidence_ids(record),
            )
        except RuntimeConfirmationValidationError as exc:
            raise RuntimeConfirmationConflict(
                "Confirmation Evidence authority conflicts."
            ) from exc
        return record, evidence_ids

    def _validate_runtime_context(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: dict[str, Any],
        tool_name: str,
        category: ToolCategory,
    ) -> None:
        if (
            Path(self._runtime.traceusb_home).resolve(strict=False)
            != self._authority_home
        ):
            raise RuntimeConfirmationConflict(
                "Runtime Confirmation TRACEUSB_HOME authority changed."
            )
        aggregate = self._store.get_run(case_id, run_id)
        current = next(
            (
                item
                for item in aggregate.tool_calls
                if item.tool_call_id == tool_call_id
            ),
            None,
        )
        if (
            aggregate.run.case_id != case_id
            or aggregate.run.run_id != run_id
            or current is None
            or current.case_id != case_id
            or current.run_id != run_id
            or current.tool_name != tool_name
            or current.category is not category
            or current.status is not ToolCallStatus.RUNNING
            or canonical_json(current.input) != canonical_json(arguments)
        ):
            raise RuntimeConfirmationConflict(
                "Confirmation requires the matching running durable ToolCall."
            )

    def _validated_evidence_refs(
        self,
        case_id: str,
        tool_call_id: str,
        evidence_ids: list[str],
    ) -> list[str]:
        if not evidence_ids:
            return []
        gate = self._evidence_gate.evaluate(
            case_id,
            tool_call_id,
            ToolOutcome(
                status=ToolCallStatus.COMPLETED,
                evidence_refs=evidence_ids,
            ),
        )
        expected = sorted(set(evidence_ids))
        if sorted(gate.evidence_refs) != expected or gate.warnings:
            raise RuntimeConfirmationValidationError(
                "confirmation_evidence_invalid",
                "Confirmation Evidence did not pass the current Case integrity gate.",
            )
        return expected

    def _reject_secrets(
        self,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...],
    ) -> None:
        configured = get_minimax_api_key_values(self._runtime.config_dir)
        values = tuple(dict.fromkeys((*configured, *secret_values)))
        if contains_runtime_secret_value(
            canonical_json(arguments),
            secret_values=values,
        ):
            raise RuntimeConfirmationValidationError(
                "runtime_secret_input",
                "Confirmation input contains a protected system secret.",
            )


def _request_arguments(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != {
        "question",
        "context",
        "requested_action",
        "evidence_ids",
    }:
        raise RuntimeConfirmationValidationError(
            "confirmation_input_invalid",
            "Confirmation request input is invalid.",
        )
    evidence_ids = value.get("evidence_ids")
    if (
        type(evidence_ids) is not list
        or len(evidence_ids) > MAX_CONFIRMATION_EVIDENCE_IDS
        or any(
            type(item) is not str
            or not item
            or len(item) > 256
            for item in evidence_ids
        )
        or len(evidence_ids) != len(set(evidence_ids))
    ):
        raise RuntimeConfirmationValidationError(
            "confirmation_evidence_input_invalid",
            "Confirmation Evidence IDs are invalid.",
        )
    return {
        "question": _bounded_text(
            value.get("question"),
            "question",
            maximum=1_000,
            allow_empty=False,
        ),
        "context": _bounded_text(
            value.get("context"),
            "context",
            maximum=2_000,
            allow_empty=True,
        ),
        "requested_action": _bounded_text(
            value.get("requested_action"),
            "requested_action",
            maximum=2_000,
            allow_empty=False,
        ),
        "evidence_ids": list(evidence_ids),
    }


def _status_arguments(value: Mapping[str, Any]) -> dict[str, str]:
    if not isinstance(value, Mapping) or set(value) != {"confirmation_id"}:
        raise RuntimeConfirmationValidationError(
            "confirmation_status_input_invalid",
            "Confirmation status input is invalid.",
        )
    return {"confirmation_id": _confirmation_identifier(value.get("confirmation_id"))}


def _confirmation_identifier(value: Any) -> str:
    if (
        type(value) is not str
        or len(value) != 29
        or not value.startswith("CONF-")
        or any(character not in "0123456789ABCDEF" for character in value[5:])
    ):
        raise RuntimeConfirmationValidationError(
            "confirmation_id_invalid",
            "Confirmation ID is invalid.",
        )
    return value


def _decision(value: Any) -> str:
    if type(value) is not str or value not in CONFIRMATION_DECISIONS:
        raise RuntimeConfirmationValidationError(
            "confirmation_decision_invalid",
            "Confirmation decision must be approved or rejected.",
        )
    return value


def _bounded_text(
    value: Any,
    name: str,
    *,
    maximum: int,
    allow_empty: bool,
) -> str:
    if type(value) is not str:
        raise RuntimeConfirmationValidationError(
            "confirmation_input_invalid",
            f"Confirmation {name} must be text.",
        )
    normalized = value.strip()
    if (not allow_empty and not normalized) or len(normalized) > maximum:
        raise RuntimeConfirmationValidationError(
            "confirmation_input_invalid",
            f"Confirmation {name} is outside the allowed bound.",
        )
    return normalized


def _confirmation_id(
    case_id: str,
    run_id: str,
    tool_call_id: str,
    arguments: Mapping[str, Any],
) -> str:
    digest = sha256(
        canonical_json(
            {
                "case_id": case_id,
                "run_id": run_id,
                "tool_call_id": tool_call_id,
                "arguments": dict(arguments),
            }
        ).encode("utf-8")
    ).hexdigest()[:24].upper()
    return f"CONF-{digest}"


def _request_audit_id(confirmation_id: str) -> str:
    return f"AUD-CONF-REQ-{confirmation_id.removeprefix('CONF-')}"


def _resolve_audit_id(confirmation_id: str) -> str:
    return f"AUD-CONF-RES-{confirmation_id.removeprefix('CONF-')}"


def _record_evidence_ids(record: AgentConfirmationRecord) -> list[str]:
    try:
        value = json.loads(record.evidence_ids_json)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeConfirmationConflict(
            "Confirmation Evidence identity is invalid."
        ) from exc
    if (
        type(value) is not list
        or any(type(item) is not str or not item for item in value)
        or len(value) != len(set(value))
        or len(value) > MAX_CONFIRMATION_EVIDENCE_IDS
    ):
        raise RuntimeConfirmationConflict(
            "Confirmation Evidence identity is invalid."
        )
    return list(value)


def _request_confirmation_payload(
    record: AgentConfirmationRecord,
) -> dict[str, Any]:
    return {
        "schema_version": CONFIRMATION_SCHEMA_VERSION,
        "confirmation_id": record.confirmation_id,
        "status": "pending",
        "question": record.question,
        "context": record.context,
        "requested_action": record.requested_action,
        "evidence_ids": _record_evidence_ids(record),
        "source_run_id": record.source_run_id,
        "source_tool_call_id": record.source_tool_call_id,
        "request_audit_id": record.request_audit_id,
        "advisory_only": True,
        "confirmed_fact": False,
        "workflow_state_not_confirmed_fact": True,
    }


def _current_confirmation_payload(
    record: AgentConfirmationRecord,
) -> dict[str, Any]:
    payload = _request_confirmation_payload(record)
    payload["status"] = record.status
    payload["decision_note"] = record.decision_note
    payload["resolve_audit_id"] = record.resolve_audit_id or None
    payload["created_at"] = record.created_at.isoformat()
    payload["resolved_at"] = (
        record.resolved_at.isoformat() if record.resolved_at is not None else None
    )
    return payload


def _request_audit_details(record: AgentConfirmationRecord) -> dict[str, Any]:
    return {
        "schema_version": CONFIRMATION_SCHEMA_VERSION,
        "case_id": record.case_id,
        "confirmation_id": record.confirmation_id,
        "source_run_id": record.source_run_id,
        "source_tool_call_id": record.source_tool_call_id,
        "question": record.question,
        "context": record.context,
        "requested_action": record.requested_action,
        "evidence_ids": _record_evidence_ids(record),
        "status": "pending",
        "confirmed_fact": False,
    }


def _resolve_audit_details(record: AgentConfirmationRecord) -> dict[str, Any]:
    if record.status not in CONFIRMATION_DECISIONS or record.resolved_at is None:
        raise RuntimeConfirmationConflict(
            "Resolved Confirmation metadata is incomplete."
        )
    return {
        "schema_version": CONFIRMATION_SCHEMA_VERSION,
        "case_id": record.case_id,
        "confirmation_id": record.confirmation_id,
        "source_run_id": record.source_run_id,
        "source_tool_call_id": record.source_tool_call_id,
        "request_audit_id": record.request_audit_id,
        "decision": record.status,
        "decision_note": record.decision_note,
        "resolved_at": record.resolved_at.isoformat(),
        "confirmed_fact": False,
    }


def _require_same_request(
    existing: AgentConfirmationRecord,
    expected: AgentConfirmationRecord,
) -> None:
    fields = (
        "confirmation_id",
        "case_id",
        "source_run_id",
        "source_tool_call_id",
        "question",
        "context",
        "requested_action",
        "evidence_ids_json",
        "request_audit_id",
    )
    if any(getattr(existing, field) != getattr(expected, field) for field in fields):
        raise RuntimeConfirmationConflict(
            "Deterministic Confirmation request conflicts."
        )


def _audit_matches(
    record: AuditEventRecord,
    *,
    case_id: str,
    action_type: str,
    target: str,
    details: Mapping[str, Any],
) -> bool:
    try:
        actual_details = json.loads(record.details_json)
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    return (
        record.case_id == case_id
        and record.action_type == action_type
        and record.target == target
        and actual_details == dict(details)
    )


__all__ = [
    "CONFIRMATION_DECISIONS",
    "CONFIRMATION_REQUEST_ACTION",
    "CONFIRMATION_REQUEST_TOOL",
    "CONFIRMATION_RESOLVED_ACTION",
    "CONFIRMATION_SCHEMA_VERSION",
    "CONFIRMATION_STATUS_READ_TOOL",
    "MAX_CONFIRMATION_EVIDENCE_IDS",
    "MAX_CONFIRMATION_LIST_ITEMS",
    "RuntimeConfirmationConflict",
    "RuntimeConfirmationError",
    "RuntimeConfirmationOrphaned",
    "RuntimeConfirmationOutcomeUnknown",
    "RuntimeConfirmationResolutionUnknown",
    "RuntimeConfirmationService",
    "RuntimeConfirmationValidationError",
]
