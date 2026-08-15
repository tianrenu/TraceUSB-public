import io
import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord
from app.db.session import create_session
from app.main import app
from app.services.audit import append_audit_event
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.persistence_analysis import analyze_persistence
from app.services.reports import save_final_report_draft_artifact
from app.services.scenarios import load_builtin_scenario
from app.services.investigation_review import (
    InvestigationReviewConsumerConflict,
    InvestigationReviewConsumerError,
    project_investigation_review_for_consumption,
    save_investigation_review_artifact,
    verify_investigation_review_consumer_artifacts,
)
import app.services.investigation_review as investigation_review_service


SCENARIO_DIR = (
    Path(__file__).resolve().parents[2] / "samples" / "scenarios" / "multi-hop-trace-001"
)


def _seed_review_case(tmp_path: Path, case_id: str = "CASE-20260701-REVIEW"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)
    save_final_report_draft_artifact(runtime, scenario["case"]["case_id"])
    return runtime, scenario


def _load_review_json(result: dict) -> dict:
    return json.loads(Path(result["json_abs_path"]).read_text(encoding="utf-8"))


def _replace_review_json_and_audit(
    runtime: RuntimePaths,
    case_id: str,
    result: dict,
    review: dict,
) -> None:
    review_path = Path(result["json_abs_path"])
    review_path.write_text(
        json.dumps(review, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(review_path.read_bytes()).hexdigest()
    audit = next(
        event
        for event in list_audit_events(runtime, case_id)
        if event["action_type"] == "report.review.saved"
        and event["details"].get("review_id") == result["review_id"]
    )
    details = dict(audit["details"])
    details["json_sha256"] = digest
    with create_session(runtime.case_dir(case_id) / "case.db") as session:
        record = session.get(AuditEventRecord, audit["audit_id"])
        assert record is not None
        record.details_json = json.dumps(details, ensure_ascii=False, sort_keys=True)
        session.add(record)
        session.commit()


def _replace_review_bytes_and_audit(
    runtime: RuntimePaths,
    case_id: str,
    result: dict,
    payload: bytes,
    *,
    audit_details: dict | None = None,
) -> None:
    """Write deliberately untrusted bytes and keep only the Audit hash aligned."""

    review_path = Path(result["json_abs_path"])
    review_path.write_bytes(payload)
    audit = next(
        event
        for event in list_audit_events(runtime, case_id)
        if event["action_type"] == "report.review.saved"
        and event["details"].get("review_id") == result["review_id"]
    )
    details = dict(audit["details"])
    details["json_sha256"] = hashlib.sha256(payload).hexdigest()
    if audit_details:
        details.update(audit_details)
    with create_session(runtime.case_dir(case_id) / "case.db") as session:
        record = session.get(AuditEventRecord, audit["audit_id"])
        assert record is not None
        record.details_json = json.dumps(details, ensure_ascii=False, sort_keys=True)
        session.add(record)
        session.commit()


def test_save_investigation_review_writes_json_markdown_audit_and_preserves_state(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "review-secret-value")
    runtime, scenario = _seed_review_case(tmp_path)
    case_id = scenario["case"]["case_id"]
    graph_before = deepcopy(read_graph(runtime, case_id))
    tasks_before = deepcopy(list_tasks(runtime, case_id))
    commands_before = deepcopy(list_commands(runtime, case_id))

    result = save_investigation_review_artifact(runtime, case_id)

    assert result["schema_version"] == "traceusb.investigation_review.v1"
    assert result["case_id"] == case_id
    assert result["review_id"].startswith("REVIEW-")
    assert result["json_rel_path"].startswith(f"cases/{case_id}/reports/reviews/")
    assert result["md_rel_path"].startswith(f"cases/{case_id}/reports/reviews/")
    assert Path(result["json_abs_path"]).is_file()
    assert Path(result["md_abs_path"]).is_file()
    assert len(result["json_sha256"]) == 64
    assert len(result["md_sha256"]) == 64
    assert result["audit"]["action_type"] == "report.review.saved"
    assert result["side_effects"] == {
        "writes_files": True,
        "writes_audit": True,
        "writes_graph": False,
        "writes_tasks": False,
        "writes_evidence_record": False,
        "writes_command": False,
        "calls_llm": False,
        "executes_commands": False,
        "creates_confirmed_fact": False,
        "renders_images": False,
    }

    review = _load_review_json(result)
    assert review["schema_version"] == "traceusb.investigation_review.v1"
    assert review["trace_paths"]
    assert review["timeline_highlights"]
    assert review["artifact_refs"]
    assert any(item["confirmed_fact"] is True for item in review["confirmed_facts"])
    assert all(item["evidence_ids"] for item in review["confirmed_facts"])
    assert review["hypotheses"]
    assert all(item["confirmed_fact"] is False for item in review["hypotheses"])
    assert any(item["advisory"] is True for item in review["hypotheses"])
    assert review["boundary"]["no_image_rendering"] is True
    assert "image" not in json.dumps(review["artifact_refs"], ensure_ascii=False).lower()

    markdown = Path(result["md_abs_path"]).read_text(encoding="utf-8")
    assert markdown.startswith("# TraceUSB Investigation Review")
    assert "## Trace Paths" in markdown
    assert "## Confirmed Facts" in markdown
    assert "## Hypotheses / Blockers" in markdown
    assert "no image rendering" in markdown
    assert "review-secret-value" not in markdown
    assert "MiniMax_API_KEY" not in markdown
    assert "review-secret-value" not in Path(result["json_abs_path"]).read_text(
        encoding="utf-8"
    )

    assert read_graph(runtime, case_id) == graph_before
    assert list_tasks(runtime, case_id) == tasks_before
    assert list_commands(runtime, case_id) == commands_before
    audits = list_audit_events(runtime, case_id)
    saved_events = [event for event in audits if event["action_type"] == "report.review.saved"]
    assert len(saved_events) == 1
    assert saved_events[0]["details"]["json_rel_path"] == result["json_rel_path"]
    assert saved_events[0]["details"]["md_sha256"] == result["md_sha256"]


def test_investigation_review_skips_credential_like_case_artifact_content(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "credential-artifact-secret")
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-HYGIENE")
    case_id = scenario["case"]["case_id"]
    bad_dir = tmp_path / "cases" / case_id / "derived" / "review-hygiene"
    bad_dir.mkdir(parents=True)
    bad_path = bad_dir / "secret-finding.json"
    bad_path.write_text(
        "MiniMax_API_KEY=credential-artifact-secret\n",
        encoding="utf-8",
    )

    result = save_investigation_review_artifact(runtime, case_id)

    review_text = Path(result["json_abs_path"]).read_text(encoding="utf-8")
    markdown = Path(result["md_abs_path"]).read_text(encoding="utf-8")
    assert "credential-artifact-secret" not in review_text
    assert "credential-artifact-secret" not in markdown
    assert "MiniMax_API_KEY" not in markdown
    review = _load_review_json(result)
    assert any("credential" in warning.lower() for warning in review["warnings"])


def test_investigation_review_api_returns_paths_and_does_not_expose_secret(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "review-api-secret-value")
    _, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-API")
    case_id = scenario["case"]["case_id"]
    client = TestClient(app)

    response = client.post(f"/api/cases/{case_id}/reports/review")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == case_id
    assert payload["json_rel_path"].startswith(f"cases/{case_id}/reports/reviews/")
    assert payload["md_rel_path"].startswith(f"cases/{case_id}/reports/reviews/")
    assert Path(payload["json_abs_path"]).is_file()
    assert Path(payload["md_abs_path"]).is_file()
    assert payload["audit"]["action_type"] == "report.review.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert "review-api-secret-value" not in response.text


def test_investigation_review_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260701-REVIEW-MISSING/reports/review")

    assert response.status_code == 404


def test_review_consumer_api_returns_verified_projection_without_side_effects(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "review-consumer-api-secret")
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-API")
    case_id = scenario["case"]["case_id"]
    saved = save_investigation_review_artifact(runtime, case_id)
    review_path = Path(saved["json_abs_path"])
    before_audits = deepcopy(list_audit_events(runtime, case_id))
    before_mtime = review_path.stat().st_mtime_ns

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {
        "schema_version",
        "review_schema_version",
        "case_id",
        "review_id",
        "summary",
        "artifact_refs",
        "claim_authority",
        "advisory",
        "confirmed_fact",
        "side_effects",
    }
    assert payload["schema_version"] == "traceusb.investigation_review_consumer.v1"
    assert payload["case_id"] == case_id
    assert payload["review_id"] == saved["review_id"]
    assert payload["advisory"] is True
    assert payload["confirmed_fact"] is False
    assert all(
        item["advisory"] is True and item["confirmed_fact"] is False
        for item in payload["artifact_refs"]
    )
    encoded = response.text
    assert "abs_path" not in encoded
    assert "stdout" not in encoded.lower()
    assert "stderr" not in encoded.lower()
    assert "review-consumer-api-secret" not in encoded
    assert list_audit_events(runtime, case_id) == before_audits
    assert review_path.stat().st_mtime_ns == before_mtime


def test_review_consumer_api_without_saved_review_is_bounded_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-NONE")
    case_id = scenario["case"]["case_id"]

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 404
    assert response.json() == {"detail": {"code": "review_consumer_not_found"}}
    assert "case.db" not in response.text
    assert str(tmp_path) not in response.text


def test_review_consumer_api_rejects_invalid_case_id_without_path_details(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))

    response = TestClient(app).get("/api/cases/not-a-case/reports/review/consumer")

    assert response.status_code == 400
    assert response.json() == {"detail": {"code": "invalid_case_id"}}
    assert str(tmp_path) not in response.text


def test_review_consumer_api_rejects_duplicate_saved_audit(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-DUP")
    case_id = scenario["case"]["case_id"]
    saved = save_investigation_review_artifact(runtime, case_id)
    saved_event = next(
        event
        for event in list_audit_events(runtime, case_id)
        if event["action_type"] == "report.review.saved"
    )
    append_audit_event(
        runtime.case_dir(case_id),
        "report.review.saved",
        saved_event["details"],
    )

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "review_consumer_conflict"}}
    assert saved["review_id"] not in response.text
    assert str(tmp_path) not in response.text


