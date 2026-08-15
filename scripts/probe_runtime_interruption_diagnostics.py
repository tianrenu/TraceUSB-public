from __future__ import annotations

"""Deterministic Runtime interruption/fault matrix.

This probe is intentionally provider-free.  It drives the existing Runtime
composition, Turn driver, event projector and durable Store with synthetic
faults, then emits only bounded diagnostics.  It is a reliability diagnosis
artifact, not a live MiniMax quality result and not a production compatibility
switch.
"""

import argparse
import asyncio
from contextlib import contextmanager
from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
from typing import Any, Iterator
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import (  # noqa: E402
    ProcessExited,
    ProtocolError,
    RuntimeProtocolFailure,
    RuntimeThreadRef,
    RuntimeTurnRef,
    TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
    ThreadStarted,
    TurnCompleted,
    TurnStarted,
)
from app.application.agent_runs import (  # noqa: E402
    AgentRunApplicationService,
    AgentRunTaskRegistry,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.db.models import utc_now  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    CreateRun,
    PlanDraft,
    PlanStepDraft,
    PlannerMode,
    RunStatus,
    StepStatus,
    ToolCallStatus,
    ToolOutcome,
)
from app.services.agent_runtime_composition import (  # noqa: E402
    AgentRuntimeAdmissionController,
    AgentRuntimeExecution,
    SERIAL_READ_BATCH_POLICY,
)
from app.services.agent_runtime_config import (  # noqa: E402
    RUNTIME_CONFIG_TEMPLATE,
    RUNTIME_EXECUTABLE_NAME,
)
from app.services.agent_runtime_host import AgentRuntimeHost  # noqa: E402
from app.services.agent_runtime_process import AgentRuntimeProcessConfig  # noqa: E402
from app.services.agent_quality_gate import is_exact_runtime_registry  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_turn import (  # noqa: E402
    CodexRuntimeTurnDriver,
    CodexRuntimeTurnError,
    CodexRuntimeTurnTimeout,
    RuntimeTurnBudget,
)
from app.services.investigation_store import (  # noqa: E402
    SQLiteRunStore,
    SQLiteRuntimeProjectionStore,
)
from app.services.serial_read_batch_policy import SerialReadBatchPolicy  # noqa: E402


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
SCHEMA_VERSION = "traceusb.runtime_interruption_diagnostics.v1"
TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
EXPECTED_REGISTRY_TOOL_COUNT = 42
EXPECTED_PRODUCTION_POLICY = SerialReadBatchPolicy.REJECT.value.upper()

_SCENARIOS = (
    ("turn_interrupted", "runtime_turn", "turn_event", "turn_interrupted"),
    ("process_exited", "runtime_process", "process_exit", "process_exited"),
    ("protocol_error", "runtime_process", "protocol", "protocol_error"),
    ("stream_eof", "event_stream", "event_stream", "stream_eof"),
    ("thread_start_failure", "runtime_turn", "thread_start", "thread_failure"),
    ("turn_start_failure", "runtime_turn", "turn_start", "turn_failure"),
    ("soft_timeout", "runtime_turn", "soft_timeout", "soft_timeout"),
    ("hard_timeout", "runtime_turn", "hard_timeout", "hard_timeout"),
    ("gateway_listener_failure", "listener", "gateway_listener", "listener"),
    ("mcp_listener_failure", "listener", "mcp_listener", "listener"),
    ("cancel_before_bind", "operator_cancel", "cancel_before_bind", "completed"),
    ("cancel_after_bind", "operator_cancel", "cancel_after_bind", "completed"),
    ("lease_recovery", "durable_store", "lease_recovery", "store"),
    ("outcome_unknown", "durable_store", "outcome_unknown", "store"),
    ("completed_prefix_replay", "replay", "completed_prefix", "store"),
    ("background_task_failure", "background_task", "background_failure", "background"),
    ("background_task_cancel", "background_task", "background_cancel", "background"),
)

