from __future__ import annotations

import json
from pathlib import Path
import zipfile

from app.core.paths import RuntimePaths
from app.services.case_delivery_readiness import (
    build_case_delivery_readiness,
)
from app.services.case_dossier import build_case_dossier_v2
from app.services.cases import create_case_workspace


def _case(tmp_path: Path, case_id: str = "CASE-20260804-DELIVERY"):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    workspace = create_case_workspace(runtime, case_id, "Delivery", "Synthetic Lab")
    return runtime, workspace


def _ready_stage(stage_id: str) -> dict:
    return {
        "stage_id": stage_id,
        "status": "ready",
        "reason_codes": [],
        "next_actions": [],
        "refs": {},
        "authority": "test-authority",
        "advisory": True,
        "confirmed_fact": False,
    }


def test_empty_case_delivery_readiness_is_unavailable_and_read_only(tmp_path: Path):
    runtime, workspace = _case(tmp_path)
    before = (workspace.case_dir_abs / "case.db").read_bytes()

    payload = build_case_dossier_v2(runtime, workspace.case_id)

    readiness = payload["delivery_readiness"]
    assert payload["schema_version"] == "traceusb.case_dossier.v2"
    assert readiness["schema_version"] == "traceusb.case_dossier.delivery_readiness.v2"
    assert readiness["status"] == "unavailable"
    assert {item["stage_id"] for item in readiness["stages"]} == {
        "run",
        "review",
        "report",
        "response_guidance",
        "handoff",
    }
    assert readiness["advisory"] is True
    assert readiness["confirmed_fact"] is False
    assert readiness["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }
    serialized = json.dumps(payload, ensure_ascii=False)
    assert "MiniMax_API_KEY" not in serialized
    assert "stored_abs_path" not in serialized
    assert "C:\\customer\\" not in serialized
    assert (workspace.case_dir_abs / "case.db").read_bytes() == before


def test_run_authority_failure_cannot_be_composed_as_ready(
    tmp_path: Path,
    monkeypatch,
):
    runtime, workspace = _case(tmp_path, "CASE-20260804-DELIVERY-RUN")
    monkeypatch.setattr(
        "app.services.case_delivery_readiness._review_stage",
        lambda *_args, **_kwargs: (_ready_stage("review"), [{"rel_path": "cases/x/review.json", "sha256": "a" * 64}]),
    )
    monkeypatch.setattr(
        "app.services.case_delivery_readiness._report_stage",
        lambda *_args, **_kwargs: (_ready_stage("report"), [{"rel_path": "cases/x/report.pdf", "sha256": "b" * 64}]),
    )
    monkeypatch.setattr(
        "app.services.case_delivery_readiness._guidance_stage",
        lambda *_args, **_kwargs: _ready_stage("response_guidance"),
    )
    monkeypatch.setattr(
        "app.services.case_delivery_readiness._handoff_stage",
        lambda *_args, **_kwargs: _ready_stage("handoff"),
    )

    payload = build_case_delivery_readiness(
        runtime,
        workspace.case_id,
        base_dossier={
            "latest_run": {"run_id": "RUN-1", "state": "completed"},
            "summary": {},
            "warnings": ["dossier.run_history_unavailable"],
        },
    )

    run_stage = next(item for item in payload["stages"] if item["stage_id"] == "run")
    assert run_stage["status"] == "unavailable"
    assert "run_authority_unavailable" in run_stage["reason_codes"]
    assert payload["status"] == "unavailable"


def test_handoff_missing_current_report_is_review_required(
    tmp_path: Path,
    monkeypatch,
):
    runtime, workspace = _case(tmp_path, "CASE-20260804-DELIVERY-HANDOFF")
    monkeypatch.setattr(
        "app.services.case_delivery_readiness.resolve_investigation_handoff_download",
        lambda *_args, **_kwargs: {"path": tmp_path / "handoff.zip"},
    )
    monkeypatch.setattr(
        "app.services.case_delivery_readiness._handoff_manifest_contains",
        lambda *_args, **_kwargs: False,
    )

    stage = __import__(
        "app.services.case_delivery_readiness",
        fromlist=["_handoff_stage"],
    )._handoff_stage(
        runtime,
        workspace.case_id,
        {
            "handoff_id": "IHO-20260804-001",
            "artifact_status": "ready",
            "continuation_status": "ready",
        },
        review_refs=[{"rel_path": "cases/x/review.json", "sha256": "a" * 64}],
        report_refs=[{"rel_path": "cases/x/report.pdf", "sha256": "b" * 64}],
    )

    assert stage["status"] == "review_required"
    assert stage["reason_codes"] == ["handoff_missing_current_artifact"]
    assert stage["next_actions"][0]["action_code"] == "export_investigation_handoff"


def test_bounded_refs_mapping_drops_path_raw_and_secret_keys():
    module = __import__(
        "app.services.case_delivery_readiness",
        fromlist=["_bounded_refs_mapping"],
    )
    projected = module._bounded_refs_mapping(
        {
            "rel_path": "cases/CASE-1/reports/final.pdf",
            "absolute_path": "C:\\customer\\secret.log",
            "raw_output": "do-not-leak",
            "secret": "MiniMax_API_KEY=bad",
            "safe": "bounded",
        }
    )
    assert projected == {
        "rel_path": "cases/CASE-1/reports/final.pdf",
        "safe": "bounded",
    }


def _claim_authority(claim_id: str = "CLM-DELIVERY-001") -> dict:
    return {
        "schema_version": "traceusb.verified_claim_authority.v1",
        "source": "verified_claim_projection",
        "verified_claim_ids": [claim_id],
        "verified_claim_count": 1,
        "evidence_ids": ["EV-DELIVERY-001"],
        "claim_audit_ids": ["AUD-DELIVERY-001"],
        "source_tool_call_ids": ["TC-DELIVERY-001"],
    }


def _authority_context(summary: dict) -> dict:
    module = __import__(
        "app.services.case_delivery_readiness",
        fromlist=["_authority_digest"],
    )
    return {
        "summary": summary,
        "digest_sha256": module._authority_digest(summary),
        "verified_claim_count": summary["verified_claim_count"],
        "evidence_ref_count": len(summary["evidence_ids"]),
    }


def test_review_report_and_handoff_reject_claim_authority_drift(
    tmp_path: Path,
    monkeypatch,
):
    runtime, workspace = _case(tmp_path, "CASE-20260804-DELIVERY-AUTH")
    module = __import__(
        "app.services.case_delivery_readiness",
        fromlist=["_review_stage", "_report_stage"],
    )
    summary = _claim_authority()
    current = _authority_context(summary)
    review_projection = {
        "review_id": "REVIEW-DELIVERY-AUTH",
        "artifact_refs": [
            {
                "kind": "review_json",
                "rel_path": f"cases/{workspace.case_id}/reports/reviews/review.json",
                "sha256": "a" * 64,
            }
        ],
        "claim_authority": summary,
    }
    monkeypatch.setattr(
        module,
        "read_investigation_review_for_consumption",
        lambda *_args, **_kwargs: review_projection,
    )
    ready, _ = module._review_stage(
        runtime,
        workspace.case_id,
        expected_claim_authority=current,
    )
    assert ready["status"] == "ready"
    assert ready["refs"]["claim_authority_digest"] == current["digest_sha256"]

    drifted = dict(summary)
    drifted["verified_claim_ids"] = ["CLM-DELIVERY-DRIFT"]
    review_projection["claim_authority"] = drifted
    stale, _ = module._review_stage(
        runtime,
        workspace.case_id,
        expected_claim_authority=current,
    )
    assert stale["status"] == "review_required"
    assert stale["reason_codes"] == ["review_claim_authority_changed"]

    report_payload = {
        "artifacts": [
            {
                "report_id": "RPT-20260804T010203Z-abcdef12",
                "format": "pdf",
                "variant": "full",
                "rel_path": f"cases/{workspace.case_id}/reports/final-drafts/report.pdf",
                "sha256": "b" * 64,
                "created_at": "2026-08-04T01:02:03Z",
                "status": "verified",
                "authority": {
                    "available": True,
                    "digest_sha256": current["digest_sha256"],
                },
            }
        ]
    }
    monkeypatch.setattr(module, "list_final_report_delivery", lambda *_args, **_kwargs: report_payload)
    report_stage, report_refs = module._report_stage(
        runtime,
        workspace.case_id,
        expected_claim_authority=current,
    )
    assert report_stage["status"] == "ready"
    assert report_refs[0]["sha256"] == "b" * 64

    report_payload["artifacts"][0]["authority"]["digest_sha256"] = "c" * 64
    stale_report, stale_refs = module._report_stage(
        runtime,
        workspace.case_id,
        expected_claim_authority=current,
    )
    assert stale_report["status"] == "review_required"
    assert stale_report["reason_codes"] == ["report_claim_authority_changed"]
    assert stale_refs == []


def test_composition_rechecks_claim_authority_before_returning_ready(
    tmp_path: Path,
    monkeypatch,
):
    runtime, workspace = _case(tmp_path, "CASE-20260804-DELIVERY-TOCTOU")
    module = __import__(
        "app.services.case_delivery_readiness",
        fromlist=["_current_claim_authority"],
    )
    first = _authority_context(_claim_authority("CLM-DELIVERY-FIRST"))
    second = _authority_context(_claim_authority("CLM-DELIVERY-SECOND"))
    calls = iter((first, second))
    monkeypatch.setattr(module, "_current_claim_authority", lambda *_args, **_kwargs: next(calls))
    monkeypatch.setattr(module, "_review_stage", lambda *_args, **_kwargs: (_ready_stage("review"), []))
    monkeypatch.setattr(module, "_report_stage", lambda *_args, **_kwargs: (_ready_stage("report"), []))
    monkeypatch.setattr(module, "_guidance_stage", lambda *_args, **_kwargs: _ready_stage("response_guidance"))
    monkeypatch.setattr(module, "_handoff_stage", lambda *_args, **_kwargs: _ready_stage("handoff"))

    payload = build_case_delivery_readiness(
        runtime,
        workspace.case_id,
        base_dossier={"summary": {}, "warnings": [], "latest_run": {}},
    )

    assert payload["status"] == "review_required"
    assert "claim_authority_changed_during_composition" in payload["reason_codes"]
    stages = {item["stage_id"]: item for item in payload["stages"]}
    assert stages["run"]["status"] == "ready"
    for stage_id in ("review", "report", "response_guidance", "handoff"):
        assert stages[stage_id]["status"] == "review_required"
        assert "claim_authority_changed_during_composition" in stages[stage_id]["reason_codes"]
        assert any(
            action["action_code"] == "operator_review_delivery"
            for action in stages[stage_id]["next_actions"]
        )


def test_valid_review_consumer_without_optional_artifacts_is_still_ready(
    tmp_path: Path,
    monkeypatch,
):
    runtime, workspace = _case(tmp_path, "CASE-20260804-DELIVERY-REVIEW")
    module = __import__(
        "app.services.case_delivery_readiness",
        fromlist=["_review_stage"],
    )
    summary = _claim_authority()
    current = _authority_context(summary)
    monkeypatch.setattr(
        module,
        "read_investigation_review_for_consumption",
        lambda *_args, **_kwargs: {
            "review_id": "REVIEW-DELIVERY-NO-ARTIFACTS",
            "artifact_refs": [],
            "claim_authority": summary,
        },
    )
    stage, refs = module._review_stage(
        runtime,
        workspace.case_id,
        expected_claim_authority=current,
    )
    assert stage["status"] == "ready"
    assert stage["refs"]["review_id"] == "REVIEW-DELIVERY-NO-ARTIFACTS"
    assert refs == []


def test_handoff_manifest_reads_bounded_snapshot_from_same_validated_handle(tmp_path: Path):
    module = __import__(
        "app.services.case_delivery_readiness",
        fromlist=["_handoff_manifest_contains"],
    )
    case_id = "CASE-UNIT-HANDOFF"
    handoff_id = "IHO-UNIT"
    summary = _claim_authority()
    required = [
        {
            "rel_path": f"cases/{case_id}/reports/reviews/review.json",
            "sha256": "a" * 64,
        },
        {
            "rel_path": f"cases/{case_id}/reports/final-drafts/report.pdf",
            "sha256": "b" * 64,
        },
    ]
    outer_path = tmp_path / "handoff.zip"
    archive_manifest = {
        "schema_version": "traceusb.case_archive.v1",
        "case_id": case_id,
        "files": [
            {
                "home_rel_path": item["rel_path"],
                "sha256": item["sha256"],
            }
            for item in required
        ],
    }
    snapshot = {
        "schema_version": "traceusb.investigation_handoff.v1",
        "case_id": case_id,
        "handoff_id": handoff_id,
        "authority": {"verified_claim_authority": summary},
    }
    members = {
        "manifest.json": b"{}",
        "README.zh-CN.md": b"zh",
        "README.en-US.md": b"en",
        "open/case-snapshot.json": json.dumps(snapshot).encode("utf-8"),
        "traceusb/case-archive-manifest.json": json.dumps(archive_manifest).encode("utf-8"),
        "traceusb/case-archive-manifest.md": b"manifest",
        "traceusb/case-archive.zip": b"nested archive bytes",
    }
    with zipfile.ZipFile(outer_path, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    with outer_path.open("rb") as handle:
        assert module._handoff_manifest_contains(
            {"handle": handle},
            required,
            case_id=case_id,
            handoff_id=handoff_id,
            expected_claim_authority=_authority_context(summary),
        ) is True
    with outer_path.open("rb") as handle:
        assert module._handoff_manifest_contains(
            {"handle": handle},
            required,
            case_id=case_id,
            handoff_id=handoff_id,
            expected_claim_authority=_authority_context({**summary, "verified_claim_ids": ["CLM-DRIFT"]}),
        ) is False


def test_handoff_snapshot_accepts_the_documented_32_mib_bound(tmp_path: Path):
    module = __import__(
        "app.services.case_delivery_readiness",
        fromlist=["_handoff_manifest_contains"],
    )
    case_id = "CASE-UNIT-HANDOFF-LARGE-SNAPSHOT"
    handoff_id = "IHO-UNIT-LARGE"
    summary = _claim_authority()
    required = [
        {
            "rel_path": f"cases/{case_id}/reports/final-drafts/report.pdf",
            "sha256": "b" * 64,
        }
    ]
    archive_manifest = {
        "schema_version": "traceusb.case_archive.v1",
        "case_id": case_id,
        "files": [
            {"home_rel_path": item["rel_path"], "sha256": item["sha256"]}
            for item in required
        ],
    }
    snapshot = {
        "schema_version": "traceusb.investigation_handoff.v1",
        "case_id": case_id,
        "handoff_id": handoff_id,
        "authority": {"verified_claim_authority": summary},
        "padding": "x" * (16 * 1024 * 1024 + 1024),
    }
    members = {
        "manifest.json": b"{}",
        "README.zh-CN.md": b"zh",
        "README.en-US.md": b"en",
        "open/case-snapshot.json": json.dumps(snapshot).encode("utf-8"),
        "traceusb/case-archive-manifest.json": json.dumps(archive_manifest).encode("utf-8"),
        "traceusb/case-archive-manifest.md": b"manifest",
        "traceusb/case-archive.zip": b"nested archive bytes",
    }
    outer_path = tmp_path / "handoff-large-snapshot.zip"
    with zipfile.ZipFile(outer_path, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)

    with outer_path.open("rb") as handle:
        assert module._handoff_manifest_contains(
            {"handle": handle},
            required,
            case_id=case_id,
            handoff_id=handoff_id,
            expected_claim_authority=_authority_context(summary),
        ) is True
