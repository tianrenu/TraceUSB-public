import json
from hashlib import sha256
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, EvidenceRecord, GraphEdgeRecord, GraphNodeRecord
from app.db.session import create_session
from app.main import app
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.persistence_analysis import (
    PersistenceAnalysisNotFound,
    analyze_persistence,
    analyze_persistence_scoped,
)
from app.services.scenarios import load_builtin_scenario


SCENARIO_DIR = (
    Path(__file__).resolve().parents[2] / "samples" / "scenarios" / "multi-hop-trace-001"
)


def _load_persistence_case(tmp_path: Path, case_id: str = "CASE-20260628-persist"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    return runtime, scenario


def _row_counts(case_dir: Path) -> dict[str, int]:
    with create_session(case_dir / "case.db") as session:
        return {
            "nodes": len(session.exec(select(GraphNodeRecord)).all()),
            "edges": len(session.exec(select(GraphEdgeRecord)).all()),
            "evidence": len(session.exec(select(EvidenceRecord)).all()),
            "audit": len(session.exec(select(AuditEventRecord)).all()),
        }


def _persistence_edges(case_dir: Path) -> list[GraphEdgeRecord]:
    with create_session(case_dir / "case.db") as session:
        return [
            edge
            for edge in session.exec(select(GraphEdgeRecord).order_by(GraphEdgeRecord.edge_id)).all()
            if edge.edge_id.startswith("EDGE-PERSIST-")
        ]


def test_builtin_scenario_imports_persistence_fixture_evidence(tmp_path: Path):
    _, scenario = _load_persistence_case(tmp_path)

    evidence_by_file = {item["original_filename"]: item for item in scenario["evidence"]}

    assert evidence_by_file["10_windows_services.json"]["evidence_id"] == "EV-20260628-0010"
    assert evidence_by_file["11_windows_startup_commands.json"]["evidence_id"] == "EV-20260628-0011"
    assert evidence_by_file["12_windows_run_keys.txt"]["evidence_id"] == "EV-20260628-0012"
    assert evidence_by_file["13_windows_scheduled_tasks.csv"]["evidence_id"] == "EV-20260628-0013"


def test_persistence_preview_separates_matches_hypotheses_and_no_writes(tmp_path: Path):
    runtime, scenario = _load_persistence_case(tmp_path, "CASE-20260628-preview")
    case_dir = Path(scenario["case"]["case_dir_abs"])
    before = _row_counts(case_dir)

    result = analyze_persistence(runtime, scenario["case"]["case_id"], commit=False)

    assert result["committed"] is False
    assert result["matches"]
    assert any(match["matched_value"] == "203.0.113.23" for match in result["matches"])
    assert any(match["matched_value"].lower() == "svhost.exe" for match in result["matches"])
    assert result["hypotheses"]
    assert any(
        hypothesis["type"] == "heuristic_suspicious_persistence"
        for hypothesis in result["hypotheses"]
    )
    assert isinstance(result["blockers"], list)
    assert _row_counts(case_dir) == before


def test_persistence_commit_writes_confirmed_edges_idempotently(tmp_path: Path):
    runtime, scenario = _load_persistence_case(tmp_path, "CASE-20260628-commit")
    case_dir = Path(scenario["case"]["case_dir_abs"])

    first = analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)
    after_first = _persistence_edges(case_dir)
    second = analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)
    after_second = _persistence_edges(case_dir)

    assert first["committed"] is True
    assert first["audit_id"]
    assert first["created_edge_ids"]
    assert all(edge.edge_id.startswith("EDGE-PERSIST-") for edge in after_first)
    assert all(edge.evidence_id for edge in after_first)
    assert {edge.edge_id for edge in after_second} == {edge.edge_id for edge in after_first}
    assert set(second["created_edge_ids"]) == set(first["created_edge_ids"])


def test_persistence_heuristic_does_not_become_confirmed_edge(tmp_path: Path):
    runtime, scenario = _load_persistence_case(tmp_path, "CASE-20260628-heuristic")
    case_dir = Path(scenario["case"]["case_dir_abs"])

    result = analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)

    assert any("FinanceUpdater" in item["message"] for item in result["hypotheses"])
    assert not any(
        "FINANCEUPDATER" in edge.edge_id.upper() for edge in _persistence_edges(case_dir)
    )


