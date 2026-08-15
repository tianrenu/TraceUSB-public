import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.services.minimax_client import MiniMaxNotConfigured
from app.services.progress_notes import PROGRESS_NOTE_SECTION_TITLES


def test_settings_reports_minimax_configured_without_exposing_key(monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)

    response = TestClient(app).get("/api/settings")

    assert response.status_code == 200
    assert response.json()["minimax"]["configured"] is True
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text


def test_settings_uses_traceusb_home_environment_path(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))

    response = TestClient(app).get("/api/settings")

    assert response.status_code == 200
    payload = response.json()
    assert payload["traceusb_home_abs"] == str(tmp_path.resolve())
    assert payload["default_cases_root_abs"] == str((tmp_path / "cases").resolve())


def test_create_case_creates_workspace_under_traceusb_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))

    response = TestClient(app).post(
        "/api/cases",
        json={
            "case_id": "CASE-20260624-api",
            "name": "API Case",
            "customer_name": "TraceUSB Lab",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    case_dir = tmp_path / "cases" / "CASE-20260624-api"
    assert payload["case_id"] == "CASE-20260624-api"
    assert payload["name"] == "API Case"
    assert payload["customer_name"] == "TraceUSB Lab"
    assert payload["case_dir_abs"] == str(case_dir.resolve())
    assert payload["case_dir_rel"] == "cases/CASE-20260624-api"
    assert (case_dir / "evidence" / "commands").is_dir()


def test_import_scenarios_lists_builtin_multi_hop_trace():
    response = TestClient(app).get("/api/imports/scenarios")

    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    scenario = next(item for item in scenarios if item["id"] == "multi-hop-trace-001")
    assert scenario["path"].endswith("samples/scenarios/multi-hop-trace-001")
    assert scenario["file_count"] >= 9
    assert "description" in scenario


def test_command_run_executes_cmd_and_returns_evidence_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={"case_id": "CASE-20260624-cmd", "name": "Command API", "customer_name": ""},
    )

    response = client.post(
        "/api/commands/run",
        json={
            "case_id": "CASE-20260624-cmd",
            "command_id": "CMD-API-0001",
            "command_text": "echo traceusb-api",
            "shell_type": "cmd",
            "timeout_seconds": 30,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == "CASE-20260624-cmd"
    assert payload["command_id"] == "CMD-API-0001"
    assert payload["exit_code"] == 0
    assert payload["evidence_id"]
    assert len(payload["output_sha256"]) == 64

    for key in ["stdout_rel_path", "stderr_rel_path", "evidence_rel_path"]:
        assert payload[key].startswith("cases/CASE-20260624-cmd/evidence/commands/")
    for key in ["stdout_abs_path", "stderr_abs_path", "evidence_abs_path"]:
        assert Path(payload[key]).exists()

    stdout_text = Path(payload["stdout_abs_path"]).read_text(encoding="utf-8")
    assert "traceusb-api" in stdout_text


def test_command_run_timeout_returns_stable_504(monkeypatch):
    def raise_timeout(**_kwargs):
        raise subprocess.TimeoutExpired(cmd="cmd", timeout=1)

    monkeypatch.setattr("app.api.commands.execute_command", raise_timeout)
    client = TestClient(app, raise_server_exceptions=False)

    response = client.post(
        "/api/commands/run",
        json={
            "case_id": "CASE-20260624-timeout",
            "command_id": "CMD-TIMEOUT-0001",
            "command_text": "echo traceusb-timeout",
            "shell_type": "cmd",
            "timeout_seconds": 1,
        },
    )

    assert response.status_code == 504
    assert response.json()["detail"]["error"] == "command_timeout"
    assert response.json()["detail"]["timeout_seconds"] == 1
    assert "traceusb-timeout" in response.json()["detail"]["message"]


def test_ai_progress_note_sample_returns_fixed_markdown_sections():
    response = TestClient(app).post("/api/ai/progress-note/sample")

    assert response.status_code == 200
    markdown = response.json()["markdown"]
    for section in PROGRESS_NOTE_SECTION_TITLES:
        assert section in markdown
    assert "## 当前瓶颈" in markdown
    assert "## 下一步建议" in markdown


def test_ai_direct_command_loop_endpoint_returns_orchestrator_result(monkeypatch):
    async def fake_loop(**kwargs):
        assert kwargs["case_id"] == "CASE-20260624-ai"
        assert kwargs["objective"] == "检查当前网络连接"
        assert kwargs["max_steps"] == 3
        return {
            "case_id": kwargs["case_id"],
            "objective": kwargs["objective"],
            "status": "stopped",
            "max_steps": kwargs["max_steps"],
            "steps": [
                {
                    "step_index": 1,
                    "action": "run_command",
                    "command_id": "CMD-AI-0001",
                    "evidence_id": "EV-CMD-AI-0001",
                }
            ],
            "summary": "EV-CMD-AI-0001 已完成采集。",
            "progress_note": "# AI 阶段推进记录\n\n## 新增 Evidence ID\n\n- EV-CMD-AI-0001\n",
            "evidence_ids": ["EV-CMD-AI-0001"],
        }

    monkeypatch.setattr("app.api.ai.run_ai_direct_command_loop", fake_loop)

    response = TestClient(app).post(
        "/api/ai/direct-command-loop",
        json={
            "case_id": "CASE-20260624-ai",
            "objective": "检查当前网络连接",
            "max_steps": 3,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "stopped"
    assert payload["steps"][0]["command_id"] == "CMD-AI-0001"
    assert payload["evidence_ids"] == ["EV-CMD-AI-0001"]


def test_ai_direct_command_loop_endpoint_handles_minimax_not_configured_without_key(monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"

    async def fake_loop(**_kwargs):
        raise MiniMaxNotConfigured(f"MiniMax is not configured. Set MiniMax_API_KEY. {secret_key}")

    monkeypatch.setattr("app.api.ai.run_ai_direct_command_loop", fake_loop)
    client = TestClient(app, raise_server_exceptions=False)

    response = client.post(
        "/api/ai/direct-command-loop",
        json={
            "case_id": "CASE-20260624-ai",
            "objective": "检查当前网络连接",
        },
    )

    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "minimax_not_configured"
    assert "MiniMax_API_KEY" not in response.text
    assert secret_key not in response.text


def test_ai_recommendations_endpoint_returns_service_result(monkeypatch):
    async def fake_recommendations(**kwargs):
        assert kwargs["case_id"] == "CASE-20260625-ai"
        assert kwargs["focus"] == "推进 NAT 后续调查"
        return {
            "case_id": kwargs["case_id"],
            "status": "generated",
            "focus": kwargs["focus"],
            "confirmed_facts": ["EV-1 已作为 Evidence 落盘。"],
            "high_confidence_judgments": ["优先调查 WIN-FIN-023。"],
            "hypotheses": [],
            "missing_info": [],
            "recommended_tasks": ["执行 Windows Quick Triage。"],
            "recommended_commands": ["tasklist /svc"],
            "evidence_refs": ["EV-1"],
            "warnings": [],
            "json_abs_path": "D:/TraceUSB/cases/CASE-20260625-ai/ai/recommendations/a.json",
            "json_rel_path": "cases/CASE-20260625-ai/ai/recommendations/a.json",
            "markdown_abs_path": "D:/TraceUSB/cases/CASE-20260625-ai/ai/recommendations/a.md",
            "markdown_rel_path": "cases/CASE-20260625-ai/ai/recommendations/a.md",
        }

    monkeypatch.setattr("app.api.ai.generate_case_recommendations", fake_recommendations)

    response = TestClient(app).post(
        "/api/ai/recommendations",
        json={"case_id": "CASE-20260625-ai", "focus": "推进 NAT 后续调查"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "generated"
    assert payload["recommended_commands"] == ["tasklist /svc"]
    assert payload["evidence_refs"] == ["EV-1"]


def test_ai_recommendations_endpoint_handles_minimax_not_configured_without_key(monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"

    async def fake_recommendations(**_kwargs):
        raise MiniMaxNotConfigured(f"MiniMax_API_KEY missing: {secret_key}")

    monkeypatch.setattr("app.api.ai.generate_case_recommendations", fake_recommendations)

    response = TestClient(app, raise_server_exceptions=False).post(
        "/api/ai/recommendations",
        json={"case_id": "CASE-20260625-ai"},
    )

    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "minimax_not_configured"
    assert "MiniMax_API_KEY" not in response.text
    assert secret_key not in response.text
