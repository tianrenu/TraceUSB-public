import json
import os
import subprocess
import threading
from uuid import uuid4

import pytest
from sqlmodel import select

import app.services.runtime_event_projector as projector_service
from app.application.agent_runtime import (
    AgentMessageCompleted,
    McpToolCallCompleted,
    McpToolCallStarted,
    ProcessExited,
    ProtocolError,
    TurnCompleted,
    TurnStarted,
)
from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord
from app.db.session import create_session
from app.domain.investigation_runs import (
    CreateRuntimeRun,
    MAX_ERROR_CHARS,
    RunStatus,
    RuntimeCallDecision,
    SideEffects,
    StepStatus,
    ToolCallStatus,
    ToolOutcome,
)
from app.services.cases import create_case_workspace
from app.services.investigation_store import RunConflict, SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_event_projector import (
    RuntimeCorrelationInvalid,
    RuntimeEventProjector,
    RuntimePendingCheckpointConflict,
    RuntimeProjectionError,
    RuntimeTerminalArtifactConflict,
    parse_traceusb_mcp_call,
)


CASE_ID = "CASE-20260716-PROJECTOR"
THREAD_ID = "thread-projector"
TURN_ID = "turn-projector"


@pytest.fixture
def projector_setup(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Runtime projector", "Demo")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Project runtime events")
    )
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    projector = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Investigate this Case",
    )
    return runtime, store, run, lease, projector


def _mcp_params(
    *,
    call_id="call-projector",
    tool_name="case_status_read",
    arguments=None,
):
    return {
        "name": tool_name,
        "arguments": arguments or {},
        "_meta": {
            "threadId": THREAD_ID,
            "x-codex-turn-metadata": {
                "thread_id": THREAD_ID,
                "turn_id": TURN_ID,
                "model": "traceusb-runtime-probe",
            },
            "traceusb/runtimeCallId": call_id,
        },
    }


def _started(
    *,
    call_id="call-projector",
    tool_name="case_status_read",
    arguments=None,
):
    return McpToolCallStarted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        runtime_call_id=call_id,
        server="traceusb",
        tool=tool_name,
        arguments=arguments or {},
        started_at_ms=1,
    )


def _terminal_artifact_path(runtime, run_id):
    return (
        runtime.cases_root
        / CASE_ID
        / "ai"
        / "agent"
        / f"AGTURN-{run_id}.json"
    )


def _pending_checkpoint_path(runtime, run_id):
    return (
        runtime.cases_root
        / CASE_ID
        / "ai"
        / "runtime"
        / "pending"
        / f"AGTURN-{run_id}.json"
    )


def _tree_bytes(path):
    return {
        item.relative_to(path).as_posix(): item.read_bytes()
        for item in path.rglob("*")
        if item.is_file()
    }


def _create_directory_alias(alias_path, target_path):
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


def test_projector_concurrent_secret_merges_retain_every_local_snapshot(
    projector_setup,
    monkeypatch,
):
    _runtime, store, _run, _lease, projector = projector_setup
    values = tuple(f"projector-concurrent-secret-{index}" for index in range(8))
    start = threading.Barrier(len(values))
    captured: list[tuple[str, ...]] = []
    captured_lock = threading.Lock()
    real_remember = store.remember_secret_values

    def synchronized_configured_values(_config_dir):
        start.wait(timeout=5)
        return ()

    def capture_snapshot(secret_values):
        with captured_lock:
            captured.append(secret_values)
        real_remember(secret_values)

    monkeypatch.setattr(
        projector_service,
        "get_minimax_api_key_values",
        synchronized_configured_values,
    )
    monkeypatch.setattr(store, "remember_secret_values", capture_snapshot)
    errors: list[BaseException] = []

    def remember(value):
        try:
            projector.remember_secret_values((value,))
        except BaseException as exc:  # noqa: BLE001 - retain thread diagnostics
            errors.append(exc)

    threads = [threading.Thread(target=remember, args=(value,)) for value in values]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert not any(thread.is_alive() for thread in threads)
    assert errors == []
    assert set(values).issubset(projector._secret_values_snapshot())
    with store._secret_values_lock:
        assert set(values).issubset(store._secret_values)
    assert len(captured) == len(values)
    assert all(type(snapshot) is tuple for snapshot in captured)
    assert any(set(values).issubset(snapshot) for snapshot in captured)