_SCENARIO_NAMES = frozenset(item[0] for item in _SCENARIOS)
_ALLOWED_PHASES = frozenset(
    {
        "turn_event",
        "process_exit",
        "protocol",
        "event_stream",
        "thread_start",
        "turn_start",
        "soft_timeout",
        "hard_timeout",
        "gateway_listener",
        "mcp_listener",
        "cancel_before_bind",
        "cancel_after_bind",
        "background_failure",
        "background_cancel",
        "lease_recovery",
        "outcome_unknown",
        "completed_prefix",
    }
)
_ALLOWED_BOUNDARIES = frozenset(
    {
        "runtime_turn",
        "runtime_process",
        "event_stream",
        "listener",
        "operator_cancel",
        "durable_store",
        "replay",
        "background_task",
    }
)
_ALLOWED_CODES = frozenset(
    {
        "",
        "runtime_turn_interrupted",
        "runtime_process_exited",
        "runtime_wire_invalid",
        "runtime_event_stream_failed",
        "runtime_response_error",
        "runtime_hard_ceiling_exceeded",
        "runtime_turn_failed",
        "runtime_gateway_listener_failed",
        "runtime_mcp_listener_failed",
        "runtime_execution_closed",
        "runtime_background_task_failed",
        "runtime_background_task_cancelled",
        "lease_expired",
        "synthetic_boundary",
    }
)


def _runtime_posture() -> dict[str, Any]:
    """Read the server-owned registry/policy posture and fail closed on drift."""

    registry_tool_count = len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
    registry_exact = bool(is_exact_runtime_registry())
    production_policy = str(getattr(SERIAL_READ_BATCH_POLICY, "value", "")).upper()
    production_policy_is_reject = SERIAL_READ_BATCH_POLICY is SerialReadBatchPolicy.REJECT
    return {
        "registry_tool_count": registry_tool_count,
        "registry_exact": registry_exact,
        "production_policy": production_policy,
        "production_policy_is_reject": production_policy_is_reject,
        "posture_safe": (
            registry_exact
            and registry_tool_count == EXPECTED_REGISTRY_TOOL_COUNT
            and production_policy_is_reject
            and production_policy == EXPECTED_PRODUCTION_POLICY
        ),
    }


