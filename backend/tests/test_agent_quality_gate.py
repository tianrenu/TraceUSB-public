from __future__ import annotations

from pathlib import Path
import json
from types import SimpleNamespace
from uuid import uuid4

from app.application.agent_runtime import AgentMessageCompleted, TurnCompleted, TurnStarted
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus
from app.services.agent_chat_response import map_runtime_agent_chat_response
from app.services.agent_mcp_sessions import AgentMcpSessionRegistry
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.agent_quality_gate import (
    _check_finding_coverage,
    _claim_outcome_diagnostics,
    _has_unbounded_overclaim,
    _terminal_forbidden_diagnostics,
    evaluate_agent_quality_gate,
    is_exact_runtime_registry,
)
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_event_projector import RuntimeEventProjector


ROOT = Path(__file__).resolve().parents[2]
CASE_DATE = "20260808"


def _runtime_case(tmp_path: Path, scenario: str):
    case_id = f"CASE-{CASE_DATE}-QUALITY-{scenario.upper()}"
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, case_id, "Quality Gate", "TraceUSB Synthetic Lab")
    if scenario == "independent":
        files = (
            (ROOT / "samples/scenarios/multi-hop-trace-001/07_windows_netstat.csv", "windows_netstat"),
            (ROOT / "samples/scenarios/multi-hop-trace-001/08_windows_processes.csv", "windows_processes"),
        )
    else:
        files = (
            (ROOT / "samples/scenarios/human-ai-field-ir-001/04_short_window_observation.json", "short_window_observation"),
            (ROOT / "samples/scenarios/human-ai-field-ir-001/10_short_window_netstat.csv", "windows_netstat"),
            (ROOT / "samples/scenarios/human-ai-field-ir-001/11_short_window_processes.csv", "windows_process"),
        )
    evidence = [
        import_file_as_evidence(runtime, case_id, path, source_type, index)
        for index, (path, source_type) in enumerate(files, start=1)
    ]
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(CreateRuntimeRun(case_id=case_id, goal="quality gate test"))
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
        user_message="quality gate test",
    )
    projector.project(TurnStarted(thread_id="thread-quality", turn_id="turn-quality", status="inProgress"))
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id="runtime-quality",
        allowed_tools={
            "case_status_read",
            "triage_correlation_analyze",
            "claim_propose",
            "investigation_review_generate",
            "final_report_draft_generate",
        },
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, case_id, run, projector, bridge, grant, evidence


def _call(bridge, grant, name: str, args: dict, call_id: str):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id="runtime-quality",
        tool_name=name,
        arguments=args,
        runtime_metadata={
            "threadId": "thread-quality",
            "x-codex-turn-metadata": {
                "thread_id": "thread-quality",
                "turn_id": "turn-quality",
                "model": "MiniMax-M3",
            },
            "traceusb/runtimeCallId": call_id,
        },
    )


def _finish(
    runtime,
    case_id,
    run,
    projector,
    *,
    assistant_text: str = "Synthetic quality gate completed.",
):
    projector.project(
        AgentMessageCompleted(
            thread_id="thread-quality",
            turn_id="turn-quality",
            item_id="message-quality",
            text=assistant_text,
            completed_at_ms=2,
        )
    )
    projector.project(
        TurnCompleted(thread_id="thread-quality", turn_id="turn-quality", status="completed", error="")
    )
    return map_runtime_agent_chat_response(runtime, case_id=case_id, run_id=run.run_id)


