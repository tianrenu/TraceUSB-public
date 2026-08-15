from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pytest

from scripts.finalize_runtime_event_stream_handoff_evidence import (
    _canonical,
    _contract_ok,
    finalize,
    _scan,
    EXPECTED_FAULTS,
    MCP_STAGE_ZERO,
    RUNTIME_EVENT_KINDS,
)
from scripts.probe_runtime_event_stream_handoff import _persistence_cut_matrix


def test_evidence_scan_checks_actual_configured_secret_without_echoing_it() -> None:
    result = _scan(
        {"safe": "configured-secret", "other": "bounded"},
        secret_values=("configured-secret",),
    )
    assert result["configured_secret_count"] == 1
    assert result["status"] == "fail"
    assert "configured-secret" not in str(result)


def test_evidence_scan_rejects_raw_path_and_forbidden_keys() -> None:
    result = _scan(
        {
            "arguments": {"value": "bounded"},
            "raw": "untrusted provider payload",
            "path": r"C:\\customer\\runtime.json",
        },
        secret_values=(),
    )
    assert result["forbidden_key_count"] >= 1
    assert result["raw_marker_count"] >= 1
    assert result["absolute_path_count"] >= 1
    assert result["status"] == "fail"


def test_canonical_parity_ignores_only_parity_annotation() -> None:
    left = {"schema_version": "x", "source_package_parity": "pending", "value": [1, 2]}
    right = {"value": [1, 2], "schema_version": "x", "source_package_parity": True}
    assert _canonical(left) == _canonical(right)


def test_persistence_cut_proves_adoption_and_unknown_recovery_without_replay() -> None:
    result = _persistence_cut_matrix()
    assert result["status"] == "pass"
    assert result["completed_after_cut"]["adopted_status"] == "completed"
    assert result["completed_after_cut"]["handler_invocation_count"] == 3
    assert result["side_effect_uncertainty"]["initial_status"] == "outcome_unknown"
    assert result["side_effect_uncertainty"]["recovered_status"] == "outcome_unknown"
    assert result["side_effect_uncertainty"]["handler_invocation_count"] == 1
    assert result["side_effect_uncertainty"]["replay_stage_count"] == 0
    serialized = str(result)
    assert "MiniMax_API_KEY" not in serialized
    assert "customer\\runtime.json" not in serialized
    assert "Write-Output synthetic" not in serialized


