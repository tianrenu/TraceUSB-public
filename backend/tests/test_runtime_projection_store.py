from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from threading import Barrier
from uuid import uuid4

import pytest

from app.core.paths import RuntimePaths
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    InvestigationRunRecord,
    utc_now,
)
from app.db.session import create_session
from app.domain.investigation_runs import (
    CreateRuntimeRun,
    CreateRun,
    PlannerMode,
    RunStatus,
    RuntimeCallDecision,
    RuntimeToolCallCorrelation,
    SideEffects,
    StepStatus,
    ToolCallStatus,
    ToolCategory,
    ToolOutcome,
    runtime_command_id,
)
from app.services.cases import create_case_workspace, safe_case_dir
from app.services.investigation_store import (
    RunConflict,
    SQLiteRunStore,
    SQLiteRuntimeProjectionStore,
)
from app.services.command_executor import execute_command


CASE_ID = "CASE-20260716-RUNTIME"


@pytest.fixture
def case_runtime(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Runtime projection", "Demo")
    return runtime


def _owner() -> str:
    return str(uuid4())


def _prepare(store: SQLiteRuntimeProjectionStore, *, now=None):
    now = now or utc_now()
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Investigate runtime events")
    )
    owner = _owner()
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        owner,
        owner_observed_pid=4242,
        now=now,
    )
    bound = store.bind_runtime_turn(
        CASE_ID,
        run.run_id,
        owner,
        lease.owner_generation,
        "thread-runtime-1",
        "turn-runtime-1",
        now=now,
    )
    return bound, lease


def _correlation(run_id: str, call_id: str, *, arguments=None, category=ToolCategory.READ):
    return RuntimeToolCallCorrelation(
        case_id=CASE_ID,
        run_id=run_id,
        runtime_thread_id="thread-runtime-1",
        runtime_turn_id="turn-runtime-1",
        runtime_call_id=call_id,
        tool_name=(
            "windows_command_execute"
            if category is ToolCategory.COMMAND
            else "case_status_read"
        ),
        tool_version="1.0.0",
        category=category,
        arguments=arguments or {},
    )


def _completed(summary="done") -> ToolOutcome:
    return ToolOutcome(
        status=ToolCallStatus.COMPLETED,
        summary=summary,
        details={"stdout_preview": {"head": "marker", "tail": ""}},
        evidence_refs=["EV-RUNTIME-1"],
        side_effects=SideEffects(),
    )


def _complete_outcome_unknown(
    store: SQLiteRuntimeProjectionStore,
    run_id: str,
    lease,
    *,
    call_id: str = "call-outcome-unknown-refinement",
):
    correlation = _correlation(run_id, call_id)
    claim = store.ensure_runtime_call(
        correlation,
        lease.owner_instance_id,
        lease.owner_generation,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        claim.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
    )
    outcome = store.complete_runtime_call(
        CASE_ID,
        claim.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
        ToolOutcome(
            status=ToolCallStatus.OUTCOME_UNKNOWN,
            summary="Synthetic Tool outcome remains unresolved.",
            error_code="tool_outcome_unknown",
            side_effects=SideEffects(writes_case_db=True),
        ),
    )
    return correlation, claim, outcome


