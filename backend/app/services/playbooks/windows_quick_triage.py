from __future__ import annotations

import json
import re
import subprocess
import uuid
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.init_db import init_db
from app.db.models import EvidenceRecord, TaskRecord, utc_now
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.cases import safe_case_dir, validate_case_id
from app.services.command_executor import execute_command
from app.services.progress_notes import render_progress_note


CommandRunner = Callable[..., Any]


class WindowsQuickTriageNotFound(FileNotFoundError):
    """Raised when the requested case workspace or database cannot be used."""


@dataclass(frozen=True)
class QuickTriageStep:
    step_name: str
    shell_type: str
    command_text: str
    timeout_seconds: int = 120
    requires_admin: bool = False


WINDOWS_QUICK_TRIAGE_STEPS: tuple[QuickTriageStep, ...] = (
    QuickTriageStep(
        step_name="host-info",
        shell_type="cmd",
        command_text="hostname & ver & whoami /all & systeminfo",
        timeout_seconds=180,
    ),
    QuickTriageStep(
        step_name="network-config",
        shell_type="cmd",
        command_text="ipconfig /all & route print & netsh interface ip show dnsservers",
        timeout_seconds=120,
    ),
    QuickTriageStep(
        step_name="tcp-connections",
        shell_type="powershell",
        command_text=(
            "Get-NetTCPConnection | "
            "Select-Object LocalAddress,LocalPort,RemoteAddress,RemotePort,State,OwningProcess | "
            "ConvertTo-Json -Depth 3"
        ),
        timeout_seconds=120,
    ),
    QuickTriageStep(
        step_name="listening-ports",
        shell_type="cmd",
        command_text="netstat -ano",
        timeout_seconds=120,
    ),
    QuickTriageStep(
        step_name="processes",
        shell_type="powershell",
        command_text=(
            "Get-CimInstance Win32_Process | "
            "Select-Object ProcessId,ParentProcessId,Name,ExecutablePath,CommandLine | "
            "ConvertTo-Json -Depth 4"
        ),
        timeout_seconds=180,
    ),
    QuickTriageStep(
        step_name="services",
        shell_type="powershell",
        command_text=(
            "Get-CimInstance Win32_Service | "
            "Select-Object Name,DisplayName,State,StartMode,PathName,StartName | "
            "ConvertTo-Json -Depth 4"
        ),
        timeout_seconds=180,
    ),
    QuickTriageStep(
        step_name="startup-commands",
        shell_type="powershell",
        command_text=(
            "Get-CimInstance Win32_StartupCommand | "
            "Select-Object Name,Command,Location,User | ConvertTo-Json -Depth 4"
        ),
        timeout_seconds=120,
    ),
    QuickTriageStep(
        step_name="run-keys",
        shell_type="cmd",
        command_text=(
            'reg query "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /s & '
            'reg query "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /s & '
            'reg query "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce" /s & '
            'reg query "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce" /s'
        ),
        timeout_seconds=120,
    ),
    QuickTriageStep(
        step_name="scheduled-tasks",
        shell_type="cmd",
        command_text="schtasks /query /fo CSV /v",
        timeout_seconds=180,
    ),
    QuickTriageStep(
        step_name="security-log-summary",
        shell_type="powershell",
        command_text=(
            "Get-WinEvent -FilterHashtable @{LogName='Security'} -MaxEvents 80 | "
            "Select-Object TimeCreated,Id,ProviderName,LevelDisplayName,Message | "
            "ConvertTo-Json -Depth 4"
        ),
        timeout_seconds=180,
        requires_admin=True,
    ),
)