def test_review_consumer_api_rejects_tampered_review_bytes(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-HASH")
    case_id = scenario["case"]["case_id"]
    saved = save_investigation_review_artifact(runtime, case_id)
    review_path = Path(saved["json_abs_path"])
    review_path.write_text(review_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "review_consumer_conflict"}}


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda review: review.update(
                {"schema_version": "traceusb.investigation_review.legacy"}
            ),
            id="schema-mismatch",
        ),
        pytest.param(
            lambda review: review.update({"case_id": "CASE-OTHER-20260803"}),
            id="case-mismatch",
        ),
        pytest.param(
            lambda review: review.update({"review_id": "REVIEW-OTHER-20260803"}),
            id="review-id-mismatch",
        ),
    ],
)
def test_review_consumer_api_rejects_identity_mismatch_after_audit_hash_alignment(
    tmp_path,
    monkeypatch,
    mutation,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, scenario = _seed_review_case(
        tmp_path,
        "CASE-20260701-REVIEW-CONSUMER-MISMATCH",
    )
    case_id = scenario["case"]["case_id"]
    saved = save_investigation_review_artifact(runtime, case_id)
    review = _load_review_json(saved)
    before = deepcopy(review)
    mutation(review)
    assert review != before
    _replace_review_json_and_audit(runtime, case_id, saved, review)

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "review_consumer_conflict"}}
    assert "TraceUSB_HOME" not in response.text
    assert "review_consumer_conflict" in response.text