@pytest.mark.parametrize(
    ("entry_name", "store_method"),
    [
        ("settle", "get_runtime_outcome"),
        ("reconcile", "reconcile_runtime_command"),
        ("interrupt", "interrupt_runtime_run"),
        ("bind", "bind_runtime_turn"),
        ("ensure", "observe_runtime_call"),
        ("observe", "observe_runtime_call"),
    ],
)
def test_projector_public_store_entries_reject_runtime_home_rebinding_before_access(
    projector_setup,
    tmp_path,
    monkeypatch,
    entry_name,
    store_method,
):
    runtime_a, store, _run, _lease, projector = projector_setup
    runtime_b = RuntimePaths.from_home(tmp_path / "TraceUSB-B")
    create_case_workspace(runtime_b, CASE_ID, "Wrong runtime Home", "Demo")
    before_a = _tree_bytes(runtime_a.traceusb_home)
    before_b = _tree_bytes(runtime_b.traceusb_home)
    store_calls = 0

    def forbidden_store_access(*_args, **_kwargs):
        nonlocal store_calls
        store_calls += 1
        raise AssertionError("authority guard must reject before Store access")

    monkeypatch.setattr(store, store_method, forbidden_store_access)
    store.runtime = runtime_b

    with pytest.raises(RuntimeProjectionError, match="TRACEUSB_HOME"):
        if entry_name == "settle":
            projector.settle_runtime_call_after_failure(
                "AGTC-RUNTIME-WRONG-HOME-01",
                side_effects=SideEffects(),
            )
        elif entry_name == "reconcile":
            projector.reconcile_runtime_command("AGTC-RUNTIME-WRONG-HOME-01")
        elif entry_name == "interrupt":
            projector.interrupt_runtime_run(
                error_code="wrong_home_probe",
                error_detail="must fail before Store access",
            )
        elif entry_name == "bind":
            projector.bind_runtime_turn(THREAD_ID, TURN_ID)
        elif entry_name == "ensure":
            projector.ensure_runtime_call(
                runtime_thread_id=THREAD_ID,
                runtime_turn_id=TURN_ID,
                runtime_call_id="call-wrong-home-ensure",
                tool_name="case_status_read",
                arguments={},
            )
        else:
            projector.observe_runtime_call(
                runtime_thread_id=THREAD_ID,
                runtime_turn_id=TURN_ID,
                runtime_call_id="call-wrong-home-observe",
                tool_name="case_status_read",
                arguments={},
            )

    assert store_calls == 0
    assert _tree_bytes(runtime_a.traceusb_home) == before_a
    assert _tree_bytes(runtime_b.traceusb_home) == before_b


def test_pending_checkpoint_rejects_descendant_alias_to_another_case(
    projector_setup,
):
    runtime, _store, run, _lease, projector = projector_setup
    target = create_case_workspace(
        runtime,
        "CASE-20260716-PROJECTOR-TARGET",
        "Projector alias target",
        "Demo",
    )
    source_ai_dir = runtime.case_dir(CASE_ID) / "ai"
    source_ai_dir.mkdir(parents=True, exist_ok=True)
    target_runtime_dir = target.case_dir_abs / "ai" / "runtime"
    target_runtime_dir.mkdir(parents=True, exist_ok=True)
    _create_directory_alias(source_ai_dir / "runtime", target_runtime_dir)

    with pytest.raises(ValueError, match="alias"):
        projector.project(
            AgentMessageCompleted(
                thread_id=THREAD_ID,
                turn_id=TURN_ID,
                item_id="message-alias-rejected",
                text="must stay in the source Case",
                completed_at_ms=1,
            )
        )

    assert not list(target_runtime_dir.rglob(f"AGTURN-{run.run_id}.json"))


def test_terminal_artifact_rejects_descendant_alias_to_another_case(
    projector_setup,
):
    runtime, _store, run, _lease, projector = projector_setup
    target = create_case_workspace(
        runtime,
        "CASE-20260716-PROJECTOR-TARGET",
        "Projector alias target",
        "Demo",
    )
    source_ai_dir = runtime.case_dir(CASE_ID) / "ai"
    source_ai_dir.mkdir(parents=True, exist_ok=True)
    target_agent_dir = target.case_dir_abs / "ai" / "agent"
    target_agent_dir.mkdir(parents=True, exist_ok=True)
    _create_directory_alias(source_ai_dir / "agent", target_agent_dir)

    with pytest.raises(ValueError, match="alias"):
        projector.project(
            TurnCompleted(
                thread_id=THREAD_ID,
                turn_id=TURN_ID,
                status="completed",
                error="",
            )
        )

    assert not list(target_agent_dir.glob(f"AGTURN-{run.run_id}.json"))


