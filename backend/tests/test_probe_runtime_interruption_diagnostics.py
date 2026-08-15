from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import probe_runtime_interruption_diagnostics as probe  # noqa: E402


def test_interruption_probe_result_rejects_unallowlisted_diagnostics():
    class Run:
        status = "interrupted"
        error_code = "secret-path-code"
        owner_instance_id = ""
        terminal_artifact_rel_path = ""
        terminal_audit_id = ""

    item = probe._result(
        scenario="synthetic",
        phase="not-allowlisted",
        boundary="not-allowlisted",
        observed_code="secret-path-code",
        run=Run(),
        tool_call_count=1,
        outcome_unknown=True,
        cleanup=True,
        admission_released=True,
    )

    assert item["phase"] == "unknown"
    assert item["boundary"] == "unknown"
    assert item["observed_code"] == "unknown"
    assert item["durable_run_error_code"] == "unknown"
    assert item["raw_exception_persisted"] is False


def test_interruption_probe_reads_server_owned_posture_and_fails_closed_on_drift(monkeypatch):
    monkeypatch.setattr(probe, "is_exact_runtime_registry", lambda: False)
    posture = probe._runtime_posture()

    assert posture["registry_tool_count"] == probe.EXPECTED_REGISTRY_TOOL_COUNT
    assert posture["registry_exact"] is False
    assert posture["production_policy"] == probe.EXPECTED_PRODUCTION_POLICY
    assert posture["production_policy_is_reject"] is True
    assert posture["posture_safe"] is False


def test_interruption_probe_drives_turn_boundary_without_provider(tmp_path, monkeypatch):
    monkeypatch.setenv(probe.TEST_PROVIDER_ENV, probe._provider_script())
    runtime = probe._runtime_home(tmp_path)

    result = asyncio.run(
        probe._run_driver_scenario(
            runtime,
            case_id="CASE-20260810-PROBE-UNIT",
            scenario="turn_interrupted",
            phase="turn_event",
            boundary="runtime_turn",
            mode="turn_interrupted",
        )
    )

    assert result["observed_code"] == "runtime_turn_interrupted"
    assert result["durable_run_status"] == "interrupted"
    assert result["owner_released"] is True
    assert result["admission_released"] is True
    assert result["cleanup"] is True
    assert result["provider_called"] is False
    assert "MiniMax_API_KEY" not in json.dumps(result, ensure_ascii=False)
