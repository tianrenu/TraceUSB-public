from __future__ import annotations

import zipfile
from xml.etree import ElementTree
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.domain.investigation_claims import FindingCategory, FindingDisposition
from app.domain.investigation_runs import CreateRuntimeRun
from app.main import app
from app.services.agent_mcp_sessions import AgentMcpSessionRegistry
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.case_findings import build_case_findings
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.response_guidance import (
    _ACTION_CATALOG,
    build_response_guidance,
)
from app.services import response_guidance as response_guidance_module
from app.services.reports import (
    build_final_report_draft_markdown,
    save_final_report_draft_docx_artifact,
    save_final_report_draft_pdf_artifact,
)
from app.services.runtime_event_projector import RuntimeEventProjector


def _setup(tmp_path: Path, case_id: str):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    workspace = create_case_workspace(runtime, case_id, "Guidance", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=case_id, goal="Validate response guidance")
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
        user_message="Validate response guidance",
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id="runtime-response-guidance",
        allowed_tools={"case_status_read", "claim_propose"},
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, workspace, bridge, grant


def _runtime_metadata(call_id: str) -> dict[str, object]:
    return {
        "threadId": "thread-response-guidance",
        "x-codex-turn-metadata": {
            "thread_id": "thread-response-guidance",
            "turn_id": "turn-response-guidance",
            "model": "traceusb-response-guidance-test",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _call(bridge, grant, tool_name: str, arguments: dict[str, object], call_id: str):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id="runtime-response-guidance",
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


def _prepare_case(tmp_path: Path, case_id: str = "CASE-20260803-RESPONSE-GUIDANCE"):
    runtime, workspace, bridge, grant = _setup(tmp_path, case_id)
    source_file = tmp_path / "bulletin.txt"
    source_file.write_text("synthetic IOC observed\n", encoding="utf-8")
    evidence = import_file_as_evidence(runtime, workspace.case_id, source_file, "bulletin", 1)
    source = _call(bridge, grant, "case_status_read", {}, "call-source")
    assert evidence.evidence_id in source.evidence_refs
    _call(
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
    _call(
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
    return runtime, workspace, evidence


def test_empty_guidance_is_deterministic_read_only(tmp_path: Path):
    runtime, workspace, *_ = _setup(tmp_path, "CASE-20260803-RESPONSE-EMPTY")

    first = build_response_guidance(runtime, workspace.case_id)
    second = build_response_guidance(runtime, workspace.case_id)

    assert {key: value for key, value in first.items() if key != "observed_at"} == {
        key: value for key, value in second.items() if key != "observed_at"
    }
    assert first["schema_version"] == "traceusb.response_guidance.v1"
    assert first["status"] == "ready"
    assert first["guidance"] == []
    assert first["manual_review"] == []
    assert first["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }


def test_guidance_binds_semantic_claim_and_keeps_hypothesis_manual(tmp_path: Path):
    runtime, workspace, _evidence = _prepare_case(tmp_path)

    payload = build_response_guidance(runtime, workspace.case_id)

    assert payload["status"] == "review_required"
    assert payload["summary"] == {
        "guidance_count": 1,
        "manual_review_count": 1,
        "source_finding_count": 2,
        "confirmed_finding_count": 1,
    }
    item = payload["guidance"][0]
    assert item["action_code"] == "retain_negative_observation_scope"
    assert item["evidence_ids"]
    assert item["coverage"]["data_source_evidence_ids"] == item["evidence_ids"]
    assert item["advisory"] is True
    assert item["confirmed_fact"] is False
    assert item["executed"] is False
    assert item["requires_operator_decision"] is True
    assert payload["manual_review"][0]["reason_code"] == "unconfirmed_or_non_semantic"

    markdown = build_final_report_draft_markdown(runtime, workspace.case_id)
    assert "## Response Guidance / 处置建议" in markdown
    assert "retain_negative_observation_scope" in markdown
    assert "advisory=true, confirmed_fact=false, executed=false" in markdown


def test_action_catalog_covers_every_valid_semantic_disposition():
    expected = {
        (FindingCategory.INCIDENT_ATTRIBUTION.value, disposition.value)
        for disposition in (
            FindingDisposition.ATTRIBUTED,
            FindingDisposition.UNRESOLVED_DUE_EVIDENCE_GAP,
            FindingDisposition.EXCLUDED,
        )
    }
    expected.update(
        {
            (FindingCategory.INDEPENDENT_SECURITY_FINDING.value, disposition.value)
            for disposition in (
                FindingDisposition.CONFIRMED,
                FindingDisposition.SUSPECTED,
            )
        }
    )
    expected.add(
        (
            FindingCategory.NEGATIVE_OBSERVATION.value,
            FindingDisposition.NO_HIT_OBSERVED.value,
        )
    )
    expected.update(
        {
            (FindingCategory.CONTROL_VALIDATION.value, disposition.value)
            for disposition in (
                FindingDisposition.EFFECTIVE_IN_TEST_WINDOW,
                FindingDisposition.INEFFECTIVE_IN_TEST_WINDOW,
                FindingDisposition.INCONCLUSIVE,
            )
        }
    )
    assert expected == set(_ACTION_CATALOG)


def test_tampered_evidence_degrades_without_guidance(tmp_path: Path):
    runtime, workspace, evidence = _prepare_case(tmp_path, "CASE-20260803-RESPONSE-TAMPER")
    Path(evidence.stored_abs_path).write_text("tampered\n", encoding="utf-8")

    payload = build_response_guidance(runtime, workspace.case_id)

    assert payload["status"] == "degraded"
    assert payload["guidance"] == []
    assert "case_findings.invalid_claim_authority" in payload["warnings"]


def test_response_guidance_api_is_case_bound_and_read_only(tmp_path: Path, monkeypatch):
    runtime, workspace, *_ = _setup(tmp_path, "CASE-20260803-RESPONSE-API")
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))

    response = TestClient(app).get(f"/api/cases/{workspace.case_id}/response-guidance")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["side_effects"]["writes_case_db"] is False
    missing = TestClient(app).get(
        "/api/cases/CASE-20260803-RESPONSE-MISSING/response-guidance"
    )
    assert missing.status_code == 404


def _fake_finding_item(
    *,
    case_id: str,
    claim_id: str = "CLM-SYNTHETIC",
    category: str = "negative_observation",
    disposition: str = "no_hit_observed",
    coverage: dict[str, object] | None = None,
) -> dict[str, object]:
    return {
        "claim_id": claim_id,
        "evidence_refs": ["EV-SYNTHETIC"],
        "authority": {"case_id": case_id, "claim_id": claim_id},
        "finding": {
            "finding_category": category,
            "disposition": disposition,
            "coverage": coverage
            or {
                "time_range": {"start": "2026-08-03T00:00:00Z", "end": "2026-08-03T00:05:00Z"},
                "data_source_evidence_ids": ["EV-SYNTHETIC"],
                "targets": ["203.0.113.181:443"],
                "known_limitations": ["Synthetic bounded window only."],
            },
        },
        "confirmed_fact": True,
        "advisory": False,
    }


def _fake_findings(case_id: str, item: dict[str, object]) -> dict[str, object]:
    return {
        "schema_version": "traceusb.case_findings.v1",
        "case_id": case_id,
        "findings": [item],
        "summary": {"total": 1, "confirmed_count": 1},
        "warnings": [],
    }


def test_cross_case_authority_is_manual_review_and_degraded(
    tmp_path: Path, monkeypatch
):
    runtime, workspace, *_ = _setup(tmp_path, "CASE-20260803-RESPONSE-CROSS")
    item = _fake_finding_item(case_id="CASE-OTHER")
    monkeypatch.setattr(
        response_guidance_module,
        "build_case_findings",
        lambda _runtime, case_id: _fake_findings(case_id, item),
    )

    payload = build_response_guidance(runtime, workspace.case_id)

    assert payload["status"] == "degraded"
    assert payload["guidance"] == []
    assert payload["manual_review"][0]["reason_code"] == "cross_case_or_invalid_authority"
    assert "response_guidance.invalid_case_authority" in payload["warnings"]


def test_unsupported_semantics_fail_closed_without_guessing_action(
    tmp_path: Path, monkeypatch
):
    runtime, workspace, *_ = _setup(tmp_path, "CASE-20260803-RESPONSE-UNSUPPORTED")
    item = _fake_finding_item(
        case_id=workspace.case_id,
        category="future_category",
        disposition="future_disposition",
    )
    monkeypatch.setattr(
        response_guidance_module,
        "build_case_findings",
        lambda _runtime, case_id: _fake_findings(case_id, item),
    )

    payload = build_response_guidance(runtime, workspace.case_id)

    assert payload["status"] == "review_required"
    assert payload["guidance"] == []
    assert payload["manual_review"][0]["reason_code"] == "unsupported_semantics"
    assert "action_code" not in payload["manual_review"][0]


def test_sensitive_path_or_raw_metadata_never_enters_guidance(
    tmp_path: Path, monkeypatch
):
    runtime, workspace, *_ = _setup(tmp_path, "CASE-20260803-RESPONSE-SENSITIVE")
    item = _fake_finding_item(
        case_id=workspace.case_id,
        coverage={
            "time_range": {"start": "2026-08-03T00:00:00Z", "end": "2026-08-03T00:05:00Z"},
            "data_source_evidence_ids": ["EV-SYNTHETIC"],
            "targets": [r"C:\customer\raw_stdout.txt"],
            "collection_position": "MiniMax_API_KEY=synthetic-secret",
            "known_limitations": ["raw_stderr=customer data"],
        },
    )
    monkeypatch.setattr(
        response_guidance_module,
        "build_case_findings",
        lambda _runtime, case_id: _fake_findings(case_id, item),
    )

    payload = build_response_guidance(runtime, workspace.case_id)
    serialized = str(payload)

    assert payload["status"] == "degraded"
    assert payload["guidance"] == []
    assert payload["manual_review"][0]["reason_code"] == "invalid_finding_authority"
    assert r"C:\customer\raw_stdout.txt" not in serialized
    assert "synthetic-secret" not in serialized
    assert "raw_stderr" not in serialized


def test_missing_current_evidence_degrades_without_stale_guidance(tmp_path: Path):
    runtime, workspace, evidence = _prepare_case(
        tmp_path, "CASE-20260803-RESPONSE-STALE"
    )
    Path(evidence.stored_abs_path).unlink()

    payload = build_response_guidance(runtime, workspace.case_id)

    assert payload["status"] == "degraded"
    assert payload["guidance"] == []
    assert "case_findings.invalid_claim_authority" in payload["warnings"]


def test_report_three_formats_share_evidence_linked_guidance(tmp_path: Path):
    runtime, workspace, _evidence = _prepare_case(
        tmp_path, "CASE-20260803-RESPONSE-REPORTS"
    )

    markdown = build_final_report_draft_markdown(runtime, workspace.case_id)
    docx = save_final_report_draft_docx_artifact(runtime, workspace.case_id)
    pdf = save_final_report_draft_pdf_artifact(runtime, workspace.case_id)
    docx_path = Path(docx["abs_path"])
    with zipfile.ZipFile(docx_path) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    root = ElementTree.fromstring(xml)
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    docx_text = "\n".join(node.text or "" for node in root.findall(".//w:t", namespace))
    pdf_bytes = Path(pdf["abs_path"]).read_bytes()

    assert "## Response Guidance / 处置建议" in markdown
    assert "retain_negative_observation_scope" in markdown
    assert "Response Guidance / 处置建议" in docx_text
    assert "retain_negative_observation_scope" in docx_text
    assert b"retain_negative_observation_scope" in pdf_bytes
