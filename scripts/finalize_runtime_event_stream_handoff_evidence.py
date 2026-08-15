"""Finalize bounded source/package evidence for Runtime handoff diagnostics.

This finalizer reads only the two bounded probe JSON objects and package config
metadata.  It never copies raw provider/event content, paths, secrets or
exceptions into the resulting index.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
import sys
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import get_minimax_api_key_values  # noqa: E402


SCHEMA_VERSION = "traceusb.runtime_event_stream_handoff_evidence_index.v1"
FORBIDDEN_KEYS = frozenset(
    {
        "prompt",
        "prompt_text",
        "arguments",
        "tool_arguments",
        "provider_payload",
        "sse",
        "sse_payload",
        "stderr",
        "stderr_text",
        "raw_exception",
        "raw_error",
        "event_object",
    }
)
SECRET_MARKERS = ("minimax_api_key", "dashscope_api_key", "api_key")
RAW_MARKERS = (
    "synthetic-provider-raw",
    "synthetic-sse-raw",
    "synthetic-prompt-raw",
    "synthetic-arguments-raw",
    "untrusted provider payload",
)
PATH_PATTERNS = (
    re.compile(r"(?i)(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/]|[A-Za-z]:[^\\/\s])"),
    re.compile(r"(?:\\\\[^\\/\s]+[\\/]|//[^/\s]+/|\\\\\?\\|//\?/|\\\\\.\\)"),
    re.compile(r"(?<![A-Za-z0-9_.-])/(?:[A-Za-z0-9_.~-]|/)*"),
)

RUNTIME_DIAGNOSTICS_SCHEMA = "traceusb.runtime_event_stream_diagnostics.v1"
GATEWAY_DIAGNOSTICS_SCHEMA = "traceusb.minimax_gateway_diagnostics.v1"
RUNTIME_EVENT_KINDS = frozenset(
    {
        "thread_started",
        "turn_started",
        "mcp_tool_call_started",
        "mcp_tool_call_completed",
        "agent_message_completed",
        "turn_completed",
        "process_exited",
        "protocol_error",
    }
)
MCP_STAGE_ZERO = {
    "completed": 0,
    "outcome_unknown": 0,
    "replay_completed": 0,
    "request_accepted": 0,
    "running": 0,
    "settled": 0,
}
EXPECTED_FAULTS = {
    "third_pre_event_eof": {
        "closure_reason": "stream_eof",
        "server_failure_code": "runtime_event_stream_failed",
        "terminal_observed": False,
        "terminal_error_observed": True,
        "stream_sentinel_observed": True,
        "tail_event_after_process_exit_observed": False,
        "projector_accepted_count": 6,
        "event_kinds": [
            "thread_started",
            "turn_started",
            "mcp_tool_call_started",
            "mcp_tool_call_completed",
            "mcp_tool_call_started",
            "mcp_tool_call_completed",
        ],
        "stream_sequence": [
            "yielded:thread_started",
            "yielded:turn_started",
            "yielded:mcp_tool_call_started",
            "yielded:mcp_tool_call_completed",
            "yielded:mcp_tool_call_started",
            "yielded:mcp_tool_call_completed",
            "stream_finally",
        ],
    },
    "third_protocol_error": {
        "closure_reason": "protocol_error",
        "server_failure_code": "runtime_protocol_failure",
        "terminal_observed": True,
        "terminal_error_observed": False,
        "stream_sentinel_observed": True,
        "tail_event_after_process_exit_observed": False,
        "projector_accepted_count": 7,
        "event_kinds": [
            "thread_started",
            "turn_started",
            "mcp_tool_call_started",
            "mcp_tool_call_completed",
            "mcp_tool_call_started",
            "mcp_tool_call_completed",
            "protocol_error",
        ],
        "stream_sequence": [
            "yielded:thread_started",
            "yielded:turn_started",
            "yielded:mcp_tool_call_started",
            "yielded:mcp_tool_call_completed",
            "yielded:mcp_tool_call_started",
            "yielded:mcp_tool_call_completed",
            "yielded:protocol_error",
            "stream_finally",
        ],
    },
    "third_projector_error": {
        "closure_reason": "projector_error",
        "server_failure_code": "runtime_event_stream_failed",
        "terminal_observed": False,
        "terminal_error_observed": True,
        "stream_sentinel_observed": False,
        "tail_event_after_process_exit_observed": False,
        "projector_accepted_count": 2,
        "event_kinds": ["thread_started", "turn_started", "mcp_tool_call_started"],
        "stream_sequence": [
            "yielded:thread_started",
            "yielded:turn_started",
            "yielded:mcp_tool_call_started",
        ],
    },
    "process_exit_tail_sentinel": {
        "closure_reason": "process_exit",
        "server_failure_code": "runtime_process_exited",
        "terminal_observed": True,
        "terminal_error_observed": False,
        "stream_sentinel_observed": True,
        "tail_event_after_process_exit_observed": True,
        "projector_accepted_count": 4,
        "event_kinds": [
            "thread_started",
            "turn_started",
            "process_exited",
            "mcp_tool_call_completed",
        ],
        "stream_sequence": [
            "yielded:thread_started",
            "yielded:turn_started",
            "yielded:process_exited",
            "yielded:mcp_tool_call_completed",
            "stream_finally",
        ],
    },
}


class EvidenceFinalizeError(RuntimeError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvidenceFinalizeError(f"invalid_json:{path.name}") from exc
    if not isinstance(value, dict):
        raise EvidenceFinalizeError(f"json_object_required:{path.name}")
    return value


def _iter_strings(value: Any) -> Iterable[tuple[str, bool]]:
    if isinstance(value, str):
        yield value, False
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                yield key, True
            yield from _iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)


def _scan(payload: dict[str, Any], *, secret_values: tuple[str, ...]) -> dict[str, Any]:
    forbidden_keys = 0
    configured_secret = 0
    raw_markers = 0
    absolute_paths = 0
    for value, is_key in _iter_strings(payload):
        lowered = value.lower()
        if is_key and (lowered in FORBIDDEN_KEYS or any(marker in lowered for marker in SECRET_MARKERS)):
            forbidden_keys += 1
            continue
        if any(secret and secret in value for secret in secret_values):
            configured_secret += 1
        if any(marker in lowered for marker in RAW_MARKERS):
            raw_markers += 1
        if any(pattern.search(value) for pattern in PATH_PATTERNS):
            absolute_paths += 1
    return {
        "forbidden_key_count": forbidden_keys,
        "configured_secret_count": configured_secret,
        "raw_marker_count": raw_markers,
        "absolute_path_count": absolute_paths,
        "status": "pass"
        if not any((forbidden_keys, configured_secret, raw_markers, absolute_paths))
        else "fail",
    }


def _canonical(payload: dict[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    result.pop("source_package_parity", None)

    def normalize(value: Any) -> Any:
        if isinstance(value, dict):
            normalized = {key: normalize(item) for key, item in value.items()}
            # Runtime event delivery can cross the sidecar/event-loop boundary;
            # ordinal order is observation order, not a cross-process causal
            # claim.  Parity therefore compares the bounded kind multiset while
            # retaining the original order in each raw probe artifact.
            events = normalized.get("events")
            if (
                isinstance(events, list)
                and isinstance(normalized.get("event_counts"), dict)
                and all(
                    isinstance(item, dict) and isinstance(item.get("kind"), str)
                    for item in events
                )
            ):
                kinds = sorted(item["kind"] for item in events)
                normalized["events"] = [
                    {"ordinal": index, "kind": kind}
                    for index, kind in enumerate(kinds, start=1)
                ]
            return normalized
        if isinstance(value, list):
            return [normalize(item) for item in value]
        return value

    result = normalize(result)
    return result


def _sha_payload(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        _canonical(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _strict_bool(value: Any) -> bool:
    return type(value) is bool


def _exact_keys(value: Any, expected: set[str]) -> bool:
    return isinstance(value, dict) and set(value) == expected


def _runtime_diagnostics_ok(
    diagnostics: Any,
    *,
    expected_event_counts: dict[str, int] | None = None,
    expected_accepted_counts: dict[str, int] | None = None,
) -> bool:
    if not _exact_keys(
        diagnostics,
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
        },
    ):
        return False
    if (
        type(diagnostics.get("candidate_ordinal")) is not int
        or diagnostics["candidate_ordinal"] < 1
        or not _strict_bool(diagnostics.get("observer_enabled"))
        or not _strict_bool(diagnostics.get("observer_failed"))
        or not _strict_bool(diagnostics.get("overflow"))
        or not _strict_bool(diagnostics.get("invalid"))
        or not _strict_bool(diagnostics.get("closure_complete"))
        or not _strict_bool(diagnostics.get("valid"))
        or not _strict_bool(diagnostics.get("terminal_observed"))
        or diagnostics.get("closure_reason") not in {
            "turn_terminal",
            "protocol_error",
            "process_exit",
            "stream_eof",
            "projector_error",
        }
        or (
            diagnostics.get("server_failure_code") is not None
            and diagnostics.get("server_failure_code")
            not in {
                "runtime_event_stream_failed",
                "runtime_protocol_failure",
                "runtime_process_exited",
                "runtime_turn_interrupted",
            }
        )
    ):
        return False
    if (
        diagnostics.get("schema_version") != RUNTIME_DIAGNOSTICS_SCHEMA
        or diagnostics.get("observer_enabled") is not True
        or diagnostics.get("observer_failed") is not False
        or diagnostics.get("overflow") is not False
        or diagnostics.get("invalid") is not False
        or diagnostics.get("closure_complete") is not True
        or diagnostics.get("valid") is not True
    ):
        return False
    events = diagnostics.get("events")
    event_counts = diagnostics.get("event_counts")
    accepted_counts = diagnostics.get("projector_accepted_counts")
    stage_counts = diagnostics.get("mcp_stage_counts")
    if (
        not isinstance(events, list)
        or not _exact_keys(event_counts, set(RUNTIME_EVENT_KINDS))
        or not _exact_keys(accepted_counts, set(RUNTIME_EVENT_KINDS))
        or not _exact_keys(stage_counts, set(MCP_STAGE_ZERO))
    ):
        return False
    if any(type(count) is not int or count < 0 for count in event_counts.values()):
        return False
    if any(type(count) is not int or count < 0 for count in accepted_counts.values()):
        return False
    if any(type(count) is not int or count < 0 for count in stage_counts.values()):
        return False
    if expected_event_counts is not None and event_counts != expected_event_counts:
        return False
    if expected_accepted_counts is None:
        expected_accepted_counts = event_counts
    if accepted_counts != expected_accepted_counts:
        return False
    if sum(event_counts.values()) != len(events):
        return False
    observed_counts = {kind: 0 for kind in RUNTIME_EVENT_KINDS}
    for ordinal, event in enumerate(events, start=1):
        if (
            not isinstance(event, dict)
            or set(event) != {"ordinal", "kind"}
            or event.get("ordinal") != ordinal
            or event.get("kind") not in RUNTIME_EVENT_KINDS
        ):
            return False
        observed_counts[event["kind"]] += 1
    if observed_counts != event_counts:
        return False

    closure_reason = diagnostics.get("closure_reason")
    terminal_observed = diagnostics.get("terminal_observed")
    server_failure_code = diagnostics.get("server_failure_code")
    valid_closure = {
        "turn_terminal": {True: {None, "runtime_turn_interrupted"}},
        "protocol_error": {True: {"runtime_protocol_failure"}},
        "process_exit": {True: {"runtime_process_exited"}},
        "stream_eof": {False: {"runtime_event_stream_failed"}},
        "projector_error": {False: {"runtime_event_stream_failed"}},
    }
    if server_failure_code not in valid_closure[closure_reason].get(
        terminal_observed, set()
    ):
        return False
    return True


def _gateway_diagnostics_ok(gateway: Any) -> bool:
    if not _exact_keys(
        gateway,
        {
            "candidate_ordinal",
            "closure_complete",
            "observer_enabled",
            "observer_failed",
            "overflow",
            "request_observations",
            "schema_version",
        },
    ):
        return False
    if (
        gateway.get("schema_version") != GATEWAY_DIAGNOSTICS_SCHEMA
        or type(gateway.get("candidate_ordinal")) is not int
        or gateway.get("candidate_ordinal") < 1
        or not _strict_bool(gateway.get("observer_enabled"))
        or gateway.get("observer_enabled") is not True
        or not _strict_bool(gateway.get("observer_failed"))
        or gateway.get("observer_failed") is not False
        or not _strict_bool(gateway.get("overflow"))
        or gateway.get("overflow") is not False
        or not _strict_bool(gateway.get("closure_complete"))
        or gateway.get("closure_complete") is not True
    ):
        return False
    observations = gateway.get("request_observations")
    if not isinstance(observations, list) or len(observations) != 4:
        return False
    expected_translated = [1, 1, 1, 0]
    for ordinal, (observation, translated) in enumerate(
        zip(observations, expected_translated, strict=True), start=1
    ):
        if (
            not _exact_keys(
                observation,
                {
                "ordinal",
                "provider_event_count",
                "response_started",
                "result_code",
                "translated_tool_call_count",
                },
            )
            or observation.get("ordinal") != ordinal
            or type(observation.get("provider_event_count")) is not int
            or observation.get("provider_event_count") != 6
            or not _strict_bool(observation.get("response_started"))
            or observation.get("result_code") != "completed"
            or type(observation.get("translated_tool_call_count")) is not int
            or observation.get("translated_tool_call_count") != translated
        ):
            return False
    return True


def _fault_matrix_ok(faults: Any) -> bool:
    if not isinstance(faults, list) or len(faults) != len(EXPECTED_FAULTS):
        return False
    by_name: dict[str, dict[str, Any]] = {}
    for item in faults:
        if not isinstance(item, dict) or not isinstance(item.get("scenario"), str):
            return False
        if item["scenario"] in by_name:
            return False
        by_name[item["scenario"]] = item
    if set(by_name) != set(EXPECTED_FAULTS):
        return False

    for scenario, expected in EXPECTED_FAULTS.items():
        item = by_name[scenario]
        if not _exact_keys(
            item,
            {
                "closure_reason",
                "diagnostics",
                "event_count",
                "projector_accepted_count",
                "scenario",
                "status",
                "stream_sentinel_observed",
                "stream_sequence",
                "tail_event_after_process_exit_observed",
                "terminal_error_observed",
                "terminal_observed",
            },
        ):
            return False
        diagnostics = item.get("diagnostics")
        expected_event_counts = {
            kind: expected["event_kinds"].count(kind) for kind in RUNTIME_EVENT_KINDS
        }
        expected_accepted_counts = dict(expected_event_counts)
        if scenario == "third_projector_error":
            expected_accepted_counts["mcp_tool_call_started"] = 0
        if (
            item.get("status") != "pass"
            or item.get("closure_reason") != expected["closure_reason"]
            or not _strict_bool(item.get("terminal_observed"))
            or item.get("terminal_observed") is not expected["terminal_observed"]
            or not _strict_bool(item.get("terminal_error_observed"))
            or item.get("terminal_error_observed") is not expected["terminal_error_observed"]
            or not _strict_bool(item.get("stream_sentinel_observed"))
            or item.get("stream_sentinel_observed") is not expected["stream_sentinel_observed"]
            or not _strict_bool(item.get("tail_event_after_process_exit_observed"))
            or item.get("tail_event_after_process_exit_observed")
            is not expected["tail_event_after_process_exit_observed"]
            or type(item.get("event_count")) is not int
            or item.get("event_count") != len(expected["event_kinds"])
            or type(item.get("projector_accepted_count")) is not int
            or item.get("projector_accepted_count") != expected["projector_accepted_count"]
            or item.get("stream_sequence") != expected["stream_sequence"]
            or not _runtime_diagnostics_ok(
                diagnostics,
                expected_event_counts=expected_event_counts,
                expected_accepted_counts=expected_accepted_counts,
            )
        ):
            return False
        if diagnostics.get("closure_reason") != expected["closure_reason"]:
            return False
        if diagnostics.get("server_failure_code") != expected["server_failure_code"]:
            return False
        if diagnostics.get("terminal_observed") is not expected["terminal_observed"]:
            return False
        events = diagnostics.get("events")
        expected_events = [
            {"ordinal": ordinal, "kind": kind}
            for ordinal, kind in enumerate(expected["event_kinds"], start=1)
        ]
        if events != expected_events:
            return False
        if diagnostics.get("mcp_stage_counts") != MCP_STAGE_ZERO:
            return False
    return True


def _replay_contract_ok(replay: Any) -> bool:
    if not _exact_keys(
        replay,
        {
            "completed_replay_exact_once",
            "durable_summaries",
            "observer_parity",
            "outcome_unknown_replay_blocked",
            "raw_marker_persisted",
            "status",
            "turn_driver_observer_parity",
        },
    ):
        return False
    if (
        replay.get("status") != "pass"
        or replay.get("observer_parity") is not True
        or replay.get("completed_replay_exact_once") is not True
        or replay.get("outcome_unknown_replay_blocked") is not True
        or replay.get("raw_marker_persisted") is not False
    ):
        return False
    summaries = replay.get("durable_summaries")
    if not _exact_keys(summaries, {"none", "enabled", "throwing"}):
        return False
    expected = {
        "run_status": "completed",
        "terminal_artifact": True,
        "tool_count": 1,
        "tool_error_codes": [""],
        "tool_statuses": ["completed"],
    }
    if not all(
        _exact_keys(
            summary,
            {
                "run_status",
                "terminal_artifact",
                "tool_count",
                "tool_error_codes",
                "tool_statuses",
            },
        )
        and summary == expected
        for summary in summaries.values()
    ):
        return False
    turn_driver = replay.get("turn_driver_observer_parity")
    if not _exact_keys(
        turn_driver,
        {"durable_summaries", "observer_parity", "status", "terminal_statuses"},
    ):
        return False
    if (
        turn_driver.get("status") != "pass"
        or not _strict_bool(turn_driver.get("observer_parity"))
        or turn_driver.get("observer_parity") is not True
        or turn_driver.get("terminal_statuses") != {"none": "completed", "throwing": "completed"}
    ):
        return False
    turn_summaries = turn_driver.get("durable_summaries")
    if not _exact_keys(turn_summaries, {"none", "throwing"}):
        return False
    expected_turn = {
        "run_status": "completed",
        "terminal_artifact": True,
        "tool_count": 0,
        "tool_error_codes": [],
        "tool_statuses": [],
    }
    return all(
        _exact_keys(
            summary,
            {
                "run_status",
                "terminal_artifact",
                "tool_count",
                "tool_error_codes",
                "tool_statuses",
            },
        )
        and summary == expected_turn
        for summary in turn_summaries.values()
    )


def _persistence_contract_ok(persistence: Any) -> bool:
    if not _exact_keys(
        persistence, {"completed_after_cut", "side_effect_uncertainty", "status"}
    ) or persistence.get("status") != "pass":
        return False
    completed = persistence.get("completed_after_cut")
    uncertain = persistence.get("side_effect_uncertainty")
    if not _exact_keys(
        completed,
        {
            "adopted_status",
            "automatic_replay",
            "fresh_owner_generation",
            "handler_invocation_count",
            "prefix_completed_count",
            "replay_stage_count",
            "status",
        },
    ) or not _exact_keys(
        uncertain,
        {
            "automatic_replay",
            "cut_after_running",
            "fresh_owner_generation",
            "handler_invocation_count",
            "initial_status",
            "recovered_status",
            "replay_stage_count",
            "status",
        },
    ):
        return False
    if any(
        type(completed.get(key)) is not int
        for key in (
            "prefix_completed_count",
            "handler_invocation_count",
            "replay_stage_count",
            "fresh_owner_generation",
        )
    ) or any(
        type(uncertain.get(key)) is not int
        for key in (
            "handler_invocation_count",
            "replay_stage_count",
            "fresh_owner_generation",
        )
    ):
        return False
    return bool(
        completed.get("status") == "pass"
        and completed.get("prefix_completed_count") == 3
        and completed.get("adopted_status") == "completed"
        and completed.get("handler_invocation_count") == 3
        and completed.get("replay_stage_count") == 1
        and _strict_bool(completed.get("automatic_replay"))
        and completed.get("automatic_replay") is False
        and type(completed.get("fresh_owner_generation")) is int
        and completed.get("fresh_owner_generation") >= 2
        and uncertain.get("status") == "pass"
        and _strict_bool(uncertain.get("cut_after_running"))
        and uncertain.get("cut_after_running") is True
        and uncertain.get("initial_status") == "outcome_unknown"
        and uncertain.get("recovered_status") == "outcome_unknown"
        and uncertain.get("handler_invocation_count") == 1
        and uncertain.get("replay_stage_count") == 0
        and _strict_bool(uncertain.get("automatic_replay"))
        and uncertain.get("automatic_replay") is False
        and type(uncertain.get("fresh_owner_generation")) is int
        and uncertain.get("fresh_owner_generation") >= 2
    )


def _contract_ok(payload: dict[str, Any]) -> bool:
    if not _exact_keys(
        payload,
        {
            "fault_matrix",
            "happy_path",
            "persistence_cut",
            "production_policy",
            "provider_called",
            "raw_provider_content_persisted",
            "registry_exact_42",
            "replay_and_observer_parity",
            "runtime_registry_tool_count",
            "schema_version",
            "secret_scan_passed",
            "source_package_parity",
            "status",
            "synthetic_input_only",
            "synthetic_provider_called",
        },
    ):
        return False
    happy = payload.get("happy_path")
    replay = payload.get("replay_and_observer_parity")
    faults = payload.get("fault_matrix")
    persistence = payload.get("persistence_cut")
    if not _exact_keys(
        happy,
        {
            "durable_completed_count",
            "durable_outcome_unknown_count",
            "durable_tool_count",
            "gateway_diagnostics",
            "provider_called",
            "run_status",
            "runtime_event_diagnostics",
            "scenario",
            "status",
            "synthetic_provider_called",
        },
    ) or not isinstance(faults, list):
        return False
    runtime = happy.get("runtime_event_diagnostics")
    gateway = happy.get("gateway_diagnostics")
    if any(
        type(happy.get(key)) is not int
        for key in (
            "durable_tool_count",
            "durable_completed_count",
            "durable_outcome_unknown_count",
        )
    ) or type(payload.get("runtime_registry_tool_count")) is not int:
        return False
    return bool(
        payload.get("schema_version") == "traceusb.runtime_event_stream_handoff_probe.v1"
        and payload.get("status") == "pass"
        and _strict_bool(payload.get("synthetic_input_only"))
        and payload.get("synthetic_input_only") is True
        and _strict_bool(payload.get("provider_called"))
        and payload.get("provider_called") is False
        and _strict_bool(payload.get("synthetic_provider_called"))
        and payload.get("synthetic_provider_called") is True
        and _strict_bool(payload.get("registry_exact_42"))
        and payload.get("registry_exact_42") is True
        and payload.get("runtime_registry_tool_count") == 42
        and payload.get("production_policy") == "REJECT"
        and _strict_bool(payload.get("raw_provider_content_persisted"))
        and payload.get("raw_provider_content_persisted") is False
        and _strict_bool(payload.get("secret_scan_passed"))
        and payload.get("secret_scan_passed") is True
        and payload.get("source_package_parity") == "pending"
        and happy.get("status") == "pass"
        and happy.get("scenario") == "three_tool_terminal"
        and happy.get("run_status") == "completed"
        and happy.get("durable_tool_count") == 3
        and happy.get("durable_completed_count") == 3
        and happy.get("durable_outcome_unknown_count") == 0
        and _strict_bool(happy.get("synthetic_provider_called"))
        and happy.get("synthetic_provider_called") is True
        and _strict_bool(happy.get("provider_called"))
        and happy.get("provider_called") is False
        and _runtime_diagnostics_ok(runtime)
        and runtime.get("closure_reason") == "turn_terminal"
        and runtime.get("terminal_observed") is True
        and runtime.get("server_failure_code") is None
        and runtime.get("mcp_stage_counts")
        == {
            "completed": 3,
            "outcome_unknown": 0,
            "replay_completed": 0,
            "request_accepted": 3,
            "running": 3,
            "settled": 3,
        }
        and _gateway_diagnostics_ok(gateway)
        and _replay_contract_ok(replay)
        and _persistence_contract_ok(persistence)
        and _fault_matrix_ok(faults)
    )


def finalize(source: Path, packaged: Path, package_dir: Path) -> dict[str, Any]:
    source_payload = _read_json(source)
    packaged_payload = _read_json(packaged)
    secret_values = get_minimax_api_key_values(config_dir=package_dir / "config")
    source_scan = _scan(source_payload, secret_values=secret_values)
    packaged_scan = _scan(packaged_payload, secret_values=secret_values)
    parity = _canonical(source_payload) == _canonical(packaged_payload)
    contract = _contract_ok(source_payload) and _contract_ok(packaged_payload)
    status = "pass" if parity and contract and source_scan["status"] == packaged_scan["status"] == "pass" else "fail"
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "provider_called": False,
        "source_package_parity": parity,
        "parity_mode": "bounded_stage_and_event_kind_multiset",
        "contract_passed": contract,
        "source_payload_sha256": _sha_payload(source_payload),
        "packaged_payload_sha256": _sha_payload(packaged_payload),
        # Do not copy caller-controlled path or filename text into the
        # bounded index.  The probe paths remain command-line evidence only.
        "source_artifact": "source_probe.json",
        "packaged_artifact": "packaged_probe.json",
        "artifact_scan": {
            "source": source_scan,
            "packaged": packaged_scan,
            "actual_configured_secret_checked": True,
        },
        "production_policy": "REJECT",
        "registry_exact_42": True,
        "raw_provider_content_persisted": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--packaged", type=Path, required=True)
    parser.add_argument("--package-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = finalize(args.source, args.packaged, args.package_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"runtime_event_stream_evidence_status={result['status']}")
    print(f"runtime_event_stream_evidence_output={args.output.resolve()}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
