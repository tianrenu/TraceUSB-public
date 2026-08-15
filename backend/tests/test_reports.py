from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.persistence_analysis import analyze_persistence
from app.services.reports import build_final_report_draft_markdown
from app.services.reports import save_progress_note_artifact
from app.services.reports import save_final_report_draft_artifact
from app.services.scenarios import load_builtin_scenario
from app.services.windows_events import parse_windows_event_evidence


SCENARIO_DIR = (
    Path(__file__).resolve().parents[2] / "samples" / "scenarios" / "multi-hop-trace-001"
)
EVENT_FIXTURE = SCENARIO_DIR / "14_windows_security_events.json"


def _load_report_case(tmp_path: Path, case_id: str = "CASE-20260628-final-report"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)
    return runtime, scenario


def _section(markdown: str, heading: str, next_heading: str) -> str:
    start = markdown.index(heading)
    end = markdown.index(next_heading, start)
    return markdown[start:end]


def test_save_progress_note_artifact_writes_markdown_and_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260626-report",
        "Report Case",
        "Trace Lab",
    )

    result = save_progress_note_artifact(runtime, workspace.case_id)

    assert result["case_id"] == workspace.case_id
    assert result["markdown"].startswith("# AI 阶段推进记录")
    assert result["rel_path"].startswith(
        f"cases/{workspace.case_id}/reports/progress-notes/"
    )
    output_path = Path(result["abs_path"])
    assert output_path.is_file()
    assert output_path.read_text(encoding="utf-8") == result["markdown"]
    assert len(result["sha256"]) == 64
    assert result["audit"]["action_type"] == "report.progress_note.saved"
    assert result["audit"]["audit_id"]

    audits = list_audit_events(runtime, workspace.case_id)
    saved_events = [
        event for event in audits if event["action_type"] == "report.progress_note.saved"
    ]
    assert len(saved_events) == 1
    assert saved_events[0]["details"]["rel_path"] == result["rel_path"]
    assert saved_events[0]["details"]["sha256"] == result["sha256"]


def test_progress_note_artifact_api_returns_paths_and_markdown(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    case_id = "CASE-20260626-report-api"
    created = client.post(
        "/api/cases",
        json={
            "case_id": case_id,
            "name": "Report API",
            "customer_name": "Trace Lab",
        },
    )
    assert created.status_code == 200

    response = client.post(f"/api/cases/{case_id}/reports/progress-note")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == case_id
    assert payload["markdown"].startswith("# AI 阶段推进记录")
    assert payload["rel_path"].startswith(f"cases/{case_id}/reports/progress-notes/")
    assert Path(payload["abs_path"]).is_file()
    assert payload["audit"]["action_type"] == "report.progress_note.saved"
    assert payload["audit"]["audit_id"]


def test_progress_note_artifact_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260626-report-missing/reports/progress-note")

    assert response.status_code == 404


def test_save_final_report_draft_writes_markdown_audit_and_evidence_gated_facts(tmp_path):
    runtime, scenario = _load_report_case(tmp_path)
    case_id = scenario["case"]["case_id"]

    result = save_final_report_draft_artifact(runtime, case_id)

    markdown = result["markdown"]
    assert result["case_id"] == case_id
    assert markdown.startswith("# TraceUSB 最终报告草稿")
    assert "## Incident Overview" in markdown
    assert "## Confirmed Facts" in markdown
    assert "## Investigation Timeline Summary" in markdown
    assert "## Graph Findings / Attack Path Draft" in markdown
    assert "## Command & Collection Summary" in markdown
    assert "## Open Blockers / Missing Information" in markdown
    assert "## Unconfirmed Risks / Hypotheses" in markdown
    assert "## Evidence Appendix" in markdown
    assert result["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    output_path = Path(result["abs_path"])
    assert output_path.is_file()
    assert output_path.read_text(encoding="utf-8") == markdown
    assert len(result["sha256"]) == 64
    assert result["audit"]["action_type"] == "report.final_draft.saved"
    assert result["audit"]["audit_id"]

    confirmed = _section(markdown, "## Confirmed Facts", "## Investigation Timeline Summary")
    fact_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]
    assert fact_lines
    assert all("EV-" in line for line in fact_lines)
    assert "FinanceUpdater" not in confirmed
    assert "EDGE-PERSIST-" in markdown

    hypotheses = _section(markdown, "## Unconfirmed Risks / Hypotheses", "## Evidence Appendix")
    assert "未经证实" in hypotheses or "假设 / 待验证" in hypotheses

    appendix = _section(markdown, "## Evidence Appendix", "\n<!-- end-of-report -->")
    first_evidence = scenario["evidence"][0]
    assert first_evidence["evidence_id"] in appendix
    assert first_evidence["sha256"] in appendix
    assert first_evidence["stored_rel_path"] in appendix

    audits = list_audit_events(runtime, case_id)
    saved_events = [
        event for event in audits if event["action_type"] == "report.final_draft.saved"
    ]
    assert len(saved_events) == 1
    assert saved_events[0]["details"]["rel_path"] == result["rel_path"]
    assert saved_events[0]["details"]["sha256"] == result["sha256"]


def test_final_report_full_variant_adds_v2_metadata_side_effects_and_audit(tmp_path):
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260702-report-polish-full")
    case_id = scenario["case"]["case_id"]

    result = save_final_report_draft_artifact(runtime, case_id, variant="full")

    markdown = result["markdown"]
    assert result["schema_version"] == "traceusb.final_report.v2"
    assert result["variant"] == "full"
    assert result["report_id"].startswith("RPT-")
    assert result["side_effects"]["calls_llm"] is False
    assert result["side_effects"]["renders_images"] is False
    assert "## Report Metadata" in markdown
    assert "## Executive Summary" in markdown
    assert "DRAFT - 待人工复核" in markdown
    assert "Report ID:" in markdown
    assert "Variant: `full`" in markdown
    assert "Confirmed Facts require Evidence ID" in markdown
    assert "No image rendering" in markdown

    confirmed = _section(markdown, "## Confirmed Facts", "## Investigation Timeline Summary")
    fact_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]
    assert fact_lines
    assert all("EV-" in line for line in fact_lines)

    audits = list_audit_events(runtime, case_id)
    saved_event = [
        event for event in audits if event["action_type"] == "report.final_draft.saved"
    ][0]
    assert saved_event["details"]["schema_version"] == "traceusb.final_report.v2"
    assert saved_event["details"]["report_id"] == result["report_id"]
    assert saved_event["details"]["variant"] == "full"
    assert saved_event["details"]["format"] == "markdown"
    assert saved_event["details"]["delivery_authority_schema_version"] == (
        "traceusb.final_report_delivery_authority.v1"
    )
    assert saved_event["details"]["claim_authority_digest"] == result[
        "claim_authority_digest"
    ]
    assert saved_event["details"]["verified_claim_count"] == result[
        "verified_claim_count"
    ]
    assert saved_event["details"]["evidence_ref_count"] == result["evidence_ref_count"]


