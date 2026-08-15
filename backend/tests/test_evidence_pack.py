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
from app.services.ai_context import save_agent_loop_context
from app.services.cases import create_case_workspace
from app.services.evidence_pack import retrieve_evidence_pack
from app.services.log_import import import_pasted_text
from app.services.scenarios import load_builtin_scenario


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-001"


def _load_scenario(runtime, case_id: str):
    return load_builtin_scenario(
        runtime=runtime,
        scenario_id="multi-hop-trace-001",
        scenario_dir=SCENARIO_DIR,
        case_id=case_id,
        case_name="Evidence Pack Scenario",
        customer_name="Synthetic Lab",
    )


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


def _retrieved_material(payload: dict) -> str:
    return json.dumps(
        {"results": payload["results"], "warnings": payload["warnings"]},
        ensure_ascii=False,
    )


def test_evidence_pack_retrieves_ioc_with_evidence_ref_and_is_deterministic(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case_id = "CASE-20260701-epack"
    _load_scenario(runtime, case_id)
    before = _row_counts(runtime, case_id)

    first = retrieve_evidence_pack(runtime, case_id, "203.0.113.23", limit=4)
    second = retrieve_evidence_pack(runtime, case_id, "203.0.113.23", limit=4)
    after = _row_counts(runtime, case_id)

    assert first == second
    assert before == after
    assert first["schema_version"] == "traceusb.evidence_pack.v1"
    assert first["case_id"] == case_id
    assert first["query"] == "203.0.113.23"
    assert first["results"]
    assert len(first["results"]) <= 4
    assert first["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
        "writes_graph": False,
        "writes_tasks": False,
        "creates_confirmed_fact": False,
    }
    top = first["results"][0]
    assert top["rank"] == 1
    assert top["score"] > 0
    assert top["source_ref"].startswith("EV-")
    assert top["evidence_ids"]
    assert top["rel_path"].startswith(f"cases/{case_id}/")
    assert "203.0.113.23" in top["snippet"]
    assert "203.0.113.23" in top["matched_terms"]
    assert top["advisory"] is True
    assert top["confirmed_fact"] is False


def test_evidence_pack_skips_credential_artifact_without_echoing_secret(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case = create_case_workspace(
        runtime,
        "CASE-20260701-epack-secret",
        "Secret Hygiene",
        "Synthetic Lab",
    )
    secret_path = runtime.case_dir(case.case_id) / "derived" / "leaked-token.json"
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    secret_path.write_text(
        '{"note":"MiniMax_API_KEY=should-not-return"}',
        encoding="utf-8",
    )

    payload = retrieve_evidence_pack(runtime, case.case_id, "should-not-return")
    retrieved_material = _retrieved_material(payload)

    assert payload["results"] == []
    assert "should-not-return" not in retrieved_material
    assert any("credential" in warning.lower() for warning in payload["warnings"])


def test_evidence_pack_skips_credential_evidence_without_echoing_secret(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case = create_case_workspace(
        runtime,
        "CASE-20260701-epack-evsecret",
        "Evidence Secret Hygiene",
        "Synthetic Lab",
    )
    import_pasted_text(
        runtime,
        case.case_id,
        "operator note MiniMax_API_KEY=evidence-secret-value",
        "generic_log",
        filename="operator-note.txt",
    )

    payload = retrieve_evidence_pack(runtime, case.case_id, "evidence-secret-value")
    retrieved_material = _retrieved_material(payload)

    assert payload["results"] == []
    assert "evidence-secret-value" not in retrieved_material
    assert any("credential" in warning.lower() for warning in payload["warnings"])


def test_evidence_pack_skips_credential_command_without_echoing_secret(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case = create_case_workspace(
        runtime,
        "CASE-20260701-epack-cmdsecret",
        "Command Secret Hygiene",
        "Synthetic Lab",
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        session.add(
            CommandRecord(
                command_id="CMD-20260701-SECRET",
                case_id=case.case_id,
                command_text="echo MiniMax_API_KEY=command-secret-value",
                shell_type="cmd",
                evidence_id="EV-20260701-SECRET",
            )
        )
        session.commit()

    payload = retrieve_evidence_pack(runtime, case.case_id, "command-secret-value")
    retrieved_material = _retrieved_material(payload)

    assert payload["results"] == []
    assert "command-secret-value" not in retrieved_material
    assert any("credential" in warning.lower() for warning in payload["warnings"])


def test_evidence_pack_skips_credential_ai_context_without_echoing_secret(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case = create_case_workspace(
        runtime,
        "CASE-20260701-epack-aisecret",
        "AI Context Secret Hygiene",
        "Synthetic Lab",
    )
    save_agent_loop_context(
        runtime,
        {
            "case_id": case.case_id,
            "objective": "recover context",
            "status": "stopped",
            "max_steps": 1,
            "steps": [],
            "summary": "MiniMax_API_KEY=ai-context-secret-value",
            "progress_note": "AI context carries sensitive config",
            "evidence_ids": [],
        },
    )

    payload = retrieve_evidence_pack(runtime, case.case_id, "ai-context-secret-value")
    retrieved_material = _retrieved_material(payload)

    assert payload["results"] == []
    assert "ai-context-secret-value" not in retrieved_material
    assert any("credential" in warning.lower() for warning in payload["warnings"])


def test_evidence_pack_api_returns_results_and_missing_case_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case_id = "CASE-20260701-epack-api"
    _load_scenario(runtime, case_id)
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{case_id}/evidence-pack/retrieve",
        json={"query": "203.0.113.23", "limit": 3, "snippet_chars": 500},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["results"]
    assert len(payload["results"]) <= 3
    assert payload["snippet_chars"] == 500

    missing = client.post(
        "/api/cases/CASE-20260701-missing/evidence-pack/retrieve",
        json={"query": "203.0.113.23"},
    )
    assert missing.status_code == 404
