import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.blocker_recovery import (
    BlockerRecoveryValidationError,
    link_reply_evidence_to_blocker,
)
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.cases import create_case_workspace
from app.services.log_import import import_pasted_text
from app.services.request_pack import save_customer_request_pack_artifact
from app.services.tasks import create_task, transition_task


def _seed_blocker_recovery_case(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260701-REPLY",
        "Reply Recovery Case",
        "Synthetic Lab",
    )
    task = create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "恢复 NAT Trace blocker",
        status="waiting_customer",
        priority=90,
        blocker_reason="NAT Trace 缺少客户补充 router NAT 日志。",
        source="nat_trace",
    )
    reply = import_pasted_text(
        runtime,
        workspace.case_id,
        "客户回复：已提供 2026-06-24 02:00-03:00 router NAT 导出方式和日志附件说明。",
        "customer_supplement",
        filename="customer-reply.txt",
    )
    pack = save_customer_request_pack_artifact(runtime, workspace.case_id)
    item = pack["pack"]["items"][0]
    return runtime, workspace, task, reply, pack, item


def test_link_reply_evidence_to_waiting_task_writes_artifact_audit_and_resume_hint(
    tmp_path,
):
    runtime, workspace, task, reply, pack, item = _seed_blocker_recovery_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    commands_before = deepcopy(list_commands(runtime, workspace.case_id))
    evidence_before = deepcopy(list_evidence(runtime, workspace.case_id))

    result = link_reply_evidence_to_blocker(
        runtime=runtime,
        case_id=workspace.case_id,
        evidence_id=reply.evidence_id,
        task_id=task["task_id"],
        request_pack_rel_path=pack["json_rel_path"],
        request_item_id=item["item_id"],
        request_item_source_ref=item["source_ref"],
        operator_note="客户已补充 NAT 导出方式。",
    )

    assert result["case_id"] == workspace.case_id
    assert result["rel_path"].startswith(
        f"cases/{workspace.case_id}/recovery/blocker-links/"
    )
    assert Path(result["abs_path"]).is_file()
    assert len(result["sha256"]) == 64
    assert result["audit"]["action_type"] == "blocker.recovery.linked"
    link = result["link"]
    assert link["schema_version"] == "traceusb.blocker_recovery_link.v1"
    assert link["reply_evidence"]["evidence_id"] == reply.evidence_id
    assert link["reply_evidence"]["source_type"] == "customer_supplement"
    assert link["target"]["task_id"] == task["task_id"]
    assert link["target"]["task_status"] == "waiting_customer"
    assert link["target"]["request_item_id"] == item["item_id"]
    assert link["advisory"] is True
    assert link["confirmed_fact"] is False
    assert link["resume_hint"]["can_resume"] is True
    assert link["resume_hint"]["recommended_payload"] == {
        "to_status": "ready",
        "new_evidence_id": reply.evidence_id,
        "note": "客户回复 Evidence 已关联，恢复 blocker Task。",
    }
    assert link["side_effects"]["auto_resumes_task"] is False

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    assert list_evidence(runtime, workspace.case_id) == evidence_before
    audits = list_audit_events(runtime, workspace.case_id)
    linked = [event for event in audits if event["action_type"] == "blocker.recovery.linked"]
    assert len(linked) == 1
    assert linked[0]["details"]["artifact_rel_path"] == result["rel_path"]


def test_link_then_explicit_transition_clears_blocker(tmp_path):
    runtime, workspace, task, reply, pack, item = _seed_blocker_recovery_case(tmp_path)

    link_reply_evidence_to_blocker(
        runtime=runtime,
        case_id=workspace.case_id,
        evidence_id=reply.evidence_id,
        task_id=task["task_id"],
        request_pack_rel_path=pack["json_rel_path"],
        request_item_id=item["item_id"],
    )
    still_blocked = [
        current for current in list_tasks(runtime, workspace.case_id)
        if current["task_id"] == task["task_id"]
    ][0]
    assert still_blocked["status"] == "waiting_customer"

    resumed = transition_task(
        case_dir=workspace.case_dir_abs,
        case_id=workspace.case_id,
        task_id=task["task_id"],
        to_status="ready",
        note="客户已补充资料",
        new_evidence_id=reply.evidence_id,
    )

    assert resumed["task"]["status"] == "ready"
    assert resumed["task"]["blocker_reason"] == ""
    assert resumed["task"]["related_evidence_id"] == reply.evidence_id


