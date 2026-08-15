import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlmodel import select

from app.application.agent_runtime import TurnStarted
from app.core.paths import RuntimePaths
from app.db.models import ActionApprovalRecord, CommandRecord, TaskRecord
from app.db.session import create_session
from app.domain.investigation_runs import (
    CreateRuntimeRun,
    ToolCallStatus,
)
from app.services.action_approvals import ActionApprovalService
from app.services.agent_mcp_sessions import (
    AgentMcpSessionRegistry,
    AgentMcpSessionState,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.cases import create_case_workspace
from app.services.command_process import CommandProcessResult
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_event_projector import RuntimeEventProjector


CASE_ID = "CASE-20260726-RUNTIME-5A"
TASK_ID = "TASK-RUNTIME-5A"
RUNTIME_ID = "runtime-commercial-5a-test"
COMMAND = "Stop-Process -Id 4242"
ARGUMENTS = {
    "command_text": COMMAND,
    "shell_type": "powershell",
    "timeout_seconds": 60,
    "target": "Synthetic PID 4242",
    "purpose": "Validate cross-Run Runtime Action Approval without a real kill.",
    "evidence_ids": [],
    "task_ids": [TASK_ID],
    "policy_approval_id": None,
}


def _runtime_bundle(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    *,
    goal: str,
    suffix: str,
):
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal=goal)
    )
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message=goal,
    )
    thread_id = f"thread-runtime-5a-{suffix}"
    turn_id = f"turn-runtime-5a-{suffix}"
    projector.project(
        TurnStarted(
            thread_id=thread_id,
            turn_id=turn_id,
            status="inProgress",
        )
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=f"{RUNTIME_ID}-{suffix}",
        allowed_tools={"windows_command_execute"},
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return run, lease, sessions, grant, bridge, thread_id, turn_id


def _call(
    bridge: AgentMcpToolBridge,
    grant,
    *,
    runtime_id: str,
    thread_id: str,
    turn_id: str,
    arguments: dict,
    call_id: str,
):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=runtime_id,
        tool_name="windows_command_execute",
        arguments=arguments,
        runtime_metadata={
            "threadId": thread_id,
            "traceusb/runtimeCallId": call_id,
            "x-codex-turn-metadata": {
                "thread_id": thread_id,
                "turn_id": turn_id,
                "model": "runtime-commercial-5a-test",
            },
        },
    )


def _setup_runtime_case(
    tmp_path: Path,
    monkeypatch,
    *,
    extra_task_ids: tuple[str, ...] = (),
):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Runtime 5A", "TraceUSB Lab")
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        for task_id in (TASK_ID, *extra_task_ids):
            session.add(
                TaskRecord(
                    task_id=task_id,
                    case_id=CASE_ID,
                    title=f"Synthetic Runtime action {task_id}",
                )
            )
        session.commit()
    monkeypatch.setenv("TRACEUSB_ACTION_POLICY_PROFILE", "commercial_5a")
    process_calls: list[list[str]] = []
    monkeypatch.setattr(
        "app.services.command_executor.run_command_process",
        lambda invocation, **_kwargs: (
            process_calls.append(list(invocation))
            or CommandProcessResult(
                pid=4242,
                return_code=0,
                stdout=b"synthetic runtime output\n",
                stderr=b"",
                cancelled=False,
                timed_out=False,
                job_object_used=True,
            )
        ),
    )
    return runtime, process_calls


