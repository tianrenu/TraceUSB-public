from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.audit import append_audit_event
from app.services.cases import create_case_workspace
from app.services.final_report_delivery import (
    FinalReportDeliveryConflict,
    list_final_report_delivery,
    resolve_final_report_download,
)
from app.services.reports import save_final_report_draft_artifact


CASE_ID = "CASE-20260803-report-delivery"


def _make_report(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(runtime, CASE_ID, "Delivery", "Trace Lab")
    result = save_final_report_draft_artifact(runtime, CASE_ID)
    return runtime, workspace.case_dir_abs, result


def _append_report_audit(case_dir: Path, details: dict, action_type: str = "report.final_draft.saved"):
    return append_audit_event(case_dir, action_type, details)


def test_final_report_delivery_verifies_current_bytes_and_download_parity(tmp_path):
    runtime, case_dir, result = _make_report(tmp_path)

    before_audit = (case_dir / "audit.log").read_bytes()
    projection = list_final_report_delivery(runtime, CASE_ID)

    assert projection["schema_version"] == "traceusb.final_report_delivery.v1"
    assert projection["status"] == "verified"
    artifact = projection["artifacts"][0]
    assert artifact["status"] == "verified"
    assert artifact["can_download"] is True
    assert "abs_path" not in json.dumps(projection)
    assert "stdout" not in json.dumps(projection)
    assert (case_dir / "audit.log").read_bytes() == before_audit

    downloaded = resolve_final_report_download(runtime, CASE_ID, result["report_id"])
    assert downloaded["content"] == Path(result["abs_path"]).read_bytes()
    assert sha256(downloaded["content"]).hexdigest() == artifact["sha256"]
    assert downloaded["size"] == artifact["size"]


def test_final_report_delivery_missing_audit_is_404_semantic(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "No reports", "Trace Lab")

    try:
        list_final_report_delivery(runtime, CASE_ID)
    except FileNotFoundError as exc:
        assert exc.__class__.__name__ == "FinalReportDeliveryNotFound"
    else:
        raise AssertionError("expected no-report Audit to be not-found")


def test_final_report_delivery_missing_file_is_conflict_not_not_found(tmp_path):
    runtime, _case_dir, result = _make_report(tmp_path)
    Path(result["abs_path"]).unlink()

    projection = list_final_report_delivery(runtime, CASE_ID)

    assert projection["status"] == "conflict"
    assert projection["artifacts"][0]["status"] == "conflict"
    assert "file_missing" in projection["artifacts"][0]["reason_codes"]
    try:
        resolve_final_report_download(runtime, CASE_ID, result["report_id"])
    except FinalReportDeliveryConflict:
        pass
    else:
        raise AssertionError("missing report must not be downloadable")


def test_final_report_delivery_tampered_bytes_fail_closed(tmp_path):
    runtime, _case_dir, result = _make_report(tmp_path)
    path = Path(result["abs_path"])
    path.write_bytes(path.read_bytes() + b"\ntampered")

    projection = list_final_report_delivery(runtime, CASE_ID)

    artifact = projection["artifacts"][0]
    assert artifact["status"] == "conflict"
    assert any(
        code in artifact["reason_codes"] for code in ("file_tampered", "size_mismatch")
    )


def test_final_report_delivery_claim_authority_change_is_stale(tmp_path, monkeypatch):
    runtime, _case_dir, result = _make_report(tmp_path)
    monkeypatch.setattr(
        "app.services.final_report_delivery._current_authority",
        lambda *_args, **_kwargs: {
            "schema_version": "traceusb.verified_claim_authority.v1",
            "digest_sha256": "f" * 64,
            "verified_claim_count": 0,
            "evidence_ref_count": 0,
        },
    )

    projection = list_final_report_delivery(runtime, CASE_ID)

    assert projection["status"] == "stale"
    assert projection["artifacts"][0]["status"] == "stale"
    assert "claim_authority_changed" in projection["artifacts"][0]["reason_codes"]
    try:
        resolve_final_report_download(runtime, CASE_ID, result["report_id"])
    except FinalReportDeliveryConflict:
        pass
    else:
        raise AssertionError("stale report must not be downloadable")


def test_final_report_delivery_claim_counts_must_match_current_authority(tmp_path, monkeypatch):
    runtime, _case_dir, _result = _make_report(tmp_path)
    monkeypatch.setattr(
        "app.services.final_report_delivery._current_authority",
        lambda *_args, **_kwargs: {
            "schema_version": "traceusb.verified_claim_authority.v1",
            "digest_sha256": "f" * 64,
            "verified_claim_count": 99,
            "evidence_ref_count": 99,
        },
    )

    projection = list_final_report_delivery(runtime, CASE_ID)

    assert projection["status"] == "conflict"
    reasons = projection["artifacts"][0]["reason_codes"]
    assert "verified_claim_count_mismatch" in reasons
    assert "evidence_ref_count_mismatch" in reasons


def test_final_report_delivery_conflict_projection_redacts_untrusted_audit_fields(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(runtime, CASE_ID, "Untrusted audit", "Trace Lab")
    secret_marker = "SECRET-AUDIT-MARKER-DO-NOT-REFLECT"
    _append_report_audit(
        workspace.case_dir_abs,
        {
            "case_id": CASE_ID,
            "rel_path": f"D:/outside/{secret_marker}/report.md",
            "sha256": secret_marker,
            "size": 10**30,
            "schema_version": "traceusb.final_report.v2",
            "report_id": secret_marker,
            "variant": secret_marker,
            "format": secret_marker,
            "delivery_authority_schema_version": secret_marker,
            "claim_authority_digest": secret_marker,
            "verified_claim_count": 10**30,
            "evidence_ref_count": 10**30,
        },
    )

    projection = list_final_report_delivery(runtime, CASE_ID)
    serialized = json.dumps(projection, ensure_ascii=False)

    assert projection["status"] == "conflict"
    assert secret_marker not in serialized
    artifact = projection["artifacts"][0]
    assert artifact["report_id"] == ""
    assert artifact["rel_path"] == ""
    assert artifact["sha256"] == ""
    assert artifact["authority"]["digest_sha256"] == ""


def test_final_report_delivery_duplicate_report_id_is_global_and_cross_format(tmp_path):
    runtime, case_dir, result = _make_report(tmp_path)
    markdown_path = Path(result["abs_path"])
    docx_path = markdown_path.with_name("duplicate-cross-format.docx")
    docx_path.write_bytes(b"PK synthetic docx")
    _append_report_audit(
        case_dir,
        {
            "case_id": CASE_ID,
            "rel_path": runtime.rel_to_home(docx_path).as_posix(),
            "sha256": sha256(docx_path.read_bytes()).hexdigest(),
            "size": docx_path.stat().st_size,
            "source": "deterministic_final_report_draft",
            "format": "docx",
            "schema_version": result["schema_version"],
            "report_id": result["report_id"],
            "variant": result["variant"],
            "delivery_authority_schema_version": result["delivery_authority_schema_version"],
            "claim_authority_digest": result["claim_authority_digest"],
            "verified_claim_count": result["verified_claim_count"],
            "evidence_ref_count": result["evidence_ref_count"],
        },
        action_type="report.final_draft_docx.saved",
    )

    projection = list_final_report_delivery(runtime, CASE_ID, limit=1)

    assert projection["summary"]["history_truncated"] is True
    assert projection["artifacts"][0]["status"] == "conflict"
    assert "duplicate_report_id" in projection["artifacts"][0]["reason_codes"]


def test_final_report_delivery_legacy_audit_is_explicitly_unverifiable(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(runtime, CASE_ID, "Legacy", "Trace Lab")
    path = workspace.case_dir_abs / "reports" / "final-drafts" / "legacy-full-20260803-00000000.md"
    content = b"# legacy report\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    details = {
        "case_id": CASE_ID,
        "rel_path": runtime.rel_to_home(path).as_posix(),
        "sha256": sha256(content).hexdigest(),
        "size": len(content),
        "schema_version": "traceusb.final_report.v2",
        "report_id": "RPT-20260803T000000Z-00000000",
        "variant": "full",
        # No delivery authority keys: this is intentionally a legacy event.
    }
    _append_report_audit(workspace.case_dir_abs, details)

    projection = list_final_report_delivery(runtime, CASE_ID)

    assert projection["status"] == "legacy_unverifiable"
    assert projection["artifacts"][0]["status"] == "legacy_unverifiable"
    assert "legacy_authority_missing" in projection["artifacts"][0]["reason_codes"]


def test_final_report_delivery_duplicate_identity_is_conflict(tmp_path):
    runtime, case_dir, result = _make_report(tmp_path)
    details = {
        "case_id": CASE_ID,
        "rel_path": result["rel_path"],
        "sha256": result["sha256"],
        "size": Path(result["abs_path"]).stat().st_size,
        "source": "deterministic_final_report_draft",
        "format": "markdown",
        "schema_version": result["schema_version"],
        "report_id": result["report_id"],
        "variant": result["variant"],
        "delivery_authority_schema_version": result["delivery_authority_schema_version"],
        "claim_authority_digest": result["claim_authority_digest"],
        "verified_claim_count": result["verified_claim_count"],
        "evidence_ref_count": result["evidence_ref_count"],
    }
    _append_report_audit(case_dir, details)

    projection = list_final_report_delivery(runtime, CASE_ID)

    assert projection["status"] == "conflict"
    assert len(projection["artifacts"]) == 2
    assert all(item["status"] == "conflict" for item in projection["artifacts"])
    assert all(
        "duplicate_report_identity" in item["reason_codes"]
        for item in projection["artifacts"]
    )


def test_final_report_delivery_path_traversal_and_non_regular_file_conflict(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(runtime, CASE_ID, "Bad paths", "Trace Lab")
    for index, rel_path in enumerate(
        [
            f"cases/{CASE_ID}/reports/final-drafts/../escape.md",
            f"cases/{CASE_ID}/reports/final-drafts/directory.md",
        ]
    ):
        details = {
            "case_id": CASE_ID,
            "rel_path": rel_path,
            "sha256": "0" * 64,
            "size": 0,
            "schema_version": "traceusb.final_report.v2",
            "report_id": f"RPT-20260803T00000{index}Z-0000000{index}",
            "variant": "full",
            "format": "markdown",
            "delivery_authority_schema_version": "traceusb.final_report_delivery_authority.v1",
            "claim_authority_digest": "0" * 64,
            "verified_claim_count": 0,
            "evidence_ref_count": 0,
        }
        _append_report_audit(workspace.case_dir_abs, details)
    directory = workspace.case_dir_abs / "reports" / "final-drafts" / "directory.md"
    directory.mkdir(parents=True, exist_ok=True)

    projection = list_final_report_delivery(runtime, CASE_ID)

    assert projection["status"] == "conflict"
    assert all(item["status"] == "conflict" for item in projection["artifacts"])
    assert any("path_invalid" in item["reason_codes"] for item in projection["artifacts"])
    assert any("file_not_regular" in item["reason_codes"] for item in projection["artifacts"])


def test_final_report_delivery_api_download_contract_and_missing_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    created = client.post(
        "/api/cases",
        json={"case_id": CASE_ID, "name": "API delivery", "customer_name": "Trace Lab"},
    )
    assert created.status_code == 200
    generated = client.post(f"/api/cases/{CASE_ID}/reports/final-draft")
    assert generated.status_code == 200
    report_id = generated.json()["report_id"]

    listed = client.get(f"/api/cases/{CASE_ID}/reports/final-delivery")
    assert listed.status_code == 200
    assert listed.json()["status"] == "verified"
    downloaded = client.get(
        f"/api/cases/{CASE_ID}/reports/final-delivery/{report_id}/download"
    )
    assert downloaded.status_code == 200
    assert downloaded.headers["x-traceusb-sha256"] == generated.json()["sha256"]
    assert downloaded.content == Path(generated.json()["abs_path"]).read_bytes()

    missing = client.get(
        "/api/cases/CASE-20260803-NO-REPORT/reports/final-delivery"
    )
    assert missing.status_code == 404
