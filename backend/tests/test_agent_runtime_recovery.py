import asyncio
from datetime import timedelta
import json
from pathlib import Path
import sys
import textwrap
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.internal_agent_mcp import create_internal_agent_mcp_app
from app.application.agent_runtime import McpToolCallStarted, TurnCompleted
from app.core.paths import RuntimePaths
from app.db.models import AgentToolCallRecord, CommandRecord
from app.db.session import create_session
from app.domain.investigation_runs import (
    CreateRuntimeRun,
    RunStatus,
    RuntimeCallDecision,
    RuntimeToolCallCorrelation,
    StepStatus,
    ToolCallStatus,
    runtime_command_id,
)
from app.services.agent_mcp_sessions import (
    AgentMcpSessionRegistry,
    AgentMcpSessionState,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.cases import create_case_workspace
from app.services.command_process import CommandProcessResult
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.agent_runtime_process import (
    AgentRuntimeProcess,
    AgentRuntimeProcessConfig,
)
from app.services.runtime_event_projector import RuntimeEventProjector


CASE_ID = "CASE-20260716-RUNTIME-MCP"
RUNTIME_INSTANCE_ID = "runtime-durable-mcp"
THREAD_ID = "thread-durable-mcp"
TURN_ID = "turn-durable-mcp"


def _setup(tmp_path, *, heartbeat_interval_seconds=60.0):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Runtime MCP recovery", "Demo")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Execute durable MCP calls")
    )
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=600,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
    )
    client = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    )
    return runtime, store, run, lease, tools, sessions, grant, client


def _headers(grant):
    return {
        "Authorization": f"Bearer {grant.capability}",
        "X-TraceUSB-Runtime-Instance": RUNTIME_INSTANCE_ID,
        "Accept": "text/event-stream, application/json",
        "MCP-Protocol-Version": "2025-06-18",
    }


def _restart_runtime_bridge(
    runtime,
    store,
    run,
    expired_lease,
    *,
    heartbeat_interval_seconds=60.0,
):
    takeover_at = expired_lease.lease_expires_at + timedelta(seconds=1)
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4343,
        now=takeover_at,
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=600,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
    )
    client = TestClient(
        create_internal_agent_mcp_app(bridge),
        client=("127.0.0.1", 51234),
    )
    return lease, tools, sessions, grant, client


def _call(
    client,
    grant,
    *,
    request_id,
    runtime_call_id,
    tool_name="case_status_read",
    arguments=None,
):
    return client.post(
        "/internal/agent/mcp",
        headers=_headers(grant),
        json={
            "jsonrpc": "2.0",
            "id": request_id,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments or {},
                "_meta": {
                    "threadId": THREAD_ID,
                    "x-codex-turn-metadata": {
                        "thread_id": THREAD_ID,
                        "turn_id": TURN_ID,
                    },
                    "traceusb/runtimeCallId": runtime_call_id,
                },
            },
        },
    )


