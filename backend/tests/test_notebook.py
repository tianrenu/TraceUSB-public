from copy import deepcopy

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.audit import append_audit_event
from app.services.ai_context import save_agent_loop_context
from app.services.case_read import list_audit_events, list_tasks, read_graph
from app.services.cases import create_case_workspace
from app.services.notebook import build_case_notebook
from app.services.tasks import create_task


def _seed_notebook_case(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-NOTEBOOK",
        "Notebook Case",
        "Synthetic Lab",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "Review firewall Evidence and confirm downstream owner",
        status="ready",
        priority=80,
        source="manual",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "等待客户补充 NAT 日志",
        status="waiting_customer",
        priority=90,
        blocker_reason="缺少路由器 NAT 导出",
        source="manual",
    )
    saved_context = save_agent_loop_context(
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
                    "command_id": "CMD-NOTEBOOK-0001",
                    "command_text": "echo notebook",
                    "shell_type": "cmd",
                    "reason": "collect notebook baseline",
                    "exit_code": 0,
                    "evidence_id": "EV-NOTEBOOK-0001",
                    "stdout_rel_path": (
                        f"cases/{workspace.case_id}/evidence/commands/"
                        "CMD-NOTEBOOK-0001.stdout.txt"
                    ),
                    "stderr_rel_path": (
                        f"cases/{workspace.case_id}/evidence/commands/"
                        "CMD-NOTEBOOK-0001.stderr.txt"
                    ),
                    "evidence_rel_path": (
                        f"cases/{workspace.case_id}/evidence/commands/"
                        "CMD-NOTEBOOK-0001.evidence.json"
                    ),
                    "output_sha256": "b" * 64,
                },
                {
                    "step_index": 2,
                    "action": "stop",
                    "summary": "Notebook baseline collected.",
                    "next_steps": [
                        "Review EV-NOTEBOOK-0001 and decide whether to run Quick Triage"
                    ],
                },
            ],
            "summary": "Notebook baseline collected.",
            "progress_note": "# AI 阶段推进记录\n\n- EV-NOTEBOOK-0001\n",
            "evidence_ids": ["EV-NOTEBOOK-0001"],
        },
    )
    return runtime, workspace, saved_context


def _stage_by_id(payload, stage_id):
    for stage in payload["operator_checklist"]["stages"]:
        if stage["stage_id"] == stage_id:
            return stage
    raise AssertionError(f"Checklist stage not found: {stage_id}")


