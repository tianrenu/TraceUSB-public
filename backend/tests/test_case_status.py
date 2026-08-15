from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.audit import append_audit_event
from app.services.case_status import build_case_status
from app.services.cases import create_case_workspace
from app.services import tasks as task_service


def load_demo_case(client: TestClient, case_id: str = "CASE-20260625-status") -> dict:
    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": case_id,
            "case_name": "Case Status Demo",
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200
    return response.json()


def _section(markdown: str, title: str) -> str:
    marker = f"## {title}"
    start = markdown.index(marker) + len(marker)
    next_marker = markdown.find("\n## ", start)
    if next_marker == -1:
        return markdown[start:].strip()
    return markdown[start:next_marker].strip()


def test_case_status_api_returns_dashboard_counts_task_groups_and_progress_note(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    load_demo_case(client)

    response = client.get("/api/cases/CASE-20260625-status/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case"]["case_id"] == "CASE-20260625-status"
    assert payload["summary_counts"]["evidence"] == 13
    assert payload["summary_counts"]["tasks"] == 3
    assert payload["summary_counts"]["graph_nodes"] == 6
    assert payload["summary_counts"]["graph_edges"] == 5
    assert payload["summary_counts"]["blockers"] >= 1
    groups = {group["status"]: group for group in payload["task_groups"]}
    assert groups["waiting_customer"]["count"] == 1
    assert groups["ready"]["count"] == 1
    assert groups["completed"]["count"] == 1
    assert payload["top_recommended_tasks"][0]["status"] == "ready"
    assert "EV-20260625-" in payload["progress_note_markdown"]
    assert "下一步建议" in payload["progress_note_markdown"]


def test_case_status_progress_note_facts_only_use_evidence_backed_lines(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    load_demo_case(client, "CASE-20260625-facts")

    payload = client.get("/api/cases/CASE-20260625-facts/status").json()
    facts_section = _section(payload["progress_note_markdown"], "已证实事实")
    fact_lines = [line for line in facts_section.splitlines() if line.startswith("- ")]

    assert fact_lines
    assert all("EV-" in line for line in fact_lines if line != "- 暂无")
    assert "待验证 Task" not in facts_section


def test_case_status_empty_case_returns_zero_counts_and_stable_note(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260625-empty",
        name="Empty",
        customer_name="Synthetic Lab",
    )

    payload = build_case_status(runtime, workspace.case_id)

    assert payload["summary_counts"]["evidence"] == 0
    assert payload["summary_counts"]["tasks"] == 0
    assert payload["summary_counts"]["commands"] == 0
    assert payload["top_recommended_tasks"] == []
    assert "Case CASE-20260625-empty 当前有 0 条 Evidence" in payload["progress_note_markdown"]


def test_case_status_api_does_not_expose_minimax_key(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    load_demo_case(client, "CASE-20260625-nokey")

    response = client.get("/api/cases/CASE-20260625-nokey/status")

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text


def test_case_status_suppresses_stale_task_blocked_audit_after_resume(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260626-stale-blocker",
        name="Stale Blocker",
        customer_name="Synthetic Lab",
    )
    task = task_service.create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "等待客户补充 NAT 日志",
        status="waiting_customer",
        blocker_reason="缺少 NAT 日志",
    )
    append_audit_event(
        workspace.case_dir_abs,
        "task.blocked",
        {
            "case_id": workspace.case_id,
            "task_id": task["task_id"],
            "message": "历史 blocker 1",
        },
    )
    append_audit_event(
        workspace.case_dir_abs,
        "task.blocked",
        {
            "case_id": workspace.case_id,
            "task_id": task["task_id"],
            "message": "历史 blocker 2",
        },
    )

    task_service.transition_task(
        workspace.case_dir_abs,
        workspace.case_id,
        task["task_id"],
        to_status="ready",
        note="客户已补充资料",
    )

    payload = build_case_status(runtime, workspace.case_id)

    assert payload["summary_counts"]["blockers"] == 0
    assert payload["blockers"] == []
    assert payload["summary_counts"]["audit_events"] >= 4


def test_case_status_keeps_unknown_task_audit_blocker(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260626-unknown-blocker",
        name="Unknown Blocker",
        customer_name="Synthetic Lab",
    )
    append_audit_event(
        workspace.case_dir_abs,
        "nat_trace.blocked",
        {
            "case_id": workspace.case_id,
            "task_id": "TASK-UNKNOWN",
            "message": "无法确认 NAT 归属",
            "evidence_refs": ["EV-UNKNOWN"],
        },
    )
    append_audit_event(
        workspace.case_dir_abs,
        "log_import.blocked",
        {
            "case_id": workspace.case_id,
            "message": "缺少路由器日志",
        },
    )

    payload = build_case_status(runtime, workspace.case_id)

    assert payload["summary_counts"]["blockers"] == 2
    blocker_types = [blocker["type"] for blocker in payload["blockers"]]
    assert blocker_types == ["audit_blocker", "audit_blocker"]
    assert {blocker["task_id"] for blocker in payload["blockers"]} == {
        "TASK-UNKNOWN",
        "",
    }