def run_windows_quick_triage(
    runtime: RuntimePaths,
    case_id: str,
    run_id: str | None = None,
    target_host: str | None = None,
    command_runner: CommandRunner = execute_command,
) -> dict[str, Any]:
    case_date = validate_case_id(case_id)
    case_dir, db_path = _require_case_db(runtime, case_id)
    resolved_run_id = _safe_run_id(run_id)
    started_at = _utc_now_iso()
    steps: list[dict[str, Any]] = []
    evidence_ids: list[str] = []

    for step_index, step in enumerate(WINDOWS_QUICK_TRIAGE_STEPS, start=1):
        command_id = f"QT-{resolved_run_id}-{step_index:02d}-{_safe_slug(step.step_name)}"
        try:
            command_result = command_runner(
                runtime=runtime,
                case_id=case_id,
                command_id=command_id,
                command_text=step.command_text,
                shell_type=step.shell_type,
                timeout_seconds=step.timeout_seconds,
                generated_by="windows_quick_triage",
                prompt_context_id=resolved_run_id,
            )
            result_payload = _command_result_payload(command_result)
            evidence_id = str(result_payload.get("evidence_id") or "")
            if evidence_id:
                evidence_ids.append(evidence_id)
            command_payload = {
                "step_index": step_index,
                "step_name": step.step_name,
                "command_id": command_id,
                "shell_type": step.shell_type,
                "command_text": step.command_text,
                "requires_admin": step.requires_admin,
                "status": "completed",
                "exit_code": result_payload.get("exit_code"),
                "evidence_id": evidence_id,
                "stdout_rel_path": result_payload.get("stdout_rel_path", ""),
                "stderr_rel_path": result_payload.get("stderr_rel_path", ""),
                "evidence_rel_path": result_payload.get("evidence_rel_path", ""),
                "output_sha256": result_payload.get("output_sha256", ""),
            }
            steps.append(command_payload)
        except subprocess.TimeoutExpired as exc:
            steps.append(
                _failed_step_payload(
                    step_index=step_index,
                    step=step,
                    command_id=command_id,
                    status="timeout",
                    error=f"Command timed out after {exc.timeout} seconds.",
                )
            )
        except Exception as exc:
            steps.append(
                _failed_step_payload(
                    step_index=step_index,
                    step=step,
                    command_id=command_id,
                    status="failed",
                    error=str(exc),
                )
            )

    finished_at = _utc_now_iso()
    manifest_evidence_id = f"EV-{case_date}-QT-{resolved_run_id}"
    status = "completed" if all(step["status"] == "completed" for step in steps) else "partial"
    progress_note = _render_triage_progress_note(
        target_host=target_host,
        status=status,
        steps=steps,
        evidence_ids=evidence_ids,
    )
    manifest = {
        "playbook_id": "windows_quick_triage",
        "run_id": resolved_run_id,
        "case_id": case_id,
        "target_host": target_host or "",
        "status": status,
        "started_at": started_at,
        "finished_at": finished_at,
        "traceusb_home_abs": str(runtime.traceusb_home),
        "case_dir_abs": str(case_dir),
        "commands": steps,
        "evidence_ids": evidence_ids,
        "progress_note": progress_note,
    }
    manifest_record = _write_manifest_evidence(
        runtime=runtime,
        case_dir=case_dir,
        db_path=db_path,
        case_id=case_id,
        evidence_id=manifest_evidence_id,
        run_id=resolved_run_id,
        manifest=manifest,
    )
    completed_task_ids = _complete_host_triage_tasks(
        case_dir=case_dir,
        case_id=case_id,
        target_host=target_host,
        manifest_evidence_id=manifest_evidence_id,
    )
    summary = _triage_summary(status, steps, len(evidence_ids), manifest_evidence_id)
    response = {
        "run_id": resolved_run_id,
        "case_id": case_id,
        "target_host": target_host or "",
        "status": status,
        "started_at": started_at,
        "finished_at": finished_at,
        "commands": steps,
        "steps": steps,
        "manifest_evidence_id": manifest_evidence_id,
        "manifest_abs_path": manifest_record["stored_abs_path"],
        "manifest_rel_path": manifest_record["stored_rel_path"],
        "manifest_sha256": manifest_record["sha256"],
        "evidence_ids": [*evidence_ids, manifest_evidence_id],
        "summary": summary,
        "progress_note": progress_note,
        "completed_task_ids": completed_task_ids,
    }
    append_audit_event(
        case_dir,
        "quick_triage.completed",
        {
            "case_id": case_id,
            "run_id": resolved_run_id,
            "target_host": target_host or "",
            "status": status,
            "manifest_evidence_id": manifest_evidence_id,
            "evidence_ids": response["evidence_ids"],
            "completed_task_ids": completed_task_ids,
            "step_count": len(steps),
            "failed_steps": [
                step for step in steps if step["status"] != "completed"
            ],
        },
    )
    return response


