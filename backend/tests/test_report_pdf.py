from __future__ import annotations

import re
from pathlib import Path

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
from app.services.pdf_writer import write_pdf_report
from app.services.reports import (
    build_final_report_draft_markdown,
    save_final_report_draft_pdf_artifact,
)
from app.services.scenarios import load_builtin_scenario
from app.services.windows_events import parse_windows_event_evidence


ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = ROOT / "samples" / "scenarios" / "multi-hop-trace-001"
EVENT_FIXTURE = SCENARIO_DIR / "14_windows_security_events.json"


def _load_report_case(tmp_path: Path, case_id: str = "CASE-20260628-pdf"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)
    return runtime, scenario


def _pdf_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _pdf_latin_text(path: Path) -> str:
    return _pdf_bytes(path).decode("latin-1", errors="ignore")


def _pdf_drawn_ascii_text(path: Path) -> str:
    """Join uncompressed ReportLab literal strings in drawing order.

    Long table cells can be emitted as adjacent ``Tj`` operations when they
    wrap.  Searching raw PDF bytes for the original cell therefore produces a
    false negative even though every character is visibly present.
    """

    source = _pdf_latin_text(path)
    literals = re.findall(r"\(((?:\\.|[^\\()])*)\)\s*Tj", source)
    return "".join(literals)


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


def test_pdf_table_cell_text_is_bounded_for_long_values():
    from app.services.pdf_writer import _bound_cell_text

    long_value = "x" * 140

    bounded = _bound_cell_text(long_value, max_chars=64)

    assert len(bounded) == 64
    assert bounded.endswith("...[truncated]")


def test_pdf_table_long_cells_are_bounded_with_truncation_marker(tmp_path: Path):
    output_path = tmp_path / "bounded-table.pdf"
    long_cell = "X" * 160

    write_pdf_report(
        output_path,
        {
            "title": "TraceUSB PDF Table Bound Test",
            "sections": [
                {
                    "heading": "Evidence Appendix",
                    "blocks": [
                        {
                            "type": "table",
                            "headers": ["Evidence ID", "Stored Rel Path"],
                            "rows": [["EV-BOUND-0001", long_cell]],
                        }
                    ],
                }
            ],
        },
    )

    pdf_text = _pdf_latin_text(output_path)

    assert "[truncated]" in pdf_text
    assert long_cell not in pdf_text


def test_save_final_report_pdf_writes_artifact_and_audit(tmp_path: Path):
    runtime, scenario = _load_report_case(tmp_path)
    case_id = scenario["case"]["case_id"]

    result = save_final_report_draft_pdf_artifact(runtime, case_id)

    output_path = Path(result["abs_path"])
    pdf_bytes = _pdf_bytes(output_path)
    pdf_text = _pdf_latin_text(output_path)
    audits = list_audit_events(runtime, case_id)
    saved_events = [
        event for event in audits if event["action_type"] == "report.final_draft_pdf.saved"
    ]

    assert result["case_id"] == case_id
    assert result["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    assert result["rel_path"].endswith(".pdf")
    assert output_path.is_file()
    assert len(result["sha256"]) == 64
    assert result["size"] == output_path.stat().st_size
    assert result["audit"]["action_type"] == "report.final_draft_pdf.saved"
    assert result["audit"]["audit_id"]
    assert pdf_bytes.startswith(b"%PDF-")
    assert b"/STSong-Light" in pdf_bytes
    assert "TraceUSB" in pdf_text
    assert "Incident Overview" in pdf_text
    assert "Confirmed Facts" in pdf_text
    assert "Investigation Timeline Summary" in pdf_text
    assert "Evidence Appendix" in pdf_text
    assert "EV-" in pdf_text
    assert scenario["evidence"][0]["sha256"] in _pdf_drawn_ascii_text(
        output_path
    )
    assert len(saved_events) == 1
    assert saved_events[0]["details"]["rel_path"] == result["rel_path"]
    assert saved_events[0]["details"]["sha256"] == result["sha256"]
    assert saved_events[0]["details"]["format"] == "pdf"
    assert saved_events[0]["details"]["source"] == "deterministic_final_report_draft"
    assert saved_events[0]["details"]["claim_authority_digest"] == result[
        "claim_authority_digest"
    ]
    assert saved_events[0]["details"]["delivery_authority_schema_version"] == (
        "traceusb.final_report_delivery_authority.v1"
    )


def test_final_report_pdf_matches_markdown_evidence_gating(tmp_path: Path):
    runtime, _ = _load_report_case(tmp_path, "CASE-20260628-pdf-gating")
    case_id = "CASE-20260628-pdf-gating"

    markdown = build_final_report_draft_markdown(runtime, case_id)
    result = save_final_report_draft_pdf_artifact(runtime, case_id)
    pdf_text = _pdf_latin_text(Path(result["abs_path"]))
    confirmed = _section(markdown, "## Confirmed Facts", "## Investigation Timeline Summary")
    confirmed_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]

    assert confirmed_lines
    assert all("EV-" in line for line in confirmed_lines)
    assert "EV-" in pdf_text
    assert "FinanceUpdater" not in confirmed


