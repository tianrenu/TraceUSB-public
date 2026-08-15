from __future__ import annotations

from copy import deepcopy
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "disposition_findings_first_diagnostics_failure.py"


def _module():
    spec = importlib.util.spec_from_file_location(
        "disposition_findings_first_diagnostics_failure", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _live_payload(module=None) -> dict:
    module = module or _module()
    events = [
        {"ordinal": ordinal, "kind": kind}
        for ordinal, kind in enumerate(module._EXPECTED_EVENT_SEQUENCE, 1)
    ]
    assert Counter(item["kind"] for item in events) == Counter(
        module._EXPECTED_EVENT_COUNTS
    )
    scenario = {
        "schema_version": module.INPUT_SCHEMA_VERSION,
        "status": "transport_failed",
        "scenario_id": "independent_security_finding",
        "case_id": "CASE-SYNTHETIC-DIAGNOSTICS-DISPOSITION",
        "run_id": "AGRUN-SYNTHETIC-DIAGNOSTICS-DISPOSITION",
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "runtime_status": "interrupted",
        "failure_codes": ["unknown_runtime_failure"],
        "elapsed_ms": 123,
        "tool_call_counts_authority": "durable_aggregate",
        "automatic_retry": False,
        "semantic_evaluator_entered": False,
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
                    "provider_event_count": ordinal,
                    "translated_tool_call_count": 1,
                    "result_code": "completed" if ordinal < 4 else "cancelled",
                }
                for ordinal in range(1, 5)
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
            "events": events,
            "event_counts": dict(module._EXPECTED_EVENT_COUNTS),
            "projector_accepted_counts": dict(module._EXPECTED_ACCEPTED_COUNTS),
            "mcp_stage_counts": dict(module._EXPECTED_MCP_COUNTS),
            "terminal_observed": False,
            "closure_reason": "projector_error",
            "server_failure_code": "runtime_event_stream_failed",
        },
        "runtime_event_diagnostics_valid": True,
        "durable_tool_sequence": [
            {"ordinal": ordinal, "tool_name": tool_name, "status": status}
            for ordinal, (tool_name, status) in enumerate(
                module._EXPECTED_TOOL_SEQUENCE, 1
            )
        ],
        "durable_tool_sequence_authority": "durable_aggregate",
        "durable_tool_sequence_valid": True,
        "durable_outcome_unknown": True,
        "failure_guidance": {
            "schema_version": "traceusb.agent_run_failure_guidance.v1",
            "code": "unknown_runtime_failure",
            "category": "unknown_runtime_failure",
            "phase": "unknown",
            "automatic_retry": False,
            "operator_next_action": "review_unknown_outcome",
            "diagnostic_reason": "unknown_runtime_failure_boundary",
            "durable_tool_call_count": 3,
            "completed_tool_call_count": 2,
            "failed_tool_call_count": 0,
            "outcome_unknown_tool_call_count": 1,
            "tool_call_counts_authority": "durable_aggregate",
            "advisory": True,
            "confirmed_fact": False,
            "raw_error_detail_exposed": False,
            "raw_error_detail_included": False,
        },
    }
    return {
        "schema_version": module.INPUT_SCHEMA_VERSION,
        "status": "transport_failed",
        "observed_at": "2026-08-15T00:00:00+00:00",
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "transport_and_quality_separated": True,
        "scenarios": [scenario],
        "provider_called": True,
        "registry_tool_count": 42,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }


