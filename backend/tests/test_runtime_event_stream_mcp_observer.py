from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from app.application.agent_runtime import TurnStarted
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import CreateRuntimeRun
from app.services.agent_mcp_sessions import AgentMcpSessionRegistry
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.cases import create_case_workspace
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_event_projector import RuntimeEventProjector
from app.services.runtime_event_stream_diagnostics import RuntimeEventStreamDiagnostics


def test_mcp_durable_handoff_reports_bounded_stages(tmp_path: Path) -> None:
    runtime = RuntimePaths.from_home(tmp_path)
    case_id = "CASE-20260814-EVENT-OBSERVER"
    create_case_workspace(runtime, case_id, "Event observer", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(CreateRuntimeRun(case_id=case_id, goal="observer"))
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
        user_message="observer",
    )
    projector.project(TurnStarted(thread_id="thread-observer", turn_id="turn-observer", status="inProgress"))
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id="runtime-observer",
        allowed_tools={"case_status_read"},
        ttl_seconds=300,
    )
    diagnostics = RuntimeEventStreamDiagnostics()
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
        runtime_event_diagnostics=diagnostics,
    )
    outcome = bridge.call_tool(
        grant.capability,
        runtime_instance_id="runtime-observer",
        tool_name="case_status_read",
        arguments={},
        runtime_metadata={
            "threadId": "thread-observer",
            "x-codex-turn-metadata": {
                "thread_id": "thread-observer",
                "turn_id": "turn-observer",
            },
            "traceusb/runtimeCallId": "call-observer",
        },
    )
    assert outcome.status.value == "completed"
    diagnostics.close("stream_eof", "runtime_event_stream_failed")
    snapshot = diagnostics.snapshot()
    assert snapshot["mcp_stage_counts"]["request_accepted"] == 1
    assert snapshot["mcp_stage_counts"]["running"] == 1
    assert snapshot["mcp_stage_counts"]["completed"] == 1
    assert snapshot["mcp_stage_counts"]["settled"] == 1
    assert snapshot["valid"] is True
    assert "call-observer" not in str(snapshot)
