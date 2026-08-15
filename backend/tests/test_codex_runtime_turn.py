from __future__ import annotations

import asyncio
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.application.agent_runtime import (
    AgentMessageCompleted,
    ProcessExited,
    ProtocolError,
    RuntimeProtocolFailure,
    RuntimeThreadRef,
    RuntimeTurnRef,
    ThreadStarted,
    TurnCompleted,
    TurnStarted,
)
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import CreateRuntimeRun, RunStatus
from app.services.agent_runtime_composition import (
    AgentRuntimeAdmissionController,
    AgentRuntimeExecution,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig
from app.services.agent_chat_response import map_runtime_agent_chat_response
from app.services.cases import create_case_workspace
from app.services.codex_runtime_turn import (
    CodexRuntimeTurnDriver,
    CodexRuntimeTurnError,
    CodexRuntimeTurnTimeout,
    RuntimeTurnBudget,
    TRACEUSB_BASE_INSTRUCTIONS,
    TRACEUSB_DEVELOPER_INSTRUCTIONS,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_conversation_context import (
    resolve_runtime_conversation_context,
)
from app.services.runtime_event_projector import RuntimeEventProjector


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
CASE_ID = "CASE-20260718-TURN"


class FakeTurnRuntimeProcess:
    def __init__(
        self,
        config: AgentRuntimeProcessConfig,
        *,
        mode: str = "completed",
    ):
        self.config = config
        self.mode = mode
        self.pid = 4242
        self.closed = False
        self.cancelled: tuple[str, str] | None = None
        self.thread_arguments: dict | None = None
        self.turn_arguments: dict | None = None
        self._queue: asyncio.Queue = asyncio.Queue()
        self._end = object()

    async def initialize(self) -> None:
        return None

    async def start_thread(self, **kwargs) -> RuntimeThreadRef:
        if self.mode == "thread_failure":
            raise RuntimeProtocolFailure(
                "runtime_response_error",
                "untrusted runtime response path=C:\\secret\\runtime.json",
            )
        self.thread_arguments = kwargs
        await self._queue.put(ThreadStarted(thread_id="thread-driver"))
        return RuntimeThreadRef(thread_id="thread-driver")

    async def start_turn(
        self,
        thread_id: str,
        user_message: str,
        *,
        client_user_message_id: str | None = None,
    ) -> RuntimeTurnRef:
        if self.mode == "turn_failure":
            raise RuntimeProtocolFailure(
                "runtime_response_error",
                "untrusted provider payload MiniMax_API_KEY=should-not-persist",
            )
        self.turn_arguments = {
            "thread_id": thread_id,
            "user_message": user_message,
            "client_user_message_id": client_user_message_id,
        }
        await self._queue.put(
            TurnStarted(
                thread_id=thread_id,
                turn_id="turn-driver",
                status="inProgress",
            )
        )
        if self.mode == "completed":
            await self._queue.put(
                AgentMessageCompleted(
                    thread_id=thread_id,
                    turn_id="turn-driver",
                    item_id="message-driver",
                    text="已完成当前调查阶段。",
                    completed_at_ms=2,
                )
            )
            await self._queue.put(
                TurnCompleted(
                    thread_id=thread_id,
                    turn_id="turn-driver",
                    status="completed",
                    error="",
                )
            )
        elif self.mode == "protocol_error":
            await self._queue.put(
                ProtocolError(
                    code="synthetic_protocol_failure",
                    detail="bounded protocol failure",
                    fatal=True,
                )
            )
        elif self.mode.startswith("system_protocol_error:"):
            await self._queue.put(
                ProtocolError(
                    code=self.mode.split(":", 1)[1],
                    detail=(
                        "untrusted runtime detail path=C:\\secret\\runtime.json "
                        "MiniMax_API_KEY=should-not-persist"
                    ),
                    fatal=True,
                )
            )
        return RuntimeTurnRef(thread_id=thread_id, turn_id="turn-driver")

    async def resume_thread(self, thread_id: str) -> RuntimeThreadRef:
        return RuntimeThreadRef(thread_id=thread_id)

    async def cancel_turn(self, thread_id: str, turn_id: str) -> None:
        self.cancelled = (thread_id, turn_id)
        if self.mode == "cancel_completes":
            await self._queue.put(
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
            event = await self._queue.get()
            if event is self._end:
                return
            yield event

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        await self._queue.put(ProcessExited(return_code=0, expected=True))
        await self._queue.put(self._end)


def _sha(data: bytes) -> str:
    return sha256(data).hexdigest()


def _runtime_home(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Runtime Turn", "TraceUSB Lab")
    root = tmp_path / "runtime" / "agent"
    component = root / COMMIT
    config_dir = root / "config"
    component.mkdir(parents=True)
    config_dir.mkdir(parents=True)
    binary = component / "traceusb-agent-runtime.exe"
    template = config_dir / "traceusb-runtime.toml"
    binary_bytes = b"synthetic-agent-runtime"
    template_bytes = (
        b'model = "traceusb-runtime-probe"\n'
        b'model_provider = "traceusb_gateway"\n'
        b'[model_providers.traceusb_gateway]\n'
        b'base_url = "http://127.0.0.1:{TRACEUSB_GATEWAY_PORT}/v1"\n'
        b'wire_api = "responses"\n'
        b'requires_openai_auth = false\n'
    )
    binary.write_bytes(binary_bytes)
    template.write_bytes(template_bytes)
    (root / "codex-source.lock.json").write_text(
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
            }
        ),
        encoding="utf-8",
    )
    return runtime


def test_runtime_instructions_make_single_tool_turn_contract_explicit():
    combined = f"{TRACEUSB_BASE_INSTRUCTIONS}\n{TRACEUSB_DEVELOPER_INSTRUCTIONS}"

    assert "one ToolCall at a time" in combined
    assert "at most one domain ToolCall in each provider response" in combined
    assert "never emit parallel ToolCalls or a batch" in combined
    assert "after each Tool outcome" in combined
    assert "prefer the shortest Evidence-first path" in combined
    assert "Case/Evidence discovery" in combined
    assert "matching deterministic analyzer" in combined
    assert "choose one matching deterministic analyzer" in combined
    assert "Do not insert notebook_summary, timeline_read, or other unrelated read steps" in combined
    assert "submit Claim through claim_propose" in combined
    assert "call investigation_review_generate and then final_report_draft_generate" in combined
    assert "Do not finish an investigation or report request with prose-only output" in combined
    assert "203.0.113.23" not in combined
    assert "EV-" not in combined


def test_turn_driver_projects_terminal_artifact_and_closes_host(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    processes: list[FakeTurnRuntimeProcess] = []

    def factory(config: AgentRuntimeProcessConfig):
        process = FakeTurnRuntimeProcess(config)
        processes.append(process)
        return process

    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=AgentRuntimeAdmissionController(),
        process_factory=factory,
    )

    result = asyncio.run(CodexRuntimeTurnDriver(execution).run())

    assert result.run.status is RunStatus.COMPLETED
    assert result.run.runtime_thread_id == "thread-driver"
    assert result.run.runtime_turn_id == "turn-driver"
    assert result.run.terminal_artifact_rel_path
    artifact = runtime.abs_from_rel(result.run.terminal_artifact_rel_path)
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    assert payload["assistant_message"] == "已完成当前调查阶段。"
    assert payload["run_id"] == result.run.run_id
    assert processes[0].closed is True
    assert processes[0].thread_arguments["model"] == "MiniMax-M3"
    assert processes[0].thread_arguments["model_provider"] == "traceusb_gateway"
    assert CASE_ID not in processes[0].thread_arguments["base_instructions"]
    assert processes[0].turn_arguments["user_message"] == "分析当前案件"


def test_turn_driver_injects_server_resolved_context_but_persists_current_message(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    store = SQLiteRuntimeProjectionStore(runtime)
    prior = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="先核对通报Evidence")
    )
    prior_lease = store.acquire_runtime_owner(CASE_ID, prior.run_id, str(uuid4()))
    prior_projector = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=CASE_ID,
        run_id=prior.run_id,
        owner_instance_id=prior_lease.owner_instance_id,
        owner_generation=prior_lease.owner_generation,
        user_message="先核对通报Evidence",
    )
    prior_projector.project(
        TurnStarted(
            thread_id="thread-prior-context",
            turn_id="turn-prior-context",
            status="inProgress",
        )
    )
    prior_projector.project(
        AgentMessageCompleted(
            thread_id="thread-prior-context",
            turn_id="turn-prior-context",
            item_id="message-prior-context",
            text="已定位通报Evidence，但尚不能归因。",
            completed_at_ms=2,
        )
    )
    prior_projector.project(
        TurnCompleted(
            thread_id="thread-prior-context",
            turn_id="turn-prior-context",
            status="completed",
            error="",
        )
    )
    context = resolve_runtime_conversation_context(
        runtime,
        case_id=CASE_ID,
        requested_context=[{"turn_id": f"AGTURN-{prior.run_id}"}],
    )
    processes: list[FakeTurnRuntimeProcess] = []

    def factory(config: AgentRuntimeProcessConfig):
        process = FakeTurnRuntimeProcess(config)
        processes.append(process)
        return process

    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="现在核对NAT Evidence",
        conversation_context=context,
        admission=AgentRuntimeAdmissionController(),
        process_factory=factory,
    )

    result = asyncio.run(CodexRuntimeTurnDriver(execution).run())

    runtime_input = processes[0].turn_arguments["user_message"]
    assert "[TraceUSB prior conversation context v1]" in runtime_input
    assert f"AGTURN-{prior.run_id}" in runtime_input
    assert runtime_input.index("先核对通报Evidence") < runtime_input.index(
        "现在核对NAT Evidence"
    )
    terminal_path = runtime.abs_from_rel(result.run.terminal_artifact_rel_path)
    terminal_payload = json.loads(terminal_path.read_text(encoding="utf-8"))
    assert terminal_payload["user_message"] == "现在核对NAT Evidence"
    assert "prior conversation context" not in terminal_payload["user_message"]
    assert result.run.bootstrap_refs["conversation_context_count"] == 1
    assert result.run.bootstrap_refs["conversation_context_turn_ids"] == [
        f"AGTURN-{prior.run_id}"
    ]
    assert result.run.bootstrap_refs["conversation_context_sha256"] == context.sha256
    response = map_runtime_agent_chat_response(
        runtime,
        case_id=CASE_ID,
        run_id=result.run.run_id,
        conversation_context_count=1,
    )
    assert response["runtime_context"]["conversation_context"] == {
        "schema_version": "traceusb.runtime_conversation_context.v1",
        "count": 1,
        "turn_ids": [f"AGTURN-{prior.run_id}"],
        "sha256": context.sha256,
    }


