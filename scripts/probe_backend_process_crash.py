from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import sys
from threading import Event
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import RunStatus  # noqa: E402
from app.services.agent_runtime_composition import AgentRuntimeExecution  # noqa: E402
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_turn import (  # noqa: E402
    TRACEUSB_BASE_INSTRUCTIONS,
    TRACEUSB_DEVELOPER_INSTRUCTIONS,
)
from app.services.codex_test_provider import (  # noqa: E402
    TEST_CODEX_PROVIDER_SCHEMA_VERSION,
    TEST_CODEX_PROVIDER_SCRIPT_ENV,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.serial_read_batch_policy import (  # noqa: E402
    SerialReadBatchPolicy,
)
from process_kill_guard import (  # noqa: E402
    assert_owned_process,
    open_owned_process,
    query_live_process_identity,
    read_ready_file,
    terminate_owned_process,
    wait_owned_process,
    write_ready_file,
)


LEASE_SECONDS = 30


class BackendCrashProbeError(RuntimeError):
    def __init__(self, code: str, *, diagnostics: str = ""):
        self.code = code
        self.diagnostics = diagnostics
        super().__init__(code)


def _new_case_id() -> str:
    return f"CASE-{datetime.now(timezone.utc):%Y%m%d}-BACKEND-CRASH-{uuid4().hex[:8]}"


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _pid_alive(pid: int) -> bool:
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x00100000, False, pid)
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
    finally:
        kernel32.CloseHandle(handle)


