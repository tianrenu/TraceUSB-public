import hashlib
import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

import app.services.web_log_analysis as web_log_analysis_module
from app.core.paths import RuntimePaths
from app.main import app
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.cases import create_case_workspace
from app.services.log_import import import_pasted_text
from app.services.timeline import build_case_timeline
from app.services.web_log_analysis import (
    analyze_web_logs,
    analyze_web_logs_scoped,
)


WEB_LOG = """203.0.113.45 - - [24/Jun/2026:02:14:31 +0000] "GET /../../etc/passwd HTTP/1.1" 404 512 "-" "curl/8.0"
203.0.113.45 - - [24/Jun/2026:02:14:40 +0000] "GET /wp-login.php HTTP/1.1" 404 321 "-" "curl/8.0"
203.0.113.45 - - [24/Jun/2026:02:14:50 +0000] "GET /phpmyadmin HTTP/1.1" 404 321 "-" "curl/8.0"
203.0.113.45 - - [24/Jun/2026:02:15:00 +0000] "GET /.env HTTP/1.1" 403 128 "-" "curl/8.0"
203.0.113.45 - - [24/Jun/2026:02:15:10 +0000] "GET /admin.php HTTP/1.1" 404 256 "-" "curl/8.0"
198.51.100.10 - - [24/Jun/2026:02:16:00 +0000] "GET /index.html HTTP/1.1" 200 2048 "-" "Mozilla/5.0"
"""

AUTH_LOG = """Jun 24 02:15:05 web01 sshd[1234]: Failed password for root from 203.0.113.45 port 51234 ssh2
Jun 24 02:15:35 web01 sshd[1235]: Failed password for admin from 203.0.113.45 port 51235 ssh2
Jun 24 02:16:05 web01 sshd[1236]: Failed password for test from 203.0.113.45 port 51236 ssh2
Jun 24 02:17:05 web01 sshd[1237]: Accepted password for deploy from 198.51.100.10 port 51237 ssh2
"""


def _seed_web_log_case(tmp_path: Path, case_id: str = "CASE-20260701-WEBLOG"):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        case_id,
        "Web Log Analysis Case",
        "Synthetic Lab",
    )
    web_evidence = import_pasted_text(
        runtime,
        workspace.case_id,
        WEB_LOG,
        "web_log",
        filename="access.log",
    )
    auth_evidence = import_pasted_text(
        runtime,
        workspace.case_id,
        AUTH_LOG,
        "auth_log",
        filename="auth.log",
    )
    return runtime, workspace, web_evidence, auth_evidence


def test_web_log_analysis_preview_detects_advisory_findings_without_side_effects(
    tmp_path,
):
    runtime, workspace, web_evidence, auth_evidence = _seed_web_log_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    commands_before = deepcopy(list_commands(runtime, workspace.case_id))
    evidence_before = deepcopy(list_evidence(runtime, workspace.case_id))
    audits_before = deepcopy(list_audit_events(runtime, workspace.case_id))

    result = analyze_web_logs(
        runtime,
        workspace.case_id,
        commit=False,
        assume_year=2026,
    )

    assert result["schema_version"] == "traceusb.web_log_analysis.v1"
    assert result["case_id"] == workspace.case_id
    assert result["commit"] is False
    assert result["summary"]["web_event_count"] == 6
    assert result["summary"]["auth_event_count"] == 4
    assert result["summary"]["finding_count"] >= 3
    assert {event["evidence_id"] for event in result["web_events"]} == {
        web_evidence.evidence_id
    }
    assert {event["evidence_id"] for event in result["auth_events"]} == {
        auth_evidence.evidence_id
    }

    finding_kinds = {item["kind"] for item in result["findings"]}
    assert {"suspicious_uri", "http_error_burst", "auth_failure_burst"}.issubset(
        finding_kinds
    )
    assert any(
        item["kind"] == "suspicious_uri" and item["source_ip"] == "203.0.113.45"
        for item in result["findings"]
    )
    assert any(
        item["kind"] == "auth_failure_burst" and item["source_ip"] == "203.0.113.45"
        for item in result["findings"]
    )
    assert any(
        item["hypothesis_type"] == "web_auth_candidate_path"
        and item["source_ip"] == "203.0.113.45"
        for item in result["correlations"]
    )
    assert all(item["advisory"] is True for item in result["findings"])
    assert all(item["confirmed_fact"] is False for item in result["findings"])
    assert all(item["advisory"] is True for item in result["correlations"])
    assert all(item["confirmed_fact"] is False for item in result["correlations"])
    assert all(item["confirmed_fact"] is False for item in result["hypotheses"])
    assert result["artifact"] is None
    assert result["audit"] is None
    assert result["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "writes_graph": False,
        "writes_tasks": False,
        "writes_commands": False,
        "writes_evidence": False,
        "calls_llm": False,
        "executes_commands": False,
        "creates_confirmed_fact": False,
    }

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    assert list_evidence(runtime, workspace.case_id) == evidence_before
    assert list_audit_events(runtime, workspace.case_id) == audits_before


