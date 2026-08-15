from __future__ import annotations

import argparse
import asyncio
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import sys
import time
from typing import Any
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import TurnStarted  # noqa: E402
from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import ToolCallStatus  # noqa: E402
from app.services.agent_runtime_composition import AgentRuntimeExecution  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402


class CommandChildKillProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-COMMAND-KILL-{uuid4().hex[:8]}"


def _process_alive(pid: int) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x00100000, False, pid)
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
    finally:
        kernel32.CloseHandle(handle)


def _port_accepting(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
        client.settimeout(0.5)
        return client.connect_ex(("127.0.0.1", port)) == 0


async def _wait_for_file(path: Path, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while not path.is_file() and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    if not path.is_file():
        raise CommandChildKillProbeError("command_pid_marker_missing")


async def _wait_for_process_exit(pids: tuple[int, ...], timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while any(_process_alive(pid) for pid in pids) and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    if any(_process_alive(pid) for pid in pids):
        raise CommandChildKillProbeError("command_process_tree_survived")


async def run_command_child_kill_probe(
    runtime: RuntimePaths,
    *,
    case_id: str,
) -> dict[str, Any]:
    if os.name != "nt":
        raise CommandChildKillProbeError("windows_required")
    case = create_case_workspace(
        runtime,
        case_id,
        "Command Child Kill Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message="Synthetic production-close Command process-tree probe.",
    )
    context = await execution.start()
    gateway_port = context.host.gateway_port
    mcp_port = context.host.mcp_port
    marker = case.case_dir_abs / "command-process-tree.pid"
    escaped_marker = str(marker).replace("'", "''")
    context.projector.project(
        TurnStarted(
            thread_id="thread-command-kill",
            turn_id="turn-command-kill",
            status="inProgress",
        )
    )
    command = (
        "$child = Start-Process -FilePath 'powershell.exe' "
        "-ArgumentList @('-NoProfile','-Command','Start-Sleep -Seconds 120') "
        "-PassThru; "
        f"\"$PID,$($child.Id)\" | Set-Content -LiteralPath '{escaped_marker}'; "
        "[Console]::Out.WriteLine('partial-production-close-output'); "
        "[Console]::Out.Flush(); Start-Sleep -Seconds 120"
    )

    def call_command():
        return context.bridge.call_tool(
            context.grant.capability,
            runtime_instance_id=context.runtime_instance_id,
            tool_name="windows_command_execute",
            arguments={"command_text": command},
            runtime_metadata={
                "threadId": "thread-command-kill",
                "x-codex-turn-metadata": {
                    "thread_id": "thread-command-kill",
                    "turn_id": "turn-command-kill",
                },
                "traceusb/runtimeCallId": "call-command-child-kill",
            },
        )

    call_task = asyncio.create_task(asyncio.to_thread(call_command))
    close_error: BaseException | None = None
    try:
        await _wait_for_file(marker, 20.0)
        pid_values = marker.read_text(encoding="utf-8-sig").strip().split(",")
        if len(pid_values) != 2 or not all(value.isdigit() for value in pid_values):
            raise CommandChildKillProbeError("command_pid_marker_invalid")
        command_pid, child_pid = (int(value) for value in pid_values)
        if not _process_alive(command_pid) or not _process_alive(child_pid):
            raise CommandChildKillProbeError("command_process_tree_not_observed")
        try:
            await execution.close()
        except BaseException as exc:  # preserve Tool evidence before reporting cleanup
            close_error = exc
        outcome = await asyncio.wait_for(call_task, timeout=20.0)
        await _wait_for_process_exit((command_pid, child_pid), 10.0)
    finally:
        if not call_task.done():
            context.bridge.cancel_active_tools()
            try:
                await asyncio.wait_for(call_task, timeout=10.0)
            except BaseException:
                pass
        try:
            await execution.close()
        except BaseException as exc:
            close_error = close_error or exc

    if close_error is not None:
        raise CommandChildKillProbeError("runtime_execution_close_failed")
    if outcome.status is not ToolCallStatus.OUTCOME_UNKNOWN:
        raise CommandChildKillProbeError("tool_outcome_not_unknown")
    if outcome.details.get("disposition") != "cancelled":
        raise CommandChildKillProbeError("command_disposition_not_cancelled")
    if len(outcome.evidence_refs) != 1 or len(outcome.artifact_refs) != 3:
        raise CommandChildKillProbeError("partial_refs_missing")
    if len(outcome.audit_refs) != 1:
        raise CommandChildKillProbeError("interrupted_audit_ref_missing")
    if _port_accepting(gateway_port) or _port_accepting(mcp_port):
        raise CommandChildKillProbeError("loopback_listener_survived")

    aggregate = SQLiteRuntimeProjectionStore(runtime).get_run(
        case_id, context.run.run_id
    )
    durable = aggregate.tool_calls[-1]
    if durable.status is not ToolCallStatus.OUTCOME_UNKNOWN:
        raise CommandChildKillProbeError("durable_tool_outcome_not_unknown")
    if durable.evidence_refs != outcome.evidence_refs:
        raise CommandChildKillProbeError("durable_evidence_refs_mismatch")
    audit_text = (case.case_dir_abs / "audit.log").read_text(encoding="utf-8")
    if "command.interrupted" not in audit_text or "command.finished" in audit_text:
        raise CommandChildKillProbeError("interrupted_audit_contract_failed")
    evidence_path = next(
        item for item in outcome.artifact_refs if item.kind == "command_evidence"
    )
    evidence = json.loads((runtime.traceusb_home / evidence_path.rel_path).read_text(
        encoding="utf-8"
    ))
    if evidence.get("disposition") != "cancelled" or evidence.get("exit_code") is not None:
        raise CommandChildKillProbeError("partial_evidence_contract_failed")
    stdout_path = next(
        item for item in outcome.artifact_refs if item.kind == "command_stdout"
    )
    if b"partial-production-close-output" not in (
        runtime.traceusb_home / stdout_path.rel_path
    ).read_bytes():
        raise CommandChildKillProbeError("partial_stdout_missing")

    result = {
        "schema_version": "traceusb.command_child_kill_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": context.run.run_id,
        "command_pid": command_pid,
        "child_pid": child_pid,
        "command_pid_survived": False,
        "child_pid_survived": False,
        "tool_call_status": durable.status.value,
        "command_disposition": outcome.details["disposition"],
        "evidence_refs_preserved": True,
        "artifact_ref_count": len(outcome.artifact_refs),
        "audit_refs_preserved": True,
        "partial_stdout_preserved": True,
        "gateway_listener_closed": True,
        "mcp_listener_closed": True,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise CommandChildKillProbeError("secret_scan_failed")
    return result


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--case-id", default=_new_case_id())
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "logs" / "architecture_spikes" / "command-child-kill.json",
    )
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    try:
        result = asyncio.run(run_command_child_kill_probe(runtime, case_id=args.case_id))
    except CommandChildKillProbeError as exc:
        failure = {
            "schema_version": "traceusb.command_child_kill_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": exc.code,
        }
        _atomic_write_json(args.output, failure)
        print("command_child_kill_status=failed")
        print(f"command_child_kill_failure_code={exc.code}")
        print(f"command_child_kill_output={args.output.resolve()}")
        return 1
    except Exception as exc:
        failure = {
            "schema_version": "traceusb.command_child_kill_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": "command_child_kill_probe_exception",
            "exception_type": type(exc).__name__,
        }
        _atomic_write_json(args.output, failure)
        print("command_child_kill_status=failed")
        print("command_child_kill_failure_code=command_child_kill_probe_exception")
        print(f"command_child_kill_output={args.output.resolve()}")
        return 1
    _atomic_write_json(args.output, result)
    print("command_child_kill_status=pass")
    print(f"command_child_kill_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
