from datetime import timedelta
import json
import sqlite3

import pytest
from sqlmodel import Session, select

from app.core.paths import RuntimePaths
from app.db.models import AgentToolCallRecord, EvidenceRecord, InvestigationRunRecord, InvestigationStepRecord, utc_now
from app.db.session import create_sqlite_engine
from app.domain.investigation_runs import (
    ArtifactRef,
    Blocker,
    Claim,
    ClaimClassification,
    CreateRun,
    EvidenceGateStatus,
    PlanDraft,
    PlanStepDraft,
    PlannerMode,
    RunStatus,
    StepStatus,
    ToolCallStatus,
    ToolOutcome,
)
from app.services.cases import create_case_workspace
from app.services.investigation_store import RunConflict, RunDataCorruption, RunNotFound, SQLiteRunStore


CASE_ID = "CASE-20260713-STORE"
OTHER_CASE_ID = "CASE-20260713-OTHER"


@pytest.fixture
def case_runtime(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Store test", "Demo")
    return runtime


def create_run_request(case_id=CASE_ID):
    return CreateRun(
        case_id=case_id,
        goal="Investigate the case",
        planner_mode=PlannerMode.DETERMINISTIC_TEST,
        owner_instance_id="INSTANCE-A",
    )


def plan(tool_names=("case_status_read", "evidence_search")):
    steps = []
    for index, tool_name in enumerate(tool_names):
        steps.append(
            PlanStepDraft(
                client_step_key=f"local-{index + 1}",
                title=f"Step {index + 1}",
                tool_name=tool_name,
                tool_version="1.0.0",
                arguments={"query": "ioc"} if tool_name == "evidence_search" else {},
                depends_on=[] if index == 0 else [f"local-{index}"],
            )
        )
    return PlanDraft(goal_summary="Investigate", steps=steps, stop_reason="")


def prepare_running(store, tool_names=("case_status_read", "evidence_search")):
    run = store.create_run(create_run_request())
    run = store.transition_run(run.case_id, run.run_id, RunStatus.PLANNING)
    steps = store.save_plan(run.run_id, run.case_id, plan(tool_names))
    run = store.transition_run(run.case_id, run.run_id, RunStatus.RUNNING)
    return run, steps


def completed_outcome():
    return ToolOutcome(
        status=ToolCallStatus.COMPLETED,
        summary="Completed",
        evidence_refs=["EV-1", "EV-1"],
    )


def test_store_rebuilds_run_steps_and_calls_from_sqlite(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store)
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.complete_call(run.case_id, call.tool_call_id, completed_outcome())

    rebuilt = store.get_run(run.case_id, run.run_id)

    assert rebuilt.run.run_id == run.run_id
    assert [step.status for step in rebuilt.steps] == [StepStatus.COMPLETED, StepStatus.READY]
    assert rebuilt.tool_calls[0].status is ToolCallStatus.COMPLETED
    assert rebuilt.run.completed_step_count == 1
    assert rebuilt.tool_calls[0].evidence_refs == ["EV-1"]


def test_completed_step_returns_saved_result_without_new_attempt(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store, ("case_status_read",))
    first = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.complete_call(run.case_id, first.tool_call_id, completed_outcome())

    replay = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-B")

    assert replay.tool_call_id == first.tool_call_id
    assert len(store.get_run(run.case_id, run.run_id).tool_calls) == 1


def test_expired_running_call_becomes_outcome_unknown_and_run_interrupted(case_runtime):
    store = SQLiteRunStore(case_runtime, lease_seconds=1)
    run, steps = prepare_running(store, ("case_status_read",))
    store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")

    recovered = store.recover_expired(run.case_id, utc_now() + timedelta(seconds=2))
    aggregate = store.get_run(run.case_id, run.run_id)

    assert recovered == [run.run_id]
    assert aggregate.run.status is RunStatus.INTERRUPTED
    assert aggregate.run.error_code == "lease_expired"
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_explicit_unknown_call_projects_run_error_code(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store, ("case_status_read",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")

    store.mark_call_outcome_unknown(run.case_id, call.tool_call_id, "synthetic_boundary")
    aggregate = store.get_run(run.case_id, run.run_id)

    assert aggregate.run.status is RunStatus.INTERRUPTED
    assert aggregate.run.error_code == "synthetic_boundary"
    assert aggregate.tool_calls[0].error_code == "synthetic_boundary"


def test_unresolved_write_outcome_cannot_resume(case_runtime):
    store = SQLiteRunStore(case_runtime, lease_seconds=1)
    run, steps = prepare_running(store, ("final_report_draft_generate",))
    store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.recover_expired(run.case_id, utc_now() + timedelta(seconds=2))

    with pytest.raises(RunConflict):
        store.transition_run(run.case_id, run.run_id, RunStatus.RUNNING)


def test_read_reconciliation_retry_creates_attempt_two_not_new_step(case_runtime):
    store = SQLiteRunStore(case_runtime, lease_seconds=1)
    run, steps = prepare_running(store, ("case_status_read",))
    first = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.recover_expired(run.case_id, utc_now() + timedelta(seconds=2))

    reconciled = store.reconcile_call(run.case_id, first.tool_call_id, "retry_safe")
    retry = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-B")

    assert reconciled.steps[0].status is StepStatus.READY
    assert retry.attempt_no == 2
    assert retry.step_id == steps[0].step_id
    assert len(store.get_run(run.case_id, run.run_id).steps) == 1


def test_reconciliation_completed_updates_count_and_returns_run_to_running(case_runtime):
    store = SQLiteRunStore(case_runtime, lease_seconds=1)
    run, steps = prepare_running(store, ("case_status_read", "evidence_search"))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.recover_expired(run.case_id, utc_now() + timedelta(seconds=2))

    aggregate = store.reconcile_call(run.case_id, call.tool_call_id, "completed")

    assert aggregate.run.status is RunStatus.RUNNING
    assert aggregate.run.completed_step_count == 1
    assert [step.status for step in aggregate.steps] == [StepStatus.COMPLETED, StepStatus.READY]
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_reconciliation_failed_stops_run_and_unresolved_is_noop(case_runtime):
    store = SQLiteRunStore(case_runtime, lease_seconds=1)
    run, steps = prepare_running(store, ("case_status_read",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.recover_expired(run.case_id, utc_now() + timedelta(seconds=2))

    unresolved = store.reconcile_call(run.case_id, call.tool_call_id, "unresolved")
    assert unresolved.run.status is RunStatus.INTERRUPTED
    assert unresolved.steps[0].status is StepStatus.OUTCOME_UNKNOWN

    failed = store.reconcile_call(run.case_id, call.tool_call_id, "failed")
    assert failed.run.status is RunStatus.FAILED
    assert failed.steps[0].status is StepStatus.FAILED


def test_write_reconciliation_never_allows_retry_safe(case_runtime):
    store = SQLiteRunStore(case_runtime, lease_seconds=1)
    run, steps = prepare_running(store, ("investigation_review_generate",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.recover_expired(run.case_id, utc_now() + timedelta(seconds=2))

    with pytest.raises(RunConflict):
        store.reconcile_call(run.case_id, call.tool_call_id, "retry_safe")


def test_blocked_resume_requires_current_case_evidence_and_is_atomic(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store, ("evidence_search",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.block_call(
        run.case_id,
        call.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.BLOCKED,
            summary="Need evidence",
            blockers=[Blocker(code="evidence_required", reason="Need source log", required_evidence=["firewall_log"])],
        ),
    )

    with pytest.raises(RunConflict):
        store.resume_blocked_step(run.case_id, run.run_id, steps[0].step_id, [])
    with pytest.raises(RunConflict):
        store.resume_blocked_step(run.case_id, run.run_id, steps[0].step_id, ["EV-MISSING"])

    add_evidence(case_runtime, run.case_id, "EV-RESUME")
    aggregate = store.resume_blocked_step(run.case_id, run.run_id, steps[0].step_id, ["EV-RESUME", "EV-RESUME"])

    assert aggregate.run.status is RunStatus.RUNNING
    assert aggregate.steps[0].status is StepStatus.READY
    assert len(aggregate.tool_calls) == 1


def test_active_lease_rejects_different_owner(case_runtime):
    store = SQLiteRunStore(case_runtime, lease_seconds=60)
    run, steps = prepare_running(store, ("case_status_read",))
    store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")

    with pytest.raises(RunConflict):
        store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-B")


def test_case_ownership_is_applied_to_run_and_call_queries(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store, ("case_status_read",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    create_case_workspace(case_runtime, OTHER_CASE_ID, "Other", "Demo")

    with pytest.raises(RunNotFound):
        store.get_run(OTHER_CASE_ID, run.run_id)
    with pytest.raises(RunNotFound):
        store.complete_call(OTHER_CASE_ID, call.tool_call_id, completed_outcome())


def test_duplicate_plan_save_and_more_than_run_limit_are_rejected(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run = store.create_run(create_run_request())
    store.transition_run(run.case_id, run.run_id, RunStatus.PLANNING)
    ten = plan(tuple("case_status_read" for _ in range(10)))
    steps = store.save_plan(run.run_id, run.case_id, ten)
    assert len(steps) == 10

    with pytest.raises(RunConflict):
        store.save_plan(run.run_id, run.case_id, ten)


def test_error_fields_are_bounded_and_secret_key_name_is_removed(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store, ("case_status_read",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.fail_call(
        run.case_id,
        call.tool_call_id,
        "tool_failed",
        "MiniMax_API_KEY=" + ("x" * 5000),
    )

    aggregate = store.get_run(run.case_id, run.run_id)
    assert len(aggregate.tool_calls[0].error_detail) <= 2000
    assert "MiniMax_API_KEY" not in aggregate.tool_calls[0].error_detail
    assert aggregate.steps[0].status is StepStatus.FAILED
    assert aggregate.run.status is RunStatus.FAILED


def test_aggregate_preconditions_reject_invalid_run_child_combinations_and_roll_back(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run = store.create_run(create_run_request())
    with pytest.raises(RunConflict):
        store.save_plan(run.run_id, run.case_id, plan(("case_status_read",)))
    assert store.get_run(run.case_id, run.run_id).steps == []

    store.transition_run(run.case_id, run.run_id, RunStatus.PLANNING)
    with pytest.raises(RunConflict):
        store.transition_run(run.case_id, run.run_id, RunStatus.RUNNING)
    steps = store.save_plan(run.run_id, run.case_id, plan(("case_status_read",)))
    store.transition_run(run.case_id, run.run_id, RunStatus.RUNNING)
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")

    for target in (RunStatus.INTERRUPTED, RunStatus.CANCELLED, RunStatus.MAX_STEPS_REACHED):
        with pytest.raises(RunConflict):
            store.transition_run(run.case_id, run.run_id, target)
    with pytest.raises(RunConflict):
        store.transition_run(run.case_id, run.run_id, RunStatus.COMPLETED)
    unchanged = store.get_run(run.case_id, run.run_id)
    assert unchanged.run.status is RunStatus.RUNNING
    assert unchanged.steps[0].status is StepStatus.RUNNING
    assert unchanged.tool_calls[0].status is ToolCallStatus.RUNNING

    store.complete_call(run.case_id, call.tool_call_id, completed_outcome())
    completed = store.transition_run(run.case_id, run.run_id, RunStatus.COMPLETED)
    assert completed.status is RunStatus.COMPLETED


@pytest.mark.parametrize("target", [RunStatus.WAITING_INPUT, RunStatus.INTERRUPTED])
def test_generic_transition_cannot_bypass_atomic_child_path(case_runtime, target):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store, ("case_status_read",))

    with pytest.raises(RunConflict):
        store.transition_run(run.case_id, run.run_id, target)

    unchanged = store.get_run(run.case_id, run.run_id)
    assert unchanged.run.status is RunStatus.RUNNING
    assert unchanged.steps[0].status is StepStatus.READY
    assert unchanged.tool_calls == []


def test_call_mutations_require_running_run_and_terminal_paths_clear_lease(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store, ("case_status_read",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.fail_call(run.case_id, call.tool_call_id, "failed", "detail")
    failed = store.get_run(run.case_id, run.run_id)
    assert failed.run.owner_instance_id == ""
    assert failed.run.lease_expires_at is None

    second_run, second_steps = prepare_running(store, ("evidence_search",))
    second_call = store.claim_step(second_run.case_id, second_run.run_id, second_steps[0].step_id, "INSTANCE-A")
    store.block_call(
        second_run.case_id,
        second_call.tool_call_id,
        ToolOutcome(status=ToolCallStatus.BLOCKED, summary="blocked"),
    )
    blocked = store.get_run(second_run.case_id, second_run.run_id)
    assert blocked.run.owner_instance_id == ""
    assert blocked.run.lease_expires_at is None


def test_reconciliation_clears_stale_errors_and_failed_sets_bounded_error(case_runtime):
    store = SQLiteRunStore(case_runtime, lease_seconds=1)
    run, steps = prepare_running(store, ("case_status_read",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    store.recover_expired(run.case_id, utc_now() + timedelta(seconds=2))
    retried = store.reconcile_call(run.case_id, call.tool_call_id, "retry_safe")
    assert retried.steps[0].error_code == ""
    assert retried.steps[0].error_detail == ""

    other_run, other_steps = prepare_running(store, ("case_status_read",))
    other_call = store.claim_step(other_run.case_id, other_run.run_id, other_steps[0].step_id, "INSTANCE-A")
    store.recover_expired(other_run.case_id, utc_now() + timedelta(seconds=2))
    failed = store.reconcile_call(other_run.case_id, other_call.tool_call_id, "failed")
    assert failed.steps[0].error_code == "reconciliation_failed"
    assert 0 < len(failed.steps[0].error_detail) <= 2000


@pytest.mark.parametrize(
    "gate_status",
    [EvidenceGateStatus.PASSED, EvidenceGateStatus.DOWNGRADED, EvidenceGateStatus.REJECTED],
)
def test_evidence_gate_status_roundtrips_on_completed_call(case_runtime, gate_status):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store, ("case_status_read",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")

    store.complete_call(
        run.case_id,
        call.tool_call_id,
        completed_outcome(),
        evidence_gate_status=gate_status,
    )

    rebuilt = store.get_run(run.case_id, run.run_id)
    assert rebuilt.tool_calls[0].evidence_gate_status is gate_status


def test_evidence_gate_status_roundtrips_on_blocked_call(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run, steps = prepare_running(store, ("evidence_search",))
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")

    store.block_call(
        run.case_id,
        call.tool_call_id,
        ToolOutcome(status=ToolCallStatus.BLOCKED, summary="Need Evidence"),
        evidence_gate_status=EvidenceGateStatus.REJECTED,
    )

    rebuilt = store.get_run(run.case_id, run.run_id)
    assert rebuilt.tool_calls[0].evidence_gate_status is EvidenceGateStatus.REJECTED


def test_authoritative_persistence_sanitizes_configured_key_and_assignments(case_runtime, monkeypatch):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    secret = "configured-store-secret"
    case_runtime.config_dir.mkdir(parents=True, exist_ok=True)
    (case_runtime.config_dir / "local.env").write_text(f"MiniMax_API_KEY={secret}\n", encoding="utf-8")
    store = SQLiteRunStore(case_runtime)
    run = store.create_run(
        CreateRun(
            case_id=CASE_ID,
            goal=(
                f"MiniMax_API_KEY={secret}; preserve forensic-token-observation "
                "token=malware-session password=hunter2"
            ),
            planner_mode=PlannerMode.DETERMINISTIC_TEST,
            fallback_reason=f"password={secret}",
            bootstrap_refs={
                "api_key": secret,
                "ordinary": "forensic-token-observation",
                "ordinary_credentials": {
                    "token": "malware-session",
                    "password": "hunter2",
                },
            },
            owner_instance_id=secret,
        )
    )
    store.transition_run(run.case_id, run.run_id, RunStatus.PLANNING)
    draft = PlanDraft(
        goal_summary="goal",
        steps=[
            PlanStepDraft(
                client_step_key="local-1",
                title=f"token={secret}",
                tool_name="case_status_read",
                tool_version="1.0.0",
                arguments={"password": secret, "ordinary": "forensic-token-observation"},
            )
        ],
        stop_reason="",
    )
    steps = store.save_plan(run.run_id, run.case_id, draft)
    store.transition_run(run.case_id, run.run_id, RunStatus.RUNNING)
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, secret)
    store.complete_call(
        run.case_id,
        call.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary=f"api_key={secret}",
            claims=[
                Claim(
                    claim_id="CL-1",
                    text=f"password: {secret}",
                    classification=ClaimClassification.ADVISORY,
                    source_tool_call_id=call.tool_call_id,
                )
            ],
            blockers=[Blocker(code="credential", reason=f"token={secret}")],
            evidence_refs=[secret],
            artifact_refs=[
                ArtifactRef(
                    kind="analysis",
                    rel_path=f"derived/{secret}.json",
                    sha256="a" * 64,
                )
            ],
            audit_refs=[secret],
            error_code="",
            error_detail=f"MiniMax_API_KEY={secret}",
        ),
    )

    rebuilt_text = json.dumps(store.get_run(run.case_id, run.run_id).model_dump(mode="json"), ensure_ascii=False)
    db_bytes = (case_runtime.case_dir(run.case_id) / "case.db").read_bytes()
    assert "MiniMax_API_KEY" not in rebuilt_text
    assert secret not in rebuilt_text
    assert "forensic-token-observation" in rebuilt_text
    assert "token=malware-session" in rebuilt_text
    assert "password=hunter2" in rebuilt_text
    assert '"token": "malware-session"' in rebuilt_text
    assert '"password": "hunter2"' in rebuilt_text
    assert b"MiniMax_API_KEY" not in db_bytes
    assert secret.encode() not in db_bytes


def test_authoritative_persistence_redacts_unconfigured_credential_dict_value(case_runtime, monkeypatch):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    unconfigured_value = "unconfigured-credential-value"
    store = SQLiteRunStore(case_runtime)

    run = store.create_run(
        CreateRun(
            case_id=CASE_ID,
            goal="Preserve forensic-token-observation",
            planner_mode=PlannerMode.DETERMINISTIC_TEST,
            bootstrap_refs={"MiniMax_API_KEY": unconfigured_value},
        )
    )

    rebuilt_text = json.dumps(store.get_run(run.case_id, run.run_id).model_dump(mode="json"))
    db_bytes = (case_runtime.case_dir(run.case_id) / "case.db").read_bytes()
    assert "forensic-token-observation" in rebuilt_text
    assert "MiniMax_API_KEY" not in rebuilt_text
    assert unconfigured_value not in rebuilt_text
    assert b"MiniMax_API_KEY" not in db_bytes
    assert unconfigured_value.encode() not in db_bytes


def test_corrupt_persisted_json_raises_sanitized_typed_error(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run, _ = prepare_running(store, ("case_status_read",))
    db_path = case_runtime.case_dir(run.case_id) / "case.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE investigation_steps SET arguments_json = ? WHERE run_id = ?",
            ("MiniMax_API_KEY=raw-corrupt-detail", run.run_id),
        )

    with pytest.raises(RunDataCorruption) as exc_info:
        store.get_run(run.case_id, run.run_id)
    assert exc_info.value.code == "run_data_corruption"
    assert "MiniMax_API_KEY" not in str(exc_info.value)
    assert "raw-corrupt-detail" not in str(exc_info.value)


def test_store_begin_immediate_busy_maps_to_typed_case_database_busy(case_runtime, monkeypatch):
    import app.services.investigation_store as store_module
    from app.db.migrations.runner import CaseDatabaseBusy

    store = SQLiteRunStore(case_runtime)
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    blocker = sqlite3.connect(db_path, timeout=0)
    blocker.execute("BEGIN IMMEDIATE")
    monkeypatch.setattr(store_module, "ensure_case_schema", lambda *_args, **_kwargs: None)
    try:
        with pytest.raises(CaseDatabaseBusy):
            store.create_run(create_run_request())
    finally:
        blocker.rollback()
        blocker.close()


def test_tool_identity_is_version_sealed_and_category_persists(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run = store.create_run(create_run_request())
    store.transition_run(run.case_id, run.run_id, RunStatus.PLANNING)
    bad = PlanDraft(
        goal_summary="bad version",
        steps=[
            PlanStepDraft(
                client_step_key="local-1",
                title="bad",
                tool_name="case_status_read",
                tool_version="9.9.9",
                arguments={},
            )
        ],
        stop_reason="",
    )
    with pytest.raises(RunConflict):
        store.save_plan(run.run_id, run.case_id, bad)
    assert store.get_run(run.case_id, run.run_id).steps == []

    steps = store.save_plan(run.run_id, run.case_id, plan(("investigation_review_generate",)))
    store.transition_run(run.case_id, run.run_id, RunStatus.RUNNING)
    call = store.claim_step(run.case_id, run.run_id, steps[0].step_id, "INSTANCE-A")
    assert call.tool_version == "1.0.0"
    assert call.category.value == "write_artifact"


def add_evidence(runtime, case_id, evidence_id):
    db_path = runtime.case_dir(case_id) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        session.add(
            EvidenceRecord(
                evidence_id=evidence_id,
                case_id=case_id,
                source_type="firewall_log",
                original_filename="firewall.log",
                stored_abs_path=str(runtime.case_dir(case_id) / "evidence" / "raw" / "firewall.log"),
                stored_rel_path=f"cases/{case_id}/evidence/raw/firewall.log",
                sha256="a" * 64,
                size=1,
            )
        )
        session.commit()