def test_turn_driver_returns_durable_interrupted_run_on_fatal_protocol_error(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)

    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=AgentRuntimeAdmissionController(),
        process_factory=lambda config: FakeTurnRuntimeProcess(
            config, mode="protocol_error"
        ),
    )

    result = asyncio.run(CodexRuntimeTurnDriver(execution).run())

    assert result.run.status is RunStatus.INTERRUPTED
    assert result.run.error_code == "synthetic_protocol_failure"
    assert result.run.error_detail == "Runtime protocol boundary failed."
    assert not result.run.terminal_artifact_rel_path


@pytest.mark.parametrize(
    ("mode", "expected_status", "expected_code"),
    [
        ("thread_failure", RunStatus.PLANNING_FAILED, "runtime_response_error"),
        ("turn_failure", RunStatus.PLANNING_FAILED, "runtime_response_error"),
    ],
)
def test_turn_driver_preserves_allowlisted_start_failure_without_raw_detail(
    tmp_path,
    monkeypatch,
    mode,
    expected_status,
    expected_code,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=AgentRuntimeAdmissionController(),
        process_factory=lambda config: FakeTurnRuntimeProcess(config, mode=mode),
    )

    with pytest.raises(CodexRuntimeTurnError) as exc_info:
        asyncio.run(CodexRuntimeTurnDriver(execution).run())

    assert exc_info.value.code == expected_code
    run = SQLiteRuntimeProjectionStore(runtime).get_run(
        CASE_ID, _only_run_id(runtime)
    ).run
    assert run.status is expected_status
    assert run.error_code == expected_code
    assert "secret" not in run.error_detail.lower()
    assert "runtime.json" not in run.error_detail
    assert not run.terminal_artifact_rel_path