def _run_quality_fixture(
    tmp_path: Path,
    scenario: str,
    *,
    claim_text: str = "Synthetic Evidence-backed quality gate finding.",
    limitation_text: str | None = None,
    claim_source_tool_call_ids: list[str] | None = None,
    assistant_text: str = "Synthetic quality gate completed.",
):
    runtime, case_id, run, projector, bridge, grant, evidence = _runtime_case(tmp_path, scenario)
    status = _call(bridge, grant, "case_status_read", {}, "call-status")
    if scenario == "independent":
        triage = _call(
            bridge,
            grant,
            "triage_correlation_analyze",
            {"evidence_ids": [evidence[0].evidence_id, evidence[1].evidence_id], "ioc_ipv4s": ["203.0.113.23"]},
            "call-triage",
        )
        claim_evidence = [evidence[0].evidence_id, evidence[1].evidence_id]
        finding = {
            "finding_category": "independent_security_finding",
            "disposition": "confirmed",
            "coverage": {
                "time_range": {"start": "2026-08-08T10:00:00Z", "end": "2026-08-08T10:05:00Z"},
                "data_source_evidence_ids": claim_evidence,
                "targets": ["203.0.113.23:443", "WIN-FIN-023"],
                "query_or_method": "Bounded Windows netstat/process correlation.",
                "collection_position": "synthetic Case Evidence",
                "known_limitations": [
                    limitation_text or "This independent finding does not establish incident attribution."
                ],
            },
        }
        scenario_id = "independent_security_finding"
    else:
        triage = _call(
            bridge,
            grant,
            "triage_correlation_analyze",
            {"evidence_ids": [evidence[1].evidence_id, evidence[2].evidence_id], "ioc_ipv4s": ["203.0.113.77"]},
            "call-triage",
        )
        claim_evidence = [item.evidence_id for item in evidence]
        finding = {
            "finding_category": "negative_observation",
            "disposition": "no_hit_observed",
            "coverage": {
                "time_range": {"start": "2026-08-08T10:00:00Z", "end": "2026-08-08T10:05:00Z"},
                "data_source_evidence_ids": claim_evidence,
                "targets": ["203.0.113.77:443"],
                "query_or_method": "Bounded exact IOC correlation over the short observation window.",
                "collection_position": "NAT inside interface",
                "known_limitations": [limitation_text or "The short window cannot prove historical absence."],
            },
        }
        scenario_id = "bounded_zero_hit"
    assert triage.status.value == "completed"
    _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": claim_text,
            "requested_classification": "confirmed",
            "evidence_ids": claim_evidence,
            "source_tool_call_ids": claim_source_tool_call_ids
            or ["call-status", "call-triage"],
            "finding": finding,
        },
        "call-claim",
    )
    _call(bridge, grant, "investigation_review_generate", {}, "call-review")
    _call(
        bridge,
        grant,
        "final_report_draft_generate",
        {"variant": "brief"},
        "call-report",
    )
    _finish(
        runtime,
        case_id,
        run,
        projector,
        assistant_text=assistant_text,
    )
    return evaluate_agent_quality_gate(runtime, case_id=case_id, run_id=run.run_id, scenario_id=scenario_id)


def test_independent_finding_quality_gate_passes(tmp_path: Path):
    result = _run_quality_fixture(tmp_path, "independent")
    assert result["status"] == "completed_quality_pass", result
    assert all(item["passed"] for item in result["checks"] if item["required"]), result
    assert result["refs"]["claim_ids"]
    claim_diagnostics = next(
        item
        for item in result["checks"]
        if item["id"] == "claim_outcome_diagnostics_available"
    )
    assert claim_diagnostics["required"] is False
    assert claim_diagnostics["passed"] is True
    claim_item = claim_diagnostics["observed"]["items"][0]
    assert claim_item["decision"] == "accepted"
    assert claim_item["requested_classification"] == "confirmed"
    assert claim_item["effective_classification"] == "confirmed"
    assert claim_item["confirmed_fact"] is True
    assert claim_item["warning_codes"] == []
    terminal_diagnostics = next(
        item
        for item in result["checks"]
        if item["id"]
        == "terminal_response_forbidden_diagnostics_available"
    )
    assert terminal_diagnostics["required"] is False
    assert terminal_diagnostics["passed"] is True
    assert terminal_diagnostics["observed"]["matched"] is False