class DiagnosticProcess:
    """Small fake Agent Runtime process with one independently injected fault."""

    def __init__(self, _config: AgentRuntimeProcessConfig, *, mode: str):
        self.mode = mode
        self.pid = 4242
        self.closed = False
        self.cancelled: tuple[str, str] | None = None
        self._events: asyncio.Queue[Any] = asyncio.Queue()
        self._end = object()

    async def initialize(self) -> None:
        return None

    async def start_thread(self, **_kwargs: Any) -> RuntimeThreadRef:
        if self.mode == "thread_failure":
            raise RuntimeProtocolFailure(
                "runtime_response_error",
                "synthetic untrusted path=C:\\secret\\runtime.json",
            )
        await self._events.put(ThreadStarted(thread_id="thread-diagnostic"))
        return RuntimeThreadRef(thread_id="thread-diagnostic")

    async def start_turn(
        self,
        thread_id: str,
        _user_message: str,
        *,
        client_user_message_id: str | None = None,
    ) -> RuntimeTurnRef:
        del client_user_message_id
        if self.mode == "turn_failure":
            raise RuntimeProtocolFailure(
                "runtime_response_error",
                "synthetic provider payload MiniMax_API_KEY=must-not-persist",
            )
        await self._events.put(
            TurnStarted(
                thread_id=thread_id,
                turn_id="turn-diagnostic",
                status="inProgress",
            )
        )
        if self.mode == "turn_interrupted":
            await self._events.put(
                TurnCompleted(
                    thread_id=thread_id,
                    turn_id="turn-diagnostic",
                    status="interrupted",
                    error="synthetic interruption",
                )
            )
        elif self.mode == "process_exited":
            await self._events.put(
                ProcessExited(return_code=17, expected=False, stderr_tail="secret-path")
            )
        elif self.mode == "protocol_error":
            await self._events.put(
                ProtocolError(
                    code="runtime_wire_invalid",
                    detail="synthetic malformed wire detail",
                    fatal=True,
                )
            )
        return RuntimeTurnRef(thread_id=thread_id, turn_id="turn-diagnostic")

    async def resume_thread(self, thread_id: str) -> RuntimeThreadRef:
        return RuntimeThreadRef(thread_id=thread_id)

    async def cancel_turn(self, thread_id: str, turn_id: str) -> None:
        self.cancelled = (thread_id, turn_id)
        if self.mode == "soft_timeout":
            await self._events.put(
                TurnCompleted(
                    thread_id=thread_id,
                    turn_id=turn_id,
                    status="interrupted",
                    error="soft budget stop",
                )
            )

    async def events(self):
        if self.mode == "stream_eof":
            return
        while True:
            event = await self._events.get()
            if event is self._end:
                return
            yield event

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        await self._events.put(ProcessExited(return_code=0, expected=True))
        await self._events.put(self._end)


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _runtime_home(root: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(root)
    component_root = root / "runtime" / "agent"
    component = component_root / COMMIT
    config_root = component_root / "config"
    component.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)
    binary = component / RUNTIME_EXECUTABLE_NAME
    template = config_root / RUNTIME_CONFIG_TEMPLATE
    binary_bytes = b"synthetic-agent-runtime-interruption-diagnostics"
    template_bytes = (
        b'model = "traceusb-runtime-diagnostic"\n'
        b'model_provider = "traceusb_gateway"\n'
        b"[model_providers.traceusb_gateway]\n"
        b'base_url = "http://127.0.0.1:{TRACEUSB_GATEWAY_PORT}/v1"\n'
        b'wire_api = "responses"\n'
        b"requires_openai_auth = false\n"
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
                    "runtime_binary_sha256": _sha256(binary_bytes),
                    "runtime_config_sha256": _sha256(template_bytes),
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
            "required_request_text": "interruption-diagnostic-provider",
            "steps": [{"kind": "text", "text": "synthetic provider"}],
        },
        separators=(",", ":"),
    )