def test_projector_automatically_redacts_configured_system_key_from_terminal_artifacts(
    tmp_path,
    monkeypatch,
):
    secret = "projector-system-secret-value"
    rotated_secret = "projector-rotated-system-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case_id = "CASE-20260716-PROJECTOR-SECRET"
    create_case_workspace(runtime, case_id, "Runtime projector secret", "Demo")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=case_id, goal=f"Investigate {secret}")
    )
    lease = store.acquire_runtime_owner(
        case_id,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    projector = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message=(
            f"Investigate credential {secret} and future credential {rotated_secret}"
        ),
    )
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-before-secret-rotation",
            text=f"future credential before rotation={rotated_secret}",
            completed_at_ms=1,
        )
    )
    pending_path = (
        runtime.case_dir(case_id)
        / "ai"
        / "runtime"
        / "pending"
        / f"AGTURN-{run.run_id}.json"
    )
    assert rotated_secret in pending_path.read_text(encoding="utf-8")

    monkeypatch.setenv("MiniMax_API_KEY", rotated_secret)
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-secret-default",
            text=(
                f"MiniMax_API_KEY={secret} active_key={rotated_secret} "
                "customer_password=keep-this"
            ),
            completed_at_ms=2,
        )
    )
    pending_text = pending_path.read_text(encoding="utf-8")
    assert secret not in pending_text
    assert rotated_secret not in pending_text
    assert "MiniMax_API_KEY" not in pending_text

    finalized = projector.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="failed",
            error=f"provider failure exposed {rotated_secret}",
        )
    )

    assert finalized is not None
    artifact_path = (
        runtime.case_dir(case_id)
        / "ai"
        / "agent"
        / f"AGTURN-{run.run_id}.json"
    )
    artifact_text = artifact_path.read_text(encoding="utf-8")
    assert secret not in artifact_text
    assert rotated_secret not in artifact_text
    assert "MiniMax_API_KEY" not in artifact_text
    assert "customer_password=keep-this" in artifact_text
    assert store.get_run(case_id, run.run_id).run.error_detail == (
        "provider failure exposed [secret]"
    )


def _terminal_audit_events(runtime, audit_id):
    return [
        payload
        for line in (runtime.cases_root / CASE_ID / "audit.log")
        .read_text(encoding="utf-8")
        .splitlines()
        if (payload := json.loads(line)).get("audit_id") == audit_id
    ]


def _complete_read_call(projector, call_id):
    claim = projector.ensure_mcp_request(_mcp_params(call_id=call_id))
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary=f"completed {call_id}",
            details={"call": call_id},
            side_effects=SideEffects(),
        ),
    )
    return claim


def test_reconciled_latest_attempt_can_finalize_without_erasing_unknown_history(
    projector_setup,
):
    runtime, store, run, _lease, projector = projector_setup
    claim = projector.ensure_mcp_request(
        _mcp_params(call_id="call-reconciled-terminal")
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.OUTCOME_UNKNOWN,
            summary="Read outcome is unknown.",
            error_code="read_outcome_unknown",
            side_effects=SideEffects(),
        ),
    )
    unknown = store.get_run(CASE_ID, run.run_id)
    assert unknown.run.status is RunStatus.INTERRUPTED
    assert unknown.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert [call.status for call in unknown.tool_calls] == [
        ToolCallStatus.OUTCOME_UNKNOWN
    ]

    replacement_lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4343,
    )
    replacement = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=replacement_lease.owner_instance_id,
        owner_generation=replacement_lease.owner_generation,
        user_message="Investigate this Case",
    )
    reconciled = store.reconcile_runtime_call_completed(
        CASE_ID,
        claim.tool_call_id,
        replacement_lease.owner_instance_id,
        replacement_lease.owner_generation,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Read outcome was reconstructed.",
            details={"reconciled": True},
            side_effects=SideEffects(),
        ),
    )
    assert reconciled.decision is RuntimeCallDecision.REPLAY_COMPLETED

    terminal = TurnCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        status="completed",
        error="",
    )
    finalized = replacement.project(terminal)

    assert finalized is not None
    assert finalized.status is RunStatus.COMPLETED
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.steps[0].status is StepStatus.COMPLETED
    assert [call.attempt_no for call in aggregate.tool_calls] == [1, 2]
    assert [call.status for call in aggregate.tool_calls] == [
        ToolCallStatus.OUTCOME_UNKNOWN,
        ToolCallStatus.COMPLETED,
    ]
    artifact = _terminal_artifact_path(runtime, run.run_id)
    assert list(artifact.parent.glob(f"AGTURN-{run.run_id}.json")) == [artifact]
    artifact_payload = json.loads(artifact.read_text(encoding="utf-8"))
    assert [call["status"] for call in artifact_payload["tool_calls"]] == [
        ToolCallStatus.OUTCOME_UNKNOWN.value,
        ToolCallStatus.COMPLETED.value,
    ]
    with create_session(runtime.cases_root / CASE_ID / "case.db") as session:
        terminal_audits = list(
            session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.case_id == CASE_ID,
                    AuditEventRecord.action_type == "agent.runtime.turn.finalized",
                    AuditEventRecord.target == run.run_id,
                )
            ).all()
        )
    assert [audit.audit_id for audit in terminal_audits] == [
        aggregate.run.terminal_audit_id
    ]
    assert len(_terminal_audit_events(runtime, aggregate.run.terminal_audit_id)) == 1

    replayed = replacement.project(terminal)

    assert replayed is not None
    assert replayed.terminal_audit_id == aggregate.run.terminal_audit_id
    assert list(artifact.parent.glob(f"AGTURN-{run.run_id}.json")) == [artifact]
    assert len(_terminal_audit_events(runtime, aggregate.run.terminal_audit_id)) == 1