_UNFLUSHED_RUNTIME = r"""
import json
import sys

mode = sys.argv[1]
capture_path = sys.argv[2]


def emit(payload):
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    sys.stdout.buffer.write(encoded + b"\n")
    sys.stdout.buffer.flush()


for raw in sys.stdin.buffer:
    payload = json.loads(raw.decode("utf-8"))
    with open(capture_path, "a", encoding="utf-8") as stream:
        stream.write(json.dumps({"mode": mode, "payload": payload}) + "\n")
    method = payload.get("method")
    if method == "initialize":
        emit({"id": payload["id"], "result": {"userAgent": "fake-unflushed"}})
    elif method == "initialized":
        continue
    elif method == "thread/start":
        emit({
            "id": payload["id"],
            "result": {
                "thread": {"id": "thread-durable-mcp", "turns": []},
                "model": payload["params"]["model"],
                "modelProvider": payload["params"]["modelProvider"],
            },
        })
    elif method == "turn/start":
        # Return a live Turn but deliberately emit neither final narrative nor
        # turn/completed.  The test cuts the process after the MCP result has
        # been durably returned, before any conversation terminal flush.
        emit({
            "id": payload["id"],
            "result": {
                "turn": {
                    "id": "turn-durable-mcp",
                    "status": "inProgress",
                    "items": [],
                },
            },
        })
    elif method == "thread/resume":
        if mode == "after-restart":
            emit({
                "method": "item/started",
                "params": {
                    "threadId": "thread-durable-mcp",
                    "turnId": "turn-durable-mcp",
                    "startedAtMs": 100,
                    "item": {
                        "type": "mcpToolCall",
                        "id": "call-command-unflushed-resume",
                        "server": "traceusb",
                        "tool": "windows_command_execute",
                        "arguments": {
                            "command_text": "Write-Output unflushed-resume-marker",
                            "shell_type": "powershell",
                        },
                    },
                },
            })
        emit({
            "id": payload["id"],
            "result": {
                "thread": {
                    "id": payload["params"]["threadId"],
                    "turns": [],
                },
            },
        })
"""


def _write_unflushed_runtime(tmp_path: Path) -> tuple[Path, Path]:
    script = tmp_path / "fake_unflushed_runtime.py"
    capture = tmp_path / "fake-unflushed-runtime-input.jsonl"
    script.write_text(textwrap.dedent(_UNFLUSHED_RUNTIME), encoding="utf-8")
    return script, capture


def _runtime_process_config(
    runtime: RuntimePaths,
    script: Path,
    capture: Path,
    *,
    mode: str,
    capability: str,
) -> AgentRuntimeProcessConfig:
    return AgentRuntimeProcessConfig(
        executable=Path(sys.executable),
        state_root=runtime.case_dir(CASE_ID) / "ai" / "runtime" / "codex-home",
        capability=capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        arguments=("-u", str(script), mode, str(capture)),
        request_timeout_seconds=3,
        shutdown_timeout_seconds=3,
        job_object_enabled=False,
    )


def test_durable_mcp_completed_outcome_is_replayed_without_second_handler(
    tmp_path,
    monkeypatch,
):
    _runtime, store, run, _lease, tools, sessions, grant, client = _setup(tmp_path)
    original_execute = tools.execute
    executions = 0

    def counted_execute(*args, **kwargs):
        nonlocal executions
        executions += 1
        return original_execute(*args, **kwargs)

    monkeypatch.setattr(tools, "execute", counted_execute)
    first = _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-read-replay",
    )
    second = _call(
        client,
        grant,
        request_id=2,
        runtime_call_id="call-read-replay",
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["result"] == second.json()["result"]
    assert first.json()["result"]["isError"] is False
    assert executions == 1
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1
    assert aggregate.steps[0].status is StepStatus.COMPLETED
    assert aggregate.tool_calls[0].status is ToolCallStatus.COMPLETED
    snapshot = sessions.snapshot(grant.session_id)
    assert snapshot.steps_reserved == 1
    assert snapshot.in_flight_steps == 0


def test_completed_outcome_exact_replay_survives_new_registry_owner_and_projector(
    tmp_path,
    monkeypatch,
):
    runtime, store, run, lease, tools, _sessions, grant, client = _setup(tmp_path)
    original_execute = tools.execute
    executions = 0

    def counted_execute(*args, **kwargs):
        nonlocal executions
        executions += 1
        return original_execute(*args, **kwargs)

    monkeypatch.setattr(tools, "execute", counted_execute)
    first = _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-restart-completed",
    )
    assert first.json()["result"]["isError"] is False

    _new_lease, new_tools, new_sessions, new_grant, new_client = (
        _restart_runtime_bridge(runtime, store, run, lease)
    )

    def reject_reexecution(*_args, **_kwargs):
        raise AssertionError("completed durable ToolCall must not execute again")

    monkeypatch.setattr(new_tools, "execute", reject_reexecution)
    replay = _call(
        new_client,
        new_grant,
        request_id=2,
        runtime_call_id="call-restart-completed",
    )

    assert replay.json()["result"] == first.json()["result"]
    assert executions == 1
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1
    restarted_session = new_sessions.snapshot(new_grant.session_id)
    assert restarted_session.steps_reserved == 0
    assert restarted_session.in_flight_steps == 0


