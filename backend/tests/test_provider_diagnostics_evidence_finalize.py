from __future__ import annotations

import argparse
import json

import pytest

from scripts.finalize_provider_diagnostics_evidence import (
    _decode_bytes,
    finalize,
)


def _write_json(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


def _valid_diagnostics():
    return {
        "schema_version": "traceusb.minimax_gateway_diagnostics_probe.v1",
        "status": "pass",
        "synthetic_input_only": True,
        "external_provider_called": False,
        "secret_scan_passed": True,
        "raw_provider_content_persisted": False,
        "observer_parity": True,
        "observer_primitive_boundary": True,
        "overflow_boundary": True,
        "production_policy_is_reject": True,
        "registry_exact": True,
        "registry_tool_count": 42,
    }


def _valid_oracle():
    return {
        "schema_version": "traceusb.findings_first_replay_oracle.v1",
        "status": "pass",
        "synthetic_input_only": True,
        "provider_called": False,
        "secret_scan_passed": True,
        "raw_provider_content_persisted": False,
        "production_policy": "REJECT",
        "registry_tool_count": 42,
    }


def _valid_preflight():
    return {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": "not_run",
        "synthetic_input_only": True,
        "provider_called": False,
        "semantic_evaluator_entered": False,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "case_cleanup": True,
    }


def _make_fixture(tmp_path):
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    package = tmp_path / "package"
    (package / "cases").mkdir(parents=True)
    (package / "cases" / ".keep").write_text("", encoding="utf-8")

    verifier_fields = {
        "status": "pass",
        "source_commit": "b24aa20107f365a1d0f06de9e0b28df5c516c7dd",
    }
    for field in (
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
    ):
        verifier_fields[field] = True
    verifier = evidence / "component-verifier.json"
    _write_json(verifier, verifier_fields)

    manifest = evidence / "manifest.txt"
    manifest.write_text(
        "\n".join(
            (
                "manifest_verified=True",
                "manifest_file_count=10",
                "manifest_missing_count=0",
                "manifest_mismatch_count=0",
                "manifest_unexpected_count=0",
            )
        ),
        encoding="utf-8",
    )
    health = evidence / "health.txt"
    health.write_bytes(
        json.dumps(
            {
                "active_run_count": 0,
                "case_count": 0,
                "owned_run_count": 0,
                "runtime_run_count": 0,
                "switch_safe": True,
                "side_effects": {
                    "calls_llm": False,
                    "executes_commands": False,
                    "writes_audit": False,
                    "writes_case_db": False,
                    "writes_files": False,
                },
            }
        ).encode("utf-16")
    )
    source_runner = tmp_path / "source-runner.py"
    packaged_runner = tmp_path / "packaged-runner.py"
    source_runner.write_text("runner", encoding="utf-8")
    packaged_runner.write_text("runner", encoding="utf-8")

    for name, payload in (
        ("source-diagnostics.json", _valid_diagnostics()),
        ("packaged-diagnostics.json", _valid_diagnostics()),
        ("source-oracle.json", _valid_oracle()),
        ("packaged-oracle.json", _valid_oracle()),
        ("one-shot-preflight.json", _valid_preflight()),
    ):
        _write_json(evidence / name, payload)

    return argparse.Namespace(
        evidence_dir=evidence,
        package_dir=package,
        component_verifier=verifier,
        manifest_transcript=manifest,
        health_transcript=health,
        source_runner=source_runner,
        packaged_runner=packaged_runner,
    ), evidence


def test_decode_bytes_accepts_powershell_utf16le_transcript():
    assert _decode_bytes('{"switch_safe": true}'.encode("utf-16")) == '{"switch_safe": true}'
    assert _decode_bytes('{"switch_safe": true}'.encode("utf-16-le")) == '{"switch_safe": true}'


def test_finalize_accepts_utf16_health_and_emits_bounded_summaries(tmp_path):
    args, evidence = _make_fixture(tmp_path)
    result = finalize(args)

    assert result["status"] == "pass"
    assert result["provider_called"] is False
    assert json.loads((evidence / "health-final.json").read_text(encoding="utf-8"))["side_effects"] == {
        "calls_llm": False,
        "executes_commands": False,
        "writes_audit": False,
        "writes_case_db": False,
        "writes_files": False,
    }
    assert json.loads((evidence / "artifact-scan.json").read_text(encoding="utf-8"))["secret_scan_passed"] is True


@pytest.mark.parametrize(
    "mutation",
    (
        "diagnostics_status",
        "diagnostics_provider_called",
        "diagnostics_mismatch",
        "oracle_status",
        "oracle_provider_called",
        "oracle_mismatch",
        "preflight_provider_missing",
    ),
)
def test_finalize_is_fail_closed_for_tampered_provider_free_inputs(tmp_path, mutation):
    args, evidence = _make_fixture(tmp_path)
    if mutation == "diagnostics_status":
        payload = _valid_diagnostics()
        payload["status"] = "fail"
        _write_json(evidence / "source-diagnostics.json", payload)
    elif mutation == "diagnostics_provider_called":
        payload = _valid_diagnostics()
        payload["external_provider_called"] = True
        _write_json(evidence / "source-diagnostics.json", payload)
    elif mutation == "diagnostics_mismatch":
        payload = _valid_diagnostics()
        payload["observer_parity"] = False
        _write_json(evidence / "packaged-diagnostics.json", payload)
    elif mutation == "oracle_status":
        payload = _valid_oracle()
        payload["status"] = "fail"
        _write_json(evidence / "source-oracle.json", payload)
    elif mutation == "oracle_provider_called":
        payload = _valid_oracle()
        payload["provider_called"] = True
        _write_json(evidence / "source-oracle.json", payload)
    elif mutation == "oracle_mismatch":
        payload = _valid_oracle()
        payload["registry_tool_count"] = 41
        _write_json(evidence / "packaged-oracle.json", payload)
    else:
        payload = _valid_preflight()
        payload.pop("provider_called")
        _write_json(evidence / "one-shot-preflight.json", payload)

    result = finalize(args)
    summary = json.loads((evidence / "gate-input-summary.json").read_text(encoding="utf-8"))
    assert result["status"] == "fail"
    assert summary["status"] == "fail"
