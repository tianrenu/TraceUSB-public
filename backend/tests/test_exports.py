import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.audit import append_audit_event
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace
from app.services.exports import save_audit_log_export


def test_save_audit_log_export_writes_json_markdown_and_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260628-audit-export",
        "Audit Export",
        "Trace Lab",
    )
    append_audit_event(
        workspace.case_dir_abs,
        "command.finished",
        {
            "case_id": workspace.case_id,
            "command_id": "CMD-AUDIT-001",
            "command_text": "echo audit|export",
            "exit_code": 0,
            "evidence_id": "EV-20260628-0001",
        },
    )
    before_events = list_audit_events(runtime, workspace.case_id)

    result = save_audit_log_export(runtime, workspace.case_id)

    assert result["case_id"] == workspace.case_id
    assert result["count"] == len(before_events)
    assert result["json_rel_path"].startswith(
        f"cases/{workspace.case_id}/exports/audit/"
    )
    assert result["md_rel_path"].startswith(f"cases/{workspace.case_id}/exports/audit/")
    assert len(result["json_sha256"]) == 64
    assert len(result["md_sha256"]) == 64
    assert result["audit"]["action_type"] == "audit.export.saved"
    assert result["audit"]["audit_id"]

    json_path = Path(result["json_abs_path"])
    md_path = Path(result["md_abs_path"])
    assert json_path.is_file()
    assert md_path.is_file()
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["case_id"] == workspace.case_id
    assert payload["count"] == len(before_events)
    assert len(payload["audit_events"]) == len(before_events)
    assert all(event["action_type"] != "audit.export.saved" for event in payload["audit_events"])
    markdown = md_path.read_text(encoding="utf-8")
    assert markdown.startswith("# TraceUSB Audit Log Export")
    assert "command.finished" in markdown
    assert "echo audit|export" in markdown

    after_events = list_audit_events(runtime, workspace.case_id)
    export_events = [
        event for event in after_events if event["action_type"] == "audit.export.saved"
    ]
    assert len(after_events) == len(before_events) + 1
    assert len(export_events) == 1
    assert export_events[0]["details"]["count"] == len(before_events)
    assert export_events[0]["details"]["json_rel_path"] == result["json_rel_path"]
    assert export_events[0]["details"]["md_rel_path"] == result["md_rel_path"]


def test_audit_log_export_api_returns_artifact_paths_and_no_secret(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "audit-export-secret-value")
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260628-audit-export-api",
        "Audit Export API",
        "Trace Lab",
    )
    client = TestClient(app)

    response = client.post(f"/api/cases/{workspace.case_id}/exports/audit-log")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["count"] >= 1
    assert payload["json_rel_path"].startswith(
        f"cases/{workspace.case_id}/exports/audit/"
    )
    assert payload["md_rel_path"].startswith(f"cases/{workspace.case_id}/exports/audit/")
    assert Path(payload["json_abs_path"]).is_file()
    assert Path(payload["md_abs_path"]).is_file()
    assert payload["audit"]["action_type"] == "audit.export.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert "audit-export-secret-value" not in response.text


def test_audit_log_export_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260628-audit-export-missing/exports/audit-log")

    assert response.status_code == 404