@pytest.mark.parametrize("first_transport", ["http", "stdio"])
def test_http_and_stdio_arrival_order_converges_by_runtime_call_id(
    projector_setup,
    first_transport,
):
    _runtime, store, run, _lease, projector = projector_setup

    if first_transport == "http":
        first = projector.ensure_mcp_request(_mcp_params())
        second = projector.project(_started())
    else:
        first = projector.project(_started())
        second = projector.ensure_mcp_request(_mcp_params())

    assert first is not None and second is not None
    assert first.decision is RuntimeCallDecision.EXECUTE
    assert second.decision is RuntimeCallDecision.EXECUTE
    assert first.tool_call_id == second.tool_call_id
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert len(aggregate.steps) == 1
    assert len(aggregate.tool_calls) == 1
    assert aggregate.steps[0].runtime_call_id == "call-projector"


def test_same_runtime_call_id_with_conflicting_transport_input_fails_closed(
    projector_setup,
):
    _runtime, store, run, _lease, projector = projector_setup
    projector.ensure_mcp_request(
        _mcp_params(
            tool_name="windows_command_execute",
            arguments={"command_text": "Write-Output http"},
        )
    )

    with pytest.raises(RunConflict, match="correlation"):
        projector.project(
            _started(
                tool_name="windows_command_execute",
                arguments={"command_text": "Write-Output stdio"},
            )
        )

    assert len(store.get_run(CASE_ID, run.run_id).steps) == 1


def test_mcp_metadata_requires_exact_thread_turn_and_runtime_call_id():
    valid = _mcp_params()
    assert parse_traceusb_mcp_call(valid) == {
        "runtime_thread_id": THREAD_ID,
        "runtime_turn_id": TURN_ID,
        "runtime_call_id": "call-projector",
        "tool_name": "case_status_read",
        "arguments": {},
    }

    conflicting = _mcp_params()
    conflicting["_meta"]["x-codex-turn-metadata"]["thread_id"] = "other-thread"
    with pytest.raises(RuntimeCorrelationInvalid, match="conflicts"):
        parse_traceusb_mcp_call(conflicting)

    missing_call_id = _mcp_params()
    del missing_call_id["_meta"]["traceusb/runtimeCallId"]
    with pytest.raises(RuntimeCorrelationInvalid, match="conflicts"):
        parse_traceusb_mcp_call(missing_call_id)


def test_completed_stdio_event_requires_preexisting_durable_mcp_outcome(
    projector_setup,
):
    _runtime, store, run, _lease, projector = projector_setup
    completed = McpToolCallCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        runtime_call_id="call-completed-without-http",
        server="traceusb",
        tool="case_status_read",
        arguments={},
        status="completed",
        result={},
        completed_at_ms=2,
    )

    with pytest.raises(RuntimeCorrelationInvalid, match="durable MCP outcome"):
        projector.project(completed)

    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.steps == []
    assert aggregate.tool_calls == []


def test_distinct_agent_messages_with_same_millisecond_advance_in_stream_order(
    projector_setup,
):
    runtime, _store, run, _lease, projector = projector_setup
    pending = _pending_checkpoint_path(runtime, run.run_id)
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-same-ms-one",
            text="first same-millisecond narrative",
            completed_at_ms=10,
        )
    )
    first_bytes = pending.read_bytes()

    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-same-ms-two",
            text="second same-millisecond narrative",
            completed_at_ms=10,
        )
    )

    payload = json.loads(pending.read_text(encoding="utf-8"))
    assert payload["assistant_message"] == "second same-millisecond narrative"
    assert payload["completed_at_ms"] == 10
    assert "item_id" not in payload
    assert pending.read_bytes() != first_bytes