def test_persistence_evidence_does_not_self_seed_known_ioc(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(runtime, "CASE-20260628-selfseed", "Self Seed", "Lab")
    import_evidence_path(
        runtime,
        workspace.case_id,
        SCENARIO_DIR / "12_windows_run_keys.txt",
        "windows_run_keys",
    )

    result = analyze_persistence(runtime, workspace.case_id, commit=True)

    assert result["committed"] is False
    assert result["matches"] == []
    assert _persistence_edges(workspace.case_dir_abs) == []
    assert any(item["type"] == "no_confirmed_persistence_match" for item in result["blockers"])


def test_persistence_analysis_api_and_secret_non_exposure(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "persistence-secret-value")
    runtime, scenario = _load_persistence_case(tmp_path, "CASE-20260628-api")
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{scenario['case']['case_id']}/persistence-analysis",
        json={"commit": True},
    )
    missing = client.post(
        "/api/cases/CASE-20260628-missing/persistence-analysis",
        json={"commit": False},
    )

    assert runtime.traceusb_home == tmp_path
    assert response.status_code == 200
    assert response.json()["committed"] is True
    assert missing.status_code == 404
    assert "MiniMax_API_KEY" not in response.text
    assert "persistence-secret-value" not in response.text


def test_scoped_persistence_analysis_uses_only_requested_evidence_and_query_hints(
    tmp_path: Path,
    monkeypatch,
):
    runtime, scenario = _load_persistence_case(tmp_path, "CASE-20260628-scoped")
    case_id = scenario["case"]["case_id"]
    case_dir = Path(scenario["case"]["case_dir_abs"])
    before = _row_counts(case_dir)

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("scoped Runtime persistence analysis must not read Graph/Command")

    monkeypatch.setattr("app.services.persistence_analysis.read_graph", fail_if_called)
    monkeypatch.setattr("app.services.persistence_analysis.list_commands", fail_if_called)

    result = analyze_persistence_scoped(
        runtime,
        case_id,
        evidence_ids=(
            "EV-20260628-0010",
            "EV-20260628-0012",
            "EV-20260628-0013",
        ),
        indicator_hints=(
            {
                "indicator_id": "ioc-1",
                "kind": "ipv4",
                "value": "203.0.113.23",
            },
            {
                "indicator_id": "proc-1",
                "kind": "process_name",
                "value": "svhost.exe",
            },
        ),
    )

    assert result["requested_evidence_ids"] == [
        "EV-20260628-0010",
        "EV-20260628-0012",
        "EV-20260628-0013",
    ]
    assert result["consumed_evidence_ids"] == [
        "EV-20260628-0010",
        "EV-20260628-0012",
        "EV-20260628-0013",
    ]
    assert {item["indicator_id"] for item in result["matches"]} == {
        "ioc-1",
        "proc-1",
    }
    assert result["hypotheses"]
    assert all(item["advisory"] is True for item in result["matches"])
    assert all(item["confirmed_fact"] is False for item in result["hypotheses"])
    assert all(item["record_anchor"]["record_index"] >= 1 for item in result["matches"])
    assert all(item["scan_complete"] is True for item in result["coverage"])
    task_anchors = [
        item["record_anchor"]
        for item in result["hypotheses"]
        if item["record_anchor"]["persistence_kind"] == "scheduled_task"
    ]
    assert any(item["entry_name"] == "CacheUpdate" for item in task_anchors)
    serialized = json.dumps(result)
    for forbidden in (
        '"raw"',
        '"command"',
        '"user"',
        '"path"',
        "finance01",
        "HKCU\\\\Software",
        "\\\\Finance\\\\CacheUpdate",
    ):
        assert forbidden not in serialized
    assert _row_counts(case_dir) == before


def test_scoped_persistence_analysis_rejects_invalid_scope_and_indicators(
    tmp_path: Path,
):
    runtime, scenario = _load_persistence_case(tmp_path, "CASE-20260628-scope-gates")
    case_id = scenario["case"]["case_id"]

    with pytest.raises(ValueError, match="unique"):
        analyze_persistence_scoped(
            runtime,
            case_id,
            evidence_ids=("EV-20260628-0010", "EV-20260628-0010"),
        )
    with pytest.raises(ValueError, match="source type"):
        analyze_persistence_scoped(
            runtime,
            case_id,
            evidence_ids=("EV-20260628-0002",),
        )
    with pytest.raises(PersistenceAnalysisNotFound, match="unavailable"):
        analyze_persistence_scoped(
            runtime,
            case_id,
            evidence_ids=("EV-MISSING",),
        )
    for hint in (
        {"indicator_id": "bad-ip", "kind": "ipv4", "value": "203.0.113.023"},
        {"indicator_id": "bad-domain", "kind": "domain", "value": "EXAMPLE.COM"},
        {
            "indicator_id": "bad-process",
            "kind": "process_name",
            "value": r"C:\Temp\evil.exe",
        },
        {"indicator_id": "bad-sha", "kind": "sha256", "value": "A" * 64},
    ):
        with pytest.raises(ValueError, match="canonical"):
            analyze_persistence_scoped(
                runtime,
                case_id,
                evidence_ids=("EV-20260628-0010",),
                indicator_hints=(hint,),
            )


