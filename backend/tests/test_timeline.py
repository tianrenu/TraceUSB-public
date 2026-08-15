from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.db.models import CommandRecord
from app.db.session import create_session
from app.main import app
from app.services.case_status import build_case_status
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.persistence_analysis import analyze_persistence
from app.services.scenarios import load_builtin_scenario
from app.services.timeline import build_case_timeline
from app.services.triage_correlation import correlate_triage
from app.services.windows_events import parse_windows_event_evidence


SCENARIO_DIR = (
    Path(__file__).resolve().parents[2] / "samples" / "scenarios" / "multi-hop-trace-001"
)
EVENT_FIXTURE = SCENARIO_DIR / "14_windows_security_events.json"


def _load_timeline_case(tmp_path: Path, case_id: str = "CASE-20260628-timeline"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    return runtime, scenario


def test_timeline_merges_records_and_commit_audits(tmp_path: Path):
    runtime, scenario = _load_timeline_case(tmp_path)
    case_id = scenario["case"]["case_id"]
    analyze_persistence(runtime, case_id, commit=True)
    correlate_triage(runtime, case_id, commit=True)

    timeline = build_case_timeline(runtime, case_id)

    assert timeline["case_id"] == case_id
    assert timeline["total_events"] == len(timeline["events"])
    assert {event["kind"] for event in timeline["events"]} >= {"evidence", "audit"}
    actions = {event["audit_action"] for event in timeline["events"]}
    assert "persistence_analysis.committed" in actions
    assert "triage_correlation.committed" in actions
    assert any(event["evidence_ids"] for event in timeline["events"])


def test_timeline_includes_parsed_windows_event_entries(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-timeline-events",
        name="Timeline Events",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    timeline = build_case_timeline(runtime, workspace.case_id)
    event_entries = [
        event for event in timeline["events"] if event["kind"] == "windows_event"
    ]
    evidence_entry = next(
        event for event in timeline["events"] if event["ref_id"] == evidence.evidence_id
    )

    assert len(event_entries) == 3
    assert event_entries[0]["time_source"] == "event_level"
    assert event_entries[0]["event_id"] == 4625
    assert event_entries[0]["evidence_ids"] == [evidence.evidence_id]
    assert event_entries[0]["ts"] != evidence_entry["ts"]
    assert event_entries[0]["rel_path"].endswith(f"{evidence.evidence_id}.events.json")


def test_timeline_filters_windows_event_source_type(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-timeline-eventfilter",
        name="Timeline Event Filter",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    timeline = build_case_timeline(
        runtime,
        workspace.case_id,
        source_types=["windows_event"],
    )

    assert timeline["source_types"] == ["windows_event"]
    assert len(timeline["events"]) == 3
    assert {event["kind"] for event in timeline["events"]} == {"windows_event"}


def test_timeline_is_sorted_and_null_timestamps_sort_last(tmp_path: Path):
    runtime, scenario = _load_timeline_case(tmp_path, "CASE-20260628-timeline-sort")
    case_id = scenario["case"]["case_id"]
    db_path = tmp_path / "cases" / case_id / "case.db"
    with create_session(db_path) as session:
        session.add(
            CommandRecord(
                command_id="CMD-TIMELINE-NULL",
                case_id=case_id,
                command_text="echo null-time",
                shell_type="cmd",
                started_at=None,
                finished_at=None,
                evidence_id="EV-NULL",
            )
        )
        session.commit()

    events = build_case_timeline(runtime, case_id)["events"]
    timestamped = [event["ts"] for event in events if event["ts"]]

    assert timestamped == sorted(timestamped)
    assert events[-1]["ref_id"] == "CMD-TIMELINE-NULL"


def test_timeline_filters_and_limits_after_sorting(tmp_path: Path):
    runtime, scenario = _load_timeline_case(tmp_path, "CASE-20260628-timeline-filter")

    timeline = build_case_timeline(
        runtime,
        scenario["case"]["case_id"],
        source_types=["audit"],
        limit=2,
    )

    assert len(timeline["events"]) == 2
    assert timeline["source_types"] == ["audit"]
    assert {event["kind"] for event in timeline["events"]} == {"audit"}
    assert [event["sort_index"] for event in timeline["events"]] == [0, 1]


def test_timeline_call_is_read_only(tmp_path: Path):
    runtime, scenario = _load_timeline_case(tmp_path, "CASE-20260628-timeline-readonly")
    case_id = scenario["case"]["case_id"]
    before = build_case_status(runtime, case_id)["summary_counts"]

    build_case_timeline(runtime, case_id)

    after = build_case_status(runtime, case_id)["summary_counts"]
    assert after == before


def test_case_created_audit_appears_for_new_case(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-timeline-empty",
        name="Empty Timeline",
        customer_name="Synthetic Lab",
    )

    timeline = build_case_timeline(runtime, workspace.case_id)

    assert len(timeline["events"]) == 1
    assert timeline["events"][0]["kind"] == "audit"
    assert timeline["events"][0]["audit_action"] == "case.created"


def test_timeline_api_contract_and_errors(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": "CASE-20260628-timeline-api",
            "case_name": "Timeline API",
            "customer_name": "Synthetic Lab",
        },
    )

    response = client.get(
        "/api/cases/CASE-20260628-timeline-api/timeline",
        params={"source_types": "evidence,audit", "limit": 3},
    )
    missing = client.get("/api/cases/CASE-20260628-missing/timeline")
    invalid_filter = client.get(
        "/api/cases/CASE-20260628-timeline-api/timeline",
        params={"source_types": "evidence,unknown"},
    )

    assert response.status_code == 200
    assert len(response.json()["events"]) == 3
    assert {event["kind"] for event in response.json()["events"]}.issubset(
        {"evidence", "audit"}
    )
    assert missing.status_code == 404
    assert invalid_filter.status_code == 400


def test_timeline_api_does_not_expose_minimax_key(tmp_path: Path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": "CASE-20260628-timeline-nokey",
            "case_name": "Timeline No Key",
            "customer_name": "Synthetic Lab",
        },
    )

    response = client.get("/api/cases/CASE-20260628-timeline-nokey/timeline")

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
