from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import CreateRuntimeRun
from app.services.agent_mcp_sessions import AgentMcpSessionRegistry
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.case_findings import build_case_findings
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.mission_control import build_case_mission
from app.services.runtime_event_projector import RuntimeEventProjector


CASE_ID = "CASE-20260801-FINDINGS"
THREAD_ID = "thread-case-findings"
TURN_ID = "turn-case-findings"
RUNTIME_ID = "runtime-case-findings"


def _runtime_metadata(call_id: str) -> dict[str, object]:
    return {
        "threadId": THREAD_ID,
        "x-codex-turn-metadata": {
            "thread_id": THREAD_ID,
            "turn_id": TURN_ID,
            "model": "traceusb-findings-test",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _setup(tmp_path: Path, case_id: str = CASE_ID):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    workspace = create_case_workspace(runtime, case_id, "Findings", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=case_id, goal="Validate Findings projection")
    )
    lease = store.acquire_runtime_owner(case_id, run.run_id, str(uuid4()), owner_observed_pid=4242)
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Investigate current Case",
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_ID,
        allowed_tools={"case_status_read", "claim_propose"},
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, workspace, store, run, bridge, grant


def _call(bridge, grant, tool_name: str, arguments: dict[str, object], call_id: str):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_ID,
        tool_name=tool_name,
        arguments=arguments,
        runtime_metadata=_runtime_metadata(call_id),
    )


def _semantic_finding(evidence_id: str) -> dict[str, object]:
    return {
        "finding_category": "negative_observation",
        "disposition": "no_hit_observed",
        "coverage": {
            "time_range": {
                "start": "2026-08-01T10:00:00Z",
                "end": "2026-08-01T10:05:00Z",
            },
            "data_source_evidence_ids": [evidence_id],
            "targets": ["203.0.113.181:443"],
            "query_or_method": "Exact IOC search over bounded synthetic Evidence.",
            "collection_position": "NAT inside interface",
            "known_limitations": ["The bounded window cannot prove historical absence."],
        },
    }


def _prepare_claims(tmp_path: Path):
    runtime, workspace, store, run, bridge, grant = _setup(tmp_path)
    source_file = tmp_path / "bulletin.txt"
    source_file.write_text("synthetic IOC observed\n", encoding="utf-8")
    evidence = import_file_as_evidence(runtime, workspace.case_id, source_file, "bulletin", 1)
    source = _call(bridge, grant, "case_status_read", {}, "call-source")
    assert evidence.evidence_id in source.evidence_refs
    confirmed = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "目标 IOC 在有界采集窗口内未命中。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source"],
            "finding": _semantic_finding(evidence.evidence_id),
        },
        "call-confirmed",
    )
    hypothesis = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "该 IOC 可能与待核实活动相关。",
            "requested_classification": "hypothesis",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source"],
        },
        "call-hypothesis",
    )
    return runtime, workspace, store, run, evidence, confirmed, hypothesis


def test_findings_empty_case_is_deterministic_read_only(tmp_path: Path):
    runtime, workspace, *_ = _setup(tmp_path)

    first = build_case_findings(runtime, workspace.case_id)
    second = build_case_findings(runtime, workspace.case_id)

    assert first == second
    assert first["schema_version"] == "traceusb.case_findings.v1"
    assert first["findings"] == []
    assert first["summary"]["confirmed_count"] == 0
    assert first["warnings"] == []
    assert first["confirmed_fact"] is False
    assert first["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }


def test_findings_expose_semantic_confirmed_and_advisory_hypothesis(tmp_path: Path):
    runtime, workspace, *_rest = _prepare_claims(tmp_path)

    payload = build_case_findings(runtime, workspace.case_id)

    assert payload["summary"] == {
        "total": 2,
        "confirmed_count": 1,
        "advisory_count": 1,
        "semantic_count": 1,
        "legacy_count": 1,
        "invalid_count": 0,
        "by_category": {"negative_observation": 1},
        "by_disposition": {"no_hit_observed": 1},
    }
    confirmed = next(item for item in payload["findings"] if item["confirmed_fact"])
    hypothesis = next(item for item in payload["findings"] if item["advisory"])
    assert confirmed["finding"]["finding_category"] == "negative_observation"
    assert confirmed["report_surface"] == "negative_observations"
    assert confirmed["report_eligible"] is True
    assert confirmed["authority"]["case_id"] == workspace.case_id
    assert confirmed["evidence_refs"]
    assert hypothesis["finding"] is None
    assert hypothesis["report_surface"] == "advisory_hypotheses"
    assert hypothesis["report_eligible"] is False
    assert hypothesis["confirmed_fact"] is False
    mission = build_case_mission(runtime, workspace.case_id)
    assert mission["coverage"]["verified_claim_count"] == payload["summary"]["confirmed_count"]


def test_findings_fail_closed_after_evidence_tamper(tmp_path: Path):
    runtime, workspace, _store, _run, evidence, *_rest = _prepare_claims(tmp_path)
    initial = build_case_findings(runtime, workspace.case_id)
    assert initial["summary"]["confirmed_count"] == 1

    Path(evidence.stored_abs_path).write_text("tampered\n", encoding="utf-8")
    payload = build_case_findings(runtime, workspace.case_id)

    assert payload["findings"] == []
    assert payload["summary"]["invalid_count"] == 2
    assert payload["warnings"] == ["case_findings.invalid_claim_authority"]


def test_findings_injected_cross_case_wrapper_is_rejected(tmp_path: Path):
    runtime, workspace, store, _run, _evidence, _confirmed, _hypothesis = _prepare_claims(tmp_path)
    source_payload = build_case_findings(runtime, workspace.case_id)
    assert source_payload["findings"]

    other_case = create_case_workspace(runtime, "CASE-20260801-FINDINGS-OTHER", "Other", "Lab")
    wrappers = []
    for item in source_payload["findings"]:
        authority = item["authority"]
        # Re-load the wrapper from the source Case so the injection path is
        # exercised without trusting the returned JSON as authority.
        from app.services.investigation_claims import verified_claim_projection_from_durable_store

        wrapper = verified_claim_projection_from_durable_store(
            runtime,
            store,
            case_id=workspace.case_id,
            run_id=authority["run_id"],
            tool_call_id=authority["tool_call_id"],
        )
        wrappers.append(wrapper)

    payload = build_case_findings(runtime, other_case.case_id, verified_claims=wrappers)
    assert payload["findings"] == []
    assert payload["summary"]["invalid_count"] == len(wrappers)


def test_findings_api_is_case_bound_and_read_only(tmp_path: Path, monkeypatch):
    runtime, workspace, *_rest = _setup(tmp_path, "CASE-20260801-FINDINGS-API")
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    from fastapi.testclient import TestClient

    from app.main import app

    response = TestClient(app).get(f"/api/cases/{workspace.case_id}/findings")
    assert response.status_code == 200
    assert response.json()["case_id"] == workspace.case_id
    assert response.json()["side_effects"]["writes_case_db"] is False

    missing = TestClient(app).get("/api/cases/CASE-20260801-FINDINGS-MISSING/findings")
    assert missing.status_code == 404