def test_web_log_analysis_scoped_reads_only_requested_evidence_with_coverage(
    tmp_path,
):
    runtime, workspace, web_evidence, auth_evidence = _seed_web_log_case(tmp_path)

    result = analyze_web_logs_scoped(
        runtime,
        workspace.case_id,
        evidence_ids=(web_evidence.evidence_id,),
    )

    assert result["commit"] is False
    assert result["summary"]["input_evidence_count"] == 1
    assert result["summary"]["web_event_count"] == 6
    assert result["summary"]["auth_event_count"] == 0
    assert result["coverage"] == [
        {
            "evidence_id": web_evidence.evidence_id,
            "source_type": "web_log",
            "byte_size": len(WEB_LOG.encode("utf-8")),
            "bytes_read": len(WEB_LOG.encode("utf-8")),
            "byte_truncated": False,
            "lines_scanned": 6,
            "line_truncated": False,
            "parsed_event_count": 6,
            "skipped_line_count": 0,
            "scan_complete": True,
            "limitations": [],
        }
    ]
    assert auth_evidence.evidence_id not in {
        item["evidence_id"] for item in result["web_events"]
    }


def test_web_log_analysis_scoped_requires_year_and_rejects_invalid_scope(tmp_path):
    runtime, workspace, web_evidence, auth_evidence = _seed_web_log_case(tmp_path)
    other = import_pasted_text(
        runtime,
        workspace.case_id,
        "customer supplied note",
        "customer_note",
        filename="note.txt",
    )

    with pytest.raises(ValueError, match="assume_year is required"):
        analyze_web_logs_scoped(
            runtime,
            workspace.case_id,
            evidence_ids=(auth_evidence.evidence_id,),
        )
    with pytest.raises(ValueError, match="not web_log or auth_log"):
        analyze_web_logs_scoped(
            runtime,
            workspace.case_id,
            evidence_ids=(other.evidence_id,),
            assume_year=2026,
        )
    with pytest.raises(ValueError, match="unique"):
        analyze_web_logs_scoped(
            runtime,
            workspace.case_id,
            evidence_ids=(web_evidence.evidence_id, web_evidence.evidence_id),
        )
    with pytest.raises(FileNotFoundError, match="unavailable"):
        analyze_web_logs_scoped(
            runtime,
            workspace.case_id,
            evidence_ids=("EV-MISSING",),
        )


def test_web_log_analysis_scoped_bounds_bytes_and_drops_partial_final_line(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        web_log_analysis_module,
        "MAX_RUNTIME_BYTES_PER_EVIDENCE",
        180,
    )
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260726-WEB-BOUND",
        "Web Runtime Bound",
        "Synthetic Lab",
    )
    first = (
        '203.0.113.45 - - [24/Jun/2026:02:14:31 +0000] '
        '"GET /../../etc/passwd HTTP/1.1" 404 512 "-" "curl/8.0"\n'
    )
    partial = (
        '198.51.100.10 - - [24/Jun/2026:02:16:00 +0000] '
        '"GET /index.html HTTP/1.1" 200 2048 "-" "Mozilla/5.0"\n'
    )
    evidence = import_pasted_text(
        runtime,
        workspace.case_id,
        first + partial * 20,
        "web_log",
        filename="bounded-access.log",
    )

    result = analyze_web_logs_scoped(
        runtime,
        workspace.case_id,
        evidence_ids=(evidence.evidence_id,),
    )

    coverage = result["coverage"][0]
    assert coverage["byte_truncated"] is True
    assert coverage["scan_complete"] is False
    assert coverage["limitations"] == ["byte_limit_reached"]
    assert coverage["lines_scanned"] == 1
    assert coverage["parsed_event_count"] == 1
    assert result["summary"]["web_event_count"] == 1


def test_web_log_analysis_scoped_invalid_utf8_fails_closed(tmp_path):
    runtime, workspace, web_evidence, _ = _seed_web_log_case(tmp_path)
    evidence_row = next(
        item
        for item in list_evidence(runtime, workspace.case_id)
        if item["evidence_id"] == web_evidence.evidence_id
    )
    Path(evidence_row["stored_abs_path"]).write_bytes(b"\xff\xfeinvalid")

    with pytest.raises(UnicodeDecodeError):
        analyze_web_logs_scoped(
            runtime,
            workspace.case_id,
            evidence_ids=(web_evidence.evidence_id,),
        )