def test_durable_command_uses_tool_call_identity_and_never_reexecutes(
    tmp_path,
    monkeypatch,
):
    runtime, store, run, _lease, _tools, _sessions, grant, client = _setup(tmp_path)
    executions = 0

    def fake_run(invocation, **kwargs):
        nonlocal executions
        executions += 1
        return CommandProcessResult(
            pid=4242,
            return_code=0,
            stdout=b"durable-command-output\r\n",
            stderr=b"",
            cancelled=False,
            timed_out=False,
            job_object_used=True,
        )

    monkeypatch.setattr("app.services.command_executor.run_command_process", fake_run)
    arguments = {
        "command_text": "Write-Output durable-command-output",
        "shell_type": "powershell",
    }
    first = _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-command-replay",
        tool_name="windows_command_execute",
        arguments=arguments,
    )
    aggregate = store.get_run(CASE_ID, run.run_id)
    tool_call_id = aggregate.tool_calls[0].tool_call_id
    expected_command_id = runtime_command_id(tool_call_id)
    second = _call(
        client,
        grant,
        request_id=2,
        runtime_call_id="call-command-replay",
        tool_name="windows_command_execute",
        arguments=arguments,
    )

    assert executions == 1
    assert first.json()["result"] == second.json()["result"]
    structured = first.json()["result"]["structuredContent"]
    assert structured["details"]["command_id"] == expected_command_id
    assert structured["details"]["source_tool_call_id"] == tool_call_id
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        command = session.get(CommandRecord, expected_command_id)
        assert command is not None
        assert command.prompt_context_id == tool_call_id
        assert command.command_id == expected_command_id


def test_secret_rotation_after_ensure_settles_command_unknown_without_child(
    tmp_path,
    monkeypatch,
):
    """A newly protected input must not leave a VALIDATED durable call behind."""

    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    runtime, store, run, _lease, _tools, sessions, grant, client = _setup(tmp_path)
    rotated_secret = "post-ensure-runtime-secret"
    ensure_calls = 0
    child_calls = 0
    real_ensure = RuntimeEventProjector.ensure_mcp_request

    def ensure_then_rotate(projector, params):
        nonlocal ensure_calls
        claim = real_ensure(projector, params)
        ensure_calls += 1
        monkeypatch.setenv("MiniMax_API_KEY", rotated_secret)
        return claim

    def reject_child_start(*_args, **_kwargs):
        nonlocal child_calls
        child_calls += 1
        raise AssertionError("a newly protected Command must not start a child")

    monkeypatch.setattr(
        RuntimeEventProjector,
        "ensure_mcp_request",
        ensure_then_rotate,
    )
    monkeypatch.setattr(
        "app.services.command_executor.run_command_process",
        reject_child_start,
    )

    response = _call(
        client,
        grant,
        request_id=3,
        runtime_call_id="call-command-post-ensure-secret",
        tool_name="windows_command_execute",
        arguments={
            "command_text": f"Write-Output '{rotated_secret}'",
            "shell_type": "powershell",
        },
    )

    assert response.status_code == 200
    structured = response.json()["result"]["structuredContent"]
    assert response.json()["result"]["isError"] is True
    assert structured["status"] == ToolCallStatus.OUTCOME_UNKNOWN.value
    assert structured["error_code"] == "tool_outcome_unknown"
    assert ensure_calls == 1
    assert child_calls == 0

    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert not list(
        (runtime.case_dir(CASE_ID) / "evidence" / "commands").glob("CMD-AGENT-*")
    )

    snapshot = sessions.snapshot(grant.session_id)
    assert snapshot.state is AgentMcpSessionState.REVOKED
    assert snapshot.steps_reserved == 1
    assert snapshot.in_flight_steps == 0