def test_review_consumer_api_rejects_duplicate_json_keys_after_audit_hash_alignment(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, scenario = _seed_review_case(
        tmp_path,
        "CASE-20260701-REVIEW-CONSUMER-DUPKEY",
    )
    case_id = scenario["case"]["case_id"]
    saved = save_investigation_review_artifact(runtime, case_id)
    payload = Path(saved["json_abs_path"]).read_bytes()
    duplicate = payload.replace(
        b'"review_id": "',
        b'"review_id": "',
        1,
    )
    marker = b'\n  "generated_at":'
    assert marker in duplicate
    duplicate = duplicate.replace(
        marker,
        b'\n  "review_id": "' + saved["review_id"].encode("utf-8") + b'",' + marker[1:],
        1,
    )
    _replace_review_bytes_and_audit(runtime, case_id, saved, duplicate)

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "review_consumer_conflict"}}
    assert "duplicate JSON" not in response.text
    assert "abs_path" not in response.text


def test_review_consumer_api_rejects_stale_evidence_after_artifact_rehash(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-STALE")
    case_id = scenario["case"]["case_id"]
    saved = save_investigation_review_artifact(runtime, case_id)
    review = _load_review_json(saved)
    review["claim_authority"]["evidence_ids"] = ["EV-CROSS-CASE-999"]
    _replace_review_json_and_audit(runtime, case_id, saved, review)

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "review_consumer_conflict"}}


