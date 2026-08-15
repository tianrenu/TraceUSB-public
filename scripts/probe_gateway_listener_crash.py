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
from typing import Any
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
    CodexRuntimeTurnDriver,
    CodexRuntimeTurnError,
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
    query_live_process_identity,
    read_ready_file,
    write_ready_file,
)


class GatewayListenerCrashProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class GatewayCrashExecution(AgentRuntimeExecution):
    def __init__(self, *args, listener: str, component, probe_started: datetime, **kwargs):
        super().__init__(*args, **kwargs)
        self.listener = listener
        self.component = component
        self.probe_started = probe_started
        self.fault_injected = asyncio.Event()
        self.gateway_port: int | None = None
        self.mcp_port: int | None = None
        self.run_id: str | None = None
        self.runtime_pid: int | None = None
        self.call1_completed = Event()
        self.call2_running = Event()
        self.call2_release = Event()
        self.call_sequence: list[str] = []
        self.ready_path = self._runtime.case_dir(self._case_id) / "ai" / "runtime" / "listener-crash.ready.json"
        self._fault_task: asyncio.Task[None] | None = None

    async def start(self):
        context = await super().start()
        self.gateway_port = context.host.gateway_port
        self.mcp_port = context.host.mcp_port
        self.run_id = context.run.run_id
        self.runtime_pid = context.process.pid
        if type(self.runtime_pid) is not int or self.runtime_pid <= 0:
            raise GatewayListenerCrashProbeError("runtime_pid_missing")
        live = query_live_process_identity(self.runtime_pid)
        write_ready_file(
            self.ready_path,
            {
                "case_id": self._case_id,
                "run_id": context.run.run_id,
                "pid": self.runtime_pid,
                "parent_pid": live.parent_pid,
                "executable": str(live.executable),
                "process_created_at": live.process_created_at.isoformat(),
                "probe_started_at": self.probe_started.isoformat(),
                "gateway_port": context.host.gateway_port,
                "mcp_port": context.host.mcp_port,
                "owner_generation": context.run.owner_generation,
                "lease_expires_at": context.run.lease_expires_at.isoformat()
                if context.run.lease_expires_at is not None
                else (self.probe_started + timedelta(minutes=5)).isoformat(),
                "completed_prefix": [],
                "runtime_pid": self.runtime_pid,
            },
        )

        original_execute = context.bridge._execute_with_owner_heartbeat
        execution_count = 0

        def serial_listener_cutpoint(execute, *, possible_side_effects):
            nonlocal execution_count
            execution_count += 1
            if execution_count == 1:
                outcome = original_execute(
                    execute,
                    possible_side_effects=possible_side_effects,
                )
                self.call1_completed.set()
                return outcome
            if execution_count == 2:
                self.call2_running.set()
                self.call2_release.wait(timeout=60.0)
                if self.fault_injected.is_set():
                    raise RuntimeError("serial_listener_call2_latch_released_after_fault")
                return original_execute(
                    execute,
                    possible_side_effects=possible_side_effects,
                )
            raise RuntimeError("serial_listener_unexpected_extra_call")

        context.bridge._execute_with_owner_heartbeat = serial_listener_cutpoint  # type: ignore[method-assign]
        self._fault_task = asyncio.create_task(
            self._close_listener_at_serial_cutpoint(context),
            name=f"traceusb-{self.listener}-serial-cutpoint-{context.run.run_id}",
        )
        return context

    async def _close_listener_at_serial_cutpoint(self, context) -> None:
        reached = await asyncio.to_thread(self.call2_running.wait, 45.0)
        if not reached or not self.call1_completed.is_set():
            raise GatewayListenerCrashProbeError("serial_listener_cutpoint_not_reached")
        store = SQLiteRuntimeProjectionStore(self._runtime)
        deadline = asyncio.get_running_loop().time() + 10.0
        self.call_sequence: list[str | None] = []
        steps = []
        while True:
            aggregate = store.get_run(self._case_id, context.run.run_id)
            steps = sorted(aggregate.steps, key=lambda item: item.sequence)
            self.call_sequence = [
                step.runtime_call_id for step in steps if step.runtime_call_id
            ]
            completed = [
                step.runtime_call_id
                for step in steps
                if step.status.value == "completed" and step.runtime_call_id
            ]
            if (
                self.call_sequence[:2]
                == ["serial-listener-call-1", "serial-listener-call-2"]
                and completed == ["serial-listener-call-1"]
                and any(
                    step.runtime_call_id == "serial-listener-call-2"
                    and step.status.value == "running"
                    for step in steps
                )
            ):
                break
            if asyncio.get_running_loop().time() >= deadline:
                break
            await asyncio.sleep(0.05)
        if not (
            self.call_sequence[:2]
            == ["serial-listener-call-1", "serial-listener-call-2"]
            and [
                step.runtime_call_id
                for step in steps
                if step.status.value == "completed" and step.runtime_call_id
            ]
            == ["serial-listener-call-1"]
            and any(
                step.runtime_call_id == "serial-listener-call-2"
                and step.status.value == "running"
                for step in steps
            )
        ):
            raise GatewayListenerCrashProbeError("serial_listener_durable_cutpoint_invalid")
        await self._force_stop_listener(
            getattr(context.host, f"_{self.listener}_server")
        )
        self.fault_injected.set()
        # Let the Turn driver observe the stopped-listener task and persist its
        # fixed fail-closed error before releasing the Call2 handler.  Without
        # this barrier a simultaneous TurnCompleted event could win the race
        # and leave an interrupted Run without the listener error code.
        expected_error = f"runtime_{self.listener}_listener_failed"
        deadline = asyncio.get_running_loop().time() + 5.0
        while True:
            current = SQLiteRuntimeProjectionStore(self._runtime).get_run(
                self._case_id,
                context.run.run_id,
            ).run
            if current.error_code == expected_error:
                break
            if asyncio.get_running_loop().time() >= deadline:
                raise GatewayListenerCrashProbeError(
                    "listener_failure_authority_not_persisted"
                )
            await asyncio.sleep(0.05)
        self.call2_release.set()

    @staticmethod
    async def _force_stop_listener(server) -> None:
        """Stop the probe-owned listener without waiting on the latched MCP call.

        ``LoopbackASGIServer.close`` deliberately waits for active requests.  In
        this probe Call2 is intentionally held at that request boundary, so the
        normal graceful close would deadlock the listener-failure observation.
        The server and socket are still the current execution's private objects;
        ``force_exit`` makes this a listener crash seam, not a production switch.
        """

        uvicorn_server = server._server
        task = server._task
        if uvicorn_server is not None:
            uvicorn_server.should_exit = True
            uvicorn_server.force_exit = True
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=3.0)
            except TimeoutError:
                if server._socket is not None:
                    server._socket.close()
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def wait_fault_task(self) -> None:
        if self._fault_task is not None:
            await self._fault_task
        if not self.fault_injected.is_set():
            raise GatewayListenerCrashProbeError("listener_fault_not_injected")


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-GATEWAY-CRASH-{uuid4().hex[:8]}"