def test_unflushed_command_result_replays_exactly_after_runtime_and_backend_restart(
    tmp_path,
    monkeypatch,
):
    """Combine crash cuts 5 and 8 without claiming a pinned-runtime crash.

    The deterministic child speaks the real stdio abstraction.  Its first
    process never emits ``turn/completed`` after the MCP response.  A fresh
    process then resumes the same Thread, emits the old ToolCall observation,
    and the freshly constructed backend bridge receives that same HTTP request
    again.  TraceUSB durable state, rather than conversation flush state, must
    make both observations exact replays.
    """

    runtime, store, run, lease, _tools, _sessions, grant, client = _setup(tmp_path)
    script, capture = _write_unflushed_runtime(tmp_path)
    executions = 0

    def fake_run(invocation, **_kwargs):
        nonlocal executions
        executions += 1
        return CommandProcessResult(
            pid=4242,
            return_code=0,
            stdout=b"unflushed-resume-marker\r\n",
            stderr=b"",
            cancelled=False,
            timed_out=False,
            job_object_used=True,
        )

    monkeypatch.setattr("app.services.command_executor.run_command_process", fake_run)
    arguments = {
        "command_text": "Write-Output unflushed-resume-marker",
        "shell_type": "powershell",
    }

    async def execute_before_conversation_flush():
        process = AgentRuntimeProcess(
            _runtime_process_config(
                runtime,
                script,
                capture,
                mode="before-crash",
                capability=grant.capability,
            )
        )
        await process.initialize()
        thread = await process.start_thread(
            model="MiniMax-M3",
            model_provider="traceusb_gateway",
            base_instructions="Use TraceUSB MCP tools.",
        )
        turn = await process.start_turn(thread.thread_id, "继续调查")
        first_response = _call(
            client,
            grant,
            request_id=1,
            runtime_call_id="call-command-unflushed-resume",
            tool_name="windows_command_execute",
            arguments=arguments,
        )
        await process.close()
        events = [event async for event in process.events()]
        return thread, turn, first_response, events

    thread, turn, first, first_process_events = asyncio.run(
        execute_before_conversation_flush()
    )

    assert thread.thread_id == THREAD_ID
    assert turn.turn_id == TURN_ID
    assert first.status_code == 200
    assert first.json()["result"]["isError"] is False
    assert not any(isinstance(event, TurnCompleted) for event in first_process_events)
    assert executions == 1

    before = store.get_run(CASE_ID, run.run_id)
    assert len(before.steps) == 1
    assert len(before.tool_calls) == 1
    assert before.tool_calls[0].attempt_no == 1
    tool_call_before = before.tool_calls[0].model_dump(mode="json")
    outcome_before = store.get_runtime_outcome(
        CASE_ID,
        before.tool_calls[0].tool_call_id,
    )
    assert outcome_before is not None
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        record_before = session.get(
            AgentToolCallRecord,
            before.tool_calls[0].tool_call_id,
        )
        assert record_before is not None
        outcome_json_before = record_before.outcome_json

    # Recreate every backend-local component and take over only after the old
    # durable owner lease expires.  This is the backend restart boundary.
    restarted_store = SQLiteRuntimeProjectionStore(runtime)
    takeover_at = lease.lease_expires_at + timedelta(seconds=1)
    restarted_lease = restarted_store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4343,
        now=takeover_at,
    )
    restarted_tools = InvestigationToolRegistry(runtime)
    restarted_projector = RuntimeEventProjector(
        runtime,
        restarted_store,
        restarted_tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=restarted_lease.owner_instance_id,
        owner_generation=restarted_lease.owner_generation,
    )
    restarted_sessions = AgentMcpSessionRegistry()
    restarted_grant = restarted_sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=600,
    )
    restarted_bridge = AgentMcpToolBridge(
        runtime,
        restarted_sessions,
        tool_registry=restarted_tools,
        runtime_projector=restarted_projector,
    )
    restarted_client = TestClient(
        create_internal_agent_mcp_app(restarted_bridge),
        client=("127.0.0.1", 51234),
    )

    def reject_reexecution(*_args, **_kwargs):
        raise AssertionError("resumed old Command ToolCall must not execute again")

    monkeypatch.setattr(restarted_tools, "execute", reject_reexecution)

    async def resume_and_reissue_old_tool_call():
        process = AgentRuntimeProcess(
            _runtime_process_config(
                runtime,
                script,
                capture,
                mode="after-restart",
                capability=restarted_grant.capability,
            )
        )
        await process.initialize()
        resumed = await process.resume_thread(THREAD_ID)
        event_stream = process.events()
        old_call_event = await asyncio.wait_for(anext(event_stream), timeout=1)
        assert isinstance(old_call_event, McpToolCallStarted)
        stdio_claim = restarted_projector.project(old_call_event)
        replay_response = _call(
            restarted_client,
            restarted_grant,
            request_id=2,
            runtime_call_id="call-command-unflushed-resume",
            tool_name="windows_command_execute",
            arguments=arguments,
        )
        await process.close()
        remaining_events = [event async for event in event_stream]
        return resumed, stdio_claim, replay_response, remaining_events

    resumed, stdio_claim, replay, restarted_process_events = asyncio.run(
        resume_and_reissue_old_tool_call()
    )

    assert resumed.thread_id == THREAD_ID
    assert stdio_claim is not None
    assert stdio_claim.decision is RuntimeCallDecision.REPLAY_COMPLETED
    assert stdio_claim.outcome == outcome_before
    assert replay.status_code == 200
    assert replay.json()["result"] == first.json()["result"]
    assert not any(isinstance(event, TurnCompleted) for event in restarted_process_events)
    assert executions == 1

    after = restarted_store.get_run(CASE_ID, run.run_id)
    assert len(after.steps) == 1
    assert len(after.tool_calls) == 1
    assert after.tool_calls[0].attempt_no == 1
    assert after.tool_calls[0].model_dump(mode="json") == tool_call_before
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        record_after = session.get(
            AgentToolCallRecord,
            after.tool_calls[0].tool_call_id,
        )
        assert record_after is not None
        assert record_after.outcome_json == outcome_json_before

    capture_records = [
        json.loads(line)
        for line in capture.read_text(encoding="utf-8").splitlines()
    ]
    resume_records = [
        record
        for record in capture_records
        if record["payload"].get("method") == "thread/resume"
    ]
    assert [record["mode"] for record in resume_records] == ["after-restart"]
    restarted_session = restarted_sessions.snapshot(restarted_grant.session_id)
    assert restarted_session.steps_reserved == 0
    assert restarted_session.in_flight_steps == 0