def test_same_agent_item_mutation_at_same_millisecond_fails_closed(
    projector_setup,
):
    runtime, _store, run, _lease, projector = projector_setup
    original = AgentMessageCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        item_id="message-same-item",
        text="original same-item narrative",
        completed_at_ms=10,
    )
    projector.project(original)
    pending = _pending_checkpoint_path(runtime, run.run_id)
    original_bytes = pending.read_bytes()

    with pytest.raises(RuntimePendingCheckpointConflict, match="same event time"):
        projector.project(
            original.model_copy(update={"text": "mutated same-item narrative"})
        )

    assert pending.read_bytes() == original_bytes


def test_restarted_projector_rejects_distinct_same_millisecond_content(
    projector_setup,
):
    runtime, store, run, lease, projector = projector_setup
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-before-restart",
            text="narrative before projector restart",
            completed_at_ms=10,
        )
    )
    pending = _pending_checkpoint_path(runtime, run.run_id)
    original_bytes = pending.read_bytes()
    restarted = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="",
    )

    with pytest.raises(RuntimePendingCheckpointConflict, match="same event time"):
        restarted.project(
            AgentMessageCompleted(
                thread_id=THREAD_ID,
                turn_id=TURN_ID,
                item_id="message-after-restart",
                text="different narrative after projector restart",
                completed_at_ms=10,
            )
        )

    assert pending.read_bytes() == original_bytes


def test_pending_narrative_recovers_artifact_after_projector_crash(
    projector_setup,
    monkeypatch,
):
    runtime, store, run, _lease, projector = projector_setup
    projector._secret_values = ("system-secret-value",)
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-final",
            text=(
                "MiniMax_API_KEY=system-secret-value "
                "customer_password=keep-this"
            ),
            completed_at_ms=10,
        )
    )
    terminal = TurnCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        status="completed",
        error="",
    )
    original_finalize = store.finalize_runtime_run
    calls = 0

    def fail_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("injected finalize failure")
        return original_finalize(*args, **kwargs)

    monkeypatch.setattr(store, "finalize_runtime_run", fail_once)
    with pytest.raises(RuntimeError, match="injected finalize failure"):
        projector.project(terminal)

    artifact = _terminal_artifact_path(runtime, run.run_id)
    pending = _pending_checkpoint_path(runtime, run.run_id)
    first_bytes = artifact.read_bytes()
    assert not list(artifact.parent.glob("*.tmp"))
    assert pending.is_file()
    pending_payload = json.loads(pending.read_text(encoding="utf-8"))
    assert pending_payload["schema_version"] == "traceusb.agent_turn.pending.v1"
    assert pending_payload["assistant_message"]
    assert "system-secret-value" not in pending_payload["assistant_message"]

    replacement = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=projector.owner_instance_id,
        owner_generation=projector.owner_generation,
        user_message="",
        secret_values=("system-secret-value",),
    )

    finalized = replacement.project(terminal)

    assert finalized is not None
    assert finalized.status is RunStatus.COMPLETED
    assert artifact.read_bytes() == first_bytes
    assert not pending.exists()
    payload = json.loads(first_bytes)
    assert payload["schema_version"] == "traceusb.agent_turn.v1"
    assert payload["case_id"] == CASE_ID
    assert payload["run_id"] == run.run_id
    assert payload["runtime_thread_id"] == THREAD_ID
    assert payload["runtime_turn_id"] == TURN_ID
    assert payload["advisory"] is True
    assert payload["confirmed_fact"] is False
    assert "system-secret-value" not in payload["assistant_message"]
    assert "MiniMax_API_KEY" not in payload["assistant_message"]
    assert "customer_password=keep-this" in payload["assistant_message"]
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.run.terminal_artifact_rel_path.endswith(
        f"/AGTURN-{run.run_id}.json"
    )
    assert len(aggregate.run.terminal_artifact_sha256) == 64
    assert aggregate.run.terminal_audit_id.startswith("AUD-AGTURN-")
    assert aggregate.run.owner_instance_id == ""


def test_pending_narrative_without_artifact_recovers_after_projector_restart(
    projector_setup,
):
    runtime, store, run, _lease, projector = projector_setup
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-before-artifact",
            text="final narrative persisted before terminal projection",
            completed_at_ms=10,
        )
    )

    artifact = _terminal_artifact_path(runtime, run.run_id)
    pending = _pending_checkpoint_path(runtime, run.run_id)
    assert pending.is_file()
    assert not artifact.exists()

    replacement = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=projector.owner_instance_id,
        owner_generation=projector.owner_generation,
        user_message="",
    )
    finalized = replacement.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="completed",
            error="",
        )
    )

    assert finalized is not None
    assert finalized.status is RunStatus.COMPLETED
    assert artifact.is_file()
    assert not pending.exists()
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    assert payload["assistant_message"] == (
        "final narrative persisted before terminal projection"
    )
    assert payload["runtime_thread_id"] == THREAD_ID
    assert payload["runtime_turn_id"] == TURN_ID