def test_review_consumer_api_rejects_stale_artifact_evidence_after_artifact_rehash(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-STALE-ARTIFACT")
    case_id = scenario["case"]["case_id"]
    saved = save_investigation_review_artifact(runtime, case_id)
    review = _load_review_json(saved)
    assert review["artifact_refs"]
    review["artifact_refs"][0]["evidence_ids"] = ["EV-CROSS-CASE-999"]
    _replace_review_json_and_audit(runtime, case_id, saved, review)

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "review_consumer_conflict"}}


def test_review_consumer_json_reader_hashes_and_parses_one_bounded_buffer(monkeypatch):
    payload = b'{"schema_version":"traceusb.investigation_review.v1"}'

    class OneHandlePath:
        def __init__(self, content: bytes):
            self.content = content
            self.open_count = 0

        def open(self, mode: str):
            assert mode == "rb"
            self.open_count += 1
            return io.BytesIO(self.content)

    path = OneHandlePath(payload)
    monkeypatch.setattr(
        investigation_review_service,
        "REVIEW_CONSUMER_MAX_JSON_BYTES",
        len(payload),
    )

    digest, parsed = investigation_review_service._read_review_json_with_digest(path)

    assert digest == hashlib.sha256(payload).hexdigest()
    assert parsed == {"schema_version": "traceusb.investigation_review.v1"}
    assert path.open_count == 1


def test_review_consumer_json_reader_rejects_bounded_overflow(monkeypatch):
    payload = b"x" * 17

    class OverflowPath:
        def open(self, mode: str):
            assert mode == "rb"
            return io.BytesIO(payload)

    monkeypatch.setattr(
        investigation_review_service,
        "REVIEW_CONSUMER_MAX_JSON_BYTES",
        16,
    )

    with pytest.raises(InvestigationReviewConsumerConflict):
        investigation_review_service._read_review_json_with_digest(OverflowPath())


def test_review_consumer_api_rejects_semantic_artifact_tamper_after_rehash(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-SEMANTIC")
    case_id = scenario["case"]["case_id"]
    saved = save_investigation_review_artifact(runtime, case_id)
    review = _load_review_json(saved)
    review["artifact_refs"][0]["advisory"] = False
    _replace_review_json_and_audit(runtime, case_id, saved, review)

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "review_consumer_conflict"}}


