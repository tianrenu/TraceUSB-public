from __future__ import annotations

from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from probe_runtime_serial_read_reliability import run_probe  # noqa: E402
from serial_read_batch_reliability_fixture import (  # noqa: E402
    make_tool_batch_stream,
    validate_provider_batch,
)

from app.application.agent_runtime import TurnStarted  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    CreateRuntimeRun,
    ToolCallStatus,
)
from app.services.agent_mcp_sessions import (  # noqa: E402
    AgentMcpCapabilityRejected,
    AgentMcpSessionError,
    AgentMcpSessionRegistry,
    AgentMcpSessionState,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.investigation_tools import InvestigationToolRegistry  # noqa: E402
from app.services.runtime_event_projector import RuntimeEventProjector  # noqa: E402


READ_TOOL = "mcp__traceusb__case_status_read"
WRITE_TOOL = "mcp__traceusb__windows_command_execute"
CASE_ID = "CASE-20260808-SERIAL-READ-RELIABILITY"
RUNTIME_INSTANCE_ID = "runtime-serial-read-reliability"


def _runtime_bridge(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Serial read reliability", "TraceUSB Synthetic Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Synthetic serial read reliability")
    )
    lease = store.acquire_runtime_owner(CASE_ID, run.run_id, "8f2de8b4-4ce0-4e4c-a7f7-0b1b4a84f1ae")
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Synthetic serial read reliability",
    )
    projector.project(
        TurnStarted(
            thread_id="thread-serial-read-reliability",
            turn_id="turn-serial-read-reliability",
            status="inProgress",
        )
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools={"case_status_read", "evidence_search"},
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, store, tools, projector, sessions, grant, bridge


def _metadata(call_id: str) -> dict[str, object]:
    return {
        "threadId": "thread-serial-read-reliability",
        "x-codex-turn-metadata": {
            "thread_id": "thread-serial-read-reliability",
            "turn_id": "turn-serial-read-reliability",
        },
        "traceusb/runtimeCallId": call_id,
    }


def test_candidate_fixture_matrix_rejects_invalid_before_emission():
    result = run_probe()

    assert result["status"] == "pass"
    assert result["synthetic_input_only"] is True
    assert result["production_gateway_modified"] is True
    assert result["shared_validation_predicate"] is True
    assert result["server_policy_default"] == "reject"
    assert result["deferred_emission_candidate"] is True
    assert result["compatibility_enabled"] is False
    assert result["provider_request_count"] == 0
    assert result["mcp_handler_count"] == 0
    assert result["durable_tool_call_count"] == 0
    assert result["invalid_cases_reject_before_emission"] is True
    assert len(result["observations"]) == 13
    assert result["scenario_set_exact"] is True
    assert result["happy_order_and_emission_exact"] is True
    assert result["registry_read_only_tool_count"] >= 1


@pytest.mark.parametrize(
    "frames,reason",
    [
        (make_tool_batch_stream((READ_TOOL, READ_TOOL), arguments=("{}", "{bad")), "malformed"),
        (make_tool_batch_stream((READ_TOOL, READ_TOOL), call_ids=("same", "same")), "duplicate"),
        (make_tool_batch_stream((READ_TOOL, WRITE_TOOL)), "read_only"),
        (make_tool_batch_stream((READ_TOOL, READ_TOOL, READ_TOOL)), "count"),
    ],
)
def test_oracle_invalid_batch_has_zero_downstream_emission(frames, reason):
    observation = validate_provider_batch(
        frames,
        allowed_read_tools={READ_TOOL},
        scenario=reason,
    )

    assert observation.status == "reject"
    assert observation.downstream_event_count == 0


def test_oracle_valid_batch_preserves_provider_ordinal():
    observation = validate_provider_batch(
        make_tool_batch_stream((READ_TOOL, READ_TOOL), call_ids=("first", "second")),
        allowed_read_tools={READ_TOOL},
    )

    assert observation.status == "pass"
    assert observation.ordered_call_ids == ("first", "second")
    assert observation.downstream_event_count > 0


def test_candidate_read_oracle_uses_actual_registry_categories_and_side_effects(
    tmp_path: Path,
):
    registry = InvestigationToolRegistry(RuntimePaths.from_home(tmp_path))
    manifests = {item.name: item for item in registry.manifest()}

    read_manifest = manifests["case_status_read"]
    write_manifest = manifests["windows_command_execute"]
    assert read_manifest.category.value == "read"
    assert read_manifest.side_effects.model_dump(mode="json") == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_command": False,
    }
    assert write_manifest.category.value == "command"
    assert write_manifest.side_effects.executes_command is True