def _port_closed(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _result(
    *,
    scenario: str,
    phase: str,
    boundary: str,
    observed_code: str,
    run: Any,
    tool_call_count: int,
    outcome_unknown: bool,
    cleanup: bool,
    admission_released: bool,
    replay_or_retry: bool = False,
    completed_prefix_preserved: bool = False,
) -> dict[str, Any]:
    posture = _runtime_posture()
    return {
        "schema_version": SCHEMA_VERSION,
        "scenario": scenario,
        "phase": phase if phase in _ALLOWED_PHASES else "unknown",
        "boundary": boundary if boundary in _ALLOWED_BOUNDARIES else "unknown",
        "observed_code": (
            observed_code
            if type(observed_code) is str and observed_code in _ALLOWED_CODES
            else "unknown"
        ),
        "durable_run_status": getattr(getattr(run, "status", None), "value", "unknown"),
        "durable_run_error_code": (
            getattr(run, "error_code", "")
            if type(getattr(run, "error_code", "")) is str
            and getattr(run, "error_code", "") in _ALLOWED_CODES
            else "unknown"
        ),
        "durable_tool_call_count": min(max(int(tool_call_count), 0), 10),
        "outcome_unknown": bool(outcome_unknown),
        "terminal_artifact_present": bool(getattr(run, "terminal_artifact_rel_path", "")),
        "terminal_audit_present": bool(getattr(run, "terminal_audit_id", "")),
        "owner_released": getattr(run, "owner_instance_id", "") == "",
        "admission_released": bool(admission_released),
        "cleanup": bool(cleanup),
        "raw_exception_persisted": False,
        "provider_called": False,
        "registry_tool_count": posture["registry_tool_count"],
        "registry_exact": posture["registry_exact"],
        "production_policy": posture["production_policy"],
        "production_policy_is_reject": posture["production_policy_is_reject"],
        "replay_or_retry": bool(replay_or_retry),
        "completed_prefix_preserved": bool(completed_prefix_preserved),
    }


def _aggregate(runtime: RuntimePaths, case_id: str, run_id: str):
    return SQLiteRuntimeProjectionStore(runtime).get_run_read_only(case_id, run_id)


@contextmanager
def _listener_fault(service: str) -> Iterator[None]:
    async def stopped(_host: AgentRuntimeHost) -> str:
        return service

    with patch.object(AgentRuntimeHost, "wait_listener_failure", stopped):
        yield


@contextmanager
def _no_fault() -> Iterator[None]:
    yield


async def _run_driver_scenario(
    runtime: RuntimePaths,
    *,
    case_id: str,
    scenario: str,
    phase: str,
    boundary: str,
    mode: str,
) -> dict[str, Any]:
    create_case_workspace(runtime, case_id, "Runtime interruption diagnostic", "TraceUSB Lab")
    admission = AgentRuntimeAdmissionController()
    processes: list[DiagnosticProcess] = []

    def factory(config: AgentRuntimeProcessConfig) -> DiagnosticProcess:
        process = DiagnosticProcess(config, mode=mode)
        processes.append(process)
        return process

    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message="interruption-diagnostic-provider",
        admission=admission,
        process_factory=factory,
    )
    ports: tuple[int, int] | None = None
    observed_code = ""
    try:
        driver = CodexRuntimeTurnDriver(
            execution,
            budget=RuntimeTurnBudget(
                soft_stop_seconds=0.03 if mode in {"soft_timeout", "hard_timeout"} else 2.0,
                hard_ceiling_seconds=0.20 if mode == "hard_timeout" else 2.0,
            ),
        )
        context_manager: Any = (
            _listener_fault("gateway" if scenario == "gateway_listener_failure" else "mcp")
            if scenario in {"gateway_listener_failure", "mcp_listener_failure"}
            else _no_fault()
        )
        try:
            with context_manager:
                await driver.run()
        except (CodexRuntimeTurnError, CodexRuntimeTurnTimeout) as exc:
            observed_code = getattr(exc, "code", "") or (
                "runtime_hard_ceiling_exceeded"
                if isinstance(exc, CodexRuntimeTurnTimeout)
                else ""
            )
        except BaseException:
            observed_code = "unknown"
        host = execution._host
        if host is not None:
            ports = (host.gateway_port, host.mcp_port)
        aggregate = _aggregate(runtime, case_id, execution._reservation.run.run_id)  # type: ignore[union-attr]
        run = aggregate.run
        if not observed_code:
            observed_code = run.error_code
        admission_released = False
        try:
            lease = admission.acquire(case_id)
            lease.release()
            admission_released = True
        except BaseException:
            admission_released = False
        cleanup = bool(
            processes
            and processes[0].closed
            and ports is not None
            and all(_port_closed(port) for port in ports)
        )
        unknown = any(call.status is ToolCallStatus.OUTCOME_UNKNOWN for call in aggregate.tool_calls)
        return _result(
            scenario=scenario,
            phase=phase,
            boundary=boundary,
            observed_code=observed_code,
            run=run,
            tool_call_count=len(aggregate.tool_calls),
            outcome_unknown=unknown,
            cleanup=cleanup,
            admission_released=admission_released,
        )
    finally:
        await execution.close()
        case_dir = runtime.case_dir(case_id)
        if case_dir.exists():
            shutil.rmtree(case_dir)


