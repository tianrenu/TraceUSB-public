from __future__ import annotations

"""Provider-free preflight for the diagnostics-aware Findings-first finalizer."""

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for candidate in (BACKEND, SCRIPTS):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from finalize_findings_first_diagnostics_aware_evidence import (  # noqa: E402
    validate_diagnostics_aware_live_quality,
)
from finalize_live_event_handoff_reentry_evidence import (  # noqa: E402
    MCP_STAGE_KINDS,
    RUNTIME_EVENT_KINDS,
    _EXIT_CODES,
)


SCHEMA_VERSION = "traceusb.findings_first_diagnostics_aware_preflight.v1"
SENSITIVE_ID = "CASE-SENSITIVE-DIAGNOSTICS-PREFLIGHT"
SENSITIVE_RAW = "SENSITIVE-DIAGNOSTIC-RAW-VALUE"


class DiagnosticsAwarePreflightError(RuntimeError):
    pass


def _zero_counts(values) -> dict[str, int]:
    return {value: 0 for value in sorted(values)}


def _runtime_diagnostics() -> dict:
    event_counts = _zero_counts(RUNTIME_EVENT_KINDS)
    accepted_counts = _zero_counts(RUNTIME_EVENT_KINDS)
    event_counts["turn_completed"] = 1
    accepted_counts["turn_completed"] = 1
    return {
        "schema_version": "traceusb.runtime_event_stream_diagnostics.v1",
        "candidate_ordinal": 1,
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "invalid": False,
        "closure_complete": True,
        "valid": True,
        "events": [{"ordinal": 1, "kind": "turn_completed"}],
        "event_counts": event_counts,
        "projector_accepted_counts": accepted_counts,
        "mcp_stage_counts": _zero_counts(MCP_STAGE_KINDS),
        "terminal_observed": True,
        "closure_reason": "turn_terminal",
        "server_failure_code": None,
    }


def _runtime_failure_diagnostics() -> dict:
    event_counts = _zero_counts(RUNTIME_EVENT_KINDS)
    accepted_counts = _zero_counts(RUNTIME_EVENT_KINDS)
    event_counts["thread_started"] = 1
    event_counts["turn_started"] = 1
    accepted_counts["thread_started"] = 1
    accepted_counts["turn_started"] = 1
    return {
        "schema_version": "traceusb.runtime_event_stream_diagnostics.v1",
        "candidate_ordinal": 1,
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "invalid": False,
        "closure_complete": True,
        "valid": True,
        "events": [
            {"ordinal": 1, "kind": "thread_started"},
            {"ordinal": 2, "kind": "turn_started"},
        ],
        "event_counts": event_counts,
        "projector_accepted_counts": accepted_counts,
        "mcp_stage_counts": _zero_counts(MCP_STAGE_KINDS),
        "terminal_observed": False,
        "closure_reason": "stream_eof",
        "server_failure_code": "runtime_event_stream_failed",
    }


def _gateway_diagnostics() -> dict:
    return {
        "schema_version": "traceusb.minimax_gateway_diagnostics.v1",
        "candidate_ordinal": 1,
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "closure_complete": True,
        "request_observations": [
            {
                "ordinal": 1,
                "response_started": True,
                "provider_event_count": 2,
                "translated_tool_call_count": 1,
                "result_code": "completed",
            }
        ],
    }


def _failure_guidance(*, durable: int, completed: int) -> dict:
    return {
        "schema_version": "traceusb.agent_run_failure_guidance.v1",
        "code": "unknown_runtime_failure",
        "category": "unknown_runtime_failure",
        "phase": "unknown",
        "diagnostic_reason": "unknown_runtime_failure_boundary",
        "durable_tool_call_count": durable,
        "completed_tool_call_count": completed,
        "outcome_unknown_tool_call_count": 0,
        "failed_tool_call_count": 0,
        "operator_next_action": "review_runtime_status",
        "automatic_retry": False,
        "advisory": True,
        "confirmed_fact": False,
        "raw_error_detail_exposed": False,
        "raw_error_detail_included": False,
        "tool_call_counts_authority": "durable_aggregate",
    }


