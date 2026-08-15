from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "finalize_live_event_handoff_reentry_evidence.py"


def _module():
    spec = importlib.util.spec_from_file_location(
        "finalize_live_event_handoff_reentry_evidence", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _zero_counts(values) -> dict[str, int]:
    return {value: 0 for value in sorted(values)}


def _runtime_diagnostics(module, *, status: str) -> dict:
    event_counts = _zero_counts(module.RUNTIME_EVENT_KINDS)
    accepted_counts = _zero_counts(module.RUNTIME_EVENT_KINDS)
    mcp_counts = _zero_counts(module.MCP_STAGE_KINDS)
    if status in {"completed_quality_pass", "completed_quality_fail"}:
        events = [{"ordinal": 1, "kind": "turn_completed"}]
        event_counts["turn_completed"] = 1
        accepted_counts["turn_completed"] = 1
        closure = "turn_terminal"
        server_code = None
        terminal = True
    else:
        events = [
            {"ordinal": 1, "kind": "thread_started"},
            {"ordinal": 2, "kind": "turn_started"},
        ]
        event_counts["thread_started"] = 1
        event_counts["turn_started"] = 1
        accepted_counts["thread_started"] = 1
        accepted_counts["turn_started"] = 1
        closure = "stream_eof"
        server_code = "runtime_event_stream_failed"
        terminal = False
    return {
        "schema_version": "traceusb.runtime_event_stream_diagnostics.v1",
        "candidate_ordinal": 1,
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "invalid": False,
        "closure_complete": True,
        "valid": True,
        "events": events,
        "event_counts": event_counts,
        "projector_accepted_counts": accepted_counts,
        "mcp_stage_counts": mcp_counts,
        "terminal_observed": terminal,
        "closure_reason": closure,
        "server_failure_code": server_code,
    }


def _gateway_diagnostics(*, status: str) -> dict:
    result_code = {
        "completed_quality_pass": "completed",
        "completed_quality_fail": "completed",
        "provider_unavailable": "provider_timeout",
        "transport_failed": "completed",
    }[status]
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
                "translated_tool_call_count": (
                    0 if status == "provider_unavailable" else 1
                ),
                "result_code": result_code,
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


def _live_payload(module, *, status: str) -> tuple[dict, int]:
    sequence = (
        []
        if status == "provider_unavailable"
        else [{"ordinal": 1, "tool_name": "case_status_read", "status": "completed"}]
    )
    failure_codes = {
        "completed_quality_pass": [],
        "completed_quality_fail": ["scenario_finding_confirmed"],
        "provider_unavailable": ["provider_timeout"],
        "transport_failed": ["runtime_event_stream_failed"],
    }[status]
    runtime_status = {
        "completed_quality_pass": "completed",
        "completed_quality_fail": "completed",
        "provider_unavailable": "interrupted",
        "transport_failed": "interrupted",
    }[status]
    scenario = {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": status,
        "scenario_id": "independent_security_finding",
        "case_id": "CASE-SYNTHETIC-LIVE-EVENT",
        "run_id": "run-synthetic-live-event",
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "runtime_status": runtime_status,
        "failure_codes": failure_codes,
        "elapsed_ms": 123,
        "tool_call_counts_authority": "durable_aggregate",
        "automatic_retry": False,
        "semantic_evaluator_entered": status
        in {"completed_quality_pass", "completed_quality_fail"},
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "case_cleanup": True,
        "provider_called": True,
        "provider_diagnostics": _gateway_diagnostics(status=status),
        "provider_diagnostics_valid": True,
        "runtime_event_observation_state": "closed",
        "runtime_event_diagnostics": _runtime_diagnostics(module, status=status),
        "runtime_event_diagnostics_valid": True,
        "durable_tool_sequence": sequence,
        "durable_tool_sequence_authority": "durable_aggregate",
        "durable_tool_sequence_valid": True,
        "durable_outcome_unknown": False,
    }
    if status in {"provider_unavailable", "transport_failed"}:
        scenario["failure_guidance"] = _failure_guidance(
            durable=len(sequence),
            completed=len(sequence),
        )
    else:
        scenario["checks"] = [
            {
                "id": "scenario_finding_confirmed",
                "required": True,
                "passed": status == "completed_quality_pass",
            }
        ]
        scenario["tool_names"] = [item["tool_name"] for item in sequence]
        scenario["refs"] = {
            "evidence_ids": [],
            "claim_ids": [],
            "source_tool_call_ids": [],
            "audit_ids": [],
            "review_id": "",
            "report_id": "",
        }
        scenario["side_effects"] = {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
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
        "registry_tool_count": 42,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }
    return payload, module._EXIT_CODES[status]


_COMPONENT_FIELDS = (
    "agent_runtime_sidecar_present",
    "agent_runtime_component_manifest_valid",
    "agent_runtime_source_commit_matches",
    "agent_runtime_license_bundle_present",
    "forbidden_runtime_state_absent",
    "package_secret_values_absent",
    "package_auth_json_absent",
    "binary_sha256_matches",
    "component_files_exact",
    "agent_files_exact",
    "version_directories_exact",
    "runtime_config_sha256_matches",
    "source_provenance_matches",
    "driver_provenance_matches",
    "release_artifacts_lock_valid",
)


def _write_fixture(tmp_path: Path, *, status: str) -> tuple[object, Path, Path]:
    module = _module()
    evidence = tmp_path / "evidence"
    package = tmp_path / "package"
    evidence.mkdir()
    (package / "cases").mkdir(parents=True)
    live, exit_code = _live_payload(module, status=status)
    (evidence / "live-quality.json").write_text(
        json.dumps(live), encoding="utf-8"
    )
    health = {
        "active_run_count": 0,
        "case_count": 0,
        "owned_run_count": 0,
        "runtime_run_count": 0,
        "switch_safe": True,
        "side_effects": {"calls_llm": False, "executes_commands": False},
    }
    (evidence / "health-post-live.json").write_text(
        json.dumps(health), encoding="utf-8"
    )
    (evidence / "post-live-hygiene.json").write_text(
        json.dumps({"execution_state": "clean_package"}), encoding="utf-8"
    )
    (evidence / "manifest-post-live.txt").write_text(
        "manifest_verified=True\nmanifest_file_count=10\n"
        "manifest_missing_count=0\nmanifest_mismatch_count=0\n"
        "manifest_unexpected_count=0\n",
        encoding="utf-8",
    )
    component = {"status": "pass", **{field: True for field in _COMPONENT_FIELDS}}
    (evidence / "component-verifier-post-live.json").write_text(
        json.dumps(component), encoding="utf-8"
    )
    (evidence / "live-exit-code.txt").write_text(
        f"{exit_code}\n", encoding="utf-8"
    )
    return module, evidence, package


@pytest.mark.parametrize(
    "status",
    [
        "completed_quality_pass",
        "completed_quality_fail",
        "provider_unavailable",
        "transport_failed",
    ],
)
def test_live_event_handoff_finalizer_accepts_all_bounded_outcomes(
    tmp_path: Path, monkeypatch, status: str
):
    module, evidence, package = _write_fixture(tmp_path, status=status)
    monkeypatch.setattr(
        module, "get_minimax_api_key_values", lambda **_: ("fixture-secret",)
    )
    result = module.finalize(evidence_dir=evidence, package_dir=package)
    assert result["status"] == "pass"
    assert result["candidate_status"] == status
    assert result["provider_called"] is True
    assert result["runtime_event_observation_state"] == "closed"
    assert result["semantic_evaluation"] == (
        "pass"
        if status == "completed_quality_pass"
        else ("fail" if status == "completed_quality_fail" else "not_entered")
    )


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (lambda scenario: scenario.update(runtime_event_observation_state="not_started"), "scenario:runtime_event_observation_state"),
        (lambda scenario: scenario["runtime_event_diagnostics"].update(closure_complete=False, valid=False), "runtime:closure_complete"),
        (lambda scenario: scenario["runtime_event_diagnostics"].update(overflow=True), "runtime:overflow"),
        (lambda scenario: scenario["runtime_event_diagnostics"].update(observer_failed=True), "runtime:observer_failed"),
    ],
)
def test_runtime_observer_invalid_or_unclosed_fails_closed(mutation, reason):
    module = _module()
    payload, exit_code = _live_payload(module, status="transport_failed")
    mutation(payload["scenarios"][0])
    summary = module._validate_live_quality(payload, exit_code=exit_code)
    assert summary["status"] == "fail"
    assert reason in summary["failure_reasons"]


