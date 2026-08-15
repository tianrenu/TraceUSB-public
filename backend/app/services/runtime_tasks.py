from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping

from app.application.agent_runtime import contains_runtime_secret_value
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, TaskRecord, utc_now
from app.db.session import create_session
from app.domain.investigation_runs import (
    ToolCallStatus,
    ToolCategory,
    ToolOutcome,
    canonical_json,
)
from app.services.audit import mirror_existing_audit_event
from app.services.cases import safe_case_dir
from app.services.evidence_gate import EvidenceGate
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.tasks import BLOCKING_STATUSES, task_record_to_dict


RUNTIME_TASK_SOURCE = "codex_runtime"
RUNTIME_TASK_CREATE = "task_create"
RUNTIME_TASK_BLOCK = "task_block"
RUNTIME_TASK_RESUME = "task_resume"
RUNTIME_TASK_TRANSITION = "task_transition"
RUNTIME_TASK_ACTIONS = {
    RUNTIME_TASK_CREATE: "agent.task.created",
    RUNTIME_TASK_BLOCK: "agent.task.blocked",
    RUNTIME_TASK_RESUME: "agent.task.resumed",
    RUNTIME_TASK_TRANSITION: "agent.task.transitioned",
}
CREATE_STATUSES = {"ready", *BLOCKING_STATUSES}
BLOCK_FROM_STATUSES = {"ready", "in_progress"}
RESUME_TO_STATUSES = {"ready", "in_progress"}
LIFECYCLE_TO_STATUSES = {"in_progress", "completed", "failed", "excluded"}
TERMINAL_TASK_STATUSES = {"completed", "excluded"}


class RuntimeTaskError(RuntimeError):
    """Base failure for server-bound Runtime Task mutations."""


