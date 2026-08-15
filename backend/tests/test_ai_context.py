import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.ai_context import (
    list_agent_loop_contexts,
    read_agent_loop_context,
    save_agent_loop_context,
)
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace


def test_save_agent_loop_context_writes_json_sha256_and_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-AICTX",
        "AI Context",
        "Synthetic Lab",
    )

    result = save_agent_loop_context(
        runtime,
        {
            "case_id": workspace.case_id,
            "objective": "检查网络连接",
            "status": "stopped",
            "max_steps": 2,
            "steps": [
                {
                    "step_index": 1,
                    "action": "run_command",
                    "command_id": "CMD-AI-CTX-0001",
                    "command_text": "echo ai-context",
                    "shell_type": "cmd",
                    "reason": "collect connection baseline",
                    "exit_code": 0,
                    "evidence_id": "EV-CMD-AI-CTX-0001",
                    "stdout_rel_path": (
                        f"cases/{workspace.case_id}/evidence/commands/"
                        "CMD-AI-CTX-0001.stdout.txt"
                    ),
                    "stderr_rel_path": (
                        f"cases/{workspace.case_id}/evidence/commands/"
                        "CMD-AI-CTX-0001.stderr.txt"
                    ),
                    "evidence_rel_path": (
                        f"cases/{workspace.case_id}/evidence/commands/"
                        "CMD-AI-CTX-0001.evidence.json"
                    ),
                    "output_sha256": "a" * 64,
                },
                {
                    "step_index": 2,
                    "action": "stop",
                    "summary": "采集完成",
                    "next_steps": ["Review EV-CMD-AI-CTX-0001"],
                },
            ],
            "summary": "采集完成",
            "progress_note": "# AI 阶段推进记录\n\n- EV-CMD-AI-CTX-0001\n",
            "evidence_ids": ["EV-CMD-AI-CTX-0001"],
        },
    )

    assert result["context_id"].startswith("AICTX-")
    assert result["rel_path"].startswith(f"cases/{workspace.case_id}/ai/context/")
    assert Path(result["abs_path"]).is_file()
    assert len(result["sha256"]) == 64
    assert result["audit"]["action_type"] == "ai.context.saved"
    assert result["audit"]["audit_id"]

    packet = read_agent_loop_context(runtime, workspace.case_id, result["context_id"])
    assert packet["schema_version"] == "traceusb.ai_context.v1"
    assert packet["objective"] == "检查网络连接"
    assert packet["steps"][0]["ai_reason"] == "collect connection baseline"
    assert packet["steps"][0]["advisory_fields"] == ["ai_reason"]
    assert packet["steps"][1]["advisory_fields"] == ["summary", "next_steps"]
    assert packet["side_effects"]["writes_graph"] is False
    assert packet["side_effects"]["writes_task"] is False
    assert packet["side_effects"]["calls_llm"] is False
    assert packet["side_effects"]["executes_commands"] is False

    raw_packet = json.loads(Path(result["abs_path"]).read_text(encoding="utf-8"))
    assert raw_packet == packet

    audits = list_audit_events(runtime, workspace.case_id)
    saved_events = [
        event for event in audits if event["action_type"] == "ai.context.saved"
    ]
    assert len(saved_events) == 1
    assert saved_events[0]["details"]["context_id"] == result["context_id"]
    assert saved_events[0]["details"]["rel_path"] == result["rel_path"]
    assert saved_events[0]["details"]["sha256"] == result["sha256"]


def test_list_agent_loop_contexts_returns_summary_and_bounds_broken_json(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-AICTX-LIST",
        "AI Context",
        "Synthetic Lab",
    )
    saved = save_agent_loop_context(
        runtime,
        {
            "case_id": workspace.case_id,
            "objective": "检查服务",
            "status": "max_steps_reached",
            "max_steps": 1,
            "steps": [],
            "summary": "AI Direct Command Agent Loop reached max steps (1) and stopped.",
            "progress_note": "# AI 阶段推进记录\n",
            "evidence_ids": [],
        },
    )
    broken_path = runtime.case_dir(workspace.case_id) / "ai" / "context" / "AICTX-broken.json"
    broken_path.write_text("{not-json", encoding="utf-8")

    listing = list_agent_loop_contexts(runtime, workspace.case_id)

    assert listing["case_id"] == workspace.case_id
    assert [item["context_id"] for item in listing["contexts"]] == [saved["context_id"]]
    assert listing["contexts"][0]["objective"] == "检查服务"
    assert listing["contexts"][0]["status"] == "max_steps_reached"
    assert listing["contexts"][0]["step_count"] == 0
    assert listing["contexts"][0]["rel_path"] == saved["rel_path"]
    assert len(listing["contexts"][0]["sha256"]) == 64
    assert listing["warnings"]


def test_ai_context_list_and_read_api(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-AICTX-API",
        "AI Context",
        "Synthetic Lab",
    )
    saved = save_agent_loop_context(
        runtime,
        {
            "case_id": workspace.case_id,
            "objective": "检查网络连接",
            "status": "stopped",
            "max_steps": 1,
            "steps": [],
            "summary": "done",
            "progress_note": "# AI 阶段推进记录\n",
            "evidence_ids": [],
        },
    )

    client = TestClient(app)
    listing = client.get(f"/api/cases/{workspace.case_id}/ai/contexts")

    assert listing.status_code == 200
    assert listing.json()["contexts"][0]["context_id"] == saved["context_id"]
    assert listing.json()["contexts"][0]["rel_path"] == saved["rel_path"]

    detail = client.get(f"/api/cases/{workspace.case_id}/ai/contexts/{saved['context_id']}")
    assert detail.status_code == 200
    assert detail.json()["context_id"] == saved["context_id"]
    assert detail.json()["side_effects"]["writes_graph"] is False
    assert detail.json()["side_effects"]["writes_task"] is False


def test_ai_context_read_api_missing_context_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-AICTX-404",
        "AI Context",
        "Synthetic Lab",
    )
    client = TestClient(app)

    response = client.get(
        f"/api/cases/{workspace.case_id}/ai/contexts/AICTX-20260630T000000Z-missing"
    )

    assert response.status_code == 404