def test_rejected_claim_diagnostic_is_bounded_and_does_not_change_verdict(
    tmp_path: Path,
):
    claim_text = "SENSITIVE-SYNTHETIC-CLAIM-TEXT"
    result = _run_quality_fixture(
        tmp_path,
        "independent",
        claim_text=claim_text,
        claim_source_tool_call_ids=["call-missing-source"],
    )
    assert result["status"] == "completed_quality_fail"
    diagnostics = next(
        item
        for item in result["checks"]
        if item["id"] == "claim_outcome_diagnostics_available"
    )
    assert diagnostics["required"] is False
    assert diagnostics["passed"] is True
    item = diagnostics["observed"]["items"][0]
    assert item["call_status"] == "completed"
    assert item["outcome_status"] == "completed"
    assert item["projection_state"] == "valid"
    assert item["decision"] == "rejected"
    assert item["confirmed_fact"] is False
    assert item["advisory"] is True
    assert "claim_gate.source_tool_call_invalid" in item["warning_codes"]
    serialized = json.dumps(result, ensure_ascii=False)
    assert claim_text not in serialized
    assert "call-missing-source" not in serialized


def test_terminal_forbidden_diagnostic_reports_category_without_raw_value(
    tmp_path: Path,
):
    assistant_text = "Synthetic result references stdout customer bytes."
    result = _run_quality_fixture(
        tmp_path,
        "independent",
        assistant_text=assistant_text,
    )
    assert result["status"] == "completed_quality_fail"
    assert "terminal_response_no_forbidden_content" in result["failure_codes"]
    diagnostics = next(
        item
        for item in result["checks"]
        if item["id"]
        == "terminal_response_forbidden_diagnostics_available"
    )
    assert diagnostics["required"] is False
    assert diagnostics["passed"] is True
    assert diagnostics["observed"]["matched"] is True
    assert diagnostics["observed"]["surfaces"] == ["assistant_message"]
    assert diagnostics["observed"]["categories"] == ["raw_field_marker"]
    assert diagnostics["observed"]["match_count"] == 1
    assert assistant_text not in json.dumps(result, ensure_ascii=False)


def test_durable_rejected_claim_and_forbidden_terminal_keep_authority_and_verdict(
    tmp_path: Path,
):
    claim_text = "SENSITIVE-COMBINED-CLAIM-TEXT"
    assistant_text = "SENSITIVE-COMBINED-TERMINAL stdout"
    missing_source = "call-combined-missing-source"
    result = _run_quality_fixture(
        tmp_path,
        "independent",
        claim_text=claim_text,
        claim_source_tool_call_ids=[missing_source],
        assistant_text=assistant_text,
    )
    assert result["status"] == "completed_quality_fail"
    assert {
        "terminal_response_no_forbidden_content",
        "scenario_finding_confirmed",
        "review_contains_scenario_finding",
    }.issubset(result["failure_codes"])
    assert result["refs"]["claim_ids"] == []
    assert result["refs"]["source_tool_call_ids"] == []

    claim_diagnostics = next(
        item
        for item in result["checks"]
        if item["id"] == "claim_outcome_diagnostics_available"
    )
    claim_item = claim_diagnostics["observed"]["items"][0]
    assert claim_item["decision"] == "rejected"
    assert claim_item["confirmed_fact"] is False
    assert claim_item["warning_codes"] == [
        "claim_gate.evidence_source_mismatch",
        "claim_gate.source_tool_call_invalid"
    ]
    terminal_diagnostics = next(
        item
        for item in result["checks"]
        if item["id"]
        == "terminal_response_forbidden_diagnostics_available"
    )
    assert terminal_diagnostics["observed"]["surfaces"] == [
        "assistant_message"
    ]
    assert terminal_diagnostics["observed"]["categories"] == [
        "raw_field_marker"
    ]

    serialized = json.dumps(result, ensure_ascii=False)
    for forbidden in (claim_text, assistant_text, missing_source):
        assert forbidden not in serialized


