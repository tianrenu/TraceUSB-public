from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlmodel import select

from app.application.agent_runs import (
    AgentRunApplicationService,
    AgentRunNotFound,
    AgentRunStartupError,
    AgentRunTaskRegistry,
)
from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, GraphNodeRecord
from app.db.session import create_session
from app.domain.investigation_runs import (
    CreateRun,
    CreateRuntimeRun,
    PlannerMode,
    RunStatus,
)
from app.services.agent_chat_response import AgentChatResponseError
from app.services.cases import create_case_workspace
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.runtime_graph_reconciliation import (
    RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT,
)
from app.services.runtime_turn_materials import runtime_turn_material_metadata
from app.services.staged_attachments import stage_attachment


CASE_ID = "CASE-20260722-ASYNC-RUN"


class FakeExecution:
    def __init__(self, run_id: str = "AGRUN-" + "a" * 32):
        self.reservation = SimpleNamespace(
            run=SimpleNamespace(run_id=run_id),
        )
        self.reserve_count = 0
        self.aborted: tuple[str, str] | None = None
        self.failed: tuple[str, str] | None = None

    def reserve(self):
        self.reserve_count += 1
        return self.reservation

    async def abort_reservation(self, *, error_code: str, error_detail: str):
        self.aborted = (error_code, error_detail)

    async def fail(self, *, error_code: str, error_detail: str):
        self.failed = (error_code, error_detail)


def _runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Async Run", "TraceUSB Lab")
    return runtime