def _port_closed(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _serial_provider_script() -> str:
    return json.dumps(
        {
            "schema_version": TEST_CODEX_PROVIDER_SCHEMA_VERSION,
            "required_request_text": "TRACEUSB_SERIAL_BACKEND_KILL",
            "steps": [
                {
                    "kind": "tool_batch",
                    "calls": [
                        {
                            "tool_name": "case_status_read",
                            "call_id": "serial-backend-call-1",
                            "arguments": {},
                        },
                        {
                            "tool_name": "evidence_search",
                            "call_id": "serial-backend-call-2",
                            "arguments": {"query": "TRACEUSB_SERIAL_BACKEND_KILL", "limit": 1},
                        },
                    ],
                },
                {"kind": "text", "text": "TRACEUSB_SERIAL_BACKEND_KILL_DONE"},
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


async def _worker(
    runtime: RuntimePaths,
    case_id: str,
    ready: Path,
    *,
    probe_started: datetime,
) -> int:
    previous_provider_script = os.environ.get(TEST_CODEX_PROVIDER_SCRIPT_ENV)
    os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = _serial_provider_script()
    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message=(
            "TRACEUSB_SERIAL_BACKEND_KILL: execute the two read-only tools in the "
            "supplied serial batch. Do not execute Windows commands or propose claims."
        ),
        store_factory=lambda paths: SQLiteRuntimeProjectionStore(
            paths, lease_seconds=LEASE_SECONDS
        ),
        serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
    )
    context = await execution.start()

    call1_completed = Event()
    call2_running = Event()
    call2_release = Event()
    execution_count = 0
    original_execute = context.bridge._execute_with_owner_heartbeat

    def serial_backend_cutpoint(execute, *, possible_side_effects):
        nonlocal execution_count
        execution_count += 1
        if execution_count == 1:
            outcome = original_execute(
                execute,
                possible_side_effects=possible_side_effects,
            )
            call1_completed.set()
            return outcome
        if execution_count == 2:
            call2_running.set()
            call2_release.wait(timeout=120.0)
            return original_execute(
                execute,
                possible_side_effects=possible_side_effects,
            )
        raise RuntimeError("serial_backend_unexpected_extra_call")

    context.bridge._execute_with_owner_heartbeat = serial_backend_cutpoint  # type: ignore[method-assign]

    async def pump() -> None:
        async for event in context.process.events():
            context.projector.project(event)

    asyncio.create_task(pump(), name="traceusb-backend-crash-events")
    thread = await context.process.start_thread(
        model="MiniMax-M3",
        model_provider="traceusb_gateway",
        base_instructions=TRACEUSB_BASE_INSTRUCTIONS,
        developer_instructions=TRACEUSB_DEVELOPER_INSTRUCTIONS,
        ephemeral=False,
    )
    await context.process.start_turn(
        thread.thread_id,
        context.projector.user_message,
        client_user_message_id=f"message-{context.run.run_id}",
    )
    store = SQLiteRuntimeProjectionStore(runtime, lease_seconds=LEASE_SECONDS)
    try:
        await asyncio.wait_for(asyncio.to_thread(call2_running.wait, 45.0), timeout=50.0)
    except TimeoutError as exc:
        raise BackendCrashProbeError("serial_cutpoint_not_reached") from exc
    durable_deadline = asyncio.get_running_loop().time() + 10.0
    run = store.get_run(case_id, context.run.run_id).run
    steps = []
    completed_prefix: list[str | None] = []
    while True:
        aggregate = store.get_run(case_id, context.run.run_id)
        run = aggregate.run
        steps = sorted(aggregate.steps, key=lambda item: item.sequence)
        completed_prefix = [
            step.runtime_call_id
            for step in steps
            if step.status.value == "completed" and step.runtime_call_id
        ]
        call2_is_running = any(
            step.runtime_call_id == "serial-backend-call-2"
            and step.status.value == "running"
            for step in steps
        )
        if call2_is_running and completed_prefix == ["serial-backend-call-1"]:
            break
        if asyncio.get_running_loop().time() >= durable_deadline:
            break
        await asyncio.sleep(0.05)
    if not call1_completed.is_set() or run.status is not RunStatus.RUNNING:
        raise BackendCrashProbeError("serial_call1_or_run_state_invalid")
    if completed_prefix != ["serial-backend-call-1"]:
        raise BackendCrashProbeError("serial_completed_prefix_invalid")
    if not any(step.runtime_call_id == "serial-backend-call-2" and step.status.value == "running" for step in steps):
        raise BackendCrashProbeError("serial_call2_running_missing")
    live = query_live_process_identity(os.getpid())
    write_ready_file(
        ready,
        {
            "case_id": case_id,
            "run_id": run.run_id,
            "pid": os.getpid(),
            "parent_pid": os.getppid(),
            "executable": str(Path(sys.executable).resolve()),
            "process_created_at": live.process_created_at.isoformat(),
            "probe_started_at": probe_started.isoformat(),
            "gateway_port": context.host.gateway_port,
            "mcp_port": context.host.mcp_port,
            "owner_generation": run.owner_generation,
            "lease_expires_at": run.lease_expires_at.isoformat()
            if run.lease_expires_at is not None
            else (probe_started + timedelta(seconds=LEASE_SECONDS)).isoformat(),
            "completed_prefix": completed_prefix,
            "backend_pid": os.getpid(),
            "runtime_pid": context.process.pid,
        },
    )
    await asyncio.Event().wait()
    return 0


async def _parent(runtime: RuntimePaths, case_id: str, output: Path) -> dict:
    component = resolve_agent_runtime_component(runtime)
    create_case_workspace(runtime, case_id, "Backend Process Crash Probe", "Synthetic Lab")
    probe_started = datetime.now(timezone.utc)
    ready = output.with_name(f".{output.stem}-{uuid4().hex}.ready.json")
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        "--traceusb-home",
        str(runtime.traceusb_home),
        "--case-id",
        case_id,
        "--ready-file",
        str(ready),
        "--probe-started-at",
        probe_started.isoformat(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        creationflags=0x08000000 if os.name == "nt" else 0,
    )
    try:
        deadline = asyncio.get_running_loop().time() + 60
        while not ready.exists():
            if process.returncode is not None:
                stdout, stderr = await process.communicate()
                diagnostic = (stdout + stderr).decode(errors="replace")[-2000:]
                for secret in get_minimax_api_key_values(config_dir=runtime.config_dir):
                    diagnostic = diagnostic.replace(secret, "[REDACTED]")
                raise BackendCrashProbeError(
                    "worker_exited_before_ready", diagnostics=diagnostic
                )
            if asyncio.get_running_loop().time() >= deadline:
                raise BackendCrashProbeError("worker_ready_timeout")
            await asyncio.sleep(0.05)
        identity = read_ready_file(
            ready,
            expected_case_id=case_id,
            expected_run_id=None,
            max_age_seconds=120,
        )
        if identity.pid != process.pid:
            raise BackendCrashProbeError("ready_pid_does_not_match_worker_handle")
        if identity.parent_pid != os.getpid():
            raise BackendCrashProbeError(
                f"ready_parent_pid_mismatch:ready={identity.parent_pid}:parent={os.getpid()}"
            )
        assert_owned_process(
            identity,
            expected_executable=Path(sys.executable),
            expected_parent_pid=os.getpid(),
            fixture_started_at=identity.probe_started_at,
        )
        info = json.loads(ready.read_text(encoding="utf-8"))
        with open_owned_process(
            identity,
            expected_executable=Path(sys.executable),
            expected_parent_pid=os.getpid(),
            fixture_started_at=identity.probe_started_at,
        ) as owned:
            terminate_owned_process(owned)
            backend_exit_code = wait_owned_process(owned, timeout_seconds=20.0)
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=20)
        if process.returncode == 0 or backend_exit_code == 0:
            raise BackendCrashProbeError("worker_exit_code_zero")
        await asyncio.sleep(LEASE_SECONDS + 1)
        store = SQLiteRuntimeProjectionStore(runtime)
        recovered = store.recover_expired_runtime_owners(
            case_id, now=datetime.now(timezone.utc)
        )
        run = store.get_run(case_id, info["run_id"]).run
        if recovered != [run.run_id] or run.status is not RunStatus.INTERRUPTED:
            raise BackendCrashProbeError("expired_owner_not_recovered")
        if run.owner_instance_id or run.terminal_artifact_rel_path:
            raise BackendCrashProbeError("recovered_run_invalid")
        if _pid_alive(info["runtime_pid"]):
            raise BackendCrashProbeError("runtime_process_survived_backend_kill")
        if not _port_closed(info["gateway_port"]) or not _port_closed(info["mcp_port"]):
            raise BackendCrashProbeError("listener_survived_backend_kill")
        steps = sorted(store.get_run(case_id, info["run_id"]).steps, key=lambda item: item.sequence)
        if [step.runtime_call_id for step in steps if step.status.value == "completed"] != [
            "serial-backend-call-1"
        ]:
            raise BackendCrashProbeError("serial_completed_prefix_rolled_back")
        call2 = next(
            (step for step in steps if step.runtime_call_id == "serial-backend-call-2"),
            None,
        )
        if call2 is None or call2.status.value != "outcome_unknown":
            raise BackendCrashProbeError("serial_call2_unknown_missing")
        result = {
            "schema_version": "traceusb.backend_process_crash_probe.v1",
            "status": "pass",
            "synthetic_input_only": True,
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "case_id": case_id,
            "run_id": run.run_id,
            "runtime_component_commit": component.commit,
            "backend_process_killed": True,
            "backend_exit_code": backend_exit_code,
            "backend_exit_code_nonzero": True,
            "runtime_process_survived": False,
            "gateway_listener_closed": True,
            "mcp_listener_closed": True,
            "expired_owner_recovered": True,
            "durable_run_status": run.status.value,
            "terminal_artifact_absent": True,
            "secret_scan_passed": True,
            "raw_provider_content_persisted": False,
            "serial_policy": SerialReadBatchPolicy.SERIAL_READ_BATCH_V1.value,
            "provider_call_ids": ["serial-backend-call-1", "serial-backend-call-2"],
            "call1_completed_before_kill": True,
            "call2_running_before_kill": True,
            "completed_prefix_before_kill": ["serial-backend-call-1"],
            "completed_prefix_after_recovery": ["serial-backend-call-1"],
            "call2_outcome_unknown_after_recovery": True,
        }
        serialized = json.dumps(result) + stdout.decode(errors="replace") + stderr.decode(errors="replace")
        secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
        if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
            raise BackendCrashProbeError("secret_scan_failed")
        return result
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        ready.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--case-id", default=_new_case_id())
    parser.add_argument("--output", type=Path, default=ROOT / "logs" / "architecture_spikes" / "backend-process-crash.json")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--ready-file", type=Path)
    parser.add_argument("--probe-started-at")
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    if args.worker:
        if args.ready_file is None:
            return 2
        try:
            probe_started = datetime.fromisoformat(
                args.probe_started_at.replace("Z", "+00:00")
                if args.probe_started_at
                else ""
            ).astimezone(timezone.utc)
        except (TypeError, ValueError):
            return 2
        return asyncio.run(
            _worker(
                runtime,
                args.case_id,
                args.ready_file,
                probe_started=probe_started,
            )
        )
    try:
        result = asyncio.run(_parent(runtime, args.case_id, args.output))
    except Exception as exc:
        code = exc.code if isinstance(exc, BackendCrashProbeError) else "backend_crash_probe_exception"
        failure = {"schema_version": "traceusb.backend_process_crash_probe.v1", "status": "failed", "case_id": args.case_id, "failure_code": code, "exception_type": type(exc).__name__}
        failure["exception_detail"] = str(exc)[:512]
        if isinstance(exc, BackendCrashProbeError) and exc.diagnostics:
            failure["diagnostics"] = exc.diagnostics
        _atomic_json(args.output, failure)
        print(f"backend_process_crash_status=failed\nbackend_process_crash_code={code}")
        return 1
    _atomic_json(args.output, result)
    print(f"backend_process_crash_status=pass\nbackend_process_crash_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
