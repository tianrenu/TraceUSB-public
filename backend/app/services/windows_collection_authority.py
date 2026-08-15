from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Protocol, TypeVar

from app.core.paths import RuntimePaths
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    InvestigationRunRecord,
    InvestigationStepRecord,
)
from app.db.session import create_session
from app.domain.investigation_runs import (
    PlannerMode,
    RunStatus,
    StepStatus,
    ToolCallStatus,
    ToolCategory,
    ToolOutcome,
)
from app.services.audit import mirror_existing_audit_event
from app.services.cases import safe_case_dir, safe_case_managed_path
from app.services.command_executor import CommandResult
from app.services.evidence_gate import EvidenceGate


class FixedWindowsCollectorProfile(Protocol):
    collector: str
    command_text: str


ErrorT = TypeVar("ErrorT", bound=RuntimeError)


def validate_runtime_collection_authority(
    *,
    db_path: Path,
    case_id: str,
    run_id: str,
    tool_call_id: str,
    tool_name: str,
    error_type: type[ErrorT],
    error_code: str,
    label: str,
) -> None:
    with create_session(db_path) as session:
        run = session.get(InvestigationRunRecord, run_id)
        call = session.get(AgentToolCallRecord, tool_call_id)
        step = (
            session.get(InvestigationStepRecord, call.step_id)
            if call is not None
            else None
        )
    if (
        run is None
        or run.case_id != case_id
        or run.status != RunStatus.RUNNING.value
        or run.planner_mode != PlannerMode.CODEX_RUNTIME.value
        or call is None
        or call.case_id != case_id
        or call.run_id != run_id
        or call.tool_name != tool_name
        or call.tool_version != "1.0.0"
        or call.category != ToolCategory.COMMAND.value
        or call.status != ToolCallStatus.RUNNING.value
        or call.input_json != "{}"
        or step is None
        or step.case_id != case_id
        or step.run_id != run_id
        or step.step_id != call.step_id
        or step.tool_name != tool_name
        or step.tool_version != "1.0.0"
        or step.arguments_json != "{}"
        or step.status != StepStatus.RUNNING.value
    ):
        raise error_type(
            error_code,
            (
                f"{label} requires the matching running current-Case "
                "Runtime Run, Step, and ToolCall."
            ),
        )


