from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select

from app.application.agent_runtime import contains_runtime_secret_value
from app.core.config import (
    ACTION_POLICY_VERSION,
    ActionPolicyProfile,
    get_minimax_api_key_values,
)
from app.core.paths import RuntimePaths
from app.db.models import (
    ActionApprovalRecord,
    AgentToolCallRecord,
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    InvestigationRunRecord,
    TaskRecord,
    utc_now,
)
from app.db.session import create_session
from app.domain.investigation_runs import canonical_json
from app.services.action_policy import (
    ActionRiskAssessment,
    ActionRiskCategory,
    ActionRiskTier,
    assess_windows_command,
)
from app.services.audit import mirror_existing_audit_event
from app.services.case_read import case_read_only_session
from app.services.cases import safe_case_dir


ACTION_APPROVAL_SCHEMA_VERSION = "traceusb.action_approval.v1"
ACTION_APPROVAL_REQUESTED = "policy.action.requested"
ACTION_APPROVAL_RESOLVED = "policy.action.resolved"
ACTION_APPROVAL_CONSUMED = "policy.action.consumed"
ACTION_APPROVAL_RESULT_RECORDED = "policy.action.result_recorded"
ACTION_APPROVAL_TTL = timedelta(minutes=30)
ACTION_APPROVAL_SOURCE_TYPES = frozenset(
    {"runtime", "direct_command", "playbook"}
)
ACTION_APPROVAL_DECISIONS = frozenset({"approved", "rejected"})
ACTION_APPROVAL_RESULT_STATUSES = frozenset(
    {"completed", "failed", "outcome_unknown"}
)
MAX_ACTION_APPROVAL_REFS = 20
MAX_ACTION_APPROVAL_LIST_ITEMS = 50


class ActionApprovalError(RuntimeError):
    """Base Action Approval authority failure."""


