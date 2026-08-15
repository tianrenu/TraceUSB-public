import json
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.agent_coordinator import run_agent_chat_turn
from app.services.cases import create_case_workspace
from app.services.case_read import list_audit_events
from app.services.case_read import CaseReadNotFound


def test_agent_chat_turn_loads_trace002_and_writes_turn_artifact(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)

    response = run_agent_chat_turn(
        runtime,
        case_id="CASE-20260704-agent",
        user_message="导入 multi-hop-trace-002 并初步分析",
    )

    assert response["schema_version"] == "traceusb.agent_chat.v1"
    assert response["turn_id"].startswith("AGTURN-")
    assert response["plan"]
    assert len(response["tool_calls"]) >= 3
    assert "scenario_load" in [item["tool_name"] for item in response["tool_calls"]]
    assert "notebook_summary" in [item["tool_name"] for item in response["tool_calls"]]
    assert response["evidence_refs"]
    assert response["artifact_refs"]
    assert response["advisory"] is True
    assert response["confirmed_fact"] is False
    assert response["side_effects"]["executes_commands"] is False
    assert response["side_effects"]["writes_audit"] is True

    turn_path = tmp_path / response["turn_artifact"]["rel_path"]
    assert turn_path.is_file()
    turn_payload = json.loads(turn_path.read_text(encoding="utf-8"))
    assert turn_payload["turn_id"] == response["turn_id"]
    assert turn_payload["confirmed_fact"] is False

    audit_events = list_audit_events(runtime, "CASE-20260704-agent")
    assert any(
        event["action_type"] == "agent.chat.turn"
        and event["details"]["turn_id"] == response["turn_id"]
        for event in audit_events
    )


def test_agent_chat_turn_does_not_implicitly_create_case_for_read_goal(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)

    try:
        run_agent_chat_turn(
            runtime,
            case_id="CASE-20260704-agent",
            user_message="分析当前案件",
        )
    except CaseReadNotFound as exc:
        assert "Case database not found" in str(exc) or "Case directory not found" in str(exc)
    else:
        raise AssertionError("expected missing non-scenario case to be rejected")

    assert not (tmp_path / "cases" / "CASE-20260704-agent" / "case.db").exists()


def test_agent_chat_turn_continues_after_tool_failure(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, "CASE-20260704-agent", "Agent Case", "TraceUSB Lab")

    response = run_agent_chat_turn(
        runtime,
        case_id="CASE-20260704-agent",
        user_message="导入 missing-scenario 并初步分析",
    )

    assert response["schema_version"] == "traceusb.agent_chat.v1"
    assert any(item["status"] == "failed" for item in response["tool_calls"])
    assert response["blockers"]
    assert response["advisory"] is True
    assert response["confirmed_fact"] is False
    assert response["side_effects"]["executes_commands"] is False


def test_agent_chat_turn_sanitizes_minimax_secret(tmp_path: Path, monkeypatch):
    secret = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, "CASE-20260704-agent", "Agent Case", "TraceUSB Lab")

    response = run_agent_chat_turn(
        runtime,
        case_id="CASE-20260704-agent",
        user_message=f"请分析 {secret}，不要泄露 MiniMax_API_KEY",
    )

    serialized = json.dumps(response, ensure_ascii=False)
    assert secret not in serialized
    assert "MiniMax_API_KEY" not in serialized


def test_agent_chat_turn_artifact_contains_final_audit_ref(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)

    response = run_agent_chat_turn(
        runtime,
        case_id="CASE-20260704-agent",
        user_message="导入 multi-hop-trace-002 并初步分析",
    )

    turn_path = tmp_path / response["turn_artifact"]["rel_path"]
    turn_payload = json.loads(turn_path.read_text(encoding="utf-8"))

    assert response["audit_refs"]
    assert turn_payload["audit_refs"] == response["audit_refs"]
