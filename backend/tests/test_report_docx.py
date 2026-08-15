from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree

from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import CommandRecord, EvidenceRecord, GraphEdgeRecord, GraphNodeRecord, TaskRecord
from app.db.session import create_session
from app.main import app
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.persistence_analysis import analyze_persistence
from app.services.reports import (
    build_final_report_draft_markdown,
    save_final_report_draft_docx_artifact,
)
from app.services.scenarios import load_builtin_scenario
from app.services.windows_events import parse_windows_event_evidence


ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = ROOT / "samples" / "scenarios" / "multi-hop-trace-001"
EVENT_FIXTURE = SCENARIO_DIR / "14_windows_security_events.json"


def _load_report_case(tmp_path: Path, case_id: str = "CASE-20260628-docx"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)
    return runtime, scenario


def _docx_required_names(path: Path) -> set[str]:
    with zipfile.ZipFile(path) as archive:
        return set(archive.namelist())


def _docx_document_xml(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return archive.read("word/document.xml").decode("utf-8")


def _docx_text(path: Path) -> str:
    xml_text = _docx_document_xml(path)
    root = ElementTree.fromstring(xml_text)
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    return "\n".join(node.text or "" for node in root.findall(".//w:t", namespace))


def _section(markdown: str, heading: str, next_heading: str) -> str:
    start = markdown.index(heading)
    end = markdown.index(next_heading, start)
    return markdown[start:end]


def _record_counts(db_path: Path) -> dict[str, int]:
    with create_session(db_path) as session:
        return {
            "evidence": len(session.exec(select(EvidenceRecord)).all()),
            "commands": len(session.exec(select(CommandRecord)).all()),
            "tasks": len(session.exec(select(TaskRecord)).all()),
            "nodes": len(session.exec(select(GraphNodeRecord)).all()),
            "edges": len(session.exec(select(GraphEdgeRecord)).all()),
        }


def test_save_final_report_docx_writes_ooxml_artifact_and_audit(tmp_path: Path):
    runtime, scenario = _load_report_case(tmp_path)
    case_id = scenario["case"]["case_id"]

    result = save_final_report_draft_docx_artifact(runtime, case_id)

    output_path = Path(result["abs_path"])
    names = _docx_required_names(output_path)
    document_xml = _docx_document_xml(output_path)
    text = _docx_text(output_path)
    audits = list_audit_events(runtime, case_id)
    saved_events = [
        event for event in audits if event["action_type"] == "report.final_draft_docx.saved"
    ]

    assert result["case_id"] == case_id
    assert result["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    assert result["rel_path"].endswith(".docx")
    assert output_path.is_file()
    assert len(result["sha256"]) == 64
    assert result["size"] == output_path.stat().st_size
    assert result["audit"]["action_type"] == "report.final_draft_docx.saved"
    assert result["audit"]["audit_id"]
    assert "[Content_Types].xml" in names
    assert "_rels/.rels" in names
    assert "docProps/core.xml" in names
    assert "docProps/app.xml" in names
    assert "word/document.xml" in names
    assert "word/styles.xml" in names
    ElementTree.fromstring(document_xml)
    assert "TraceUSB 最终报告草稿" in text
    assert "Incident Overview" in text
    assert "Confirmed Facts" in text
    assert "Investigation Timeline Summary" in text
    assert "Evidence Appendix" in text
    assert "EV-" in text
    assert scenario["evidence"][0]["sha256"] in text
    assert len(saved_events) == 1
    assert saved_events[0]["details"]["rel_path"] == result["rel_path"]
    assert saved_events[0]["details"]["sha256"] == result["sha256"]
    assert saved_events[0]["details"]["format"] == "docx"
    assert saved_events[0]["details"]["source"] == "deterministic_final_report_draft"
    assert saved_events[0]["details"]["claim_authority_digest"] == result[
        "claim_authority_digest"
    ]
    assert saved_events[0]["details"]["delivery_authority_schema_version"] == (
        "traceusb.final_report_delivery_authority.v1"
    )


def test_final_report_docx_matches_markdown_evidence_gating(tmp_path: Path):
    runtime, _ = _load_report_case(tmp_path, "CASE-20260628-docx-gating")
    case_id = "CASE-20260628-docx-gating"

    markdown = build_final_report_draft_markdown(runtime, case_id)
    result = save_final_report_draft_docx_artifact(runtime, case_id)
    text = _docx_text(Path(result["abs_path"]))
    confirmed = _section(markdown, "## Confirmed Facts", "## Investigation Timeline Summary")
    confirmed_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]

    assert confirmed_lines
    assert all("EV-" in line for line in confirmed_lines)
    assert "EV-" in text
    assert "FinanceUpdater" not in confirmed
    assert "FinanceUpdater" not in text.split("Unconfirmed Risks / Hypotheses")[0]


def test_final_report_docx_brief_variant_carries_metadata_and_evidence(tmp_path: Path):
    runtime, _ = _load_report_case(tmp_path, "CASE-20260702-docx-brief")

    result = save_final_report_draft_docx_artifact(
        runtime,
        "CASE-20260702-docx-brief",
        variant="brief",
    )
    text = _docx_text(Path(result["abs_path"]))

    assert result["schema_version"] == "traceusb.final_report.v2"
    assert result["variant"] == "brief"
    assert result["report_id"].startswith("RPT-")
    assert result["side_effects"]["renders_images"] is False
    assert "Report Metadata" in text
    assert "Variant: brief" in text or "Variant: `brief`" in text
    assert "Executive Summary" in text
    assert "Graph Findings / Attack Path Draft" not in text
    assert "EV-" in text


def test_final_report_docx_includes_windows_event_observation_without_confirming_attack(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-docx-events",
        name="DOCX Events",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    result = save_final_report_draft_docx_artifact(runtime, workspace.case_id)
    text = _docx_text(Path(result["abs_path"]))

    assert "Windows Event 4625 observed in Security." in text
    assert evidence.evidence_id in text
    assert "confirmed brute force" not in text.lower()
    assert "确认暴力破解" not in text


def test_final_report_docx_does_not_create_case_records(tmp_path: Path):
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260628-docx-nomutate")
    case_id = scenario["case"]["case_id"]
    db_path = tmp_path / "cases" / case_id / "case.db"
    before = _record_counts(db_path)

    save_final_report_draft_docx_artifact(runtime, case_id)

    after = _record_counts(db_path)
    assert after == before


def test_final_report_docx_api_returns_paths_and_does_not_expose_minimax_key(
    tmp_path: Path,
    monkeypatch,
):
    secret_key = "docx-report-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    _runtime, scenario = _load_report_case(tmp_path, "CASE-20260628-docx-api")
    case_id = scenario["case"]["case_id"]
    client = TestClient(app)

    response = client.post(f"/api/cases/{case_id}/reports/final-draft/docx")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == case_id
    assert payload["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    assert payload["rel_path"].endswith(".docx")
    assert Path(payload["abs_path"]).is_file()
    assert len(payload["sha256"]) == 64
    assert payload["size"] > 0
    assert payload["audit"]["action_type"] == "report.final_draft_docx.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert secret_key not in response.text


def test_final_report_docx_api_missing_case_returns_404(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260628-docx-missing/reports/final-draft/docx")

    assert response.status_code == 404


def test_final_report_docx_sparse_case_is_readable(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260628-docx-sparse",
        "Sparse DOCX",
        "Trace Lab",
    )

    result = save_final_report_draft_docx_artifact(runtime, workspace.case_id)
    text = _docx_text(Path(result["abs_path"]))

    assert "TraceUSB 最终报告草稿" in text
    assert "Confirmed Facts" in text
    assert "暂无已确认事实。" in text
    assert "Evidence Appendix" in text
