from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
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
from app.services.scenarios import load_builtin_scenario
from app.services.traceability import build_edge_traceability, build_evidence_traceability
from app.services.triage_correlation import correlate_triage


SCENARIO_DIR = (
    Path(__file__).resolve().parents[2] / "samples" / "scenarios" / "multi-hop-trace-001"
)


def _load_correlated_case(tmp_path: Path, case_id: str = "CASE-20260628-trace"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    result = correlate_triage(runtime, case_id, commit=True)
    edge_id = next(
        edge_id
        for edge_id in result["created_edge_ids"]
        if edge_id.startswith("EDGE-CORR-HOST-IOC")
    )
    return runtime, scenario, result, edge_id


def _row_counts(case_dir: Path) -> dict[str, int]:
    with create_session(case_dir / "case.db") as session:
        return {
            "nodes": len(session.exec(select(GraphNodeRecord)).all()),
            "edges": len(session.exec(select(GraphEdgeRecord)).all()),
            "evidence": len(session.exec(select(EvidenceRecord)).all()),
            "commands": len(session.exec(select(CommandRecord)).all()),
            "tasks": len(session.exec(select(TaskRecord)).all()),
            "audit": len(session.exec(select(AuditEventRecord)).all()),
        }


def test_edge_traceability_returns_supporting_chain_and_explanation(tmp_path: Path):
    runtime, scenario, _, edge_id = _load_correlated_case(tmp_path)

    trace = build_edge_traceability(runtime, scenario["case"]["case_id"], edge_id)

    assert trace["case_id"] == scenario["case"]["case_id"]
    assert trace["anchor"] == {"type": "edge", "id": edge_id}
    assert trace["edge"]["edge_id"] == edge_id
    assert trace["source_node"]["node_id"] == trace["edge"]["source_node_id"]
    assert trace["target_node"]["node_id"] == trace["edge"]["target_node_id"]
    assert trace["supporting_evidence"]
    assert all(item["evidence_id"] for item in trace["supporting_evidence"])
    assert all(item["sha256"] for item in trace["supporting_evidence"])
    assert all(item["stored_rel_path"] for item in trace["supporting_evidence"])
    assert any(
        item["evidence_id"] == "EV-20260628-0007"
        for item in trace["supporting_evidence"]
    )
    assert any(
        event["action_type"] == "triage_correlation.committed"
        for event in trace["audit_events"]
    )
    assert trace["confirmed_facts"]
    assert trace["hypotheses"] == []
    assert edge_id in trace["deterministic_explanation"]
    assert "Evidence" in trace["deterministic_explanation"]


def test_evidence_traceability_returns_related_edges_and_audit(tmp_path: Path):
    runtime, scenario, _, _ = _load_correlated_case(tmp_path)

    trace = build_evidence_traceability(
        runtime,
        scenario["case"]["case_id"],
        "EV-20260628-0007",
    )

    assert trace["anchor"] == {"type": "evidence", "id": "EV-20260628-0007"}
    assert trace["evidence"]["evidence_id"] == "EV-20260628-0007"
    assert any(edge["edge_id"].startswith("EDGE-CORR-") for edge in trace["related_edges"])
    assert any(
        event["action_type"] == "triage_correlation.committed"
        for event in trace["audit_events"]
    )
    assert trace["confirmed_facts"]
    assert isinstance(trace["hypotheses"], list)
    assert "EV-20260628-0007" in trace["deterministic_explanation"]


def test_traceability_reads_do_not_write_case_db(tmp_path: Path):
    runtime, scenario, _, edge_id = _load_correlated_case(
        tmp_path, "CASE-20260628-readonly"
    )
    case_dir = Path(scenario["case"]["case_dir_abs"])
    before = _row_counts(case_dir)

    build_edge_traceability(runtime, scenario["case"]["case_id"], edge_id)
    build_evidence_traceability(
        runtime, scenario["case"]["case_id"], "EV-20260628-0007"
    )

    assert _row_counts(case_dir) == before


def test_evidence_less_edge_is_hypothesis_not_confirmed_fact(tmp_path: Path):
    runtime, scenario, _, _ = _load_correlated_case(
        tmp_path, "CASE-20260628-hypothesis"
    )
    case_id = scenario["case"]["case_id"]
    case_dir = Path(scenario["case"]["case_dir_abs"])
    with create_session(case_dir / "case.db") as session:
        session.add(
            GraphEdgeRecord(
                edge_id="EDGE-HYPOTHESIS-NO-EVIDENCE",
                case_id=case_id,
                source_node_id="NODE-HOSTNAME",
                target_node_id="NODE-IOC-203-0-113-23",
                edge_type="hypothesis_requires_evidence",
                evidence_id=None,
            )
        )
        session.commit()

    trace = build_edge_traceability(runtime, case_id, "EDGE-HYPOTHESIS-NO-EVIDENCE")

    assert trace["supporting_evidence"]
    assert any(item["type"] == "edge_without_evidence" for item in trace["hypotheses"])
    assert not any(
        fact.get("type") == "edge_confirmed_by_evidence"
        for fact in trace["confirmed_facts"]
    )


def test_traceability_api_returns_404s_and_never_exposes_secret(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "traceability-secret-value")
    runtime, scenario, _, edge_id = _load_correlated_case(
        tmp_path, "CASE-20260628-api"
    )
    client = TestClient(app)

    edge_response = client.get(
        f"/api/cases/{scenario['case']['case_id']}/traceability/edges/{edge_id}"
    )
    missing_edge = client.get(
        f"/api/cases/{scenario['case']['case_id']}/traceability/edges/EDGE-MISSING"
    )
    missing_evidence = client.get(
        f"/api/cases/{scenario['case']['case_id']}/traceability/evidence/EV-MISSING"
    )

    assert runtime.traceusb_home == tmp_path
    assert edge_response.status_code == 200
    assert missing_edge.status_code == 404
    assert missing_evidence.status_code == 404
    assert "MiniMax_API_KEY" not in edge_response.text
    assert "traceability-secret-value" not in edge_response.text