def test_link_rejects_mismatched_request_pack_item(tmp_path):
    runtime, workspace, task, reply, pack, _ = _seed_blocker_recovery_case(tmp_path)

    with pytest.raises(BlockerRecoveryValidationError, match="Request item not found"):
        link_reply_evidence_to_blocker(
            runtime=runtime,
            case_id=workspace.case_id,
            evidence_id=reply.evidence_id,
            task_id=task["task_id"],
            request_pack_rel_path=pack["json_rel_path"],
            request_item_id="REQ-999",
        )


def test_link_rejects_request_pack_path_traversal(tmp_path):
    runtime, workspace, task, reply, _, _ = _seed_blocker_recovery_case(tmp_path)

    with pytest.raises(BlockerRecoveryValidationError, match="case-local"):
        link_reply_evidence_to_blocker(
            runtime=runtime,
            case_id=workspace.case_id,
            evidence_id=reply.evidence_id,
            task_id=task["task_id"],
            request_pack_rel_path=f"cases/{workspace.case_id}/../outside.json",
            request_item_id="REQ-001",
        )


def test_link_does_not_expose_minimax_secret(tmp_path, monkeypatch):
    secret = "blocker-recovery-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime, workspace, task, reply, pack, item = _seed_blocker_recovery_case(tmp_path)

    result = link_reply_evidence_to_blocker(
        runtime=runtime,
        case_id=workspace.case_id,
        evidence_id=reply.evidence_id,
        task_id=task["task_id"],
        request_pack_rel_path=pack["json_rel_path"],
        request_item_id=item["item_id"],
    )

    combined = json.dumps(result, ensure_ascii=False) + Path(result["abs_path"]).read_text(
        encoding="utf-8"
    )
    assert "MiniMax_API_KEY" not in combined
    assert secret not in combined


def test_blocker_recovery_link_api_returns_artifact_and_resume_hint(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, task, reply, pack, item = _seed_blocker_recovery_case(tmp_path)
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{workspace.case_id}/blocker-recovery/link",
        json={
            "evidence_id": reply.evidence_id,
            "task_id": task["task_id"],
            "request_pack_rel_path": pack["json_rel_path"],
            "request_item_id": item["item_id"],
            "request_item_source_ref": item["source_ref"],
            "operator_note": "客户已补充资料。",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["link"]["reply_evidence"]["evidence_id"] == reply.evidence_id
    assert payload["link"]["target"]["task_id"] == task["task_id"]
    assert payload["link"]["resume_hint"]["can_resume"] is True
    assert payload["link"]["side_effects"]["auto_resumes_task"] is False
    assert payload["audit"]["action_type"] == "blocker.recovery.linked"


def test_blocker_recovery_link_api_missing_evidence_returns_404(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, task, _, _, _ = _seed_blocker_recovery_case(tmp_path)
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{workspace.case_id}/blocker-recovery/link",
        json={"evidence_id": "EV-20260701-9999", "task_id": task["task_id"]},
    )

    assert response.status_code == 404


def test_blocker_recovery_link_api_invalid_request_pack_item_returns_400(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, task, reply, pack, _ = _seed_blocker_recovery_case(tmp_path)
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{workspace.case_id}/blocker-recovery/link",
        json={
            "evidence_id": reply.evidence_id,
            "task_id": task["task_id"],
            "request_pack_rel_path": pack["json_rel_path"],
            "request_item_id": "REQ-999",
        },
    )

    assert response.status_code == 400