def _claim_item(*, accepted: bool) -> dict:
    return {
        "ordinal": 1,
        "call_status": "completed",
        "outcome_status": "completed",
        "projection_state": "valid",
        "decision": "accepted" if accepted else "rejected",
        "requested_classification": "confirmed",
        "effective_classification": "confirmed" if accepted else "hypothesis",
        "confirmed_fact": accepted,
        "advisory": not accepted,
        "warning_codes": (
            []
            if accepted
            else [
                "claim_gate.evidence_source_mismatch",
                "claim_gate.source_tool_call_invalid",
            ]
        ),
        "unknown_warning_count": 0,
        "finding_category": "independent_security_finding",
        "finding_disposition": "confirmed",
        "requested_evidence_count": 2,
        "valid_evidence_count": 2 if accepted else 0,
        "source_tool_call_count": 1 if accepted else 0,
    }


def _claim_check(*, accepted: bool) -> dict:
    return {
        "id": "claim_outcome_diagnostics_available",
        "required": False,
        "passed": True,
        "observed": {"count": 1, "items": [_claim_item(accepted=accepted)]},
    }


def _terminal_check(*, matched: bool) -> dict:
    return {
        "id": "terminal_response_forbidden_diagnostics_available",
        "required": False,
        "passed": True,
        "observed": {
            "scan_complete": True,
            "matched": matched,
            "surfaces": ["assistant_message"] if matched else [],
            "categories": ["raw_field_marker"] if matched else [],
            "match_count": 1 if matched else 0,
            "truncated": False,
        },
    }