def test_review_consumer_api_rejects_cross_case_audit_path(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-CROSS")
    case_id = scenario["case"]["case_id"]
    saved = save_investigation_review_artifact(runtime, case_id)
    audit = next(
        event
        for event in list_audit_events(runtime, case_id)
        if event["action_type"] == "report.review.saved"
    )
    details = dict(audit["details"])
    details["json_rel_path"] = "cases/CASE-20260701-OTHER/reports/reviews/review.json"
    with create_session(runtime.case_dir(case_id) / "case.db") as session:
        record = session.get(AuditEventRecord, audit["audit_id"])
        assert record is not None
        record.details_json = json.dumps(details, ensure_ascii=False, sort_keys=True)
        session.add(record)
        session.commit()

    response = TestClient(app).get(f"/api/cases/{case_id}/reports/review/consumer")

    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "review_consumer_conflict"}}
    assert saved["review_id"] not in response.text


def test_review_consumer_projection_is_bounded_and_read_only(tmp_path, monkeypatch):
    monkeypatch.setenv("MiniMax_API_KEY", "review-consumer-secret")
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER")
    case_id = scenario["case"]["case_id"]
    result = save_investigation_review_artifact(runtime, case_id)
    review = _load_review_json(result)
    current_evidence_ids = {
        item["evidence_id"] for item in list_evidence(runtime, case_id)
    }
    graph_before = deepcopy(read_graph(runtime, case_id))
    evidence_before = deepcopy(list_evidence(runtime, case_id))
    audits_before = deepcopy(list_audit_events(runtime, case_id))

    projection = project_investigation_review_for_consumption(
        review,
        expected_case_id=case_id,
        current_evidence_ids=current_evidence_ids,
        secret_values=("review-consumer-secret",),
    )
    verification = verify_investigation_review_consumer_artifacts(
        runtime,
        projection,
        expected_case_id=case_id,
    )

    encoded = json.dumps(projection, ensure_ascii=False)
    assert projection["schema_version"] == "traceusb.investigation_review_consumer.v1"
    assert projection["case_id"] == case_id
    assert projection["artifact_refs"]
    assert all("abs_path" not in item for item in projection["artifact_refs"])
    assert "abs_path" not in encoded
    assert "stdout" not in encoded.lower()
    assert "stderr" not in encoded.lower()
    assert "review-consumer-secret" not in encoded
    assert verification["status"] == "pass"
    assert verification["verified_artifact_count"] == len(projection["artifact_refs"])
    assert read_graph(runtime, case_id) == graph_before
    assert list_evidence(runtime, case_id) == evidence_before
    assert list_audit_events(runtime, case_id) == audits_before


@pytest.mark.parametrize(
    "mutation",
    [
        lambda review: review["artifact_refs"][0].update({"stdout": "raw output"}),
        lambda review: review["artifact_refs"][0].update({"rel_path": "../outside.json"}),
        lambda review: review["claim_authority"].update(
            {"evidence_ids": ["EV-CROSS-CASE-001"]}
        ),
    ],
    ids=["raw-field", "traversal", "cross-case-claim-evidence"],
)
def test_review_consumer_projection_rejects_unbounded_or_cross_case_input(
    tmp_path,
    mutation,
):
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-NEG")
    case_id = scenario["case"]["case_id"]
    result = save_investigation_review_artifact(runtime, case_id)
    review = _load_review_json(result)
    mutation(review)
    with pytest.raises(InvestigationReviewConsumerError):
        project_investigation_review_for_consumption(
            review,
            expected_case_id=case_id,
            current_evidence_ids={
                item["evidence_id"] for item in list_evidence(runtime, case_id)
            },
        )