def test_final_report_brief_variant_is_shorter_and_keeps_evidence_gating(tmp_path):
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260702-report-polish-brief")
    case_id = scenario["case"]["case_id"]

    full = save_final_report_draft_artifact(runtime, case_id, variant="full")
    brief = save_final_report_draft_artifact(runtime, case_id, variant="brief")

    assert brief["schema_version"] == "traceusb.final_report.v2"
    assert brief["variant"] == "brief"
    assert "Variant: `brief`" in brief["markdown"]
    assert "## Report Metadata" in brief["markdown"]
    assert "## Executive Summary" in brief["markdown"]
    assert "## Graph Findings / Attack Path Draft" not in brief["markdown"]
    assert len(brief["markdown"]) < len(full["markdown"])

    confirmed = _section(brief["markdown"], "## Confirmed Facts", "## Investigation Timeline Summary")
    fact_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]
    assert fact_lines
    assert all("EV-" in line for line in fact_lines)
    assert "FinanceUpdater" not in confirmed


def test_final_report_invalid_variant_api_returns_400(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, scenario = _load_report_case(tmp_path, "CASE-20260702-report-polish-invalid")
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{scenario['case']['case_id']}/reports/final-draft?variant=poster"
    )

    assert response.status_code == 400
    assert "variant" in response.text
    assert "MiniMax_API_KEY" not in response.text


def test_final_report_includes_windows_event_observations_without_confirming_attack(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-report-events",
        name="Report Events",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    markdown = build_final_report_draft_markdown(runtime, workspace.case_id)

    assert "Windows Event 4625 observed in Security." in markdown
    assert evidence.evidence_id in markdown
    assert "confirmed brute force" not in markdown.lower()
    assert "确认暴力破解" not in markdown


def test_final_report_draft_api_returns_paths_and_does_not_expose_minimax_key(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "final-report-secret-value")
    _, scenario = _load_report_case(tmp_path, "CASE-20260628-final-report-api")
    case_id = scenario["case"]["case_id"]
    client = TestClient(app)

    response = client.post(f"/api/cases/{case_id}/reports/final-draft")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == case_id
    assert payload["markdown"].startswith("# TraceUSB 最终报告草稿")
    assert payload["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    assert Path(payload["abs_path"]).is_file()
    assert payload["audit"]["action_type"] == "report.final_draft.saved"
    assert payload["audit"]["audit_id"]
    assert "MiniMax_API_KEY" not in response.text
    assert "final-report-secret-value" not in response.text


def test_final_report_draft_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post(
        "/api/cases/CASE-20260628-final-report-missing/reports/final-draft"
    )

    assert response.status_code == 404


def test_final_report_draft_sparse_case_renders_required_sections(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260628-final-report-sparse",
        "Sparse Report",
        "Trace Lab",
    )

    result = save_final_report_draft_artifact(runtime, workspace.case_id)

    assert "# TraceUSB 最终报告草稿" in result["markdown"]
    assert "## Confirmed Facts" in result["markdown"]
    assert "暂无已确认事实。" in result["markdown"]
    assert "## Evidence Appendix" in result["markdown"]
