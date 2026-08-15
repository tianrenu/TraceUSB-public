from __future__ import annotations

import asyncio
from hashlib import sha256
import json
from pathlib import Path
import socket
from typing import Any

import pytest

from app.application.agent_runtime import (
    ProcessExited,
    ProtocolError,
    RuntimeProtocolFailure,
    RuntimeThreadRef,
    RuntimeTurnRef,
    ThreadStarted,
    TurnStarted,
)
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import RunStatus
from app.services.agent_runtime_composition import (
    AgentRuntimeAdmissionController,
    AgentRuntimeExecution,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig
from app.services.cases import create_case_workspace
from app.services.codex_runtime_turn import (
    CodexRuntimeTurnDriver,
    CodexRuntimeTurnError,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
CASE_ID = "CASE-20260810-TURN-FAULT-ORDER"
TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"


def _sha(value: bytes) -> str:
    return sha256(value).hexdigest()


def _runtime_home(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Turn fault order", "TraceUSB Lab")
    component_root = tmp_path / "runtime" / "agent"
    component = component_root / COMMIT
    config_root = component_root / "config"
    component.mkdir(parents=True)
    config_root.mkdir(parents=True)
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
    """Synthetic process that makes the event order observable without sleeps."""

    def __init__(
        self,
        _config: AgentRuntimeProcessConfig,
        *,
        fault: str,
        order: str,
    ):
        self.fault = fault
        self.order = order
        self.pid = 4242
        self.closed = False
        self.cancelled: tuple[str, str] | None = None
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
                TurnStarted(
                    thread_id=thread_id,
                    turn_id="turn-order",
                    status="inProgress",
                )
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
            # A no-op ThreadStarted marker lets the generator set the barrier
            # after the projector has consumed the marker, then the stream ends.
            await self._queue.put(ThreadStarted(thread_id="thread-order"))
        else:  # pragma: no cover - parametrization guard
            raise AssertionError(f"unknown fault: {self.fault}")
        await self._fault_projected.wait()

    async def resume_thread(self, thread_id: str) -> RuntimeThreadRef:
        return RuntimeThreadRef(thread_id=thread_id)

    async def cancel_turn(self, thread_id: str, turn_id: str) -> None:
        self.cancelled = (thread_id, turn_id)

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


@pytest.mark.parametrize("fault", ["process_exit", "protocol_error", "stream_eof"])
@pytest.mark.parametrize("order", ["before_turn_started", "after_turn_started"])
def test_turn_fault_order_preserves_durable_identity_and_safe_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fault: str,
    order: str,
):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    monkeypatch.setenv(TEST_PROVIDER_ENV, _provider_script())
    runtime = _runtime_home(tmp_path)
    admission = AgentRuntimeAdmissionController()
    processes: list[BarrierFaultProcess] = []

    def factory(config: AgentRuntimeProcessConfig) -> BarrierFaultProcess:
        process = BarrierFaultProcess(config, fault=fault, order=order)
        processes.append(process)
        return process

    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="turn-fault-order-provider",
        admission=admission,
        process_factory=factory,
    )
    host_ports: tuple[int, int] | None = None
    result = None
    caught: CodexRuntimeTurnError | None = None
    try:
        result = asyncio.run(CodexRuntimeTurnDriver(execution).run())
    except CodexRuntimeTurnError as exc:
        caught = exc

    if execution._host is not None:  # noqa: SLF001 - integration cleanup assertion
        host_ports = (execution._host.gateway_port, execution._host.mcp_port)  # noqa: SLF001
    aggregate = SQLiteRuntimeProjectionStore(runtime).get_run(
        CASE_ID,
        execution._reservation.run.run_id,  # noqa: SLF001
    )
    run = aggregate.run
    expected_status = (
        RunStatus.PLANNING_FAILED
        if order == "before_turn_started"
        else RunStatus.INTERRUPTED
    )
    expected_phase = "event_stream" if fault == "stream_eof" else "runtime_process"
    assert run.status is expected_status
    assert not run.terminal_artifact_rel_path
    assert not run.terminal_audit_id
    assert aggregate.tool_calls == []
    assert run.owner_instance_id == ""
    assert run.runtime_thread_id == ("" if order == "before_turn_started" else "thread-order")
    assert run.runtime_turn_id == ("" if order == "before_turn_started" else "turn-order")
    if fault == "stream_eof":
        assert caught is not None
        assert caught.phase == expected_phase
        assert str(caught) == "Runtime event stream failed."
    else:
        assert caught is None
        assert result is not None
        assert result.run.run_id == run.run_id
    expected_code = {
        "process_exit": "runtime_process_exited",
        "protocol_error": "runtime_wire_invalid",
        "stream_eof": "runtime_event_stream_failed",
    }[fault]
    assert run.error_code == expected_code
    assert "secret" not in run.error_detail.lower()
    assert "path" not in run.error_detail.lower()
    assert processes and processes[0].closed is True
    assert host_ports is not None and all(_port_closed(port) for port in host_ports)
    lease = admission.acquire(CASE_ID)
    lease.release()