class RuntimeTaskValidationError(RuntimeTaskError):
    """A Task mutation was rejected before any side effect."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class RuntimeTaskConflict(RuntimeTaskError):
    """Deterministic Task or Audit state conflicts with the requested mutation."""


class RuntimeTaskService:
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
            raise ValueError("Runtime Task authorities must share one TRACEUSB_HOME.")
        self._authority_home = homes.pop()

    def create(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        normalized = _plain_mapping(arguments)
        self._reject_secrets(normalized, secret_values)
        self._validate_context(
            case_id, run_id, tool_call_id, RUNTIME_TASK_CREATE, normalized
        )
        title = str(normalized["title"]).strip()
        if not title:
            raise RuntimeTaskValidationError(
                "task_title_required", "Task title must be nonempty."
            )
        status = str(normalized["initial_status"])
        if status not in CREATE_STATUSES:
            raise RuntimeTaskValidationError("task_status_invalid", "Invalid initial Task status.")
        blocker_reason = str(normalized.get("blocker_reason") or "").strip()
        if status in BLOCKING_STATUSES and not blocker_reason:
            raise RuntimeTaskValidationError(
                "blocker_reason_required", "Blocking Task requires blocker_reason."
            )
        if status not in BLOCKING_STATUSES:
            blocker_reason = ""
        evidence_id = _optional_text(normalized.get("related_evidence_id"))
        evidence_refs = self._validated_evidence_refs(
            case_id, tool_call_id, [evidence_id] if evidence_id else []
        )
        task_id, audit_id = _runtime_task_ids(
            case_id, run_id, tool_call_id, RUNTIME_TASK_CREATE
        )
        case_dir = safe_case_dir(self._runtime, case_id)
        db_path = case_dir / "case.db"
        with create_session(db_path) as session:
            try:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                existing_task = session.get(TaskRecord, task_id)
                existing_audit = session.get(AuditEventRecord, audit_id)
                if existing_task is not None or existing_audit is not None:
                    result = self._replay_create(
                        existing_task,
                        existing_audit,
                        case_id=case_id,
                        run_id=run_id,
                        tool_call_id=tool_call_id,
                        arguments=normalized,
                    )
                    session.commit()
                else:
                    now = utc_now()
                    record = TaskRecord(
                        task_id=task_id,
                        case_id=case_id,
                        title=title,
                        status=status,
                        priority=int(normalized["priority"]),
                        blocker_reason=blocker_reason,
                        related_evidence_id=evidence_id,
                        source=RUNTIME_TASK_SOURCE,
                        source_ref=tool_call_id,
                        created_at=now,
                        updated_at=now,
                    )
                    session.add(record)
                    session.flush()
                    task = task_record_to_dict(record)
                    details = _mutation_details(
                        case_id=case_id,
                        run_id=run_id,
                        tool_call_id=tool_call_id,
                        tool_name=RUNTIME_TASK_CREATE,
                        arguments=normalized,
                        task_before=None,
                        task_after=task,
                    )
                    session.add(
                        _audit_record(audit_id, case_id, task_id, RUNTIME_TASK_CREATE, details)
                    )
                    session.commit()
                    result = _result(task, audit_id, details, evidence_refs)
            except Exception:
                session.rollback()
                raise
        mirror_existing_audit_event(case_dir, audit_id)
        return result

    def block(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        return self._transition(
            case_id=case_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            tool_name=RUNTIME_TASK_BLOCK,
            arguments=arguments,
            secret_values=secret_values,
        )

    def resume(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        return self._transition(
            case_id=case_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            tool_name=RUNTIME_TASK_RESUME,
            arguments=arguments,
            secret_values=secret_values,
        )

    def transition_lifecycle(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        return self._transition(
            case_id=case_id,
            run_id=run_id,
            tool_call_id=tool_call_id,
            tool_name=RUNTIME_TASK_TRANSITION,
            arguments=arguments,
            secret_values=secret_values,
        )

    def _transition(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        tool_name: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...],
    ) -> dict[str, Any]:
        normalized = _plain_mapping(arguments)
        self._reject_secrets(normalized, secret_values)
        aggregate = self._validate_context(
            case_id, run_id, tool_call_id, tool_name, normalized
        )
        task_id = str(normalized["task_id"])
        evidence_refs: list[str] = []
        reason = ""
        if tool_name == RUNTIME_TASK_BLOCK:
            to_status = str(normalized["to_status"])
            if to_status not in BLOCKING_STATUSES:
                raise RuntimeTaskValidationError("task_status_invalid", "Invalid blocking status.")
            blocker_reason = str(normalized["blocker_reason"]).strip()
            if not blocker_reason:
                raise RuntimeTaskValidationError(
                    "blocker_reason_required", "Blocking Task requires blocker_reason."
                )
            new_evidence_id = None
        elif tool_name == RUNTIME_TASK_RESUME:
            to_status = str(normalized["to_status"])
            if to_status not in RESUME_TO_STATUSES:
                raise RuntimeTaskValidationError("task_status_invalid", "Invalid resume status.")
            blocker_reason = ""
            new_evidence_id = str(normalized["new_evidence_id"])
            evidence_refs = self._validated_evidence_refs(
                case_id, tool_call_id, [new_evidence_id]
            )
        else:
            to_status = str(normalized["to_status"])
            if to_status not in LIFECYCLE_TO_STATUSES:
                raise RuntimeTaskValidationError(
                    "task_status_invalid", "Invalid lifecycle Task status."
                )
            blocker_reason = ""
            new_evidence_id = None
            reason = str(normalized.get("reason") or "").strip()
            raw_evidence_ids = list(normalized.get("evidence_ids") or [])
            if len(raw_evidence_ids) != len(set(raw_evidence_ids)):
                raise RuntimeTaskValidationError(
                    "task_evidence_duplicate",
                    "Task lifecycle Evidence IDs must be unique.",
                )
            if to_status == "completed" and not raw_evidence_ids:
                raise RuntimeTaskValidationError(
                    "task_evidence_required",
                    "Completing a Task requires current Case Evidence.",
                )
            if to_status in {"failed", "excluded"} and not reason:
                raise RuntimeTaskValidationError(
                    "task_reason_required",
                    f"Task transition to {to_status} requires reason.",
                )
            if to_status == "excluded" and raw_evidence_ids:
                raise RuntimeTaskValidationError(
                    "task_evidence_not_allowed",
                    "Excluded Task transition does not accept Evidence.",
                )
            evidence_refs = self._validated_evidence_refs(
                case_id, tool_call_id, raw_evidence_ids
            )

        _, audit_id = _runtime_task_ids(case_id, run_id, tool_call_id, tool_name)
        case_dir = safe_case_dir(self._runtime, case_id)
        db_path = case_dir / "case.db"
        exclusion_source_outcome = None
        if tool_name == RUNTIME_TASK_TRANSITION and to_status == "excluded":
            with create_session(db_path) as read_session:
                exclusion_record = read_session.get(TaskRecord, task_id)
                exclusion_source_ref = (
                    exclusion_record.source_ref if exclusion_record is not None else ""
                )
            if any(
                item.tool_call_id == exclusion_source_ref
                and item.case_id == case_id
                and item.run_id == run_id
                and item.tool_name == RUNTIME_TASK_CREATE
                and item.status is ToolCallStatus.COMPLETED
                for item in aggregate.tool_calls
            ):
                exclusion_source_outcome = self._store.get_runtime_outcome(
                    case_id,
                    exclusion_source_ref,
                )
        with create_session(db_path) as session:
            try:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                record = session.get(TaskRecord, task_id)
                existing_audit = session.get(AuditEventRecord, audit_id)
                if existing_audit is not None:
                    result = self._replay_transition(
                        record,
                        existing_audit,
                        case_id=case_id,
                        run_id=run_id,
                        tool_call_id=tool_call_id,
                        tool_name=tool_name,
                        arguments=normalized,
                        evidence_refs=evidence_refs,
                    )
                    session.commit()
                else:
                    if record is None or record.case_id != case_id:
                        raise RuntimeTaskValidationError(
                            "task_not_found", "Task was not found in the current Case."
                        )
                    from_status = record.status
                    if tool_name == RUNTIME_TASK_BLOCK:
                        allowed_from = BLOCK_FROM_STATUSES
                    elif tool_name == RUNTIME_TASK_RESUME:
                        allowed_from = BLOCKING_STATUSES
                    else:
                        allowed_from = _lifecycle_from_statuses(to_status)
                        if from_status in TERMINAL_TASK_STATUSES:
                            raise RuntimeTaskValidationError(
                                "task_already_terminal",
                                f"Task is already terminal: {from_status}.",
                            )
                    if from_status not in allowed_from:
                        error_code = (
                            "task_status_changed"
                            if tool_name == RUNTIME_TASK_TRANSITION
                            else "task_transition_invalid"
                        )
                        raise RuntimeTaskValidationError(
                            error_code,
                            f"Task cannot transition from {from_status} using {tool_name}.",
                        )
                    if (
                        tool_name == RUNTIME_TASK_TRANSITION
                        and from_status == "failed"
                        and to_status == "in_progress"
                        and not reason
                    ):
                        raise RuntimeTaskValidationError(
                            "task_reason_required",
                            "Restarting a failed Task requires resolution reason.",
                        )
                    if (
                        tool_name == RUNTIME_TASK_TRANSITION
                        and to_status == "in_progress"
                        and from_status == "ready"
                        and evidence_refs
                    ):
                        raise RuntimeTaskValidationError(
                            "task_evidence_not_allowed",
                            "Starting a ready Task does not accept Evidence.",
                        )
                    if (
                        tool_name == RUNTIME_TASK_TRANSITION
                        and to_status == "excluded"
                    ):
                        _validate_current_run_exclusion(
                            record,
                            aggregate.tool_calls,
                            exclusion_source_outcome,
                            case_id=case_id,
                            run_id=run_id,
                        )
                    before = task_record_to_dict(record)
                    record.status = to_status
                    record.blocker_reason = blocker_reason
                    if new_evidence_id and not record.related_evidence_id:
                        record.related_evidence_id = new_evidence_id
                    if evidence_refs and not record.related_evidence_id:
                        record.related_evidence_id = evidence_refs[0]
                    record.updated_at = utc_now()
                    session.add(record)
                    session.flush()
                    after = task_record_to_dict(record)
                    details = _mutation_details(
                        case_id=case_id,
                        run_id=run_id,
                        tool_call_id=tool_call_id,
                        tool_name=tool_name,
                        arguments=normalized,
                        task_before=before,
                        task_after=after,
                    )
                    session.add(
                        _audit_record(audit_id, case_id, task_id, tool_name, details)
                    )
                    session.commit()
                    result = _result(after, audit_id, details, evidence_refs)
            except Exception:
                session.rollback()
                raise
        mirror_existing_audit_event(case_dir, audit_id)
        return result

    def _validate_context(
        self,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        tool_name: str,
        arguments: dict[str, Any],
    ):
        if Path(self._runtime.traceusb_home).resolve(strict=False) != self._authority_home:
            raise RuntimeTaskConflict("Runtime Task TRACEUSB_HOME authority changed.")
        aggregate = self._store.get_run(case_id, run_id)
        current = next(
            (item for item in aggregate.tool_calls if item.tool_call_id == tool_call_id),
            None,
        )
        if (
            aggregate.run.case_id != case_id
            or aggregate.run.run_id != run_id
            or current is None
            or current.case_id != case_id
            or current.run_id != run_id
            or current.tool_name != tool_name
            or current.category is not ToolCategory.WRITE_CASE
            or current.status is not ToolCallStatus.RUNNING
            or canonical_json(_normalized_context_input(tool_name, current.input))
            != canonical_json(arguments)
        ):
            raise RuntimeTaskConflict(
                "Task mutation requires the matching running durable ToolCall."
            )
        return aggregate

    def _validated_evidence_refs(
        self, case_id: str, tool_call_id: str, evidence_ids: list[str]
    ) -> list[str]:
        if not evidence_ids:
            return []
        gate = self._evidence_gate.evaluate(
            case_id,
            tool_call_id,
            ToolOutcome(status=ToolCallStatus.COMPLETED, evidence_refs=evidence_ids),
        )
        expected = sorted(set(evidence_ids))
        if sorted(gate.evidence_refs) != expected or gate.warnings:
            raise RuntimeTaskValidationError(
                "task_evidence_invalid",
                "Task Evidence did not pass the current Case integrity gate.",
            )
        return expected

    def _reject_secrets(
        self, arguments: Mapping[str, Any], secret_values: tuple[str, ...]
    ) -> None:
        configured = get_minimax_api_key_values(self._runtime.config_dir)
        values = tuple(dict.fromkeys((*configured, *secret_values)))
        if contains_runtime_secret_value(canonical_json(arguments), secret_values=values):
            raise RuntimeTaskValidationError(
                "runtime_secret_input", "Task input contains a protected system secret."
            )

    def _replay_create(
        self,
        task: TaskRecord | None,
        audit: AuditEventRecord | None,
        **identity: Any,
    ) -> dict[str, Any]:
        if task is None or audit is None:
            raise RuntimeTaskConflict("Deterministic Task create state is incomplete.")
        arguments = identity["arguments"]
        expected = {
            "case_id": identity["case_id"],
            "title": str(arguments["title"]).strip(),
            "status": str(arguments["initial_status"]),
            "priority": int(arguments["priority"]),
            "blocker_reason": (
                str(arguments.get("blocker_reason") or "").strip()
                if str(arguments["initial_status"]) in BLOCKING_STATUSES
                else ""
            ),
            "related_evidence_id": _optional_text(arguments.get("related_evidence_id")),
            "source": RUNTIME_TASK_SOURCE,
            "source_ref": identity["tool_call_id"],
        }
        projection = task_record_to_dict(task)
        if any(projection[key] != value for key, value in expected.items()):
            raise RuntimeTaskConflict("Deterministic Task identity conflicts with durable state.")
        return self._replay_result(audit, projection, identity, RUNTIME_TASK_CREATE)

    def _replay_transition(
        self,
        task: TaskRecord | None,
        audit: AuditEventRecord,
        *,
        evidence_refs: list[str],
        **identity: Any,
    ) -> dict[str, Any]:
        if task is None or task.case_id != identity["case_id"]:
            raise RuntimeTaskConflict("Deterministic Task transition target is missing.")
        result = self._replay_result(
            audit, task_record_to_dict(task), identity, identity["tool_name"]
        )
        result["evidence_refs"] = evidence_refs
        return result

    @staticmethod
    def _replay_result(
        audit: AuditEventRecord,
        task: dict[str, Any],
        identity: Mapping[str, Any],
        tool_name: str,
    ) -> dict[str, Any]:
        try:
            details = json.loads(audit.details_json)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise RuntimeTaskConflict("Deterministic Task Audit is invalid.") from exc
        expected_identity = {
            "case_id": identity["case_id"],
            "run_id": identity["run_id"],
            "tool_call_id": identity["tool_call_id"],
            "tool_name": tool_name,
            "arguments": identity["arguments"],
        }
        if (
            audit.case_id != identity["case_id"]
            or audit.action_type != RUNTIME_TASK_ACTIONS[tool_name]
            or audit.target != task["task_id"]
            or any(details.get(key) != value for key, value in expected_identity.items())
            or details.get("task_after") != task
        ):
            raise RuntimeTaskConflict("Deterministic Task Audit conflicts with durable state.")
        return _result(task, audit.audit_id, details, [])


def _runtime_task_ids(
    case_id: str, run_id: str, tool_call_id: str, tool_name: str
) -> tuple[str, str]:
    identity = {
        "case_id": case_id,
        "run_id": run_id,
        "tool_call_id": tool_call_id,
        "tool_name": tool_name,
    }
    digest = sha256(canonical_json(identity).encode("utf-8")).hexdigest()[:24].upper()
    return f"TASK-AGENT-{digest}", f"AUD-AGTASK-{digest}"


def _mutation_details(**values: Any) -> dict[str, Any]:
    return {"schema_version": "traceusb.runtime_task_mutation.v1", **values}


def _audit_record(
    audit_id: str,
    case_id: str,
    task_id: str,
    tool_name: str,
    details: dict[str, Any],
) -> AuditEventRecord:
    return AuditEventRecord(
        audit_id=audit_id,
        case_id=case_id,
        action_type=RUNTIME_TASK_ACTIONS[tool_name],
        target=task_id,
        details_json=canonical_json(details),
        created_at=utc_now(),
    )


def _result(
    task: dict[str, Any],
    audit_id: str,
    details: dict[str, Any],
    evidence_refs: list[str],
) -> dict[str, Any]:
    before = details.get("task_before")
    return {
        "task": task,
        "from_status": before.get("status") if isinstance(before, dict) else None,
        "to_status": task["status"],
        "audit_id": audit_id,
        "evidence_refs": evidence_refs,
    }


def _plain_mapping(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise RuntimeTaskValidationError("task_input_invalid", "Task input must be an object.")
    return json.loads(canonical_json(dict(value)))


def _normalized_context_input(tool_name: str, value: Mapping[str, Any]) -> dict[str, Any]:
    defaults: dict[str, Any]
    if tool_name == RUNTIME_TASK_CREATE:
        defaults = {
            "priority": 50,
            "initial_status": "ready",
            "blocker_reason": "",
            "related_evidence_id": None,
            "field_action": None,
        }
    elif tool_name == RUNTIME_TASK_BLOCK:
        defaults = {"note": ""}
    elif tool_name == RUNTIME_TASK_RESUME:
        defaults = {"to_status": "ready", "note": ""}
    elif tool_name == RUNTIME_TASK_TRANSITION:
        defaults = {"reason": "", "evidence_ids": []}
    else:
        return _plain_mapping(value)
    return _plain_mapping({**defaults, **dict(value)})


def _lifecycle_from_statuses(to_status: str) -> set[str]:
    return {
        "in_progress": {"ready", "failed"},
        "completed": {"in_progress"},
        "failed": {"in_progress"},
        "excluded": {"ready", *BLOCKING_STATUSES},
    }.get(to_status, set())


def _validate_current_run_exclusion(
    task: TaskRecord,
    tool_calls,
    source_outcome,
    *,
    case_id: str,
    run_id: str,
) -> None:
    source_ref = task.source_ref
    expected_task_id, _ = _runtime_task_ids(
        case_id,
        run_id,
        source_ref,
        RUNTIME_TASK_CREATE,
    )
    source_call = next(
        (
            item
            for item in tool_calls
            if item.tool_call_id == source_ref
            and item.case_id == case_id
            and item.run_id == run_id
            and item.tool_name == RUNTIME_TASK_CREATE
            and item.status is ToolCallStatus.COMPLETED
        ),
        None,
    )
    source_task = (
        source_outcome.details.get("task")
        if source_outcome is not None
        and source_outcome.status is ToolCallStatus.COMPLETED
        and isinstance(source_outcome.details, dict)
        else None
    )
    _, expected_audit_id = _runtime_task_ids(
        case_id,
        run_id,
        source_ref,
        RUNTIME_TASK_CREATE,
    )
    if (
        task.source != RUNTIME_TASK_SOURCE
        or not source_ref
        or task.task_id != expected_task_id
        or source_call is None
        or not isinstance(source_task, dict)
        or source_task.get("task_id") != task.task_id
        or source_task.get("case_id") != case_id
        or source_task.get("source") != RUNTIME_TASK_SOURCE
        or source_task.get("source_ref") != source_ref
        or source_outcome.details.get("source_tool_call_id") != source_ref
        or source_outcome.audit_refs != [expected_audit_id]
    ):
        raise RuntimeTaskValidationError(
            "task_exclusion_not_authorized",
            "Runtime may only exclude a Task created by the current Run.",
        )


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None


__all__ = [
    "RUNTIME_TASK_BLOCK",
    "RUNTIME_TASK_CREATE",
    "RUNTIME_TASK_RESUME",
    "RUNTIME_TASK_TRANSITION",
    "RuntimeTaskConflict",
    "RuntimeTaskService",
    "RuntimeTaskValidationError",
]
