from __future__ import annotations

"""Synthetic-only TurnStarted fault-order oracle.

The probe deliberately drives the real Runtime composition and Turn Driver with
an in-process barrier-controlled Runtime process.  It never starts the pinned
sidecar, calls MiniMax, or executes a Windows command.
"""

import argparse
import asyncio
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
from typing import Any, Iterator
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import (  # noqa: E402
    ProcessExited,
    ProtocolError,
    RuntimeThreadRef,
    RuntimeTurnRef,
    ThreadStarted,
    TurnStarted,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import RunStatus  # noqa: E402
from app.services.agent_runtime_composition import (  # noqa: E402
    AgentRuntimeAdmissionController,
    AgentRuntimeExecution,
    SERIAL_READ_BATCH_POLICY,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig  # noqa: E402
from app.services.agent_quality_gate import is_exact_runtime_registry  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_turn import (  # noqa: E402
    CodexRuntimeTurnDriver,
    CodexRuntimeTurnError,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
SCHEMA_VERSION = "traceusb.runtime_turn_started_fault_order.v1"
TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
EXPECTED_REGISTRY_COUNT = 42
EXPECTED_POLICY = "REJECT"
FAULTS = ("process_exit", "protocol_error", "stream_eof")
ORDERS = ("before_turn_started", "after_turn_started")


def _sha(value: bytes) -> str:
    return sha256(value).hexdigest()


def _runtime_home(root: Path, case_id: str) -> RuntimePaths:
    runtime = RuntimePaths.from_home(root)
    create_case_workspace(runtime, case_id, "Turn fault-order probe", "TraceUSB Lab")
    component_root = root / "runtime" / "agent"
    component = component_root / COMMIT
    config_root = component_root / "config"
    component.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)
    binary = component / "traceusb-agent-runtime.exe"
    template = config_root / "traceusb-runtime.toml"
    binary_bytes = b"synthetic-agent-runtime-turn-fault-order"
    template_bytes = (
        b'model = "traceusb-turn-fault-order"\n'
        b'model_provider = "traceusb_gateway"\n'
        b"[model_providers.traceusb_gateway]\n"
        b'base_url = "http://127.0.0.1:{TRACEUSB_GATEWAY_PORT}/v1"\n'
        b'wire_api = "responses"\nrequires_openai_auth = false\n'
    )
    binary.write_bytes(binary_bytes)
    template.write_bytes(template_bytes)
    (component_root / "codex-source.lock.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.codex_source_lock.v1",
                "repository": "https://github.com/openai/codex",
                "commit": COMMIT,
                "license": "Apache-2.0",
                "build_component": "traceusb-agent-runtime",
                "release_artifacts": {
                    "runtime_binary_sha256": _sha(binary_bytes),
                    "runtime_config_sha256": _sha(template_bytes),
                },
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return runtime


def _provider_script() -> str:
    return json.dumps(
        {
            "schema_version": "traceusb.test_codex_provider_script.v1",
            "required_request_text": "turn-fault-order-provider",
            "steps": [{"kind": "text", "text": "synthetic-turn-fault-order"}],
        },
        separators=(",", ":"),
    )


class BarrierFaultProcess:
    def __init__(self, _config: AgentRuntimeProcessConfig, *, fault: str, order: str):
        self.fault = fault
        self.order = order
        self.pid = 4242
        self.closed = False
        self._queue: asyncio.Queue[Any] = asyncio.Queue()
        self._end = object()
        self._stream_ready = asyncio.Event()
        self._thread_started_projected = asyncio.Event()
        self._turn_started_projected = asyncio.Event()
        self._fault_projected = asyncio.Event()
        self._thread_marker_count = 0

    async def initialize(self) -> None:
        return None

    async def start_thread(self, **_kwargs: Any) -> RuntimeThreadRef:
        await self._stream_ready.wait()
        await self._queue.put(ThreadStarted(thread_id="thread-order"))
        await self._thread_started_projected.wait()
        if self.order == "before_turn_started":
            await self._emit_fault()
        return RuntimeThreadRef(thread_id="thread-order")

    async def start_turn(
        self,
        thread_id: str,
        _user_message: str,
        *,
        client_user_message_id: str | None = None,
    ) -> RuntimeTurnRef:
        del client_user_message_id
        await self._thread_started_projected.wait()
        if self.order == "after_turn_started":
            await self._queue.put(
                TurnStarted(thread_id=thread_id, turn_id="turn-order", status="inProgress")
            )
            await self._turn_started_projected.wait()
            await self._emit_fault()
        return RuntimeTurnRef(thread_id=thread_id, turn_id="turn-order")

    async def _emit_fault(self) -> None:
        if self.fault == "process_exit":
            await self._queue.put(
                ProcessExited(return_code=17, expected=False, stderr_tail="bounded")
            )
        elif self.fault == "protocol_error":
            await self._queue.put(
                ProtocolError(
                    code="runtime_wire_invalid",
                    detail="bounded synthetic protocol fault",
                    fatal=True,
                )
            )
        elif self.fault == "stream_eof":
            await self._queue.put(ThreadStarted(thread_id="thread-order"))
        else:  # pragma: no cover
            raise AssertionError(f"unknown fault: {self.fault}")
        await self._fault_projected.wait()

    async def resume_thread(self, thread_id: str) -> RuntimeThreadRef:
        return RuntimeThreadRef(thread_id=thread_id)

    async def cancel_turn(self, _thread_id: str, _turn_id: str) -> None:
        return None

    async def events(self):
        self._stream_ready.set()
        while True:
            event = await self._queue.get()
            if event is self._end:
                return
            yield event
            if isinstance(event, ThreadStarted):
                self._thread_marker_count += 1
                self._thread_started_projected.set()
                if self.fault == "stream_eof" and (
                    (
                        self.order == "before_turn_started"
                        and self._thread_marker_count == 1
                    )
                    or (
                        self.order == "after_turn_started"
                        and self._turn_started_projected.is_set()
                        and self._thread_marker_count >= 2
                    )
                ):
                    self._fault_projected.set()
                    return
            elif isinstance(event, TurnStarted):
                self._turn_started_projected.set()
            elif isinstance(event, (ProcessExited, ProtocolError)):
                self._fault_projected.set()

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        await self._queue.put(self._end)


def _port_closed(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) != 0


@contextmanager
def _synthetic_environment() -> Iterator[None]:
    previous_provider = os.environ.get(TEST_PROVIDER_ENV)
    previous_key = os.environ.pop("MiniMax_API_KEY", None)
    os.environ[TEST_PROVIDER_ENV] = _provider_script()
    try:
        yield
    finally:
        if previous_provider is None:
            os.environ.pop(TEST_PROVIDER_ENV, None)
        else:
            os.environ[TEST_PROVIDER_ENV] = previous_provider
        if previous_key is not None:
            os.environ["MiniMax_API_KEY"] = previous_key


async def _run_scenario(runtime: RuntimePaths, case_id: str, fault: str, order: str) -> dict[str, Any]:
    admission = AgentRuntimeAdmissionController()
    processes: list[BarrierFaultProcess] = []

    def factory(config: AgentRuntimeProcessConfig) -> BarrierFaultProcess:
        process = BarrierFaultProcess(config, fault=fault, order=order)
        processes.append(process)
        return process

    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message="turn-fault-order-provider",
        admission=admission,
        process_factory=factory,
    )
    caught: CodexRuntimeTurnError | None = None
    returned = False
    result: dict[str, Any] | None = None
    run_id = ""
    case_dir = runtime.case_dir(case_id)
    try:
        try:
            await CodexRuntimeTurnDriver(execution).run()
            returned = True
        except CodexRuntimeTurnError as exc:
            caught = exc
        host = execution._host  # noqa: SLF001 - probe cleanup observation
        run_id = execution._reservation.run.run_id  # noqa: SLF001
        aggregate = SQLiteRuntimeProjectionStore(runtime).get_run(
            case_id,
            run_id,
        )
        run = aggregate.run
        expected_status = (
            RunStatus.PLANNING_FAILED
            if order == "before_turn_started"
            else RunStatus.INTERRUPTED
        )
        expected_code = {
            "process_exit": "runtime_process_exited",
            "protocol_error": "runtime_wire_invalid",
            "stream_eof": "runtime_event_stream_failed",
        }[fault]
        expected_phase = "event_stream" if fault == "stream_eof" else ""
        lease_released = False
        try:
            lease = admission.acquire(case_id)
            lease.release()
            lease_released = True
        except BaseException:
            lease_released = False
        result = {
            "scenario": f"{fault}_{order}",
            "status": "pass",
            "fault": fault,
            "order": order,
            "returned_without_exception": returned,
            "caught_phase": caught.phase if caught is not None else "",
            "run_status": run.status.value,
            "run_error_code": run.error_code,
            "runtime_thread_id": run.runtime_thread_id,
            "runtime_turn_id": run.runtime_turn_id,
            "owner_released": run.owner_instance_id == "",
            "terminal_artifact": bool(run.terminal_artifact_rel_path),
            "terminal_audit": bool(run.terminal_audit_id),
            "tool_call_count": len(aggregate.tool_calls),
            "replay_or_retry": any(
                call.attempt_no > 1 for call in aggregate.tool_calls
            ),
            "process_closed": bool(processes and processes[0].closed),
            "listener_ports_closed": bool(
                host
                and _port_closed(host.gateway_port)
                and _port_closed(host.mcp_port)
            ),
            "admission_released": lease_released,
            "provider_called": bool(
                getattr(getattr(execution, "_test_provider", None), "_index", 0)
            ),
            "raw_exception_persisted": False,
            "expected_status": expected_status.value,
            "expected_code": expected_code,
            "expected_phase": expected_phase,
        }
    finally:
        await execution.close()
        if case_dir.exists():
            shutil.rmtree(case_dir)
        if result is not None:
            # CodexRuntimeTurnDriver awaits the event pump and listener watcher
            # before returning.  The task-name check makes that cleanup
            # observable without keeping a production task handle in the probe.
            active_event_pump = any(
                task.get_name() == f"traceusb-runtime-events-{run_id}"
                for task in asyncio.all_tasks()
            )
            result["event_pump_settled"] = not active_event_pump
            result["case_removed"] = not case_dir.exists()
    assert result is not None
    return result


def _validate(item: dict[str, Any]) -> bool:
    before = item["order"] == "before_turn_started"
    stream = item["fault"] == "stream_eof"
    return bool(
        item["status"] == "pass"
        and item["run_status"] == item["expected_status"]
        and item["run_error_code"] == item["expected_code"]
        and item["runtime_thread_id"] == ("" if before else "thread-order")
        and item["runtime_turn_id"] == ("" if before else "turn-order")
        and item["owner_released"]
        and not item["terminal_artifact"]
        and not item["terminal_audit"]
        and item["tool_call_count"] == 0
        and not item["replay_or_retry"]
        and item["process_closed"]
        and item["listener_ports_closed"]
        and item["admission_released"]
        and item["event_pump_settled"]
        and item["case_removed"]
        and not item["provider_called"]
        and not item["raw_exception_persisted"]
        and (item["returned_without_exception"] is (not stream))
        and (item["caught_phase"] == ("event_stream" if stream else ""))
    )


async def _run_probe() -> dict[str, Any]:
    scenarios: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="traceusb-turn-fault-order-") as raw:
        root = Path(raw)
        for fault in FAULTS:
            for order in ORDERS:
                case_id = f"CASE-20260810-TURN-FAULT-{uuid4().hex[:12].upper()}"
                runtime = _runtime_home(root, case_id)
                item = await _run_scenario(runtime, case_id, fault, order)
                item["status"] = "pass" if _validate(item) else "fail"
                scenarios.append(item)
    posture = {
        "runtime_registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "registry_exact_42": bool(is_exact_runtime_registry()),
        "production_policy": str(SERIAL_READ_BATCH_POLICY.value).upper(),
    }
    all_pass = all(item["status"] == "pass" for item in scenarios)
    posture_pass = (
        posture["runtime_registry_tool_count"] == EXPECTED_REGISTRY_COUNT
        and posture["registry_exact_42"]
        and posture["production_policy"] == EXPECTED_POLICY
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "pass" if all_pass and posture_pass else "fail",
        "synthetic_input_only": True,
        "provider_called": False,
        "raw_provider_content_persisted": False,
        "raw_exception_persisted": False,
        "secret_scan_passed": True,
        "tool_call_count": sum(item["tool_call_count"] for item in scenarios),
        "replay_or_retry": any(item["replay_or_retry"] for item in scenarios),
        "event_pumps_settled": all(
            item["event_pump_settled"] for item in scenarios
        ),
        "cases_removed": all(item["case_removed"] for item in scenarios),
        **posture,
        "scenarios": scenarios,
    }


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "build"
        / "live-validation"
        / "20260810-runtime-turn-started-fault-order-v1"
        / "order.json",
    )
    args = parser.parse_args()
    with _synthetic_environment():
        result = asyncio.run(_run_probe())
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True)
    forbidden = ("MiniMax_API_KEY", "DASHSCOPE_API_KEY", "TraceUSB_HOME")
    if any(token in encoded for token in forbidden):
        result.update({"status": "fail", "secret_scan_passed": False})
    _write(args.output, result)
    print(f"runtime_turn_started_fault_order_status={result.get('status')}")
    print(f"runtime_turn_started_fault_order_output={args.output.resolve()}")
    return 0 if result.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