def test_runtime_policy_request_barrier_replay_and_new_run_exact_consume(
    tmp_path: Path,
    monkeypatch,
):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Runtime 5A", "TraceUSB Lab")
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        session.add(
            TaskRecord(
                task_id=TASK_ID,
                case_id=CASE_ID,
                title="Synthetic Runtime process termination",
            )
        )
        session.commit()
    monkeypatch.setenv("TRACEUSB_ACTION_POLICY_PROFILE", "commercial_5a")
    process_calls: list[list[str]] = []

    def run_process(invocation, **_kwargs):
        process_calls.append(list(invocation))
        return subprocess.CompletedProcess(
            invocation,
            0,
            b"synthetic runtime output\n",
            b"",
        )

    monkeypatch.setattr(
        "app.services.command_executor.subprocess.run",
        run_process,
    )
    monkeypatch.setattr(
        "app.services.command_executor.run_command_process",
        lambda invocation, **_kwargs: (
            process_calls.append(list(invocation))
            or CommandProcessResult(
                pid=4242,
                return_code=0,
                stdout=b"synthetic runtime output\n",
                stderr=b"",
                cancelled=False,
                timed_out=False,
                job_object_used=True,
            )
        ),
    )
    store = SQLiteRuntimeProjectionStore(runtime)
    (
        first_run,
        first_lease,
        first_sessions,
        first_grant,
        first_bridge,
        first_thread,
        first_turn,
    ) = _runtime_bundle(
        runtime,
        store,
        goal="Request high-risk approval",
        suffix="first",
    )

    requested = _call(
        first_bridge,
        first_grant,
        runtime_id=f"{RUNTIME_ID}-first",
        thread_id=first_thread,
        turn_id=first_turn,
        arguments=ARGUMENTS,
        call_id="call-runtime-5a-request",
    )

    assert requested.status is ToolCallStatus.COMPLETED
    assert requested.details["content_type"] == "policy_action_approval_request"
    assert requested.details["executes_command"] is False
    assert process_calls == []
    assert (
        first_sessions.snapshot(first_grant.session_id).state
        is AgentMcpSessionState.REVOKED
    )
    approval_id = requested.details["approval"]["approval_id"]
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        assert session.exec(select(CommandRecord)).all() == []
        assert len(session.exec(select(ActionApprovalRecord)).all()) == 1

    replay_grant = first_sessions.issue(
        case_id=CASE_ID,
        run_id=first_run.run_id,
        runtime_instance_id=f"{RUNTIME_ID}-first",
        allowed_tools={"windows_command_execute"},
        ttl_seconds=300,
    )
    replay = _call(
        first_bridge,
        replay_grant,
        runtime_id=f"{RUNTIME_ID}-first",
        thread_id=first_thread,
        turn_id=first_turn,
        arguments=ARGUMENTS,
        call_id="call-runtime-5a-request",
    )
    assert replay == requested
    assert (
        first_sessions.snapshot(replay_grant.session_id).state
        is AgentMcpSessionState.REVOKED
    )
    assert process_calls == []

    ActionApprovalService(runtime).resolve(
        case_id=CASE_ID,
        approval_id=approval_id,
        decision="approved",
        operator_label="runtime-synthetic-operator",
        note="Approve the exact retry in a new Run.",
    )
    store.interrupt_runtime_run(
        CASE_ID,
        first_run.run_id,
        first_lease.owner_instance_id,
        first_lease.owner_generation,
        error_code="policy_request_barrier",
        error_detail="End first Run after durable Action Approval request.",
    )
    (
        _second_run,
        _second_lease,
        second_sessions,
        second_grant,
        second_bridge,
        second_thread,
        second_turn,
    ) = _runtime_bundle(
        runtime,
        store,
        goal="Execute approved exact action",
        suffix="second",
    )

    executed = _call(
        second_bridge,
        second_grant,
        runtime_id=f"{RUNTIME_ID}-second",
        thread_id=second_thread,
        turn_id=second_turn,
        arguments={**ARGUMENTS, "policy_approval_id": approval_id},
        call_id="call-runtime-5a-execute",
    )

    assert executed.status is ToolCallStatus.COMPLETED
    assert executed.details["policy_approval_id"] == approval_id
    assert executed.details["disposition"] == "completed"
    assert len(process_calls) == 1
    assert (
        second_sessions.snapshot(second_grant.session_id).state
        is AgentMcpSessionState.ACTIVE
    )
    current = ActionApprovalService(runtime).get(
        case_id=CASE_ID,
        approval_id=approval_id,
    )["approval"]
    assert current["status"] == "consumed"
    assert current["result_status"] == "completed"
    assert current["consuming_source_ref"].startswith("AGTC-RUNTIME-")
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        commands = session.exec(select(CommandRecord)).all()
    assert len(commands) == 1
    assert commands[0].command_text == COMMAND
    assert commands[0].evidence_id in executed.evidence_refs