def test_handler_exception_persists_unknown_and_is_not_automatically_retried(
    tmp_path,
    monkeypatch,
):
    runtime, store, run, lease, tools, sessions, grant, client = _setup(tmp_path)
    executions = 0

    def fail_execute(*_args, **_kwargs):
        nonlocal executions
        executions += 1
        raise RuntimeError("injected handler failure")

    monkeypatch.setattr(tools, "execute", fail_execute)
    first = _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-read-unknown",
    )
    old_capability = _call(
        client,
        grant,
        request_id=2,
        runtime_call_id="call-read-unknown",
    )

    assert executions == 1
    assert first.json()["result"]["isError"] is True
    assert (
        first.json()["result"]["structuredContent"]["status"]
        == ToolCallStatus.OUTCOME_UNKNOWN.value
    )
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    assert old_capability.status_code == 401
    assert old_capability.json() == {"error": "invalid_capability"}

    _new_lease, new_tools, new_sessions, new_grant, new_client = (
        _restart_runtime_bridge(runtime, store, run, lease)
    )

    def reject_reexecution(*_args, **_kwargs):
        raise AssertionError("persisted outcome_unknown must replay without execution")

    monkeypatch.setattr(new_tools, "execute", reject_reexecution)
    replay = _call(
        new_client,
        new_grant,
        request_id=3,
        runtime_call_id="call-read-unknown",
    )

    assert replay.json()["result"] == first.json()["result"]
    assert new_sessions.snapshot(new_grant.session_id).state is AgentMcpSessionState.REVOKED
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN


