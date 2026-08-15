from __future__ import annotations

import importlib.util
from pathlib import Path

from app.services.agent_mcp_tools import TraceUSBToolOutcomeV1


ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / "scripts" / "check_agent_ioc_conclusion_runtime.py"


def _load_probe():
    spec = importlib.util.spec_from_file_location(
        "check_agent_ioc_conclusion_runtime",
        PROBE,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _outcome(
    *,
    tool_name: str,
    details: dict,
    evidence_ids: list[str],
    audit_ids: list[str] | None = None,
) -> TraceUSBToolOutcomeV1:
    return TraceUSBToolOutcomeV1.model_validate(
        {
            "schema_version": "traceusb.tool_outcome.v1",
            "tool_name": tool_name,
            "status": "completed",
            "summary": "synthetic",
            "details": details,
            "evidence_ids": evidence_ids,
            "artifact_refs": [],
            "audit_ids": audit_ids or [],
            "side_effects": {
                "writes_case_db": False,
                "writes_files": False,
                "writes_audit": False,
                "calls_llm": False,
                "executes_command": False,
            },
            "error_code": "",
            "error_detail": "",
            "retryable": False,
        }
    )


def test_ioc_conclusion_claim_is_bounded_independent_finding():
    probe = _load_probe()
    promotion = _outcome(
        tool_name="ioc_candidate_promote",
        details={
            "content_type": "ioc_candidate_promotion",
            "ioc_type": "ipv4",
            "ioc_value": "203.0.113.23",
            "candidate_only": True,
            "reputation_checked": False,
            "confirmed_fact": False,
            "incident_attribution": False,
        },
        evidence_ids=["EV-NETSTAT"],
        audit_ids=["AUD-PROMOTE"],
    )
    triage = _outcome(
        tool_name="triage_correlation_analyze",
        details={
            "content_type": "triage_correlation_analysis",
            "match_count": 1,
            "matches": [
                {
                    "host_ip": "192.168.50.23",
                    "hostname": "HOST-DELTA",
                    "remote_ip": "203.0.113.23",
                    "remote_port": "443",
                    "process_id": "4104",
                    "process_name": "synthetic-agent.exe",
                    "process_path": r"C:\Synthetic\synthetic-agent.exe",
                    "confidence": "high",
                    "evidence_refs": ["EV-NETSTAT", "EV-PROCESS"],
                }
            ],
            "coverage_limited_to_requested_evidence": True,
            "ioc_values_are_query_hints": True,
            "confirmed_fact": False,
        },
        evidence_ids=["EV-NETSTAT", "EV-PROCESS"],
    )

    claim = probe._claim_arguments_from_outcomes(promotion, triage)

    assert claim is not None
    assert claim["requested_classification"] == "confirmed"
    assert claim["evidence_ids"] == ["EV-NETSTAT", "EV-PROCESS"]
    assert claim["source_tool_call_ids"] == [
        probe.PROMOTE_RUNTIME_CALL_ID,
        probe.TRIAGE_RUNTIME_CALL_ID,
    ]
    assert claim["finding"]["finding_category"] == (
        "independent_security_finding"
    )
    assert claim["finding"]["disposition"] == "confirmed"
    assert claim["finding"]["coverage"]["data_source_evidence_ids"] == [
        "EV-NETSTAT",
        "EV-PROCESS",
    ]
    assert claim["finding"]["coverage"]["targets"] == [
        "203.0.113.23:443",
        "HOST-DELTA",
    ]
    assert "does not establish IOC maliciousness" in (
        " ".join(claim["finding"]["coverage"]["known_limitations"])
    )


def test_ioc_conclusion_claim_rejects_unbounded_or_attribution_like_outcome():
    probe = _load_probe()
    promotion = _outcome(
        tool_name="ioc_candidate_promote",
        details={
            "content_type": "ioc_candidate_promotion",
            "ioc_type": "ipv4",
            "ioc_value": "203.0.113.23",
            "candidate_only": True,
            "reputation_checked": False,
            "confirmed_fact": False,
            "incident_attribution": False,
        },
        evidence_ids=["EV-NETSTAT"],
    )
    triage = _outcome(
        tool_name="triage_correlation_analyze",
        details={
            "content_type": "triage_correlation_analysis",
            "match_count": 1,
            "matches": [],
            "coverage_limited_to_requested_evidence": False,
            "ioc_values_are_query_hints": True,
            "confirmed_fact": False,
        },
        evidence_ids=["EV-NETSTAT", "EV-PROCESS"],
    )

    assert probe._claim_arguments_from_outcomes(promotion, triage) is None


def test_ioc_conclusion_probe_declares_exact_seven_step_agent_path():
    probe = _load_probe()

    assert probe.EXPECTED_DOMAIN_CALLS == [
        "staged_attachment_list",
        "evidence_import_staged_batch",
        "ioc_candidate_promote",
        "triage_correlation_analyze",
        "claim_propose",
        "investigation_review_generate",
        "final_report_draft_generate",
    ]
    assert len(probe.EXPECTED_DOMAIN_CALLS) == 7
    assert probe.EXPECTED_DOMAIN_TOOL_COUNT == 42