def validate_completed_collection_command(
    *,
    runtime: RuntimePaths,
    case_id: str,
    tool_call_id: str,
    profile: FixedWindowsCollectorProfile,
    expected_command_id: str,
    command: CommandResult,
    generated_by: str,
    outcome_type: type[ErrorT],
) -> None:
    if (
        command.command_id != expected_command_id
        or command.case_id != case_id
        or command.command_text != profile.command_text
        or command.shell_type != "powershell"
        or command.disposition != "completed"
        or type(command.exit_code) is not int
        or not command.evidence_id
        or not command.audit_id
        or not is_sha256(command.output_sha256)
    ):
        raise outcome_type("Collector Command result identity is incomplete.")

    db_path = safe_case_dir(runtime, case_id) / "case.db"
    with create_session(db_path) as session:
        command_record = session.get(CommandRecord, expected_command_id)
        evidence_record = session.get(EvidenceRecord, command.evidence_id)
        audit_record = session.get(AuditEventRecord, command.audit_id)
    if (
        command_record is None
        or evidence_record is None
        or audit_record is None
    ):
        raise outcome_type(
            "Collector Command authority is missing from the current Case."
        )

    result_paths = (
        (
            command.stdout_abs_path,
            command.stdout_rel_path,
            command_record.stdout_abs_path,
            command_record.stdout_rel_path,
        ),
        (
            command.stderr_abs_path,
            command.stderr_rel_path,
            command_record.stderr_abs_path,
            command_record.stderr_rel_path,
        ),
        (
            command.evidence_abs_path,
            command.evidence_rel_path,
            command_record.evidence_abs_path,
            command_record.evidence_rel_path,
        ),
    )
    if any(
        result_abs != stored_abs
        or result_rel != stored_rel
        or not is_current_case_managed_file(
            runtime,
            case_id,
            result_abs,
            result_rel,
        )
        for result_abs, result_rel, stored_abs, stored_rel in result_paths
    ):
        raise outcome_type(
            "Collector Command paths are not canonical current-Case paths."
        )

    try:
        command_evidence_size = Path(command.evidence_abs_path).stat().st_size
    except OSError as exc:
        raise outcome_type(
            "Collector Command Evidence file is unavailable."
        ) from exc
    if (
        command_record.case_id != case_id
        or command_record.generated_by != generated_by
        or command_record.prompt_context_id != tool_call_id
        or command_record.command_text != profile.command_text
        or command_record.shell_type != "powershell"
        or command_record.evidence_id != command.evidence_id
        or command_record.output_sha256 != command.output_sha256
        or command_record.exit_code != command.exit_code
        or evidence_record.case_id != case_id
        or evidence_record.source_type != "command_output"
        or evidence_record.related_command_id != expected_command_id
        or evidence_record.stored_abs_path != command.evidence_abs_path
        or evidence_record.stored_rel_path != command.evidence_rel_path
        or evidence_record.sha256 != command.output_sha256
        or evidence_record.size != command_evidence_size
        or audit_record.case_id != case_id
        or audit_record.action_type != "command.finished"
        or audit_record.target != expected_command_id
    ):
        raise outcome_type(
            "Collector Command durable authority does not match its result."
        )

    try:
        audit_details = json.loads(
            audit_record.details_json,
            object_pairs_hook=unique_json_object,
        )
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise outcome_type(
            "Collector Command Audit details are invalid."
        ) from exc
    expected_audit_values = {
        "case_id": case_id,
        "command_id": expected_command_id,
        "command_text": profile.command_text,
        "shell_type": "powershell",
        "evidence_id": command.evidence_id,
        "output_sha256": command.output_sha256,
        "exit_code": command.exit_code,
        "disposition": "completed",
        "generated_by": generated_by,
        "prompt_context_id": tool_call_id,
        "stdout_rel_path": command.stdout_rel_path,
        "stderr_rel_path": command.stderr_rel_path,
        "evidence_rel_path": command.evidence_rel_path,
    }
    if type(audit_details) is not dict or any(
        audit_details.get(key) != value
        for key, value in expected_audit_values.items()
    ):
        raise outcome_type(
            "Collector Command Audit authority does not match its result."
        )

    gate = EvidenceGate(runtime).evaluate(
        case_id,
        tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            evidence_refs=[command.evidence_id],
        ),
    )
    if gate.warnings or gate.evidence_refs != [command.evidence_id]:
        raise outcome_type(
            "Collector Command Evidence failed the current-Case integrity gate."
        )
    try:
        mirror_existing_audit_event(
            safe_case_dir(runtime, case_id),
            command.audit_id,
        )
    except Exception as exc:
        raise outcome_type(
            "Collector Command Audit mirror cannot be proven."
        ) from exc


