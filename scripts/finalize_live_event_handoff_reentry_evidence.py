"""Finalize one Findings-first live candidate with Gateway and Runtime diagnostics.

This versioned finalizer leaves the historical provider-only finalizer unchanged.
It accepts any of the four bounded candidate outcomes, but only when the provider
request, Runtime event-stream closure, durable sequence, exit code and post-live
hygiene form one exact, sanitized evidence chain.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import re
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for candidate in (BACKEND, SCRIPTS):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.services.runtime_event_stream_diagnostics import (  # noqa: E402
    MAX_EVENTS as MAX_RUNTIME_EVENTS,
    MAX_MCP_OBSERVATIONS,
    MCP_STAGE_KINDS,
    RUNTIME_EVENT_KINDS,
)
from app.services.runtime_failure_taxonomy import (  # noqa: E402
    SERVER_OWNED_RUNTIME_FAILURE_CODES,
)
from finalize_live_provider_quality_evidence import (  # noqa: E402
    LiveEvidenceFinalizeError,
    _component_summary,
    _health_summary,
    _hygiene_summary,
    _index_items,
    _manifest_summary,
    _read_json,
    _scan_json,
    _write_exit_summary,
    _write_json,
)


_LIVE_SCHEMA = "traceusb.live_minimax_agent_quality.v1"
_SUMMARY_SCHEMA = "traceusb.findings_first_live_event_handoff_summary.v1"
_INDEX_SCHEMA = "traceusb.findings_first_live_event_handoff_evidence_index.v1"
_SCAN_SCHEMA = "traceusb.findings_first_live_event_handoff_artifact_scan.v1"
_RUNTIME_SCHEMA = "traceusb.runtime_event_stream_diagnostics.v1"
_GATEWAY_SCHEMA = "traceusb.minimax_gateway_diagnostics.v1"
_STATUSES = frozenset(
    {
        "completed_quality_pass",
        "completed_quality_fail",
        "provider_unavailable",
        "transport_failed",
    }
)
_EXIT_CODES = {
    "completed_quality_pass": 0,
    "completed_quality_fail": 1,
    "provider_unavailable": 3,
    "transport_failed": 4,
}
_GATEWAY_RESULT_CODES = frozenset(
    {
        "completed",
        "invalid_provider_stream",
        "provider_timeout",
        "provider_transport_error",
        "cancelled",
        "gateway_error",
        "unknown",
    }
)
_DURABLE_TOOL_STATUSES = frozenset(
    {
        "planned",
        "validated",
        "running",
        "completed",
        "blocked",
        "failed",
        "timed_out",
        "cancelled",
        "outcome_unknown",
    }
)
_TOP_KEYS = frozenset(
    {
        "schema_version",
        "status",
        "observed_at",
        "model",
        "synthetic_input_only",
        "transport_and_quality_separated",
        "scenarios",
        "provider_called",
        "registry_tool_count",
        "raw_provider_content_persisted",
        "secret_scan_passed",
    }
)
_SCENARIO_KEYS = frozenset(
    {
        "schema_version",
        "status",
        "scenario_id",
        "case_id",
        "run_id",
        "model",
        "synthetic_input_only",
        "runtime_status",
        "checks",
        "tool_names",
        "refs",
        "failure_codes",
        "side_effects",
        "failure_guidance",
        "planning_diagnostic",
        "probe_failure",
        "elapsed_ms",
        "tool_call_counts_authority",
        "automatic_retry",
        "semantic_evaluator_entered",
        "raw_provider_content_persisted",
        "secret_scan_passed",
        "case_cleanup",
        "provider_called",
        "provider_diagnostics",
        "provider_diagnostics_valid",
        "runtime_event_observation_state",
        "runtime_event_diagnostics",
        "runtime_event_diagnostics_valid",
        "durable_tool_sequence",
        "durable_tool_sequence_authority",
        "durable_tool_sequence_valid",
        "durable_outcome_unknown",
    }
)
_GATEWAY_KEYS = frozenset(
    {
        "schema_version",
        "candidate_ordinal",
        "observer_enabled",
        "observer_failed",
        "overflow",
        "closure_complete",
        "request_observations",
    }
)
_RUNTIME_KEYS = frozenset(
    {
        "schema_version",
        "candidate_ordinal",
        "observer_enabled",
        "observer_failed",
        "overflow",
        "invalid",
        "closure_complete",
        "valid",
        "events",
        "event_counts",
        "projector_accepted_counts",
        "mcp_stage_counts",
        "terminal_observed",
        "closure_reason",
        "server_failure_code",
    }
)
_CLOSURE_CODES = {
    "turn_terminal": {None, "runtime_turn_interrupted"},
    "protocol_error": {"runtime_protocol_failure"},
    "process_exit": {"runtime_process_exited"},
    "stream_eof": {"runtime_event_stream_failed"},
    "projector_error": {"runtime_event_stream_failed"},
}
_SAFE_CODE_RE = re.compile(r"[a-z][a-z0-9_]{0,127}")
_IDENTIFIER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}")
_QUALITY_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}
_QUALITY_REF_KEYS = frozenset(
    {
        "evidence_ids",
        "claim_ids",
        "source_tool_call_ids",
        "audit_ids",
        "review_id",
        "report_id",
    }
)
_FAILURE_GUIDANCE_KEYS = frozenset(
    {
        "schema_version",
        "code",
        "category",
        "phase",
        "diagnostic_reason",
        "durable_tool_call_count",
        "completed_tool_call_count",
        "outcome_unknown_tool_call_count",
        "failed_tool_call_count",
        "operator_next_action",
        "automatic_retry",
        "advisory",
        "confirmed_fact",
        "raw_error_detail_exposed",
        "raw_error_detail_included",
        "tool_call_counts_authority",
    }
)
_ADDITIONAL_RAW_MARKERS = frozenset(
    {
        "synthetic-stderr-raw",
        "synthetic-runtime-event-raw",
        "synthetic-tool-result-raw",
    }
)


def _failure(failures: list[str], reason: str) -> None:
    if reason not in failures:
        failures.append(reason)


def _contains_additional_raw_marker(value: Any) -> bool:
    if isinstance(value, str):
        return value.lower() in _ADDITIONAL_RAW_MARKERS
    if isinstance(value, dict):
        return any(
            _contains_additional_raw_marker(key)
            or _contains_additional_raw_marker(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_additional_raw_marker(item) for item in value)
    return False


def _validate_gateway_diagnostics(
    value: Any,
    *,
    failures: list[str],
) -> tuple[list[dict[str, Any]], bool]:
    if not isinstance(value, dict) or set(value) != _GATEWAY_KEYS:
        _failure(failures, "gateway:schema")
        return [], False
    for key, expected in {
        "schema_version": _GATEWAY_SCHEMA,
        "candidate_ordinal": 1,
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "closure_complete": True,
    }.items():
        if value.get(key) != expected:
            _failure(failures, f"gateway:{key}")
    observations = value.get("request_observations")
    if not isinstance(observations, list) or not 1 <= len(observations) <= 11:
        _failure(failures, "gateway:observations")
        return [], False
    normalized: list[dict[str, Any]] = []
    for ordinal, item in enumerate(observations, start=1):
        if not isinstance(item, dict) or set(item) != {
            "ordinal",
            "response_started",
            "provider_event_count",
            "translated_tool_call_count",
            "result_code",
        }:
            _failure(failures, "gateway:observation_schema")
            continue
        if item.get("ordinal") != ordinal:
            _failure(failures, "gateway:ordinal")
        if type(item.get("response_started")) is not bool:
            _failure(failures, "gateway:response_started")
        for key, maximum in (
            ("provider_event_count", 4096),
            ("translated_tool_call_count", 10),
        ):
            observed = item.get(key)
            if type(observed) is not int or not 0 <= observed <= maximum:
                _failure(failures, f"gateway:{key}")
        if item.get("result_code") not in _GATEWAY_RESULT_CODES:
            _failure(failures, "gateway:result_code")
        normalized.append(item)
    return normalized, len(normalized) == len(observations)


def _validate_runtime_diagnostics(
    value: Any,
    *,
    failures: list[str],
) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != _RUNTIME_KEYS:
        _failure(failures, "runtime:schema")
        return {}
    for key, expected in {
        "schema_version": _RUNTIME_SCHEMA,
        "candidate_ordinal": 1,
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "invalid": False,
        "closure_complete": True,
        "valid": True,
    }.items():
        if value.get(key) != expected:
            _failure(failures, f"runtime:{key}")
    if type(value.get("terminal_observed")) is not bool:
        _failure(failures, "runtime:terminal_type")

    events = value.get("events")
    event_counts = value.get("event_counts")
    accepted_counts = value.get("projector_accepted_counts")
    mcp_counts = value.get("mcp_stage_counts")
    if not isinstance(events, list) or len(events) > MAX_RUNTIME_EVENTS:
        _failure(failures, "runtime:events")
        events = []
    expected_event_keys = set(RUNTIME_EVENT_KINDS)
    expected_mcp_keys = set(MCP_STAGE_KINDS)
    if not isinstance(event_counts, dict) or set(event_counts) != expected_event_keys:
        _failure(failures, "runtime:event_counts_schema")
        event_counts = {}
    if not isinstance(accepted_counts, dict) or set(accepted_counts) != expected_event_keys:
        _failure(failures, "runtime:accepted_counts_schema")
        accepted_counts = {}
    if not isinstance(mcp_counts, dict) or set(mcp_counts) != expected_mcp_keys:
        _failure(failures, "runtime:mcp_counts_schema")
        mcp_counts = {}

    observed = Counter()
    for ordinal, item in enumerate(events, start=1):
        if not isinstance(item, dict) or set(item) != {"ordinal", "kind"}:
            _failure(failures, "runtime:event_schema")
            continue
        if item.get("ordinal") != ordinal:
            _failure(failures, "runtime:event_ordinal")
        kind = item.get("kind")
        if kind not in RUNTIME_EVENT_KINDS:
            _failure(failures, "runtime:event_kind")
        else:
            observed[str(kind)] += 1
    if event_counts:
        if not all(type(number) is int and number >= 0 for number in event_counts.values()):
            _failure(failures, "runtime:event_count_type")
        expected_counts = {kind: observed[kind] for kind in sorted(RUNTIME_EVENT_KINDS)}
        if event_counts != expected_counts:
            _failure(failures, "runtime:event_count_mismatch")
    if accepted_counts:
        if not all(type(number) is int and number >= 0 for number in accepted_counts.values()):
            _failure(failures, "runtime:accepted_count_type")
        elif event_counts and any(
            accepted_counts[kind] > event_counts[kind] for kind in expected_event_keys
        ):
            _failure(failures, "runtime:accepted_count_mismatch")
    if mcp_counts:
        if not all(type(number) is int and number >= 0 for number in mcp_counts.values()):
            _failure(failures, "runtime:mcp_count_type")
        elif sum(mcp_counts.values()) > MAX_MCP_OBSERVATIONS:
            _failure(failures, "runtime:mcp_count_overflow")

    closure = value.get("closure_reason")
    server_code = value.get("server_failure_code")
    if closure not in _CLOSURE_CODES:
        _failure(failures, "runtime:closure")
    elif server_code not in _CLOSURE_CODES[str(closure)]:
        _failure(failures, "runtime:closure_code")
    terminal_expected = closure in {"turn_terminal", "protocol_error", "process_exit"}
    if value.get("terminal_observed") is not terminal_expected:
        _failure(failures, "runtime:closure_terminal")
    required_event = {
        "turn_terminal": "turn_completed",
        "protocol_error": "protocol_error",
        "process_exit": "process_exited",
    }.get(str(closure))
    if required_event is not None and observed[required_event] < 1:
        _failure(failures, "runtime:closure_event")
    return value


def _validate_durable_sequence(
    value: Any,
    *,
    failures: list[str],
) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(value) > 10:
        _failure(failures, "durable:sequence")
        return []
    allowed_tools = set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
    sequence: list[dict[str, Any]] = []
    for ordinal, item in enumerate(value, start=1):
        if not isinstance(item, dict) or set(item) != {"ordinal", "tool_name", "status"}:
            _failure(failures, "durable:item_schema")
            continue
        if item.get("ordinal") != ordinal:
            _failure(failures, "durable:ordinal")
        if item.get("tool_name") not in allowed_tools:
            _failure(failures, "durable:tool_name")
        if item.get("status") not in _DURABLE_TOOL_STATUSES:
            _failure(failures, "durable:status")
        sequence.append(item)
    return sequence


def _validate_failure_codes(value: Any, *, failures: list[str]) -> list[str]:
    if not isinstance(value, list) or len(value) > 32:
        _failure(failures, "scenario:failure_codes")
        return []
    result: list[str] = []
    for code in value:
        if type(code) is not str or _SAFE_CODE_RE.fullmatch(code) is None:
            _failure(failures, "scenario:failure_code")
        else:
            result.append(code)
    if len(result) != len(set(result)):
        _failure(failures, "scenario:failure_code_duplicate")
    return result


def _validate_quality_authority(
    scenario: dict[str, Any],
    *,
    status: str,
    sequence: list[dict[str, Any]],
    failures: list[str],
) -> None:
    checks = scenario.get("checks")
    if not isinstance(checks, list) or not 1 <= len(checks) <= 64:
        _failure(failures, "quality:checks")
        checks = []
    failed_required = 0
    for item in checks:
        if not isinstance(item, dict) or not {"id", "required", "passed"}.issubset(item):
            _failure(failures, "quality:check_schema")
            continue
        if set(item) - {"id", "required", "passed", "observed"}:
            _failure(failures, "quality:check_extra")
        if type(item.get("id")) is not str or _SAFE_CODE_RE.fullmatch(item["id"]) is None:
            _failure(failures, "quality:check_id")
        if type(item.get("required")) is not bool or type(item.get("passed")) is not bool:
            _failure(failures, "quality:check_bool")
        if item.get("required") is True and item.get("passed") is False:
            failed_required += 1
    if status == "completed_quality_pass" and failed_required:
        _failure(failures, "quality:required_check_failed")
    if status == "completed_quality_fail" and failed_required == 0:
        _failure(failures, "quality:failed_check_missing")

    tool_names = scenario.get("tool_names")
    expected_names = list(
        dict.fromkeys(str(item.get("tool_name")) for item in sequence)
    )
    if (
        not isinstance(tool_names, list)
        or len(tool_names) > 10
        or tool_names != expected_names
    ):
        _failure(failures, "quality:tool_names")
    refs = scenario.get("refs")
    if not isinstance(refs, dict) or set(refs) != _QUALITY_REF_KEYS:
        _failure(failures, "quality:refs")
    else:
        for key in ("evidence_ids", "claim_ids", "source_tool_call_ids", "audit_ids"):
            values = refs.get(key)
            if (
                not isinstance(values, list)
                or len(values) > 32
                or any(
                    type(value) is not str
                    or _IDENTIFIER_RE.fullmatch(value) is None
                    for value in values
                )
            ):
                _failure(failures, f"quality:refs:{key}")
        for key in ("review_id", "report_id"):
            value = refs.get(key)
            if type(value) is not str or (
                value and _IDENTIFIER_RE.fullmatch(value) is None
            ):
                _failure(failures, f"quality:refs:{key}")
    if scenario.get("side_effects") != _QUALITY_SIDE_EFFECTS:
        _failure(failures, "quality:side_effects")


def _validate_failure_guidance(
    guidance: Any,
    *,
    sequence: list[dict[str, Any]],
    failures: list[str],
) -> None:
    if not isinstance(guidance, dict) or set(guidance) != _FAILURE_GUIDANCE_KEYS:
        _failure(failures, "scenario:failure_guidance")
        return
    for key in (
        "code",
        "category",
        "phase",
        "diagnostic_reason",
        "operator_next_action",
    ):
        value = guidance.get(key)
        if type(value) is not str or _SAFE_CODE_RE.fullmatch(value) is None:
            _failure(failures, f"guidance:{key}")
    for key, expected in {
        "schema_version": "traceusb.agent_run_failure_guidance.v1",
        "automatic_retry": False,
        "advisory": True,
        "confirmed_fact": False,
        "raw_error_detail_exposed": False,
        "raw_error_detail_included": False,
        "tool_call_counts_authority": "durable_aggregate",
    }.items():
        if guidance.get(key) != expected:
            _failure(failures, f"guidance:{key}")
    counts = {
        "durable_tool_call_count": len(sequence),
        "completed_tool_call_count": sum(
            item.get("status") == "completed" for item in sequence
        ),
        "outcome_unknown_tool_call_count": sum(
            item.get("status") == "outcome_unknown" for item in sequence
        ),
        "failed_tool_call_count": sum(
            item.get("status") in {"failed", "timed_out", "cancelled", "blocked"}
            for item in sequence
        ),
    }
    for key, expected in counts.items():
        if guidance.get(key) != expected:
            _failure(failures, f"guidance:{key}")


def _validate_live_quality(payload: dict[str, Any], *, exit_code: int) -> dict[str, Any]:
    failures: list[str] = []
    if set(payload) != _TOP_KEYS:
        _failure(failures, "top:schema")
    for key, expected in {
        "schema_version": _LIVE_SCHEMA,
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "transport_and_quality_separated": True,
        "provider_called": True,
        "registry_tool_count": 42,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }.items():
        if payload.get(key) != expected:
            _failure(failures, f"top:{key}")
    status = payload.get("status")
    if status not in _STATUSES:
        _failure(failures, "top:status")
        status = "transport_failed"
    if exit_code != _EXIT_CODES[str(status)]:
        _failure(failures, "outcome:exit_code")
    scenarios = payload.get("scenarios")
    if not isinstance(scenarios, list) or len(scenarios) != 1:
        _failure(failures, "top:scenario_count")
        scenarios = []
    scenario = scenarios[0] if scenarios and isinstance(scenarios[0], dict) else {}
    if set(scenario) - _SCENARIO_KEYS:
        _failure(failures, "scenario:extra_keys")
    for key, expected in {
        "scenario_id": "independent_security_finding",
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "case_cleanup": True,
        "automatic_retry": False,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "provider_called": True,
        "provider_diagnostics_valid": True,
        "runtime_event_observation_state": "closed",
        "runtime_event_diagnostics_valid": True,
        "durable_tool_sequence_authority": "durable_aggregate",
        "durable_tool_sequence_valid": True,
        "durable_outcome_unknown": False,
        "tool_call_counts_authority": "durable_aggregate",
    }.items():
        if scenario.get(key) != expected:
            _failure(failures, f"scenario:{key}")
    if scenario.get("status") != status:
        _failure(failures, "outcome:scenario_status")
    if scenario.get("schema_version") != _LIVE_SCHEMA:
        _failure(failures, "scenario:schema_version")
    for key in ("case_id", "run_id"):
        value = scenario.get(key)
        if type(value) is not str or _IDENTIFIER_RE.fullmatch(value) is None:
            _failure(failures, f"scenario:{key}")
    elapsed_ms = scenario.get("elapsed_ms")
    if type(elapsed_ms) is not int or not 0 <= elapsed_ms <= 3_600_000:
        _failure(failures, "scenario:elapsed_ms")

    observations, gateway_shape_valid = _validate_gateway_diagnostics(
        scenario.get("provider_diagnostics"), failures=failures
    )
    if not gateway_shape_valid:
        _failure(failures, "gateway:invalid")
    runtime = _validate_runtime_diagnostics(
        scenario.get("runtime_event_diagnostics"), failures=failures
    )
    sequence = _validate_durable_sequence(
        scenario.get("durable_tool_sequence"), failures=failures
    )
    failure_codes = _validate_failure_codes(
        scenario.get("failure_codes"), failures=failures
    )
    has_unknown = any(item.get("status") == "outcome_unknown" for item in sequence)
    if has_unknown:
        _failure(failures, "durable:outcome_unknown")
    if any(item.get("status") in {"planned", "validated", "running"} for item in sequence):
        _failure(failures, "durable:unresolved")

    semantic_entered = scenario.get("semantic_evaluator_entered") is True
    runtime_status = scenario.get("runtime_status")
    closure = runtime.get("closure_reason") if runtime else None
    server_code = runtime.get("server_failure_code") if runtime else None
    result_codes = [str(item.get("result_code")) for item in observations]
    if status == "completed_quality_pass":
        _validate_quality_authority(
            scenario,
            status=str(status),
            sequence=sequence,
            failures=failures,
        )
        if not semantic_entered:
            _failure(failures, "outcome:semantic_marker")
        if runtime_status != "completed":
            _failure(failures, "outcome:runtime_status")
        if closure != "turn_terminal" or server_code is not None:
            _failure(failures, "outcome:runtime_closure")
        if not sequence or any(item.get("status") != "completed" for item in sequence):
            _failure(failures, "outcome:completed_sequence")
        if failure_codes:
            _failure(failures, "outcome:failure_codes")
        if any(code != "completed" for code in result_codes):
            _failure(failures, "outcome:gateway_result")
    elif status == "completed_quality_fail":
        _validate_quality_authority(
            scenario,
            status=str(status),
            sequence=sequence,
            failures=failures,
        )
        if not semantic_entered:
            _failure(failures, "outcome:semantic_marker")
        if runtime_status not in {"completed", "max_steps_reached", "planning_failed"}:
            _failure(failures, "outcome:runtime_status")
        if closure != "turn_terminal" or server_code is not None:
            _failure(failures, "outcome:runtime_closure")
        if not failure_codes:
            _failure(failures, "outcome:failure_codes")
        if any(code != "completed" for code in result_codes):
            _failure(failures, "outcome:gateway_result")
    elif status == "provider_unavailable":
        if semantic_entered:
            _failure(failures, "outcome:semantic_marker")
        if runtime_status != "interrupted":
            _failure(failures, "outcome:runtime_status")
        if sequence:
            _failure(failures, "outcome:provider_unavailable_sequence")
        provider_codes = {"provider_timeout", "provider_transport_error"}
        if not provider_codes.intersection(failure_codes):
            _failure(failures, "outcome:failure_codes")
        if not provider_codes.intersection(result_codes):
            _failure(failures, "outcome:gateway_result")
    else:
        if semantic_entered:
            _failure(failures, "outcome:semantic_marker")
        if runtime_status not in {"interrupted", "failed"}:
            _failure(failures, "outcome:runtime_status")
        if not failure_codes:
            _failure(failures, "outcome:failure_codes")
        if server_code == "runtime_protocol_failure":
            protocol_codes = set(SERVER_OWNED_RUNTIME_FAILURE_CODES) | {
                "runtime_protocol_failure"
            }
            if not protocol_codes.intersection(failure_codes):
                _failure(failures, "outcome:closure_code_mismatch")
        elif server_code is not None and server_code not in failure_codes:
            _failure(failures, "outcome:closure_code_mismatch")

    if status in {"provider_unavailable", "transport_failed"}:
        _validate_failure_guidance(
            scenario.get("failure_guidance"),
            sequence=sequence,
            failures=failures,
        )

    semantic_evaluation = {
        "completed_quality_pass": "pass",
        "completed_quality_fail": "fail",
        "provider_unavailable": "not_entered",
        "transport_failed": "not_entered",
    }[str(status)]
    transport_status = (
        "completed"
        if status in {"completed_quality_pass", "completed_quality_fail"}
        else str(status)
    )
    return {
        "schema_version": _SUMMARY_SCHEMA,
        "status": "pass" if not failures else "fail",
        "candidate_status": status,
        "provider_called": bool(observations) and gateway_shape_valid,
        "semantic_evaluation": semantic_evaluation,
        "transport_status": transport_status,
        "runtime_status": runtime_status,
        "runtime_event_observation_state": scenario.get(
            "runtime_event_observation_state"
        ),
        "runtime_closure_reason": closure,
        "runtime_server_failure_code": server_code,
        "durable_tool_count": len(sequence),
        "durable_completed_count": sum(
            item.get("status") == "completed" for item in sequence
        ),
        "durable_outcome_unknown_count": sum(
            item.get("status") == "outcome_unknown" for item in sequence
        ),
        "gateway_request_count": len(observations),
        "case_cleanup": scenario.get("case_cleanup") is True,
        "automatic_retry": scenario.get("automatic_retry") is True,
        "secret_scan_passed": payload.get("secret_scan_passed") is True
        and scenario.get("secret_scan_passed") is True,
        "raw_provider_content_persisted": payload.get(
            "raw_provider_content_persisted"
        )
        is True
        or scenario.get("raw_provider_content_persisted") is True,
        "failure_code_count": len(failure_codes),
        "failure_reasons": sorted(failures),
    }


def finalize(*, evidence_dir: Path, package_dir: Path) -> dict[str, Any]:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    live_path = evidence_dir / "live-quality.json"
    health_path = evidence_dir / "health-post-live.json"
    hygiene_path = evidence_dir / "post-live-hygiene.json"
    manifest_path = evidence_dir / "manifest-post-live.txt"
    component_path = evidence_dir / "component-verifier-post-live.json"
    exit_path = evidence_dir / "live-exit-code.txt"

    live = _read_json(live_path)
    health = _health_summary(_read_json(health_path))
    hygiene = _hygiene_summary(_read_json(hygiene_path), package_dir)
    manifest = _manifest_summary(manifest_path)
    component = _component_summary(_read_json(component_path))
    exit_summary = _write_exit_summary(exit_path)
    secret_values = get_minimax_api_key_values(config_dir=package_dir / "config")
    if not secret_values:
        raise LiveEvidenceFinalizeError("configured_secret_missing")
    live_summary = _validate_live_quality(
        live, exit_code=exit_summary["exit_code"]
    )

    summaries = {
        "live-quality-summary.json": live_summary,
        "health-summary.json": health,
        "hygiene-summary.json": hygiene,
        "manifest-summary.json": manifest,
        "component-summary.json": component,
        "exit-summary.json": exit_summary,
    }
    for name, payload in summaries.items():
        _write_json(evidence_dir / name, payload)

    bounded_names = ["live-quality.json", *summaries]
    scan_failures: list[str] = []
    for name in bounded_names:
        try:
            path = evidence_dir / name
            scan_failures.extend(
                f"{name}:{reason}"
                for reason in _scan_json(
                    path,
                    secret_values=secret_values,
                )
            )
            if _contains_additional_raw_marker(_read_json(path)):
                scan_failures.append(f"{name}:raw_marker")
        except LiveEvidenceFinalizeError as exc:
            scan_failures.append(str(exc))
    scan = {
        "schema_version": _SCAN_SCHEMA,
        "status": "pass" if not scan_failures else "fail",
        "secret_scan_passed": not scan_failures,
        "checked_artifacts": bounded_names,
        "component_raw_not_indexed": True,
        "failure_reasons": sorted(set(scan_failures)),
    }
    _write_json(evidence_dir / "artifact-scan.json", scan)

    all_pass = (
        live_summary["status"] == "pass"
        and live_summary["provider_called"] is True
        and health["status"] == "pass"
        and hygiene["execution_state"] == "clean_package"
        and manifest["status"] == "pass"
        and component["status"] == "pass"
        and exit_summary["exit_code"] == _EXIT_CODES[live_summary["candidate_status"]]
        and scan["status"] == "pass"
    )
    index = {
        "schema_version": _INDEX_SCHEMA,
        "execution_scope": "single synthetic MiniMax Findings-first event-handoff candidate",
        "candidate_status": live_summary["candidate_status"],
        "provider_called": live_summary["provider_called"],
        "semantic_evaluation": live_summary["semantic_evaluation"],
        "transport_status": live_summary["transport_status"],
        "runtime_event_observation_state": live_summary[
            "runtime_event_observation_state"
        ],
        "runtime_closure_reason": live_summary["runtime_closure_reason"],
        "secret_scan_passed": scan["secret_scan_passed"],
        "component_raw_not_indexed": True,
        "status": "pass" if all_pass else "fail",
        "items": _index_items(
            evidence_dir,
            bounded_names + ["artifact-scan.json"],
        ),
    }
    _write_json(evidence_dir / "evidence-index.json", index)
    return index


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--package-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        index = finalize(
            evidence_dir=args.evidence_dir,
            package_dir=args.package_dir,
        )
    except LiveEvidenceFinalizeError as exc:
        print(f"live_event_handoff_evidence_status=fail:{exc}")
        return 2
    print(f"live_event_handoff_evidence_status={index['status']}")
    print(f"live_event_handoff_evidence_items={len(index['items'])}")
    return 0 if index["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
