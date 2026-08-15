from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.agent_tools import (
    AGENT_PHASE1_TOOL_NAMES,
    get_agent_tool_registry,
    run_agent_tool,
)
from app.services.cases import create_case_workspace


def test_phase1_registry_declares_expected_tools_and_no_command_execution():
    registry = get_agent_tool_registry()

    assert [tool.tool_name for tool in registry] == [
        "case_status_read",
        "scenario_load",
        "evidence_search",
        "notebook_summary",
        "investigation_review_generate",
        "final_report_draft_generate",
    ]
    assert AGENT_PHASE1_TOOL_NAMES == [tool.tool_name for tool in registry]
    assert all(not tool.side_effects.get("executes_commands") for tool in registry)
    assert all(not tool.requires_confirmation for tool in registry)
    assert {tool.category for tool in registry} == {"read", "write_case", "write_artifact"}


def test_scenario_load_is_legacy_bootstrap_only():
    """scenario_load stays available to the compatibility facade, not durable planning."""
    legacy_names = [tool.tool_name for tool in get_agent_tool_registry()]

    assert "scenario_load" in legacy_names


def test_case_status_tool_returns_bounded_summary(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, "CASE-20260704-agent", "Agent Case", "TraceUSB Lab")

    result = run_agent_tool(runtime, "CASE-20260704-agent", "case_status_read", {})

    assert result.tool_name == "case_status_read"
    assert result.status == "completed"
    assert result.evidence_refs == []
    assert result.artifact_refs == []
    assert result.audit_refs == []
    assert result.side_effects["writes_case_db"] is False
    assert result.side_effects["executes_commands"] is False
    assert result.result["summary_counts"]["evidence"] == 0


def test_scenario_load_tool_reuses_builtin_loader_and_returns_evidence_refs(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)

    result = run_agent_tool(
        runtime,
        "CASE-20260704-agent",
        "scenario_load",
        {"scenario_id": "multi-hop-trace-002"},
    )

    assert result.tool_name == "scenario_load"
    assert result.status == "completed"
    assert result.side_effects["writes_case_db"] is True
    assert result.side_effects["writes_audit"] is True
    assert result.evidence_refs
    assert result.result["scenario_id"] == "multi-hop-trace-002"
    assert result.result["case"]["case_id"] == "CASE-20260704-agent"


def test_evidence_search_tool_returns_matches_after_scenario_load(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        "CASE-20260704-agent",
        "scenario_load",
        {"scenario_id": "multi-hop-trace-002"},
    )

    result = run_agent_tool(
        runtime,
        "CASE-20260704-agent",
        "evidence_search",
        {"query": "203.0.113.23", "source_type": "firewall_log", "limit": 5},
    )

    assert result.tool_name == "evidence_search"
    assert result.status == "completed"
    assert result.evidence_refs
    assert result.result["total_matched_evidence"] >= 1
    assert result.side_effects["writes_case_db"] is False


def test_artifact_tools_return_case_local_artifact_refs(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    run_agent_tool(
        runtime,
        "CASE-20260704-agent",
        "scenario_load",
        {"scenario_id": "multi-hop-trace-002"},
    )

    review = run_agent_tool(
        runtime,
        "CASE-20260704-agent",
        "investigation_review_generate",
        {},
    )
    final_draft = run_agent_tool(
        runtime,
        "CASE-20260704-agent",
        "final_report_draft_generate",
        {"variant": "brief"},
    )

    assert review.artifact_refs
    assert final_draft.artifact_refs
    assert all(
        item["rel_path"].startswith("cases/CASE-20260704-agent/")
        for item in [*review.artifact_refs, *final_draft.artifact_refs]
    )
    assert review.side_effects["executes_commands"] is False
    assert final_draft.side_effects["executes_commands"] is False