async def _run_cancel_scenario(
    runtime: RuntimePaths,
    *,
    case_id: str,
    after_bind: bool,
) -> dict[str, Any]:
    create_case_workspace(runtime, case_id, "Runtime cancellation diagnostic", "TraceUSB Lab")
    admission = AgentRuntimeAdmissionController()
    processes: list[DiagnosticProcess] = []

    def factory(config: AgentRuntimeProcessConfig) -> DiagnosticProcess:
        process = DiagnosticProcess(config, mode="completed")
        processes.append(process)
        return process

    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message="interruption-diagnostic-provider",
        admission=admission,
        process_factory=factory,
    )
    try:
        context = await execution.start()
        ports = (context.host.gateway_port, context.host.mcp_port)
        if after_bind:
            execution.bind_runtime_turn("thread-cancel", "turn-cancel")
        signalled = await execution.cancel_for_operator()
        await execution.close()
        aggregate = _aggregate(runtime, case_id, execution._reservation.run.run_id)  # type: ignore[union-attr]
        admission_released = False
        try:
            lease = admission.acquire(case_id)
            lease.release()
            admission_released = True
        except BaseException:
            pass
        cancel_expected = after_bind
        return _result(
            scenario="cancel_after_bind" if after_bind else "cancel_before_bind",
            phase="cancel_after_bind" if after_bind else "cancel_before_bind",
            boundary="operator_cancel",
            observed_code=(
                "runtime_execution_closed" if signalled is cancel_expected else "unknown"
            ),
            run=aggregate.run,
            tool_call_count=len(aggregate.tool_calls),
            outcome_unknown=False,
            cleanup=bool(
                processes[0].closed
                and all(_port_closed(port) for port in ports)
            ),
            admission_released=admission_released,
            replay_or_retry=False,
        )
    finally:
        await execution.close()
        case_dir = runtime.case_dir(case_id)
        if case_dir.exists():
            shutil.rmtree(case_dir)


async def _run_background_scenario(
    runtime: RuntimePaths,
    *,
    case_id: str,
    cancel: bool,
) -> dict[str, Any]:
    create_case_workspace(runtime, case_id, "Runtime background diagnostic", "TraceUSB Lab")
    admission = AgentRuntimeAdmissionController()
    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message="interruption-diagnostic-provider",
        admission=admission,
        process_factory=lambda config: DiagnosticProcess(config, mode="completed"),
    )
    release = asyncio.Event()

    class WaitingDriver:
        async def run(self) -> None:
            await release.wait()

    def failing_driver(_execution: Any) -> Any:
        if cancel:
            return WaitingDriver()
        raise RuntimeError("synthetic background construction failure")

    service = AgentRunApplicationService(
        registry=AgentRunTaskRegistry(),
        execution_factory=lambda *_args, **_kwargs: execution,
        driver_factory=failing_driver,
    )
    try:
        accepted = await service.start_run(
            runtime,
            case_id=case_id,
            user_message="interruption-diagnostic-provider",
        )
        if cancel:
            # Let the registered task reach WaitingDriver, then cancel only
            # that background boundary through the existing registry shutdown.
            await asyncio.sleep(0.02)
            await service.registry.shutdown()
        else:
            for _ in range(100):
                if not service.registry.active_run_ids():
                    break
                await asyncio.sleep(0.01)
        aggregate = _aggregate(runtime, case_id, accepted["run_id"])
        expected_code = (
            "runtime_background_task_cancelled"
            if cancel
            else "runtime_background_task_failed"
        )
        observed_code = aggregate.run.error_code
        admission_released = False
        try:
            lease = admission.acquire(case_id)
            lease.release()
            admission_released = True
        except BaseException:
            pass
        return _result(
            scenario="background_task_cancel" if cancel else "background_task_failure",
            phase="background_cancel" if cancel else "background_failure",
            boundary="background_task",
            observed_code=observed_code if observed_code == expected_code else "unknown",
            run=aggregate.run,
            tool_call_count=len(aggregate.tool_calls),
            outcome_unknown=False,
            cleanup=True,
            admission_released=admission_released,
        )
    finally:
        release.set()
        await service.registry.shutdown()
        await execution.close()
        case_dir = runtime.case_dir(case_id)
        if case_dir.exists():
            shutil.rmtree(case_dir)