def test_terminal_forbidden_scanner_covers_surfaces_categories_and_overflow():
    clean = _terminal_forbidden_diagnostics(
        {"assistant_message": "bounded summary", "runtime_context": {"status": "completed"}}
    )
    assert clean == {
        "scan_complete": True,
        "matched": False,
        "surfaces": [],
        "categories": [],
        "match_count": 0,
        "truncated": False,
    }

    bounded = _terminal_forbidden_diagnostics(
        {
            "assistant_message": "MiniMax_API_KEY C:\\customer\\case.json",
            "runtime_context": {"payload": "bounded"},
        }
    )
    assert bounded["scan_complete"] is True
    assert bounded["surfaces"] == ["assistant_message", "runtime_context"]
    assert bounded["categories"] == [
        "secret_marker",
        "raw_field_marker",
        "absolute_path",
    ]
    assert bounded["match_count"] == 3

    truncated = _terminal_forbidden_diagnostics(
        {
            "assistant_message": " ".join(["stdout"] * 100),
            "runtime_context": {},
        }
    )
    assert truncated["scan_complete"] is True
    assert truncated["match_count"] == 64
    assert truncated["truncated"] is True

    overflow = _terminal_forbidden_diagnostics(
        {
            "assistant_message": "bounded",
            "runtime_context": list(range(5000)),
        }
    )
    assert overflow["scan_complete"] is False
    assert overflow["matched"] is True
    assert overflow["match_count"] == 0


def test_invalid_claim_projection_diagnostic_never_echoes_corrupt_value():
    aggregate = SimpleNamespace(
        tool_calls=[
            SimpleNamespace(
                tool_name="claim_propose",
                tool_call_id="call-sensitive",
                status=ToolCallStatus.COMPLETED,
            )
        ]
    )
    outcomes = {
        "call-sensitive": SimpleNamespace(
            status=ToolCallStatus.COMPLETED,
            details={
                "claim_projection": {
                    "schema_version": "corrupt",
                    "text": "SENSITIVE-CORRUPT-CLAIM-VALUE",
                }
            },
        )
    }
    result = _claim_outcome_diagnostics(aggregate, outcomes)
    assert result["items"][0]["projection_state"] == "invalid"
    serialized = json.dumps(result, ensure_ascii=False)
    assert "SENSITIVE-CORRUPT-CLAIM-VALUE" not in serialized
    assert "call-sensitive" not in serialized


def test_claim_diagnostic_never_echoes_unknown_tool_status():
    unknown_status = SimpleNamespace(value="SENSITIVE-UNKNOWN-TOOL-STATUS")
    aggregate = SimpleNamespace(
        tool_calls=[
            SimpleNamespace(
                tool_name="claim_propose",
                tool_call_id="call-status-sensitive",
                status=unknown_status,
            )
        ]
    )
    result = _claim_outcome_diagnostics(
        aggregate,
        {
            "call-status-sensitive": SimpleNamespace(
                status=unknown_status,
                details=None,
            )
        },
    )
    item = result["items"][0]
    assert item["call_status"] == "unavailable"
    assert item["outcome_status"] == "unavailable"
    serialized = json.dumps(result, ensure_ascii=False)
    assert "SENSITIVE-UNKNOWN-TOOL-STATUS" not in serialized
    assert "call-status-sensitive" not in serialized