def test_durable_prefix_unknown_revokes_session_and_never_creates_queued_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _runtime, store, tools, projector, sessions, grant, bridge = _runtime_bridge(tmp_path)
    original_execute = tools.execute
    executed: list[str] = []

    def fail_second(*args, **kwargs):  # type: ignore[no-untyped-def]
        call_id = kwargs.get("runtime_tool_call_id")
        if isinstance(call_id, str):
            executed.append(call_id)
            if len(executed) == 2:
                raise RuntimeError("synthetic second read handler failure")
        return original_execute(*args, **kwargs)

    monkeypatch.setattr(tools, "execute", fail_second)

    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name="evidence_search",
        arguments={"query": "first"},
        runtime_metadata=_metadata("serial-read-call-1"),
    )
    second = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name="case_status_read",
        arguments={},
        runtime_metadata=_metadata("serial-read-call-2"),
    )

    assert first.status is ToolCallStatus.COMPLETED
    assert second.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    aggregate = store.get_run(CASE_ID, projector.run_id)
    assert [call.status for call in aggregate.tool_calls] == [
        ToolCallStatus.COMPLETED,
        ToolCallStatus.OUTCOME_UNKNOWN,
    ]
    assert aggregate.run.status.value == "interrupted"

    with pytest.raises(AgentMcpCapabilityRejected):
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="case_status_read",
            arguments={},
            runtime_metadata=_metadata("serial-read-call-3"),
        )
    assert len(executed) == 2


def test_first_call_unknown_blocks_queued_second_before_authorization_or_handler(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _runtime, store, tools, projector, sessions, grant, bridge = _runtime_bridge(tmp_path)
    original_execute = tools.execute
    handler_calls: list[str] = []

    def fail_first(*args, **kwargs):  # type: ignore[no-untyped-def]
        call_id = kwargs.get("runtime_tool_call_id")
        if isinstance(call_id, str):
            handler_calls.append(call_id)
        if len(handler_calls) == 1:
            raise RuntimeError("synthetic first read outcome unknown")
        return original_execute(*args, **kwargs)

    monkeypatch.setattr(tools, "execute", fail_first)
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name="case_status_read",
        arguments={},
        runtime_metadata=_metadata("serial-read-first-unknown"),
    )
    assert first.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED

    with pytest.raises(AgentMcpCapabilityRejected):
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="case_status_read",
            arguments={},
            runtime_metadata=_metadata("serial-read-queued-second"),
        )

    aggregate = store.get_run(CASE_ID, projector.run_id)
    assert len(handler_calls) == 1
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert aggregate.run.status.value == "interrupted"


def test_completed_prefix_replay_is_exact_and_does_not_repeat_handler(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _runtime, store, tools, projector, sessions, grant, bridge = _runtime_bridge(tmp_path)
    original_execute = tools.execute
    handler_calls: list[str] = []

    def observed_execute(*args, **kwargs):  # type: ignore[no-untyped-def]
        call_id = kwargs.get("runtime_tool_call_id")
        if isinstance(call_id, str):
            handler_calls.append(call_id)
        return original_execute(*args, **kwargs)

    monkeypatch.setattr(tools, "execute", observed_execute)
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name="case_status_read",
        arguments={},
        runtime_metadata=_metadata("serial-read-replay-1"),
    )
    second = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name="case_status_read",
        arguments={},
        runtime_metadata=_metadata("serial-read-replay-2"),
    )
    assert first.status is ToolCallStatus.COMPLETED
    assert second.status is ToolCallStatus.COMPLETED

    replay_grant = sessions.issue(
        case_id=CASE_ID,
        run_id=projector.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools={"case_status_read"},
        ttl_seconds=300,
    )
    replay = bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name="case_status_read",
        arguments={},
        runtime_metadata=_metadata("serial-read-replay-1"),
    )

    assert replay == first
    assert len(handler_calls) == 2
    assert len(store.get_run(CASE_ID, projector.run_id).tool_calls) == 2


def test_same_runtime_call_id_with_different_input_fails_closed_without_new_attempt(
    tmp_path: Path,
):
    _runtime, store, _tools, projector, _sessions, grant, bridge = _runtime_bridge(tmp_path)
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name="evidence_search",
        arguments={"query": "first"},
        runtime_metadata=_metadata("serial-read-conflict"),
    )
    assert first.status is ToolCallStatus.COMPLETED

    with pytest.raises(AgentMcpSessionError) as exc_info:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="evidence_search",
            arguments={"query": "different"},
            runtime_metadata=_metadata("serial-read-conflict"),
        )

    assert exc_info.value.error_code == "runtime_projection_conflict"
    assert len(store.get_run(CASE_ID, projector.run_id).tool_calls) == 1