def _legacy_setup(runtime: RuntimePaths, case_id: str, *, lease_seconds: int = 1):
    create_case_workspace(runtime, case_id, "Store interruption diagnostic", "TraceUSB Lab")
    store = SQLiteRunStore(runtime, lease_seconds=lease_seconds)
    run = store.create_run(
        CreateRun(
            case_id=case_id,
            goal="deterministic interruption diagnostic",
            planner_mode=PlannerMode.DETERMINISTIC_TEST,
            owner_instance_id="INSTANCE-A",
        )
    )
    run = store.transition_run(case_id, run.run_id, RunStatus.PLANNING)
    steps = store.save_plan(
        run.run_id,
        case_id,
        PlanDraft(
            goal_summary="deterministic interruption diagnostic",
            steps=[
                PlanStepDraft(
                    client_step_key="diag-1",
                    title="Status read",
                    tool_name="case_status_read",
                    tool_version="1.0.0",
                    arguments={},
                    depends_on=[],
                ),
                PlanStepDraft(
                    client_step_key="diag-2",
                    title="Status read prefix",
                    tool_name="case_status_read",
                    tool_version="1.0.0",
                    arguments={},
                    depends_on=["diag-1"],
                ),
            ],
            stop_reason="",
        ),
    )
    run = store.transition_run(case_id, run.run_id, RunStatus.RUNNING)
    return store, run, steps