def validate_stored_collection_command(
    *,
    runtime: RuntimePaths,
    case_id: str,
    tool_call_id: str,
    profile: FixedWindowsCollectorProfile,
    expected_command_id: str,
    expected_command_evidence_id: str,
    expected_command_audit_id: str,
    expected_error_code: str,
    command_record: CommandRecord | None,
    generated_by: str,
    outcome_type: type[ErrorT],
) -> bool:
    if not expected_command_id:
        return command_record is None
    if command_record is None:
        return False
    if (
        command_record.command_id != expected_command_id
        or command_record.case_id != case_id
        or command_record.generated_by != generated_by
        or command_record.prompt_context_id != tool_call_id
        or command_record.command_text != profile.command_text
        or command_record.shell_type != "powershell"
        or command_record.evidence_id != expected_command_evidence_id
        or not is_sha256(command_record.output_sha256)
        or (
            not expected_error_code
            and command_record.exit_code != 0
        )
        or (
            expected_error_code == "collector_command_failed"
            and (
                type(command_record.exit_code) is not int
                or command_record.exit_code == 0
            )
        )
        or (
            expected_error_code
            in {"collector_output_invalid", "collector_host_mismatch"}
            and command_record.exit_code != 0
        )
    ):
        return False

    db_path = safe_case_dir(runtime, case_id) / "case.db"
    with create_session(db_path) as session:
        evidence_record = session.get(
            EvidenceRecord,
            expected_command_evidence_id,
        )
        audit_record = session.get(
            AuditEventRecord,
            expected_command_audit_id,
        )
    if (
        evidence_record is None
        or evidence_record.case_id != case_id
        or evidence_record.source_type != "command_output"
        or evidence_record.related_command_id != expected_command_id
        or evidence_record.sha256 != command_record.output_sha256
        or audit_record is None
        or audit_record.case_id != case_id
        or audit_record.action_type != "command.finished"
        or audit_record.target != expected_command_id
    ):
        return False
    try:
        path = runtime.abs_from_rel(evidence_record.stored_rel_path)
        audit_details = json.loads(
            audit_record.details_json,
            object_pairs_hook=unique_json_object,
        )
        gate = EvidenceGate(runtime).evaluate(
            case_id,
            tool_call_id,
            ToolOutcome(
                status=ToolCallStatus.COMPLETED,
                evidence_refs=[evidence_record.evidence_id],
            ),
        )
    except Exception:
        return False
    if (
        not is_current_case_managed_file(
            runtime,
            case_id,
            str(path),
            evidence_record.stored_rel_path,
        )
        or path.stat().st_size != evidence_record.size
        or gate.warnings
        or gate.evidence_refs != [evidence_record.evidence_id]
        or type(audit_details) is not dict
    ):
        return False
    expected_audit_values = {
        "case_id": case_id,
        "command_id": expected_command_id,
        "command_text": profile.command_text,
        "shell_type": "powershell",
        "evidence_id": expected_command_evidence_id,
        "output_sha256": command_record.output_sha256,
        "exit_code": command_record.exit_code,
        "disposition": "completed",
        "generated_by": generated_by,
        "prompt_context_id": tool_call_id,
        "stdout_rel_path": command_record.stdout_rel_path,
        "stderr_rel_path": command_record.stderr_rel_path,
        "evidence_rel_path": command_record.evidence_rel_path,
    }
    if any(
        audit_details.get(key) != value
        for key, value in expected_audit_values.items()
    ):
        return False
    try:
        mirror_existing_audit_event(
            safe_case_dir(runtime, case_id),
            audit_record.audit_id,
        )
    except Exception as exc:
        raise outcome_type(
            "Adopted collector Command Audit mirror cannot be proven."
        ) from exc
    return True


def is_current_case_managed_file(
    runtime: RuntimePaths,
    case_id: str,
    abs_path: str,
    rel_path: str,
) -> bool:
    try:
        current = runtime.abs_from_rel(rel_path)
        case_dir = safe_case_dir(runtime, case_id)
        relative = current.relative_to(case_dir)
        canonical = safe_case_managed_path(runtime, case_id, relative)
    except (OSError, RuntimeError, ValueError):
        return False
    return canonical == Path(abs_path) and canonical.is_file()


def validate_existing_evidence_file(
    runtime: RuntimePaths,
    case_id: str,
    path: Path,
    stored_rel_path: str,
    expected_sha256: str,
    expected_size: int,
) -> bool:
    try:
        expected = runtime.abs_from_rel(stored_rel_path)
        canonical = safe_case_managed_path(
            runtime,
            case_id,
            expected.relative_to(safe_case_dir(runtime, case_id)),
        )
    except (OSError, RuntimeError, ValueError):
        return False
    return (
        canonical == path
        and path.is_file()
        and path.stat().st_size == expected_size
        and sha256_file(path) == expected_sha256
    )


def sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_sha256(value: Any) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def bounded_identifier(value: Any) -> bool:
    return (
        type(value) is str
        and 1 <= len(value) <= 256
        and all(ord(char) >= 32 for char in value)
    )


def unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


__all__ = [
    "FixedWindowsCollectorProfile",
    "bounded_identifier",
    "is_current_case_managed_file",
    "is_sha256",
    "sha256_file",
    "unique_json_object",
    "validate_completed_collection_command",
    "validate_existing_evidence_file",
    "validate_runtime_collection_authority",
    "validate_stored_collection_command",
]