class ActionApprovalValidationError(ActionApprovalError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class ActionApprovalConflict(ActionApprovalError):
    code = "action_approval_conflict"


class ActionApprovalOrphaned(ActionApprovalError):
    code = "action_approval_source_missing"


class ActionApprovalBusy(ActionApprovalError):
    code = "action_approval_db_busy"


class ActionApprovalOutcomeUnknown(ActionApprovalError):
    def __init__(self, code: str, approval_id: str, message: str):
        super().__init__(message)
        self.code = code
        self.approval_id = approval_id


def build_windows_action(
    *,
    policy_profile: ActionPolicyProfile | str,
    tool_name: str,
    origin: str,
    command_text: str,
    shell_type: str,
    timeout_seconds: int,
    cwd_rel: str,
    target: str,
    purpose: str,
    evidence_ids: Sequence[str] = (),
    task_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Build the exact canonical action covered by one 5A approval."""

    profile = _policy_profile(policy_profile)
    if profile is not ActionPolicyProfile.COMMERCIAL_5A:
        raise ActionApprovalValidationError(
            "action_approval_profile_invalid",
            "Action Approval authority is only valid for commercial_5a.",
        )
    normalized_shell = _bounded_text(
        shell_type,
        "shell_type",
        maximum=32,
    ).lower()
    if normalized_shell not in {"powershell", "cmd"}:
        raise ActionApprovalValidationError(
            "action_approval_action_invalid",
            "Action shell_type must be powershell or cmd.",
        )
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 3_600:
        raise ActionApprovalValidationError(
            "action_approval_action_invalid",
            "Action timeout_seconds is outside the supported bound.",
        )
    cwd_value = _bounded_text(
        cwd_rel,
        "cwd_rel",
        maximum=1_000,
        allow_empty=True,
    )
    cwd_path = Path(cwd_value) if cwd_value else Path()
    if (
        cwd_path.is_absolute()
        or cwd_path.drive
        or cwd_path.root
        or ".." in cwd_path.parts
    ):
        raise ActionApprovalValidationError(
            "action_approval_action_invalid",
            "Action cwd_rel must remain relative to TRACEUSB_HOME.",
        )
    normalized_cwd = "" if not cwd_value else cwd_path.as_posix()
    return {
        "policy_version": ACTION_POLICY_VERSION,
        "policy_profile": profile.value,
        "tool_name": _bounded_text(tool_name, "tool_name", maximum=128),
        "origin": _source_type(origin),
        "command_text": _bounded_text(
            command_text,
            "command_text",
            maximum=100_000,
            strip=False,
        ),
        "shell_type": normalized_shell,
        "timeout_seconds": timeout_seconds,
        "cwd_rel": normalized_cwd,
        "target": _bounded_text(target, "target", maximum=1_000),
        "purpose": _bounded_text(purpose, "purpose", maximum=2_000),
        "evidence_ids": _identifiers(evidence_ids, "Evidence"),
        "task_ids": _identifiers(task_ids, "Task"),
    }


def action_digest(action: Mapping[str, Any]) -> str:
    normalized = _canonical_action(action)
    return sha256(canonical_json(normalized).encode("utf-8")).hexdigest()


class ActionApprovalService:
    def __init__(self, runtime: RuntimePaths):
        self._runtime = runtime
        self._authority_home = Path(runtime.traceusb_home).resolve(strict=False)

    def request(
        self,
        *,
        case_id: str,
        source_type: str,
        source_ref: str,
        source_run_id: str,
        source_tool_call_id: str,
        tool_name: str,
        action: Mapping[str, Any],
        assessment: ActionRiskAssessment,
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        self._require_home()
        source_type = _source_type(source_type)
        source_ref = _bounded_text(source_ref, "source_ref", maximum=256)
        source_run_id = _bounded_text(
            source_run_id,
            "source_run_id",
            maximum=256,
            allow_empty=True,
        )
        source_tool_call_id = _bounded_text(
            source_tool_call_id,
            "source_tool_call_id",
            maximum=256,
            allow_empty=True,
        )
        tool_name = _bounded_text(tool_name, "tool_name", maximum=128)
        normalized_action = _canonical_action(action)
        self._validate_action_identity(
            normalized_action,
            source_type=source_type,
            tool_name=tool_name,
        )
        self._reject_secrets(
            {
                "source_ref": source_ref,
                "action": normalized_action,
                "risk_summary": assessment.risk_summary,
            },
            secret_values,
        )
        _validate_assessment(assessment, normalized_action)
        digest = action_digest(normalized_action)
        approval_id = _approval_id(
            case_id=case_id,
            source_type=source_type,
            source_ref=source_ref,
            action_digest_value=digest,
        )
        record = ActionApprovalRecord(
            approval_id=approval_id,
            case_id=case_id,
            source_type=source_type,
            source_ref=source_ref,
            source_run_id=source_run_id,
            source_tool_call_id=source_tool_call_id,
            tool_name=tool_name,
            policy_version=ACTION_POLICY_VERSION,
            policy_profile=ActionPolicyProfile.COMMERCIAL_5A.value,
            action_digest=digest,
            action_json=canonical_json(normalized_action),
            target=normalized_action["target"],
            purpose=normalized_action["purpose"],
            risk_tier=assessment.risk_tier.value,
            risk_categories_json=canonical_json(
                sorted(item.value for item in assessment.risk_categories)
            ),
            risk_summary=_bounded_text(
                assessment.risk_summary,
                "risk_summary",
                maximum=2_000,
            ),
            evidence_ids_json=canonical_json(
                normalized_action["evidence_ids"]
            ),
            task_ids_json=canonical_json(normalized_action["task_ids"]),
            status="pending",
            request_audit_id=_audit_id("REQ", approval_id),
        )
        case_dir = safe_case_dir(self._runtime, case_id)
        created = False
        with create_session(case_dir / "case.db") as session:
            try:
                _begin_immediate(session)
                self._validate_source(
                    session,
                    case_id=case_id,
                    source_type=source_type,
                    source_ref=source_ref,
                    source_run_id=source_run_id,
                    source_tool_call_id=source_tool_call_id,
                    tool_name=tool_name,
                    action=normalized_action,
                    request_phase=True,
                )
                self._validate_refs(
                    session,
                    case_id,
                    normalized_action["evidence_ids"],
                    normalized_action["task_ids"],
                )
                existing = session.get(ActionApprovalRecord, approval_id)
                source_existing = session.exec(
                    select(ActionApprovalRecord).where(
                        ActionApprovalRecord.case_id == case_id,
                        ActionApprovalRecord.source_type == source_type,
                        ActionApprovalRecord.source_ref == source_ref,
                    )
                ).first()
                if existing is None:
                    if source_existing is not None:
                        raise ActionApprovalConflict(
                            "Action source already owns a different approval."
                        )
                    session.add(record)
                    created = True
                else:
                    _require_same_request(existing, record)
                    record = _detached(existing)
                details = _request_audit_details(record)
                self._ensure_audit(
                    session,
                    audit_id=record.request_audit_id,
                    case_id=case_id,
                    action_type=ACTION_APPROVAL_REQUESTED,
                    target=approval_id,
                    details=details,
                    created_at=record.created_at,
                )
                session.commit()
                if created:
                    session.refresh(record)
                    record = _detached(record)
            except ActionApprovalError:
                session.rollback()
                raise
            except OperationalError as exc:
                session.rollback()
                if _is_sqlite_busy(exc):
                    raise ActionApprovalBusy(
                        "Case database is busy; Action Approval request was not started."
                    ) from exc
                raise
            except Exception:
                session.rollback()
                raise
        try:
            mirror_existing_audit_event(case_dir, record.request_audit_id)
        except Exception as exc:
            raise ActionApprovalOutcomeUnknown(
                "action_approval_request_audit_mirror_failed",
                approval_id,
                "Action Approval request committed, but Audit mirroring failed.",
            ) from exc
        return {
            "approval": _approval_payload(record),
            "created": created,
            "audit_refs": [record.request_audit_id],
        }

    def resolve(
        self,
        *,
        case_id: str,
        approval_id: str,
        decision: str,
        operator_label: str,
        note: str = "",
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        approval_id = _approval_identifier(approval_id)
        decision = _decision(decision)
        operator_label = _bounded_text(
            operator_label,
            "operator_label",
            maximum=200,
        )
        note = _bounded_text(
            note,
            "note",
            maximum=2_000,
            allow_empty=True,
        )
        self._reject_secrets(
            {
                "approval_id": approval_id,
                "decision": decision,
                "operator_label": operator_label,
                "note": note,
            },
            secret_values,
        )
        case_dir = safe_case_dir(self._runtime, case_id)
        resolve_audit_id = _audit_id("RES", approval_id)
        already_resolved = False
        with create_session(case_dir / "case.db") as session:
            try:
                _begin_immediate(session)
                record = self._load_verified(
                    session,
                    case_id=case_id,
                    approval_id=approval_id,
                )
                if record.status == "pending":
                    record.status = decision
                    record.operator_label = operator_label
                    record.decision_note = note
                    record.resolve_audit_id = resolve_audit_id
                    record.resolved_at = utc_now()
                    record.approval_expires_at = (
                        record.resolved_at + ACTION_APPROVAL_TTL
                        if decision == "approved"
                        else None
                    )
                    session.add(record)
                elif record.status in ACTION_APPROVAL_DECISIONS:
                    if (
                        record.status != decision
                        or record.operator_label != operator_label
                        or record.decision_note != note
                        or record.resolve_audit_id != resolve_audit_id
                        or record.resolved_at is None
                        or (
                            decision == "approved"
                            and record.approval_expires_at
                            != record.resolved_at + ACTION_APPROVAL_TTL
                        )
                    ):
                        raise ActionApprovalConflict(
                            "Action Approval was already resolved with a different decision."
                        )
                    already_resolved = True
                else:
                    raise ActionApprovalConflict(
                        "Consumed Action Approval cannot be resolved again."
                    )
                details = _resolve_audit_details(record)
                self._ensure_audit(
                    session,
                    audit_id=resolve_audit_id,
                    case_id=case_id,
                    action_type=ACTION_APPROVAL_RESOLVED,
                    target=approval_id,
                    details=details,
                    created_at=record.resolved_at,
                )
                session.commit()
                session.refresh(record)
                record = _detached(record)
            except ActionApprovalError:
                session.rollback()
                raise
            except OperationalError as exc:
                session.rollback()
                if _is_sqlite_busy(exc):
                    raise ActionApprovalBusy(
                        "Case database is busy; Action Approval was not resolved."
                    ) from exc
                raise
            except Exception:
                session.rollback()
                raise
        try:
            mirror_existing_audit_event(case_dir, resolve_audit_id)
        except Exception as exc:
            raise ActionApprovalOutcomeUnknown(
                "action_approval_resolve_audit_mirror_failed",
                approval_id,
                "Action Approval decision committed, but Audit mirroring failed.",
            ) from exc
        return {
            "approval": _approval_payload(record),
            "already_resolved": already_resolved,
            "audit_refs": [record.request_audit_id, resolve_audit_id],
            "operator_label_is_self_declared": True,
            "operator_label_is_authenticated_identity": False,
        }

    def consume(
        self,
        *,
        case_id: str,
        approval_id: str,
        consuming_source_type: str,
        consuming_source_ref: str,
        action: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        approval_id = _approval_identifier(approval_id)
        consuming_source_type = _source_type(consuming_source_type)
        consuming_source_ref = _bounded_text(
            consuming_source_ref,
            "consuming_source_ref",
            maximum=256,
        )
        normalized_action = _canonical_action(action)
        self._reject_secrets(
            {
                "approval_id": approval_id,
                "consuming_source_ref": consuming_source_ref,
                "action": normalized_action,
            },
            secret_values,
        )
        case_dir = safe_case_dir(self._runtime, case_id)
        consume_audit_id = _audit_id("CON", approval_id)
        with create_session(case_dir / "case.db") as session:
            try:
                _begin_immediate(session)
                record = self._load_verified(
                    session,
                    case_id=case_id,
                    approval_id=approval_id,
                )
                now = utc_now()
                if record.source_type != consuming_source_type:
                    raise ActionApprovalConflict(
                        "Action Approval source type cannot cross execution boundaries."
                    )
                if consuming_source_type == "runtime":
                    self._validate_consuming_runtime_source(
                        session,
                        case_id=case_id,
                        consuming_source_ref=consuming_source_ref,
                        tool_name=record.tool_name,
                        action=normalized_action,
                        require_running=True,
                    )
                if record.status != "approved":
                    raise ActionApprovalConflict(
                        "Action Approval is not approved and available for consumption."
                    )
                if (
                    record.approval_expires_at is None
                    or _as_utc(record.approval_expires_at) <= now
                ):
                    raise ActionApprovalConflict(
                        "Action Approval has expired and cannot be consumed."
                    )
                if (
                    record.action_digest != action_digest(normalized_action)
                    or record.action_json != canonical_json(normalized_action)
                ):
                    raise ActionApprovalConflict(
                        "Action Approval does not match the exact requested action."
                    )
                record.status = "consumed"
                record.consume_audit_id = consume_audit_id
                record.consuming_source_ref = consuming_source_ref
                record.consumed_at = now
                session.add(record)
                details = _consume_audit_details(record)
                self._ensure_audit(
                    session,
                    audit_id=consume_audit_id,
                    case_id=case_id,
                    action_type=ACTION_APPROVAL_CONSUMED,
                    target=approval_id,
                    details=details,
                    created_at=now,
                )
                session.commit()
                session.refresh(record)
                record = _detached(record)
            except ActionApprovalError:
                session.rollback()
                raise
            except OperationalError as exc:
                session.rollback()
                if _is_sqlite_busy(exc):
                    raise ActionApprovalBusy(
                        "Case database is busy; approval consumption failed closed."
                    ) from exc
                raise
            except Exception:
                session.rollback()
                raise
        try:
            mirror_existing_audit_event(case_dir, consume_audit_id)
        except Exception as exc:
            raise ActionApprovalOutcomeUnknown(
                "action_approval_consume_audit_mirror_failed",
                approval_id,
                "Approval was consumed, but Audit mirroring failed; process creation is forbidden.",
            ) from exc
        return {
            "approval": _approval_payload(record),
            "audit_refs": [
                record.request_audit_id,
                record.resolve_audit_id,
                consume_audit_id,
            ],
            "process_creation_allowed": True,
        }

    def record_result(
        self,
        *,
        case_id: str,
        approval_id: str,
        consuming_source_ref: str,
        result_status: str,
        command_id: str = "",
        evidence_id: str = "",
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        approval_id = _approval_identifier(approval_id)
        consuming_source_ref = _bounded_text(
            consuming_source_ref,
            "consuming_source_ref",
            maximum=256,
        )
        if result_status not in ACTION_APPROVAL_RESULT_STATUSES:
            raise ActionApprovalValidationError(
                "action_approval_result_invalid",
                "Action Approval result status is invalid.",
            )
        command_id = _bounded_text(
            command_id,
            "command_id",
            maximum=256,
            allow_empty=True,
        )
        evidence_id = _bounded_text(
            evidence_id,
            "evidence_id",
            maximum=256,
            allow_empty=True,
        )
        self._reject_secrets(
            {
                "approval_id": approval_id,
                "consuming_source_ref": consuming_source_ref,
                "result_status": result_status,
                "command_id": command_id,
                "evidence_id": evidence_id,
            },
            secret_values,
        )
        case_dir = safe_case_dir(self._runtime, case_id)
        result_audit_id = _audit_id("OUT", approval_id)
        already_recorded = False
        with create_session(case_dir / "case.db") as session:
            try:
                _begin_immediate(session)
                record = self._load_verified(
                    session,
                    case_id=case_id,
                    approval_id=approval_id,
                )
                if (
                    record.status != "consumed"
                    or record.consuming_source_ref != consuming_source_ref
                ):
                    raise ActionApprovalConflict(
                        "Action result does not match the consumed approval authority."
                    )
                self._validate_result_refs(
                    session,
                    case_id=case_id,
                    command_id=command_id,
                    evidence_id=evidence_id,
                )
                now = utc_now()
                if not record.result_audit_id:
                    record.result_status = result_status
                    record.result_audit_id = result_audit_id
                    record.result_at = now
                    session.add(record)
                else:
                    already_recorded = True
                    if (
                        record.result_audit_id != result_audit_id
                        or record.result_status != result_status
                        or record.result_at is None
                    ):
                        raise ActionApprovalConflict(
                            "Action result was already recorded with a different disposition."
                        )
                details = _result_audit_details(
                    record,
                    command_id=command_id,
                    evidence_id=evidence_id,
                )
                self._ensure_audit(
                    session,
                    audit_id=result_audit_id,
                    case_id=case_id,
                    action_type=ACTION_APPROVAL_RESULT_RECORDED,
                    target=approval_id,
                    details=details,
                    created_at=record.result_at,
                )
                session.commit()
                session.refresh(record)
                record = _detached(record)
            except ActionApprovalError:
                session.rollback()
                raise
            except OperationalError as exc:
                session.rollback()
                if _is_sqlite_busy(exc):
                    raise ActionApprovalBusy(
                        "Case database is busy; action result was not recorded."
                    ) from exc
                raise
            except Exception:
                session.rollback()
                raise
        try:
            mirror_existing_audit_event(case_dir, result_audit_id)
        except Exception as exc:
            raise ActionApprovalOutcomeUnknown(
                "action_approval_result_audit_mirror_failed",
                approval_id,
                "Action result committed, but Audit mirroring failed.",
            ) from exc
        return {
            "approval": _approval_payload(
                record,
                result_command_id=command_id,
                result_evidence_id=evidence_id,
            ),
            "already_recorded": already_recorded,
            "audit_refs": _audit_refs(record),
        }

    def get(self, *, case_id: str, approval_id: str) -> dict[str, Any]:
        approval_id = _approval_identifier(approval_id)
        with case_read_only_session(self._runtime, case_id) as session:
            record = self._load_verified(
                session,
                case_id=case_id,
                approval_id=approval_id,
            )
            result_refs = _result_refs_from_verified_record(session, record)
            record = _detached(record)
        return {
            "approval": _approval_payload(record, **result_refs),
            "audit_refs": _audit_refs(record),
            "operator_label_is_self_declared": True,
            "operator_label_is_authenticated_identity": False,
        }

    def list(self, *, case_id: str, limit: int = 20) -> dict[str, Any]:
        bounded_limit = max(1, min(int(limit), MAX_ACTION_APPROVAL_LIST_ITEMS))
        with case_read_only_session(self._runtime, case_id) as session:
            records = list(
                session.exec(
                    select(ActionApprovalRecord)
                    .where(ActionApprovalRecord.case_id == case_id)
                    .order_by(
                        ActionApprovalRecord.created_at.desc(),
                        ActionApprovalRecord.approval_id.desc(),
                    )
                    .limit(bounded_limit)
                ).all()
            )
        approvals: list[dict[str, Any]] = []
        invalid_count = 0
        orphaned_count = 0
        for candidate in records:
            try:
                with case_read_only_session(self._runtime, case_id) as session:
                    verified = self._load_verified(
                        session,
                        case_id=case_id,
                        approval_id=candidate.approval_id,
                    )
                    result_refs = _result_refs_from_verified_record(
                        session,
                        verified,
                    )
                    approvals.append(
                        _approval_payload(_detached(verified), **result_refs)
                    )
            except ActionApprovalOrphaned:
                orphaned_count += 1
                approvals.append(
                    {
                        "schema_version": ACTION_APPROVAL_SCHEMA_VERSION,
                        "approval_id": candidate.approval_id,
                        "status": "orphaned",
                        "source_type": candidate.source_type,
                        "source_ref": candidate.source_ref,
                        "workflow_security_state": True,
                        "confirmed_fact": False,
                        "diagnostic": "source_authority_missing",
                    }
                )
            except ActionApprovalError:
                invalid_count += 1
        return {
            "schema_version": ACTION_APPROVAL_SCHEMA_VERSION,
            "case_id": case_id,
            "approvals": approvals,
            "invalid_count": invalid_count,
            "orphaned_count": orphaned_count,
            "operator_label_is_self_declared": True,
            "operator_label_is_authenticated_identity": False,
            "confirmed_fact": False,
        }

    def _load_verified(
        self,
        session: Session,
        *,
        case_id: str,
        approval_id: str,
    ) -> ActionApprovalRecord:
        self._require_home()
        record = session.get(ActionApprovalRecord, approval_id)
        if record is None or record.case_id != case_id:
            raise ActionApprovalValidationError(
                "action_approval_not_found",
                "Action Approval was not found in the current Case.",
            )
        action = _record_action(record)
        self._validate_action_identity(
            action,
            source_type=record.source_type,
            tool_name=record.tool_name,
        )
        if (
            record.policy_version != ACTION_POLICY_VERSION
            or record.policy_profile != ActionPolicyProfile.COMMERCIAL_5A.value
            or record.action_digest != action_digest(action)
            or record.action_json != canonical_json(action)
            or record.target != action["target"]
            or record.purpose != action["purpose"]
            or _record_list(record.evidence_ids_json, "Evidence")
            != action["evidence_ids"]
            or _record_list(record.task_ids_json, "Task") != action["task_ids"]
            or record.status not in {"pending", "approved", "rejected", "consumed"}
            or record.risk_tier
            not in {ActionRiskTier.STATE_CHANGE.value, ActionRiskTier.CRITICAL.value}
            or any(
                item not in {category.value for category in ActionRiskCategory}
                for item in _record_list(
                    record.risk_categories_json,
                    "Risk category",
                )
            )
        ):
            raise ActionApprovalConflict(
                "Action Approval durable authority is inconsistent or tampered."
            )
        self._validate_source(
            session,
            case_id=case_id,
            source_type=record.source_type,
            source_ref=record.source_ref,
            source_run_id=record.source_run_id,
            source_tool_call_id=record.source_tool_call_id,
            tool_name=record.tool_name,
            action=action,
            request_phase=False,
        )
        self._validate_refs(
            session,
            case_id,
            action["evidence_ids"],
            action["task_ids"],
            orphan=True,
        )
        request_audit = session.get(AuditEventRecord, record.request_audit_id)
        if not _audit_matches(
            request_audit,
            case_id=case_id,
            action_type=ACTION_APPROVAL_REQUESTED,
            target=approval_id,
            details=_request_audit_details(record),
        ):
            raise ActionApprovalConflict(
                "Action Approval request Audit authority conflicts."
            )
        if record.status != "pending":
            if (
                record.status in {"approved", "rejected"}
                and not record.resolve_audit_id
            ):
                raise ActionApprovalConflict(
                    "Resolved Action Approval is missing its Audit authority."
                )
        if record.resolve_audit_id:
            resolve_audit = session.get(
                AuditEventRecord,
                record.resolve_audit_id,
            )
            if not _audit_matches(
                resolve_audit,
                case_id=case_id,
                action_type=ACTION_APPROVAL_RESOLVED,
                target=approval_id,
                details=_resolve_audit_details(record),
            ):
                raise ActionApprovalConflict(
                    "Action Approval resolution Audit authority conflicts."
                )
        if record.status == "consumed":
            if (
                not record.consume_audit_id
                or not record.consuming_source_ref
                or record.consumed_at is None
            ):
                raise ActionApprovalConflict(
                    "Consumed Action Approval is missing authority fields."
                )
            if record.source_type == "runtime":
                self._validate_consuming_runtime_source(
                    session,
                    case_id=case_id,
                    consuming_source_ref=record.consuming_source_ref,
                    tool_name=record.tool_name,
                    action=action,
                    require_running=False,
                )
            consume_audit = session.get(
                AuditEventRecord,
                record.consume_audit_id,
            )
            if not _audit_matches(
                consume_audit,
                case_id=case_id,
                action_type=ACTION_APPROVAL_CONSUMED,
                target=approval_id,
                details=_consume_audit_details(record),
            ):
                raise ActionApprovalConflict(
                    "Action Approval consume Audit authority conflicts."
                )
        if record.result_audit_id:
            result_audit = session.get(
                AuditEventRecord,
                record.result_audit_id,
            )
            if result_audit is None:
                raise ActionApprovalConflict(
                    "Action Approval result Audit authority is missing."
                )
            try:
                result_details = json.loads(result_audit.details_json)
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                raise ActionApprovalConflict(
                    "Action Approval result Audit is invalid."
                ) from exc
            if not _audit_matches(
                result_audit,
                case_id=case_id,
                action_type=ACTION_APPROVAL_RESULT_RECORDED,
                target=approval_id,
                details=result_details,
            ) or not _result_audit_core_matches(record, result_details):
                raise ActionApprovalConflict(
                    "Action Approval result Audit authority conflicts."
                )
            command_id = result_details.get("command_id", "")
            evidence_id = result_details.get("evidence_id", "")
            if type(command_id) is not str or type(evidence_id) is not str:
                raise ActionApprovalConflict(
                    "Action Approval result references are invalid."
                )
            try:
                self._validate_result_refs(
                    session,
                    case_id=case_id,
                    command_id=command_id,
                    evidence_id=evidence_id,
                )
            except ActionApprovalValidationError as exc:
                raise ActionApprovalOrphaned(
                    "Action Approval result authority is missing."
                ) from exc
        return record

    def _validate_source(
        self,
        session: Session,
        *,
        case_id: str,
        source_type: str,
        source_ref: str,
        source_run_id: str,
        source_tool_call_id: str,
        tool_name: str,
        action: Mapping[str, Any],
        request_phase: bool,
    ) -> None:
        if source_type != "runtime":
            if source_run_id or source_tool_call_id:
                raise ActionApprovalConflict(
                    "Non-Runtime Action Approval cannot claim Runtime authority."
                )
            return
        if (
            not source_run_id
            or not source_tool_call_id
            or source_ref != source_tool_call_id
        ):
            raise ActionApprovalConflict(
                "Runtime Action Approval source authority is incomplete."
            )
        run = session.get(InvestigationRunRecord, source_run_id)
        call = session.get(AgentToolCallRecord, source_tool_call_id)
        if run is None or call is None:
            raise ActionApprovalOrphaned(
                "Runtime Action Approval source Run or ToolCall is missing."
            )
        if (
            run.case_id != case_id
            or call.case_id != case_id
            or call.run_id != source_run_id
            or call.tool_name != tool_name
        ):
            raise ActionApprovalConflict(
                "Runtime Action Approval source authority conflicts."
            )
        if request_phase and call.status != "running":
            raise ActionApprovalConflict(
                "Runtime Action Approval requires a running durable ToolCall."
            )
        if sha256(call.input_json.encode("utf-8")).hexdigest() != call.input_sha256:
            raise ActionApprovalConflict(
                "Runtime ToolCall input authority is inconsistent."
            )
        try:
            input_value = json.loads(call.input_json)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ActionApprovalConflict(
                "Runtime ToolCall input authority is invalid."
            ) from exc
        if not isinstance(input_value, dict):
            raise ActionApprovalConflict(
                "Runtime ToolCall input authority is invalid."
            )
        if _runtime_input_action(input_value, action, tool_name) != action:
            raise ActionApprovalConflict(
                "Runtime ToolCall does not match the exact approved action."
            )

    def _validate_refs(
        self,
        session: Session,
        case_id: str,
        evidence_ids: list[str],
        task_ids: list[str],
        *,
        orphan: bool = False,
    ) -> None:
        if not evidence_ids and not task_ids:
            raise ActionApprovalValidationError(
                "action_approval_refs_required",
                "A high-risk action requires at least one current Case Evidence or Task reference.",
            )
        for evidence_id in evidence_ids:
            record = session.get(EvidenceRecord, evidence_id)
            if record is None or record.case_id != case_id:
                error = ActionApprovalOrphaned if orphan else ActionApprovalValidationError
                if orphan:
                    raise error(
                        "Action Approval Evidence authority is missing."
                    )
                raise error(
                    "action_approval_evidence_invalid",
                    "Action Approval Evidence must belong to the current Case.",
                )
        for task_id in task_ids:
            record = session.get(TaskRecord, task_id)
            if record is None or record.case_id != case_id:
                error = ActionApprovalOrphaned if orphan else ActionApprovalValidationError
                if orphan:
                    raise error(
                        "Action Approval Task authority is missing."
                    )
                raise error(
                    "action_approval_task_invalid",
                    "Action Approval Task must belong to the current Case.",
                )

    def _validate_action_identity(
        self,
        action: Mapping[str, Any],
        *,
        source_type: str,
        tool_name: str,
    ) -> None:
        if (
            action["policy_version"] != ACTION_POLICY_VERSION
            or action["policy_profile"]
            != ActionPolicyProfile.COMMERCIAL_5A.value
            or action["origin"] != source_type
            or action["tool_name"] != tool_name
        ):
            raise ActionApprovalConflict(
                "Action identity does not match the current Policy authority."
            )

    def _validate_result_refs(
        self,
        session: Session,
        *,
        case_id: str,
        command_id: str,
        evidence_id: str,
    ) -> None:
        if command_id:
            command = session.get(CommandRecord, command_id)
            if command is None or command.case_id != case_id:
                raise ActionApprovalValidationError(
                    "action_approval_result_ref_invalid",
                    "Action result Command must belong to the current Case.",
                )
        if evidence_id:
            evidence = session.get(EvidenceRecord, evidence_id)
            if evidence is None or evidence.case_id != case_id:
                raise ActionApprovalValidationError(
                    "action_approval_result_ref_invalid",
                    "Action result Evidence must belong to the current Case.",
                )

    def _validate_consuming_runtime_source(
        self,
        session: Session,
        *,
        case_id: str,
        consuming_source_ref: str,
        tool_name: str,
        action: Mapping[str, Any],
        require_running: bool,
    ) -> None:
        call = session.get(AgentToolCallRecord, consuming_source_ref)
        if call is None:
            raise ActionApprovalOrphaned(
                "Consuming Runtime ToolCall authority is missing."
            )
        if (
            call.case_id != case_id
            or call.tool_name != tool_name
            or (require_running and call.status != "running")
        ):
            raise ActionApprovalConflict(
                "Consuming Runtime ToolCall authority conflicts."
            )
        if sha256(call.input_json.encode("utf-8")).hexdigest() != call.input_sha256:
            raise ActionApprovalConflict(
                "Consuming Runtime ToolCall input authority is inconsistent."
            )
        try:
            input_value = json.loads(call.input_json)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ActionApprovalConflict(
                "Consuming Runtime ToolCall input authority is invalid."
            ) from exc
        if not isinstance(input_value, dict):
            raise ActionApprovalConflict(
                "Consuming Runtime ToolCall input authority is invalid."
            )
        if _runtime_input_action(input_value, action, tool_name) != action:
            raise ActionApprovalConflict(
                "Consuming Runtime ToolCall does not match the exact approved action."
            )

    def _ensure_audit(
        self,
        session: Session,
        *,
        audit_id: str,
        case_id: str,
        action_type: str,
        target: str,
        details: Mapping[str, Any],
        created_at: datetime | None,
    ) -> None:
        if created_at is None:
            raise ActionApprovalConflict(
                "Action Approval Audit timestamp is missing."
            )
        existing = session.get(AuditEventRecord, audit_id)
        if existing is None:
            session.add(
                AuditEventRecord(
                    audit_id=audit_id,
                    case_id=case_id,
                    action_type=action_type,
                    target=target,
                    details_json=canonical_json(dict(details)),
                    created_at=created_at,
                )
            )
        elif not _audit_matches(
            existing,
            case_id=case_id,
            action_type=action_type,
            target=target,
            details=details,
        ):
            raise ActionApprovalConflict(
                "Deterministic Action Approval Audit conflicts."
            )

    def _reject_secrets(
        self,
        value: Mapping[str, Any],
        secret_values: tuple[str, ...],
    ) -> None:
        configured = get_minimax_api_key_values(self._runtime.config_dir)
        values = tuple(dict.fromkeys((*configured, *secret_values)))
        if contains_runtime_secret_value(
            canonical_json(dict(value)),
            secret_values=values,
        ):
            raise ActionApprovalValidationError(
                "runtime_secret_input",
                "Action Approval input contains a protected system secret.",
            )

    def _require_home(self) -> None:
        if (
            Path(self._runtime.traceusb_home).resolve(strict=False)
            != self._authority_home
        ):
            raise ActionApprovalConflict(
                "Action Approval TRACEUSB_HOME authority changed."
            )


def _canonical_action(value: Mapping[str, Any]) -> dict[str, Any]:
    expected = {
        "policy_version",
        "policy_profile",
        "tool_name",
        "origin",
        "command_text",
        "shell_type",
        "timeout_seconds",
        "cwd_rel",
        "target",
        "purpose",
        "evidence_ids",
        "task_ids",
    }
    if not isinstance(value, Mapping) or set(value) != expected:
        raise ActionApprovalValidationError(
            "action_approval_action_invalid",
            "Action Approval action has an invalid shape.",
        )
    return build_windows_action(
        policy_profile=value["policy_profile"],
        tool_name=value["tool_name"],
        origin=value["origin"],
        command_text=value["command_text"],
        shell_type=value["shell_type"],
        timeout_seconds=value["timeout_seconds"],
        cwd_rel=value["cwd_rel"],
        target=value["target"],
        purpose=value["purpose"],
        evidence_ids=value["evidence_ids"],
        task_ids=value["task_ids"],
    )


def _runtime_input_action(
    input_value: Mapping[str, Any],
    action: Mapping[str, Any],
    tool_name: str,
) -> dict[str, Any]:
    try:
        return build_windows_action(
            policy_profile=action["policy_profile"],
            tool_name=tool_name,
            origin="runtime",
            command_text=input_value.get("command_text"),
            shell_type=input_value.get("shell_type"),
            timeout_seconds=input_value.get("timeout_seconds"),
            cwd_rel=action["cwd_rel"],
            target=input_value.get("target"),
            purpose=input_value.get("purpose"),
            evidence_ids=input_value.get("evidence_ids"),
            task_ids=input_value.get("task_ids"),
        )
    except (ActionApprovalValidationError, KeyError, TypeError) as exc:
        raise ActionApprovalConflict(
            "Runtime ToolCall input authority is invalid."
        ) from exc


def _validate_assessment(
    assessment: ActionRiskAssessment,
    action: Mapping[str, Any],
) -> None:
    expected = assess_windows_command(
        action["command_text"],
        action["shell_type"],
    )
    if (
        not isinstance(assessment, ActionRiskAssessment)
        or assessment.policy_version != ACTION_POLICY_VERSION
        or assessment.risk_tier is ActionRiskTier.AUTO_COLLECT
        or assessment.automatic_allowed
        or not assessment.risk_summary.strip()
        or assessment != expected
    ):
        raise ActionApprovalValidationError(
            "action_approval_risk_invalid",
            "Action Approval requires a non-automatic current Policy assessment.",
        )
    if any(
        not isinstance(item, ActionRiskCategory)
        for item in assessment.risk_categories
    ):
        raise ActionApprovalValidationError(
            "action_approval_risk_invalid",
            "Action Approval risk categories are invalid.",
        )


def _approval_payload(
    record: ActionApprovalRecord,
    *,
    result_command_id: str = "",
    result_evidence_id: str = "",
) -> dict[str, Any]:
    status = record.status
    expired = (
        status == "approved"
        and record.approval_expires_at is not None
        and _as_utc(record.approval_expires_at) <= utc_now()
    )
    return {
        "schema_version": ACTION_APPROVAL_SCHEMA_VERSION,
        "approval_id": record.approval_id,
        "case_id": record.case_id,
        "source_type": record.source_type,
        "source_ref": record.source_ref,
        "source_run_id": record.source_run_id,
        "source_tool_call_id": record.source_tool_call_id,
        "tool_name": record.tool_name,
        "policy_version": record.policy_version,
        "policy_profile": record.policy_profile,
        "action_digest": record.action_digest,
        "action": _record_action(record),
        "target": record.target,
        "purpose": record.purpose,
        "risk_tier": record.risk_tier,
        "risk_categories": _record_list(
            record.risk_categories_json,
            "Risk category",
        ),
        "risk_summary": record.risk_summary,
        "evidence_ids": _record_list(record.evidence_ids_json, "Evidence"),
        "task_ids": _record_list(record.task_ids_json, "Task"),
        "status": "expired" if expired else status,
        "durable_status": status,
        "expired": expired,
        "operator_label": record.operator_label,
        "operator_label_is_self_declared": True,
        "operator_label_is_authenticated_identity": False,
        "decision_note": record.decision_note,
        "request_audit_id": record.request_audit_id,
        "resolve_audit_id": record.resolve_audit_id,
        "consume_audit_id": record.consume_audit_id,
        "result_audit_id": record.result_audit_id,
        "consuming_source_ref": record.consuming_source_ref,
        "result_status": record.result_status,
        "result_command_id": result_command_id,
        "result_evidence_id": result_evidence_id,
        "created_at": _iso(record.created_at),
        "resolved_at": _iso(record.resolved_at),
        "approval_expires_at": _iso(record.approval_expires_at),
        "consumed_at": _iso(record.consumed_at),
        "result_at": _iso(record.result_at),
        "one_action": True,
        "one_use": True,
        "ttl_seconds": int(ACTION_APPROVAL_TTL.total_seconds()),
        "workflow_security_state": True,
        "confirmed_fact": False,
    }


def _result_refs_from_verified_record(
    session: Session,
    record: ActionApprovalRecord,
) -> dict[str, str]:
    if not record.result_audit_id:
        return {
            "result_command_id": "",
            "result_evidence_id": "",
        }
    audit = session.get(AuditEventRecord, record.result_audit_id)
    if audit is None:
        raise ActionApprovalConflict(
            "Action Approval result Audit authority is missing."
        )
    try:
        details = json.loads(audit.details_json)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ActionApprovalConflict(
            "Action Approval result Audit is invalid."
        ) from exc
    command_id = details.get("command_id", "")
    evidence_id = details.get("evidence_id", "")
    if type(command_id) is not str or type(evidence_id) is not str:
        raise ActionApprovalConflict(
            "Action Approval result references are invalid."
        )
    return {
        "result_command_id": command_id,
        "result_evidence_id": evidence_id,
    }


def _request_audit_details(record: ActionApprovalRecord) -> dict[str, Any]:
    action = _record_action(record)
    return {
        "schema_version": ACTION_APPROVAL_SCHEMA_VERSION,
        "approval_id": record.approval_id,
        "case_id": record.case_id,
        "policy_version": record.policy_version,
        "policy_profile": record.policy_profile,
        "action_digest": record.action_digest,
        "action_summary": {
            "tool_name": record.tool_name,
            "shell_type": action["shell_type"],
            "command_preview": action["command_text"][:500],
            "timeout_seconds": action["timeout_seconds"],
            "cwd_rel": action["cwd_rel"],
        },
        "target": record.target,
        "purpose": record.purpose,
        "risk_tier": record.risk_tier,
        "risk_categories": _record_list(
            record.risk_categories_json,
            "Risk category",
        ),
        "risk_summary": record.risk_summary,
        "evidence_ids": _record_list(record.evidence_ids_json, "Evidence"),
        "task_ids": _record_list(record.task_ids_json, "Task"),
        "source_type": record.source_type,
        "source_ref": record.source_ref,
        "source_run_id": record.source_run_id,
        "source_tool_call_id": record.source_tool_call_id,
        "created_at": _iso(record.created_at),
        "workflow_security_state": True,
        "confirmed_fact": False,
    }


def _resolve_audit_details(record: ActionApprovalRecord) -> dict[str, Any]:
    return {
        "schema_version": ACTION_APPROVAL_SCHEMA_VERSION,
        "approval_id": record.approval_id,
        "case_id": record.case_id,
        "policy_version": record.policy_version,
        "policy_profile": record.policy_profile,
        "action_digest": record.action_digest,
        "decision": record.status if record.status != "consumed" else "approved",
        "operator_label": record.operator_label,
        "operator_label_is_self_declared": True,
        "operator_label_is_authenticated_identity": False,
        "decision_note": record.decision_note,
        "resolved_at": _iso(record.resolved_at),
        "approval_expires_at": _iso(record.approval_expires_at),
        "workflow_security_state": True,
        "confirmed_fact": False,
    }


def _consume_audit_details(record: ActionApprovalRecord) -> dict[str, Any]:
    return {
        "schema_version": ACTION_APPROVAL_SCHEMA_VERSION,
        "approval_id": record.approval_id,
        "case_id": record.case_id,
        "policy_version": record.policy_version,
        "policy_profile": record.policy_profile,
        "action_digest": record.action_digest,
        "source_type": record.source_type,
        "source_ref": record.source_ref,
        "consuming_source_ref": record.consuming_source_ref,
        "consumed_at": _iso(record.consumed_at),
        "one_use": True,
        "workflow_security_state": True,
        "confirmed_fact": False,
    }


def _result_audit_details(
    record: ActionApprovalRecord,
    *,
    command_id: str,
    evidence_id: str,
) -> dict[str, Any]:
    return {
        "schema_version": ACTION_APPROVAL_SCHEMA_VERSION,
        "approval_id": record.approval_id,
        "case_id": record.case_id,
        "policy_version": record.policy_version,
        "policy_profile": record.policy_profile,
        "action_digest": record.action_digest,
        "consuming_source_ref": record.consuming_source_ref,
        "result_status": record.result_status,
        "command_id": command_id,
        "evidence_id": evidence_id,
        "result_at": _iso(record.result_at),
        "workflow_security_state": True,
        "confirmed_fact": False,
    }


def _result_audit_core_matches(
    record: ActionApprovalRecord,
    details: Mapping[str, Any],
) -> bool:
    return all(
        details.get(key) == expected
        for key, expected in {
            "schema_version": ACTION_APPROVAL_SCHEMA_VERSION,
            "approval_id": record.approval_id,
            "case_id": record.case_id,
            "policy_version": record.policy_version,
            "policy_profile": record.policy_profile,
            "action_digest": record.action_digest,
            "consuming_source_ref": record.consuming_source_ref,
            "result_status": record.result_status,
            "result_at": _iso(record.result_at),
            "workflow_security_state": True,
            "confirmed_fact": False,
        }.items()
    )


def _require_same_request(
    actual: ActionApprovalRecord,
    expected: ActionApprovalRecord,
) -> None:
    ignored = {
        "created_at",
        "status",
        "operator_label",
        "decision_note",
        "resolve_audit_id",
        "consume_audit_id",
        "result_audit_id",
        "consuming_source_ref",
        "result_status",
        "resolved_at",
        "approval_expires_at",
        "consumed_at",
        "result_at",
    }
    actual_value = actual.model_dump()
    expected_value = expected.model_dump()
    if any(
        actual_value[key] != expected_value[key]
        for key in expected_value
        if key not in ignored
    ):
        raise ActionApprovalConflict(
            "Deterministic Action Approval request conflicts with durable authority."
        )


def _record_action(record: ActionApprovalRecord) -> dict[str, Any]:
    try:
        value = json.loads(record.action_json)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ActionApprovalConflict(
            "Action Approval action JSON is invalid."
        ) from exc
    try:
        return _canonical_action(value)
    except ActionApprovalValidationError as exc:
        raise ActionApprovalConflict(
            "Action Approval action JSON is invalid."
        ) from exc


def _record_list(value: str, name: str) -> list[str]:
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ActionApprovalConflict(
            f"Action Approval {name} identity is invalid."
        ) from exc
    if (
        type(parsed) is not list
        or len(parsed) > MAX_ACTION_APPROVAL_REFS
        or any(type(item) is not str or not item for item in parsed)
        or parsed != sorted(set(parsed))
    ):
        raise ActionApprovalConflict(
            f"Action Approval {name} identity is invalid."
        )
    return parsed


def _identifiers(value: Sequence[str], name: str) -> list[str]:
    if (
        isinstance(value, (str, bytes))
        or not isinstance(value, Sequence)
        or len(value) > MAX_ACTION_APPROVAL_REFS
        or any(
            type(item) is not str or not item.strip() or len(item.strip()) > 256
            for item in value
        )
    ):
        raise ActionApprovalValidationError(
            "action_approval_refs_invalid",
            f"Action Approval {name} references are invalid.",
        )
    return sorted({item.strip() for item in value})


def _approval_id(
    *,
    case_id: str,
    source_type: str,
    source_ref: str,
    action_digest_value: str,
) -> str:
    digest = sha256(
        canonical_json(
            {
                "case_id": case_id,
                "source_type": source_type,
                "source_ref": source_ref,
                "action_digest": action_digest_value,
            }
        ).encode("utf-8")
    ).hexdigest()[:24].upper()
    return f"APRV-{digest}"


def _approval_identifier(value: Any) -> str:
    if (
        type(value) is not str
        or len(value) != 29
        or not value.startswith("APRV-")
        or any(character not in "0123456789ABCDEF" for character in value[5:])
    ):
        raise ActionApprovalValidationError(
            "action_approval_id_invalid",
            "Action Approval ID is invalid.",
        )
    return value


def _audit_id(stage: str, approval_id: str) -> str:
    return f"AUD-APRV-{stage}-{approval_id.removeprefix('APRV-')}"


def _source_type(value: Any) -> str:
    if type(value) is not str or value not in ACTION_APPROVAL_SOURCE_TYPES:
        raise ActionApprovalValidationError(
            "action_approval_source_invalid",
            "Action Approval source type is invalid.",
        )
    return value


def _decision(value: Any) -> str:
    if type(value) is not str or value not in ACTION_APPROVAL_DECISIONS:
        raise ActionApprovalValidationError(
            "action_approval_decision_invalid",
            "Action Approval decision must be approved or rejected.",
        )
    return value


def _policy_profile(value: ActionPolicyProfile | str) -> ActionPolicyProfile:
    try:
        return (
            value
            if isinstance(value, ActionPolicyProfile)
            else ActionPolicyProfile(value)
        )
    except (TypeError, ValueError) as exc:
        raise ActionApprovalValidationError(
            "action_approval_profile_invalid",
            "Action Approval Policy profile is invalid.",
        ) from exc


def _bounded_text(
    value: Any,
    name: str,
    *,
    maximum: int,
    allow_empty: bool = False,
    strip: bool = True,
) -> str:
    if type(value) is not str:
        raise ActionApprovalValidationError(
            "action_approval_input_invalid",
            f"Action Approval {name} must be text.",
        )
    normalized = value.strip() if strip else value
    if (
        (not allow_empty and not normalized)
        or len(normalized) > maximum
        or "\x00" in normalized
    ):
        raise ActionApprovalValidationError(
            "action_approval_input_invalid",
            f"Action Approval {name} is outside the allowed bound.",
        )
    return normalized


def _audit_matches(
    record: AuditEventRecord | None,
    *,
    case_id: str,
    action_type: str,
    target: str,
    details: Mapping[str, Any],
) -> bool:
    if record is None:
        return False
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


def _audit_refs(record: ActionApprovalRecord) -> list[str]:
    return [
        value
        for value in (
            record.request_audit_id,
            record.resolve_audit_id,
            record.consume_audit_id,
            record.result_audit_id,
        )
        if value
    ]


def _detached(record: ActionApprovalRecord) -> ActionApprovalRecord:
    return ActionApprovalRecord.model_validate(record.model_dump())


def _iso(value: datetime | None) -> str | None:
    return _as_utc(value).isoformat() if value is not None else None


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _begin_immediate(session: Session) -> None:
    session.connection().exec_driver_sql("PRAGMA busy_timeout = 250")
    session.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _is_sqlite_busy(error: OperationalError) -> bool:
    original = getattr(error, "orig", error)
    code = getattr(original, "sqlite_errorcode", None)
    if isinstance(code, int) and code & 0xFF in {5, 6}:
        return True
    message = str(original).lower()
    return "database is locked" in message or "database is busy" in message


__all__ = [
    "ACTION_APPROVAL_CONSUMED",
    "ACTION_APPROVAL_DECISIONS",
    "ACTION_APPROVAL_REQUESTED",
    "ACTION_APPROVAL_RESOLVED",
    "ACTION_APPROVAL_RESULT_RECORDED",
    "ACTION_APPROVAL_SCHEMA_VERSION",
    "ACTION_APPROVAL_SOURCE_TYPES",
    "ACTION_APPROVAL_TTL",
    "ActionApprovalBusy",
    "ActionApprovalConflict",
    "ActionApprovalError",
    "ActionApprovalOrphaned",
    "ActionApprovalOutcomeUnknown",
    "ActionApprovalService",
    "ActionApprovalValidationError",
    "action_digest",
    "build_windows_action",
]