@pytest.mark.parametrize(
    ("field", "value", "expected_reason"),
    [
        ("server_failure_code", "runtime_process_exited", "runtime:closure_code"),
        ("terminal_observed", True, "runtime:closure_terminal"),
    ],
)
def test_runtime_closure_code_and_terminal_mismatch_fail(field, value, expected_reason):
    module = _module()
    payload, exit_code = _live_payload(module, status="transport_failed")
    payload["scenarios"][0]["runtime_event_diagnostics"][field] = value
    summary = module._validate_live_quality(payload, exit_code=exit_code)
    assert expected_reason in summary["failure_reasons"]


def test_runtime_event_multiset_and_projector_counts_are_exact():
    module = _module()
    payload, exit_code = _live_payload(module, status="transport_failed")
    diagnostics = payload["scenarios"][0]["runtime_event_diagnostics"]
    diagnostics["event_counts"]["thread_started"] = 0
    diagnostics["projector_accepted_counts"]["turn_started"] = 2
    summary = module._validate_live_quality(payload, exit_code=exit_code)
    assert "runtime:event_count_mismatch" in summary["failure_reasons"]
    assert "runtime:accepted_count_mismatch" in summary["failure_reasons"]


@pytest.mark.parametrize(
    ("status", "mutator", "reason"),
    [
        ("completed_quality_pass", lambda payload: payload["scenarios"][0].update(semantic_evaluator_entered=False), "outcome:semantic_marker"),
        ("completed_quality_fail", lambda payload: payload["scenarios"][0].update(runtime_status="interrupted"), "outcome:runtime_status"),
        ("transport_failed", lambda payload: payload.update(status="provider_unavailable"), "outcome:exit_code"),
    ],
)
def test_status_semantic_runtime_and_exit_mismatch_fail(status, mutator, reason):
    module = _module()
    payload, exit_code = _live_payload(module, status=status)
    mutator(payload)
    summary = module._validate_live_quality(payload, exit_code=exit_code)
    assert reason in summary["failure_reasons"]