def _create_directory_alias(alias_path: Path, target_path: Path) -> None:
    if os.name == "nt":
        result = subprocess.run(
            [
                "cmd.exe",
                "/d",
                "/c",
                "mklink",
                "/J",
                str(alias_path),
                str(target_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            return
    try:
        alias_path.symlink_to(target_path, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Directory alias creation is unavailable: {exc}")


def test_runtime_run_binds_one_turn_without_fixed_plan(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)

    aggregate = store.get_run(CASE_ID, run.run_id)

    assert aggregate.run.planner_mode is PlannerMode.CODEX_RUNTIME
    assert aggregate.run.status is RunStatus.RUNNING
    assert aggregate.run.runtime_thread_id == "thread-runtime-1"
    assert aggregate.run.runtime_turn_id == "turn-runtime-1"
    assert aggregate.run.owner_instance_id == lease.owner_instance_id
    assert aggregate.run.owner_generation == 1
    assert aggregate.run.owner_observed_pid == 4242
    assert aggregate.steps == []


def test_runtime_owner_rejects_noncanonical_uppercase_uuid(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Reject noncanonical owner UUID")
    )

    with pytest.raises(ValueError, match="canonical UUID"):
        store.acquire_runtime_owner(
            CASE_ID,
            run.run_id,
            "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA",
            owner_observed_pid=4242,
        )

    unchanged = store.get_run(CASE_ID, run.run_id).run
    assert unchanged.owner_instance_id == ""
    assert unchanged.owner_generation == 0


def test_runtime_call_persists_validated_boundary_and_replays_exact_outcome(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    correlation = _correlation(run.run_id, "call-runtime-1")

    validated = store.ensure_runtime_call(
        correlation,
        lease.owner_instance_id,
        lease.owner_generation,
    )
    before_running = store.get_run(CASE_ID, run.run_id)

    assert validated.decision is RuntimeCallDecision.EXECUTE
    assert before_running.steps[0].status is StepStatus.READY
    assert before_running.tool_calls[0].status is ToolCallStatus.VALIDATED

    running = store.mark_runtime_call_running(
        CASE_ID,
        validated.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
    )
    assert running.decision is RuntimeCallDecision.EXECUTE
    persisted = store.complete_runtime_call(
        CASE_ID,
        validated.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
        _completed(),
    )

    restarted = SQLiteRuntimeProjectionStore(case_runtime)
    replay = restarted.ensure_runtime_call(
        correlation,
        lease.owner_instance_id,
        lease.owner_generation,
    )

    assert replay.decision is RuntimeCallDecision.REPLAY_COMPLETED
    assert replay.outcome == persisted
    assert replay.outcome is not None
    assert replay.outcome.details["stdout_preview"]["head"] == "marker"
    aggregate = restarted.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1


def test_same_runtime_call_id_with_different_input_fails_closed(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    original = _correlation(run.run_id, "call-conflict", arguments={"value": "one"})
    conflict = _correlation(run.run_id, "call-conflict", arguments={"value": "two"})
    store.ensure_runtime_call(original, lease.owner_instance_id, lease.owner_generation)

    with pytest.raises(RunConflict, match="correlation"):
        store.ensure_runtime_call(conflict, lease.owner_instance_id, lease.owner_generation)

    assert len(store.get_run(CASE_ID, run.run_id).steps) == 1


def test_new_runtime_call_is_busy_while_prior_validated_attempt_is_active(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    first = store.ensure_runtime_call(
        _correlation(run.run_id, "call-active-first"),
        lease.owner_instance_id,
        lease.owner_generation,
    )

    second = store.ensure_runtime_call(
        _correlation(run.run_id, "call-active-second"),
        lease.owner_instance_id,
        lease.owner_generation,
    )

    assert second.decision is RuntimeCallDecision.BUSY
    assert second.runtime_call_id == first.runtime_call_id
    assert second.tool_call_id == first.tool_call_id
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].status is ToolCallStatus.VALIDATED


def test_unresolved_runtime_step_blocks_new_call_without_consuming_step(case_runtime):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    run, first_owner = _prepare(store, now=now)
    first = store.ensure_runtime_call(
        _correlation(run.run_id, "call-unresolved-first"),
        first_owner.owner_instance_id,
        first_owner.owner_generation,
        now=now,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        first.tool_call_id,
        first_owner.owner_instance_id,
        first_owner.owner_generation,
        now=now,
    )
    takeover_at = now + timedelta(seconds=2)
    store.recover_expired_runtime_owners(CASE_ID, now=takeover_at)
    second_owner = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        _owner(),
        now=takeover_at,
    )

    blocked = store.ensure_runtime_call(
        _correlation(run.run_id, "call-after-unresolved"),
        second_owner.owner_instance_id,
        second_owner.owner_generation,
        now=takeover_at,
    )

    assert blocked.decision is RuntimeCallDecision.UNRESOLVED
    assert blocked.runtime_call_id == first.runtime_call_id
    assert blocked.outcome is not None
    assert blocked.outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1


def test_latest_outcome_unknown_owner_can_refine_empty_run_failure_once(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    correlation, claim, outcome = _complete_outcome_unknown(
        store, run.run_id, lease
    )
    before = store.get_run(CASE_ID, run.run_id)
    before_calls = [item.model_dump(mode="json") for item in before.tool_calls]
    before_outcome = outcome.model_dump(mode="json")

    refined = store.interrupt_runtime_run(
        CASE_ID,
        run.run_id,
        lease.owner_instance_id,
        lease.owner_generation,
        error_code="runtime_event_stream_failed",
        error_detail="Runtime event stream failed before a durable terminal state.",
    )

    assert refined.status is RunStatus.INTERRUPTED
    assert refined.error_code == "runtime_event_stream_failed"
    assert refined.terminal_artifact_rel_path == ""
    assert refined.terminal_artifact_sha256 == ""
    assert refined.terminal_audit_id == ""
    after = store.get_run(CASE_ID, run.run_id)
    assert [item.model_dump(mode="json") for item in after.tool_calls] == before_calls
    assert after.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    persisted_outcome = store.get_runtime_outcome(CASE_ID, claim.tool_call_id)
    assert persisted_outcome is not None
    assert persisted_outcome.model_dump(mode="json") == before_outcome

    immutable = store.interrupt_runtime_run(
        CASE_ID,
        run.run_id,
        lease.owner_instance_id,
        lease.owner_generation,
        error_code="replacement_must_not_win",
        error_detail="replacement detail must not win",
    )
    assert immutable.error_code == "runtime_event_stream_failed"
    assert immutable.error_detail == refined.error_detail

    recovery = store.acquire_runtime_owner(CASE_ID, run.run_id, _owner())
    replay = store.ensure_runtime_call(
        correlation,
        recovery.owner_instance_id,
        recovery.owner_generation,
    )
    final = store.get_run(CASE_ID, run.run_id)
    assert replay.decision is RuntimeCallDecision.UNRESOLVED
    assert replay.outcome is not None
    assert replay.outcome.model_dump(mode="json") == before_outcome
    assert len(final.tool_calls) == 1
    assert final.run.terminal_artifact_rel_path == ""
    assert final.run.terminal_audit_id == ""


def test_outcome_unknown_failure_refinement_rejects_stale_owner(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    _complete_outcome_unknown(store, run.run_id, lease)
    before = store.get_run(CASE_ID, run.run_id).model_dump(mode="json")

    with pytest.raises(RunConflict, match="latest unresolved owner"):
        store.interrupt_runtime_run(
            CASE_ID,
            run.run_id,
            _owner(),
            lease.owner_generation,
            error_code="runtime_event_stream_failed",
        )
    with pytest.raises(RunConflict, match="owner generation is stale"):
        store.interrupt_runtime_run(
            CASE_ID,
            run.run_id,
            lease.owner_instance_id,
            lease.owner_generation - 1,
            error_code="runtime_event_stream_failed",
        )

    assert store.get_run(CASE_ID, run.run_id).model_dump(mode="json") == before


def test_interrupted_run_without_unknown_child_cannot_refine_failure(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    interrupted = store.interrupt_runtime_run(
        CASE_ID,
        run.run_id,
        lease.owner_instance_id,
        lease.owner_generation,
        error_code="",
    )
    assert interrupted.status is RunStatus.INTERRUPTED
    assert interrupted.error_code == ""

    with pytest.raises(RunConflict, match="requires an unresolved ToolCall"):
        store.interrupt_runtime_run(
            CASE_ID,
            run.run_id,
            lease.owner_instance_id,
            lease.owner_generation,
            error_code="runtime_event_stream_failed",
        )

    unchanged = store.get_run(CASE_ID, run.run_id)
    assert unchanged.run.error_code == ""
    assert unchanged.tool_calls == []


def test_interrupted_run_with_terminal_authority_cannot_refine_failure(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    _correlation_value, claim, _outcome = _complete_outcome_unknown(
        store, run.run_id, lease
    )
    database = case_runtime.case_dir(CASE_ID) / "case.db"
    with create_session(database) as session:
        record = session.get(InvestigationRunRecord, run.run_id)
        assert record is not None
        record.terminal_artifact_rel_path = "cases/synthetic/terminal.json"
        record.terminal_artifact_sha256 = "a" * 64
        record.terminal_audit_id = "AUD-SYNTHETIC-TERMINAL"
        session.add(record)
        session.commit()

    with pytest.raises(RunConflict, match="cannot modify terminal authority"):
        store.interrupt_runtime_run(
            CASE_ID,
            run.run_id,
            lease.owner_instance_id,
            lease.owner_generation,
            error_code="runtime_event_stream_failed",
        )

    with create_session(database) as session:
        unchanged_run = session.get(InvestigationRunRecord, run.run_id)
        unchanged_call = session.get(AgentToolCallRecord, claim.tool_call_id)
        assert unchanged_run is not None
        assert unchanged_call is not None
        assert unchanged_run.error_code == ""
        assert unchanged_run.terminal_audit_id == "AUD-SYNTHETIC-TERMINAL"
        assert unchanged_call.status == ToolCallStatus.OUTCOME_UNKNOWN.value


def test_terminal_run_replays_completed_call_without_new_execution_owner(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    correlation = _correlation(run.run_id, "call-terminal-replay")
    claim = store.ensure_runtime_call(
        correlation, lease.owner_instance_id, lease.owner_generation
    )
    store.mark_runtime_call_running(
        CASE_ID, claim.tool_call_id, lease.owner_instance_id, lease.owner_generation
    )
    store.complete_runtime_call(
        CASE_ID,
        claim.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
        _completed("terminal"),
    )
    artifact_rel = f"cases/{CASE_ID}/ai/agent/AGTURN-{run.run_id}.json"
    artifact_path = case_runtime.abs_from_rel(artifact_rel)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(
        json.dumps({"case_id": CASE_ID, "run_id": run.run_id}, sort_keys=True),
        encoding="utf-8",
    )
    store.finalize_runtime_run(
        CASE_ID,
        run.run_id,
        lease.owner_instance_id,
        lease.owner_generation,
        RunStatus.COMPLETED,
        artifact_rel,
        sha256(artifact_path.read_bytes()).hexdigest(),
    )

    with pytest.raises(RunConflict, match="Terminal runtime Run"):
        store.acquire_runtime_owner(CASE_ID, run.run_id, _owner())
    replay = store.ensure_runtime_call(
        correlation, _owner(), lease.owner_generation + 100
    )

    assert replay.decision is RuntimeCallDecision.REPLAY_COMPLETED
    assert replay.outcome is not None and replay.outcome.summary == "terminal"
    terminal = store.get_run(CASE_ID, run.run_id).run
    assert terminal.owner_instance_id == ""
    assert terminal.owner_generation == lease.owner_generation


def test_durable_step_limit_survives_store_restart(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)

    for index in range(1, 10):
        claim = store.ensure_runtime_call(
            _correlation(run.run_id, f"call-{index}"),
            lease.owner_instance_id,
            lease.owner_generation,
        )
        store.mark_runtime_call_running(
            CASE_ID, claim.tool_call_id, lease.owner_instance_id, lease.owner_generation
        )
        store.complete_runtime_call(
            CASE_ID,
            claim.tool_call_id,
            lease.owner_instance_id,
            lease.owner_generation,
            _completed(f"done-{index}"),
        )

    restarted = SQLiteRuntimeProjectionStore(case_runtime)
    tenth = restarted.ensure_runtime_call(
        _correlation(run.run_id, "call-10"),
        lease.owner_instance_id,
        lease.owner_generation,
    )
    restarted.mark_runtime_call_running(
        CASE_ID, tenth.tool_call_id, lease.owner_instance_id, lease.owner_generation
    )
    restarted.complete_runtime_call(
        CASE_ID,
        tenth.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
        _completed("done-10"),
    )

    eleventh = restarted.ensure_runtime_call(
        _correlation(run.run_id, "call-11"),
        lease.owner_instance_id,
        lease.owner_generation,
    )

    assert tenth.decision is RuntimeCallDecision.EXECUTE
    assert eleventh.decision is RuntimeCallDecision.MAX_STEPS_REACHED
    assert len(restarted.get_run(CASE_ID, run.run_id).steps) == 10


def test_expired_running_call_is_unresolved_and_stale_completion_is_rejected(case_runtime):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    run, first = _prepare(store, now=now)
    correlation = _correlation(
        run.run_id,
        "call-command-unknown",
        arguments={"command_text": "hostname"},
        category=ToolCategory.COMMAND,
    )
    claim = store.ensure_runtime_call(
        correlation, first.owner_instance_id, first.owner_generation, now=now
    )
    store.mark_runtime_call_running(
        CASE_ID,
        claim.tool_call_id,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )

    expired_at = now + timedelta(seconds=2)
    assert store.recover_expired_runtime_owners(CASE_ID, now=expired_at) == [run.run_id]
    second = store.acquire_runtime_owner(
        CASE_ID, run.run_id, _owner(), now=expired_at
    )

    with pytest.raises(RunConflict, match="owner"):
        store.complete_runtime_call(
            CASE_ID,
            claim.tool_call_id,
            first.owner_instance_id,
            first.owner_generation,
            _completed("stale"),
            now=expired_at,
        )

    replay = store.ensure_runtime_call(
        correlation,
        second.owner_instance_id,
        second.owner_generation,
        now=expired_at,
    )
    assert replay.decision is RuntimeCallDecision.UNRESOLVED
    assert replay.outcome is not None
    assert replay.outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert replay.outcome.side_effects.executes_command is True


def test_runtime_owner_heartbeat_renews_without_changing_generation(case_runtime):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=200)
    run, lease = _prepare(store, now=now)

    renewed = store.renew_runtime_owner(
        CASE_ID,
        run.run_id,
        lease.owner_instance_id,
        lease.owner_generation,
        now=now + timedelta(seconds=150),
    )

    assert renewed.owner_generation == lease.owner_generation
    assert renewed.lease_expires_at == now + timedelta(seconds=350)


def test_legacy_create_run_rejects_codex_runtime_mode(case_runtime):
    with pytest.raises(RunConflict, match="dedicated runtime projection"):
        SQLiteRunStore(case_runtime).create_run(
            CreateRun(
                case_id=CASE_ID,
                goal="wrong entrypoint",
                planner_mode=PlannerMode.CODEX_RUNTIME,
                owner_instance_id="legacy-owner",
            )
        )


def test_concurrent_same_runtime_call_creates_one_step_and_attempt(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    correlation = _correlation(run.run_id, "call-concurrent")
    barrier = Barrier(2)

    def ensure_once():
        barrier.wait(timeout=5)
        return store.ensure_runtime_call(
            correlation,
            lease.owner_instance_id,
            lease.owner_generation,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        claims = list(executor.map(lambda _: ensure_once(), range(2)))

    assert {claim.tool_call_id for claim in claims} == {claims[0].tool_call_id}
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1


def test_validated_attempt_is_rebound_after_expired_owner_takeover(case_runtime):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    run, first = _prepare(store, now=now)
    correlation = _correlation(run.run_id, "call-validated-recovery")
    initial = store.ensure_runtime_call(
        correlation,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )

    takeover_at = now + timedelta(seconds=2)
    store.recover_expired_runtime_owners(CASE_ID, now=takeover_at)
    second = store.acquire_runtime_owner(CASE_ID, run.run_id, _owner(), now=takeover_at)
    resumed = store.ensure_runtime_call(
        correlation,
        second.owner_instance_id,
        second.owner_generation,
        now=takeover_at,
    )

    assert resumed.decision is RuntimeCallDecision.EXECUTE
    assert resumed.tool_call_id == initial.tool_call_id
    assert resumed.attempt_no == 1
    assert second.owner_generation == 2


def test_case_wide_owner_generation_is_monotonic_across_runs(case_runtime):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    first_run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="first")
    )
    second_run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="second")
    )
    first = store.acquire_runtime_owner(CASE_ID, first_run.run_id, _owner(), now=now)

    with pytest.raises(RunConflict, match="active runtime owner"):
        store.acquire_runtime_owner(CASE_ID, second_run.run_id, _owner(), now=now)

    takeover = store.acquire_runtime_owner(
        CASE_ID,
        second_run.run_id,
        _owner(),
        now=now + timedelta(seconds=2),
    )
    assert first.owner_generation == 1
    assert takeover.owner_generation == 2


def test_duplicate_completion_is_exact_noop_and_conflict_is_rejected(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    claim = store.ensure_runtime_call(
        _correlation(run.run_id, "call-completion-idempotency"),
        lease.owner_instance_id,
        lease.owner_generation,
    )
    store.mark_runtime_call_running(
        CASE_ID, claim.tool_call_id, lease.owner_instance_id, lease.owner_generation
    )
    first = store.complete_runtime_call(
        CASE_ID,
        claim.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
        _completed("same"),
    )
    duplicate = store.complete_runtime_call(
        CASE_ID,
        claim.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
        _completed("same"),
    )

    assert duplicate == first
    assert store.get_run(CASE_ID, run.run_id).run.completed_step_count == 1
    with pytest.raises(RunConflict, match="conflicts with durable outcome"):
        store.complete_runtime_call(
            CASE_ID,
            claim.tool_call_id,
            lease.owner_instance_id,
            lease.owner_generation,
            _completed("different"),
        )


def test_runtime_outcome_persistence_removes_system_secrets_only(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    claim = store.ensure_runtime_call(
        _correlation(run.run_id, "call-secret-safe"),
        lease.owner_instance_id,
        lease.owner_generation,
    )
    store.mark_runtime_call_running(
        CASE_ID, claim.tool_call_id, lease.owner_instance_id, lease.owner_generation
    )
    outcome = ToolOutcome(
        status=ToolCallStatus.COMPLETED,
        summary="customer password=keep-me",
        details={
            "system": "MiniMax_API_KEY=must-hide TRACEUSB_MCP_CAPABILITY='also-hide'",
            "customer": "token=keep-customer-content",
        },
    )

    persisted = store.complete_runtime_call(
        CASE_ID,
        claim.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
        outcome,
    )
    serialized = persisted.model_dump_json()

    assert "MiniMax_API_KEY" not in serialized
    assert "must-hide" not in serialized
    assert "TRACEUSB_MCP_CAPABILITY" not in serialized
    assert "also-hide" not in serialized
    assert "password=keep-me" in serialized
    assert "token=keep-customer-content" in serialized


def test_explicit_retry_safe_creates_read_attempt_two_and_preserves_unknown_history(
    case_runtime,
):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    run, first = _prepare(store, now=now)
    correlation = _correlation(run.run_id, "call-read-retry")
    initial = store.ensure_runtime_call(
        correlation,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        initial.tool_call_id,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )

    takeover_at = now + timedelta(seconds=2)
    store.recover_expired_runtime_owners(CASE_ID, now=takeover_at)
    second = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        _owner(),
        now=takeover_at,
    )
    retry = store.retry_runtime_read_call(
        CASE_ID,
        initial.tool_call_id,
        second.owner_instance_id,
        second.owner_generation,
        now=takeover_at,
    )

    assert retry.decision is RuntimeCallDecision.EXECUTE
    assert retry.attempt_no == 2
    assert retry.tool_call_id != initial.tool_call_id
    before_completion = store.get_run(CASE_ID, run.run_id)
    assert [call.status for call in before_completion.tool_calls] == [
        ToolCallStatus.OUTCOME_UNKNOWN,
        ToolCallStatus.VALIDATED,
    ]
    assert before_completion.steps[0].status is StepStatus.READY

    store.mark_runtime_call_running(
        CASE_ID,
        retry.tool_call_id,
        second.owner_instance_id,
        second.owner_generation,
        now=takeover_at,
    )
    store.complete_runtime_call(
        CASE_ID,
        retry.tool_call_id,
        second.owner_instance_id,
        second.owner_generation,
        _completed("read retry completed"),
        now=takeover_at,
    )
    replay = store.ensure_runtime_call(
        correlation,
        second.owner_instance_id,
        second.owner_generation,
        now=takeover_at,
    )

    assert replay.decision is RuntimeCallDecision.REPLAY_COMPLETED
    assert replay.attempt_no == 2
    assert store.get_run(CASE_ID, run.run_id).tool_calls[0].status is (
        ToolCallStatus.OUTCOME_UNKNOWN
    )


def test_complete_command_chain_is_reconstructed_without_rerunning_command(
    case_runtime,
    monkeypatch,
):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    run, first = _prepare(store, now=now)
    arguments = {
        "command_text": "Write-Output runtime-recovery-marker",
        "shell_type": "powershell",
        "timeout_seconds": 120,
    }
    correlation = _correlation(
        run.run_id,
        "call-command-reconstruct",
        arguments=arguments,
        category=ToolCategory.COMMAND,
    )
    claim = store.ensure_runtime_call(
        correlation,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        claim.tool_call_id,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    executions = 0

    def fake_run(invocation, **kwargs):
        nonlocal executions
        executions += 1
        return subprocess.CompletedProcess(
            invocation,
            0,
            stdout=b"runtime-recovery-marker\r\n",
            stderr=b"",
        )

    monkeypatch.setattr("app.services.command_executor.subprocess.run", fake_run)
    result = execute_command(
        case_runtime,
        CASE_ID,
        runtime_command_id(claim.tool_call_id),
        arguments["command_text"],
        shell_type=arguments["shell_type"],
        timeout_seconds=arguments["timeout_seconds"],
        generated_by="codex_cli_runtime",
        prompt_context_id=claim.tool_call_id,
    )
    assert executions == 1

    takeover_at = now + timedelta(seconds=2)
    store.recover_expired_runtime_owners(CASE_ID, now=takeover_at)
    second = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        _owner(),
        now=takeover_at,
    )
    reconciled = store.reconcile_runtime_command(
        CASE_ID,
        claim.tool_call_id,
        second.owner_instance_id,
        second.owner_generation,
        now=takeover_at,
    )

    assert executions == 1
    assert reconciled.decision is RuntimeCallDecision.REPLAY_COMPLETED
    assert reconciled.attempt_no == 2
    assert reconciled.outcome is not None
    assert reconciled.outcome.details["command_id"] == result.command_id
    assert reconciled.outcome.details["output_sha256"] == result.output_sha256
    assert reconciled.outcome.details["stdout_preview"]["head"] == (
        "runtime-recovery-marker\r\n"
    )
    artifacts = {ref.kind: ref for ref in reconciled.outcome.artifact_refs}
    assert set(artifacts) == {
        "command_stdout",
        "command_stderr",
        "command_evidence",
    }
    for artifact in artifacts.values():
        assert sha256(
            case_runtime.abs_from_rel(artifact.rel_path).read_bytes()
        ).hexdigest() == artifact.sha256
    assert reconciled.outcome.audit_refs == [result.audit_id]
    assert reconciled.outcome.evidence_refs == [result.evidence_id]
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert [call.status for call in aggregate.tool_calls] == [
        ToolCallStatus.OUTCOME_UNKNOWN,
        ToolCallStatus.COMPLETED,
    ]
    assert aggregate.steps[0].status is StepStatus.COMPLETED
    assert aggregate.run.completed_step_count == 1

    restarted = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    replay = restarted.ensure_runtime_call(
        correlation,
        second.owner_instance_id,
        second.owner_generation,
        now=takeover_at,
    )
    assert replay.tool_call_id == reconciled.tool_call_id
    assert replay.outcome == reconciled.outcome


def test_cross_case_alias_command_chain_is_not_adopted_during_recovery(
    case_runtime,
    monkeypatch,
):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    run, first = _prepare(store, now=now)
    arguments = {
        "command_text": "Write-Output legacy-cross-case-chain",
        "shell_type": "powershell",
        "timeout_seconds": 120,
    }
    correlation = _correlation(
        run.run_id,
        "call-command-cross-case-alias",
        arguments=arguments,
        category=ToolCategory.COMMAND,
    )
    claim = store.ensure_runtime_call(
        correlation,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        claim.tool_call_id,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )

    target_case_id = "CASE-20260716-RUNTIME-TARGET"
    create_case_workspace(case_runtime, target_case_id, "Alias target", "Demo")
    source_command_dir = case_runtime.case_dir(CASE_ID) / "evidence" / "commands"
    target_command_dir = case_runtime.case_dir(target_case_id) / "evidence" / "commands"
    source_command_dir.rmdir()
    _create_directory_alias(source_command_dir, target_command_dir)

    def legacy_managed_path(runtime, case_id, relative_path):
        return (safe_case_dir(runtime, case_id) / Path(relative_path)).resolve()

    with monkeypatch.context() as legacy:
        legacy.setattr(
            "app.services.command_executor.safe_case_managed_path",
            legacy_managed_path,
        )
        legacy.setattr(
            "app.services.command_executor.subprocess.run",
            lambda invocation, **kwargs: subprocess.CompletedProcess(
                invocation,
                0,
                stdout=b"legacy-cross-case-chain\r\n",
                stderr=b"",
            ),
        )
        historical = execute_command(
            case_runtime,
            CASE_ID,
            runtime_command_id(claim.tool_call_id),
            arguments["command_text"],
            shell_type=arguments["shell_type"],
            timeout_seconds=arguments["timeout_seconds"],
            generated_by="codex_cli_runtime",
            prompt_context_id=claim.tool_call_id,
        )

    assert historical.stdout_rel_path.startswith(f"cases/{target_case_id}/")
    target_hashes = {
        path.name: sha256(path.read_bytes()).hexdigest()
        for path in target_command_dir.iterdir()
        if path.is_file()
    }

    takeover_at = now + timedelta(seconds=2)
    store.recover_expired_runtime_owners(CASE_ID, now=takeover_at)
    second = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        _owner(),
        now=takeover_at,
    )
    unresolved = store.reconcile_runtime_command(
        CASE_ID,
        claim.tool_call_id,
        second.owner_instance_id,
        second.owner_generation,
        now=takeover_at,
    )

    assert unresolved.decision is RuntimeCallDecision.UNRESOLVED
    assert unresolved.attempt_no == 1
    assert unresolved.outcome is not None
    assert unresolved.outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert unresolved.outcome.artifact_refs == []
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert {
        path.name: sha256(path.read_bytes()).hexdigest()
        for path in target_command_dir.iterdir()
        if path.is_file()
    } == target_hashes


def test_incomplete_command_chain_stays_unresolved_and_does_not_create_attempt(
    case_runtime,
):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    run, first = _prepare(store, now=now)
    correlation = _correlation(
        run.run_id,
        "call-command-incomplete",
        arguments={"command_text": "hostname"},
        category=ToolCategory.COMMAND,
    )
    claim = store.ensure_runtime_call(
        correlation,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        claim.tool_call_id,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    takeover_at = now + timedelta(seconds=2)
    store.recover_expired_runtime_owners(CASE_ID, now=takeover_at)
    second = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        _owner(),
        now=takeover_at,
    )

    unresolved = store.reconcile_runtime_command(
        CASE_ID,
        claim.tool_call_id,
        second.owner_instance_id,
        second.owner_generation,
        now=takeover_at,
    )

    assert unresolved.decision is RuntimeCallDecision.UNRESOLVED
    assert unresolved.attempt_no == 1
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_tampered_command_bytes_fail_chain_reconstruction_closed(
    case_runtime,
    monkeypatch,
):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    run, first = _prepare(store, now=now)
    arguments = {"command_text": "hostname"}
    correlation = _correlation(
        run.run_id,
        "call-command-tampered",
        arguments=arguments,
        category=ToolCategory.COMMAND,
    )
    claim = store.ensure_runtime_call(
        correlation,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        claim.tool_call_id,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    monkeypatch.setattr(
        "app.services.command_executor.subprocess.run",
        lambda invocation, **kwargs: subprocess.CompletedProcess(
            invocation,
            0,
            stdout=b"original-hostname\r\n",
            stderr=b"",
        ),
    )
    result = execute_command(
        case_runtime,
        CASE_ID,
        runtime_command_id(claim.tool_call_id),
        arguments["command_text"],
        generated_by="codex_cli_runtime",
        prompt_context_id=claim.tool_call_id,
    )
    case_runtime.abs_from_rel(result.stdout_rel_path).write_bytes(b"tampered\r\n")

    takeover_at = now + timedelta(seconds=2)
    store.recover_expired_runtime_owners(CASE_ID, now=takeover_at)
    second = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        _owner(),
        now=takeover_at,
    )
    unresolved = store.reconcile_runtime_command(
        CASE_ID,
        claim.tool_call_id,
        second.owner_instance_id,
        second.owner_generation,
        now=takeover_at,
    )

    assert unresolved.decision is RuntimeCallDecision.UNRESOLVED
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.tool_calls) == 1
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_terminal_finalize_writes_db_audit_and_releases_case_owner(case_runtime):
    store = SQLiteRuntimeProjectionStore(case_runtime)
    run, lease = _prepare(store)
    claim = store.ensure_runtime_call(
        _correlation(run.run_id, "call-before-terminal"),
        lease.owner_instance_id,
        lease.owner_generation,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        claim.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
    )
    store.complete_runtime_call(
        CASE_ID,
        claim.tool_call_id,
        lease.owner_instance_id,
        lease.owner_generation,
        _completed("terminal ready"),
    )
    artifact_rel = f"cases/{CASE_ID}/ai/agent/AGTURN-{run.run_id}.json"
    artifact_path = case_runtime.abs_from_rel(artifact_rel)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(
        json.dumps({"case_id": CASE_ID, "run_id": run.run_id}, sort_keys=True),
        encoding="utf-8",
    )
    artifact_sha = sha256(artifact_path.read_bytes()).hexdigest()

    finalized = store.finalize_runtime_run(
        CASE_ID,
        run.run_id,
        lease.owner_instance_id,
        lease.owner_generation,
        RunStatus.COMPLETED,
        artifact_rel,
        artifact_sha,
    )

    assert finalized.status is RunStatus.COMPLETED
    assert finalized.owner_instance_id == ""
    assert finalized.lease_expires_at is None
    assert finalized.terminal_artifact_rel_path == artifact_rel
    assert finalized.terminal_artifact_sha256 == artifact_sha
    assert finalized.terminal_audit_id.startswith("AUD-AGTURN-")
    with create_session(case_runtime.case_dir(CASE_ID) / "case.db") as session:
        audit = session.get(AuditEventRecord, finalized.terminal_audit_id)
        assert audit is not None
        assert audit.action_type == "agent.runtime.turn.finalized"
        assert audit.target == run.run_id

    repeated = store.finalize_runtime_run(
        CASE_ID,
        run.run_id,
        lease.owner_instance_id,
        lease.owner_generation,
        RunStatus.COMPLETED,
        artifact_rel,
        artifact_sha,
    )
    assert repeated == finalized

    next_run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="next turn")
    )
    next_lease = store.acquire_runtime_owner(CASE_ID, next_run.run_id, _owner())
    assert next_lease.owner_generation == lease.owner_generation + 1


def test_terminal_finalize_atomically_rejects_unresolved_outcome(case_runtime):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    run, first = _prepare(store, now=now)
    claim = store.ensure_runtime_call(
        _correlation(run.run_id, "call-terminal-unknown"),
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        claim.tool_call_id,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    takeover_at = now + timedelta(seconds=2)
    store.recover_expired_runtime_owners(CASE_ID, now=takeover_at)
    second = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        _owner(),
        now=takeover_at,
    )
    artifact_rel = f"cases/{CASE_ID}/ai/agent/AGTURN-{run.run_id}.json"
    artifact_path = case_runtime.abs_from_rel(artifact_rel)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(
        json.dumps({"case_id": CASE_ID, "run_id": run.run_id}, sort_keys=True),
        encoding="utf-8",
    )

    with pytest.raises(RunConflict, match="unresolved ToolCall outcome"):
        store.finalize_runtime_run(
            CASE_ID,
            run.run_id,
            second.owner_instance_id,
            second.owner_generation,
            RunStatus.COMPLETED,
            artifact_rel,
            sha256(artifact_path.read_bytes()).hexdigest(),
            now=takeover_at,
        )

    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.run.status is RunStatus.RUNNING
    assert aggregate.run.terminal_artifact_rel_path == ""
    assert aggregate.run.terminal_audit_id == ""
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_cross_run_takeover_flushes_expired_owner_and_unknown_call_atomically(
    case_runtime,
):
    now = utc_now()
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=1)
    first_run, first = _prepare(store, now=now)
    command = store.ensure_runtime_call(
        _correlation(
            first_run.run_id,
            "call-cross-run-expiry",
            arguments={"command_text": "hostname"},
            category=ToolCategory.COMMAND,
        ),
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    store.mark_runtime_call_running(
        CASE_ID,
        command.tool_call_id,
        first.owner_instance_id,
        first.owner_generation,
        now=now,
    )
    second_run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="cross-run takeover")
    )

    second = store.acquire_runtime_owner(
        CASE_ID,
        second_run.run_id,
        _owner(),
        now=now + timedelta(seconds=2),
    )

    recovered = store.get_run(CASE_ID, first_run.run_id)
    assert recovered.run.status is RunStatus.INTERRUPTED
    assert recovered.run.owner_instance_id == ""
    assert recovered.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert second.owner_generation == first.owner_generation + 1
    assert store.get_run(CASE_ID, second_run.run_id).run.owner_instance_id == (
        second.owner_instance_id
    )


def test_fake_ticker_heartbeat_covers_full_180_second_command_window(case_runtime):
    class FakeTicker:
        def __init__(self, value):
            self.value = value

        def advance(self, seconds):
            self.value += timedelta(seconds=seconds)
            return self.value

    ticker = FakeTicker(utc_now())
    store = SQLiteRuntimeProjectionStore(case_runtime, lease_seconds=75)
    run, lease = _prepare(store, now=ticker.value)

    for _ in range(3):
        renewed = store.renew_runtime_owner(
            CASE_ID,
            run.run_id,
            lease.owner_instance_id,
            lease.owner_generation,
            now=ticker.advance(60),
        )
        assert renewed.owner_generation == lease.owner_generation

    claim = store.ensure_runtime_call(
        _correlation(run.run_id, "call-after-180-second-heartbeat"),
        lease.owner_instance_id,
        lease.owner_generation,
        now=ticker.advance(1),
    )
    assert claim.decision is RuntimeCallDecision.EXECUTE
    assert renewed.lease_expires_at > ticker.value