def test_final_report_pdf_brief_variant_carries_metadata_and_evidence(tmp_path: Path):
    runtime, _ = _load_report_case(tmp_path, "CASE-20260702-pdf-brief")

    result = save_final_report_draft_pdf_artifact(
        runtime,
        "CASE-20260702-pdf-brief",
        variant="brief",
    )
    pdf_text = _pdf_latin_text(Path(result["abs_path"]))

    assert result["schema_version"] == "traceusb.final_report.v2"
    assert result["variant"] == "brief"
    assert result["report_id"].startswith("RPT-")
    assert result["side_effects"]["calls_llm"] is False
    assert "TraceUSB" in pdf_text
    assert "Report Metadata" in pdf_text
    assert "Executive Summary" in pdf_text
    assert "EV-" in pdf_text


def test_final_report_pdf_includes_windows_event_observation_without_confirming_attack(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-pdf-events",
        name="PDF Events",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    result = save_final_report_draft_pdf_artifact(runtime, workspace.case_id)
    pdf_text = _pdf_latin_text(Path(result["abs_path"]))

    assert "Windows Event 4625" in pdf_text
    assert "observed in Security." in pdf_text
    assert evidence.evidence_id in pdf_text
    assert "confirmed brute force" not in pdf_text.lower()
    assert "确认暴力破解" not in pdf_text


def test_final_report_pdf_does_not_create_case_records(tmp_path: Path):
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260628-pdf-nomutate")
    case_id = scenario["case"]["case_id"]
    db_path = tmp_path / "cases" / case_id / "case.db"
    before = _record_counts(db_path)

    save_final_report_draft_pdf_artifact(runtime, case_id)

    after = _record_counts(db_path)
    assert after == before


def test_final_report_pdf_api_returns_paths_and_does_not_expose_minimax_key(
    tmp_path: Path,
    monkeypatch,
):
    secret_key = "pdf-report-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    _runtime, scenario = _load_report_case(tmp_path, "CASE-20260628-pdf-api")
    case_id = scenario["case"]["case_id"]
    client = TestClient(app)

    response = client.post(f"/api/cases/{case_id}/reports/final-draft/pdf")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == case_id
    assert payload["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    assert payload["rel_path"].endswith(".pdf")
    assert Path(payload["abs_path"]).is_file()
    assert len(payload["sha256"]) == 64
    assert payload["size"] > 0
    assert payload["audit"]["action_type"] == "report.final_draft_pdf.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert secret_key not in response.text


def test_final_report_pdf_api_missing_case_returns_404(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260628-pdf-missing/reports/final-draft/pdf")

    assert response.status_code == 404


def test_final_report_pdf_sparse_case_is_readable(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260628-pdf-sparse",
        "Sparse PDF",
        "Trace Lab",
    )

    result = save_final_report_draft_pdf_artifact(runtime, workspace.case_id)
    pdf_text = _pdf_latin_text(Path(result["abs_path"]))

    assert "TraceUSB" in pdf_text
    assert "Confirmed Facts" in pdf_text
    assert "Evidence Appendix" in pdf_text