def test_turn_driver_stream_eof_is_durable_interruption_without_raw_exception(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=AgentRuntimeAdmissionController(),
        process_factory=lambda config: FakeTurnRuntimeProcess(
            config, mode="stream_eof"
        ),
    )

    with pytest.raises(CodexRuntimeTurnError) as exc_info:
        asyncio.run(CodexRuntimeTurnDriver(execution).run())

    assert exc_info.value.code == "runtime_event_stream_failed"
    assert exc_info.value.phase == "event_stream"
    run = SQLiteRuntimeProjectionStore(runtime).get_run(
        CASE_ID, _only_run_id(runtime)
    ).run
    assert run.status is RunStatus.PLANNING_FAILED
    assert run.error_code == "runtime_event_stream_failed"
    assert run.error_detail == (
        "Runtime event stream failed before a durable terminal state."
    )
    assert not run.terminal_artifact_rel_path


@pytest.mark.parametrize(
    "system_code",
    [
        "runtime_exit_nonzero",
        "runtime_stdin_closed",
        "runtime_jsonl_malformed",
        "runtime_response_shape",
    ],
)
def test_turn_driver_preserves_server_owned_process_failure_code_without_raw_detail(
    tmp_path,
    monkeypatch,
    system_code,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=AgentRuntimeAdmissionController(),
        process_factory=lambda config: FakeTurnRuntimeProcess(
            config, mode=f"system_protocol_error:{system_code}"
        ),
    )

    result = asyncio.run(CodexRuntimeTurnDriver(execution).run())

    assert result.run.status is RunStatus.INTERRUPTED
    assert result.run.error_code == system_code
    run = SQLiteRuntimeProjectionStore(runtime).get_run(
        CASE_ID, _only_run_id(runtime)
    ).run
    assert run.status is RunStatus.INTERRUPTED
    assert run.error_code == system_code
    assert run.error_detail
    assert run.error_detail != (
        "untrusted runtime detail path=C:\\secret\\runtime.json "
        "MiniMax_API_KEY=should-not-persist"
    )
    assert "secret" not in run.error_detail.lower()
    assert "runtime.json" not in run.error_detail
    assert not run.terminal_artifact_rel_path


