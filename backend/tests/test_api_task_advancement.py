from fastapi.testclient import TestClient

from app.main import app


def _load_case(client: TestClient, case_id: str = "CASE-20260626-api-task") -> None:
    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": case_id,
            "case_name": "Task API",
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200


def test_task_create_transition_and_metadata_update_api(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    case_id = "CASE-20260626-api-task"
    _load_case(client, case_id)

    created = client.post(
        f"/api/cases/{case_id}/tasks",
        json={
            "title": "人工确认客户是否可导出 NAT 日志",
            "priority": 80,
            "related_evidence_id": "EV-20260626-0001",
        },
    )
    assert created.status_code == 200
    task = created.json()["task"]
    assert task["task_id"].startswith("TASK-")
    assert task["status"] == "ready"
    assert task["source"] == "manual"

    blocked = client.post(
        f"/api/cases/{case_id}/tasks/{task['task_id']}/transition",
        json={
            "to_status": "waiting_customer",
            "blocker_reason": "需要客户补充 NAT 日志导出方式",
        },
    )
    assert blocked.status_code == 200
    assert blocked.json()["task"]["status"] == "waiting_customer"

    updated = client.patch(
        f"/api/cases/{case_id}/tasks/{task['task_id']}/metadata",
        json={"priority": 90, "blocker_reason": "需要客户补充路由器管理地址"},
    )
    assert updated.status_code == 200
    assert updated.json()["task"]["priority"] == 90
    assert updated.json()["task"]["blocker_reason"] == "需要客户补充路由器管理地址"

    resumed = client.post(
        f"/api/cases/{case_id}/tasks/{task['task_id']}/transition",
        json={
            "to_status": "ready",
            "note": "客户已补充",
            "new_evidence_id": "EV-20260626-0004",
        },
    )
    assert resumed.status_code == 200
    assert resumed.json()["task"]["status"] == "ready"
    assert resumed.json()["task"]["blocker_reason"] == ""


def test_task_api_rejects_invalid_transition_with_allowed_status(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    case_id = "CASE-20260626-api-invalid"
    _load_case(client, case_id)
    created = client.post(
        f"/api/cases/{case_id}/tasks",
        json={"title": "已完成任务", "status": "completed"},
    )
    assert created.status_code == 200
    task_id = created.json()["task"]["task_id"]

    response = client.post(
        f"/api/cases/{case_id}/tasks/{task_id}/transition",
        json={"to_status": "ready"},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "invalid_task_transition"
    assert response.json()["detail"]["allowed_to_status"] == []


def test_task_api_rejects_task_id_and_ai_evidence_at_creation(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    case_id = "CASE-20260626-api-ai"
    _load_case(client, case_id)

    task_id_response = client.post(
        f"/api/cases/{case_id}/tasks",
        json={"task_id": "TASK-CLIENT-SUPPLIED", "title": "bad request"},
    )
    assert task_id_response.status_code == 422

    ai_response = client.post(
        f"/api/cases/{case_id}/tasks",
        json={
            "title": "执行 Windows Quick Triage",
            "source": "ai_recommendation",
            "source_ref": f"cases/{case_id}/ai/recommendations/a.md",
            "related_evidence_id": "EV-20260626-0001",
        },
    )
    assert ai_response.status_code == 400
    assert "AI recommendation" in ai_response.text


def test_task_api_missing_case_and_task_return_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    missing_case_response = client.post(
        "/api/cases/CASE-20260626-missing/tasks",
        json={"title": "missing case"},
    )
    assert missing_case_response.status_code == 404

    case_id = "CASE-20260626-api-missing-task"
    _load_case(client, case_id)
    missing_task_response = client.post(
        f"/api/cases/{case_id}/tasks/TASK-NOT-FOUND/transition",
        json={"to_status": "ready"},
    )
    assert missing_task_response.status_code == 404