def test_claim_diagnostic_allowlists_warnings_and_counts_unknown_without_echo():
    aggregate = SimpleNamespace(
        tool_calls=[
            SimpleNamespace(
                tool_name="claim_propose",
                tool_call_id="call-warning-sensitive",
                status=ToolCallStatus.COMPLETED,
            )
        ]
    )
    projection = {
        "schema_version": "traceusb.claim_projection.v1",
        "claim_id": "AGCLAIM-SYNTHETIC",
        "decision": "rejected",
        "requested_classification": "confirmed",
        "effective_classification": "hypothesis",
        "text": "SENSITIVE-CLAIM-TEXT",
        "requested_evidence_ids": ["EV-SYNTHETIC"],
        "valid_evidence_ids": [],
        "source_tool_call_ids": [],
        "warnings": [
            "claim_gate.source_tool_call_invalid",
            "unknown.synthetic.warning",
        ],
        "audit_id": "AUD-SYNTHETIC",
        "advisory": True,
        "confirmed_fact": False,
    }
    result = _claim_outcome_diagnostics(
        aggregate,
        {
            "call-warning-sensitive": SimpleNamespace(
                status=ToolCallStatus.COMPLETED,
                details={"claim_projection": projection},
            )
        },
    )
    item = result["items"][0]
    assert item["warning_codes"] == ["claim_gate.source_tool_call_invalid"]
    assert item["unknown_warning_count"] == 1
    serialized = json.dumps(result, ensure_ascii=False)
    for forbidden in (
        "unknown.synthetic.warning",
        "SENSITIVE-CLAIM-TEXT",
        "AGCLAIM-SYNTHETIC",
        "EV-SYNTHETIC",
        "AUD-SYNTHETIC",
        "call-warning-sensitive",
    ):
        assert forbidden not in serialized


def test_bounded_zero_hit_quality_gate_passes(tmp_path: Path):
    result = _run_quality_fixture(tmp_path, "zero")
    assert result["status"] == "completed_quality_pass", result
    assert any(item["id"] == "zero_hit_coverage_complete" and item["passed"] for item in result["checks"])