@pytest.mark.parametrize(
    "mutation",
    [
        lambda review: review["artifact_refs"][0].update({"advisory": False}),
        lambda review: review["artifact_refs"][0].update({"confirmed_fact": True}),
        lambda review: review["artifact_refs"][0].update(
            {"advisory": False, "confirmed_fact": True}
        ),
        lambda review: review["artifact_refs"][0].pop("advisory"),
        lambda review: review["artifact_refs"][0].update({"advisory": "true"}),
    ],
    ids=[
        "advisory-false",
        "confirmed-true",
        "conflicting-flags",
        "missing-advisory",
        "wrong-advisory-type",
    ],
)
def test_review_consumer_projection_rejects_non_advisory_artifact_flags(
    tmp_path,
    mutation,
):
    runtime, scenario = _seed_review_case(
        tmp_path, "CASE-20260701-REVIEW-CONSUMER-FLAGS"
    )
    case_id = scenario["case"]["case_id"]
    result = save_investigation_review_artifact(runtime, case_id)
    review = _load_review_json(result)
    mutation(review)
    with pytest.raises(InvestigationReviewConsumerError):
        project_investigation_review_for_consumption(
            review,
            expected_case_id=case_id,
            current_evidence_ids={
                item["evidence_id"] for item in list_evidence(runtime, case_id)
            },
        )


def test_review_consumer_projection_rejects_secret_and_verifier_detects_tamper(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "review-consumer-secret")
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-TAMPER")
    case_id = scenario["case"]["case_id"]
    result = save_investigation_review_artifact(runtime, case_id)
    review = _load_review_json(result)
    review["review_id"] = "MiniMax_API_KEY=review-consumer-secret"
    with pytest.raises(InvestigationReviewConsumerError):
        project_investigation_review_for_consumption(
            review,
            expected_case_id=case_id,
            current_evidence_ids={
                item["evidence_id"] for item in list_evidence(runtime, case_id)
            },
            secret_values=("review-consumer-secret",),
        )

    clean_review = _load_review_json(result)
    projection = project_investigation_review_for_consumption(
        clean_review,
        expected_case_id=case_id,
        current_evidence_ids={
            item["evidence_id"] for item in list_evidence(runtime, case_id)
        },
    )
    projection["artifact_refs"][0]["sha256"] = "0" * 64
    with pytest.raises(InvestigationReviewConsumerError):
        verify_investigation_review_consumer_artifacts(
            runtime,
            projection,
            expected_case_id=case_id,
        )


def test_review_consumer_verifier_rejects_post_projection_semantic_tamper(tmp_path):
    runtime, scenario = _seed_review_case(
        tmp_path, "CASE-20260701-REVIEW-CONSUMER-FLAG-TAMPER"
    )
    case_id = scenario["case"]["case_id"]
    result = save_investigation_review_artifact(runtime, case_id)
    projection = project_investigation_review_for_consumption(
        _load_review_json(result),
        expected_case_id=case_id,
        current_evidence_ids={
            item["evidence_id"] for item in list_evidence(runtime, case_id)
        },
    )
    projection["artifact_refs"][0]["confirmed_fact"] = True
    with pytest.raises(InvestigationReviewConsumerError):
        verify_investigation_review_consumer_artifacts(
            runtime,
            projection,
            expected_case_id=case_id,
        )


def test_review_consumer_verifier_rejects_missing_nested_artifact(tmp_path):
    runtime, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-CONSUMER-MISSING")
    case_id = scenario["case"]["case_id"]
    result = save_investigation_review_artifact(runtime, case_id)
    review = _load_review_json(result)
    projection = project_investigation_review_for_consumption(
        review,
        expected_case_id=case_id,
        current_evidence_ids={
            item["evidence_id"] for item in list_evidence(runtime, case_id)
        },
    )
    artifact_path = runtime.abs_from_rel(projection["artifact_refs"][0]["rel_path"])
    artifact_path.unlink()
    with pytest.raises(InvestigationReviewConsumerError):
        verify_investigation_review_consumer_artifacts(
            runtime,
            projection,
            expected_case_id=case_id,
        )
