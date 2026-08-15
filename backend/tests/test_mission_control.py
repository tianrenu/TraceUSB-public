from __future__ import annotations

from app.core.paths import RuntimePaths
from app.main import app
from app.services.audit import append_audit_event
from app.services.case_bootstrap import complete_case_bootstrap
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence
from app.services.mission_control import build_case_mission
from fastapi.testclient import TestClient


def _case(tmp_path, case_id: str = "CASE-20260801-MISSION"):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(runtime, case_id, "Mission", "Synthetic Lab")
    return runtime, workspace


def test_mission_empty_case_is_read_only_and_advisory(tmp_path):
    runtime, workspace = _case(tmp_path)

    payload = build_case_mission(runtime, workspace.case_id)

    assert payload["schema_version"] == "traceusb.mission_control.v1"
    assert payload["phase"] == "intake"
    assert payload["status"] == "idle"
    assert payload["objective"] == ""
    assert payload["authority"]["bootstrap"] == "pending"
    assert payload["warnings"] == ["mission.bootstrap_pending"]
    assert payload["run_summary"]["latest_run_ref"] is None
    assert payload["next_actions"][0]["action_type"] == "evidence_import"
    assert payload["advisory"] is True
    assert payload["confirmed_fact"] is False
    assert payload["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }


def test_mission_completed_delivery_projection_uses_existing_authority(tmp_path):
    runtime, workspace = _case(tmp_path, "CASE-20260801-MISSION-DELIVERY")
    source = tmp_path / "bulletin.txt"
    source.write_text("IOC 192.0.2.10 observed", encoding="utf-8")
    evidence = import_file_as_evidence(
        runtime,
        workspace.case_id,
        source,
        "bulletin",
        sequence=1,
    )
    complete_case_bootstrap(
        runtime,
        workspace.case_id,
        operator_label="test-operator",
        authorization_basis="synthetic lab authorization",
        authorized_target_scope="192.0.2.0/24",
        investigation_objective="确认 synthetic IOC 的证据范围并形成报告",
        authorization_confirmed=True,
    )
    append_audit_event(
        workspace.case_dir_abs,
        "report.review.saved",
        {"case_id": workspace.case_id, "evidence_ids": [evidence.evidence_id]},
    )
    append_audit_event(
        workspace.case_dir_abs,
        "report.final_draft.saved",
        {"case_id": workspace.case_id, "evidence_ids": [evidence.evidence_id]},
    )

    payload = build_case_mission(runtime, workspace.case_id)

    assert payload["objective"].startswith("确认 synthetic IOC")
    assert payload["objective_source"] == "case_bootstrap"
    assert payload["phase"] == "delivery"
    assert payload["status"] == "completed"
    assert payload["coverage"]["evidence_count"] == 1
    assert payload["coverage"]["review_saved"] is True
    assert payload["coverage"]["final_report_saved"] is True
    assert payload["authority"]["bootstrap"] == "pass"
    assert payload["confirmed_fact"] is False


def test_mission_claim_authority_failure_does_not_fallback_to_graph(
    tmp_path,
    monkeypatch,
):
    runtime, workspace = _case(tmp_path, "CASE-20260801-MISSION-CLAIM-DEGRADED")

    monkeypatch.setattr(
        "app.services.mission_control.read_graph",
        lambda _runtime, _case_id: {
            "nodes": [
                {
                    "id": "NODE-stale-confirmed",
                    "properties": {"claim_id": "CL-stale", "confirmed_fact": True},
                }
            ],
            "edges": [],
        },
    )

    def unavailable_claim_authority(*_args, **_kwargs):
        raise RuntimeError("synthetic claim store outage")

    monkeypatch.setattr(
        "app.services.investigation_claims.verified_claim_projections_for_case",
        unavailable_claim_authority,
    )

    payload = build_case_mission(runtime, workspace.case_id)

    assert payload["coverage"]["graph_node_count"] == 1
    assert payload["coverage"]["verified_claim_count"] == 0
    assert "mission.claim_projection_unavailable" in payload["warnings"]


def test_mission_bootstrap_without_evidence_stays_in_intake(tmp_path):
    runtime, workspace = _case(tmp_path, "CASE-20260801-MISSION-BOOTSTRAP")
    complete_case_bootstrap(
        runtime,
        workspace.case_id,
        operator_label="test-operator",
        authorization_basis="synthetic lab authorization",
        authorized_target_scope="192.0.2.0/24",
        investigation_objective="等待导入 Evidence",
        authorization_confirmed=True,
    )

    payload = build_case_mission(runtime, workspace.case_id)

    assert payload["phase"] == "intake"
    assert payload["phase_basis"] == ["no_current_case_evidence"]
    assert payload["status"] == "idle"
    assert payload["objective"] == "等待导入 Evidence"


def test_mission_run_history_outcome_unknown_is_a_blocker_not_a_fact(
    tmp_path,
    monkeypatch,
):
    runtime, workspace = _case(tmp_path, "CASE-20260801-MISSION-RUN")

    class FakeRunService:
        def list_runs(self, runtime_arg, *, case_id, limit):
            assert runtime_arg == runtime
            assert case_id == workspace.case_id
            assert limit == 20
            return {
                "total": 2,
                "returned": 2,
                "history_integrity_status": "pass",
                "invalid_count": 0,
                "runs": [
                    {
                        "run_id": "AGRUN-" + "a" * 32,
                        "status": "interrupted",
                        "terminal": True,
                        "updated_at": "2026-08-01T10:00:00+00:00",
                    },
                    {
                        "run_id": "AGRUN-" + "b" * 32,
                        "status": "completed",
                        "terminal": True,
                        "updated_at": "2026-08-01T09:00:00+00:00",
                    },
                ],
            }

    monkeypatch.setattr(
        "app.application.agent_runs.get_agent_run_application_service",
        lambda: FakeRunService(),
    )

    payload = build_case_mission(runtime, workspace.case_id)

    assert payload["status"] == "blocked"
    assert payload["run_summary"]["outcome_unknown_count"] == 1
    assert payload["run_summary"]["latest_run_ref"] == {
        "run_id": "AGRUN-" + "a" * 32,
        "status": "interrupted",
        "updated_at": "2026-08-01T10:00:00+00:00",
        "poll_url": "/api/agent/runs/AGRUN-" + "a" * 32,
        "authority": "runtime_run_endpoint",
    }
    assert "terminal" not in payload["run_summary"]["latest_run_ref"]
    assert payload["blockers"][0]["type"] == "runtime_run_outcome_unknown"
    assert payload["blockers"][0]["confirmed_fact"] is False


def test_mission_endpoint_returns_case_bound_projection(tmp_path, monkeypatch):
    runtime, workspace = _case(tmp_path, "CASE-20260801-MISSION-API")
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))

    response = TestClient(app).get(f"/api/cases/{workspace.case_id}/mission")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["schema_version"] == "traceusb.mission_control.v1"
    assert payload["side_effects"]["calls_llm"] is False