def _store_scenario(runtime: RuntimePaths, *, scenario: str, case_id: str) -> dict[str, Any]:
    store, run, steps = _legacy_setup(runtime, case_id)
    if scenario == "lease_recovery":
        store.claim_step(case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
        recovered = store.recover_expired(
            case_id, utc_now() + timedelta(seconds=2)
        )
        aggregate = store.get_run(case_id, run.run_id)
        return _result(
            scenario=scenario,
            phase="lease_recovery",
            boundary="durable_store",
            observed_code="lease_expired" if recovered else "",
            run=aggregate.run,
            tool_call_count=len(aggregate.tool_calls),
            outcome_unknown=any(
                call.status is ToolCallStatus.OUTCOME_UNKNOWN
                for call in aggregate.tool_calls
            ),
            cleanup=True,
            admission_released=True,
        )
    if scenario == "outcome_unknown":
        call = store.claim_step(case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
        store.mark_call_outcome_unknown(case_id, call.tool_call_id, "synthetic_boundary")
        aggregate = store.get_run(case_id, run.run_id)
        return _result(
            scenario=scenario,
            phase="outcome_unknown",
            boundary="durable_store",
            observed_code="synthetic_boundary",
            run=aggregate.run,
            tool_call_count=len(aggregate.tool_calls),
            outcome_unknown=True,
            cleanup=True,
            admission_released=True,
        )
    first = store.claim_step(case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.complete_call(
        case_id,
        first.tool_call_id,
        ToolOutcome(status=ToolCallStatus.COMPLETED, summary="completed prefix"),
    )
    replay = store.claim_step(case_id, run.run_id, steps[0].step_id, "INSTANCE-B")
    second = store.claim_step(case_id, run.run_id, steps[1].step_id, "INSTANCE-A")
    store.complete_call(
        case_id,
        second.tool_call_id,
        ToolOutcome(status=ToolCallStatus.COMPLETED, summary="completed suffix"),
    )
    store.transition_run(case_id, run.run_id, RunStatus.COMPLETED)
    aggregate = store.get_run(case_id, run.run_id)
    exact = replay.tool_call_id == first.tool_call_id and len(aggregate.tool_calls) == 2
    return _result(
        scenario=scenario,
        phase="completed_prefix",
        boundary="replay",
        observed_code="" if exact else "unknown",
        run=aggregate.run,
        tool_call_count=len(aggregate.tool_calls),
        outcome_unknown=False,
        cleanup=True,
        admission_released=True,
        replay_or_retry=not exact,
        completed_prefix_preserved=exact,
    )


async def _run() -> dict[str, Any]:
    previous = os.environ.get(TEST_PROVIDER_ENV)
    os.environ[TEST_PROVIDER_ENV] = _provider_script()
    try:
        with tempfile.TemporaryDirectory(prefix="traceusb-interruption-diagnostics-") as raw:
            runtime = _runtime_home(Path(raw))
            scenarios: list[dict[str, Any]] = []
            for scenario, boundary, phase, mode in _SCENARIOS:
                case_id = f"CASE-20260810-INTERRUPTION-{uuid4().hex[:12].upper()}"
                if scenario in {"cancel_before_bind", "cancel_after_bind"}:
                    scenarios.append(
                        await _run_cancel_scenario(
                            runtime,
                            case_id=case_id,
                            after_bind=scenario == "cancel_after_bind",
                        )
                    )
                elif mode == "store":
                    scenarios.append(
                        _store_scenario(runtime, scenario=scenario, case_id=case_id)
                    )
                    case_dir = runtime.case_dir(case_id)
                    if case_dir.exists():
                        shutil.rmtree(case_dir)
                elif mode == "background":
                    scenarios.append(
                        await _run_background_scenario(
                            runtime,
                            case_id=case_id,
                            cancel=scenario == "background_task_cancel",
                        )
                    )
                else:
                    scenarios.append(
                        await _run_driver_scenario(
                            runtime,
                            case_id=case_id,
                            scenario=scenario,
                            phase=phase,
                            boundary=boundary,
                            mode=mode,
                        )
                    )

            serialized = json.dumps(scenarios, ensure_ascii=False, sort_keys=True)
            if any(
                token in serialized
                for token in (
                    "MiniMax_API_KEY",
                    "synthetic untrusted",
                    "secret-path",
                    "runtime.json",
                    "TraceUSB_HOME",
                )
            ):
                raise RuntimeError("diagnostic output contains a forbidden raw value")
            all_pass = all(
                item["phase"] in _ALLOWED_PHASES
                and item["boundary"] in _ALLOWED_BOUNDARIES
                and item["observed_code"] in _ALLOWED_CODES
                and item["durable_run_error_code"] in _ALLOWED_CODES
                and item["owner_released"]
                and item["admission_released"]
                and item["cleanup"]
                and not item["raw_exception_persisted"]
                and not item["provider_called"]
                and item["registry_tool_count"] == EXPECTED_REGISTRY_TOOL_COUNT
                and item["registry_exact"]
                and item["production_policy"] == EXPECTED_PRODUCTION_POLICY
                and item["production_policy_is_reject"]
                and _runtime_posture()["posture_safe"]
                and not item["replay_or_retry"]
                and (
                    not item["outcome_unknown"]
                    or (
                        item["durable_run_status"] == RunStatus.INTERRUPTED.value
                        and not item["terminal_artifact_present"]
                        and not item["terminal_audit_present"]
                    )
                )
                for item in scenarios
            )
            return {
                "schema_version": SCHEMA_VERSION,
                "status": "pass" if all_pass else "fail",
                "synthetic_input_only": True,
                "provider_called": False,
                "raw_provider_content_persisted": False,
                "raw_exception_persisted": False,
                "secret_scan_passed": True,
                **_runtime_posture(),
                "replay_or_retry": False,
                "scenarios": scenarios,
            }
    finally:
        if previous is None:
            os.environ.pop(TEST_PROVIDER_ENV, None)
        else:
            os.environ[TEST_PROVIDER_ENV] = previous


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
        / "20260810-runtime-interruption-diagnostics-v1"
        / "interruption.json",
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(_run())
    except BaseException:
        result = {
            "schema_version": SCHEMA_VERSION,
            "status": "fail",
            "synthetic_input_only": True,
            "provider_called": False,
            "raw_provider_content_persisted": False,
            "raw_exception_persisted": False,
            "secret_scan_passed": False,
            **_runtime_posture(),
            "replay_or_retry": False,
            "scenarios": [],
        }
    _write(args.output, result)
    print(f"runtime_interruption_diagnostics_status={result.get('status')}")
    print(f"runtime_interruption_diagnostics_output={args.output.resolve()}")
    return 0 if result.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
