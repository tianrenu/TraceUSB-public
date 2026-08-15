import json
import os
import re
import subprocess
from threading import Event
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Sequence

from app.application.agent_runtime import contains_runtime_secret_value
from app.core.config import (
    ActionPolicyProfile,
    get_action_policy_profile,
    get_minimax_api_key_values,
)
from app.core.paths import RuntimePaths
from app.db.init_db import init_db
from app.db.models import CommandRecord, EvidenceRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.action_approvals import (
    ActionApprovalService,
    build_windows_action,
)
from app.services.action_policy import (
    assess_windows_command,
    requires_action_approval,
)
from app.services.cases import safe_case_dir, safe_case_managed_path, validate_case_id
from app.services.command_process import run_command_process


SAFE_COMMAND_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")
_SYSTEM_SECRET_ASSIGNMENT_BYTES = re.compile(
    rb"(?i)\b(?:MiniMax_API_KEY|TRACEUSB_MCP_[A-Za-z0-9_]+)"
    rb"\s*[:=]\s*(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s;,\r\n]+)"
)
_SYSTEM_SECRET_NAME_BYTES = re.compile(
    rb"(?i)\b(?:MiniMax_API_KEY|TRACEUSB_MCP_[A-Za-z0-9_]+)\b"
)


def _redact_system_secret_bytes(
    payload: bytes,
    secret_values: tuple[str, ...],
) -> bytes:
    """Remove only TraceUSB system secrets from otherwise raw command bytes."""

    redacted = bytes(payload)
    for secret in sorted(set(secret_values), key=len, reverse=True):
        for encoding in ("utf-8", "utf-16-le", "utf-16-be"):
            encoded = secret.encode(encoding, errors="ignore")
            if encoded:
                redacted = redacted.replace(encoded, "[secret]".encode(encoding))
    redacted = _SYSTEM_SECRET_ASSIGNMENT_BYTES.sub(b"[secret]", redacted)
    redacted = _SYSTEM_SECRET_NAME_BYTES.sub(b"[secret]", redacted)
    return redacted


def _protected_secret_values(
    runtime: RuntimePaths,
    *,
    supplied: tuple[str, ...],
    retained: tuple[str, ...] = (),
) -> tuple[str, ...]:
    configured_secrets = get_minimax_api_key_values(runtime.config_dir)
    return tuple(
        dict.fromkeys(
            value
            for value in (*retained, *configured_secrets, *supplied)
            if type(value) is str and value
        )
    )


@dataclass(frozen=True)
class CommandResult:
    command_id: str
    case_id: str
    command_text: str
    shell_type: str
    traceusb_home_abs: str
    case_dir_abs: str
    cwd_abs: str
    cwd_rel: str
    stdout_abs_path: str
    stderr_abs_path: str
    stdout_rel_path: str
    stderr_rel_path: str
    evidence_abs_path: str
    evidence_rel_path: str
    output_sha256: str
    exit_code: int | None
    started_at: str
    finished_at: str
    evidence_id: str
    disposition: str = "completed"
    audit_id: str = ""
    policy_approval_id: str = ""
    policy_audit_ids: tuple[str, ...] = ()


class CommandExecutionUncertain(RuntimeError):
    def __init__(self, disposition: str, result: CommandResult):
        self.disposition = disposition
        self.result = result
        super().__init__(
            "Command execution was interrupted after side effects may have started."
        )


@dataclass(frozen=True, slots=True)
class CommandPolicyContext:
    source_type: str
    source_ref: str
    source_run_id: str = ""
    source_tool_call_id: str = ""
    target: str = ""
    purpose: str = ""
    evidence_ids: tuple[str, ...] = ()
    task_ids: tuple[str, ...] = ()
    policy_approval_id: str = ""


class CommandActionApprovalRequired(RuntimeError):
    def __init__(self, approval: dict, audit_refs: Sequence[str]):
        self.approval = dict(approval)
        self.audit_refs = tuple(audit_refs)
        super().__init__(
            f"Action Approval {self.approval.get('approval_id', '')} is required."
        )