def test_start_run_reserves_before_registering_and_returns_poll_contract(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    execution = FakeExecution()
    driver_started = asyncio.Event()
    driver_release = asyncio.Event()
    factory_kwargs: dict[str, object] = {}

    def execution_factory(_runtime, **kwargs):
        factory_kwargs.update(kwargs)
        return execution

    class Driver:
        async def run(self):
            driver_started.set()
            await driver_release.wait()

    async def exercise():
        registry = AgentRunTaskRegistry()
        service = AgentRunApplicationService(
            registry=registry,
            execution_factory=execution_factory,
            driver_factory=lambda _execution: Driver(),
            runtime_graph_reconciler=lambda *_args, **_kwargs: {},
        )
        accepted = await service.start_run(
            runtime,
            case_id=CASE_ID,
            user_message="继续调查",
        )
        await driver_started.wait()
        active = registry.active_run_ids()
        driver_release.set()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return accepted, active, registry.active_run_ids()

    accepted, active, after = asyncio.run(exercise())

    assert execution.reserve_count == 1
    assert accepted == {
        "schema_version": "traceusb.agent_run.v1",
        "case_id": CASE_ID,
        "run_id": execution.reservation.run.run_id,
        "status": "planning",
        "terminal": False,
        "poll_url": f"/api/agent/runs/{execution.reservation.run.run_id}",
        "retry_after_ms": 500,
    }
    assert active == (execution.reservation.run.run_id,)
    assert after == ()
    assert factory_kwargs["case_id"] == CASE_ID
    assert factory_kwargs["user_message"] == "继续调查"
    assert factory_kwargs["bootstrap_refs"] == {
        "entrypoint": "agent_chat_async_runtime",
    }
    assert factory_kwargs["conversation_context"].count == 0


def test_start_run_resolves_material_refs_before_reservation(tmp_path: Path):
    runtime = _runtime(tmp_path)
    attachment = stage_attachment(
        runtime,
        CASE_ID,
        "focus.log",
        BytesIO(b"current turn material"),
    )
    execution = FakeExecution()
    factory_kwargs: dict[str, object] = {}

    def execution_factory(_runtime, **kwargs):
        factory_kwargs.update(kwargs)
        return execution

    class Driver:
        async def run(self):
            return None

    async def exercise():
        service = AgentRunApplicationService(
            execution_factory=execution_factory,
            driver_factory=lambda _execution: Driver(),
            runtime_graph_reconciler=lambda *_args, **_kwargs: {},
        )
        accepted = await service.start_run(
            runtime,
            case_id=CASE_ID,
            user_message="分析本次材料",
            material_refs=[
                {"kind": "attachment", "id": attachment.attachment_id}
            ],
        )
        await asyncio.sleep(0)
        return accepted

    asyncio.run(exercise())

    metadata = runtime_turn_material_metadata(factory_kwargs["bootstrap_refs"])
    assert metadata is not None
    assert metadata["refs"] == [
        {"kind": "attachment", "id": attachment.attachment_id}
    ]
    assert execution.reserve_count == 1


def test_task_registration_failure_durably_disposes_reservation(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    execution = FakeExecution()

    def fail_task_factory(_coroutine):
        raise RuntimeError("synthetic task registration failure")

    service = AgentRunApplicationService(
        registry=AgentRunTaskRegistry(task_factory=fail_task_factory),
        execution_factory=lambda *_args, **_kwargs: execution,
    )

    with pytest.raises(AgentRunStartupError, match="registration failed"):
        asyncio.run(
            service.start_run(
                runtime,
                case_id=CASE_ID,
                user_message="继续调查",
            )
        )

    assert execution.aborted == (
        "runtime_task_registration_failed",
        "Runtime background task registration failed.",
    )


def test_registered_task_startup_failure_gets_durable_failure_disposition(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    execution = FakeExecution()

    def fail_driver_factory(_execution):
        raise RuntimeError("synthetic driver construction failure")

    async def exercise():
        service = AgentRunApplicationService(
            execution_factory=lambda *_args, **_kwargs: execution,
            driver_factory=fail_driver_factory,
        )
        accepted = await service.start_run(
            runtime,
            case_id=CASE_ID,
            user_message="继续调查",
        )
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return accepted, service.registry.active_run_ids()

    accepted, active = asyncio.run(exercise())

    assert accepted["run_id"] == execution.reservation.run.run_id
    assert active == ()
    assert execution.failed == (
        "runtime_background_task_failed",
        "Runtime background task failed before a terminal response.",
    )


def test_background_default_post_turn_reconciles_advisory_graph(tmp_path: Path):
    runtime = _runtime(tmp_path)
    execution = FakeExecution()
    node_id = "AGH-CLAIM-ASYNC-STALE"
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        session.add(
            GraphNodeRecord(
                node_id=node_id,
                case_id=CASE_ID,
                node_type="HypothesisNode",
                label="Stale async advisory projection",
                status="unverified",
                properties_json="{}",
            )
        )
        session.commit()

    class Driver:
        async def run(self):
            return None

    async def exercise():
        service = AgentRunApplicationService(
            execution_factory=lambda *_args, **_kwargs: execution,
            driver_factory=lambda _execution: Driver(),
        )
        await service.start_run(
            runtime,
            case_id=CASE_ID,
            user_message="Reconcile stale async advisory projection",
        )
        for _index in range(100):
            if service.registry.active_run_ids() == ():
                break
            await asyncio.sleep(0.01)
        return service.registry.active_run_ids()

    active = asyncio.run(exercise())

    assert active == ()
    assert execution.failed is None
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        assert session.get(GraphNodeRecord, node_id) is None
        audits = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type
                == RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT
            )
        ).all()
    assert len(audits) == 1


def test_background_graph_reconciliation_failure_is_durably_failed(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    execution = FakeExecution()
    observations: list[str] = []

    class Driver:
        async def run(self):
            observations.append("driver")

    def fail_reconciliation(*_args, **_kwargs):
        observations.append("reconcile")
        raise RuntimeError("synthetic runtime graph reconciliation failure")

    async def exercise():
        service = AgentRunApplicationService(
            execution_factory=lambda *_args, **_kwargs: execution,
            driver_factory=lambda _execution: Driver(),
            runtime_graph_reconciler=fail_reconciliation,
        )
        await service.start_run(
            runtime,
            case_id=CASE_ID,
            user_message="Fail closed after Turn",
        )
        for _index in range(100):
            if service.registry.active_run_ids() == ():
                break
            await asyncio.sleep(0.01)
        return service.registry.active_run_ids()

    active = asyncio.run(exercise())

    assert active == ()
    assert observations == ["driver", "reconcile"]
    assert execution.failed == (
        "runtime_background_task_failed",
        "Runtime background task failed before a terminal response.",
    )


def test_polling_active_and_interrupted_run_is_read_only(
    tmp_path: Path,
    monkeypatch,
):
    runtime = _runtime(tmp_path)
    store = SQLiteRuntimeProjectionStore(runtime)
    owner = "11111111-1111-4111-8111-111111111111"
    run, lease = store.reserve_runtime_run(
        CreateRuntimeRun(
            case_id=CASE_ID,
            goal="poll durable state",
            bootstrap_refs={"conversation_context_count": 2},
        ),
        owner,
    )
    service = AgentRunApplicationService()
    db_path = runtime.case_dir(CASE_ID) / "case.db"
    mtime_before = db_path.stat().st_mtime_ns

    def reject_schema_write(*_args, **_kwargs):
        raise AssertionError("polling must not invoke schema migration")

    with monkeypatch.context() as guarded:
        guarded.setattr(
            "app.services.investigation_store.ensure_case_schema",
            reject_schema_write,
        )
        active = service.get_run(runtime, run_id=run.run_id)
        unchanged = store.get_run_read_only(CASE_ID, run.run_id).run
    mtime_after = db_path.stat().st_mtime_ns

    assert active["status"] == "planning"
    assert active["terminal"] is False
    assert active["retry_after_ms"] == 500
    assert "result" not in active
    assert unchanged.updated_at == run.updated_at
    assert mtime_after == mtime_before

    store.interrupt_runtime_run(
        CASE_ID,
        run.run_id,
        owner,
        lease.owner_generation,
        error_code="synthetic_interruption",
        error_detail="Synthetic terminal polling state.",
    )
    service.registry.active_run_ids = lambda: (run.run_id,)
    finalizing = service.get_run(runtime, run_id=run.run_id)

    assert finalizing["status"] == RunStatus.PLANNING_FAILED.value
    assert finalizing["terminal"] is False
    assert finalizing["retry_after_ms"] == 500
    assert "result" not in finalizing

    service.registry.active_run_ids = lambda: ()
    with monkeypatch.context() as guarded:
        guarded.setattr(
            "app.services.investigation_store.ensure_case_schema",
            reject_schema_write,
        )
        terminal = service.get_run(runtime, run_id=run.run_id)

    assert terminal["status"] == RunStatus.PLANNING_FAILED.value
    assert terminal["terminal"] is True
    assert "retry_after_ms" not in terminal
    assert terminal["result"]["runtime_context"]["run_id"] == run.run_id
    assert terminal["result"]["conversation_context_count"] == 2
    assert terminal["result"]["blockers"][0]["title"] == "unknown_runtime_failure"


def test_polling_unknown_run_fails_closed(tmp_path: Path):
    runtime = _runtime(tmp_path)

    with pytest.raises(AgentRunNotFound, match="not found"):
        AgentRunApplicationService().get_run(
            runtime,
            run_id="AGRUN-" + "f" * 32,
        )


def test_runtime_run_history_store_is_case_scoped_bounded_and_read_only(
    tmp_path: Path,
    monkeypatch,
):
    runtime = _runtime(tmp_path)
    other_case_id = "CASE-20260727-HISTORY-OTHER"
    create_case_workspace(runtime, other_case_id, "Other Case", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    first = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="first runtime turn")
    )
    second = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="second runtime turn")
    )
    store.create_run(
        CreateRun(
            case_id=CASE_ID,
            goal="legacy deterministic turn",
            planner_mode=PlannerMode.DETERMINISTIC_TEST,
        )
    )
    store.create_runtime_run(
        CreateRuntimeRun(case_id=other_case_id, goal="other case runtime turn")
    )
    db_path = runtime.case_dir(CASE_ID) / "case.db"
    mtime_before = db_path.stat().st_mtime_ns

    def reject_schema_write(*_args, **_kwargs):
        raise AssertionError("history list must not invoke schema migration")

    with monkeypatch.context() as guarded:
        guarded.setattr(
            "app.services.investigation_store.ensure_case_schema",
            reject_schema_write,
        )
        runs, total = store.list_runtime_runs_read_only(CASE_ID, limit=1)
    mtime_after = db_path.stat().st_mtime_ns

    assert total == 2
    assert [item.run_id for item in runs] == [second.run_id]
    assert runs[0].run_id != first.run_id
    assert runs[0].planner_mode is PlannerMode.CODEX_RUNTIME
    assert mtime_after == mtime_before


