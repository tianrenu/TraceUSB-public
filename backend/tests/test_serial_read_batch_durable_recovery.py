from __future__ import annotations

from datetime import timedelta
from pathlib import Path
import sys
from uuid import uuid4

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import app.services.runtime_event_projector as projector_service  # noqa: E402
from app.application.agent_runtime import (  # noqa: E402
    AgentMessageCompleted,
    TurnCompleted,
    TurnStarted,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    CreateRuntimeRun,
    RuntimeCallDecision,
    RunStatus,
    ToolCallStatus,
)
from app.services.agent_mcp_sessions import (  # noqa: E402
    AgentMcpCapabilityRejected,
    AgentMcpSessionRegistry,
    AgentMcpSessionState,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.investigation_store import (  # noqa: E402
    RunConflict,
    SQLiteRuntimeProjectionStore,
)
from app.services.investigation_tools import InvestigationToolRegistry  # noqa: E402
from app.services.runtime_event_projector import RuntimeEventProjector  # noqa: E402


READ_TOOL = "case_status_read"
RUNTIME_INSTANCE_ID = "runtime-serial-recovery"
THREAD_ID = "thread-serial-recovery"
TURN_ID = "turn-serial-recovery"


def _setup(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case_id = f"CASE-20260808-SERIAL-RECOVERY-{uuid4().hex[:8].upper()}"
    create_case_workspace(runtime, case_id, "Serial durable recovery", "TraceUSB Synthetic Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=case_id, goal="Synthetic serial durable recovery")
    )
    lease = store.acquire_runtime_owner(
        case_id,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Synthetic serial durable recovery",
    )
    projector.project(TurnStarted(thread_id=THREAD_ID, turn_id=TURN_ID, status="inProgress"))
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools={READ_TOOL, "evidence_search"},
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, case_id, store, run, lease, tools, projector, sessions, grant, bridge


def _meta(call_id: str) -> dict[str, object]:
    return {
        "threadId": THREAD_ID,
        "x-codex-turn-metadata": {"thread_id": THREAD_ID, "turn_id": TURN_ID},
        "traceusb/runtimeCallId": call_id,
    }


def _read(bridge, grant, call_id: str):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name=READ_TOOL,
        arguments={},
        runtime_metadata=_meta(call_id),
    )


def _artifact_path(runtime: RuntimePaths, case_id: str, run_id: str) -> Path:
    return runtime.cases_root / case_id / "ai" / "agent" / f"AGTURN-{run_id}.json"


def _pending_path(runtime: RuntimePaths, case_id: str, run_id: str) -> Path:
    return runtime.cases_root / case_id / "ai" / "runtime" / "pending" / f"AGTURN-{run_id}.json"


def _audit_mirror_count(runtime: RuntimePaths, case_id: str, audit_id: str) -> int:
    path = runtime.cases_root / case_id / "audit.log"
    if not path.is_file():
        return 0
    return sum(audit_id in line for line in path.read_text(encoding="utf-8").splitlines())


def test_call1_completion_persistence_failure_blocks_call2_and_terminal_artifact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _runtime, case_id, store, run, _lease, _tools, projector, sessions, grant, bridge = _setup(tmp_path)
    original_complete = projector.complete_runtime_call
    complete_calls = 0

    def fail_once(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal complete_calls
        complete_calls += 1
        if complete_calls == 1:
            raise RuntimeError("synthetic call1 completion persistence failure")
        return original_complete(*args, **kwargs)

    monkeypatch.setattr(projector, "complete_runtime_call", fail_once)
    first = _read(bridge, grant, "serial-recovery-call1-persist-fail")

    assert first.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    with pytest.raises(AgentMcpCapabilityRejected):
        _read(bridge, grant, "serial-recovery-call2-blocked")

    aggregate = store.get_run(case_id, run.run_id)
    assert [call.status for call in aggregate.tool_calls] == [ToolCallStatus.OUTCOME_UNKNOWN]
    assert aggregate.run.status.value == "interrupted"
    assert not aggregate.run.terminal_artifact_rel_path
    assert complete_calls == 2  # failed completion + one fail-closed unknown settlement


def test_call2_persistence_failure_preserves_completed_prefix_without_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    _runtime, case_id, store, run, _lease, tools, projector, sessions, grant, bridge = _setup(tmp_path)
    original_complete = projector.complete_runtime_call
    original_execute = tools.execute
    complete_calls = 0
    handler_calls: list[str] = []

    def fail_second_completion(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal complete_calls
        complete_calls += 1
        if complete_calls == 2:
            raise RuntimeError("synthetic call2 completion persistence failure")
        return original_complete(*args, **kwargs)

    def observed_execute(*args, **kwargs):  # type: ignore[no-untyped-def]
        call_id = kwargs.get("runtime_tool_call_id")
        if isinstance(call_id, str):
            handler_calls.append(call_id)
        return original_execute(*args, **kwargs)

    monkeypatch.setattr(projector, "complete_runtime_call", fail_second_completion)
    monkeypatch.setattr(tools, "execute", observed_execute)
    first = _read(bridge, grant, "serial-recovery-prefix-1")
    second = _read(bridge, grant, "serial-recovery-prefix-2")

    assert first.status is ToolCallStatus.COMPLETED
    assert second.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    aggregate = store.get_run(case_id, run.run_id)
    assert [call.status for call in aggregate.tool_calls] == [
        ToolCallStatus.COMPLETED,
        ToolCallStatus.OUTCOME_UNKNOWN,
    ]
    assert [call.runtime_call_id for call in aggregate.steps] == [
        "serial-recovery-prefix-1",
        "serial-recovery-prefix-2",
    ]
    assert handler_calls == [aggregate.tool_calls[0].tool_call_id, aggregate.tool_calls[1].tool_call_id]
    assert aggregate.run.status.value == "interrupted"
    assert not aggregate.run.terminal_artifact_rel_path
    assert complete_calls == 3  # call1; call2 failed; call2 unknown settlement


def test_lease_takeover_rejects_stale_owner_and_replays_completed_prefix_exactly(
    tmp_path: Path,
):
    runtime, case_id, store, run, lease, tools, projector, _sessions, grant, bridge = _setup(tmp_path)
    handler_calls: list[str] = []
    original_execute = tools.execute

    def observed_execute(*args, **kwargs):  # type: ignore[no-untyped-def]
        call_id = kwargs.get("runtime_tool_call_id")
        if isinstance(call_id, str):
            handler_calls.append(call_id)
        return original_execute(*args, **kwargs)

    tools.execute = observed_execute  # type: ignore[method-assign]
    first = _read(bridge, grant, "serial-recovery-takeover-prefix")
    assert first.status is ToolCallStatus.COMPLETED

    running_claim = projector.ensure_mcp_request(
        {"name": READ_TOOL, "arguments": {}, "_meta": _meta("serial-recovery-running")}
    )
    projector.mark_runtime_call_running(running_claim.tool_call_id)
    takeover_at = lease.lease_expires_at + timedelta(seconds=1)
    new_lease = store.acquire_runtime_owner(
        case_id,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4343,
        now=takeover_at,
    )
    assert new_lease.owner_generation > lease.owner_generation

    # A stale owner must not be able to submit a terminal projection either.
    # Use the deterministic terminal path directly so this negative check does
    # not create a pending checkpoint or mutate the Case before fencing runs.
    stale_artifact = _artifact_path(runtime, case_id, run.run_id)
    stale_artifact.parent.mkdir(parents=True, exist_ok=True)
    stale_bytes = b'{"synthetic":"stale-finalize"}\n'
    stale_artifact.write_bytes(stale_bytes)
    stale_rel = runtime.rel_to_home(stale_artifact).as_posix()
    stale_sha = __import__("hashlib").sha256(stale_bytes).hexdigest()
    before_stale_finalize = store.get_run(case_id, run.run_id).run
    audit_log = runtime.case_dir(case_id) / "audit.log"
    audit_before = audit_log.read_bytes() if audit_log.is_file() else None
    with pytest.raises(RunConflict, match="stale"):
        store.finalize_runtime_run(
            case_id,
            run.run_id,
            lease.owner_instance_id,
            lease.owner_generation,
            RunStatus.COMPLETED,
            stale_rel,
            stale_sha,
        )
    after_stale_finalize = store.get_run(case_id, run.run_id).run
    assert after_stale_finalize.status is before_stale_finalize.status
    assert after_stale_finalize.terminal_artifact_rel_path == before_stale_finalize.terminal_artifact_rel_path
    assert after_stale_finalize.terminal_artifact_sha256 == before_stale_finalize.terminal_artifact_sha256
    assert after_stale_finalize.terminal_audit_id == before_stale_finalize.terminal_audit_id
    assert after_stale_finalize.owner_instance_id == new_lease.owner_instance_id
    assert after_stale_finalize.owner_generation == new_lease.owner_generation
    assert (audit_log.read_bytes() if audit_log.is_file() else None) == audit_before
    stale_artifact.unlink()

    with pytest.raises(RunConflict, match="stale"):
        store.complete_runtime_call(
            case_id,
            running_claim.tool_call_id,
            lease.owner_instance_id,
            lease.owner_generation,
            first,
            now=takeover_at + timedelta(seconds=1),
        )

    new_projector = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=new_lease.owner_instance_id,
        owner_generation=new_lease.owner_generation,
        user_message="Synthetic serial durable recovery",
    )
    replay = new_projector.ensure_mcp_request(
        {"name": READ_TOOL, "arguments": {}, "_meta": _meta("serial-recovery-takeover-prefix")}
    )
    assert replay.decision is RuntimeCallDecision.REPLAY_COMPLETED
    assert replay.outcome == first
    assert len(handler_calls) == 1
    aggregate = store.get_run(case_id, run.run_id)
    assert aggregate.tool_calls[0].status is ToolCallStatus.COMPLETED
    assert aggregate.tool_calls[1].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert aggregate.run.owner_generation == new_lease.owner_generation


def test_terminal_checkpoint_finalize_failure_adopts_exact_artifact_after_takeover(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case_id, store, run, lease, _tools, projector, _sessions, grant, bridge = _setup(tmp_path)
    assert _read(bridge, grant, "serial-recovery-terminal-prefix").status is ToolCallStatus.COMPLETED
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="serial-recovery-message",
            text="serial recovery final narrative",
            completed_at_ms=100,
        )
    )
    terminal = TurnCompleted(thread_id=THREAD_ID, turn_id=TURN_ID, status="completed", error="")
    original_finalize = store.finalize_runtime_run
    finalize_calls = 0

    def fail_finalize_once(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal finalize_calls
        finalize_calls += 1
        if finalize_calls == 1:
            raise RuntimeError("synthetic terminal finalize persistence failure")
        return original_finalize(*args, **kwargs)

    monkeypatch.setattr(store, "finalize_runtime_run", fail_finalize_once)
    with pytest.raises(RuntimeError, match="terminal finalize"):
        projector.project(terminal)

    artifact = _artifact_path(runtime, case_id, run.run_id)
    pending = _pending_path(runtime, case_id, run.run_id)
    first_bytes = artifact.read_bytes()
    first_hash = __import__("hashlib").sha256(first_bytes).hexdigest()
    assert pending.is_file()
    assert store.get_run(case_id, run.run_id).run.terminal_artifact_rel_path == ""

    takeover_at = lease.lease_expires_at + timedelta(seconds=1)
    new_lease = store.acquire_runtime_owner(
        case_id,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4343,
        now=takeover_at,
    )
    replacement = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=new_lease.owner_instance_id,
        owner_generation=new_lease.owner_generation,
        user_message="",
    )
    finalized = replacement.project(terminal)
    assert finalized is not None and finalized.status.value == "completed"
    assert artifact.read_bytes() == first_bytes
    assert __import__("hashlib").sha256(artifact.read_bytes()).hexdigest() == first_hash
    assert not pending.exists()
    assert finalized.terminal_artifact_sha256 == first_hash
    assert finalized.terminal_audit_id
    assert _audit_mirror_count(runtime, case_id, finalized.terminal_audit_id) == 1
    assert finalize_calls == 2
    assert store.get_run(case_id, run.run_id).run.owner_instance_id == ""


def test_terminal_audit_mirror_failure_repairs_without_duplicate_after_serial_prefix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case_id, store, run, _lease, _tools, projector, _sessions, grant, bridge = _setup(tmp_path)
    assert _read(bridge, grant, "serial-recovery-mirror-prefix").status is ToolCallStatus.COMPLETED
    terminal = TurnCompleted(thread_id=THREAD_ID, turn_id=TURN_ID, status="completed", error="")
    real_mirror = projector_service.mirror_existing_audit_event
    mirror_calls = 0

    def mirror_then_fail_once(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal mirror_calls
        result = real_mirror(*args, **kwargs)
        mirror_calls += 1
        if mirror_calls == 1:
            raise OSError("synthetic terminal Audit mirror failure")
        return result

    monkeypatch.setattr(projector_service, "mirror_existing_audit_event", mirror_then_fail_once)
    with pytest.raises(OSError, match="Audit mirror"):
        projector.project(terminal)

    durable = store.get_run(case_id, run.run_id).run
    assert durable.status.value == "completed"
    assert durable.terminal_audit_id
    assert _audit_mirror_count(runtime, case_id, durable.terminal_audit_id) == 1
    repaired = projector.project(terminal)
    assert repaired is not None
    assert repaired.terminal_audit_id == durable.terminal_audit_id
    assert _audit_mirror_count(runtime, case_id, durable.terminal_audit_id) == 1
    assert mirror_calls == 2


def test_cleanup_attempts_every_case_after_an_earlier_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    """Probe cleanup must be aggregate/fail-closed, never generator short-circuiting."""

    import scripts.probe_runtime_serial_read_batch_recovery as recovery_probe

    attempted: list[str] = []

    def fake_cleanup(case_dir: Path) -> bool:
        case_id = case_dir.name
        attempted.append(case_id)
        return case_id != "CASE-FIRST-FAIL"

    monkeypatch.setattr(recovery_probe, "_cleanup_case_dir", fake_cleanup)
    case_ids = ["CASE-FIRST-FAIL", "CASE-SECOND", "CASE-THIRD"]
    assert recovery_probe._cleanup(RuntimePaths.from_home(tmp_path / "TraceUSB"), case_ids) is False
    assert attempted == case_ids