def test_web_log_analysis_commit_writes_artifact_audit_only(tmp_path):
    runtime, workspace, _, _ = _seed_web_log_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    commands_before = deepcopy(list_commands(runtime, workspace.case_id))
    evidence_before = deepcopy(list_evidence(runtime, workspace.case_id))

    result = analyze_web_logs(
        runtime,
        workspace.case_id,
        commit=True,
        assume_year=2026,
    )

    assert result["commit"] is True
    assert result["artifact"]["rel_path"].startswith(
        f"cases/{workspace.case_id}/derived/web-log-analysis/"
    )
    assert len(result["artifact"]["sha256"]) == 64
    assert result["audit"]["action_type"] == "web_log_analysis.committed"
    artifact_path = Path(result["artifact"]["abs_path"])
    assert artifact_path.is_file()

    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert artifact["schema_version"] == "traceusb.web_log_analysis.v1"
    assert artifact["case_id"] == workspace.case_id
    assert artifact["findings"][0]["advisory"] is True
    assert all(item["confirmed_fact"] is False for item in artifact["findings"])
    assert all(item["confirmed_fact"] is False for item in artifact["correlations"])
    assert "artifact" not in artifact
    assert "audit" not in artifact
    artifact_sha256 = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    assert result["artifact"]["sha256"] == artifact_sha256

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    assert list_evidence(runtime, workspace.case_id) == evidence_before
    audits = list_audit_events(runtime, workspace.case_id)
    committed = [
        item for item in audits if item["action_type"] == "web_log_analysis.committed"
    ]
    assert len(committed) == 1
    assert committed[0]["details"]["artifact_rel_path"] == result["artifact"]["rel_path"]
    assert committed[0]["details"]["artifact_sha256"] == artifact_sha256


def test_web_log_analysis_repeat_commit_creates_distinct_artifacts(
    tmp_path,
    monkeypatch,
):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 7, 1, 0, 0, 0, tzinfo=tz)

    monkeypatch.setattr("app.services.web_log_analysis.datetime", FixedDateTime)
    runtime, workspace, _, _ = _seed_web_log_case(tmp_path)

    first = analyze_web_logs(
        runtime,
        workspace.case_id,
        commit=True,
        assume_year=2026,
    )
    second = analyze_web_logs(
        runtime,
        workspace.case_id,
        commit=True,
        assume_year=2026,
    )

    assert first["artifact"]["rel_path"] != second["artifact"]["rel_path"]
    assert Path(first["artifact"]["abs_path"]).is_file()
    assert Path(second["artifact"]["abs_path"]).is_file()
    audits = [
        item
        for item in list_audit_events(runtime, workspace.case_id)
        if item["action_type"] == "web_log_analysis.committed"
    ]
    assert len(audits) == 2
    assert {item["details"]["artifact_rel_path"] for item in audits} == {
        first["artifact"]["rel_path"],
        second["artifact"]["rel_path"],
    }


def test_web_log_analysis_api_preview_commit_and_timeline(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    secret = "web-log-analysis-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime, workspace, _, _ = _seed_web_log_case(
        tmp_path,
        case_id="CASE-20260701-WEBLOG-API",
    )
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    commands_before = deepcopy(list_commands(runtime, workspace.case_id))
    client = TestClient(app)

    preview = client.post(
        f"/api/cases/{workspace.case_id}/web-log-analysis",
        json={"commit": False, "assume_year": 2026},
    )
    commit = client.post(
        f"/api/cases/{workspace.case_id}/web-log-analysis",
        json={"commit": True, "assume_year": 2026},
    )
    timeline = client.get(
        f"/api/cases/{workspace.case_id}/timeline",
        params={"source_types": "web_event"},
    )

    assert preview.status_code == 200
    assert commit.status_code == 200
    assert timeline.status_code == 200
    assert preview.json()["artifact"] is None
    assert commit.json()["artifact"]["rel_path"].startswith(
        f"cases/{workspace.case_id}/derived/web-log-analysis/"
    )
    assert "MiniMax_API_KEY" not in preview.text + commit.text + timeline.text
    assert secret not in preview.text + commit.text + timeline.text

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_commands(runtime, workspace.case_id) == commands_before

    web_events = timeline.json()["events"]
    assert timeline.json()["source_types"] == ["web_event"]
    assert web_events
    assert {event["kind"] for event in web_events} == {"web_event"}
    assert all(event["time_source"] == "event_level" for event in web_events)
    assert any("EV-" in ",".join(event["evidence_ids"]) for event in web_events)
    assert any(event["severity"] == "warning" for event in web_events)
    assert all("compromise" not in event["title"].lower() for event in web_events)


def test_web_log_analysis_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260701-MISSING/web-log-analysis")

    assert response.status_code == 404


def test_committed_web_log_analysis_artifact_feeds_timeline_service(tmp_path):
    runtime, workspace, web_evidence, _ = _seed_web_log_case(tmp_path)
    analyze_web_logs(runtime, workspace.case_id, commit=True, assume_year=2026)

    timeline = build_case_timeline(
        runtime,
        workspace.case_id,
        source_types=["web_event"],
    )

    assert timeline["source_types"] == ["web_event"]
    assert timeline["events"]
    first = timeline["events"][0]
    assert first["kind"] == "web_event"
    assert first["source_type"] == "web_event"
    assert first["time_source"] == "event_level"
    assert web_evidence.evidence_id in {
        evidence_id for event in timeline["events"] for evidence_id in event["evidence_ids"]
    }
    assert first["rel_path"].startswith(
        f"cases/{workspace.case_id}/derived/web-log-analysis/"
    )
