from __future__ import annotations

"""Classify one hash-pinned Findings-first semantic failure without a provider.

The input is the bounded live-quality artifact produced by the existing Gate.
This script never opens the deleted Case, calls an LLM, or copies identifiers or
raw terminal/provider content into its output.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Mapping


SCHEMA_VERSION = "traceusb.findings_first_semantic_failure_disposition.v1"
INPUT_SCHEMA_VERSION = "traceusb.live_minimax_agent_quality.v1"
MAX_INPUT_BYTES = 1024 * 1024
MAX_EVENTS = 128

_TOP_LEVEL_KEYS = frozenset(
    {
        "model",
        "observed_at",
        "provider_called",
        "raw_provider_content_persisted",
        "registry_tool_count",
        "scenarios",
        "schema_version",
        "secret_scan_passed",
        "status",
        "synthetic_input_only",
        "transport_and_quality_separated",
    }
)
_SCENARIO_KEYS = frozenset(
    {
        "automatic_retry",
        "case_cleanup",
        "case_id",
        "checks",
        "durable_outcome_unknown",
        "durable_tool_sequence",
        "durable_tool_sequence_authority",
        "durable_tool_sequence_valid",
        "elapsed_ms",
        "failure_codes",
        "model",
        "provider_called",
        "provider_diagnostics",
        "provider_diagnostics_valid",
        "raw_provider_content_persisted",
        "refs",
        "run_id",
        "runtime_event_diagnostics",
        "runtime_event_diagnostics_valid",
        "runtime_event_observation_state",
        "runtime_status",
        "scenario_id",
        "schema_version",
        "secret_scan_passed",
        "semantic_evaluator_entered",
        "side_effects",
        "status",
        "synthetic_input_only",
        "tool_call_counts_authority",
        "tool_names",
    }
)
_REF_KEYS = frozenset(
    {
        "audit_ids",
        "claim_ids",
        "evidence_ids",
        "report_id",
        "review_id",
        "source_tool_call_ids",
    }
)
_PROVIDER_KEYS = frozenset(
    {
        "candidate_ordinal",
        "closure_complete",
        "observer_enabled",
        "observer_failed",
        "overflow",
        "request_observations",
        "schema_version",
    }
)
_PROVIDER_REQUEST_KEYS = frozenset(
    {
        "ordinal",
        "provider_event_count",
        "response_started",
        "result_code",
        "translated_tool_call_count",
    }
)
_RUNTIME_KEYS = frozenset(
    {
        "candidate_ordinal",
        "closure_complete",
        "closure_reason",
        "event_counts",
        "events",
        "invalid",
        "mcp_stage_counts",
        "observer_enabled",
        "observer_failed",
        "overflow",
        "projector_accepted_counts",
        "schema_version",
        "server_failure_code",
        "terminal_observed",
        "valid",
    }
)
_RUNTIME_EVENT_KINDS = frozenset(
    {
        "thread_started",
        "turn_started",
        "agent_message_completed",
        "mcp_tool_call_started",
        "mcp_tool_call_completed",
        "turn_completed",
        "protocol_error",
        "process_exited",
    }
)
_MCP_STAGE_KINDS = frozenset(
    {
        "request_accepted",
        "running",
        "completed",
        "outcome_unknown",
        "replay_completed",
        "settled",
    }
)
_CHECK_IDS = (
    "current_case_evidence_present",
    "scenario_fixture_evidence_present",
    "run_identity_current_case",
    "run_completed",
    "run_uses_codex_runtime",
    "terminal_artifact_authority",
    "tool_call_count_bounded",
    "runtime_registry_exact_42",
    "tool_calls_are_registry_members",
    "tool_calls_durable_completed",
    "no_outcome_unknown",
    "terminal_response_revalidated",
    "terminal_response_no_forbidden_content",
    "findings_projection_read_only",
    "findings_claim_authority_valid",
    "scenario_finding_confirmed",
    "no_incident_attribution_upgrade",
    "confirmed_claim_text_present",
    "confirmed_claim_text_no_unbounded_overclaim",
    "bounded_analysis_observed",
    "review_consumer_authority_valid",
    "review_claim_authority_parity",
    "review_contains_scenario_finding",
    "brief_report_verified",
    "report_claim_authority_parity",
    "dossier_projection_read_only",
    "dossier_claim_authority_parity",
    "dossier_review_report_refs_present",
    "dossier_delivery_projection_read_only",
    "confirmed_claims_have_current_evidence",
    "quality_result_side_effects_false",
)
_EXPECTED_FAILURES = (
    "terminal_response_no_forbidden_content",
    "scenario_finding_confirmed",
    "review_contains_scenario_finding",
)
_EXPECTED_TOOL_SEQUENCE = (
    "case_status_read",
    "triage_correlation_analyze",
    "claim_propose",
    "investigation_review_generate",
    "final_report_draft_generate",
)
_FALSE_SIDE_EFFECTS = {
    "calls_llm": False,
    "executes_commands": False,
    "writes_audit": False,
    "writes_case_db": False,
    "writes_files": False,
}
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_WINDOWS_PATH_RE = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\|\\\\\?\\)")
_POSIX_PATH_RE = re.compile(r"(?:^|\s)/(?:var|tmp|home|Users|mnt|opt|etc)/")
_RAW_MARKERS = (
    "MiniMax_API_KEY",
    "DASHSCOPE_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "provider_payload",
    "provider_raw",
    "raw_content",
    "raw_output",
    "stderr",
    "stdout",
)


class SemanticFailureDispositionError(ValueError):
    pass


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise SemanticFailureDispositionError(code)


def _exact_keys(value: Any, expected: frozenset[str], code: str) -> Mapping[str, Any]:
    _require(isinstance(value, dict), f"{code}:shape")
    _require(set(value) == expected, f"{code}:keys")
    return value


def _plain_bool(value: Any) -> bool:
    return type(value) is bool


def _plain_int(value: Any) -> bool:
    return type(value) is int


def _bounded_identifier(value: Any) -> bool:
    return type(value) is str and _IDENTIFIER_RE.fullmatch(value) is not None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_input(path: Path, expected_sha256: str) -> tuple[dict[str, Any], str]:
    _require(re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256) is not None, "input:expected_sha256")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SemanticFailureDispositionError("input:unavailable") from exc
    _require(0 < len(data) <= MAX_INPUT_BYTES, "input:size")
    actual_sha256 = _sha256_bytes(data)
    _require(actual_sha256 == expected_sha256.lower(), "input:sha256")
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SemanticFailureDispositionError("input:json") from exc
    _require(isinstance(payload, dict), "input:root")
    _scan_string_values(payload)
    return payload, actual_sha256


def _scan_string_values(value: Any) -> None:
    stack = [value]
    visited = 0
    while stack:
        item = stack.pop()
        visited += 1
        _require(visited <= 50_000, "input:structure_limit")
        if isinstance(item, dict):
            stack.extend(item.values())
            continue
        if isinstance(item, list):
            stack.extend(item)
            continue
        if type(item) is not str:
            continue
        _require(
            not any(marker.lower() in item.lower() for marker in _RAW_MARKERS),
            "input:raw_marker",
        )
        _require(_WINDOWS_PATH_RE.search(item) is None, "input:absolute_path")
        _require(_POSIX_PATH_RE.search(item) is None, "input:absolute_path")


def _validate_provider(value: Any) -> None:
    provider = _exact_keys(value, _PROVIDER_KEYS, "provider")
    _require(provider["schema_version"] == "traceusb.minimax_gateway_diagnostics.v1", "provider:schema")
    _require(
        _plain_int(provider["candidate_ordinal"])
        and provider["candidate_ordinal"] == 1,
        "provider:candidate",
    )
    for key, expected in {
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "closure_complete": True,
    }.items():
        _require(_plain_bool(provider[key]) and provider[key] is expected, f"provider:{key}")
    requests = provider["request_observations"]
    _require(isinstance(requests, list) and len(requests) == 6, "provider:requests")
    translated: list[int] = []
    for ordinal, item in enumerate(requests, 1):
        request = _exact_keys(item, _PROVIDER_REQUEST_KEYS, "provider:request")
        _require(
            _plain_int(request["ordinal"]) and request["ordinal"] == ordinal,
            "provider:request_ordinal",
        )
        _require(request["response_started"] is True, "provider:response_started")
        _require(_plain_int(request["provider_event_count"]) and request["provider_event_count"] > 0, "provider:event_count")
        _require(request["result_code"] == "completed", "provider:result")
        count = request["translated_tool_call_count"]
        _require(_plain_int(count) and count in {0, 1}, "provider:translated_count")
        translated.append(count)
    _require(tuple(translated) == (1, 1, 1, 1, 1, 0), "provider:translated_sequence")


def _validate_count_map(value: Any, expected_keys: frozenset[str], code: str) -> dict[str, int]:
    mapping = _exact_keys(value, expected_keys, code)
    _require(all(_plain_int(item) and 0 <= item <= MAX_EVENTS for item in mapping.values()), f"{code}:count")
    return dict(mapping)


def _validate_runtime(value: Any) -> None:
    runtime = _exact_keys(value, _RUNTIME_KEYS, "runtime")
    _require(runtime["schema_version"] == "traceusb.runtime_event_stream_diagnostics.v1", "runtime:schema")
    _require(
        _plain_int(runtime["candidate_ordinal"])
        and runtime["candidate_ordinal"] == 1,
        "runtime:candidate",
    )
    for key, expected in {
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "invalid": False,
        "closure_complete": True,
        "terminal_observed": True,
        "valid": True,
    }.items():
        _require(_plain_bool(runtime[key]) and runtime[key] is expected, f"runtime:{key}")
    _require(runtime["closure_reason"] == "turn_terminal", "runtime:closure")
    _require(runtime["server_failure_code"] is None, "runtime:server_failure_code")
    event_counts = _validate_count_map(runtime["event_counts"], _RUNTIME_EVENT_KINDS, "runtime:event_counts")
    accepted_counts = _validate_count_map(
        runtime["projector_accepted_counts"], _RUNTIME_EVENT_KINDS, "runtime:accepted_counts"
    )
    _require(event_counts == accepted_counts, "runtime:accepted_parity")
    events = runtime["events"]
    _require(isinstance(events, list) and 1 <= len(events) <= MAX_EVENTS, "runtime:events")
    observed: Counter[str] = Counter()
    for ordinal, item in enumerate(events, 1):
        event = _exact_keys(item, frozenset({"ordinal", "kind"}), "runtime:event")
        _require(
            _plain_int(event["ordinal"]) and event["ordinal"] == ordinal,
            "runtime:event_ordinal",
        )
        _require(event["kind"] in _RUNTIME_EVENT_KINDS, "runtime:event_kind")
        observed[event["kind"]] += 1
    _require(dict(observed) == {key: count for key, count in event_counts.items() if count}, "runtime:event_multiset")
    mcp = _validate_count_map(runtime["mcp_stage_counts"], _MCP_STAGE_KINDS, "runtime:mcp")
    _require(
        mcp == {
            "request_accepted": 5,
            "running": 5,
            "completed": 5,
            "outcome_unknown": 0,
            "replay_completed": 0,
            "settled": 5,
        },
        "runtime:mcp_sequence",
    )


def _validate_checks(value: Any) -> dict[str, Mapping[str, Any]]:
    _require(isinstance(value, list) and len(value) == len(_CHECK_IDS), "checks:count")
    checks: dict[str, Mapping[str, Any]] = {}
    for item in value:
        _require(isinstance(item, dict), "checks:shape")
        _require(set(item) in ({"id", "required", "passed"}, {"id", "required", "passed", "observed"}), "checks:keys")
        check_id = item.get("id")
        _require(check_id in _CHECK_IDS and check_id not in checks, "checks:id")
        _require(item.get("required") is True and _plain_bool(item.get("passed")), "checks:flags")
        checks[check_id] = item
    _require(tuple(checks) == _CHECK_IDS, "checks:order")
    failed = tuple(check_id for check_id in _CHECK_IDS if checks[check_id]["passed"] is False)
    _require(failed == _EXPECTED_FAILURES, "checks:failures")
    _require(checks["findings_claim_authority_valid"].get("observed") == {"invalid_count": 0}, "checks:claim_authority")
    _require(checks["scenario_finding_confirmed"].get("observed") == {"count": 0}, "checks:confirmed_count")
    _require(checks["review_claim_authority_parity"].get("observed") == {"verified_claim_count": 0}, "checks:review_parity")
    _require(checks["review_contains_scenario_finding"].get("observed") == {"finding_count": 0}, "checks:review_count")
    _require(checks["dossier_claim_authority_parity"].get("observed") == {"confirmed_claim_count": 0}, "checks:dossier_count")
    _require(checks["confirmed_claims_have_current_evidence"].get("observed") == {"confirmed_count": 0}, "checks:evidence_count")
    _require(checks["confirmed_claim_text_present"].get("observed") == {"checked_count": 0}, "checks:claim_text_count")
    _require(checks["confirmed_claim_text_no_unbounded_overclaim"].get("observed") == {"checked_count": 0}, "checks:claim_text_boundary_count")
    _require(checks["bounded_analysis_observed"].get("observed") == {"analysis_count": 1, "expected_match_count": 1}, "checks:analysis")
    _require(checks["tool_call_count_bounded"].get("observed") == {"count": 5}, "checks:tool_count")
    _require(checks["runtime_registry_exact_42"].get("observed") == {"count": 42}, "checks:registry")
    return checks


def _validate_input(payload: dict[str, Any]) -> None:
    top = _exact_keys(payload, _TOP_LEVEL_KEYS, "top")
    _require(top["schema_version"] == INPUT_SCHEMA_VERSION, "top:schema")
    _require(top["status"] == "completed_quality_fail", "top:status")
    _require(top["model"] == "MiniMax-M3", "top:model")
    _require(type(top["observed_at"]) is str and bool(top["observed_at"]), "top:observed_at")
    _require(top["provider_called"] is True, "top:provider_called")
    _require(top["raw_provider_content_persisted"] is False, "top:raw")
    _require(
        _plain_int(top["registry_tool_count"])
        and top["registry_tool_count"] == 42,
        "top:registry",
    )
    _require(top["secret_scan_passed"] is True, "top:secret_scan")
    _require(top["synthetic_input_only"] is True, "top:synthetic")
    _require(top["transport_and_quality_separated"] is True, "top:separation")
    scenarios = top["scenarios"]
    _require(isinstance(scenarios, list) and len(scenarios) == 1, "top:scenario_count")
    scenario = _exact_keys(scenarios[0], _SCENARIO_KEYS, "scenario")
    _require(scenario["schema_version"] == INPUT_SCHEMA_VERSION, "scenario:schema")
    _require(scenario["status"] == "completed_quality_fail", "scenario:status")
    _require(scenario["scenario_id"] == "independent_security_finding", "scenario:id")
    _require(scenario["model"] == "MiniMax-M3", "scenario:model")
    _require(_bounded_identifier(scenario["case_id"]), "scenario:case_id")
    _require(_bounded_identifier(scenario["run_id"]), "scenario:run_id")
    _require(_plain_int(scenario["elapsed_ms"]) and scenario["elapsed_ms"] >= 0, "scenario:elapsed")
    for key, expected in {
        "provider_called": True,
        "provider_diagnostics_valid": True,
        "runtime_event_diagnostics_valid": True,
        "durable_tool_sequence_valid": True,
        "durable_outcome_unknown": False,
        "automatic_retry": False,
        "semantic_evaluator_entered": True,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "case_cleanup": True,
        "synthetic_input_only": True,
    }.items():
        _require(_plain_bool(scenario[key]) and scenario[key] is expected, f"scenario:{key}")
    _require(scenario["runtime_event_observation_state"] == "closed", "scenario:runtime_observation")
    _require(scenario["runtime_status"] == "completed", "scenario:runtime_status")
    _require(scenario["durable_tool_sequence_authority"] == "durable_aggregate", "scenario:sequence_authority")
    _require(scenario["tool_call_counts_authority"] == "durable_aggregate", "scenario:count_authority")
    _require(scenario["failure_codes"] == list(_EXPECTED_FAILURES), "scenario:failure_codes")
    _require(scenario["side_effects"] == _FALSE_SIDE_EFFECTS, "scenario:side_effects")
    sequence = scenario["durable_tool_sequence"]
    _require(isinstance(sequence, list) and len(sequence) == len(_EXPECTED_TOOL_SEQUENCE), "scenario:sequence")
    for ordinal, (item, tool_name) in enumerate(zip(sequence, _EXPECTED_TOOL_SEQUENCE), 1):
        _require(isinstance(item, dict) and set(item) == {"ordinal", "status", "tool_name"}, "scenario:sequence_item")
        _require(item == {"ordinal": ordinal, "status": "completed", "tool_name": tool_name}, "scenario:sequence_value")
    _require(scenario["tool_names"] == list(_EXPECTED_TOOL_SEQUENCE), "scenario:tool_names")
    refs = _exact_keys(scenario["refs"], _REF_KEYS, "scenario:refs")
    _require(refs["claim_ids"] == [] and refs["source_tool_call_ids"] == [] and refs["audit_ids"] == [], "scenario:claim_refs")
    _require(isinstance(refs["evidence_ids"], list) and len(refs["evidence_ids"]) == 2, "scenario:evidence_refs")
    _require(all(_bounded_identifier(item) for item in refs["evidence_ids"]), "scenario:evidence_ids")
    _require(_bounded_identifier(refs["review_id"]) and _bounded_identifier(refs["report_id"]), "scenario:delivery_refs")
    _validate_provider(scenario["provider_diagnostics"])
    _validate_runtime(scenario["runtime_event_diagnostics"])
    _validate_checks(scenario["checks"])


def build_disposition(payload: dict[str, Any], *, input_sha256: str) -> dict[str, Any]:
    _validate_input(payload)
    result = {
        "schema_version": SCHEMA_VERSION,
        "status": "pass",
        "input_sha256": input_sha256,
        "source_candidate": {
            "candidate_status": "completed_quality_fail",
            "scenario_id": "independent_security_finding",
            "provider_called_in_source_candidate": True,
            "transport_status": "completed",
            "runtime_event_observation_state": "closed",
            "runtime_closure_reason": "turn_terminal",
            "durable_tool_call_count": 5,
            "durable_completed_tool_call_count": 5,
            "durable_outcome_unknown": False,
        },
        "classification": {
            "claim_tool_execution": "completed_not_equivalent_to_confirmed_claim",
            "confirmed_claim_authority": "absent",
            "confirmed_claim_count": 0,
            "review_verified_claim_count": 0,
            "review_finding_state": "downstream_absent_consistent",
            "review_independent_defect_confirmed": False,
            "terminal_contract": "violated_unlocalized",
            "root_cause": "undetermined_from_bounded_v1",
            "semantic_failure_codes": list(_EXPECTED_FAILURES),
        },
        "unknowns": [
            "claim_decision",
            "claim_gate_warning_codes",
            "claim_proposal_semantic_shape",
            "terminal_forbidden_surface",
            "terminal_forbidden_category",
        ],
        "next_actions": [
            "add_bounded_claim_outcome_diagnostics",
            "add_bounded_terminal_forbidden_category_diagnostics",
            "run_provider_free_deterministic_reproduction",
        ],
        "prohibited_actions": [
            "retry_live_candidate",
            "prompt_rerun",
            "provider_protocol_change",
            "production_enablement",
        ],
        "provider_called_by_disposition": False,
        "automatic_retry": False,
        "production_enablement": False,
        "raw_source_content_persisted": False,
        "secret_scan_passed": True,
        "side_effects": dict(_FALSE_SIDE_EFFECTS),
    }
    _scan_string_values(result)
    return result


def finalize(*, input_path: Path, output_path: Path, expected_sha256: str) -> dict[str, Any]:
    try:
        input_resolved = input_path.resolve(strict=False)
        output_resolved = output_path.resolve(strict=False)
    except OSError as exc:
        raise SemanticFailureDispositionError("output:path") from exc
    _require(input_resolved != output_resolved, "output:input_alias")
    payload, input_sha256 = _load_input(input_path, expected_sha256)
    result = build_disposition(payload, input_sha256=input_sha256)
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise SemanticFailureDispositionError("output:unavailable") from exc
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    try:
        result = finalize(
            input_path=args.input,
            output_path=args.output,
            expected_sha256=args.expected_sha256,
        )
    except SemanticFailureDispositionError as exc:
        print(f"semantic_failure_disposition_status=fail:{exc}")
        return 2
    print(f"semantic_failure_disposition_status={result['status']}")
    print(f"semantic_failure_disposition_input_sha256={result['input_sha256']}")
    print(f"semantic_failure_disposition_output_sha256={_sha256_bytes(args.output.read_bytes())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
