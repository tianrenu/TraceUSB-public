from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.case_dossier import build_case_dossier
from app.services.cases import create_case_workspace


def _case(tmp_path: Path, case_id: str = "CASE-20260803-DOSSIER"):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    workspace = create_case_workspace(runtime, case_id, "Dossier", "Synthetic Lab")
    return runtime, workspace


def test_dossier_empty_case_is_deterministic_bounded_and_read_only(tmp_path: Path):
    runtime, workspace = _case(tmp_path)
    db_bytes_before = (workspace.case_dir_abs / "case.db").read_bytes()

    first = build_case_dossier(runtime, workspace.case_id)
    second = build_case_dossier(runtime, workspace.case_id)

    # ``observed_at`` is deliberately per-read; all authority-bearing content
    # remains deterministic and bounded.
    first_without_observed = {**first, "observed_at": ""}
    second_without_observed = {**second, "observed_at": ""}
    assert first_without_observed == second_without_observed
    assert first["schema_version"] == "traceusb.case_dossier.v1"
    assert first["summary"]["confirmed_count"] == 0
    assert first["summary"]["advisory_count"] == 0
    assert first["summary"]["hypothesis_count"] == 0
    assert first["summary"]["blocker_count"] == 0
    assert first["latest_run"]["state"] == "none"
    assert first["latest_handoff"]["continuation_status"] == "unavailable"
    assert first["latest_handoff"]["reason_codes"] == ["no_handoff"]
    assert first["report_review"]["review_saved"] is False
    assert first["advisory"] is True
    assert first["confirmed_fact"] is False
    assert first["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }
    assert (workspace.case_dir_abs / "case.db").read_bytes() == db_bytes_before


def test_dossier_aggregates_reports_handoff_and_never_exposes_absolute_paths(
    tmp_path: Path,
    monkeypatch,
):
    runtime, workspace = _case(tmp_path, "CASE-20260803-DOSSIER-AGG")
    absolute = str((tmp_path / "secret" / "customer.log").resolve())
    monkeypatch.setattr(
        "app.services.case_dossier.list_investigation_handoffs",
        lambda *_args, **_kwargs: {
            "case_id": workspace.case_id,
            "handoffs": [
                {
                    "handoff_id": "IHO-20260803-001",
                    "case_id": workspace.case_id,
                    "created_at": "2026-08-03T10:00:00+00:00",
                    "status": "ready",
                    "handoff_dir_abs_path": absolute,
                    "zip_abs_path": absolute,
                    "warnings": [],
                    "continuation_readiness": {
                        "status": "review_required",
                        "reason_codes": ["advisory_findings_present"],
                        "claim_refs": ["CL-1"],
                        "evidence_refs": ["EVD-1"],
                        "task_refs": ["TASK-1"],
                        "audit_refs": ["AUD-1"],
                        "next_actions": ["review_advisory_findings"],
                        "advisory": True,
                        "confirmed_fact": False,
                    },
                    "audit": {"audit_id": "AUD-1"},
                }
            ],
        },
    )
    monkeypatch.setattr(
        "app.services.case_dossier.list_audit_events",
        lambda *_args, **_kwargs: [
            {
                "audit_id": "AUD-REVIEW",
                "case_id": workspace.case_id,
                "action_type": "report.review.saved",
                "details": {},
                "created_at": "2026-08-03T10:01:00+00:00",
            },
            {
                "audit_id": "AUD-REPORT",
                "case_id": workspace.case_id,
                "action_type": "report.final_draft.saved",
                "details": {"variant": "brief", "report_id": "RPT-1"},
                "created_at": "2026-08-03T10:02:00+00:00",
            },
        ],
    )
    monkeypatch.setattr(
        "app.services.case_dossier.build_case_findings",
        lambda *_args, **_kwargs: {
            "summary": {"confirmed_count": 1, "advisory_count": 2},
            "findings": [
                {
                    "claim_id": "CL-1",
                    "finding_id": "CL-1",
                    "evidence_refs": ["EVD-1"],
                    "confirmed_fact": True,
                    "advisory": False,
                    "finding": {"finding_category": "independent_security_finding"},
                },
                {
                    "claim_id": "CL-2",
                    "finding_id": "CL-2",
                    "evidence_refs": ["EVD-2"],
                    "confirmed_fact": False,
                    "advisory": True,
                    "finding": None,
                },
            ],
            "warnings": [],
        },
    )

    payload = build_case_dossier(runtime, workspace.case_id)

    assert payload["summary"]["confirmed_count"] == 1
    assert payload["summary"]["advisory_count"] == 2
    assert payload["summary"]["hypothesis_count"] == 1
    assert payload["summary"]["refs"]["confirmed_claim_ids"] == ["CL-1"]
    assert payload["summary"]["refs"]["hypothesis_claim_ids"] == ["CL-2"]
    assert payload["latest_handoff"]["artifact_status"] == "ready"
    assert payload["latest_handoff"]["continuation_status"] == "review_required"
    assert payload["latest_handoff"]["claim_refs"] == ["CL-1"]
    assert payload["report_review"]["review_saved"] is True
    assert payload["report_review"]["final_draft_variants"] == ["brief"]
    serialized = json.dumps(payload, ensure_ascii=False)
    assert absolute not in serialized
    assert "customer.log" not in serialized


def test_dossier_latest_run_preserves_cancel_boundary_states(tmp_path: Path, monkeypatch):
    runtime, workspace = _case(tmp_path, "CASE-20260803-DOSSIER-RUN")

    class FakeRunService:
        def __init__(self, item):
            self.item = item

        def list_runs(self, runtime_arg, *, case_id, limit):
            assert runtime_arg == runtime
            assert case_id == workspace.case_id
            assert limit == 20
            return {
                "runs": [self.item],
                "total": 1,
                "returned": 1,
                "history_integrity_status": "pass",
                "invalid_count": 0,
            }

    for item, expected in [
        (
            {
                "run_id": "AGRUN-unknown",
                "status": "interrupted",
                "terminal": True,
                "result_status": "outcome_unknown",
                "updated_at": "2026-08-03T10:00:00+00:00",
            },
            "outcome_unknown",
        ),
        (
            {
                "run_id": "AGRUN-cancelled",
                "status": "cancelled",
                "terminal": True,
                "result_status": "available",
                "cancellation": {"phase": "cancelled"},
                "updated_at": "2026-08-03T10:01:00+00:00",
            },
            "cancelled",
        ),
        (
            {
                "run_id": "AGRUN-race",
                "status": "completed",
                "terminal": True,
                "result_status": "available",
                "cancellation": {"phase": "completed_race"},
                "updated_at": "2026-08-03T10:02:00+00:00",
            },
            "completed_race",
        ),
    ]:
        monkeypatch.setattr(
            "app.application.agent_runs.get_agent_run_application_service",
            lambda item=item: FakeRunService(item),
        )
        payload = build_case_dossier(runtime, workspace.case_id)
        assert payload["latest_run"]["state"] == expected
        assert payload["latest_run"]["advisory"] is True
        assert payload["latest_run"]["confirmed_fact"] is False


def test_dossier_latest_invalid_run_result_fails_closed(tmp_path: Path, monkeypatch):
    runtime, workspace = _case(tmp_path, "CASE-20260803-DOSSIER-RUN-INVALID")

    class FakeRunService:
        def list_runs(self, runtime_arg, *, case_id, limit):
            assert runtime_arg == runtime
            assert case_id == workspace.case_id
            assert limit == 20
            return {
                "runs": [
                    {
                        "run_id": "AGRUN-invalid",
                        "status": "completed",
                        "terminal": True,
                        "result_status": "invalid",
                        "updated_at": "2026-08-03T10:03:00+00:00",
                    }
                ],
                "total": 1,
                "returned": 1,
                "history_integrity_status": "degraded",
                "invalid_count": 1,
            }

    monkeypatch.setattr(
        "app.application.agent_runs.get_agent_run_application_service",
        lambda: FakeRunService(),
    )

    payload = build_case_dossier(runtime, workspace.case_id)

    assert payload["latest_run"]["status"] == "completed"
    assert payload["latest_run"]["state"] == "authority_degraded"
    assert payload["latest_run"]["result_status"] == "invalid"
    assert "dossier.run_history_degraded" in payload["warnings"]
    assert "dossier.latest_run_authority_degraded" in payload["warnings"]
    assert payload["confirmed_fact"] is False


def test_dossier_api_is_current_case_bound_and_read_only(tmp_path: Path, monkeypatch):
    runtime, workspace = _case(tmp_path, "CASE-20260803-DOSSIER-API")
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))

    response = TestClient(app).get(f"/api/cases/{workspace.case_id}/dossier")
    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["schema_version"] == "traceusb.case_dossier.v2"
    assert payload["legacy_schema_version"] == "traceusb.case_dossier.v1"
    assert payload["delivery_readiness"]["schema_version"] == (
        "traceusb.case_dossier.delivery_readiness.v2"
    )
    assert payload["delivery_readiness"]["status"] == "unavailable"
    assert payload["delivery_readiness"]["advisory"] is True
    assert payload["delivery_readiness"]["confirmed_fact"] is False
    assert payload["side_effects"]["calls_llm"] is False
    assert payload["side_effects"]["executes_commands"] is False

    legacy = TestClient(app).get(f"/api/cases/{workspace.case_id}/dossier/v1")
    assert legacy.status_code == 200
    assert legacy.json()["schema_version"] == "traceusb.case_dossier.v1"

    missing = TestClient(app).get("/api/cases/CASE-20260803-DOSSIER-MISSING/dossier")
    assert missing.status_code == 404


def test_dossier_degrades_authority_sources_without_fabricating_facts(
    tmp_path: Path,
    monkeypatch,
):
    runtime, workspace = _case(tmp_path, "CASE-20260803-DOSSIER-DEGRADED")
    monkeypatch.setattr(
        "app.services.case_dossier.build_case_findings",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("tampered claim")),
    )
    monkeypatch.setattr(
        "app.services.case_dossier.list_investigation_handoffs",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("tampered handoff")),
    )

    payload = build_case_dossier(runtime, workspace.case_id)

    assert payload["summary"]["confirmed_count"] == 0
    assert payload["summary"]["refs"]["confirmed_claim_ids"] == []
    assert payload["latest_handoff"]["continuation_status"] == "unavailable"
    assert "dossier.findings_unavailable" in payload["warnings"]
    assert "dossier.handoff_unavailable" in payload["warnings"]
    assert payload["confirmed_fact"] is False