def test_turn_driver_timeout_interrupts_and_requests_runtime_cancel(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    processes: list[FakeTurnRuntimeProcess] = []

    def factory(config: AgentRuntimeProcessConfig):
        process = FakeTurnRuntimeProcess(config, mode="timeout")
        processes.append(process)
        return process

    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=AgentRuntimeAdmissionController(),
        process_factory=factory,
    )

    with pytest.raises(CodexRuntimeTurnTimeout):
        asyncio.run(
            CodexRuntimeTurnDriver(
                execution,
                budget=RuntimeTurnBudget(
                    # Keep enough startup headroom when this test runs after the
                    # long, filesystem-heavy full suite.  The fake process still
                    # never emits a terminal event, so the larger ceiling remains
                    # a deterministic timeout assertion rather than a timing race.
                    soft_stop_seconds=1.0,
                    hard_ceiling_seconds=3.0,
                ),
            ).run()
        )

    assert processes[0].cancelled == ("thread-driver", "turn-driver")
    assert processes[0].closed is True
    run = SQLiteRuntimeProjectionStore(runtime).get_run(
        CASE_ID, _only_run_id(runtime)
    ).run
    assert run.status is RunStatus.INTERRUPTED
    assert run.error_code == "runtime_hard_ceiling_exceeded"
    assert not run.terminal_artifact_rel_path