def test_existing_terminal_artifact_with_wrong_identity_is_rejected(
    projector_setup,
):
    runtime, _store, run, _lease, projector = projector_setup
    artifact = (
        runtime.cases_root
        / CASE_ID
        / "ai"
        / "agent"
        / f"AGTURN-{run.run_id}.json"
    )
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.agent_turn.v1",
                "case_id": "CASE-WRONG",
                "run_id": run.run_id,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeTerminalArtifactConflict, match="conflicts"):
        projector.project(
            TurnCompleted(
                thread_id=THREAD_ID,
                turn_id=TURN_ID,
                status="completed",
                error="",
            )
        )


def test_duplicate_turn_completed_is_exact_noop_without_rebinding_owner(
    projector_setup,
    monkeypatch,
):
    runtime, store, run, lease, projector = projector_setup
    terminal = TurnCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        status="completed",
        error="",
    )
    first = projector.project(terminal)
    artifact = _terminal_artifact_path(runtime, run.run_id)
    first_artifact_bytes = artifact.read_bytes()
    first_audit_bytes = (
        runtime.cases_root / CASE_ID / "audit.log"
    ).read_bytes()

    def forbidden_bind(*_args, **_kwargs):
        raise AssertionError("terminal exact replay must not bind a runtime owner")

    monkeypatch.setattr(store, "bind_runtime_turn", forbidden_bind)
    replacement = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=str(uuid4()),
        owner_generation=lease.owner_generation + 99,
        user_message="different replay-local value is ignored",
    )

    replayed = replacement.project(terminal)

    assert first is not None and replayed is not None
    assert replayed.status is RunStatus.COMPLETED
    assert replayed.terminal_artifact_rel_path == first.terminal_artifact_rel_path
    assert replayed.terminal_artifact_sha256 == first.terminal_artifact_sha256
    assert replayed.terminal_audit_id == first.terminal_audit_id
    assert artifact.read_bytes() == first_artifact_bytes
    assert (runtime.cases_root / CASE_ID / "audit.log").read_bytes() == first_audit_bytes
    assert len(_terminal_audit_events(runtime, first.terminal_audit_id)) == 1


def test_terminal_replay_rejects_changed_durable_artifact_bytes(projector_setup):
    runtime, _store, run, _lease, projector = projector_setup
    terminal = TurnCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        status="completed",
        error="",
    )
    finalized = projector.project(terminal)
    artifact = _terminal_artifact_path(runtime, run.run_id)
    artifact.write_bytes(artifact.read_bytes() + b" ")

    with pytest.raises(RunConflict, match="changed"):
        projector.project(terminal)

    assert finalized is not None


def test_terminal_mirror_failure_repairs_on_exact_event_without_duplicate(
    projector_setup,
    monkeypatch,
):
    runtime, store, run, _lease, projector = projector_setup
    terminal = TurnCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        status="completed",
        error="",
    )
    real_mirror = projector_service.mirror_existing_audit_event
    calls = 0

    def append_then_fail_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        result = real_mirror(*args, **kwargs)
        if calls == 1:
            raise OSError("injected post-mirror failure")
        return result

    monkeypatch.setattr(
        projector_service,
        "mirror_existing_audit_event",
        append_then_fail_once,
    )
    with pytest.raises(OSError, match="post-mirror failure"):
        projector.project(terminal)

    durable = store.get_run(CASE_ID, run.run_id).run
    assert durable.status is RunStatus.COMPLETED
    assert len(_terminal_audit_events(runtime, durable.terminal_audit_id)) == 1