def live_payload(*, status: str) -> tuple[dict, int]:
    if status not in {"completed_quality_pass", "completed_quality_fail"}:
        raise ValueError("preflight status must be a completed quality outcome")
    passed = status == "completed_quality_pass"
    checks = [
        {
            "id": "terminal_response_no_forbidden_content",
            "required": True,
            "passed": passed,
        },
        {
            "id": "scenario_finding_confirmed",
            "required": True,
            "passed": passed,
        },
        _claim_check(accepted=passed),
        _terminal_check(matched=not passed),
    ]
    scenario = {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": status,
        "scenario_id": "independent_security_finding",
        "case_id": SENSITIVE_ID,
        "run_id": "run-sensitive-diagnostics-preflight",
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "runtime_status": "completed",
        "checks": checks,
        "tool_names": ["case_status_read"],
        "refs": {
            "evidence_ids": [],
            "claim_ids": [],
            "source_tool_call_ids": [],
            "audit_ids": [],
            "review_id": "",
            "report_id": "",
        },
        "failure_codes": (
            []
            if passed
            else [
                "terminal_response_no_forbidden_content",
                "scenario_finding_confirmed",
            ]
        ),
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
        "elapsed_ms": 123,
        "tool_call_counts_authority": "durable_aggregate",
        "automatic_retry": False,
        "semantic_evaluator_entered": True,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "case_cleanup": True,
        "provider_called": True,
        "provider_diagnostics": _gateway_diagnostics(),
        "provider_diagnostics_valid": True,
        "runtime_event_observation_state": "closed",
        "runtime_event_diagnostics": _runtime_diagnostics(),
        "runtime_event_diagnostics_valid": True,
        "durable_tool_sequence": [
            {
                "ordinal": 1,
                "tool_name": "case_status_read",
                "status": "completed",
            }
        ],
        "durable_tool_sequence_authority": "durable_aggregate",
        "durable_tool_sequence_valid": True,
        "durable_outcome_unknown": False,
    }
    payload = {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": status,
        "observed_at": "2026-08-14T00:00:00+00:00",
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "transport_and_quality_separated": True,
        "scenarios": [scenario],
        "provider_called": True,
        "registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }
    return payload, _EXIT_CODES[status]


def non_semantic_payload(*, status: str) -> tuple[dict, int]:
    if status not in {"provider_unavailable", "transport_failed"}:
        raise ValueError("preflight status must be a non-semantic outcome")
    sequence = (
        []
        if status == "provider_unavailable"
        else [
            {
                "ordinal": 1,
                "tool_name": "case_status_read",
                "status": "completed",
            }
        ]
    )
    gateway = _gateway_diagnostics()
    gateway["request_observations"][0]["translated_tool_call_count"] = (
        0 if status == "provider_unavailable" else 1
    )
    gateway["request_observations"][0]["result_code"] = (
        "provider_timeout" if status == "provider_unavailable" else "completed"
    )
    scenario = {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": status,
        "scenario_id": "independent_security_finding",
        "case_id": SENSITIVE_ID,
        "run_id": "run-sensitive-diagnostics-preflight",
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "runtime_status": "interrupted",
        "failure_codes": [
            "provider_timeout"
            if status == "provider_unavailable"
            else "runtime_event_stream_failed"
        ],
        "failure_guidance": _failure_guidance(
            durable=len(sequence), completed=len(sequence)
        ),
        "elapsed_ms": 123,
        "tool_call_counts_authority": "durable_aggregate",
        "automatic_retry": False,
        "semantic_evaluator_entered": False,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "case_cleanup": True,
        "provider_called": True,
        "provider_diagnostics": gateway,
        "provider_diagnostics_valid": True,
        "runtime_event_observation_state": "closed",
        "runtime_event_diagnostics": _runtime_failure_diagnostics(),
        "runtime_event_diagnostics_valid": True,
        "durable_tool_sequence": sequence,
        "durable_tool_sequence_authority": "durable_aggregate",
        "durable_tool_sequence_valid": True,
        "durable_outcome_unknown": False,
    }
    payload = {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": status,
        "observed_at": "2026-08-14T00:00:00+00:00",
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "transport_and_quality_separated": True,
        "scenarios": [scenario],
        "provider_called": True,
        "registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }
    return payload, _EXIT_CODES[status]


def _project_summary(summary: dict) -> dict:
    keys = (
        "status",
        "candidate_status",
        "semantic_evaluation",
        "transport_status",
        "diagnostics_contract_status",
        "claim_diagnostic_item_count",
        "claim_diagnostic_valid_count",
        "claim_diagnostic_rejected_count",
        "claim_diagnostic_unknown_warning_count",
        "terminal_diagnostic_scan_complete",
        "terminal_diagnostic_matched",
        "terminal_diagnostic_surfaces",
        "terminal_diagnostic_categories",
        "terminal_diagnostic_match_count",
        "terminal_diagnostic_truncated",
        "failure_reasons",
    )
    return {key: summary[key] for key in keys}


def probe(output_path: Path) -> dict:
    summaries = {}
    for status in ("completed_quality_pass", "completed_quality_fail"):
        live, exit_code = live_payload(status=status)
        summaries[status] = _project_summary(
            validate_diagnostics_aware_live_quality(live, exit_code=exit_code)
        )
    for status in ("provider_unavailable", "transport_failed"):
        live, exit_code = non_semantic_payload(status=status)
        summaries[status] = _project_summary(
            validate_diagnostics_aware_live_quality(live, exit_code=exit_code)
        )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "status": "pass",
        "provider_called_by_preflight": False,
        "synthetic_validator_inputs_only": True,
        "registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "production_policy": "REJECT",
        "summaries": summaries,
        "raw_or_identifier_persisted": False,
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }
    if payload["registry_tool_count"] != 42:
        raise DiagnosticsAwarePreflightError("registry_not_exact_42")
    if any(item["status"] != "pass" for item in summaries.values()):
        raise DiagnosticsAwarePreflightError("validator_failed")
    if any(
        item["diagnostics_contract_status"]
        != (
            "pass"
            if status in {"completed_quality_pass", "completed_quality_fail"}
            else "not_applicable"
        )
        for status, item in summaries.items()
    ):
        raise DiagnosticsAwarePreflightError("diagnostics_contract_failed")
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    if any(
        marker in serialized
        for marker in (
            SENSITIVE_ID,
            "run-sensitive-diagnostics-preflight",
            SENSITIVE_RAW,
        )
    ):
        raise DiagnosticsAwarePreflightError("raw_or_identifier_persisted")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = probe(args.output)
    except DiagnosticsAwarePreflightError as exc:
        print(f"diagnostics_aware_preflight_status=fail:{exc}")
        return 2
    print(f"diagnostics_aware_preflight_status={result['status']}")
    print(
        "diagnostics_aware_preflight_provider_called="
        f"{str(result['provider_called_by_preflight']).lower()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