def test_runtime_run_history_projects_active_and_terminal_results(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store = SQLiteRuntimeProjectionStore(runtime)
    owner = "33333333-3333-4333-8333-333333333333"
    terminal, lease = store.reserve_runtime_run(
        CreateRuntimeRun(
            case_id=CASE_ID,
            goal="terminal history turn",
            bootstrap_refs={"conversation_context_count": 1},
        ),
        owner,
    )
    store.interrupt_runtime_run(
        CASE_ID,
        terminal.run_id,
        owner,
        lease.owner_generation,
        error_code="synthetic_history_terminal",
        error_detail="Synthetic history terminal state.",
    )
    active = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="active history turn")
    )

    response = AgentRunApplicationService().list_runs(
        runtime,
        case_id=CASE_ID,
        limit=20,
    )

    assert response["schema_version"] == "traceusb.agent_run_history.v1"
    assert response["case_id"] == CASE_ID
    assert response["total"] == 2
    assert response["returned"] == 2
    assert response["truncated"] is False
    assert response["history_integrity_status"] == "pass"
    assert response["invalid_count"] == 0
    assert [item["run_id"] for item in response["runs"]] == [
        active.run_id,
        terminal.run_id,
    ]
    assert response["runs"][0]["terminal"] is False
    assert response["runs"][0]["result_status"] == "not_terminal"
    assert "result" not in response["runs"][0]
    assert response["runs"][1]["terminal"] is True
    assert response["runs"][1]["result_status"] == "available"
    assert response["runs"][1]["failure_guidance"]["code"] == "unknown_runtime_failure"
    assert response["runs"][1]["failure_guidance"]["automatic_retry"] is False
    assert response["runs"][1]["result"]["conversation_context_count"] == 1
    assert response["runs"][1]["result"]["failure_guidance"]["code"] == "unknown_runtime_failure"
    assert (
        response["runs"][1]["result"]["blockers"][0]["title"]
        == "unknown_runtime_failure"
    )


