from __future__ import annotations

from copy import deepcopy
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "disposition_findings_first_semantic_failure.py"
def _module():
    spec = importlib.util.spec_from_file_location(
        "disposition_findings_first_semantic_failure", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _payload(module=None) -> dict:
    module = module or _module()
    event_kinds = [
        "thread_started",
        "turn_started",
        *[
            kind
            for _ in module._EXPECTED_TOOL_SEQUENCE
            for kind in (
                "agent_message_completed",
                "mcp_tool_call_started",
                "mcp_tool_call_completed",
            )
        ],
        "turn_completed",
        "process_exited",
    ]
    observed_counts = Counter(event_kinds)
    event_counts = {
        kind: observed_counts.get(kind, 0)
        for kind in module._RUNTIME_EVENT_KINDS
    }
    observed_by_check = {
        "tool_call_count_bounded": {"count": 5},
        "runtime_registry_exact_42": {"count": 42},
        "findings_claim_authority_valid": {"invalid_count": 0},
        "scenario_finding_confirmed": {"count": 0},
        "confirmed_claim_text_present": {"checked_count": 0},
        "confirmed_claim_text_no_unbounded_overclaim": {"checked_count": 0},
        "bounded_analysis_observed": {
            "analysis_count": 1,
            "expected_match_count": 1,
        },
        "review_claim_authority_parity": {"verified_claim_count": 0},
        "review_contains_scenario_finding": {"finding_count": 0},
        "dossier_claim_authority_parity": {"confirmed_claim_count": 0},
        "confirmed_claims_have_current_evidence": {"confirmed_count": 0},
    }
    checks = []
    for check_id in module._CHECK_IDS:
        item = {
            "id": check_id,
            "required": True,
            "passed": check_id not in module._EXPECTED_FAILURES,
        }
        if check_id in observed_by_check:
            item["observed"] = observed_by_check[check_id]
        checks.append(item)
    scenario = {
        "schema_version": module.INPUT_SCHEMA_VERSION,
        "status": "completed_quality_fail",
        "scenario_id": "independent_security_finding",
        "case_id": "CASE-SYNTHETIC-DISPOSITION",
        "run_id": "AGRUN-SYNTHETIC-DISPOSITION",
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "runtime_status": "completed",
        "failure_codes": list(module._EXPECTED_FAILURES),
        "elapsed_ms": 123,
        "tool_call_counts_authority": "durable_aggregate",
        "automatic_retry": False,
        "semantic_evaluator_entered": True,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "case_cleanup": True,
        "provider_called": True,
        "provider_diagnostics": {
            "schema_version": "traceusb.minimax_gateway_diagnostics.v1",
            "candidate_ordinal": 1,
            "observer_enabled": True,
            "observer_failed": False,
            "overflow": False,
            "closure_complete": True,
            "request_observations": [
                {
                    "ordinal": ordinal,
                    "response_started": True,
                    "provider_event_count": 1,
                    "translated_tool_call_count": 1 if ordinal <= 5 else 0,
                    "result_code": "completed",
                }
                for ordinal in range(1, 7)
            ],
        },
        "provider_diagnostics_valid": True,
        "runtime_event_observation_state": "closed",
        "runtime_event_diagnostics": {
            "schema_version": "traceusb.runtime_event_stream_diagnostics.v1",
            "candidate_ordinal": 1,
            "observer_enabled": True,
            "observer_failed": False,
            "overflow": False,
            "invalid": False,
            "closure_complete": True,
            "valid": True,
            "events": [
                {"ordinal": ordinal, "kind": kind}
                for ordinal, kind in enumerate(event_kinds, 1)
            ],
            "event_counts": event_counts,
            "projector_accepted_counts": dict(event_counts),
            "mcp_stage_counts": {
                "request_accepted": 5,
                "running": 5,
                "completed": 5,
                "outcome_unknown": 0,
                "replay_completed": 0,
                "settled": 5,
            },
            "terminal_observed": True,
            "closure_reason": "turn_terminal",
            "server_failure_code": None,
        },
        "runtime_event_diagnostics_valid": True,
        "durable_tool_sequence": [
            {"ordinal": ordinal, "tool_name": tool_name, "status": "completed"}
            for ordinal, tool_name in enumerate(module._EXPECTED_TOOL_SEQUENCE, 1)
        ],
        "durable_tool_sequence_authority": "durable_aggregate",
        "durable_tool_sequence_valid": True,
        "durable_outcome_unknown": False,
        "checks": checks,
        "tool_names": list(module._EXPECTED_TOOL_SEQUENCE),
        "refs": {
            "evidence_ids": ["EV-SYNTHETIC-1", "EV-SYNTHETIC-2"],
            "claim_ids": [],
            "source_tool_call_ids": [],
            "audit_ids": [],
            "review_id": "REVIEW-SYNTHETIC",
            "report_id": "RPT-SYNTHETIC",
        },
        "side_effects": dict(module._FALSE_SIDE_EFFECTS),
    }
    return {
        "schema_version": module.INPUT_SCHEMA_VERSION,
        "status": "completed_quality_fail",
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


def _write_payload(tmp_path: Path, payload: dict) -> tuple[Path, str]:
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path = tmp_path / "live-quality.json"
    path.write_bytes(data)
    return path, hashlib.sha256(data).hexdigest()


def test_bounded_fixture_classifies_without_guessing_root_cause(tmp_path: Path):
    module = _module()
    payload = _payload(module)
    input_path, digest = _write_payload(tmp_path, payload)
    output = tmp_path / "disposition.json"
    result = module.finalize(
        input_path=input_path,
        output_path=output,
        expected_sha256=digest,
    )
    assert result["status"] == "pass"
    assert result["provider_called_by_disposition"] is False
    assert result["automatic_retry"] is False
    assert result["production_enablement"] is False
    assert result["classification"]["confirmed_claim_authority"] == "absent"
    assert (
        result["classification"]["review_finding_state"]
        == "downstream_absent_consistent"
    )
    assert result["classification"]["terminal_contract"] == "violated_unlocalized"
    assert result["classification"]["root_cause"] == "undetermined_from_bounded_v1"
    assert "claim_decision" in result["unknowns"]
    assert "terminal_forbidden_category" in result["unknowns"]
    serialized = output.read_text(encoding="utf-8")
    scenario = payload["scenarios"][0]
    for forbidden in (
        scenario["case_id"],
        scenario["run_id"],
        *scenario["refs"]["evidence_ids"],
        scenario["refs"]["review_id"],
        scenario["refs"]["report_id"],
    ):
        assert forbidden not in serialized


def test_hash_mismatch_fails_before_output(tmp_path: Path):
    module = _module()
    input_path, _ = _write_payload(tmp_path, _payload(module))
    output = tmp_path / "disposition.json"
    with pytest.raises(module.SemanticFailureDispositionError, match="input:sha256"):
        module.finalize(
            input_path=input_path,
            output_path=output,
            expected_sha256="0" * 64,
        )
    assert not output.exists()


def test_input_output_alias_is_rejected_without_destroying_evidence(tmp_path: Path):
    module = _module()
    input_path, digest = _write_payload(tmp_path, _payload(module))
    original = input_path.read_bytes()
    with pytest.raises(
        module.SemanticFailureDispositionError, match="output:input_alias"
    ):
        module.finalize(
            input_path=input_path,
            output_path=input_path,
            expected_sha256=digest,
        )
    assert input_path.read_bytes() == original


@pytest.mark.parametrize(
    ("mutator", "reason"),
    [
        (lambda payload: payload.update(status="completed_quality_pass"), "top:status"),
        (lambda payload: payload.update(extra="value"), "top:keys"),
        (
            lambda payload: payload["scenarios"][0].update(
                semantic_evaluator_entered=False
            ),
            "scenario:semantic_evaluator_entered",
        ),
        (
            lambda payload: payload["scenarios"][0].update(
                durable_outcome_unknown=True
            ),
            "scenario:durable_outcome_unknown",
        ),
        (
            lambda payload: payload["scenarios"][0]["failure_codes"].append(
                "unknown_failure"
            ),
            "scenario:failure_codes",
        ),
        (
            lambda payload: payload["scenarios"][0]["durable_tool_sequence"][2].update(
                status="failed"
            ),
            "scenario:sequence_value",
        ),
        (
            lambda payload: next(
                item
                for item in payload["scenarios"][0]["checks"]
                if item["id"] == "review_claim_authority_parity"
            )["observed"].update(verified_claim_count=1),
            "checks:review_parity",
        ),
        (
            lambda payload: next(
                item
                for item in payload["scenarios"][0]["checks"]
                if item["id"] == "scenario_finding_confirmed"
            )["observed"].update(count=1),
            "checks:confirmed_count",
        ),
        (
            lambda payload: payload["scenarios"][0]["provider_diagnostics"][
                "request_observations"
            ][5].update(translated_tool_call_count=1),
            "provider:translated_sequence",
        ),
        (
            lambda payload: payload["scenarios"][0]["runtime_event_diagnostics"].update(
                closure_reason="stream_eof"
            ),
            "runtime:closure",
        ),
    ],
)
def test_contract_drift_fails_closed(tmp_path: Path, mutator, reason: str):
    module = _module()
    payload = deepcopy(_payload(module))
    mutator(payload)
    path, digest = _write_payload(tmp_path, payload)
    with pytest.raises(module.SemanticFailureDispositionError, match=reason):
        module.finalize(
            input_path=path,
            output_path=tmp_path / "out.json",
            expected_sha256=digest,
        )


@pytest.mark.parametrize(
    "marker",
    [
        "MiniMax_API_KEY=synthetic",
        "provider_payload=synthetic",
        "C:\\customer\\case.json",
        "\\\\server\\share\\case.json",
        "/var/customer/case.json",
    ],
)
def test_secret_raw_and_path_values_fail_closed(tmp_path: Path, marker: str):
    module = _module()
    payload = deepcopy(_payload(module))
    payload["scenarios"][0]["failure_codes"][0] = marker
    path, digest = _write_payload(tmp_path, payload)
    with pytest.raises(
        module.SemanticFailureDispositionError,
        match="input:(raw_marker|absolute_path)",
    ):
        module.finalize(
            input_path=path,
            output_path=tmp_path / "out.json",
            expected_sha256=digest,
        )


def test_completed_claim_tool_is_not_reported_as_confirmed_claim():
    module = _module()
    result = module.build_disposition(_payload(module), input_sha256="a" * 64)
    assert (
        result["classification"]["claim_tool_execution"]
        == "completed_not_equivalent_to_confirmed_claim"
    )
    assert result["classification"]["confirmed_claim_count"] == 0
    assert result["classification"]["review_independent_defect_confirmed"] is False