def _serialize(payload: dict) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _index_payload(module, *, live_data: bytes) -> dict:
    items = []
    for ordinal, name in enumerate(module._INDEX_ITEM_NAMES, 1):
        if name == "live-quality.json":
            data = live_data
        else:
            data = f"synthetic-{ordinal}".encode("ascii")
        items.append(
            {
                "name": name,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    return {
        "schema_version": module.INDEX_SCHEMA_VERSION,
        "status": "fail",
        "execution_scope": "single synthetic MiniMax Findings-first diagnostics-aware candidate",
        "candidate_status": "transport_failed",
        "transport_status": "transport_failed",
        "semantic_evaluation": "not_entered",
        "runtime_event_observation_state": "closed",
        "runtime_closure_reason": "projector_error",
        "diagnostics_contract_status": "not_applicable",
        "provider_called": True,
        "secret_scan_passed": True,
        "component_raw_not_indexed": True,
        "claim_diagnostic_item_count": 0,
        "terminal_diagnostic_matched": False,
        "terminal_diagnostic_categories": [],
        "items": items,
    }


def _write_inputs(
    tmp_path: Path,
    live_payload: dict,
    *,
    index_mutator=None,
) -> tuple[Path, str, Path, str]:
    module = _module()
    live_data = _serialize(live_payload)
    index_payload = _index_payload(module, live_data=live_data)
    if index_mutator is not None:
        index_mutator(index_payload)
    index_data = _serialize(index_payload)
    live_path = tmp_path / "live-quality.json"
    index_path = tmp_path / "evidence-index.json"
    live_path.write_bytes(live_data)
    index_path.write_bytes(index_data)
    return (
        live_path,
        hashlib.sha256(live_data).hexdigest(),
        index_path,
        hashlib.sha256(index_data).hexdigest(),
    )


def _finalize(module, tmp_path: Path, payload: dict, *, index_mutator=None):
    live_path, live_sha, index_path, index_sha = _write_inputs(
        tmp_path, payload, index_mutator=index_mutator
    )
    output = tmp_path / "disposition.json"
    result = module.finalize(
        live_input_path=live_path,
        failed_index_path=index_path,
        output_path=output,
        expected_live_sha256=live_sha,
        expected_index_sha256=index_sha,
    )
    return result, output, live_path, index_path


def test_bounded_failure_is_classified_without_guessing_root_cause(tmp_path: Path):
    module = _module()
    payload = _live_payload(module)
    result, output, _, _ = _finalize(module, tmp_path, payload)
    assert result["status"] == "pass"
    assert result["provider_called_by_disposition"] is False
    assert result["automatic_retry"] is False
    assert result["production_enablement"] is False
    assert (
        result["classification"]["transport_classification_authority"]
        == "not_reliably_finalized"
    )
    assert result["classification"]["projector_failure_observed"] is True
    assert result["classification"]["claim_outcome"] == "outcome_unknown_no_replay"
    assert result["classification"]["failure_code_coherence"] == "mismatch_observed"
    assert result["classification"]["root_cause"] == "undetermined_from_bounded_v1"
    assert "pending_checkpoint_same_millisecond_collision" in result["unknowns"]
    assert result["source_candidate"]["agent_message_observed_count"] == 4
    assert (
        result["source_candidate"]["agent_message_projector_accepted_count"] == 3
    )
    serialized = output.read_text(encoding="utf-8")
    scenario = payload["scenarios"][0]
    assert scenario["case_id"] not in serialized
    assert scenario["run_id"] not in serialized
    assert payload["observed_at"] not in serialized


@pytest.mark.parametrize("which", ["live", "index"])
def test_hash_mismatch_fails_before_output(tmp_path: Path, which: str):
    module = _module()
    live_path, live_sha, index_path, index_sha = _write_inputs(
        tmp_path, _live_payload(module)
    )
    output = tmp_path / "disposition.json"
    with pytest.raises(
        module.DiagnosticsFailureDispositionError,
        match=f"{which}:sha256",
    ):
        module.finalize(
            live_input_path=live_path,
            failed_index_path=index_path,
            output_path=output,
            expected_live_sha256="0" * 64 if which == "live" else live_sha,
            expected_index_sha256="0" * 64 if which == "index" else index_sha,
        )
    assert not output.exists()


def test_output_alias_is_rejected_without_destroying_input(tmp_path: Path):
    module = _module()
    live_path, live_sha, index_path, index_sha = _write_inputs(
        tmp_path, _live_payload(module)
    )
    original = live_path.read_bytes()
    with pytest.raises(
        module.DiagnosticsFailureDispositionError, match="output:input_alias"
    ):
        module.finalize(
            live_input_path=live_path,
            failed_index_path=index_path,
            output_path=live_path,
            expected_live_sha256=live_sha,
            expected_index_sha256=index_sha,
        )
    assert live_path.read_bytes() == original


@pytest.mark.parametrize(
    ("mutator", "reason"),
    [
        (lambda payload: payload.update(schema_version="future.v2"), "top:schema"),
        (lambda payload: payload.update(extra="value"), "top:keys"),
        (
            lambda payload: payload["scenarios"][0]["provider_diagnostics"][
                "request_observations"
            ][3].update(result_code="completed"),
            "provider:result",
        ),
        (
            lambda payload: payload["scenarios"][0]["provider_diagnostics"][
                "request_observations"
            ][2].update(translated_tool_call_count=0),
            "provider:translated_count",
        ),
        (
            lambda payload: payload["scenarios"][0]["durable_tool_sequence"][
                2
            ].update(status="completed"),
            "scenario:sequence_value",
        ),
        (
            lambda payload: payload["scenarios"][0].update(
                durable_outcome_unknown=False
            ),
            "scenario:durable_outcome_unknown",
        ),
        (
            lambda payload: payload["scenarios"][0][
                "runtime_event_diagnostics"
            ].update(closure_reason="stream_eof"),
            "runtime:closure",
        ),
        (
            lambda payload: payload["scenarios"][0][
                "runtime_event_diagnostics"
            ].update(server_failure_code="unknown_runtime_failure"),
            "runtime:server_failure_code",
        ),
        (
            lambda payload: payload["scenarios"][0].update(
                failure_codes=["runtime_event_stream_failed"]
            ),
            "scenario:failure_codes",
        ),
        (
            lambda payload: payload["scenarios"][0]["failure_guidance"].update(
                code="runtime_event_stream_failed"
            ),
            "guidance:code",
        ),
        (
            lambda payload: payload["scenarios"][0][
                "runtime_event_diagnostics"
            ]["projector_accepted_counts"].update(agent_message_completed=4),
            "runtime:accepted_counts:count",
        ),
    ],
)
def test_live_contract_drift_fails_closed(
    tmp_path: Path, mutator, reason: str
):
    module = _module()
    payload = deepcopy(_live_payload(module))
    mutator(payload)
    with pytest.raises(module.DiagnosticsFailureDispositionError, match=reason):
        _finalize(module, tmp_path, payload)


@pytest.mark.parametrize(
    ("mutator", "reason"),
    [
        (lambda index: index.update(status="pass"), "index:status"),
        (lambda index: index.update(extra="value"), "index:keys"),
        (
            lambda index: next(
                item for item in index["items"] if item["name"] == "live-quality.json"
            ).update(sha256="0" * 64),
            "index:live_sha256",
        ),
        (
            lambda index: index.update(runtime_closure_reason="stream_eof"),
            "index:runtime_closure_reason",
        ),
        (
            lambda index: index.update(candidate_status=["transport_failed"]),
            "index:candidate_status",
        ),
    ],
)
def test_failed_index_drift_fails_closed(
    tmp_path: Path, mutator, reason: str
):
    module = _module()
    with pytest.raises(module.DiagnosticsFailureDispositionError, match=reason):
        _finalize(
            module,
            tmp_path,
            _live_payload(module),
            index_mutator=mutator,
        )


@pytest.mark.parametrize(
    ("mutator", "reason"),
    [
        (lambda payload: payload.update(status=["transport_failed"]), "top:status"),
        (
            lambda payload: payload["scenarios"][0].update(
                durable_outcome_unknown=1
            ),
            "scenario:durable_outcome_unknown",
        ),
        (
            lambda payload: payload["scenarios"][0].update(
                failure_codes={"code": "unknown_runtime_failure"}
            ),
            "scenario:failure_codes",
        ),
        (
            lambda payload: payload["scenarios"][0][
                "runtime_event_diagnostics"
            ]["event_counts"].update(agent_message_completed=True),
            "runtime:event_counts:count",
        ),
    ],
)
def test_non_scalar_and_bool_as_int_values_fail_closed(
    tmp_path: Path, mutator, reason: str
):
    module = _module()
    payload = deepcopy(_live_payload(module))
    mutator(payload)
    with pytest.raises(module.DiagnosticsFailureDispositionError, match=reason):
        _finalize(module, tmp_path, payload)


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
    payload = deepcopy(_live_payload(module))
    payload["scenarios"][0]["failure_codes"][0] = marker
    with pytest.raises(
        module.DiagnosticsFailureDispositionError,
        match="input:(raw_marker|absolute_path)",
    ):
        _finalize(module, tmp_path, payload)


def test_duplicate_json_key_fails_closed(tmp_path: Path):
    module = _module()
    live_path, live_sha, index_path, index_sha = _write_inputs(
        tmp_path, _live_payload(module)
    )
    data = live_path.read_text(encoding="utf-8").replace(
        '  "status": "transport_failed",',
        '  "status": "transport_failed",\n  "status": "transport_failed",',
        1,
    ).encode("utf-8")
    live_path.write_bytes(data)
    live_sha = hashlib.sha256(data).hexdigest()
    with pytest.raises(
        module.DiagnosticsFailureDispositionError, match="input:duplicate_key"
    ):
        module.finalize(
            live_input_path=live_path,
            failed_index_path=index_path,
            output_path=tmp_path / "out.json",
            expected_live_sha256=live_sha,
            expected_index_sha256=index_sha,
        )
