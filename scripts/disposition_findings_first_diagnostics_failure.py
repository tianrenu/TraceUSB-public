from __future__ import annotations

"""Classify one hash-pinned Findings-first diagnostics failure offline.

Only the bounded live-quality artifact and its failed evidence index are read.
The classifier never opens the deleted Case, calls an LLM, or copies durable
identifiers, paths, raw provider content, or exception detail into its output.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Mapping


SCHEMA_VERSION = "traceusb.findings_first_diagnostics_failure_disposition.v1"
INPUT_SCHEMA_VERSION = "traceusb.live_minimax_agent_quality.v1"
INDEX_SCHEMA_VERSION = "traceusb.findings_first_diagnostics_aware_evidence_index.v1"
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
        "durable_outcome_unknown",
        "durable_tool_sequence",
        "durable_tool_sequence_authority",
        "durable_tool_sequence_valid",
        "elapsed_ms",
        "failure_codes",
        "failure_guidance",
        "model",
        "provider_called",
        "provider_diagnostics",
        "provider_diagnostics_valid",
        "raw_provider_content_persisted",
        "run_id",
        "runtime_event_diagnostics",
        "runtime_event_diagnostics_valid",
        "runtime_event_observation_state",
        "runtime_status",
        "scenario_id",
        "schema_version",
        "secret_scan_passed",
        "semantic_evaluator_entered",
        "status",
        "synthetic_input_only",
        "tool_call_counts_authority",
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
_FAILURE_GUIDANCE_KEYS = frozenset(
    {
        "advisory",
        "automatic_retry",
        "category",
        "code",
        "completed_tool_call_count",
        "confirmed_fact",
        "diagnostic_reason",
        "durable_tool_call_count",
        "failed_tool_call_count",
        "operator_next_action",
        "outcome_unknown_tool_call_count",
        "phase",
        "raw_error_detail_exposed",
        "raw_error_detail_included",
        "schema_version",
        "tool_call_counts_authority",
    }
)
_INDEX_KEYS = frozenset(
    {
        "candidate_status",
        "claim_diagnostic_item_count",
        "component_raw_not_indexed",
        "diagnostics_contract_status",
        "execution_scope",
        "items",
        "provider_called",
        "runtime_closure_reason",
        "runtime_event_observation_state",
        "schema_version",
        "secret_scan_passed",
        "semantic_evaluation",
        "status",
        "terminal_diagnostic_categories",
        "terminal_diagnostic_matched",
        "transport_status",
    }
)
_INDEX_ITEM_KEYS = frozenset({"bytes", "name", "sha256"})
_INDEX_ITEM_NAMES = (
    "artifact-scan.json",
    "component-summary.json",
    "exit-summary.json",
    "health-summary.json",
    "hygiene-summary.json",
    "live-quality-summary.json",
    "live-quality.json",
    "manifest-summary.json",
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
_EXPECTED_EVENT_COUNTS = {
    "thread_started": 1,
    "turn_started": 1,
    "agent_message_completed": 4,
    "mcp_tool_call_started": 3,
    "mcp_tool_call_completed": 3,
    "turn_completed": 0,
    "protocol_error": 4,
    "process_exited": 0,
}
_EXPECTED_ACCEPTED_COUNTS = {
    **_EXPECTED_EVENT_COUNTS,
    "agent_message_completed": 3,
}
_EXPECTED_EVENT_SEQUENCE = (
    "protocol_error",
    "thread_started",
    "protocol_error",
    "protocol_error",
    "protocol_error",
    "turn_started",
    "agent_message_completed",
    "mcp_tool_call_started",
    "mcp_tool_call_completed",
    "agent_message_completed",
    "mcp_tool_call_started",
    "mcp_tool_call_completed",
    "agent_message_completed",
    "mcp_tool_call_started",
    "mcp_tool_call_completed",
    "agent_message_completed",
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
_EXPECTED_MCP_COUNTS = {
    "request_accepted": 3,
    "running": 3,
    "completed": 3,
    "outcome_unknown": 1,
    "replay_completed": 0,
    "settled": 3,
}
_EXPECTED_TOOL_SEQUENCE = (
    ("case_status_read", "completed"),
    ("triage_correlation_analyze", "completed"),
    ("claim_propose", "outcome_unknown"),
)
_FALSE_SIDE_EFFECTS = {
    "calls_llm": False,
    "executes_commands": False,
    "writes_audit": False,
    "writes_case_db": False,
    "writes_files": False,
}
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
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


class DiagnosticsFailureDispositionError(ValueError):
    pass


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise DiagnosticsFailureDispositionError(code)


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


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DiagnosticsFailureDispositionError("input:duplicate_key")
        result[key] = value
    return result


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


def _load_json(
    path: Path,
    *,
    expected_sha256: str,
    code: str,
) -> tuple[dict[str, Any], str, int]:
    _require(type(expected_sha256) is str, f"{code}:expected_sha256")
    normalized = expected_sha256.lower()
    _require(_SHA256_RE.fullmatch(normalized) is not None, f"{code}:expected_sha256")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise DiagnosticsFailureDispositionError(f"{code}:unavailable") from exc
    _require(0 < len(data) <= MAX_INPUT_BYTES, f"{code}:size")
    actual_sha256 = _sha256_bytes(data)
    _require(actual_sha256 == normalized, f"{code}:sha256")
    try:
        payload = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_pairs,
        )
    except DiagnosticsFailureDispositionError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise DiagnosticsFailureDispositionError(f"{code}:json") from exc
    _require(isinstance(payload, dict), f"{code}:root")
    _scan_string_values(payload)
    return payload, actual_sha256, len(data)


def _validate_provider(value: Any) -> dict[str, Any]:
    provider = _exact_keys(value, _PROVIDER_KEYS, "provider")
    _require(
        provider["schema_version"] == "traceusb.minimax_gateway_diagnostics.v1",
        "provider:schema",
    )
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
        _require(
            _plain_bool(provider[key]) and provider[key] is expected,
            f"provider:{key}",
        )
    requests = provider["request_observations"]
    _require(isinstance(requests, list) and len(requests) == 4, "provider:requests")
    expected_results = ("completed", "completed", "completed", "cancelled")
    total_tool_calls = 0
    for ordinal, (item, expected_result) in enumerate(
        zip(requests, expected_results), 1
    ):
        request = _exact_keys(item, _PROVIDER_REQUEST_KEYS, "provider:request")
        _require(
            _plain_int(request["ordinal"]) and request["ordinal"] == ordinal,
            "provider:request_ordinal",
        )
        _require(
            _plain_bool(request["response_started"])
            and request["response_started"] is True,
            "provider:response_started",
        )
        _require(
            _plain_int(request["provider_event_count"])
            and 1 <= request["provider_event_count"] <= MAX_EVENTS,
            "provider:event_count",
        )
        _require(request["result_code"] == expected_result, "provider:result")
        _require(
            _plain_int(request["translated_tool_call_count"])
            and request["translated_tool_call_count"] == 1,
            "provider:translated_count",
        )
        total_tool_calls += request["translated_tool_call_count"]
    return {
        "request_count": len(requests),
        "result_codes": list(expected_results),
        "translated_tool_call_count": total_tool_calls,
    }


def _validate_count_map(
    value: Any,
    *,
    expected_keys: frozenset[str],
    expected_counts: Mapping[str, int],
    code: str,
) -> dict[str, int]:
    mapping = _exact_keys(value, expected_keys, code)
    for key, expected in expected_counts.items():
        item = mapping[key]
        _require(
            _plain_int(item) and 0 <= item <= MAX_EVENTS and item == expected,
            f"{code}:count",
        )
    return dict(mapping)


def _validate_runtime(value: Any) -> dict[str, Any]:
    runtime = _exact_keys(value, _RUNTIME_KEYS, "runtime")
    _require(
        runtime["schema_version"]
        == "traceusb.runtime_event_stream_diagnostics.v1",
        "runtime:schema",
    )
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
        "terminal_observed": False,
        "valid": True,
    }.items():
        _require(
            _plain_bool(runtime[key]) and runtime[key] is expected,
            f"runtime:{key}",
        )
    _require(runtime["closure_reason"] == "projector_error", "runtime:closure")
    _require(
        runtime["server_failure_code"] == "runtime_event_stream_failed",
        "runtime:server_failure_code",
    )
    event_counts = _validate_count_map(
        runtime["event_counts"],
        expected_keys=_RUNTIME_EVENT_KINDS,
        expected_counts=_EXPECTED_EVENT_COUNTS,
        code="runtime:event_counts",
    )
    accepted_counts = _validate_count_map(
        runtime["projector_accepted_counts"],
        expected_keys=_RUNTIME_EVENT_KINDS,
        expected_counts=_EXPECTED_ACCEPTED_COUNTS,
        code="runtime:accepted_counts",
    )
    for kind in _RUNTIME_EVENT_KINDS - {"agent_message_completed"}:
        _require(
            event_counts[kind] == accepted_counts[kind],
            "runtime:accepted_parity",
        )
    _require(
        event_counts["agent_message_completed"]
        - accepted_counts["agent_message_completed"]
        == 1,
        "runtime:projector_rejection_count",
    )
    events = runtime["events"]
    _require(
        isinstance(events, list) and len(events) == len(_EXPECTED_EVENT_SEQUENCE),
        "runtime:events",
    )
    observed: Counter[str] = Counter()
    for ordinal, (item, expected_kind) in enumerate(
        zip(events, _EXPECTED_EVENT_SEQUENCE), 1
    ):
        event = _exact_keys(item, frozenset({"ordinal", "kind"}), "runtime:event")
        _require(
            _plain_int(event["ordinal"]) and event["ordinal"] == ordinal,
            "runtime:event_ordinal",
        )
        _require(event["kind"] == expected_kind, "runtime:event_kind")
        observed[event["kind"]] += 1
    _require(dict(observed) == {k: v for k, v in event_counts.items() if v}, "runtime:event_multiset")
    _validate_count_map(
        runtime["mcp_stage_counts"],
        expected_keys=_MCP_STAGE_KINDS,
        expected_counts=_EXPECTED_MCP_COUNTS,
        code="runtime:mcp",
    )
    return {
        "observed_event_count": sum(event_counts.values()),
        "projector_accepted_event_count": sum(accepted_counts.values()),
        "agent_message_observed_count": event_counts["agent_message_completed"],
        "agent_message_projector_accepted_count": accepted_counts[
            "agent_message_completed"
        ],
    }


def _validate_failure_guidance(value: Any) -> None:
    guidance = _exact_keys(value, _FAILURE_GUIDANCE_KEYS, "guidance")
    _require(
        guidance["schema_version"] == "traceusb.agent_run_failure_guidance.v1",
        "guidance:schema",
    )
    for key, expected in {
        "advisory": True,
        "automatic_retry": False,
        "confirmed_fact": False,
        "raw_error_detail_exposed": False,
        "raw_error_detail_included": False,
    }.items():
        _require(
            _plain_bool(guidance[key]) and guidance[key] is expected,
            f"guidance:{key}",
        )
    for key, expected in {
        "durable_tool_call_count": 3,
        "completed_tool_call_count": 2,
        "failed_tool_call_count": 0,
        "outcome_unknown_tool_call_count": 1,
    }.items():
        _require(
            _plain_int(guidance[key]) and guidance[key] == expected,
            f"guidance:{key}",
        )
    for key, expected in {
        "category": "unknown_runtime_failure",
        "code": "unknown_runtime_failure",
        "diagnostic_reason": "unknown_runtime_failure_boundary",
        "operator_next_action": "review_unknown_outcome",
        "phase": "unknown",
        "tool_call_counts_authority": "durable_aggregate",
    }.items():
        _require(guidance[key] == expected, f"guidance:{key}")


def _validate_live(payload: dict[str, Any]) -> dict[str, Any]:
    top = _exact_keys(payload, _TOP_LEVEL_KEYS, "top")
    _require(top["schema_version"] == INPUT_SCHEMA_VERSION, "top:schema")
    _require(top["status"] == "transport_failed", "top:status")
    _require(top["model"] == "MiniMax-M3", "top:model")
    _require(
        type(top["observed_at"]) is str and bool(top["observed_at"]),
        "top:observed_at",
    )
    for key, expected in {
        "provider_called": True,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "synthetic_input_only": True,
        "transport_and_quality_separated": True,
    }.items():
        _require(
            _plain_bool(top[key]) and top[key] is expected,
            f"top:{key}",
        )
    _require(
        _plain_int(top["registry_tool_count"])
        and top["registry_tool_count"] == 42,
        "top:registry",
    )
    scenarios = top["scenarios"]
    _require(isinstance(scenarios, list) and len(scenarios) == 1, "top:scenario_count")
    scenario = _exact_keys(scenarios[0], _SCENARIO_KEYS, "scenario")
    _require(scenario["schema_version"] == INPUT_SCHEMA_VERSION, "scenario:schema")
    _require(scenario["status"] == "transport_failed", "scenario:status")
    _require(
        scenario["scenario_id"] == "independent_security_finding", "scenario:id"
    )
    _require(scenario["model"] == "MiniMax-M3", "scenario:model")
    _require(_bounded_identifier(scenario["case_id"]), "scenario:case_id")
    _require(_bounded_identifier(scenario["run_id"]), "scenario:run_id")
    _require(
        _plain_int(scenario["elapsed_ms"])
        and 0 <= scenario["elapsed_ms"] <= 24 * 60 * 60 * 1000,
        "scenario:elapsed",
    )
    for key, expected in {
        "provider_called": True,
        "provider_diagnostics_valid": True,
        "runtime_event_diagnostics_valid": True,
        "durable_tool_sequence_valid": True,
        "durable_outcome_unknown": True,
        "automatic_retry": False,
        "semantic_evaluator_entered": False,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "case_cleanup": True,
        "synthetic_input_only": True,
    }.items():
        _require(
            _plain_bool(scenario[key]) and scenario[key] is expected,
            f"scenario:{key}",
        )
    _require(
        scenario["runtime_event_observation_state"] == "closed",
        "scenario:runtime_observation",
    )
    _require(scenario["runtime_status"] == "interrupted", "scenario:runtime_status")
    _require(
        scenario["durable_tool_sequence_authority"] == "durable_aggregate",
        "scenario:sequence_authority",
    )
    _require(
        scenario["tool_call_counts_authority"] == "durable_aggregate",
        "scenario:count_authority",
    )
    _require(
        scenario["failure_codes"] == ["unknown_runtime_failure"],
        "scenario:failure_codes",
    )
    sequence = scenario["durable_tool_sequence"]
    _require(
        isinstance(sequence, list) and len(sequence) == len(_EXPECTED_TOOL_SEQUENCE),
        "scenario:sequence",
    )
    for ordinal, (item, (tool_name, status)) in enumerate(
        zip(sequence, _EXPECTED_TOOL_SEQUENCE), 1
    ):
        _require(
            isinstance(item, dict)
            and set(item) == {"ordinal", "status", "tool_name"},
            "scenario:sequence_item",
        )
        _require(
            item == {"ordinal": ordinal, "status": status, "tool_name": tool_name},
            "scenario:sequence_value",
        )
    provider_summary = _validate_provider(scenario["provider_diagnostics"])
    runtime_summary = _validate_runtime(scenario["runtime_event_diagnostics"])
    _validate_failure_guidance(scenario["failure_guidance"])
    return {
        "provider": provider_summary,
        "runtime": runtime_summary,
        "durable_tool_call_count": len(sequence),
        "durable_completed_tool_call_count": sum(
            item["status"] == "completed" for item in sequence
        ),
        "durable_outcome_unknown_tool_call_count": sum(
            item["status"] == "outcome_unknown" for item in sequence
        ),
    }


def _validate_index(
    payload: dict[str, Any],
    *,
    live_sha256: str,
    live_bytes: int,
) -> dict[str, Any]:
    index = _exact_keys(payload, _INDEX_KEYS, "index")
    _require(index["schema_version"] == INDEX_SCHEMA_VERSION, "index:schema")
    for key, expected in {
        "status": "fail",
        "candidate_status": "transport_failed",
        "transport_status": "transport_failed",
        "semantic_evaluation": "not_entered",
        "runtime_event_observation_state": "closed",
        "runtime_closure_reason": "projector_error",
        "diagnostics_contract_status": "not_applicable",
        "execution_scope": "single synthetic MiniMax Findings-first diagnostics-aware candidate",
    }.items():
        _require(index[key] == expected, f"index:{key}")
    for key, expected in {
        "provider_called": True,
        "secret_scan_passed": True,
        "component_raw_not_indexed": True,
        "terminal_diagnostic_matched": False,
    }.items():
        _require(
            _plain_bool(index[key]) and index[key] is expected,
            f"index:{key}",
        )
    _require(
        _plain_int(index["claim_diagnostic_item_count"])
        and index["claim_diagnostic_item_count"] == 0,
        "index:claim_diagnostic_item_count",
    )
    _require(index["terminal_diagnostic_categories"] == [], "index:terminal_categories")
    items = index["items"]
    _require(
        isinstance(items, list) and len(items) == len(_INDEX_ITEM_NAMES),
        "index:items",
    )
    names: list[str] = []
    live_linked = False
    for item, expected_name in zip(items, _INDEX_ITEM_NAMES):
        member = _exact_keys(item, _INDEX_ITEM_KEYS, "index:item")
        _require(member["name"] == expected_name, "index:item_name")
        _require(
            _plain_int(member["bytes"])
            and 0 < member["bytes"] <= MAX_INPUT_BYTES,
            "index:item_bytes",
        )
        _require(
            type(member["sha256"]) is str
            and _SHA256_RE.fullmatch(member["sha256"]) is not None,
            "index:item_sha256",
        )
        names.append(member["name"])
        if member["name"] == "live-quality.json":
            _require(member["sha256"] == live_sha256, "index:live_sha256")
            _require(member["bytes"] == live_bytes, "index:live_bytes")
            live_linked = True
    _require(len(names) == len(set(names)), "index:item_duplicate")
    _require(live_linked, "index:live_missing")
    return {"item_count": len(items), "live_input_linked": live_linked}


def build_disposition(
    live_payload: dict[str, Any],
    index_payload: dict[str, Any],
    *,
    live_sha256: str,
    live_bytes: int,
    index_sha256: str,
) -> dict[str, Any]:
    live = _validate_live(live_payload)
    index = _validate_index(
        index_payload,
        live_sha256=live_sha256,
        live_bytes=live_bytes,
    )
    result = {
        "schema_version": SCHEMA_VERSION,
        "status": "pass",
        "inputs": {
            "live_quality_sha256": live_sha256,
            "failed_evidence_index_sha256": index_sha256,
            "failed_evidence_index_status": "fail",
            "failed_evidence_index_item_count": index["item_count"],
            "failed_evidence_index_links_live_input": index["live_input_linked"],
        },
        "source_candidate": {
            "candidate_status": "transport_failed",
            "scenario_id": "independent_security_finding",
            "provider_called_in_source_candidate": True,
            "provider_request_count": live["provider"]["request_count"],
            "provider_result_codes": live["provider"]["result_codes"],
            "provider_translated_tool_call_count": live["provider"][
                "translated_tool_call_count"
            ],
            "runtime_status": "interrupted",
            "runtime_event_observation_state": "closed",
            "runtime_closure_reason": "projector_error",
            "runtime_server_failure_code": "runtime_event_stream_failed",
            "runtime_observed_event_count": live["runtime"]["observed_event_count"],
            "runtime_projector_accepted_event_count": live["runtime"][
                "projector_accepted_event_count"
            ],
            "agent_message_observed_count": live["runtime"][
                "agent_message_observed_count"
            ],
            "agent_message_projector_accepted_count": live["runtime"][
                "agent_message_projector_accepted_count"
            ],
            "durable_tool_call_count": live["durable_tool_call_count"],
            "durable_completed_tool_call_count": live[
                "durable_completed_tool_call_count"
            ],
            "durable_outcome_unknown_tool_call_count": live[
                "durable_outcome_unknown_tool_call_count"
            ],
            "claim_tool_durable_status": "outcome_unknown",
            "scenario_failure_code": "unknown_runtime_failure",
            "semantic_evaluator_entered": False,
        },
        "classification": {
            "transport_classification_authority": "not_reliably_finalized",
            "projector_failure_observed": True,
            "projector_failure_detail": "unavailable",
            "claim_outcome": "outcome_unknown_no_replay",
            "claim_side_effect_completion": "undetermined",
            "failure_code_coherence": "mismatch_observed",
            "failure_code_mismatch_cause": "undetermined",
            "semantic_diagnostics": "not_applicable",
            "root_cause": "undetermined_from_bounded_v1",
        },
        "unknowns": [
            "projector_exception_class_or_message",
            "pending_checkpoint_same_millisecond_collision",
            "claim_side_effect_completion",
            "provider_cancel_origin",
            "failure_code_mismatch_cause",
        ],
        "next_actions": [
            "run_projector_exception_after_durable_tool_call_fault",
            "run_pending_checkpoint_same_millisecond_collision_fault",
            "verify_outcome_unknown_no_replay",
            "verify_durable_server_failure_code_coherence",
        ],
        "prohibited_actions": [
            "retry_live_candidate",
            "prompt_rerun",
            "provider_protocol_change",
            "relax_finalizer",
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


def finalize(
    *,
    live_input_path: Path,
    failed_index_path: Path,
    output_path: Path,
    expected_live_sha256: str,
    expected_index_sha256: str,
) -> dict[str, Any]:
    try:
        live_resolved = live_input_path.resolve(strict=False)
        index_resolved = failed_index_path.resolve(strict=False)
        output_resolved = output_path.resolve(strict=False)
    except OSError as exc:
        raise DiagnosticsFailureDispositionError("output:path") from exc
    _require(live_resolved != index_resolved, "input:alias")
    _require(output_resolved not in {live_resolved, index_resolved}, "output:input_alias")
    live_payload, live_sha256, live_bytes = _load_json(
        live_input_path,
        expected_sha256=expected_live_sha256,
        code="live",
    )
    index_payload, index_sha256, _ = _load_json(
        failed_index_path,
        expected_sha256=expected_index_sha256,
        code="index",
    )
    result = build_disposition(
        live_payload,
        index_payload,
        live_sha256=live_sha256,
        live_bytes=live_bytes,
        index_sha256=index_sha256,
    )
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise DiagnosticsFailureDispositionError("output:unavailable") from exc
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-input", type=Path, required=True)
    parser.add_argument("--failed-index", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-live-sha256", required=True)
    parser.add_argument("--expected-index-sha256", required=True)
    args = parser.parse_args()
    try:
        result = finalize(
            live_input_path=args.live_input,
            failed_index_path=args.failed_index,
            output_path=args.output,
            expected_live_sha256=args.expected_live_sha256,
            expected_index_sha256=args.expected_index_sha256,
        )
    except DiagnosticsFailureDispositionError as exc:
        print(f"diagnostics_failure_disposition_status=fail:{exc}")
        return 2
    print(f"diagnostics_failure_disposition_status={result['status']}")
    print(
        "diagnostics_failure_disposition_live_sha256="
        f"{result['inputs']['live_quality_sha256']}"
    )
    print(
        "diagnostics_failure_disposition_index_sha256="
        f"{result['inputs']['failed_evidence_index_sha256']}"
    )
    print(
        "diagnostics_failure_disposition_output_sha256="
        f"{_sha256_bytes(args.output.read_bytes())}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