def test_command_executor_failure_after_running_boundary_is_never_replayed(
    tmp_path,
    monkeypatch,
):
    runtime, store, run, lease, _tools, _sessions, grant, client = _setup(tmp_path)
    executions = 0

    def fail_at_command_executor_boundary(*_args, **_kwargs):
        nonlocal executions
        executions += 1
        raise RuntimeError("injected command process failure")

    monkeypatch.setattr(
        "app.services.command_executor.run_command_process",
        fail_at_command_executor_boundary,
    )
    arguments = {
        "command_text": "Write-Output command-process-failure",
        "shell_type": "powershell",
    }
    first = _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-command-process-failure",
        tool_name="windows_command_execute",
        arguments=arguments,
    )

    assert executions == 1
    assert first.json()["result"]["isError"] is True
    assert (
        first.json()["result"]["structuredContent"]["status"]
        == ToolCallStatus.OUTCOME_UNKNOWN.value
    )
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN

    _new_lease, new_tools, _new_sessions, new_grant, new_client = (
        _restart_runtime_bridge(runtime, store, run, lease)
    )

    def reject_reexecution(*_args, **_kwargs):
        raise AssertionError("unknown Command must not execute after restart")

    monkeypatch.setattr(new_tools, "execute", reject_reexecution)
    replay = _call(
        new_client,
        new_grant,
        request_id=2,
        runtime_call_id="call-command-process-failure",
        tool_name="windows_command_execute",
        arguments=arguments,
    )

    assert replay.json()["result"] == first.json()["result"]
    assert executions == 1
    restarted = store.get_run(CASE_ID, run.run_id)
    assert len(restarted.steps) == 1
    assert len(restarted.tool_calls) == 1
    assert restarted.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_owner_heartbeat_runs_while_durable_handler_is_in_flight(
    tmp_path,
    monkeypatch,
):
    (
        _runtime,
        store,
        _run,
        _lease,
        tools,
        _sessions,
        grant,
        client,
    ) = _setup(tmp_path, heartbeat_interval_seconds=0.01)
    original_execute = tools.execute
    original_renew = store.renew_runtime_owner
    renewals = 0

    def slow_execute(*args, **kwargs):
        time.sleep(0.05)
        return original_execute(*args, **kwargs)

    def counted_renew(*args, **kwargs):
        nonlocal renewals
        renewals += 1
        return original_renew(*args, **kwargs)

    monkeypatch.setattr(tools, "execute", slow_execute)
    monkeypatch.setattr(store, "renew_runtime_owner", counted_renew)
    response = _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-heartbeat",
    )

    assert response.json()["result"]["isError"] is False
    assert renewals >= 1