class CommandPolicyExecutionUnknown(RuntimeError):
    def __init__(self, approval_id: str):
        self.approval_id = approval_id
        super().__init__(
            "Command outcome is unknown after Action Approval consumption; "
            "do not retry automatically."
        )


class CommandPolicyContextInvalid(ValueError):
    """Commercial 5A command input lacks a safe approval authority context."""


def execute_command(
    runtime: RuntimePaths,
    case_id: str,
    command_id: str,
    command_text: str,
    shell_type: str = "powershell",
    cwd: str | Path | None = None,
    timeout_seconds: int = 120,
    task_id: str | None = None,
    generated_by: str = "ai_direct_command",
    prompt_context_id: str | None = None,
    evidence_id: str | None = None,
    secret_values: tuple[str, ...] = (),
    cancellation: Event | None = None,
    policy_context: CommandPolicyContext | None = None,
) -> CommandResult:
    profile = get_action_policy_profile(runtime.config_dir)
    assessment = assess_windows_command(command_text, shell_type)
    if (
        profile is ActionPolicyProfile.COMMERCIAL_5A
        and generated_by == "windows_quick_triage"
        and not assessment.vetted_collection_id.startswith("quick_triage.")
    ):
        raise CommandPolicyContextInvalid(
            "Windows Quick Triage command does not match its reviewed collection digest."
        )
    if not requires_action_approval(profile, assessment):
        return _execute_command_unchecked(
            runtime=runtime,
            case_id=case_id,
            command_id=command_id,
            command_text=command_text,
            shell_type=shell_type,
            cwd=cwd,
            timeout_seconds=timeout_seconds,
            task_id=task_id,
            generated_by=generated_by,
            prompt_context_id=prompt_context_id,
            evidence_id=evidence_id,
            secret_values=secret_values,
            cancellation=cancellation,
        )

    if profile is not ActionPolicyProfile.COMMERCIAL_5A:
        raise RuntimeError("Unsupported Action Policy profile.")
    context = _require_policy_context(policy_context)
    normalized_shell = _normalize_shell(shell_type)
    _validate_command_id(command_id)
    case_dir = safe_case_dir(runtime, case_id)
    _require_existing_case_dir(case_dir)
    cwd_path = _resolve_cwd(case_dir, cwd)
    try:
        cwd_rel = runtime.rel_to_home(cwd_path).as_posix()
    except ValueError as exc:
        raise CommandPolicyContextInvalid(
            "commercial_5a requires cwd to remain under TRACEUSB_HOME."
        ) from exc
    action = build_windows_action(
        policy_profile=profile,
        tool_name="windows_command_execute",
        origin=context.source_type,
        command_text=command_text,
        shell_type=normalized_shell,
        timeout_seconds=timeout_seconds,
        cwd_rel=cwd_rel,
        target=context.target,
        purpose=context.purpose,
        evidence_ids=context.evidence_ids,
        task_ids=context.task_ids,
    )
    approvals = ActionApprovalService(runtime)
    if not context.policy_approval_id:
        requested = approvals.request(
            case_id=case_id,
            source_type=context.source_type,
            source_ref=context.source_ref,
            source_run_id=context.source_run_id,
            source_tool_call_id=context.source_tool_call_id,
            tool_name="windows_command_execute",
            action=action,
            assessment=assessment,
            secret_values=secret_values,
        )
        raise CommandActionApprovalRequired(
            requested["approval"],
            requested["audit_refs"],
        )

    consumed = approvals.consume(
        case_id=case_id,
        approval_id=context.policy_approval_id,
        consuming_source_type=context.source_type,
        consuming_source_ref=context.source_ref,
        action=action,
        secret_values=secret_values,
    )
    approval_id = consumed["approval"]["approval_id"]
    try:
        result = _execute_command_unchecked(
            runtime=runtime,
            case_id=case_id,
            command_id=command_id,
            command_text=command_text,
            shell_type=normalized_shell,
            cwd=cwd_path,
            timeout_seconds=timeout_seconds,
            task_id=task_id,
            generated_by=generated_by,
            prompt_context_id=prompt_context_id,
            evidence_id=evidence_id,
            secret_values=secret_values,
            cancellation=cancellation,
        )
    except CommandExecutionUncertain as exc:
        result = _attach_policy_authority(
            exc.result,
            approval_id=approval_id,
            audit_refs=consumed["audit_refs"],
        )
        try:
            recorded = approvals.record_result(
                case_id=case_id,
                approval_id=approval_id,
                consuming_source_ref=context.source_ref,
                result_status="outcome_unknown",
                command_id=result.command_id,
                evidence_id=result.evidence_id,
                secret_values=secret_values,
            )
            result = _attach_policy_authority(
                result,
                approval_id=approval_id,
                audit_refs=recorded["audit_refs"],
            )
        except Exception:
            pass
        raise CommandExecutionUncertain(
            "outcome_unknown",
            replace(result, disposition="outcome_unknown"),
        ) from exc
    except Exception as exc:
        try:
            approvals.record_result(
                case_id=case_id,
                approval_id=approval_id,
                consuming_source_ref=context.source_ref,
                result_status="outcome_unknown",
                secret_values=secret_values,
            )
        except Exception:
            pass
        raise CommandPolicyExecutionUnknown(approval_id) from exc

    try:
        recorded = approvals.record_result(
            case_id=case_id,
            approval_id=approval_id,
            consuming_source_ref=context.source_ref,
            result_status="completed",
            command_id=result.command_id,
            evidence_id=result.evidence_id,
            secret_values=secret_values,
        )
    except Exception as exc:
        uncertain = _attach_policy_authority(
            replace(result, disposition="outcome_unknown"),
            approval_id=approval_id,
            audit_refs=consumed["audit_refs"],
        )
        raise CommandExecutionUncertain("outcome_unknown", uncertain) from exc
    return _attach_policy_authority(
        result,
        approval_id=approval_id,
        audit_refs=recorded["audit_refs"],
    )