def test_runtime_run_history_marks_invalid_terminal_authority_degraded(
    tmp_path: Path,
    monkeypatch,
):
    runtime = _runtime(tmp_path)
    store = SQLiteRuntimeProjectionStore(runtime)
    owner = "44444444-4444-4444-8444-444444444444"
    terminal, lease = store.reserve_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="invalid terminal history turn"),
        owner,
    )
    store.interrupt_runtime_run(
        CASE_ID,
        terminal.run_id,
        owner,
        lease.owner_generation,
        error_code="synthetic_invalid_history",
        error_detail="Synthetic invalid history state.",
    )

    def reject_terminal(*_args, **_kwargs):
        raise AgentChatResponseError("synthetic terminal integrity failure")

    monkeypatch.setattr(
        "app.application.agent_runs.map_runtime_agent_chat_response",
        reject_terminal,
    )

    response = AgentRunApplicationService().list_runs(
        runtime,
        case_id=CASE_ID,
        limit=20,
    )

    assert response["history_integrity_status"] == "degraded"
    assert response["invalid_count"] == 1
    assert response["invalid_run_ids"] == [terminal.run_id]
    assert response["runs"][0]["result_status"] == "invalid"
    assert response["runs"][0]["terminal"] is True
    assert "result" not in response["runs"][0]
    assert "synthetic terminal integrity failure" not in str(response)


def test_get_run_exposes_bounded_failure_guidance_without_raw_detail(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store = SQLiteRuntimeProjectionStore(runtime)
    owner = "55555555-5555-4555-8555-555555555555"
    run, lease = store.reserve_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="bounded failure guidance"),
        owner,
    )
    store.interrupt_runtime_run(
        CASE_ID,
        run.run_id,
        owner,
        lease.owner_generation,
        error_code="runtime_request_timeout",
        error_detail="MiniMax_API_KEY=secret C:\\customer\\runtime.json",
    )

    response = AgentRunApplicationService().get_run(runtime, run_id=run.run_id)

    guidance = response["failure_guidance"]
    assert guidance["code"] == "runtime_request_timeout"
    assert guidance["automatic_retry"] is False
    assert guidance["raw_error_detail_exposed"] is False
    assert guidance["raw_error_detail_included"] is False
    serialized = str(response)
    assert "MiniMax_API_KEY" not in serialized
    assert "runtime.json" not in serialized


def test_startup_recovery_interrupts_only_expired_runtime_owner(tmp_path: Path):
    runtime = _runtime(tmp_path)
    old = datetime.now(timezone.utc) - timedelta(minutes=10)
    store = SQLiteRuntimeProjectionStore(runtime, lease_seconds=1)
    expired, _lease = store.reserve_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="expired owner"),
        "22222222-2222-4222-8222-222222222222",
        now=old,
    )

    recovered = AgentRunApplicationService().recover_expired_owners(runtime)
    durable = SQLiteRuntimeProjectionStore(runtime).get_run(CASE_ID, expired.run_id).run

    assert recovered == [expired.run_id]
    assert durable.status is RunStatus.PLANNING_FAILED
    assert durable.error_code == "expired_owner_recovered"
    assert durable.owner_instance_id == ""