def test_heartbeat_failure_after_handler_persists_unknown_and_revokes_capability(
    tmp_path,
    monkeypatch,
):
    (
        _runtime,
        store,
        run,
        _lease,
        tools,
        sessions,
        grant,
        client,
    ) = _setup(tmp_path, heartbeat_interval_seconds=0.01)
    original_execute = tools.execute
    original_renew = store.renew_runtime_owner
    executions = 0
    renewals = 0

    def slow_execute(*args, **kwargs):
        nonlocal executions
        executions += 1
        time.sleep(0.05)
        return original_execute(*args, **kwargs)

    def fail_background_heartbeat(*args, **kwargs):
        nonlocal renewals
        renewals += 1
        if renewals >= 2:
            raise RuntimeError("injected heartbeat persistence failure")
        return original_renew(*args, **kwargs)

    monkeypatch.setattr(tools, "execute", slow_execute)
    monkeypatch.setattr(store, "renew_runtime_owner", fail_background_heartbeat)
    response = _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-heartbeat-failure",
    )

    assert executions == 1
    assert renewals >= 2
    assert response.json()["result"]["isError"] is True
    assert (
        response.json()["result"]["structuredContent"]["status"]
        == ToolCallStatus.OUTCOME_UNKNOWN.value
    )
    session = sessions.snapshot(grant.session_id)
    assert session.state is AgentMcpSessionState.REVOKED
    assert session.in_flight_steps == 0
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    rejected = _call(
        client,
        grant,
        request_id=2,
        runtime_call_id="call-after-heartbeat-failure",
    )
    assert rejected.status_code == 401
    assert executions == 1


def test_completion_and_settlement_failure_releases_process_slot_then_reconciles_chain(
    tmp_path,
    monkeypatch,
):
    runtime, store, run, lease, _tools, sessions, grant, client = _setup(tmp_path)
    executions = 0

    def fake_run(invocation, **_kwargs):
        nonlocal executions
        executions += 1
        return CommandProcessResult(
            pid=4242,
            return_code=0,
            stdout=b"settlement-recovery-marker\r\n",
            stderr=b"",
            cancelled=False,
            timed_out=False,
            job_object_used=True,
        )

    def reject_all_completion_writes(self, *_args, **_kwargs):
        raise RuntimeError("injected durable completion failure")

    monkeypatch.setattr("app.services.command_executor.run_command_process", fake_run)
    monkeypatch.setattr(
        RuntimeEventProjector,
        "complete_runtime_call",
        reject_all_completion_writes,
    )
    arguments = {
        "command_text": "Write-Output settlement-recovery-marker",
        "shell_type": "powershell",
    }
    failed_settlement = _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-settlement-failure",
        tool_name="windows_command_execute",
        arguments=arguments,
    )

    assert executions == 1
    assert failed_settlement.json()["result"]["isError"] is True
    assert (
        failed_settlement.json()["result"]["structuredContent"]["status"]
        == ToolCallStatus.OUTCOME_UNKNOWN.value
    )
    frozen = sessions.snapshot(grant.session_id)
    assert frozen.state is AgentMcpSessionState.REVOKED
    assert frozen.in_flight_steps == 0
    post_failure_grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools={"windows_command_execute"},
        ttl_seconds=600,
    )
    blocked_by_durable_state = _call(
        client,
        post_failure_grant,
        request_id=2,
        runtime_call_id="call-new-on-durable-running-state",
        tool_name="windows_command_execute",
        arguments=arguments,
    )
    assert blocked_by_durable_state.json()["result"]["isError"] is True
    assert (
        blocked_by_durable_state.json()["result"]["structuredContent"]["error_code"]
        == "session_busy"
    )
    assert executions == 1
    old_capability = _call(
        client,
        grant,
        request_id=3,
        runtime_call_id="call-new-on-frozen-capability",
        tool_name="windows_command_execute",
        arguments=arguments,
    )
    assert old_capability.status_code == 401
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].status is ToolCallStatus.RUNNING

    _new_lease, _new_tools, new_sessions, new_grant, new_client = (
        _restart_runtime_bridge(runtime, store, run, lease)
    )
    blocked_new_call = _call(
        new_client,
        new_grant,
        request_id=4,
        runtime_call_id="call-new-after-restart",
        tool_name="windows_command_execute",
        arguments=arguments,
    )
    assert blocked_new_call.json()["result"]["isError"] is True
    assert (
        blocked_new_call.json()["result"]["structuredContent"]["status"]
        == ToolCallStatus.OUTCOME_UNKNOWN.value
    )
    assert new_sessions.snapshot(new_grant.session_id).state is AgentMcpSessionState.REVOKED
    assert executions == 1
    assert len(store.get_run(CASE_ID, run.run_id).steps) == 1

    exact_grant = new_sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=600,
    )
    reconciled = _call(
        new_client,
        exact_grant,
        request_id=5,
        runtime_call_id="call-settlement-failure",
        tool_name="windows_command_execute",
        arguments=arguments,
    )

    assert reconciled.json()["result"]["isError"] is False
    assert executions == 1
    final = store.get_run(CASE_ID, run.run_id)
    assert len(final.steps) == 1
    assert [call.status for call in final.tool_calls] == [
        ToolCallStatus.OUTCOME_UNKNOWN,
        ToolCallStatus.COMPLETED,
    ]
    assert (
        reconciled.json()["result"]["structuredContent"]["details"]["command_id"]
        == runtime_command_id(final.tool_calls[0].tool_call_id)
    )