@pytest.mark.parametrize("mode", ["rejected", "expired", "mismatched"])
def test_runtime_rejected_expired_or_mismatched_approval_is_durable_failed(
    tmp_path: Path,
    monkeypatch,
    mode: str,
):
    from app.services import action_approvals

    runtime, process_calls = _setup_runtime_case(tmp_path, monkeypatch)
    store = SQLiteRuntimeProjectionStore(runtime)
    (
        first_run,
        first_lease,
        _first_sessions,
        first_grant,
        first_bridge,
        first_thread,
        first_turn,
    ) = _runtime_bundle(runtime, store, goal=f"Request {mode}", suffix=f"{mode}-request")
    requested = _call(
        first_bridge,
        first_grant,
        runtime_id=f"{RUNTIME_ID}-{mode}-request",
        thread_id=first_thread,
        turn_id=first_turn,
        arguments=ARGUMENTS,
        call_id=f"call-runtime-5a-{mode}-request",
    )
    approval_id = requested.details["approval"]["approval_id"]
    ActionApprovalService(runtime).resolve(
        case_id=CASE_ID,
        approval_id=approval_id,
        decision="rejected" if mode == "rejected" else "approved",
        operator_label="runtime-negative-operator",
    )
    if mode == "expired":
        future = datetime.now(timezone.utc) + timedelta(hours=1)
        monkeypatch.setattr(action_approvals, "utc_now", lambda: future)
    store.interrupt_runtime_run(
        CASE_ID,
        first_run.run_id,
        first_lease.owner_instance_id,
        first_lease.owner_generation,
        error_code="policy_request_barrier",
        error_detail="End request Run.",
    )
    (
        _second_run,
        _second_lease,
        second_sessions,
        second_grant,
        second_bridge,
        second_thread,
        second_turn,
    ) = _runtime_bundle(runtime, store, goal=f"Retry {mode}", suffix=f"{mode}-retry")
    retry_arguments = {**ARGUMENTS, "policy_approval_id": approval_id}
    if mode == "mismatched":
        retry_arguments["command_text"] = "Stop-Process -Id 9999"

    outcome = _call(
        second_bridge,
        second_grant,
        runtime_id=f"{RUNTIME_ID}-{mode}-retry",
        thread_id=second_thread,
        turn_id=second_turn,
        arguments=retry_arguments,
        call_id=f"call-runtime-5a-{mode}-retry",
    )

    assert outcome.status is ToolCallStatus.FAILED
    assert outcome.details["content_type"] == "policy_action_rejected"
    assert outcome.details["executes_command"] is False
    assert process_calls == []
    assert (
        second_sessions.snapshot(second_grant.session_id).state
        is AgentMcpSessionState.ACTIVE
    )


