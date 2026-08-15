from copy import deepcopy
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.case_read import list_audit_events, list_commands, list_tasks, read_graph
from app.services.cases import create_case_workspace
from app.services.request_pack import (
    build_customer_request_pack,
    save_customer_request_pack_artifact,
)
from app.services.tasks import create_task


def _seed_request_pack_case(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-REQUEST",
        "Request Pack Case",
        "Synthetic Lab",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "补充或确认 NAT Trace 所需证据",
        status="waiting_customer",
        priority=90,
        blocker_reason=(
            "NAT Trace 得到多个 downstream host candidates，需要客户补充 DHCP、"
            "路由器会话明细或候选主机取证结果。"
        ),
        source="nat_trace",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "等待客户授权执行 Windows Quick Triage",
        status="waiting_authorization",
        priority=70,
        blocker_reason="需要客户授权在 WIN-FIN-023 上执行 Windows Quick Triage。",
        source="manual",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "Review firewall Evidence and continue investigation",
        status="ready",
        priority=50,
        source="manual",
    )
    return runtime, workspace


def test_build_customer_request_pack_extracts_advisory_items_from_blockers(tmp_path):
    runtime, workspace = _seed_request_pack_case(tmp_path)

    payload = build_customer_request_pack(runtime, workspace.case_id)

    assert payload["schema_version"] == "traceusb.customer_request_pack.v1"
    assert payload["case_id"] == workspace.case_id
    assert payload["summary_counts"]["tasks"] == 3
    assert len(payload["items"]) == 2
    assert [item["item_id"] for item in payload["items"]] == ["REQ-001", "REQ-002"]
    assert payload["items"][0]["category"] == "nat_trace"
    assert "请" in payload["items"][0]["question"]
    assert payload["items"][0]["source_ref"].startswith("TASK-")
    assert payload["items"][0]["advisory"] is True
    assert payload["items"][0]["confirmed_fact"] is False
    assert payload["items"][1]["category"] == "authorization"
    assert all(item["source_ref"] for item in payload["items"])
    assert payload["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
        "writes_graph": False,
        "writes_tasks": False,
        "creates_confirmed_fact": False,
    }


def test_build_customer_request_pack_handles_case_without_blockers(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-REQUEST-EMPTY",
        "Request Empty",
        "Synthetic Lab",
    )

    payload = build_customer_request_pack(runtime, workspace.case_id)

    assert payload["items"] == []
    assert payload["warnings"] == ["当前没有需要客户补充的 blocker。"]


def test_save_customer_request_pack_writes_markdown_json_audit_and_no_graph_task_side_effect(
    tmp_path,
):
    runtime, workspace = _seed_request_pack_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    commands_before = deepcopy(list_commands(runtime, workspace.case_id))

    result = save_customer_request_pack_artifact(runtime, workspace.case_id)

    assert result["case_id"] == workspace.case_id
    assert result["markdown"].startswith("# 客户询问清单 / Customer Request Pack")
    assert result["pack"]["items"]
    assert result["md_rel_path"].startswith(
        f"cases/{workspace.case_id}/reports/request-packs/"
    )
    assert result["json_rel_path"].startswith(
        f"cases/{workspace.case_id}/reports/request-packs/"
    )
    assert Path(result["md_abs_path"]).read_text(encoding="utf-8") == result["markdown"]
    assert Path(result["json_abs_path"]).is_file()
    assert len(result["md_sha256"]) == 64
    assert len(result["json_sha256"]) == 64
    assert result["audit"]["action_type"] == "report.request_pack.saved"

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    audits = list_audit_events(runtime, workspace.case_id)
    saved = [event for event in audits if event["action_type"] == "report.request_pack.saved"]
    assert len(saved) == 1
    assert saved[0]["details"]["md_rel_path"] == result["md_rel_path"]
    assert saved[0]["details"]["json_rel_path"] == result["json_rel_path"]


def test_customer_request_pack_does_not_expose_minimax_secret(tmp_path, monkeypatch):
    secret = "request-pack-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime, workspace = _seed_request_pack_case(tmp_path)

    result = save_customer_request_pack_artifact(runtime, workspace.case_id)

    combined = (
        result["markdown"]
        + Path(result["json_abs_path"]).read_text(encoding="utf-8")
        + str(result)
    )
    assert "MiniMax_API_KEY" not in combined
    assert secret not in combined


def test_customer_request_pack_redacts_secret_in_blocker_content(tmp_path, monkeypatch):
    secret = "request-pack-blocker-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-REQUEST-SECRET",
        "Request Secret",
        "Synthetic Lab",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        f"Collect logs for MiniMax_API_KEY={secret}",
        status="waiting_customer",
        blocker_reason=f"Customer pasted {secret} into the blocker.",
        source="manual",
    )

    result = save_customer_request_pack_artifact(runtime, workspace.case_id)

    combined = (
        result["markdown"]
        + Path(result["json_abs_path"]).read_text(encoding="utf-8")
        + str(result)
    )
    assert "MiniMax_API_KEY" not in combined
    assert secret not in combined
    assert "[secret]" in combined


def test_request_pack_api_returns_artifacts_and_does_not_expose_secret(
    tmp_path,
    monkeypatch,
):
    secret = "request-pack-api-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _, workspace = _seed_request_pack_case(tmp_path)
    client = TestClient(app)

    response = client.post(f"/api/cases/{workspace.case_id}/reports/request-pack")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["pack"]["items"]
    assert payload["pack"]["items"][0]["advisory"] is True
    assert payload["pack"]["items"][0]["confirmed_fact"] is False
    assert payload["md_rel_path"].startswith(
        f"cases/{workspace.case_id}/reports/request-packs/"
    )
    assert payload["json_rel_path"].startswith(
        f"cases/{workspace.case_id}/reports/request-packs/"
    )
    assert payload["audit"]["action_type"] == "report.request_pack.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert secret not in response.text


def test_request_pack_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post(
        "/api/cases/CASE-20260630-REQUEST-MISSING/reports/request-pack"
    )

    assert response.status_code == 404