def test_long_failed_terminal_error_is_bounded_identically_and_repairs_mirror(
    projector_setup,
    monkeypatch,
):
    runtime, store, run, _lease, projector = projector_setup
    long_error = "failed-turn-detail-" + ("E" * 15_980)
    terminal = TurnCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        status="failed",
        error=long_error,
    )
    real_mirror = projector_service.mirror_existing_audit_event
    mirror_calls = 0

    def fail_before_mirror_once(*args, **kwargs):
        nonlocal mirror_calls
        mirror_calls += 1
        if mirror_calls == 1:
            raise OSError("injected pre-mirror failure")
        return real_mirror(*args, **kwargs)

    monkeypatch.setattr(
        projector_service,
        "mirror_existing_audit_event",
        fail_before_mirror_once,
    )
    with pytest.raises(OSError, match="pre-mirror failure"):
        projector.project(terminal)

    durable = store.get_run(CASE_ID, run.run_id).run
    artifact = _terminal_artifact_path(runtime, run.run_id)
    first_artifact_bytes = artifact.read_bytes()
    artifact_payload = json.loads(first_artifact_bytes)
    expected_error = long_error[:MAX_ERROR_CHARS]
    assert durable.status is RunStatus.FAILED
    assert durable.error_detail == expected_error
    assert artifact_payload["error_detail"] == expected_error
    assert len(_terminal_audit_events(runtime, durable.terminal_audit_id)) == 0

    repaired = projector.project(terminal)

    assert repaired is not None
    assert repaired.status is RunStatus.FAILED
    assert repaired.error_detail == expected_error
    assert artifact.read_bytes() == first_artifact_bytes
    assert mirror_calls == 2
    assert len(_terminal_audit_events(runtime, durable.terminal_audit_id)) == 1

    repaired = projector.project(terminal)

    assert repaired is not None
    assert repaired.terminal_audit_id == durable.terminal_audit_id
    assert len(_terminal_audit_events(runtime, durable.terminal_audit_id)) == 1


def test_existing_terminal_artifact_same_identity_with_tampered_content_fails_closed(
    projector_setup,
    monkeypatch,
):
    runtime, store, run, _lease, projector = projector_setup
    terminal = TurnCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        status="completed",
        error="",
    )

    def fail_finalize(*_args, **_kwargs):
        raise RuntimeError("injected finalize failure")

    monkeypatch.setattr(store, "finalize_runtime_run", fail_finalize)
    with pytest.raises(RuntimeError, match="injected finalize failure"):
        projector.project(terminal)

    artifact = _terminal_artifact_path(runtime, run.run_id)
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    payload["assistant_message"] = "tampered but identity-preserving"
    artifact.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeTerminalArtifactConflict, match="canonical payload"):
        projector.project(terminal)


def test_existing_terminal_artifact_formatting_only_change_fails_closed(
    projector_setup,
    monkeypatch,
):
    runtime, store, run, _lease, projector = projector_setup
    terminal = TurnCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        status="completed",
        error="",
    )

    def fail_finalize(*_args, **_kwargs):
        raise RuntimeError("injected finalize failure")

    monkeypatch.setattr(store, "finalize_runtime_run", fail_finalize)
    with pytest.raises(RuntimeError, match="injected finalize failure"):
        projector.project(terminal)

    artifact = _terminal_artifact_path(runtime, run.run_id)
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    artifact.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeTerminalArtifactConflict, match="deterministic bytes"):
        projector.project(terminal)


def test_terminal_artifact_excludes_runtime_call_id(projector_setup):
    runtime, _store, run, _lease, projector = projector_setup
    _complete_read_call(projector, "call-artifact-contract")

    finalized = projector.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="completed",
            error="",
        )
    )
    payload = json.loads(
        _terminal_artifact_path(runtime, run.run_id).read_text(encoding="utf-8")
    )

    assert finalized is not None
    assert len(payload["plan"]) == 1
    assert len(payload["tool_calls"]) == 1
    assert all("runtime_call_id" not in item for item in payload["plan"])
    assert all("runtime_call_id" not in item for item in payload["tool_calls"])


def test_completed_turn_with_ten_durable_steps_projects_max_steps_reached(
    projector_setup,
):
    runtime, store, run, _lease, projector = projector_setup
    for sequence in range(1, 11):
        _complete_read_call(projector, f"call-max-{sequence:02d}")

    finalized = projector.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="completed",
            error="",
        )
    )
    payload = json.loads(
        _terminal_artifact_path(runtime, run.run_id).read_text(encoding="utf-8")
    )

    assert finalized is not None
    assert finalized.status is RunStatus.MAX_STEPS_REACHED
    assert store.get_run(CASE_ID, run.run_id).run.status is RunStatus.MAX_STEPS_REACHED
    assert payload["status"] == "max_steps_reached"
    assert len(payload["plan"]) == 10


def test_unresolved_outcome_cannot_create_terminal_artifact(projector_setup):
    runtime, store, run, _lease, projector = projector_setup
    claim = projector.ensure_mcp_request(
        _mcp_params(call_id="call-outcome-unknown")
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.OUTCOME_UNKNOWN,
            summary="execution outcome remains unresolved",
            error_code="tool_outcome_unknown",
            side_effects=SideEffects(),
        ),
    )

    with pytest.raises(RuntimeProjectionError, match="outcome is unresolved"):
        projector.project(
            TurnCompleted(
                thread_id=THREAD_ID,
                turn_id=TURN_ID,
                status="completed",
                error="",
            )
        )

    assert store.get_run(CASE_ID, run.run_id).run.status is RunStatus.INTERRUPTED
    assert not _terminal_artifact_path(runtime, run.run_id).exists()