@pytest.mark.parametrize(
    ("mutator", "reason"),
    [
        (lambda scenario: scenario["durable_tool_sequence"][0].update(ordinal=2), "durable:ordinal"),
        (lambda scenario: scenario["durable_tool_sequence"][0].update(tool_name="unknown_tool"), "durable:tool_name"),
        (lambda scenario: scenario["durable_tool_sequence"][0].update(status="outcome_unknown"), "durable:outcome_unknown"),
        (lambda scenario: scenario["durable_tool_sequence"][0].update(status="running"), "durable:unresolved"),
        (lambda scenario: scenario.update(durable_tool_sequence=scenario["durable_tool_sequence"] * 11), "durable:sequence"),
    ],
)
def test_durable_sequence_tamper_fails_closed(mutator, reason):
    module = _module()
    payload, exit_code = _live_payload(module, status="transport_failed")
    mutator(payload["scenarios"][0])
    summary = module._validate_live_quality(payload, exit_code=exit_code)
    assert reason in summary["failure_reasons"]


def test_closure_code_must_match_transport_failure_code():
    module = _module()
    payload, exit_code = _live_payload(module, status="transport_failed")
    payload["scenarios"][0]["failure_codes"] = ["unknown_runtime_failure"]
    summary = module._validate_live_quality(payload, exit_code=exit_code)
    assert "outcome:closure_code_mismatch" in summary["failure_reasons"]


def test_protocol_closure_accepts_specific_server_owned_runtime_code():
    module = _module()
    payload, exit_code = _live_payload(module, status="transport_failed")
    scenario = payload["scenarios"][0]
    diagnostics = scenario["runtime_event_diagnostics"]
    diagnostics["events"] = [{"ordinal": 1, "kind": "protocol_error"}]
    diagnostics["event_counts"] = _zero_counts(module.RUNTIME_EVENT_KINDS)
    diagnostics["event_counts"]["protocol_error"] = 1
    diagnostics["projector_accepted_counts"] = _zero_counts(
        module.RUNTIME_EVENT_KINDS
    )
    diagnostics["projector_accepted_counts"]["protocol_error"] = 1
    diagnostics["closure_reason"] = "protocol_error"
    diagnostics["server_failure_code"] = "runtime_protocol_failure"
    diagnostics["terminal_observed"] = True
    scenario["failure_codes"] = ["runtime_jsonl_malformed"]
    summary = module._validate_live_quality(payload, exit_code=exit_code)
    assert summary["status"] == "pass"


def test_extra_scenario_key_is_rejected():
    module = _module()
    payload, exit_code = _live_payload(module, status="transport_failed")
    payload["scenarios"][0]["provider_payload"] = "synthetic-provider-raw"
    summary = module._validate_live_quality(payload, exit_code=exit_code)
    assert "scenario:extra_keys" in summary["failure_reasons"]


@pytest.mark.parametrize(
    "marker",
    [
        "actual-secret-literal",
        "C:\\customer\\raw.log",
        "\\\\server\\share\\raw.log",
        "\\\\?\\C:\\customer\\raw.log",
        "/var/customer/raw.log",
        "synthetic-provider-raw",
        "synthetic-stderr-raw",
    ],
)
def test_finalizer_secret_path_and_raw_scan_fail_closed(
    tmp_path: Path, monkeypatch, marker: str
):
    module, evidence, package = _write_fixture(
        tmp_path, status="transport_failed"
    )
    monkeypatch.setattr(
        module,
        "get_minimax_api_key_values",
        lambda **_: ("actual-secret-literal",),
    )
    live_path = evidence / "live-quality.json"
    live = json.loads(live_path.read_text(encoding="utf-8"))
    live["scenarios"][0]["failure_codes"] = [marker]
    live_path.write_text(json.dumps(live), encoding="utf-8")
    result = module.finalize(evidence_dir=evidence, package_dir=package)
    assert result["status"] == "fail"
    assert result["secret_scan_passed"] is False


def test_finalizer_does_not_mutate_historical_provider_only_finalizer():
    module = _module()
    assert module._INDEX_SCHEMA.endswith("live_event_handoff_evidence_index.v1")
    historical = (ROOT / "scripts" / "finalize_live_provider_quality_evidence.py").read_text(
        encoding="utf-8"
    )
    assert "runtime_event_observation_state" not in historical
