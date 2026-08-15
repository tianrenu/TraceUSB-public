from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.case_read import list_audit_events
from app.services.scenario_verify import ScenarioVerifyOptions, verify_scenario


PROJECT_ROOT = Path(__file__).resolve().parents[2]
VERIFIER = PROJECT_ROOT / "scripts" / "verify_scenario.py"
TRACE002_DIR = PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-002"
TRACE003_DIR = PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-003"


def test_trace002_verify_service_passes_and_cleans_default_case(tmp_path: Path):
    result = verify_scenario(
        runtime=RuntimePaths.from_home(tmp_path),
        scenario_dir=TRACE002_DIR,
        options=ScenarioVerifyOptions(
            scenario_id="multi-hop-trace-002",
            case_id="CASE-20260630-VERIFY-trace002-clean",
            keep_case=False,
        ),
    )

    assert result["status"] == "passed"
    assert result["nat_preview_match_count"] == 2
    assert result["nat_commit_committed"] is False
    assert result["nat_commit_blocker_committed"] is True
    assert result["no_confirmed_downstream_host_edge"] is True
    assert result["cleanup_completed"] is True
    assert result["verification_case_retained"] is False
    assert result["side_effects"]["writes_active_case"] is False
    assert not (tmp_path / "cases" / "CASE-20260630-VERIFY-trace002-clean").exists()


def test_trace002_verify_service_can_retain_case_with_scenario_verified_audit(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    case_id = "CASE-20260630-VERIFY-trace002-keep"

    result = verify_scenario(
        runtime=runtime,
        scenario_dir=TRACE002_DIR,
        options=ScenarioVerifyOptions(
            scenario_id="multi-hop-trace-002",
            case_id=case_id,
            keep_case=True,
        ),
    )

    assert result["status"] == "passed"
    assert result["cleanup_completed"] is False
    assert result["verification_case_retained"] is True
    assert (tmp_path / "cases" / case_id).is_dir()
    audits = list_audit_events(runtime, case_id)
    assert any(event["action_type"] == "scenario.verified" for event in audits)


def test_trace002_verifier_passes_with_generated_scenario(tmp_path: Path):
    result = subprocess.run(
        [
            sys.executable,
            str(VERIFIER),
            "--scenario-id",
            "multi-hop-trace-002",
            "--case-id",
            "CASE-20260628-trace002-test",
            "--home",
            str(tmp_path),
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr + result.stdout
    assert "verify_status=passed" in result.stdout
    assert "nat_preview_match_count=2" in result.stdout
    assert "nat_commit_committed=False" in result.stdout
    assert "nat_commit_blocker_committed=True" in result.stdout


def test_trace003_verify_service_runs_cross_type_assertions_and_cleans_case(
    tmp_path: Path,
):
    result = verify_scenario(
        runtime=RuntimePaths.from_home(tmp_path),
        scenario_dir=TRACE003_DIR,
        options=ScenarioVerifyOptions(
            scenario_id="multi-hop-trace-003",
            case_id="CASE-20260701-VERIFY-trace003-clean",
            keep_case=False,
        ),
    )

    assert result["status"] == "passed"
    assert result["required_source_types_present"] is True
    assert result["nat_ambiguity_blocker"] is True
    assert result["no_confirmed_downstream_host_edge"] is True
    assert result["web_analysis_status"] == "committed"
    assert result["web_hypothesis_not_confirmed"] is True
    assert result["linux_analysis_status"] == "committed"
    assert result["linux_hypothesis_not_confirmed"] is True
    assert result["web_event_in_timeline"] is True
    assert result["linux_event_in_timeline"] is True
    assert result["no_confirmed_compromise"] is True
    assert result["cleanup_completed"] is True
    assert not (tmp_path / "cases" / "CASE-20260701-VERIFY-trace003-clean").exists()


def test_trace003_verifier_script_outputs_cross_type_evidence_lines(tmp_path: Path):
    result = subprocess.run(
        [
            sys.executable,
            str(VERIFIER),
            "--scenario-id",
            "multi-hop-trace-003",
            "--case-id",
            "CASE-20260701-VERIFY-trace003-script",
            "--home",
            str(tmp_path),
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr + result.stdout
    assert "trace003_verify_status=passed" in result.stdout
    assert "trace003_required_source_types_present=True" in result.stdout
    assert "trace003_nat_ambiguity_blocker=True" in result.stdout
    assert "trace003_web_hypothesis_not_confirmed=True" in result.stdout
    assert "trace003_linux_hypothesis_not_confirmed=True" in result.stdout
    assert "trace003_web_event_in_timeline=True" in result.stdout
    assert "trace003_linux_event_in_timeline=True" in result.stdout
    assert "trace003_no_confirmed_compromise=True" in result.stdout


def test_verifier_fails_for_unknown_scenario(tmp_path: Path):
    result = subprocess.run(
        [
            sys.executable,
            str(VERIFIER),
            "--scenario-id",
            "not-a-scenario",
            "--case-id",
            "CASE-20260628-missing",
            "--home",
            str(tmp_path),
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert "verify_status=failed" in result.stdout