def test_active_call_cannot_create_orphan_terminal_artifact(projector_setup):
    runtime, store, run, _lease, projector = projector_setup
    projector.ensure_mcp_request(_mcp_params(call_id="call-still-validated"))

    with pytest.raises(RuntimeProjectionError, match="ToolCall is active"):
        projector.project(
            TurnCompleted(
                thread_id=THREAD_ID,
                turn_id=TURN_ID,
                status="completed",
                error="",
            )
        )

    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.run.status is RunStatus.RUNNING
    assert aggregate.tool_calls[0].status is ToolCallStatus.VALIDATED
    assert not _terminal_artifact_path(runtime, run.run_id).exists()


def test_interrupted_turn_is_recoverable_and_does_not_create_agent_turn_artifact(
    projector_setup,
):
    runtime, store, run, _lease, projector = projector_setup
    projector.project(
        TurnStarted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="inProgress",
        )
    )

    interrupted = projector.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="interrupted",
            error="operator interrupted the runtime",
        )
    )

    assert interrupted is not None
    assert interrupted.status is RunStatus.INTERRUPTED
    assert interrupted.terminal_artifact_rel_path == ""
    assert interrupted.terminal_artifact_sha256 == ""
    assert interrupted.terminal_audit_id == ""
    assert not _terminal_artifact_path(runtime, run.run_id).exists()
    resumed = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=5252,
    )
    assert resumed.owner_generation > interrupted.owner_generation
    assert store.get_run(CASE_ID, run.run_id).run.status is RunStatus.RUNNING


@pytest.mark.parametrize(
    ("event", "error_code", "forbidden_markers"),
    [
        (
            ProcessExited(
                return_code=23,
                expected=False,
                stderr_tail=(
                    "untrusted stderr path=C:\\customer\\runtime.json "
                    "MiniMax_API_KEY=should-not-persist"
                ),
            ),
            "runtime_process_exited",
            ("runtime.json", "MiniMax_API_KEY", "untrusted stderr"),
        ),
        (
            ProtocolError(
                code="runtime_protocol_fatal",
                detail=(
                    "fatal protocol failure path=C:\\customer\\runtime.json "
                    "MiniMax_API_KEY=should-not-persist"
                ),
                fatal=True,
            ),
            "runtime_protocol_fatal",
            ("runtime.json", "MiniMax_API_KEY", "fatal protocol failure"),
        ),
    ],
)
def test_unexpected_runtime_failure_interrupts_without_agent_turn_artifact(
    projector_setup,
    event,
    error_code,
    forbidden_markers,
):
    runtime, store, run, _lease, projector = projector_setup
    projector.project(
        TurnStarted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="inProgress",
        )
    )

    interrupted = projector.project(event)

    assert interrupted is not None
    assert interrupted.status is RunStatus.INTERRUPTED
    assert interrupted.error_code == error_code
    assert all(marker not in interrupted.error_detail for marker in forbidden_markers)
    assert interrupted.error_detail
    assert store.get_run(CASE_ID, run.run_id).run.status is RunStatus.INTERRUPTED
    assert not _terminal_artifact_path(runtime, run.run_id).exists()


def test_interrupted_turn_event_uses_fixed_detail_without_raw_error(projector_setup):
    runtime, store, run, _lease, projector = projector_setup
    projector.project(
        TurnStarted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="inProgress",
        )
    )

    interrupted = projector.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="interrupted",
            error=(
                "provider payload path=C:\\customer\\runtime.json "
                "MiniMax_API_KEY=should-not-persist"
            ),
        )
    )

    assert interrupted is not None
    assert interrupted.status is RunStatus.INTERRUPTED
    assert interrupted.error_code == "runtime_turn_interrupted"
    assert interrupted.error_detail == (
        "Runtime Turn was interrupted before a durable terminal state."
    )
    assert store.get_run(CASE_ID, run.run_id).run.status is RunStatus.INTERRUPTED
    assert not _terminal_artifact_path(runtime, run.run_id).exists()


def test_non_traceusb_mcp_event_fails_closed(projector_setup):
    _runtime, store, run, _lease, projector = projector_setup
    event = McpToolCallStarted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        runtime_call_id="call-other",
        server="ordinary",
        tool="ordinary_tool",
        arguments={},
        started_at_ms=1,
    )

    with pytest.raises(RuntimeCorrelationInvalid):
        projector.project(event)
    assert store.get_run(CASE_ID, run.run_id).steps == []