@pytest.mark.parametrize("mirror_phase", ["consume", "result"])
def test_runtime_policy_uncertainty_revokes_session_and_never_retries(
    tmp_path: Path,
    monkeypatch,
    mirror_phase: str,
):
    from app.services import action_approvals

    runtime, process_calls = _setup_runtime_case(tmp_path, monkeypatch)
    store = SQLiteRuntimeProjectionStore(runtime)
    (
        first_run,
        first_lease,
        _first_sessions,
        first_grant,
        first_bridge,
        first_thread,
        first_turn,
    ) = _runtime_bundle(
        runtime,
        store,
        goal=f"Request {mirror_phase} uncertainty",
        suffix=f"{mirror_phase}-request",
    )
    requested = _call(
        first_bridge,
        first_grant,
        runtime_id=f"{RUNTIME_ID}-{mirror_phase}-request",
        thread_id=first_thread,
        turn_id=first_turn,
        arguments=ARGUMENTS,
        call_id=f"call-runtime-5a-{mirror_phase}-request",
    )
    approval_id = requested.details["approval"]["approval_id"]
    ActionApprovalService(runtime).resolve(
        case_id=CASE_ID,
        approval_id=approval_id,
        decision="approved",
        operator_label="runtime-uncertainty-operator",
    )
    store.interrupt_runtime_run(
        CASE_ID,
        first_run.run_id,
        first_lease.owner_instance_id,
        first_lease.owner_generation,
        error_code="policy_request_barrier",
        error_detail="End request Run.",
    )
    real_mirror = action_approvals.mirror_existing_audit_event

    def fail_selected_mirror(case_dir, audit_id, **kwargs):
        marker = "-CON-" if mirror_phase == "consume" else "-OUT-"
        if marker in audit_id:
            raise OSError(f"simulated {mirror_phase} mirror failure")
        return real_mirror(case_dir, audit_id, **kwargs)

    monkeypatch.setattr(
        action_approvals,
        "mirror_existing_audit_event",
        fail_selected_mirror,
    )
    (
        _second_run,
        _second_lease,
        second_sessions,
        second_grant,
        second_bridge,
        second_thread,
        second_turn,
    ) = _runtime_bundle(
        runtime,
        store,
        goal=f"Execute with {mirror_phase} uncertainty",
        suffix=f"{mirror_phase}-execute",
    )
    outcome = _call(
        second_bridge,
        second_grant,
        runtime_id=f"{RUNTIME_ID}-{mirror_phase}-execute",
        thread_id=second_thread,
        turn_id=second_turn,
        arguments={**ARGUMENTS, "policy_approval_id": approval_id},
        call_id=f"call-runtime-5a-{mirror_phase}-execute",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert len(process_calls) == (0 if mirror_phase == "consume" else 1)
    assert (
        second_sessions.snapshot(second_grant.session_id).state
        is AgentMcpSessionState.REVOKED
    )
    current = ActionApprovalService(runtime).get(
        case_id=CASE_ID,
        approval_id=approval_id,
    )["approval"]
    assert current["status"] == "consumed"


def test_runtime_exact_action_normalizes_reference_order(
    tmp_path: Path,
    monkeypatch,
):
    second_task_id = "TASK-RUNTIME-5A-SECOND"
    runtime, process_calls = _setup_runtime_case(
        tmp_path,
        monkeypatch,
        extra_task_ids=(second_task_id,),
    )
    store = SQLiteRuntimeProjectionStore(runtime)
    arguments = {
        **ARGUMENTS,
        "task_ids": [second_task_id, TASK_ID],
    }
    (
        first_run,
        first_lease,
        _first_sessions,
        first_grant,
        first_bridge,
        first_thread,
        first_turn,
    ) = _runtime_bundle(runtime, store, goal="Request ordered refs", suffix="refs-request")
    requested = _call(
        first_bridge,
        first_grant,
        runtime_id=f"{RUNTIME_ID}-refs-request",
        thread_id=first_thread,
        turn_id=first_turn,
        arguments=arguments,
        call_id="call-runtime-5a-refs-request",
    )
    approval_id = requested.details["approval"]["approval_id"]
    ActionApprovalService(runtime).resolve(
        case_id=CASE_ID,
        approval_id=approval_id,
        decision="approved",
        operator_label="runtime-ref-order-operator",
    )
    store.interrupt_runtime_run(
        CASE_ID,
        first_run.run_id,
        first_lease.owner_instance_id,
        first_lease.owner_generation,
        error_code="policy_request_barrier",
        error_detail="End request Run.",
    )
    (
        _second_run,
        _second_lease,
        _second_sessions,
        second_grant,
        second_bridge,
        second_thread,
        second_turn,
    ) = _runtime_bundle(runtime, store, goal="Consume ordered refs", suffix="refs-consume")

    outcome = _call(
        second_bridge,
        second_grant,
        runtime_id=f"{RUNTIME_ID}-refs-consume",
        thread_id=second_thread,
        turn_id=second_turn,
        arguments={**arguments, "policy_approval_id": approval_id},
        call_id="call-runtime-5a-refs-consume",
    )

    assert outcome.status is ToolCallStatus.COMPLETED
    assert len(process_calls) == 1