def _require_case_db(runtime: RuntimePaths, case_id: str) -> tuple[Path, Path]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise WindowsQuickTriageNotFound(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise WindowsQuickTriageNotFound(f"Case database not found: {case_id}")
    return case_dir, db_path


def _command_result_payload(command_result: Any) -> dict[str, Any]:
    if is_dataclass(command_result):
        return asdict(command_result)
    if isinstance(command_result, dict):
        return dict(command_result)
    payload: dict[str, Any] = {}
    for field in (
        "command_id",
        "case_id",
        "command_text",
        "shell_type",
        "exit_code",
        "evidence_id",
        "stdout_rel_path",
        "stderr_rel_path",
        "evidence_rel_path",
        "output_sha256",
    ):
        if hasattr(command_result, field):
            payload[field] = getattr(command_result, field)
    return payload


def _failed_step_payload(
    step_index: int,
    step: QuickTriageStep,
    command_id: str,
    status: str,
    error: str,
) -> dict[str, Any]:
    return {
        "step_index": step_index,
        "step_name": step.step_name,
        "command_id": command_id,
        "shell_type": step.shell_type,
        "command_text": step.command_text,
        "requires_admin": step.requires_admin,
        "status": status,
        "exit_code": None,
        "evidence_id": "",
        "stdout_rel_path": "",
        "stderr_rel_path": "",
        "evidence_rel_path": "",
        "output_sha256": "",
        "error": error,
    }


def _write_manifest_evidence(
    runtime: RuntimePaths,
    case_dir: Path,
    db_path: Path,
    case_id: str,
    evidence_id: str,
    run_id: str,
    manifest: dict[str, Any],
) -> dict[str, str | int]:
    manifest_dir = (case_dir / "evidence" / "playbooks" / "windows_quick_triage").resolve()
    manifest_path = (manifest_dir / f"{run_id}.manifest.json").resolve()
    try:
        manifest_path.relative_to(manifest_dir)
    except ValueError as exc:
        raise ValueError(f"Manifest path escapes playbook evidence directory: {manifest_path}") from exc
    if manifest_path.exists():
        raise FileExistsError(f"Quick Triage manifest already exists: {manifest_path}")

    manifest_dir.mkdir(parents=True, exist_ok=True)
    _write_json(manifest_path, manifest)
    manifest_sha256 = _sha256_file(manifest_path)
    manifest_rel_path = runtime.rel_to_home(manifest_path).as_posix()
    notes = json.dumps(
        {
            "playbook_id": "windows_quick_triage",
            "run_id": run_id,
            "manifest_sha256": manifest_sha256,
            "command_evidence_ids": manifest["evidence_ids"],
        },
        ensure_ascii=False,
        sort_keys=True,
    )

    init_db(db_path)
    with create_session(db_path) as session:
        existing = session.get(EvidenceRecord, evidence_id)
        if existing is None:
            session.add(
                EvidenceRecord(
                    evidence_id=evidence_id,
                    case_id=case_id,
                    source_type="quick_triage_manifest",
                    original_filename=manifest_path.name,
                    stored_abs_path=str(manifest_path),
                    stored_rel_path=manifest_rel_path,
                    sha256=manifest_sha256,
                    size=manifest_path.stat().st_size,
                    parser_status="pending",
                    notes=notes,
                )
            )
        else:
            existing.case_id = case_id
            existing.source_type = "quick_triage_manifest"
            existing.original_filename = manifest_path.name
            existing.stored_abs_path = str(manifest_path)
            existing.stored_rel_path = manifest_rel_path
            existing.sha256 = manifest_sha256
            existing.size = manifest_path.stat().st_size
            existing.parser_status = existing.parser_status or "pending"
            existing.notes = notes
            session.add(existing)
        session.commit()

    return {
        "stored_abs_path": str(manifest_path),
        "stored_rel_path": manifest_rel_path,
        "sha256": manifest_sha256,
        "size": manifest_path.stat().st_size,
    }


def _complete_host_triage_tasks(
    case_dir: Path,
    case_id: str,
    target_host: str | None,
    manifest_evidence_id: str,
) -> list[str]:
    db_path = case_dir / "case.db"
    completed_task_ids: list[str] = []
    now = utc_now()
    with create_session(db_path) as session:
        records = session.exec(
            select(TaskRecord)
            .where(TaskRecord.case_id == case_id)
            .where(TaskRecord.status.in_(["ready", "in_progress", "waiting_customer"]))
        ).all()
        candidates = [
            record for record in records if _is_host_triage_task(record, target_host)
        ]
        if target_host is None and len(candidates) != 1:
            return []
        for record in candidates:
            record.status = "completed"
            record.blocker_reason = ""
            record.related_evidence_id = manifest_evidence_id
            record.updated_at = now
            session.add(record)
            completed_task_ids.append(record.task_id)
        session.commit()
    return completed_task_ids


def _is_host_triage_task(record: TaskRecord, target_host: str | None) -> bool:
    searchable = f"{record.task_id} {record.title} {record.blocker_reason}".lower()
    is_triage = (
        "host-triage" in searchable
        or "windows persistence triage" in searchable
        or "windows quick triage" in searchable
        or "主机" in searchable and "triage" in searchable
    )
    if not is_triage:
        return False
    if target_host is None:
        return True
    target = target_host.strip().lower()
    target_safe = _safe_slug(target_host).lower()
    return target in searchable or target_safe in searchable


def _render_triage_progress_note(
    target_host: str | None,
    status: str,
    steps: list[dict[str, Any]],
    evidence_ids: list[str],
) -> str:
    target_text = target_host or "当前 Windows 主机"
    failed_steps = [step for step in steps if step["status"] != "completed"]
    executed_commands = [
        (
            f"{step['command_id']}: {step['step_name']} "
            f"(exit_code={step.get('exit_code')}, evidence_id={step.get('evidence_id') or 'none'})"
        )
        for step in steps
    ]
    facts = [
        f"{evidence_id} 为 Windows Quick Triage 采集命令输出 Evidence。"
        for evidence_id in evidence_ids
    ]
    bottlenecks = [
        f"{step['step_name']} 未完成: {step.get('error') or step['status']}"
        for step in failed_steps
    ]
    return render_progress_note(
        current_progress=(
            f"已对 {target_text} 执行 Windows Quick Triage，"
            f"完成 {len(steps) - len(failed_steps)}/{len(steps)} 个采集项。"
        ),
        facts=facts,
        judgment=(
            "当前记录仅证明 Quick Triage 采集结果已经落盘；"
            "是否存在可疑行为仍需结合 stdout/stderr 原文和前序 Evidence 继续验证。"
        ),
        bottlenecks=bottlenecks,
        next_steps=[
            "Review Quick Triage 生成的 Command 输出和 manifest Evidence。",
            "将网络连接、进程、服务、启动项和计划任务结果与前序 IOC / NAT Evidence 做人工或 AI 关联。",
            "如发现可疑进程或持久化线索，继续执行 AI Direct Command 或更细的 Persistence Triage。",
        ],
        hypotheses=[],
        executed_commands=executed_commands,
        new_evidence_ids=evidence_ids,
        high_confidence_judgments=[],
    )


def _triage_summary(
    status: str, steps: list[dict[str, Any]], command_evidence_count: int, manifest_evidence_id: str
) -> str:
    failed_count = sum(1 for step in steps if step["status"] != "completed")
    return (
        f"Windows Quick Triage {status}: {len(steps) - failed_count}/{len(steps)} "
        f"steps completed, {command_evidence_count} command Evidence records, "
        f"manifest Evidence {manifest_evidence_id}."
    )


def _safe_run_id(run_id: str | None) -> str:
    raw = run_id or f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    safe = re.sub(r"[^A-Za-z0-9_.-]", "-", raw.strip())
    safe = safe.strip(".-")
    if not safe:
        safe = uuid.uuid4().hex[:8]
    return safe[:64]


def _safe_slug(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "-", value.strip())
    safe = safe.strip(".-")
    return safe or "step"


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