def _port_closed(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _listener_provider_script() -> str:
    return json.dumps(
        {
            "schema_version": TEST_CODEX_PROVIDER_SCHEMA_VERSION,
            "required_request_text": "TRACEUSB_SERIAL_LISTENER_CRASH",
            "steps": [
                {
                    "kind": "tool_batch",
                    "calls": [
                        {
                            "tool_name": "case_status_read",
                            "call_id": "serial-listener-call-1",
                            "arguments": {},
                        },
                        {
                            "tool_name": "evidence_search",
                            "call_id": "serial-listener-call-2",
                            "arguments": {"query": "TRACEUSB_SERIAL_LISTENER_CRASH", "limit": 1},
                        },
                    ],
                },
                {"kind": "text", "text": "TRACEUSB_SERIAL_LISTENER_CRASH_DONE"},
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


async def run_gateway_listener_crash_probe(
    runtime: RuntimePaths,
    *,
    case_id: str,
    listener: str,
) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    probe_started = datetime.now(timezone.utc)
    create_case_workspace(
        runtime,
        case_id,
        "Gateway Listener Crash Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    execution = GatewayCrashExecution(
        runtime,
        case_id=case_id,
        listener=listener,
        component=component,
        probe_started=probe_started,
        user_message=(
            "TRACEUSB_SERIAL_LISTENER_CRASH: execute the two read-only tools in the "
            "supplied serial batch. Do not execute Windows commands or propose claims."
        ),
        serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
    )
    error_observed = False
    previous_provider_script = os.environ.get(TEST_CODEX_PROVIDER_SCRIPT_ENV)
    os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = _listener_provider_script()
    try:
        turn_result = await CodexRuntimeTurnDriver(execution, turn_timeout_seconds=120.0).run()
        if (
            turn_result.run.status is RunStatus.INTERRUPTED
            and turn_result.run.error_code == f"runtime_{listener}_listener_failed"
        ):
            # The event projector can win the race with the listener watcher;
            # the durable listener failure is the same fail-closed Oracle.
            error_observed = True
    except CodexRuntimeTurnError as exc:
        if str(exc) != (
            f"{listener.upper()} listener stopped during the active Turn."
        ):
            raise GatewayListenerCrashProbeError("turn_error_invalid") from None
        error_observed = True
    finally:
        if previous_provider_script is None:
            os.environ.pop(TEST_CODEX_PROVIDER_SCRIPT_ENV, None)
        else:
            os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = previous_provider_script
    await execution.wait_fault_task()
    identity = read_ready_file(
        execution.ready_path,
        expected_case_id=case_id,
        expected_run_id=execution.run_id or "",
        max_age_seconds=120,
    )
    assert_owned_process(
        identity,
        expected_executable=component.executable,
        expected_parent_pid=os.getpid(),
        fixture_started_at=probe_started,
    )
    if not error_observed or not execution.fault_injected.is_set():
        raise GatewayListenerCrashProbeError("gateway_failure_not_observed")

    store = SQLiteRuntimeProjectionStore(runtime)
    if execution.run_id is None:
        raise GatewayListenerCrashProbeError("run_id_missing")
    run = store.get_run(case_id, execution.run_id).run
    if run.status is not RunStatus.INTERRUPTED:
        raise GatewayListenerCrashProbeError(
            f"durable_run_not_interrupted:{run.status.value}:{run.error_code}"
        )
    if run.error_code != f"runtime_{listener}_listener_failed":
        raise GatewayListenerCrashProbeError("durable_error_code_invalid")
    if run.terminal_artifact_rel_path or run.terminal_artifact_sha256:
        raise GatewayListenerCrashProbeError("terminal_artifact_fabricated")
    steps = sorted(store.get_run(case_id, execution.run_id).steps, key=lambda item: item.sequence)
    if [step.runtime_call_id for step in steps if step.status.value == "completed"] != [
        "serial-listener-call-1"
    ]:
        raise GatewayListenerCrashProbeError("serial_listener_completed_prefix_invalid")
    call2 = next(
        (step for step in steps if step.runtime_call_id == "serial-listener-call-2"),
        None,
    )
    if call2 is None or call2.status.value != "outcome_unknown":
        raise GatewayListenerCrashProbeError("serial_listener_call2_unknown_missing")
    if execution.gateway_port is None or execution.mcp_port is None:
        raise GatewayListenerCrashProbeError("listener_port_missing")
    if not _port_closed(execution.gateway_port) or not _port_closed(execution.mcp_port):
        raise GatewayListenerCrashProbeError("listener_survived_cleanup")
    execution.ready_path.unlink(missing_ok=True)

    result = {
        "schema_version": "traceusb.runtime_listener_crash_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": run.run_id,
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "active_turn_observed_before_fault": True,
        "faulted_listener": listener,
        "listener_stopped": True,
        "durable_run_status": run.status.value,
        "durable_error_code": run.error_code,
        "terminal_artifact_absent": True,
        "gateway_listener_closed": True,
        "mcp_listener_closed": True,
        "process_identity_verified": True,
        "secret_scan_passed": True,
        "raw_provider_content_persisted": False,
        "serial_policy": SerialReadBatchPolicy.SERIAL_READ_BATCH_V1.value,
        "provider_call_ids": execution.call_sequence[:2],
        "call1_completed_before_fault": execution.call1_completed.is_set(),
        "call2_running_before_fault": execution.call2_running.is_set(),
        "completed_prefix_before_fault": ["serial-listener-call-1"],
        "completed_prefix_after_fault": ["serial-listener-call-1"],
        "call2_outcome_unknown_after_fault": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise GatewayListenerCrashProbeError("secret_scan_failed")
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
    parser.add_argument("--listener", choices=("gateway", "mcp"), default="gateway")
    parser.add_argument(
        "--output",
        type=Path,
    )
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    output = args.output or (
        ROOT
        / "logs"
        / "architecture_spikes"
        / f"{args.listener}-listener-crash.json"
    )
    try:
        result = asyncio.run(
            run_gateway_listener_crash_probe(
                runtime,
                case_id=args.case_id,
                listener=args.listener,
            )
        )
    except Exception as exc:
        (runtime.case_dir(args.case_id) / "ai" / "runtime" / "listener-crash.ready.json").unlink(
            missing_ok=True
        )
        code = (
            exc.code
            if isinstance(exc, GatewayListenerCrashProbeError)
            else "gateway_listener_crash_probe_exception"
        )
        failure = {
            "schema_version": "traceusb.runtime_listener_crash_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": code,
            "exception_type": type(exc).__name__,
        }
        _atomic_write_json(output, failure)
        print("gateway_listener_crash_status=failed")
        print(f"gateway_listener_crash_code={code}")
        print(f"gateway_listener_crash_output={output.resolve()}")
        return 1
    _atomic_write_json(output, result)
    print("gateway_listener_crash_status=pass")
    print(f"gateway_listener_crash_output={output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