def _valid_contract_payload() -> dict:
    event_counts = {kind: 0 for kind in RUNTIME_EVENT_KINDS}
    event_counts.update(
        {
            "thread_started": 1,
            "turn_started": 1,
            "mcp_tool_call_started": 3,
            "mcp_tool_call_completed": 3,
            "agent_message_completed": 1,
            "turn_completed": 1,
            "process_exited": 1,
            "protocol_error": 3,
        }
    )
    event_kinds = [kind for kind, count in event_counts.items() for _ in range(count)]
    runtime = {
        "candidate_ordinal": 1,
        "schema_version": "traceusb.runtime_event_stream_diagnostics.v1",
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "invalid": False,
        "closure_complete": True,
        "valid": True,
        "closure_reason": "turn_terminal",
        "terminal_observed": True,
        "server_failure_code": None,
        "events": [
            {"ordinal": ordinal, "kind": kind}
            for ordinal, kind in enumerate(event_kinds, start=1)
        ],
        "event_counts": event_counts,
        "projector_accepted_counts": dict(event_counts),
        "mcp_stage_counts": {
            "completed": 3,
            "outcome_unknown": 0,
            "replay_completed": 0,
            "request_accepted": 3,
            "running": 3,
            "settled": 3,
        },
    }
    gateway = {
        "candidate_ordinal": 1,
        "schema_version": "traceusb.minimax_gateway_diagnostics.v1",
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "closure_complete": True,
        "request_observations": [
            {
                "ordinal": ordinal,
                "provider_event_count": 6,
                "response_started": True,
                "result_code": "completed",
                "translated_tool_call_count": 1 if ordinal < 4 else 0,
            }
            for ordinal in range(1, 5)
        ],
    }
    faults = []
    for scenario, expected in EXPECTED_FAULTS.items():
        counts = {kind: expected["event_kinds"].count(kind) for kind in RUNTIME_EVENT_KINDS}
        accepted = dict(counts)
        if scenario == "third_projector_error":
            accepted["mcp_tool_call_started"] = 0
        diagnostics = {
            "candidate_ordinal": 1,
            "schema_version": "traceusb.runtime_event_stream_diagnostics.v1",
            "observer_enabled": True,
            "observer_failed": False,
            "overflow": False,
            "invalid": False,
            "closure_complete": True,
            "valid": True,
            "closure_reason": expected["closure_reason"],
            "terminal_observed": expected["terminal_observed"],
            "server_failure_code": expected["server_failure_code"],
            "events": [
                {"ordinal": ordinal, "kind": kind}
                for ordinal, kind in enumerate(expected["event_kinds"], start=1)
            ],
            "event_counts": counts,
            "projector_accepted_counts": accepted,
            "mcp_stage_counts": dict(MCP_STAGE_ZERO),
        }
        faults.append(
            {
                "scenario": scenario,
                "status": "pass",
                "closure_reason": expected["closure_reason"],
                "terminal_observed": expected["terminal_observed"],
                "terminal_error_observed": expected["terminal_error_observed"],
                "stream_sentinel_observed": expected["stream_sentinel_observed"],
                "tail_event_after_process_exit_observed": expected[
                    "tail_event_after_process_exit_observed"
                ],
                "stream_sequence": expected["stream_sequence"],
                "event_count": len(expected["event_kinds"]),
                "projector_accepted_count": expected["projector_accepted_count"],
                "diagnostics": diagnostics,
            }
        )
    return {
        "schema_version": "traceusb.runtime_event_stream_handoff_probe.v1",
        "status": "pass",
        "synthetic_input_only": True,
        "provider_called": False,
        "synthetic_provider_called": True,
        "production_policy": "REJECT",
        "runtime_registry_tool_count": 42,
        "registry_exact_42": True,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "source_package_parity": "pending",
        "happy_path": {
            "scenario": "three_tool_terminal",
            "status": "pass",
            "run_status": "completed",
            "durable_tool_count": 3,
            "durable_completed_count": 3,
            "durable_outcome_unknown_count": 0,
            "synthetic_provider_called": True,
            "provider_called": False,
            "gateway_diagnostics": gateway,
            "runtime_event_diagnostics": runtime,
        },
        "fault_matrix": faults,
        "replay_and_observer_parity": {
            "status": "pass",
            "observer_parity": True,
            "completed_replay_exact_once": True,
            "outcome_unknown_replay_blocked": True,
            "raw_marker_persisted": False,
            "durable_summaries": {
                mode: {
                    "run_status": "completed",
                    "terminal_artifact": True,
                    "tool_count": 1,
                    "tool_error_codes": [""],
                    "tool_statuses": ["completed"],
                }
                for mode in ("none", "enabled", "throwing")
            },
            "turn_driver_observer_parity": {
                "status": "pass",
                "observer_parity": True,
                "terminal_statuses": {"none": "completed", "throwing": "completed"},
                "durable_summaries": {
                    mode: {
                        "run_status": "completed",
                        "terminal_artifact": True,
                        "tool_count": 0,
                        "tool_error_codes": [],
                        "tool_statuses": [],
                    }
                    for mode in ("none", "throwing")
                },
            },
        },
        "persistence_cut": {
            "status": "pass",
            "completed_after_cut": {
                "status": "pass",
                "prefix_completed_count": 3,
                "adopted_status": "completed",
                "handler_invocation_count": 3,
                "fresh_owner_generation": 2,
                "replay_stage_count": 1,
                "automatic_replay": False,
            },
            "side_effect_uncertainty": {
                "status": "pass",
                "cut_after_running": True,
                "initial_status": "outcome_unknown",
                "recovered_status": "outcome_unknown",
                "handler_invocation_count": 1,
                "fresh_owner_generation": 2,
                "replay_stage_count": 0,
                "automatic_replay": False,
            },
        },
    }


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload["fault_matrix"].clear(),
        lambda payload: payload["happy_path"]["gateway_diagnostics"].update(
            {"observer_failed": True}
        ),
        lambda payload: payload.update({"raw_provider_content_persisted": True}),
        lambda payload: payload.update({"status": "fail"}),
        lambda payload: payload["fault_matrix"][0]["diagnostics"].update({"invalid": True}),
    ],
    ids=[
        "fault_matrix_removed",
        "gateway_observer_failed",
        "raw_persisted_true",
        "top_status_fail",
        "fault_diag_invalid",
    ],
)
def test_contract_rejects_tampered_probe_payloads(mutate) -> None:
    payload = deepcopy(_valid_contract_payload())
    mutate(payload)
    assert _contract_ok(payload) is False


def test_contract_rejects_runtime_event_kind_count_mismatch() -> None:
    payload = deepcopy(_valid_contract_payload())
    runtime = payload["happy_path"]["runtime_event_diagnostics"]
    thread_started = next(
        event for event in runtime["events"] if event["kind"] == "thread_started"
    )
    thread_started["kind"] = "protocol_error"
    assert _contract_ok(payload) is False


def test_contract_rejects_interrupted_code_on_completed_turn_terminal() -> None:
    payload = deepcopy(_valid_contract_payload())
    runtime = payload["happy_path"]["runtime_event_diagnostics"]
    runtime["server_failure_code"] = "runtime_turn_interrupted"
    assert _contract_ok(payload) is False


def test_finalizer_fails_closed_without_copying_secret_path_or_raw(tmp_path: Path) -> None:
    payload = _valid_contract_payload()
    payload["untrusted"] = {
        "raw_error": "synthetic-provider-raw MiniMax_API_KEY=secret",
        "path": r"C:\customer\runtime.json",
    }
    source = tmp_path / "source.json"
    packaged = tmp_path / "packaged.json"
    source.write_text(json.dumps(payload), encoding="utf-8")
    packaged.write_text(json.dumps(payload), encoding="utf-8")
    result = finalize(source, packaged, tmp_path)
    assert result["status"] == "fail"
    serialized = str(result)
    assert "synthetic-provider-raw" not in serialized
    assert "C:\\customer" not in serialized
    assert "MiniMax_API_KEY" not in serialized
