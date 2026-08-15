from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from app.api.settings import resolve_runtime_paths
from app.db.models import (
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    TaskRecord,
)
from app.db.session import create_session
from app.main import app
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence
from app.services.evidence_search import search_evidence
from app.services.log_import import import_evidence_path
from app.services.scenarios import load_builtin_scenario


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-001"


def _row_counts(runtime, case_id: str) -> dict[str, int]:
    db_path = runtime.case_dir(case_id) / "case.db"
    with create_session(db_path) as session:
        return {
            "evidence": len(session.exec(select(EvidenceRecord)).all()),
            "commands": len(session.exec(select(CommandRecord)).all()),
            "tasks": len(session.exec(select(TaskRecord)).all()),
            "nodes": len(session.exec(select(GraphNodeRecord)).all()),
            "edges": len(session.exec(select(GraphEdgeRecord)).all()),
            "audit": len(session.exec(select(AuditEventRecord)).all()),
        }


def _load_scenario(runtime, case_id: str = "CASE-20260628-search"):
    return load_builtin_scenario(
        runtime=runtime,
        scenario_id="multi-hop-trace-001",
        scenario_dir=SCENARIO_DIR,
        case_id=case_id,
        case_name="Evidence Search Scenario",
        customer_name="Synthetic Lab",
    )


def test_search_evidence_finds_raw_ioc_with_snippet(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    _load_scenario(runtime)

    payload = search_evidence(runtime, "CASE-20260628-search", "203.0.113.23")

    assert payload["query"] == "203.0.113.23"
    assert payload["total_matched_evidence"] >= 1
    firewall = next(
        item for item in payload["results"] if item["source_type"] == "firewall_log"
    )
    assert "raw_content" in firewall["matched_fields"]
    assert firewall["snippets"]
    assert firewall["snippets"][0]["source"] == "raw_content"
    assert firewall["snippets"][0]["line"] >= 1
    assert "203.0.113.23" in firewall["snippets"][0]["text"]
    assert firewall["stored_rel_path"].startswith("cases/CASE-20260628-search/")
    assert Path(firewall["stored_abs_path"]).is_file()


def test_search_evidence_finds_ioc_summary_notes(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case = create_case_workspace(
        runtime,
        "CASE-20260628-searchnotes",
        "Search Notes",
        "Synthetic Lab",
    )
    source = tmp_path / "ioc-note.log"
    source.write_text(
        "beacon to https://c2.example.net/a.exe from 10.0.0.5",
        encoding="utf-8",
    )
    imported = import_evidence_path(runtime, case.case_id, source, "generic_log")

    payload = search_evidence(runtime, case.case_id, "c2.example.net")

    assert payload["total_matched_evidence"] == 1
    result = payload["results"][0]
    assert result["evidence_id"] == imported.evidence_id
    assert "ioc_summary" in result["matched_fields"]
    assert "raw_content" in result["matched_fields"]


def test_search_evidence_filters_source_type_and_limits_results(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    _load_scenario(runtime, "CASE-20260628-searchfilter")

    payload = search_evidence(
        runtime,
        "CASE-20260628-searchfilter",
        "EV-20260628",
        source_type="firewall_log",
        limit=1,
    )

    assert payload["source_type"] == "firewall_log"
    assert len(payload["results"]) == 1
    assert payload["results"][0]["source_type"] == "firewall_log"
    assert payload["truncated"] is False

    broad = search_evidence(
        runtime,
        "CASE-20260628-searchfilter",
        "EV-20260628",
        limit=2,
    )
    assert len(broad["results"]) == 2
    assert broad["truncated"] is True


def test_search_evidence_reports_oversized_and_missing_files(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case = create_case_workspace(
        runtime,
        "CASE-20260628-searchskip",
        "Search Skip",
        "Synthetic Lab",
    )
    oversized = tmp_path / "oversized.log"
    oversized.write_text("oversized needle\n", encoding="utf-8")
    imported = import_file_as_evidence(
        runtime, case.case_id, oversized, "generic_log", sequence=1
    )

    db_path = runtime.case_dir(case.case_id) / "case.db"
    with create_session(db_path) as session:
        record = session.get(EvidenceRecord, imported.evidence_id)
        assert record is not None
        record.size = 2 * 1024 * 1024 + 1
        session.add(record)
        session.commit()

    payload = search_evidence(runtime, case.case_id, "oversized")
    assert payload["results"][0]["skipped_reason"] == "file_too_large"
    assert payload["scan_summary"]["evidence_skipped"] == 1
    assert payload["scan_summary"]["skipped_details"][0]["reason"] == "file_too_large"

    Path(imported.stored_abs_path).unlink()
    missing = search_evidence(runtime, case.case_id, "EV-20260628")
    assert any(
        item["reason"] == "file_missing"
        for item in missing["scan_summary"]["skipped_details"]
    )


def test_search_evidence_is_read_only_and_secret_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "evidence-search-secret-value")
    runtime = resolve_runtime_paths()
    _load_scenario(runtime, "CASE-20260628-searchreadonly")
    before = _row_counts(runtime, "CASE-20260628-searchreadonly")

    payload = search_evidence(runtime, "CASE-20260628-searchreadonly", "203.0.113.23")
    after = _row_counts(runtime, "CASE-20260628-searchreadonly")

    assert before == after
    assert "evidence-search-secret-value" not in json.dumps(payload, ensure_ascii=False)


def test_search_evidence_api_and_missing_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    _load_scenario(runtime, "CASE-20260628-searchapi")
    client = TestClient(app)

    response = client.get(
        "/api/cases/CASE-20260628-searchapi/evidence/search",
        params={"q": "203.0.113.23", "source_type": "firewall_log"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == "CASE-20260628-searchapi"
    assert payload["results"]
    assert payload["results"][0]["source_type"] == "firewall_log"

    missing = client.get(
        "/api/cases/CASE-20260628-missing/evidence/search",
        params={"q": "203.0.113.23"},
    )
    assert missing.status_code == 404