def test_conflicting_old_call_id_cannot_execute_a_different_tool(
    tmp_path,
    monkeypatch,
):
    _runtime, store, run, _lease, _tools, _sessions, grant, client = _setup(tmp_path)
    first = _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-cross-tool-conflict",
    )
    command_executed = False

    def should_not_run(*_args, **_kwargs):
        nonlocal command_executed
        command_executed = True
        raise AssertionError("conflicting Command must not execute")

    monkeypatch.setattr(
        "app.services.command_executor.run_command_process",
        should_not_run,
    )
    conflict = _call(
        client,
        grant,
        request_id=2,
        runtime_call_id="call-cross-tool-conflict",
        tool_name="windows_command_execute",
        arguments={"command_text": "hostname"},
    )

    assert first.json()["result"]["isError"] is False
    assert conflict.json()["result"]["isError"] is True
    assert command_executed is False
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert aggregate.steps[0].tool_name == "case_status_read"


def test_runtime_call_claim_after_completion_is_replay_decision(tmp_path):
    _runtime, store, run, lease, _tools, _sessions, grant, client = _setup(tmp_path)
    _call(
        client,
        grant,
        request_id=1,
        runtime_call_id="call-explicit-replay",
    )
    aggregate = store.get_run(CASE_ID, run.run_id)
    call = aggregate.tool_calls[0]
    replay = store.ensure_runtime_call(
        # Reuse the exact durable correlation reconstructed from the Step.
        RuntimeToolCallCorrelation(
            case_id=CASE_ID,
            run_id=run.run_id,
            runtime_thread_id=THREAD_ID,
            runtime_turn_id=TURN_ID,
            runtime_call_id="call-explicit-replay",
            tool_name=call.tool_name,
            tool_version=call.tool_version,
            category=call.category,
            arguments=call.input,
        ),
        lease.owner_instance_id,
        lease.owner_generation,
    )

    assert replay.decision is RuntimeCallDecision.REPLAY_COMPLETED
    assert replay.outcome is not None


def test_durable_tenth_step_executes_and_eleventh_is_rejected_before_handler(
    tmp_path,
    monkeypatch,
):
    _runtime, store, run, _lease, tools, _sessions, grant, client = _setup(tmp_path)
    original_execute = tools.execute
    executions = 0

    def counted_execute(*args, **kwargs):
        nonlocal executions
        executions += 1
        return original_execute(*args, **kwargs)

    monkeypatch.setattr(tools, "execute", counted_execute)
    for index in range(1, 11):
        response = _call(
            client,
            grant,
            request_id=index,
            runtime_call_id=f"call-step-{index}",
        )
        assert response.json()["result"]["isError"] is False

    eleventh = _call(
        client,
        grant,
        request_id=11,
        runtime_call_id="call-step-11",
    )

    assert executions == 10
    assert eleventh.json()["result"]["isError"] is True
    assert (
        eleventh.json()["result"]["structuredContent"]["error_code"]
        == "max_steps_reached"
    )
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.run.status is RunStatus.RUNNING
    assert aggregate.run.finished_at is None
    assert len(aggregate.steps) == 10
