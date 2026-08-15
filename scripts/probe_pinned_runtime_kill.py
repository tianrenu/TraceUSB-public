from __future__ import annotations

import argparse
import asyncio
import ctypes
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import sys
from threading import Event
from typing import Any
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import (  # noqa: E402
    ProcessExited,
    ProtocolError,
    TurnStarted,
)
from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import InvestigationRun, RunStatus  # noqa: E402
from app.services.agent_chat_response import (  # noqa: E402
    map_runtime_agent_chat_response,
)
from app.services.agent_runtime_composition import AgentRuntimeExecution  # noqa: E402
from app.services.agent_runtime_config import (  # noqa: E402
    resolve_agent_runtime_component,
)
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_turn import (  # noqa: E402
    TRACEUSB_BASE_INSTRUCTIONS,
    TRACEUSB_DEVELOPER_INSTRUCTIONS,
)
from app.services.codex_test_provider import (  # noqa: E402
    TEST_CODEX_PROVIDER_SCHEMA_VERSION,
    TEST_CODEX_PROVIDER_SCRIPT_ENV,
)
from app.services.serial_read_batch_policy import (  # noqa: E402
    SerialReadBatchPolicy,
)
from app.services.investigation_store import (  # noqa: E402
    SQLiteRuntimeProjectionStore,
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


class PinnedRuntimeKillProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-RUNTIME-KILL-{uuid4().hex[:8]}"


def _process_alive(pid: int) -> bool:
    if os.name != "nt":
        return False
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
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


def _serial_provider_script() -> str:
    return json.dumps(
        {
            "schema_version": TEST_CODEX_PROVIDER_SCHEMA_VERSION,
            "required_request_text": "TRACEUSB_SERIAL_RUNTIME_KILL",
            "steps": [
                {
                    "kind": "tool_batch",
                    "calls": [
                        {
                            "tool_name": "case_status_read",
                            "call_id": "serial-runtime-call-1",
                            "arguments": {},
                        },
                        {
                            "tool_name": "evidence_search",
                            "call_id": "serial-runtime-call-2",
                            "arguments": {"query": "TRACEUSB_SERIAL_RUNTIME_KILL", "limit": 1},
                        },
                    ],
                },
                {"kind": "text", "text": "TRACEUSB_SERIAL_RUNTIME_KILL_DONE"},
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


async def run_pinned_runtime_kill_probe(
    runtime: RuntimePaths,
    *,
    case_id: str,
) -> dict[str, Any]:
    if os.name != "nt":
        raise PinnedRuntimeKillProbeError("windows_required")
    component = resolve_agent_runtime_component(runtime)
    probe_started = datetime.now(timezone.utc)
    previous_provider_script = os.environ.get(TEST_CODEX_PROVIDER_SCRIPT_ENV)
    os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = _serial_provider_script()
    create_case_workspace(
        runtime,
        case_id,
        "Pinned Runtime Kill Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message=(
            "TRACEUSB_SERIAL_RUNTIME_KILL: execute the two read-only tools in the supplied "
            "serial batch. Do not execute Windows commands or propose claims."
        ),
        serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
    )
    context = await execution.start()
    pid = context.process.pid
    if type(pid) is not int or pid <= 0:
        await execution.close()
        raise PinnedRuntimeKillProbeError("runtime_pid_missing")
    gateway_port = context.host.gateway_port
    mcp_port = context.host.mcp_port
    ready_path = runtime.case_dir(case_id) / "ai" / "runtime" / "pinned-runtime-kill.ready.json"
    call1_completed = Event()
    call2_entered = Event()
    call2_release = Event()
    call_sequence: list[str] = []
    execution_count = 0
    # The outer ``call_tool`` hook fires before the durable projector marks a
    # ToolCall RUNNING.  Hook the execution seam instead so Call2's latch is a
    # real durable cut-point, not merely an in-memory provider arrival.
    original_execute = context.bridge._execute_with_owner_heartbeat

    def serial_cutpoint_execute(execute, *, possible_side_effects):
        """Hold Call2 after mark-running and before any tool side effect."""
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
            call2_entered.set()
            call2_release.wait(timeout=60.0)
            raise RuntimeError("serial_runtime_kill_call2_latch_released")
        raise RuntimeError("serial_runtime_kill_unexpected_extra_call")

    context.bridge._execute_with_owner_heartbeat = serial_cutpoint_execute  # type: ignore[method-assign]
    turn_started = asyncio.Event()
    process_exited = asyncio.Event()
    projected_errors: list[str] = []
    observed_exit: ProcessExited | None = None

    async def pump_events() -> None:
        nonlocal observed_exit
        async for event in context.process.events():
            if isinstance(event, TurnStarted):
                turn_started.set()
            if isinstance(event, ProtocolError):
                projected_errors.append(event.code)
            if isinstance(event, ProcessExited):
                observed_exit = event
                process_exited.set()
            context.projector.project(event)

    pump = asyncio.create_task(
        pump_events(),
        name=f"traceusb-pinned-runtime-kill-{context.run.run_id}",
    )
    try:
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
        await asyncio.wait_for(asyncio.to_thread(call2_entered.wait, 30.0), timeout=35.0)
        store = SQLiteRuntimeProjectionStore(runtime)
        before = store.get_run(case_id, context.run.run_id)
        call_sequence = [
            step.runtime_call_id
            for step in sorted(before.steps, key=lambda item: item.sequence)
            if step.runtime_call_id
        ]
        if not call1_completed.is_set() or call_sequence[:2] != [
            "serial-runtime-call-1",
            "serial-runtime-call-2",
        ]:
            raise PinnedRuntimeKillProbeError("serial_cutpoint_order_invalid")
        durable_deadline = asyncio.get_running_loop().time() + 10.0
        while True:
            before = store.get_run(case_id, context.run.run_id)
            completed_prefix = [
                step.runtime_call_id
                for step in sorted(before.steps, key=lambda item: item.sequence)
                if step.status.value == "completed" and step.runtime_call_id
            ]
            call2_running = [
                step
                for step in before.steps
                if step.runtime_call_id == "serial-runtime-call-2"
                and step.status.value == "running"
            ]
            if completed_prefix == ["serial-runtime-call-1"] and call2_running:
                break
            if asyncio.get_running_loop().time() >= durable_deadline:
                break
            await asyncio.sleep(0.05)
        if completed_prefix != ["serial-runtime-call-1"] or not call2_running:
            raise PinnedRuntimeKillProbeError("serial_cutpoint_durable_state_invalid")
        live = query_live_process_identity(pid)
        write_ready_file(
            ready_path,
            {
                "case_id": case_id,
                "run_id": context.run.run_id,
                "pid": pid,
                "parent_pid": live.parent_pid,
                "executable": str(live.executable),
                "process_created_at": live.process_created_at.isoformat(),
                "probe_started_at": probe_started.isoformat(),
                "gateway_port": gateway_port,
                "mcp_port": mcp_port,
                "owner_generation": context.run.owner_generation,
                "lease_expires_at": context.run.lease_expires_at.isoformat()
                if context.run.lease_expires_at is not None
                else (probe_started + timedelta(minutes=5)).isoformat(),
                "completed_prefix": completed_prefix,
            },
        )
        identity = read_ready_file(
            ready_path,
            expected_case_id=case_id,
            expected_run_id=context.run.run_id,
            max_age_seconds=120,
        )
        assert_owned_process(
            identity,
            expected_executable=component.executable,
            expected_parent_pid=os.getpid(),
            fixture_started_at=probe_started,
        )
        with open_owned_process(
            identity,
            expected_executable=component.executable,
            expected_parent_pid=os.getpid(),
            fixture_started_at=probe_started,
        ) as owned:
            terminate_owned_process(owned)
            exit_code = wait_owned_process(owned, timeout_seconds=20.0)
        call2_release.set()
        await asyncio.wait_for(process_exited.wait(), timeout=20.0)
        await asyncio.wait_for(asyncio.shield(pump), timeout=20.0)
    finally:
        try:
            await execution.close()
        finally:
            if not pump.done():
                pump.cancel()
                try:
                    await pump
                except asyncio.CancelledError:
                    pass
            call2_release.set()
            ready_path.unlink(missing_ok=True)
            if previous_provider_script is None:
                os.environ.pop(TEST_CODEX_PROVIDER_SCRIPT_ENV, None)
            else:
                os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = previous_provider_script

    if observed_exit is None or observed_exit.expected is not False:
        raise PinnedRuntimeKillProbeError("unexpected_exit_not_observed")
    if observed_exit.return_code == 0 or exit_code == 0:
        raise PinnedRuntimeKillProbeError("killed_runtime_exit_code_zero")
    if _process_alive(pid):
        raise PinnedRuntimeKillProbeError("runtime_pid_survived")
    if _port_accepting(gateway_port) or _port_accepting(mcp_port):
        raise PinnedRuntimeKillProbeError("loopback_listener_survived")

    aggregate = SQLiteRuntimeProjectionStore(runtime).get_run(
        case_id,
        context.run.run_id,
    )
    run = aggregate.run
    if run.status is not RunStatus.INTERRUPTED:
        raise PinnedRuntimeKillProbeError("durable_run_not_interrupted")
    if run.terminal_artifact_rel_path or run.terminal_artifact_sha256:
        raise PinnedRuntimeKillProbeError("interrupted_run_has_terminal_artifact")
    response = map_runtime_agent_chat_response(
        runtime,
        case_id=case_id,
        run_id=run.run_id,
    )
    if response["runtime_context"]["status"] != "interrupted":
        raise PinnedRuntimeKillProbeError("interrupted_response_invalid")
    if "terminal_artifact" in response or "turn_artifact" in response:
        raise PinnedRuntimeKillProbeError("response_fabricated_terminal_artifact")
    steps = sorted(aggregate.steps, key=lambda item: item.sequence)
    if [step.runtime_call_id for step in steps if step.status.value == "completed"] != [
        "serial-runtime-call-1"
    ]:
        raise PinnedRuntimeKillProbeError("serial_completed_prefix_changed")
    call2_after = next(
        (step for step in steps if step.runtime_call_id == "serial-runtime-call-2"),
        None,
    )
    if call2_after is None or call2_after.status.value != "outcome_unknown":
        raise PinnedRuntimeKillProbeError("serial_call2_unknown_not_durable")

    result = {
        "schema_version": "traceusb.pinned_runtime_kill_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": run.run_id,
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "runtime_pid": pid,
        "serial_policy": SerialReadBatchPolicy.SERIAL_READ_BATCH_V1.value,
        "provider_call_ids": call_sequence[:2],
        "call1_completed_before_kill": True,
        "call2_running_before_kill": True,
        "completed_prefix_before_kill": ["serial-runtime-call-1"],
        "completed_prefix_after_kill": ["serial-runtime-call-1"],
        "call2_outcome_unknown_after_kill": True,
        "runtime_exit_code": exit_code,
        "process_identity_verified": True,
        "runtime_pid_survived": False,
        "unexpected_process_exit_observed": True,
        "process_exit_code_nonzero": True,
        "projected_protocol_error_codes": projected_errors,
        "durable_run_status": run.status.value,
        "durable_error_code": run.error_code,
        "terminal_artifact_absent": True,
        "response_terminal_artifact_absent": True,
        "gateway_listener_closed": True,
        "mcp_listener_closed": True,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise PinnedRuntimeKillProbeError("secret_scan_failed")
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
        default=ROOT / "logs" / "architecture_spikes" / "pinned-runtime-kill.json",
    )
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    try:
        result = asyncio.run(run_pinned_runtime_kill_probe(runtime, case_id=args.case_id))
    except PinnedRuntimeKillProbeError as exc:
        failure = {
            "schema_version": "traceusb.pinned_runtime_kill_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": exc.code,
        }
        _atomic_write_json(args.output, failure)
        print("pinned_runtime_kill_status=failed")
        print(f"pinned_runtime_kill_failure_code={exc.code}")
        print(f"pinned_runtime_kill_output={args.output.resolve()}")
        return 1
    except Exception as exc:
        failure = {
            "schema_version": "traceusb.pinned_runtime_kill_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": "runtime_kill_probe_exception",
            "exception_type": type(exc).__name__,
        }
        _atomic_write_json(args.output, failure)
        print("pinned_runtime_kill_status=failed")
        print("pinned_runtime_kill_failure_code=runtime_kill_probe_exception")
        print(f"pinned_runtime_kill_output={args.output.resolve()}")
        return 1
    _atomic_write_json(args.output, result)
    print("pinned_runtime_kill_status=pass")
    print(f"pinned_runtime_kill_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
