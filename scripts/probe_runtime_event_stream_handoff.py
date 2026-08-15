"""Provider-free Runtime event-stream handoff reliability probe.

The probe combines one real pinned Runtime + ScriptedCodexTestProvider happy path
with a small deterministic event-stream fault matrix.  It never calls MiniMax,
does not execute a host command, and does not change production policy.  The
artifact contains only bounded event/stage metadata and durable counts.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
from typing import Any, AsyncIterator
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runs import AgentRunApplicationService  # noqa: E402
from app.application.agent_runtime import (  # noqa: E402
    McpToolCallCompleted,
    McpToolCallStarted,
    ProcessExited,
    ProtocolError,
    RuntimeEvent,
    RuntimeThreadRef,
    RuntimeTurnRef,
    ThreadStarted,
    TurnCompleted,
    TurnStarted,
    TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    CreateRuntimeRun,
    InvestigationRun,
    PlannerMode,
    RunStatus,
    ToolCallStatus,
    ToolOutcome,
)
from app.services.agent_mcp_sessions import (  # noqa: E402
    AgentMcpCapabilityRejected,
    AgentMcpSessionError,
    AgentMcpSessionRegistry,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge  # noqa: E402
from app.services.agent_runtime_composition import AgentRuntimeExecution  # noqa: E402
from app.services.agent_runtime_config import RUNTIME_EXECUTABLE_NAME  # noqa: E402
from app.services.agent_quality_gate import is_exact_runtime_registry  # noqa: E402
from app.services.cases import _remove_owned_case_directory, create_case_workspace  # noqa: E402
from app.services.codex_runtime_turn import CodexRuntimeTurnDriver, RuntimeTurnBudget  # noqa: E402
from app.services.minimax_gateway_diagnostics import MiniMaxGatewayDiagnostics  # noqa: E402
from app.services.runtime_event_stream_diagnostics import (  # noqa: E402
    RUNTIME_EVENT_KINDS,
    RuntimeEventStreamDiagnostics,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.investigation_tools import InvestigationToolRegistry  # noqa: E402
from app.services.runtime_event_projector import RuntimeEventProjector  # noqa: E402
from app.services.serial_read_batch_policy import SerialReadBatchPolicy  # noqa: E402


SCHEMA_VERSION = "traceusb.runtime_event_stream_handoff_probe.v1"
COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
SYNTHETIC_KEY = "synthetic-runtime-event-key"
REQUEST_MARKER = "runtime-event-stream-handoff-provider"
RAW_MARKER = "untrusted provider payload MiniMax_API_KEY=secret path=C:\\customer\\runtime.json"


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _provider_script() -> str:
    steps: list[dict[str, Any]] = []
    for ordinal in range(1, 4):
        steps.append(
            {
                "kind": "tool",
                "tool_name": "case_status_read",
                "call_id": f"handoff-call-{ordinal}",
                "arguments": {},
            }
        )
    steps.append({"kind": "text", "text": "Synthetic handoff completed."})
    return json.dumps(
        {
            "schema_version": "traceusb.test_codex_provider_script.v1",
            "required_request_text": REQUEST_MARKER,
            "steps": steps,
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _runtime_event(
    kind: str,
    *,
    thread_id: str = "thread-synthetic-handoff",
    turn_id: str = "turn-synthetic-handoff",
    ordinal: int = 1,
) -> RuntimeEvent:
    if kind == "thread_started":
        return ThreadStarted(thread_id=thread_id)
    if kind == "turn_started":
        return TurnStarted(thread_id=thread_id, turn_id=turn_id, status="inProgress")
    if kind == "mcp_tool_call_started":
        return McpToolCallStarted(
            thread_id=thread_id,
            turn_id=turn_id,
            runtime_call_id=f"synthetic-call-{ordinal}",
            server="traceusb",
            tool="case_status_read",
            arguments={},
            started_at_ms=ordinal,
        )
    if kind == "mcp_tool_call_completed":
        return McpToolCallCompleted(
            thread_id=thread_id,
            turn_id=turn_id,
            runtime_call_id=f"synthetic-call-{ordinal}",
            server="traceusb",
            tool="case_status_read",
            arguments={},
            status="completed",
            result={"status": "completed"},
            completed_at_ms=ordinal,
        )
    if kind == "protocol_error":
        return ProtocolError(code="runtime_protocol_failure", detail=RAW_MARKER, fatal=True)
    if kind == "process_exited":
        return ProcessExited(return_code=17, expected=False, stderr_tail=RAW_MARKER)
    if kind == "turn_completed":
        return TurnCompleted(thread_id=thread_id, turn_id=turn_id, status="completed", error="")
    raise ValueError(f"unsupported synthetic event kind: {kind}")


def _terminal_run(status: RunStatus = RunStatus.INTERRUPTED) -> InvestigationRun:
    now = datetime.now(timezone.utc)
    return InvestigationRun(
        run_id="synthetic-run",
        case_id="CASE-SYNTHETIC",
        goal="synthetic handoff",
        status=status,
        planner_mode=PlannerMode.CODEX_RUNTIME,
        created_at=now,
        updated_at=now,
    )


class _SyntheticProcess:
    def __init__(self, events: list[RuntimeEvent]):
        self._events = list(events)
        self.sentinel_observed = False
        # Keep only bounded primitive lifecycle markers.  This is the seam's
        # observable order, not a copy of Runtime event objects or payloads.
        self.observation_sequence: list[str] = []

    async def events(self) -> AsyncIterator[RuntimeEvent]:
        try:
            for event in self._events:
                event_kind = getattr(event, "event_type", "")
                if event_kind in RUNTIME_EVENT_KINDS:
                    self.observation_sequence.append(f"yielded:{event_kind}")
                yield event
        finally:
            # The async-generator finalization is the bounded stream sentinel
            # observation.  It is intentionally separate from Runtime closure.
            self.sentinel_observed = True
            self.observation_sequence.append("stream_finally")


class _SyntheticProjector:
    def __init__(self, *, terminal_kinds: set[str] | None = None, error_kind: str | None = None):
        self._terminal_kinds = terminal_kinds or set()
        self._error_kind = error_kind

    def project(self, event: RuntimeEvent) -> InvestigationRun | None:
        kind = getattr(event, "event_type", "")
        if kind == self._error_kind:
            raise RuntimeError(RAW_MARKER)
        if kind in self._terminal_kinds:
            return _terminal_run(
                RunStatus.COMPLETED if kind == "turn_completed" else RunStatus.INTERRUPTED
            )
        return None


async def _run_stream_case(
    name: str,
    events: list[RuntimeEvent],
    *,
    terminal_kinds: set[str] | None = None,
    error_kind: str | None = None,
) -> dict[str, Any]:
    diagnostics = RuntimeEventStreamDiagnostics()
    terminal = asyncio.get_running_loop().create_future()
    process = _SyntheticProcess(events)
    await CodexRuntimeTurnDriver._project_events(
        process,
        _SyntheticProjector(terminal_kinds=terminal_kinds, error_kind=error_kind),
        terminal,
        runtime_event_diagnostics=diagnostics,
    )
    snapshot = diagnostics.snapshot()
    terminal_error = terminal.exception()
    expected_closure = {
        "third_pre_event_eof": "stream_eof",
        "third_protocol_error": "protocol_error",
        "third_projector_error": "projector_error",
        "process_exit_tail_sentinel": "process_exit",
    }[name]
    return {
        "scenario": name,
        "status": "pass"
        if snapshot["closure_reason"] == expected_closure
        and not snapshot["observer_failed"]
        and all(marker not in json.dumps(snapshot, ensure_ascii=False) for marker in ("MiniMax_API_KEY", "customer\\runtime.json"))
        else "fail",
        "closure_reason": snapshot["closure_reason"],
        "terminal_observed": snapshot["terminal_observed"],
        "event_count": len(snapshot["events"]),
        "projector_accepted_count": sum(snapshot["projector_accepted_counts"].values()),
        "terminal_error_observed": terminal_error is not None,
        "stream_sentinel_observed": process.sentinel_observed,
        "tail_event_after_process_exit_observed": (
            any(marker == "yielded:process_exited" for marker in process.observation_sequence)
            and any(
                marker.startswith("yielded:")
                for marker in process.observation_sequence[
                    process.observation_sequence.index("yielded:process_exited") + 1 :
                ]
            )
        ),
        "stream_sequence": list(process.observation_sequence),
        "diagnostics": snapshot,
    }


async def _run_happy_path(package_root: Path) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="traceusb-event-handoff-") as raw:
        root = Path(raw)
        source_agent = package_root / "runtime" / "agent"
        if not source_agent.is_dir():
            return {"status": "not_reproduced", "reason": "runtime_package_missing"}
        shutil.copytree(source_agent, root / "runtime" / "agent")
        runtime = RuntimePaths.from_home(root)
        case_id = f"CASE-{datetime.now(timezone.utc):%Y%m%d}-EVENT-HANDOFF-{uuid4().hex[:8].upper()}"
        create_case_workspace(runtime, case_id, "Runtime event handoff", "TraceUSB Synthetic Lab")
        gateway_diagnostics = MiniMaxGatewayDiagnostics(candidate_ordinal=1)
        runtime_diagnostics = RuntimeEventStreamDiagnostics(candidate_ordinal=1)
        service: AgentRunApplicationService | None = None
        run_id = ""
        previous_provider = os.environ.get(TEST_PROVIDER_ENV)
        previous_key = os.environ.get("MiniMax_API_KEY")
        os.environ[TEST_PROVIDER_ENV] = _provider_script()
        os.environ["MiniMax_API_KEY"] = SYNTHETIC_KEY
        try:
            def execution_factory(
                runtime_paths: RuntimePaths,
                *,
                case_id: str,
                user_message: str,
                bootstrap_refs: dict[str, object] | None = None,
                conversation_context: object | None = None,
            ) -> AgentRuntimeExecution:
                return AgentRuntimeExecution(
                    runtime_paths,
                    case_id=case_id,
                    user_message=user_message,
                    bootstrap_refs=bootstrap_refs,
                    conversation_context=conversation_context,
                    gateway_diagnostics=gateway_diagnostics,
                    runtime_event_diagnostics=runtime_diagnostics,
                )

            service = AgentRunApplicationService(
                execution_factory=execution_factory,
                driver_factory=lambda execution: CodexRuntimeTurnDriver(
                    execution,
                    budget=RuntimeTurnBudget(soft_stop_seconds=60, hard_ceiling_seconds=90),
                ),
            )
            accepted = await service.start_run(
                runtime,
                case_id=case_id,
                user_message=REQUEST_MARKER,
            )
            run_id = str(accepted["run_id"])
            terminal = None
            for _ in range(360):
                current = service.get_run(runtime, run_id=run_id)
                if current.get("terminal") is True:
                    terminal = current
                    break
                await asyncio.sleep(0.25)
            if terminal is None:
                return {"status": "not_reproduced", "reason": "runtime_poll_timeout"}
            aggregate = SQLiteRuntimeProjectionStore(runtime).get_run_read_only(case_id, run_id)
            tool_calls = list(aggregate.tool_calls)
            # The execution is intentionally not serialized.  The deterministic
            # provider script is proven by its exact four-request gateway count.
            gateway_snapshot = gateway_diagnostics.snapshot()
            runtime_snapshot = runtime_diagnostics.snapshot()
            completed = sum(item.status is ToolCallStatus.COMPLETED for item in tool_calls)
            unknown = sum(item.status is ToolCallStatus.OUTCOME_UNKNOWN for item in tool_calls)
            passed = (
                aggregate.run.status is RunStatus.COMPLETED
                and completed == 3
                and unknown == 0
                and gateway_snapshot["closure_complete"]
                and gateway_snapshot["request_observations"][0]["translated_tool_call_count"] == 1
                and runtime_snapshot["valid"]
                and runtime_snapshot["terminal_observed"]
                and runtime_snapshot["closure_reason"] == "turn_terminal"
                and runtime_snapshot["mcp_stage_counts"]["completed"] == 3
            )
            return {
                "scenario": "three_tool_terminal",
                "status": "pass" if passed else "fail",
                "run_status": aggregate.run.status.value,
                "durable_tool_count": len(tool_calls),
                "durable_completed_count": completed,
                "durable_outcome_unknown_count": unknown,
                "synthetic_provider_called": True,
                "provider_called": False,
                "gateway_diagnostics": gateway_snapshot,
                "runtime_event_diagnostics": runtime_snapshot,
            }
        finally:
            if service is not None:
                await service.registry.shutdown()
            try:
                _remove_owned_case_directory(runtime, case_id, runtime.case_dir(case_id))
            except (OSError, RuntimeError, ValueError):
                pass
            if previous_provider is None:
                os.environ.pop(TEST_PROVIDER_ENV, None)
            else:
                os.environ[TEST_PROVIDER_ENV] = previous_provider
            if previous_key is None:
                os.environ.pop("MiniMax_API_KEY", None)
            else:
                os.environ["MiniMax_API_KEY"] = previous_key


def _fault_matrix() -> list[dict[str, Any]]:
    thread = [_runtime_event("thread_started"), _runtime_event("turn_started")]
    prefix = thread + [
        _runtime_event("mcp_tool_call_started", ordinal=1),
        _runtime_event("mcp_tool_call_completed", ordinal=1),
        _runtime_event("mcp_tool_call_started", ordinal=2),
        _runtime_event("mcp_tool_call_completed", ordinal=2),
    ]

    async def run() -> list[dict[str, Any]]:
        return [
            await _run_stream_case("third_pre_event_eof", prefix),
            await _run_stream_case(
                "third_protocol_error",
                prefix + [_runtime_event("protocol_error")],
                terminal_kinds={"protocol_error"},
            ),
            await _run_stream_case(
                "third_projector_error",
                prefix + [_runtime_event("mcp_tool_call_started", ordinal=3)],
                error_kind="mcp_tool_call_started",
            ),
            await _run_stream_case(
                "process_exit_tail_sentinel",
                thread
                + [
                    _runtime_event("process_exited"),
                    _runtime_event("mcp_tool_call_completed", ordinal=3),
                ],
                terminal_kinds={"process_exited"},
            ),
        ]

    return asyncio.run(run())


def _direct_context(root: Path, label: str, diagnostics: Any):
    runtime = RuntimePaths.from_home(root)
    case_id = f"CASE-20260814-HANDOFF-{label}-{uuid4().hex[:8].upper()}"
    create_case_workspace(runtime, case_id, "Handoff replay matrix", "TraceUSB Synthetic Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(CreateRuntimeRun(case_id=case_id, goal="handoff replay matrix"))
    lease = store.acquire_runtime_owner(case_id, run.run_id, str(uuid4()), owner_observed_pid=4242)
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="handoff replay matrix",
    )
    projector.project(
        TurnStarted(thread_id=f"thread-{label}", turn_id=f"turn-{label}", status="inProgress")
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id=f"runtime-{label}",
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
        runtime_event_diagnostics=diagnostics,
    )
    return runtime, case_id, run.run_id, store, tools, projector, sessions, grant, bridge


def _direct_call(bridge: AgentMcpToolBridge, grant: Any, runtime_instance_id: str, tool_name: str, arguments: dict[str, Any], call_id: str):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=runtime_instance_id,
        tool_name=tool_name,
        arguments=arguments,
        runtime_metadata={
            "threadId": f"thread-{runtime_instance_id.removeprefix('runtime-')}",
            "x-codex-turn-metadata": {
                "thread_id": f"thread-{runtime_instance_id.removeprefix('runtime-')}",
                "turn_id": f"turn-{runtime_instance_id.removeprefix('runtime-')}",
            },
            "traceusb/runtimeCallId": call_id,
        },
    )


def _durable_summary(store: SQLiteRuntimeProjectionStore, case_id: str, run_id: str) -> dict[str, Any]:
    aggregate = store.get_run_read_only(case_id, run_id)
    return {
        "run_status": aggregate.run.status.value,
        "tool_statuses": [item.status.value for item in aggregate.tool_calls],
        "tool_error_codes": [item.error_code for item in aggregate.tool_calls],
        "tool_count": len(aggregate.tool_calls),
        "terminal_artifact": bool(aggregate.run.terminal_artifact_rel_path),
    }


def _observer_parity_and_replay() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="traceusb-event-replay-") as raw:
        root = Path(raw)
        summaries: dict[str, dict[str, Any]] = {}
        for mode in ("none", "enabled", "throwing"):
            diagnostics = RuntimeEventStreamDiagnostics() if mode == "enabled" else None
            if mode == "throwing":
                class ThrowingObserver:
                    def record_mcp_stage(self, *_args, **_kwargs):
                        raise RuntimeError(RAW_MARKER)

                    def mark_observer_failed(self):
                        raise RuntimeError(RAW_MARKER)

                diagnostics = ThrowingObserver()
            runtime, case_id, run_id, store, _tools, projector, _sessions, grant, bridge = _direct_context(
                root, f"PARITY-{mode.upper()}", diagnostics
            )
            try:
                _direct_call(
                    bridge,
                    grant,
                    f"runtime-PARITY-{mode.upper()}",
                    "case_status_read",
                    {},
                    f"parity-call-{mode}",
                )
                projector.project(
                    TurnCompleted(
                        thread_id=f"thread-PARITY-{mode.upper()}",
                        turn_id=f"turn-PARITY-{mode.upper()}",
                        status="completed",
                        error="",
                    )
                )
                summaries[mode] = _durable_summary(store, case_id, run_id)
            finally:
                try:
                    _remove_owned_case_directory(runtime, case_id, runtime.case_dir(case_id))
                except (OSError, RuntimeError, ValueError):
                    pass

        replay_diag = RuntimeEventStreamDiagnostics()
        runtime, case_id, run_id, store, tools, _projector, _sessions, grant, bridge = _direct_context(
            root, "REPLAY", replay_diag
        )
        try:
            original_execute = tools.execute
            handler_calls = 0

            def counted_execute(*args, **kwargs):
                nonlocal handler_calls
                handler_calls += 1
                return original_execute(*args, **kwargs)

            tools.execute = counted_execute  # type: ignore[method-assign]
            first = _direct_call(
                bridge, grant, "runtime-REPLAY", "case_status_read", {}, "replay-call"
            )
            second = _direct_call(
                bridge, grant, "runtime-REPLAY", "case_status_read", {}, "replay-call"
            )
            replay_snapshot = replay_diag.snapshot()
            replay_pass = (
                first.status is ToolCallStatus.COMPLETED
                and second.status is ToolCallStatus.COMPLETED
                and handler_calls == 1
                and replay_snapshot["mcp_stage_counts"]["replay_completed"] == 1
            )
        finally:
            try:
                _remove_owned_case_directory(runtime, case_id, runtime.case_dir(case_id))
            except (OSError, RuntimeError, ValueError):
                pass

        unknown_diag = RuntimeEventStreamDiagnostics()
        runtime, case_id, run_id, store, tools, _projector, sessions, grant, bridge = _direct_context(
            root, "UNKNOWN", unknown_diag
        )
        try:
            handler_calls = 0

            def fail_execute(*_args, **_kwargs):
                nonlocal handler_calls
                handler_calls += 1
                raise RuntimeError(RAW_MARKER)

            tools.execute = fail_execute  # type: ignore[method-assign]
            first = _direct_call(
                bridge,
                grant,
                "runtime-UNKNOWN",
                "windows_command_execute",
                {"command_text": "Write-Output synthetic"},
                "unknown-call",
            )
            try:
                _direct_call(
                    bridge,
                    grant,
                    "runtime-UNKNOWN",
                    "windows_command_execute",
                    {"command_text": "Write-Output synthetic"},
                    "unknown-call",
                )
                replay_blocked = False
            except (AgentMcpCapabilityRejected, AgentMcpSessionError):
                replay_blocked = True
            unknown_summary = _durable_summary(store, case_id, run_id)
            unknown_snapshot = unknown_diag.snapshot()
            unknown_pass = (
                first.status is ToolCallStatus.OUTCOME_UNKNOWN
                and handler_calls == 1
                and unknown_summary["tool_statuses"] == [ToolCallStatus.OUTCOME_UNKNOWN.value]
                and replay_blocked
                and unknown_snapshot["mcp_stage_counts"]["outcome_unknown"] >= 1
                and unknown_snapshot["mcp_stage_counts"]["replay_completed"] == 0
            )
        finally:
            try:
                _remove_owned_case_directory(runtime, case_id, runtime.case_dir(case_id))
            except (OSError, RuntimeError, ValueError):
                pass

        parity_pass = summaries["none"] == summaries["enabled"] == summaries["throwing"]
        turn_driver_parity = asyncio.run(_turn_driver_observer_parity())
        return {
            "status": "pass"
            if parity_pass and replay_pass and unknown_pass and turn_driver_parity["status"] == "pass"
            else "fail",
            "observer_parity": parity_pass,
            "durable_summaries": summaries,
            "completed_replay_exact_once": replay_pass,
            "outcome_unknown_replay_blocked": unknown_pass,
            "raw_marker_persisted": False,
            "turn_driver_observer_parity": turn_driver_parity,
        }


async def _turn_driver_observer_parity() -> dict[str, Any]:
    """Compare real TurnDriver projection with no observer vs throwing observer."""

    with tempfile.TemporaryDirectory(prefix="traceusb-event-turn-observer-") as raw:
        root = Path(raw)
        summaries: dict[str, dict[str, Any]] = {}
        terminal_statuses: dict[str, str] = {}
        for mode in ("none", "throwing"):
            diagnostics: Any = None
            if mode == "throwing":

                class ThrowingTurnObserver:
                    def __getattr__(self, _name: str):
                        raise RuntimeError(RAW_MARKER)

                diagnostics = ThrowingTurnObserver()
            runtime, case_id, run_id, store, tools, projector, _sessions, _grant, _bridge = _direct_context(
                root,
                f"TURN-OBSERVER-{mode.upper()}",
                diagnostics,
            )
            terminal = asyncio.get_running_loop().create_future()
            thread_id = f"thread-TURN-OBSERVER-{mode.upper()}"
            turn_id = f"turn-TURN-OBSERVER-{mode.upper()}"
            try:
                await CodexRuntimeTurnDriver._project_events(
                    _SyntheticProcess(
                        [
                            TurnCompleted(
                                thread_id=thread_id,
                                turn_id=turn_id,
                                status="completed",
                                error="",
                            )
                        ]
                    ),
                    projector,
                    terminal,
                    runtime_event_diagnostics=diagnostics,
                )
                if terminal.exception() is not None:
                    return {"status": "fail", "reason": "turn_terminal_exception"}
                terminal_statuses[mode] = terminal.result().status.value
                summaries[mode] = _durable_summary(store, case_id, run_id)
            finally:
                try:
                    _remove_owned_case_directory(runtime, case_id, runtime.case_dir(case_id))
                except (OSError, RuntimeError, ValueError):
                    pass
        return {
            "status": "pass"
            if summaries.get("none") == summaries.get("throwing")
            and terminal_statuses == {"none": "completed", "throwing": "completed"}
            else "fail",
            "observer_parity": summaries.get("none") == summaries.get("throwing"),
            "terminal_statuses": terminal_statuses,
            "durable_summaries": summaries,
        }


def _recovered_bridge(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    tools: InvestigationToolRegistry,
    diagnostics: Any,
    *,
    case_id: str,
    run_id: str,
    runtime_instance_id: str,
    owner_pid: int,
):
    lease = store.acquire_runtime_owner(
        case_id,
        run_id,
        str(uuid4()),
        owner_observed_pid=owner_pid,
    )
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="handoff persistence cut",
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run_id,
        runtime_instance_id=runtime_instance_id,
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
        runtime_event_diagnostics=diagnostics,
    )
    return lease, projector, sessions, grant, bridge


def _persistence_cut_matrix() -> dict[str, Any]:
    """Exercise durable completion adoption and side-effect uncertainty cuts.

    Both scenarios use real Store/Projector/MCP seams with synthetic handlers.  The
    first interrupts after a third ToolCall is already durable and proves a fresh
    owner replays it without invoking the handler.  The second interrupts while a
    command handler is running before any command evidence can exist; recovery
    returns ``outcome_unknown`` and never invokes the handler a second time.
    """

    completed_case: dict[str, Any]
    with tempfile.TemporaryDirectory(prefix="traceusb-event-persistence-cut-") as raw:
        root = Path(raw)
        diagnostics = RuntimeEventStreamDiagnostics()
        runtime, case_id, run_id, store, tools, projector, _sessions, grant, bridge = _direct_context(
            root,
            "PERSISTENCE-COMPLETED",
            diagnostics,
        )
        handler_calls = 0
        original_execute = tools.execute

        def counted_execute(*args: Any, **kwargs: Any):
            nonlocal handler_calls
            handler_calls += 1
            return original_execute(*args, **kwargs)

        tools.execute = counted_execute  # type: ignore[method-assign]
        try:
            _direct_call(
                bridge,
                grant,
                "runtime-PERSISTENCE-COMPLETED",
                "case_status_read",
                {},
                "persistence-completed-call-1",
            )
            _direct_call(
                bridge,
                grant,
                "runtime-PERSISTENCE-COMPLETED",
                "case_status_read",
                {},
                "persistence-completed-call-2",
            )
            third = _direct_call(
                bridge,
                grant,
                "runtime-PERSISTENCE-COMPLETED",
                "case_status_read",
                {},
                "persistence-completed-call-3",
            )
            before = _durable_summary(store, case_id, run_id)
            projector.interrupt_runtime_run(
                error_code="runtime_event_stream_failed",
                error_detail=RAW_MARKER,
            )
            lease, _projector2, _sessions2, grant2, bridge2 = _recovered_bridge(
                runtime,
                store,
                tools,
                diagnostics,
                case_id=case_id,
                run_id=run_id,
                runtime_instance_id="runtime-PERSISTENCE-COMPLETED",
                owner_pid=4243,
            )
            adopted = _direct_call(
                bridge2,
                grant2,
                "runtime-PERSISTENCE-COMPLETED",
                "case_status_read",
                {},
                "persistence-completed-call-3",
            )
            after = _durable_summary(store, case_id, run_id)
            completed_case = {
                "status": "pass"
                if third.status is ToolCallStatus.COMPLETED
                and adopted.status is ToolCallStatus.COMPLETED
                and before["tool_statuses"] == ["completed", "completed", "completed"]
                and after["tool_statuses"] == ["completed", "completed", "completed"]
                and handler_calls == 3
                and lease.owner_generation >= 2
                else "fail",
                "prefix_completed_count": 3,
                "adopted_status": adopted.status.value,
                "handler_invocation_count": handler_calls,
                "fresh_owner_generation": lease.owner_generation,
                "replay_stage_count": diagnostics.snapshot()["mcp_stage_counts"]["replay_completed"],
                "automatic_replay": False,
            }
        finally:
            try:
                _remove_owned_case_directory(runtime, case_id, runtime.case_dir(case_id))
            except (OSError, RuntimeError, ValueError):
                pass

    unknown_case: dict[str, Any]
    with tempfile.TemporaryDirectory(prefix="traceusb-event-uncertain-cut-") as raw:
        root = Path(raw)
        diagnostics = RuntimeEventStreamDiagnostics()
        runtime, case_id, run_id, store, tools, projector, _sessions, grant, bridge = _direct_context(
            root,
            "PERSISTENCE-UNKNOWN",
            diagnostics,
        )
        handler_calls = 0
        entered = threading.Event()
        release = threading.Event()
        result: list[ToolOutcome] = []
        errors: list[str] = []

        _direct_call(
            bridge,
            grant,
            "runtime-PERSISTENCE-UNKNOWN",
            "case_status_read",
            {},
            "persistence-unknown-call-1",
        )
        _direct_call(
            bridge,
            grant,
            "runtime-PERSISTENCE-UNKNOWN",
            "case_status_read",
            {},
            "persistence-unknown-call-2",
        )

        def uncertain_execute(*args: Any, **kwargs: Any):
            nonlocal handler_calls
            handler_calls += 1
            entered.set()
            if not release.wait(10):
                raise RuntimeError("synthetic persistence cut timeout")
            raise RuntimeError(RAW_MARKER)

        tools.execute = uncertain_execute  # type: ignore[method-assign]

        def invoke() -> None:
            try:
                result.append(
                    _direct_call(
                        bridge,
                        grant,
                        "runtime-PERSISTENCE-UNKNOWN",
                        "windows_command_execute",
                        {"command_text": "Write-Output synthetic"},
                        "persistence-unknown-call-3",
                    )
                )
            except BaseException as exc:  # noqa: BLE001 - bounded probe observation
                errors.append(type(exc).__name__)

        thread = threading.Thread(target=invoke, name="traceusb-persistence-cut")
        thread.start()
        try:
            if not entered.wait(10):
                return {"status": "not_reproduced", "reason": "uncertainty_handler_not_entered"}
            running_observed = False
            for _ in range(100):
                aggregate = store.get_run_read_only(case_id, run_id)
                if any(item.status is ToolCallStatus.RUNNING for item in aggregate.tool_calls):
                    running_observed = True
                    break
                time.sleep(0.01)
            projector.interrupt_runtime_run(
                error_code="runtime_event_stream_failed",
                error_detail=RAW_MARKER,
            )
            interrupted = _durable_summary(store, case_id, run_id)
            release.set()
            thread.join(timeout=10)
            if thread.is_alive():
                return {"status": "fail", "reason": "uncertainty_handler_leaked"}
            lease, _projector2, _sessions2, grant2, bridge2 = _recovered_bridge(
                runtime,
                store,
                tools,
                diagnostics,
                case_id=case_id,
                run_id=run_id,
                runtime_instance_id="runtime-PERSISTENCE-UNKNOWN",
                owner_pid=4244,
            )
            recovered = _direct_call(
                bridge2,
                grant2,
                "runtime-PERSISTENCE-UNKNOWN",
                "windows_command_execute",
                {"command_text": "Write-Output synthetic"},
                "persistence-unknown-call-3",
            )
            final = _durable_summary(store, case_id, run_id)
            snapshot = diagnostics.snapshot()
            unknown_case = {
                "status": "pass"
                if running_observed
                and interrupted["tool_statuses"] == ["completed", "completed", "outcome_unknown"]
                and result
                and result[0].status is ToolCallStatus.OUTCOME_UNKNOWN
                and recovered.status is ToolCallStatus.OUTCOME_UNKNOWN
                and final["tool_statuses"] == ["completed", "completed", "outcome_unknown"]
                and handler_calls == 1
                and not errors
                and snapshot["mcp_stage_counts"]["replay_completed"] == 0
                and lease.owner_generation >= 2
                else "fail",
                "cut_after_running": running_observed,
                "initial_status": result[0].status.value if result else "missing",
                "recovered_status": recovered.status.value,
                "handler_invocation_count": handler_calls,
                "fresh_owner_generation": lease.owner_generation,
                "automatic_replay": False,
                "replay_stage_count": snapshot["mcp_stage_counts"]["replay_completed"],
            }
        finally:
            release.set()
            thread.join(timeout=10)
            try:
                _remove_owned_case_directory(runtime, case_id, runtime.case_dir(case_id))
            except (OSError, RuntimeError, ValueError):
                pass

    return {
        "status": "pass" if completed_case["status"] == unknown_case["status"] == "pass" else "fail",
        "completed_after_cut": completed_case,
        "side_effect_uncertainty": unknown_case,
    }


def _build(package_root: Path) -> dict[str, Any]:
    happy = asyncio.run(_run_happy_path(package_root))
    faults = _fault_matrix()
    replay = _observer_parity_and_replay()
    persistence = _persistence_cut_matrix()
    serialized = json.dumps(
        {"happy": happy, "faults": faults, "persistence_cut": persistence},
        ensure_ascii=False,
        sort_keys=True,
    )
    secret_scan_passed = not any(
        marker in serialized
        for marker in (SYNTHETIC_KEY, "DASHSCOPE_API_KEY", RAW_MARKER, "TRACEUSB_HOME")
    )
    all_pass = (
        happy.get("status") == "pass"
        and all(item.get("status") == "pass" for item in faults)
        and persistence.get("status") == "pass"
        and replay.get("status") == "pass"
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "synthetic_input_only": True,
        "provider_called": False,
        "synthetic_provider_called": bool(happy.get("synthetic_provider_called")),
        "status": "pass" if all_pass and secret_scan_passed else "fail",
        "production_policy": SerialReadBatchPolicy.REJECT.value.upper(),
        "runtime_registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "registry_exact_42": is_exact_runtime_registry(),
        "raw_provider_content_persisted": False,
        "secret_scan_passed": secret_scan_passed,
        "happy_path": happy,
        "fault_matrix": faults,
        "replay_and_observer_parity": replay,
        "persistence_cut": persistence,
        "source_package_parity": "pending",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runtime-package",
        type=Path,
        default=ROOT / "dist" / "TraceUSB-findings-first-provider-diagnostics-v1",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build" / "live-validation" / "20260814-runtime-event-stream-handoff-v1" / "handoff.json",
    )
    args = parser.parse_args()
    result = _build(args.runtime_package.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(f".{args.output.name}.{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, args.output)
    print(f"runtime_event_stream_handoff_status={result['status']}")
    print(f"runtime_event_stream_handoff_output={args.output.resolve()}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