def _execute_command_unchecked(
    runtime: RuntimePaths,
    case_id: str,
    command_id: str,
    command_text: str,
    shell_type: str = "powershell",
    cwd: str | Path | None = None,
    timeout_seconds: int = 120,
    task_id: str | None = None,
    generated_by: str = "ai_direct_command",
    prompt_context_id: str | None = None,
    evidence_id: str | None = None,
    secret_values: tuple[str, ...] = (),
    cancellation: Event | None = None,
) -> CommandResult:
    normalized_shell = _normalize_shell(shell_type)
    _validate_command_id(command_id)
    protected_secrets = _protected_secret_values(
        runtime,
        supplied=secret_values,
    )
    if contains_runtime_secret_value(
        command_text,
        secret_values=protected_secrets,
    ):
        raise ValueError("Command text contains a protected runtime secret.")
    invocation = _build_invocation(command_text, normalized_shell)

    case_date = validate_case_id(case_id)
    case_dir = safe_case_dir(runtime, case_id)
    _require_existing_case_dir(case_dir)
    cwd_path = _resolve_cwd(case_dir, cwd)

    command_dir = safe_case_managed_path(runtime, case_id, "evidence/commands")
    command_dir.mkdir(parents=True, exist_ok=True)
    command_dir, stdout_path, stderr_path, evidence_path = _command_output_paths(
        runtime,
        case_id,
        command_id,
    )
    _ensure_output_targets_available(stdout_path, stderr_path, evidence_path)

    started_at = _utc_now_iso()
    if cancellation is None:
        completed = subprocess.run(
            invocation,
            cwd=str(cwd_path),
            capture_output=True,
            timeout=timeout_seconds,
            env=_command_environment(),
        )
        disposition = "completed"
    else:
        process_result = run_command_process(
            invocation,
            cwd=cwd_path,
            environment=_command_environment(),
            timeout_seconds=timeout_seconds,
            cancellation=cancellation,
        )
        completed = subprocess.CompletedProcess(
            invocation,
            process_result.return_code,
            process_result.stdout,
            process_result.stderr,
        )
        disposition = (
            "cancelled"
            if process_result.cancelled
            else "timed_out"
            if process_result.timed_out
            else "completed"
        )
    finished_at = _utc_now_iso()

    protected_secrets = _protected_secret_values(
        runtime,
        supplied=secret_values,
        retained=protected_secrets,
    )
    if contains_runtime_secret_value(
        command_text,
        secret_values=protected_secrets,
    ):
        raise ValueError(
            "Command text became protected after a runtime secret rotation."
        )

    # A full-access command may itself change the Case directory tree. Recheck
    # every system-managed target after the child exits and before writing any
    # captured bytes or durable records.
    post_command_paths = _command_output_paths(runtime, case_id, command_id)
    if post_command_paths != (command_dir, stdout_path, stderr_path, evidence_path):
        raise ValueError("Command output path changed during command execution.")
    _ensure_output_targets_available(stdout_path, stderr_path, evidence_path)

    stdout_bytes = _redact_system_secret_bytes(completed.stdout, protected_secrets)
    stderr_bytes = _redact_system_secret_bytes(completed.stderr, protected_secrets)
    stdout_path.write_bytes(stdout_bytes)
    stderr_path.write_bytes(stderr_bytes)

    stdout_rel_path = runtime.rel_to_home(stdout_path).as_posix()
    stderr_rel_path = runtime.rel_to_home(stderr_path).as_posix()
    evidence_rel_path = runtime.rel_to_home(evidence_path).as_posix()
    resolved_evidence_id = evidence_id or f"EV-{case_date}-CMD-{command_id}"

    evidence_record = {
        "command_id": command_id,
        "case_id": case_id,
        "task_id": task_id,
        "generated_by": generated_by,
        "prompt_context_id": prompt_context_id,
        "command_text": command_text,
        "shell_type": normalized_shell,
        "cwd_abs": str(cwd_path),
        "cwd_rel": _rel_to_home_or_empty(runtime, cwd_path),
        "traceusb_home_abs": str(runtime.traceusb_home),
        "case_dir_abs": str(case_dir),
        "stdout_abs_path": str(stdout_path),
        "stderr_abs_path": str(stderr_path),
        "stdout_rel_path": stdout_rel_path,
        "stderr_rel_path": stderr_rel_path,
        "evidence_abs_path": str(evidence_path),
        "evidence_rel_path": evidence_rel_path,
        "exit_code": completed.returncode if disposition == "completed" else None,
        "started_at": started_at,
        "finished_at": finished_at,
        "evidence_id": resolved_evidence_id,
        "disposition": disposition,
    }
    output_sha256 = _output_sha256(stdout_path, stderr_path, evidence_record)
    evidence_record = {**evidence_record, "output_sha256": output_sha256}
    _write_json(evidence_path, evidence_record)

    result = CommandResult(
        command_id=command_id,
        case_id=case_id,
        command_text=command_text,
        shell_type=normalized_shell,
        traceusb_home_abs=str(runtime.traceusb_home),
        case_dir_abs=str(case_dir),
        cwd_abs=str(cwd_path),
        cwd_rel=evidence_record["cwd_rel"],
        stdout_abs_path=str(stdout_path),
        stderr_abs_path=str(stderr_path),
        stdout_rel_path=stdout_rel_path,
        stderr_rel_path=stderr_rel_path,
        evidence_abs_path=str(evidence_path),
        evidence_rel_path=evidence_rel_path,
        output_sha256=output_sha256,
        exit_code=completed.returncode if disposition == "completed" else None,
        started_at=started_at,
        finished_at=finished_at,
        evidence_id=resolved_evidence_id,
        disposition=disposition,
    )
    init_db(case_dir / "case.db")
    with create_session(case_dir / "case.db") as session:
        command_record = session.get(CommandRecord, command_id)
        started_at_dt = datetime.fromisoformat(started_at)
        finished_at_dt = datetime.fromisoformat(finished_at)
        if command_record is None:
            session.add(
                CommandRecord(
                    command_id=command_id,
                    case_id=case_id,
                    task_id=task_id,
                    generated_by=generated_by,
                    prompt_context_id=prompt_context_id,
                    command_text=command_text,
                    shell_type=normalized_shell,
                    cwd_abs=str(cwd_path),
                    cwd_rel=evidence_record["cwd_rel"],
                    traceusb_home_abs=str(runtime.traceusb_home),
                    case_dir_abs=str(case_dir),
                    stdout_abs_path=str(stdout_path),
                    stderr_abs_path=str(stderr_path),
                    stdout_rel_path=stdout_rel_path,
                    stderr_rel_path=stderr_rel_path,
                    evidence_abs_path=str(evidence_path),
                    evidence_rel_path=evidence_rel_path,
                    output_sha256=output_sha256,
                    exit_code=(completed.returncode if disposition == "completed" else None),
                    started_at=started_at_dt,
                    finished_at=finished_at_dt,
                    evidence_id=resolved_evidence_id,
                )
            )
        else:
            command_record.case_id = case_id
            command_record.task_id = task_id
            command_record.generated_by = generated_by
            command_record.prompt_context_id = prompt_context_id
            command_record.command_text = command_text
            command_record.shell_type = normalized_shell
            command_record.cwd_abs = str(cwd_path)
            command_record.cwd_rel = evidence_record["cwd_rel"]
            command_record.traceusb_home_abs = str(runtime.traceusb_home)
            command_record.case_dir_abs = str(case_dir)
            command_record.stdout_abs_path = str(stdout_path)
            command_record.stderr_abs_path = str(stderr_path)
            command_record.stdout_rel_path = stdout_rel_path
            command_record.stderr_rel_path = stderr_rel_path
            command_record.evidence_abs_path = str(evidence_path)
            command_record.evidence_rel_path = evidence_rel_path
            command_record.output_sha256 = output_sha256
            command_record.exit_code = (
                completed.returncode if disposition == "completed" else None
            )
            command_record.started_at = started_at_dt
            command_record.finished_at = finished_at_dt
            command_record.evidence_id = resolved_evidence_id
            session.add(command_record)

        evidence_db_record = session.get(EvidenceRecord, resolved_evidence_id)
        if evidence_db_record is None:
            session.add(
                EvidenceRecord(
                    evidence_id=resolved_evidence_id,
                    case_id=case_id,
                    source_type="command_output",
                    original_filename=evidence_path.name,
                    stored_abs_path=str(evidence_path),
                    stored_rel_path=evidence_rel_path,
                    sha256=output_sha256,
                    size=evidence_path.stat().st_size,
                    parser_status="pending",
                    related_task_id=task_id,
                    related_command_id=command_id,
                    notes=json.dumps(
                        {
                            "stdout_abs_path": str(stdout_path),
                            "stderr_abs_path": str(stderr_path),
                            "stdout_rel_path": stdout_rel_path,
                            "stderr_rel_path": stderr_rel_path,
                            "output_sha256": output_sha256,
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                )
            )
        else:
            evidence_db_record.case_id = case_id
            evidence_db_record.source_type = "command_output"
            evidence_db_record.original_filename = evidence_path.name
            evidence_db_record.stored_abs_path = str(evidence_path)
            evidence_db_record.stored_rel_path = evidence_rel_path
            evidence_db_record.sha256 = output_sha256
            evidence_db_record.size = evidence_path.stat().st_size
            evidence_db_record.parser_status = evidence_db_record.parser_status or "pending"
            evidence_db_record.related_task_id = task_id
            evidence_db_record.related_command_id = command_id
            evidence_db_record.notes = json.dumps(
                {
                    "stdout_abs_path": str(stdout_path),
                    "stderr_abs_path": str(stderr_path),
                    "stdout_rel_path": stdout_rel_path,
                    "stderr_rel_path": stderr_rel_path,
                    "output_sha256": output_sha256,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            session.add(evidence_db_record)
        session.commit()
    audit_details = {
        **asdict(result),
        "task_id": task_id,
        "generated_by": generated_by,
        "prompt_context_id": prompt_context_id,
    }
    audit_details.pop("audit_id", None)
    audit_id = append_audit_event(
        case_dir,
        "command.finished" if disposition == "completed" else "command.interrupted",
        audit_details,
    )
    durable_result = replace(result, audit_id=audit_id or "")
    if disposition != "completed":
        raise CommandExecutionUncertain(disposition, durable_result)
    return durable_result


def _require_policy_context(
    value: CommandPolicyContext | None,
) -> CommandPolicyContext:
    if not isinstance(value, CommandPolicyContext):
        raise CommandPolicyContextInvalid(
            "commercial_5a requires explicit Command Policy context."
        )
    if (
        not value.source_type
        or not value.source_ref
        or not value.target.strip()
        or not value.purpose.strip()
        or (not value.evidence_ids and not value.task_ids)
    ):
        raise CommandPolicyContextInvalid(
            "commercial_5a high-risk action requires source, target, purpose, "
            "and at least one current Case Evidence or Task reference."
        )
    return value


def _attach_policy_authority(
    result: CommandResult,
    *,
    approval_id: str,
    audit_refs: Sequence[str],
) -> CommandResult:
    return replace(
        result,
        policy_approval_id=approval_id,
        policy_audit_ids=tuple(audit_refs),
    )


def _build_invocation(command_text: str, shell_type: str) -> list[str]:
    normalized_shell = _normalize_shell(shell_type)
    if normalized_shell == "powershell":
        return [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            command_text,
        ]
    if normalized_shell == "cmd":
        return ["cmd", "/c", command_text]
    raise ValueError(f"Unsupported shell_type: {shell_type}")


def _normalize_shell(shell_type: str) -> str:
    normalized = shell_type.lower()
    if normalized not in {"powershell", "cmd"}:
        raise ValueError(f"Unsupported shell_type: {shell_type}")
    return normalized


def _validate_command_id(command_id: str) -> None:
    if command_id in {".", ".."}:
        raise ValueError("command_id must not be '.' or '..'.")
    if "/" in command_id or "\\" in command_id:
        raise ValueError("command_id must not contain path separators.")
    if not SAFE_COMMAND_ID_PATTERN.fullmatch(command_id):
        raise ValueError("command_id contains unsupported characters.")


def _require_existing_case_dir(case_dir: Path) -> None:
    if not case_dir.exists():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir}")
    if not case_dir.is_dir():
        raise NotADirectoryError(f"Case path is not a directory: {case_dir}")


def _command_output_paths(
    runtime: RuntimePaths,
    case_id: str,
    command_id: str,
) -> tuple[Path, Path, Path, Path]:
    command_dir = safe_case_managed_path(runtime, case_id, "evidence/commands")
    stdout_path = safe_case_managed_path(
        runtime,
        case_id,
        Path("evidence/commands") / f"{command_id}.stdout.txt",
    )
    stderr_path = safe_case_managed_path(
        runtime,
        case_id,
        Path("evidence/commands") / f"{command_id}.stderr.txt",
    )
    evidence_path = safe_case_managed_path(
        runtime,
        case_id,
        Path("evidence/commands") / f"{command_id}.evidence.json",
    )
    return command_dir, stdout_path, stderr_path, evidence_path


def _ensure_output_targets_available(*paths: Path) -> None:
    for path in paths:
        if os.path.lexists(path):
            raise FileExistsError(f"Command output already exists: {path}")


def _resolve_cwd(case_dir: Path, cwd: str | Path | None) -> Path:
    cwd_path = case_dir if cwd is None else Path(cwd)
    resolved = cwd_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"cwd does not exist: {resolved}")
    if not resolved.is_dir():
        raise NotADirectoryError(f"cwd is not a directory: {resolved}")
    return resolved


def _rel_to_home_or_empty(runtime: RuntimePaths, abs_path: Path) -> str:
    try:
        return runtime.rel_to_home(abs_path).as_posix()
    except ValueError:
        return ""


def _output_sha256(stdout_path: Path, stderr_path: Path, evidence_without_hash: dict) -> str:
    canonical_evidence = json.dumps(
        evidence_without_hash,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256(stdout_path.read_bytes() + stderr_path.read_bytes() + canonical_evidence).hexdigest()


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )


def _command_environment() -> dict[str, str]:
    blocked_exact = {"minimax_api_key"}
    return {
        key: value
        for key, value in os.environ.items()
        if key.lower() not in blocked_exact and not key.upper().startswith("TRACEUSB_MCP_")
    }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
