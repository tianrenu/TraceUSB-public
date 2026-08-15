from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_tasks,
)
from app.services.cases import create_case_workspace
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.scenario_verify import ScenarioVerifyOptions, verify_scenario


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCENARIO_ID = "human-ai-field-ir-001"
SCENARIO_DIR = PROJECT_ROOT / "samples" / "scenarios" / SCENARIO_ID
VERIFIER = PROJECT_ROOT / "scripts" / "verify_scenario.py"
EXPECTED_ASSERTIONS = [
    "shared_egress_reframed_as_nat_attribution",
    "historical_gap_blocks_confirmed_source_host",
    "blocker_does_not_stop_candidate_tasks",
    "zero_hit_has_bounded_coverage",
    "independent_risk_not_incident_attribution",
    "preservation_warning_and_evidence_loss_recorded",
    "query_refinement_is_durable",
    "control_validation_not_historical_attribution",
    "unresolved_attribution_is_terminal_disposition",
    "durable_reopen_can_continue",
    "review_and_final_report_boundaries_differ",
    "synthetic_identifiers_only",
]


def test_human_field_verifier_passes_all_golden_assertions_and_cleans_case(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case_id = "CASE-20260726-VERIFY-HF-CLEAN"

    result = verify_scenario(
        runtime,
        SCENARIO_DIR,
        ScenarioVerifyOptions(
            scenario_id=SCENARIO_ID,
            case_id=case_id,
            keep_case=False,
        ),
    )

    assert result["status"] == "passed"
    assert result["golden_assertion_count"] == 12
    assert result["golden_assertion_passed_count"] == 12
    assert [item["name"] for item in result["assertions"]] == EXPECTED_ASSERTIONS
    assert all(item["passed"] for item in result["assertions"])
    assert result["required_source_types_present"] is True
    assert result["loaded_evidence_count"] == 12
    assert result["unresolved_attribution_terminal"] is True
    assert result["no_confirmed_source_host"] is True
    assert result["durable_reopen_can_continue"] is True
    assert result["review_final_boundary_passed"] is True
    assert result["query_refinement_durable"] is True
    assert result["runtime_tool_call_count"] == 10
    assert result["runtime_owner_generation_after_reopen"] >= 2
    assert result["cleanup_completed"] is True
    assert result["verification_case_retained"] is False
    assert result["side_effects"] == {
        "writes_verification_case": True,
        "writes_active_case": False,
        "writes_audit": True,
        "calls_llm": False,
        "executes_commands": False,
    }
    assert not runtime.case_dir(case_id).exists()


def test_human_field_retained_case_has_durable_history_and_distinct_report_boundary(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case_id = "CASE-20260726-VERIFY-HF-KEEP"

    result = verify_scenario(
        runtime,
        SCENARIO_DIR,
        ScenarioVerifyOptions(
            scenario_id=SCENARIO_ID,
            case_id=case_id,
            keep_case=True,
        ),
    )

    assert result["status"] == "passed"
    assert result["cleanup_completed"] is False
    assert list_commands(runtime, case_id) == []
    tasks = {item["title"]: item for item in list_tasks(runtime, case_id)}
    assert tasks["Resolve historical NAT attribution Evidence gap"]["status"] == (
        "waiting_customer"
    )
    assert tasks["Preserve volatile Evidence on HOST-ALPHA"]["status"] == (
        "waiting_customer"
    )
    assert tasks["Assess HOST-BRAVO independent security risk"]["status"] == "ready"
    assert tasks["Retest HOST-CHARLIE with refined bounded query"]["status"] == (
        "ready"
    )

    aggregate = SQLiteRuntimeProjectionStore(runtime).get_run(
        case_id, result["runtime_run_id"]
    )
    assert [item.tool_name for item in aggregate.tool_calls] == [
        "task_create",
        "task_create",
        "task_create",
        "task_create",
        "triage_correlation_analyze",
        "nat_trace_analyze",
        "claim_propose",
        "claim_propose",
        "claim_propose",
        "claim_propose",
    ]
    assert aggregate.steps[-1].runtime_call_id == "call-hf-claim-unresolved"
    assert len({item.runtime_call_id for item in aggregate.steps}) == 10

    audits = list_audit_events(runtime, case_id)
    action_types = {item["action_type"] for item in audits}
    assert "scenario.query_refinement.recorded" in action_types
    assert "scenario.evidence_loss.recorded" in action_types
    assert "report.review.saved" in action_types
    assert "report.final_draft.saved" in action_types
    assert "scenario.verified" in action_types

    query_history = (
        runtime.case_dir(case_id)
        / "exports"
        / "audit"
        / "query-refinement-history.json"
    )
    history = json.loads(query_history.read_text(encoding="utf-8"))
    assert [item["result_classification"] for item in history["attempts"]] == [
        "false_positive",
        "bounded_no_match",
    ]
    assert history["attempts"][0]["query"] == (
        "process_name_or_command_line contains F8"
    )

    review_path = runtime.traceusb_home / Path(result["review_rel_path"])
    report_path = runtime.traceusb_home / Path(result["final_report_rel_path"])
    review = json.loads(review_path.read_text(encoding="utf-8"))
    report = report_path.read_text(encoding="utf-8")
    assert any(
        item["rel_path"].endswith("exports/audit/query-refinement-history.json")
        for item in review["artifact_refs"]
    )
    assert "process_name_or_command_line contains F8" not in report
    assert "## Unresolved Attribution" in report
    assert "disposition=`unresolved_due_evidence_gap`" in report
    assert "## Independent Security Findings" in report
    assert "## Negative Observations" in report
    assert "## Control Validation" in report


def test_human_field_verifier_does_not_pollute_active_case_or_runtime_settings(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    active_case_id = "CASE-20260726-ACTIVE-HF"
    active_case = create_case_workspace(
        runtime,
        active_case_id,
        "Active Synthetic Case",
        "Synthetic Lab",
    )
    active_marker = active_case.case_dir_abs / "active-case-marker.txt"
    active_marker.write_text("active case must remain unchanged\n", encoding="utf-8")
    config_path = runtime.traceusb_home / "config" / "runtime_settings.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(
            {"active_case_id": active_case_id, "recent_case_ids": [active_case_id]},
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    before_config = config_path.read_bytes()
    before_db_sha = _sha256(active_case.case_dir_abs / "case.db")
    before_marker = active_marker.read_bytes()
    verification_case_id = "CASE-20260726-VERIFY-HF-NOPOLLUTE"

    result = verify_scenario(
        runtime,
        SCENARIO_DIR,
        ScenarioVerifyOptions(
            scenario_id=SCENARIO_ID,
            case_id=verification_case_id,
            keep_case=False,
        ),
    )

    assert result["status"] == "passed"
    assert result["side_effects"]["writes_active_case"] is False
    assert result["cleanup_completed"] is True
    assert config_path.read_bytes() == before_config
    assert _sha256(active_case.case_dir_abs / "case.db") == before_db_sha
    assert active_marker.read_bytes() == before_marker
    assert not runtime.case_dir(verification_case_id).exists()


def test_human_field_verifier_script_outputs_golden_evidence_lines(tmp_path: Path):
    result = subprocess.run(
        [
            sys.executable,
            str(VERIFIER),
            "--scenario-id",
            SCENARIO_ID,
            "--case-id",
            "CASE-20260726-VERIFY-HF-SCRIPT",
            "--home",
            str(tmp_path / "TraceUSB"),
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr + result.stdout
    assert "human_field_verify_status=passed" in result.stdout
    assert "human_field_golden_assertions=12/12" in result.stdout
    assert "human_field_unresolved_attribution_terminal=True" in result.stdout
    assert "human_field_no_confirmed_source_host=True" in result.stdout
    assert "human_field_durable_reopen_can_continue=True" in result.stdout
    assert "human_field_review_final_boundary_passed=True" in result.stdout
    assert "human_field_query_refinement_durable=True" in result.stdout


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