def test_turn_driver_soft_stop_requests_cancel_then_accepts_terminal_state(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    processes: list[FakeTurnRuntimeProcess] = []

    def factory(config: AgentRuntimeProcessConfig):
        process = FakeTurnRuntimeProcess(config, mode="cancel_completes")
        processes.append(process)
        return process

    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=AgentRuntimeAdmissionController(),
        process_factory=factory,
    )

    result = asyncio.run(
        CodexRuntimeTurnDriver(
            execution,
            budget=RuntimeTurnBudget(
                # Keep enough startup headroom when this test runs after the
                # long, filesystem-heavy full suite.  The fake process emits
                # its interrupted terminal event immediately after cancel, so
                # the larger budget still deterministically exercises the soft
                # stop path without introducing a timing race.
                soft_stop_seconds=1.0,
                hard_ceiling_seconds=3.0,
            ),
        ).run()
    )

    assert processes[0].cancelled == ("thread-driver", "turn-driver")
    assert result.run.status is RunStatus.INTERRUPTED
    assert result.run.error_detail == "soft budget stop"


def test_runtime_turn_budget_rejects_hard_ceiling_below_soft_stop():
    with pytest.raises(ValueError, match="greater than or equal"):
        RuntimeTurnBudget(soft_stop_seconds=2.0, hard_ceiling_seconds=1.0)

    with pytest.raises(ValueError, match="positive"):
        RuntimeTurnBudget(soft_stop_seconds=float("nan"))

    with pytest.raises(ValueError, match="greater than or equal"):
        RuntimeTurnBudget(hard_ceiling_seconds=float("inf"))


@pytest.mark.parametrize("service", ["gateway", "mcp"])
def test_turn_driver_interrupts_when_listener_stops(
    tmp_path: Path,
    monkeypatch,
    service: str,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    processes: list[FakeTurnRuntimeProcess] = []

    def factory(config: AgentRuntimeProcessConfig):
        process = FakeTurnRuntimeProcess(config, mode="timeout")
        processes.append(process)
        return process

    async def listener_stopped(_host):
        await asyncio.sleep(0)
        return service

    monkeypatch.setattr(
        "app.services.agent_runtime_host.AgentRuntimeHost.wait_listener_failure",
        listener_stopped,
    )
    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=AgentRuntimeAdmissionController(),
        process_factory=factory,
    )

    with pytest.raises(
        CodexRuntimeTurnError,
        match=rf"{service.upper()} listener stopped",
    ):
        asyncio.run(CodexRuntimeTurnDriver(execution).run())

    assert processes[0].closed is True
    run = SQLiteRuntimeProjectionStore(runtime).get_run(
        CASE_ID, _only_run_id(runtime)
    ).run
    assert run.status is RunStatus.INTERRUPTED
    assert run.error_code == f"runtime_{service}_listener_failed"
    assert not run.terminal_artifact_rel_path


def _only_run_id(runtime: RuntimePaths) -> str:
    from sqlmodel import select

    from app.db.models import InvestigationRunRecord
    from app.db.session import create_session

    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        rows = list(session.exec(select(InvestigationRunRecord)).all())
    assert len(rows) == 1
    return rows[0].run_id