def test_scoped_persistence_analysis_reports_byte_and_record_limits(
    tmp_path: Path,
    monkeypatch,
):
    runtime, scenario = _load_persistence_case(tmp_path, "CASE-20260628-bounds")
    case_id = scenario["case"]["case_id"]

    monkeypatch.setattr(
        "app.services.persistence_analysis.MAX_RUNTIME_RECORDS_PER_EVIDENCE",
        1,
    )
    record_limited = analyze_persistence_scoped(
        runtime,
        case_id,
        evidence_ids=("EV-20260628-0010",),
    )
    assert record_limited["coverage"][0]["record_truncated"] is True
    assert record_limited["coverage"][0]["parsed_record_count"] == 1
    assert record_limited["coverage"][0]["scan_complete"] is False
    assert "record_limit_reached" in record_limited["coverage"][0]["limitations"]

    monkeypatch.setattr(
        "app.services.persistence_analysis.MAX_RUNTIME_BYTES_PER_EVIDENCE",
        64,
    )
    byte_limited = analyze_persistence_scoped(
        runtime,
        case_id,
        evidence_ids=("EV-20260628-0010",),
    )
    assert byte_limited["coverage"][0]["byte_truncated"] is True
    assert byte_limited["coverage"][0]["parser_status"] == "blocked"
    assert byte_limited["coverage"][0]["scan_complete"] is False
    assert any(
        item["type"] == "persistence_parse_failed"
        for item in byte_limited["blockers"]
    )


def test_scoped_persistence_analysis_invalid_utf8_fails_closed(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260628-invalid-utf8",
        "Invalid UTF8",
        "Lab",
    )
    source = tmp_path / "invalid-run-keys.txt"
    source.write_text(
        "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\n",
        encoding="utf-8",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        source,
        "windows_run_keys",
    )
    invalid_bytes = b"\xff\xfe\x00\x01"
    stored_path = Path(evidence.stored_abs_path)
    stored_path.write_bytes(invalid_bytes)
    with create_session(workspace.case_dir_abs / "case.db") as session:
        record = session.get(EvidenceRecord, evidence.evidence_id)
        assert record is not None
        record.sha256 = sha256(invalid_bytes).hexdigest()
        record.size = len(invalid_bytes)
        session.add(record)
        session.commit()

    with pytest.raises(UnicodeDecodeError):
        analyze_persistence_scoped(
            runtime,
            workspace.case_id,
            evidence_ids=(evidence.evidence_id,),
        )


def test_scoped_persistence_analysis_accepts_canonical_wmi_observations(
    tmp_path: Path,
) -> None:
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260729-wmi-persistence",
        "WMI Persistence",
        "Synthetic Lab",
    )
    source = tmp_path / "wmi_persistence.json"
    source.write_text(
        json.dumps(
            [
                {
                    "Kind": "consumer",
                    "Namespace": "root\\subscription",
                    "Name": "SyntheticConsumer",
                    "ConsumerType": "CommandLineEventConsumer",
                    "Query": "",
                    "QueryLanguage": "",
                    "EventNamespace": "",
                    "CommandLineTemplate": (
                        "C:\\Users\\analyst\\AppData\\Roaming\\consumer.exe"
                    ),
                    "ExecutablePath": (
                        "C:\\Users\\analyst\\AppData\\Roaming\\consumer.exe"
                    ),
                    "ScriptingEngine": "",
                    "ScriptText": "",
                    "FilterRef": "",
                    "ConsumerRef": "",
                }
            ]
        ),
        encoding="utf-8",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        source,
        "windows_wmi_persistence",
    )

    result = analyze_persistence_scoped(
        runtime,
        workspace.case_id,
        evidence_ids=(evidence.evidence_id,),
        indicator_hints=(
            {
                "indicator_id": "proc-wmi",
                "kind": "process_name",
                "value": "consumer.exe",
            },
        ),
    )

    assert result["consumed_evidence_ids"] == [evidence.evidence_id]
    assert result["coverage"][0]["source_type"] == (
        "windows_wmi_persistence"
    )
    assert result["coverage"][0]["parser_status"] == "parsed"
    assert result["matches"][0]["indicator_id"] == "proc-wmi"
    assert result["matches"][0]["confirmed_fact"] is False
    assert result["matches"][0]["record_anchor"]["persistence_kind"] == (
        "wmi_event_consumer"
    )
    assert result["hypotheses"][0]["confirmed_fact"] is False
    serialized = json.dumps(result)
    assert '"raw"' not in serialized
    assert "CommandLineTemplate" not in serialized