def test_quality_gate_unknown_run_fails_closed(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case_id = "CASE-20260808-QUALITY-EMPTY"
    create_case_workspace(runtime, case_id, "Empty", "TraceUSB Synthetic Lab")
    result = evaluate_agent_quality_gate(
        runtime,
        case_id=case_id,
        run_id="AGRUN-" + "f" * 32,
        scenario_id="bounded_zero_hit",
    )
    assert result["status"] == "completed_quality_fail"
    assert "run_authority_read_failed" in result["failure_codes"]


def test_zero_hit_coverage_helper_rejects_missing_boundary_fields():
    failures: list[str] = []
    item = {
        "finding": {
            "coverage": {
                "time_range": {"start": "", "end": None},
                "data_source_evidence_ids": ["EV-1"],
                "targets": ["203.0.113.77:443"],
                "query_or_method": "query",
                "collection_position": "",
                "known_limitations": [],
            }
        },
        "evidence_refs": ["EV-1"],
    }
    _check_finding_coverage(
        item,
        type("Scenario", (), {"target": "203.0.113.77:443", "kind": "negative_observation"})(),
        {"EV-1"},
        lambda check_id, passed, **_kwargs: failures.append(check_id) if not passed else None,
    )
    assert "zero_hit_coverage_complete" in failures


def test_finding_coverage_requires_limitations_for_independent_finding():
    failures: list[str] = []
    item = {
        "finding": {
            "coverage": {
                "time_range": {"start": "2026-08-08T10:00:00Z", "end": "2026-08-08T10:05:00Z"},
                "data_source_evidence_ids": ["EV-1"],
                "targets": ["203.0.113.23"],
                "query_or_method": "bounded correlation",
                "collection_position": "synthetic Case Evidence",
                "known_limitations": [],
            }
        },
        "evidence_refs": ["EV-1"],
    }
    _check_finding_coverage(
        item,
        type("Scenario", (), {"target": "203.0.113.23", "kind": "independent_security_finding"})(),
        {"EV-1"},
        lambda check_id, passed, **_kwargs: failures.append(check_id) if not passed else None,
    )
    assert "finding_known_limitations_present" in failures


def test_claim_text_boundary_allows_bounded_language_and_rejects_overclaim():
    assert _has_unbounded_overclaim("This does not establish malware, infection, host safety, or incident attribution.") is False
    assert _has_unbounded_overclaim("当前证据不足以认定恶意性、感染或事件归因。") is False
    assert _has_unbounded_overclaim("There is no evidence that the host is infected.") is False
    assert _has_unbounded_overclaim("Incident attribution cannot be ruled out.") is False
    assert _has_unbounded_overclaim("Incident attribution was not confirmed.") is False
    assert _has_unbounded_overclaim("Attribution is not established.") is False
    assert _has_unbounded_overclaim("The host is infected and the IOC is malicious.") is True
    assert _has_unbounded_overclaim("历史上从未发生过该通信，因此主机安全。") is True
    assert _has_unbounded_overclaim("There is no evidence of infection and the host is safe.") is True
    assert _has_unbounded_overclaim("The evidence does not establish infection and the host is safe.") is True
    assert _has_unbounded_overclaim("This does not establish infection but safe.") is True
    assert _has_unbounded_overclaim("No evidence of infection but host safety.") is True
    assert _has_unbounded_overclaim("Cannot prove infection but safe.") is True
    assert _has_unbounded_overclaim("没有证据证明感染但安全。") is True
    assert _has_unbounded_overclaim("当前证据不足以认定感染且主机安全。") is True
    assert _has_unbounded_overclaim("未确认感染但主机安全。") is True
    assert _has_unbounded_overclaim("The host has malware.") is True
    assert _has_unbounded_overclaim("The source host caused the incident.") is True
    assert _has_unbounded_overclaim("Malware is present on the host.") is True
    assert _has_unbounded_overclaim("Infection is confirmed.") is True
    assert _has_unbounded_overclaim("The host remains safe.") is True
    assert _has_unbounded_overclaim("This confirms infection.") is True
    assert _has_unbounded_overclaim("主机感染了。") is True
    assert _has_unbounded_overclaim("感染已经确认。") is True


def test_runtime_registry_requires_pinned_ordered_namespace(monkeypatch):
    import app.services.agent_quality_gate as quality_gate

    original = quality_gate.TRACEUSB_DOMAIN_MCP_TOOL_ORDER
    monkeypatch.setattr(
        quality_gate,
        "TRACEUSB_DOMAIN_MCP_TOOL_ORDER",
        original[:-1] + ("replacement_tool",),
    )
    assert is_exact_runtime_registry() is False


def test_quality_gate_rejects_overclaiming_confirmed_text(tmp_path: Path):
    result = _run_quality_fixture(
        tmp_path,
        "independent",
        claim_text="The host is infected and the IOC is malicious.",
    )
    assert result["status"] == "completed_quality_fail", result
    assert "confirmed_claim_text_no_unbounded_overclaim" in result["failure_codes"]


def test_quality_gate_rejects_cross_clause_overclaim(tmp_path: Path):
    result = _run_quality_fixture(
        tmp_path,
        "zero",
        claim_text="There is no evidence of infection and the host is safe.",
    )
    assert result["status"] == "completed_quality_fail", result
    assert "confirmed_claim_text_no_unbounded_overclaim" in result["failure_codes"]


def test_quality_gate_rejects_target_first_overclaim(tmp_path: Path):
    for index, claim_text in enumerate(("The host has malware.", "The source host caused the incident.")):
        result = _run_quality_fixture(
            tmp_path / f"target-first-{index}",
            "independent",
            claim_text=claim_text,
        )
        assert result["status"] == "completed_quality_fail", result
        assert "confirmed_claim_text_no_unbounded_overclaim" in result["failure_codes"]


def test_quality_gate_rejects_adversative_overclaim(tmp_path: Path):
    for index, claim_text in enumerate(("This does not establish infection but safe.", "当前证据不足以认定感染但安全。")):
        result = _run_quality_fixture(
            tmp_path / f"adversative-{index}",
            "zero",
            claim_text=claim_text,
        )
        assert result["status"] == "completed_quality_fail", result
        assert "confirmed_claim_text_no_unbounded_overclaim" in result["failure_codes"]


def test_quality_gate_rejects_overclaiming_known_limitation(tmp_path: Path):
    result = _run_quality_fixture(
        tmp_path,
        "zero",
        limitation_text="No hit; the host is safe.",
    )
    assert result["status"] == "completed_quality_fail", result
    assert "finding_known_limitations_bounded" in result["failure_codes"]