def test_build_case_notebook_aggregates_status_ai_context_and_advisory_task_drafts(
    tmp_path,
):
    runtime, workspace, saved_context = _seed_notebook_case(tmp_path)

    payload = build_case_notebook(runtime, workspace.case_id)

    assert payload["case_id"] == workspace.case_id
    assert payload["case"]["case_id"] == workspace.case_id
    assert payload["summary_counts"]["tasks"] == 2
    assert payload["investigation_state"]["has_blockers"] is True
    assert payload["investigation_state"]["has_recent_ai_context"] is True
    assert payload["recent_ai_context"]["context_id"] == saved_context["context_id"]
    assert payload["recent_ai_context"]["rel_path"] == saved_context["rel_path"]
    assert payload["recent_ai_context"]["advisory_fields"] == [
        "ai_reason",
        "summary",
        "next_steps",
    ]
    assert payload["blockers"][0]["message"] == "缺少路由器 NAT 导出"
    assert payload["top_recommended_tasks"][0]["title"] == (
        "Review firewall Evidence and confirm downstream owner"
    )
    guidance = payload["workflow_guidance"]
    assert guidance["schema_version"] == "traceusb.workflow_guidance.v1"
    assert guidance["current_phase"] == "active_investigation"
    assert guidance["advisory"] is True
    assert guidance["confirmed_fact"] is False
    assert guidance["requires_operator_decision"] is True
    assert guidance["blocking_reasons"][0]["message"] == "缺少路由器 NAT 导出"
    assert guidance["required_inputs"][0]["source"] == "blocker"
    action_types = {item["action_type"] for item in guidance["recommended_next_actions"]}
    assert "blocker_recovery" in action_types
    assert "task_execution" in action_types
    assert "ai_context_review" in action_types
    assert all(
        item["advisory"] is True and item["confirmed_fact"] is False
        for item in guidance["recommended_next_actions"]
    )
    assert all(
        item["requires_explicit_operator_action"] is True
        for item in guidance["recommended_next_actions"]
    )
    checklist = payload["operator_checklist"]
    assert checklist["schema_version"] == "traceusb.operator_checklist.v1"
    assert checklist["advisory"] is True
    assert checklist["confirmed_fact"] is False
    assert checklist["requires_operator_decision"] is True
    assert checklist["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }
    assert _stage_by_id(payload, "first_run_readiness")["status"] == "manual_check"
    assert _stage_by_id(payload, "first_run_readiness")["requires_operator_check"] is True
    assert _stage_by_id(payload, "first_run_readiness")["target_section"] == "settings"
    assert _stage_by_id(payload, "first_run_readiness")["target_panel"] == "First-Run Readiness"
    assert _stage_by_id(payload, "case_started")["status"] == "done"
    assert _stage_by_id(payload, "evidence_intake")["status"] == "active"
    assert _stage_by_id(payload, "evidence_intake")["target_section"] == "log-import"
    assert _stage_by_id(payload, "task_and_blocker_control")["status"] == "active"
    assert _stage_by_id(payload, "task_and_blocker_control")["target_section"] == "dashboard"
    assert _stage_by_id(payload, "customer_request_and_blocker_recovery")["status"] == "active"
    assert (
        _stage_by_id(payload, "customer_request_and_blocker_recovery")["target_section"]
        == "investigation-notebook"
    )
    ai_stage = _stage_by_id(payload, "ai_context_and_command_review")
    assert ai_stage["status"] == "done"
    assert ai_stage["target_section"] == "command-center"
    assert saved_context["context_id"] in ai_stage["context_refs"]
    assert all(
        item["advisory"] is True and item["confirmed_fact"] is False
        for item in checklist["stages"]
    )
    assert all(stage["target_label"] for stage in checklist["stages"])
    assert payload["advisory_task_drafts"]
    draft = payload["advisory_task_drafts"][0]
    assert draft["source"] == "ai_context"
    assert draft["source_ref"] == saved_context["context_id"]
    assert draft["advisory"] is True
    assert draft["requires_explicit_create"] is True
    assert draft["create_payload"]["source"] == "ai_recommendation"
    assert draft["create_payload"]["source_ref"] == saved_context["context_id"]
    assert draft["create_payload"]["related_evidence_id"] is None
    assert payload["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }


def test_build_case_notebook_is_read_only(tmp_path):
    runtime, workspace, _ = _seed_notebook_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    audit_before = deepcopy(list_audit_events(runtime, workspace.case_id))

    build_case_notebook(runtime, workspace.case_id)

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_audit_events(runtime, workspace.case_id) == audit_before


def test_build_case_notebook_handles_case_without_ai_context(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-NOTEBOOK-EMPTY",
        "Notebook Empty",
        "Synthetic Lab",
    )

    payload = build_case_notebook(runtime, workspace.case_id)

    assert payload["case_id"] == workspace.case_id
    assert payload["recent_ai_context"] is None
    assert payload["advisory_task_drafts"] == []
    assert payload["investigation_state"]["current_phase"] == "empty"
    guidance = payload["workflow_guidance"]
    assert guidance["current_phase"] == "empty"
    assert guidance["recommended_next_actions"][0]["action_type"] == "evidence_import"
    assert guidance["required_inputs"][0]["source"] == "case_empty"
    assert guidance["advisory"] is True
    assert guidance["confirmed_fact"] is False
    checklist = payload["operator_checklist"]
    assert checklist["schema_version"] == "traceusb.operator_checklist.v1"
    assert _stage_by_id(payload, "first_run_readiness")["status"] == "manual_check"
    assert _stage_by_id(payload, "evidence_intake")["status"] == "active"
    assert _stage_by_id(payload, "analysis_traceability")["status"] == "pending"
    assert _stage_by_id(payload, "investigation_review")["status"] == "pending"
    assert _stage_by_id(payload, "archive_handoff")["status"] == "pending"


def test_build_case_notebook_operator_checklist_tracks_report_and_archive_audits(
    tmp_path,
):
    runtime, workspace, _ = _seed_notebook_case(tmp_path)
    for action_type in (
        "report.request_pack.saved",
        "blocker.recovery.linked",
        "web_log_analysis.committed",
        "report.review.saved",
        "report.final_draft.saved",
        "report.final_draft_docx.saved",
        "case.archive.exported",
    ):
        append_audit_event(
            workspace.case_dir_abs,
            action_type,
            {
                "case_id": workspace.case_id,
                "rel_path": f"cases/{workspace.case_id}/reports/{action_type}.json",
                "sha256": "c" * 64,
            },
        )

    payload = build_case_notebook(runtime, workspace.case_id)

    assert _stage_by_id(payload, "analysis_traceability")["status"] == "done"
    request_stage = _stage_by_id(payload, "customer_request_and_blocker_recovery")
    assert request_stage["status"] == "active"
    assert "report.request_pack.saved" in request_stage["audit_actions"]
    assert "blocker.recovery.linked" in request_stage["audit_actions"]
    assert _stage_by_id(payload, "investigation_review")["status"] == "done"
    assert _stage_by_id(payload, "final_report_draft")["status"] == "done"
    assert _stage_by_id(payload, "archive_handoff")["status"] == "done"


def test_notebook_api_returns_aggregation(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, workspace, saved_context = _seed_notebook_case(tmp_path)
    client = TestClient(app)

    response = client.get(f"/api/cases/{workspace.case_id}/notebook")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["recent_ai_context"]["context_id"] == saved_context["context_id"]
    assert payload["side_effects"]["writes_case_db"] is False
    assert payload["workflow_guidance"]["side_effects"]["writes_case_db"] is False
    assert payload["operator_checklist"]["side_effects"]["writes_case_db"] is False
    assert payload["advisory_task_drafts"][0]["requires_explicit_create"] is True


def test_notebook_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.get("/api/cases/CASE-20260630-NOTEBOOK-MISSING/notebook")

    assert response.status_code == 404
