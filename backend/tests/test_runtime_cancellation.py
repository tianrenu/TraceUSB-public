from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.application.agent_runs import (
    AgentRunApplicationService,
    AgentRunCancelSignal,
    AgentRunNotFound,
    AgentRunTaskRegistry,
)
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import (
    CreateRuntimeRun,
    RuntimeToolCallCorrelation,
    ToolCategory,
    ToolCallStatus,
    StepStatus,
    RunStatus,
)
from app.services.audit import AuditMirrorError, append_deterministic_audit_event
from app.services.cases import create_case_workspace, safe_case_dir
from app.services.investigation_store import (
    RunDataCorruption,
    RunConflict,
    SQLiteRuntimeProjectionStore,
)
from app.db.session import create_session
from app.db.models import AuditEventRecord, AgentToolCallRecord, InvestigationStepRecord
from app.services.runtime_cancellation import (
    CANCEL_REQUEST_AUDIT_ACTION,
    cancel_request_audit_id,
    cancel_request_details,
)
from app.main import app


CASE_ID = "CASE-20260802-CANCEL-FOCUSED"
OWNER = "11111111-1111-4111-8111-111111111111"
THREAD_ID = "thread-cancel-focused"
TURN_ID = "turn-cancel-focused"


def _runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Cancellation", "TraceUSB Lab")
    return runtime


def _request_audit(runtime: RuntimePaths, run_id: str) -> str:
    request_id = cancel_request_audit_id(CASE_ID, run_id)
    append_deterministic_audit_event(
        safe_case_dir(runtime, CASE_ID),
        audit_id=request_id,
        action_type=CANCEL_REQUEST_AUDIT_ACTION,
        target=run_id,
        details=cancel_request_details(CASE_ID, run_id),
    )
    return request_id


def _run(runtime: RuntimePaths):
    store = SQLiteRuntimeProjectionStore(runtime)
    run, lease = store.reserve_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="focused cancellation test"),
        OWNER,
    )
    return store, run, lease


def _running_call(
    runtime: RuntimePaths,
    category: ToolCategory,
    *,
    mark_running: bool = True,
):
    store, run, lease = _run(runtime)
    store.bind_runtime_turn(
        CASE_ID,
        run.run_id,
        OWNER,
        lease.owner_generation,
        THREAD_ID,
        TURN_ID,
    )
    claim = store.ensure_runtime_call(
        RuntimeToolCallCorrelation(
            case_id=CASE_ID,
            run_id=run.run_id,
            runtime_thread_id=THREAD_ID,
            runtime_turn_id=TURN_ID,
            runtime_call_id=f"call-{category.value}",
            tool_name=f"synthetic_{category.value}",
            tool_version="1.0.0",
            category=category,
            arguments={},
        ),
        OWNER,
        lease.owner_generation,
    )
    if mark_running:
        store.mark_runtime_call_running(
            CASE_ID,
            claim.tool_call_id,
            OWNER,
            lease.owner_generation,
        )
    return store, run, lease, claim


def test_planning_without_child_is_cancelled_with_terminal_authority(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease = _run(runtime)
    request_id = _request_audit(runtime, run.run_id)

    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )

    assert result.disposition == "cancelled"
    assert result.run.status is RunStatus.CANCELLED
    assert result.terminal_artifact_rel_path.endswith(
        f"cases/{CASE_ID}/ai/agent/AGTURN-{run.run_id}.json"
    )
    assert result.terminal_artifact_sha256
    projection = store.get_runtime_cancellation_projection(CASE_ID, run.run_id)
    assert projection is not None
    assert projection["disposition"] == "cancelled"
    polled = AgentRunApplicationService().get_run(runtime, run_id=run.run_id)
    assert polled["terminal"] is True
    assert polled["status"] == "cancelled"
    assert "operator" in polled["result"]["assistant_message"]
    assert result.audit_refs == (
        request_id,
        result.disposition_audit_id,
        result.terminal_audit_id,
    )
    assert set(result.audit_refs).issubset(set(polled["result"]["audit_refs"]))
    assert set(result.audit_refs).issubset(
        set(polled["cancellation"]["audit_refs"])
    )
    duplicate = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id="",
        owner_generation=0,
    )
    assert duplicate.disposition == "cancelled"
    assert duplicate.disposition_audit_id == result.disposition_audit_id


@pytest.mark.parametrize(
    "category",
    [ToolCategory.READ, ToolCategory.WRITE_ARTIFACT, ToolCategory.WRITE_CASE, ToolCategory.COMMAND],
)
def test_running_child_is_interrupted_and_outcome_is_unknown(
    tmp_path: Path,
    category: ToolCategory,
):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(runtime, category)
    request_id = _request_audit(runtime, run.run_id)

    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )

    assert result.disposition == "interrupted"
    assert result.run.status is RunStatus.INTERRUPTED
    assert result.terminal_artifact_rel_path == ""
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert result.active_side_effecting_child is (category is not ToolCategory.READ)


def test_validated_child_is_cancelled_before_execution(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(runtime, ToolCategory.READ, mark_running=False)
    request_id = _request_audit(runtime, run.run_id)

    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )

    assert result.disposition == "cancelled"
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.steps[0].status is StepStatus.CANCELLED
    assert aggregate.tool_calls[0].status is ToolCallStatus.CANCELLED


def test_wrong_request_audit_id_fails_closed(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease = _run(runtime)
    with pytest.raises(RunConflict, match="identity"):
        store.cancel_runtime_run(
            CASE_ID,
            run.run_id,
            request_audit_id="AUD-AGCANCEL-wrong",
            owner_instance_id=OWNER,
            owner_generation=lease.owner_generation,
        )


def test_cancel_stale_owner_lease_fails_closed(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease = _run(runtime)
    request_id = _request_audit(runtime, run.run_id)
    with pytest.raises(RunConflict, match="owner"):
        store.cancel_runtime_run(
            CASE_ID,
            run.run_id,
            request_audit_id=request_id,
            owner_instance_id=OWNER,
            owner_generation=lease.owner_generation + 1,
        )


def test_cancel_terminal_race_preserves_original_status(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease = _run(runtime)
    store.interrupt_runtime_run(
        CASE_ID,
        run.run_id,
        OWNER,
        lease.owner_generation,
        error_code="already_terminal",
        error_detail="Synthetic terminal race fixture.",
    )
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
    )
    assert result.disposition == "completed_race"
    assert result.run.status is RunStatus.PLANNING_FAILED
    assert result.audit_refs == (request_id, result.disposition_audit_id)


def test_registry_callback_false_is_retryable_and_never_signalled():
    async def exercise():
        registry = AgentRunTaskRegistry()
        release = asyncio.Event()
        calls = 0

        async def runner():
            await release.wait()

        async def callback():
            nonlocal calls
            calls += 1
            return False

        run_id = "AGRUN-" + "a" * 32
        registry.register(run_id, lambda: runner(), cancel_callback=callback)
        first = await registry.request_operator_cancel(run_id)
        second = await registry.request_operator_cancel(run_id)
        release.set()
        await asyncio.sleep(0)
        return first, second, calls, registry.operator_cancel_signalled(run_id)

    first, second, calls, signalled = asyncio.run(exercise())
    assert first.phase == "unavailable"
    assert second.phase == "unavailable"
    assert first.callback_error == "callback_returned_false"
    assert calls == 2
    assert signalled is False


def test_registry_async_callback_true_is_resolved_and_signalled():
    async def exercise():
        registry = AgentRunTaskRegistry()
        release = asyncio.Event()

        async def runner():
            await release.wait()

        async def callback():
            await asyncio.sleep(0)
            return True

        run_id = "AGRUN-" + "b" * 32
        registry.register(run_id, lambda: runner(), cancel_callback=callback)
        signal = await registry.request_operator_cancel(run_id)
        release.set()
        await asyncio.sleep(0)
        return signal, registry.operator_cancel_signalled(run_id)

    signal, signalled = asyncio.run(exercise())
    assert signal.phase == "signalled"
    assert signal.callback_error == ""
    assert signalled is True


def test_step_call_status_mismatch_prevents_safe_cancel(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(runtime, ToolCategory.READ)
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        step = session.get(InvestigationStepRecord, claim.step_id)
        assert step is not None
        step.status = StepStatus.READY.value
        session.add(step)
        session.commit()
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )
    assert result.disposition == "interrupted"
    assert result.run.status is RunStatus.INTERRUPTED


def test_unknown_latest_category_is_durable_outcome_unknown(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(
        runtime,
        ToolCategory.READ,
        mark_running=False,
    )
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        call = session.get(AgentToolCallRecord, claim.tool_call_id)
        assert call is not None
        call.category = "bogus"
        session.add(call)
        session.commit()
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )
    assert result.disposition == "interrupted"
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert store.get_runtime_cancellation_projection(CASE_ID, run.run_id)[
        "disposition"
    ] == "interrupted"


def test_missing_step_runtime_call_identity_is_durable_outcome_unknown(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(
        runtime,
        ToolCategory.READ,
        mark_running=False,
    )
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        step = session.get(InvestigationStepRecord, claim.step_id)
        assert step is not None
        step.runtime_call_id = ""
        session.add(step)
        session.commit()
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )
    assert result.disposition == "interrupted"
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


@pytest.mark.parametrize("tamper", ["category", "runtime_call_id"])
def test_completed_authority_tamper_is_durable_unknown_and_readable(
    tmp_path: Path,
    tamper: str,
):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(
        runtime,
        ToolCategory.READ,
        mark_running=False,
    )
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        call = session.get(AgentToolCallRecord, claim.tool_call_id)
        step = session.get(InvestigationStepRecord, claim.step_id)
        assert call is not None and step is not None
        call.status = ToolCallStatus.COMPLETED.value
        call.result_summary_json = json.dumps({"summary": "untrusted"})
        step.status = StepStatus.COMPLETED.value
        if tamper == "category":
            call.category = "bogus"
        else:
            step.runtime_call_id = ""
        session.add(call)
        session.add(step)
        session.commit()

    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )
    assert result.disposition == "interrupted"
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_authority_unknown_normalizes_valid_but_wrong_json_shapes(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(
        runtime,
        ToolCategory.READ,
        mark_running=False,
    )
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        call = session.get(AgentToolCallRecord, claim.tool_call_id)
        step = session.get(InvestigationStepRecord, claim.step_id)
        assert call is not None and step is not None
        call.category = "bogus"
        call.input_json = "[]"
        call.result_summary_json = "null"
        call.evidence_refs_json = "\"not-a-list\""
        call.artifact_refs_json = "null"
        call.audit_refs_json = "1"
        call.side_effects_json = "[]"
        step.arguments_json = "null"
        step.depends_on_json = "{}"
        session.add(call)
        session.add(step)
        session.commit()
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )
    assert result.disposition == "interrupted"
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
    assert aggregate.tool_calls[0].input == {}


def test_running_malformed_call_structure_is_interrupted_and_sanitized(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(runtime, ToolCategory.READ)
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        call = session.get(AgentToolCallRecord, claim.tool_call_id)
        assert call is not None
        call.result_summary_json = "[]"
        call.evidence_refs_json = "{}"
        call.audit_refs_json = "null"
        session.add(call)
        session.commit()
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )
    assert result.disposition == "interrupted"
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_missing_latest_child_marks_running_step_unknown(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(runtime, ToolCategory.READ)
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        call = session.get(AgentToolCallRecord, claim.tool_call_id)
        assert call is not None
        session.delete(call)
        session.commit()
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )
    assert result.disposition == "interrupted"
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN


def test_duplicate_cancel_is_locked_exact_adoption(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease = _run(runtime)
    request_id = _request_audit(runtime, run.run_id)
    barrier = __import__("threading").Barrier(2)

    def cancel_once():
        barrier.wait(timeout=10)
        return store.cancel_runtime_run(
            CASE_ID,
            run.run_id,
            request_audit_id=request_id,
            owner_instance_id=OWNER,
            owner_generation=lease.owner_generation,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _item: cancel_once(), (1, 2)))
    assert [item.disposition for item in results] == ["cancelled", "cancelled"]
    projection = store.get_runtime_cancellation_projection(CASE_ID, run.run_id)
    assert projection is not None
    assert projection["disposition"] == "cancelled"


def test_cancel_artifact_prioritizes_cancellation_audit_refs(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, claim = _running_call(
        runtime,
        ToolCategory.READ,
        mark_running=False,
    )
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        call = session.get(AgentToolCallRecord, claim.tool_call_id)
        assert call is not None
        call.audit_refs_json = json.dumps([f"AUD-HISTORY-{index:02d}" for index in range(20)])
        session.add(call)
        session.commit()
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )
    payload = json.loads(
        runtime.abs_from_rel(result.terminal_artifact_rel_path).read_text(encoding="utf-8")
    )
    assert payload["audit_refs"][:3] == [
        request_id,
        result.disposition_audit_id,
        result.terminal_audit_id,
    ]


def test_cancel_after_preexisting_interrupted_preserves_unknown(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, _claim = _running_call(runtime, ToolCategory.READ)
    store.interrupt_runtime_run(
        CASE_ID,
        run.run_id,
        OWNER,
        lease.owner_generation,
        error_code="synthetic_interrupted",
        error_detail="Synthetic pre-existing interruption.",
    )
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
    )
    assert result.disposition == "interrupted"
    assert result.run.status is RunStatus.INTERRUPTED
    assert result.terminal_artifact_rel_path == ""


def test_interrupted_run_poll_and_history_expose_unknown_without_artifact(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease, _claim = _running_call(runtime, ToolCategory.READ)
    request_id = _request_audit(runtime, run.run_id)
    store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )

    service = AgentRunApplicationService()
    polled = service.get_run(runtime, run_id=run.run_id)
    history = service.list_runs(runtime, case_id=CASE_ID)
    assert polled["terminal"] is True
    assert polled["status"] == "interrupted"
    assert polled["result_status"] == "outcome_unknown"
    assert "result" not in polled
    assert history["runs"][0]["result_status"] == "outcome_unknown"
    assert "result" not in history["runs"][0]


def test_duplicate_disposition_tamper_is_not_adopted(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store, run, lease = _run(runtime)
    request_id = _request_audit(runtime, run.run_id)
    result = store.cancel_runtime_run(
        CASE_ID,
        run.run_id,
        request_audit_id=request_id,
        owner_instance_id=OWNER,
        owner_generation=lease.owner_generation,
    )
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        audit = session.get(AuditEventRecord, result.disposition_audit_id)
        assert audit is not None
        audit.details_json = audit.details_json.replace('"cancelled"', '"interrupted"')
        session.add(audit)
        session.commit()
    with pytest.raises(RunDataCorruption, match="cancellation disposition"):
        store.get_runtime_cancellation_projection(CASE_ID, run.run_id)


def test_cancel_api_rejects_pid_and_operator_payload_fields(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    response = TestClient(app).post(
        "/api/agent/runs/AGRUN-" + "a" * 32 + "/cancel",
        json={"case_id": CASE_ID, "pid": 1234, "operator_label": "operator"},
    )
    assert response.status_code == 422


def test_cancel_application_status_matrix_and_mirror_failure(tmp_path: Path, monkeypatch):
    class FakeRegistry:
        def __init__(
            self,
            *,
            phase: str,
            active: bool,
            owner: tuple[str, int],
            run_id: str = "",
        ):
            self.phase = phase
            self.active = active
            self.owner = owner
            self.run_id = run_id

        async def request_operator_cancel(self, _run_id: str):
            return AgentRunCancelSignal(self.phase)

        def owner_for(self, _run_id: str):
            return self.owner

        def active_run_ids(self):
            return (self.run_id,) if self.active else ()

        def operator_cancel_signalled(self, _run_id: str):
            return self.phase in {"signalled", "duplicate"}

    runtime = _runtime(tmp_path)

    def new_run():
        store, run, lease = _run(runtime)
        return store, run, lease

    _store_202, run_202, lease_202 = new_run()
    status_202, payload_202 = asyncio.run(
        AgentRunApplicationService(
            registry=FakeRegistry(
                phase="signalled",
                active=True,
                owner=(OWNER, lease_202.owner_generation),
                run_id=run_202.run_id,
            )
        ).cancel_run(runtime, case_id=CASE_ID, run_id=run_202.run_id)
    )
    assert status_202 == 202
    assert payload_202["terminal"] is False
    assert payload_202["cancellation"]["audit_refs"]

    _store_200, run_200, lease_200 = new_run()
    status_200, payload_200 = asyncio.run(
        AgentRunApplicationService(
            registry=FakeRegistry(
                phase="signalled",
                active=False,
                owner=(OWNER, lease_200.owner_generation),
                run_id=run_200.run_id,
            )
        ).cancel_run(runtime, case_id=CASE_ID, run_id=run_200.run_id)
    )
    assert status_200 == 200
    assert payload_200["terminal"] is True

    _store_unavailable, run_unavailable, lease_unavailable = new_run()
    status_unavailable, payload_unavailable = asyncio.run(
        AgentRunApplicationService(
            registry=FakeRegistry(
                phase="unavailable",
                active=False,
                owner=("", 0),
                run_id=run_unavailable.run_id,
            )
        ).cancel_run(runtime, case_id=CASE_ID, run_id=run_unavailable.run_id)
    )
    assert status_unavailable == 200
    assert payload_unavailable["cancellation"]["phase"] == "unavailable"
    _store_unavailable.interrupt_runtime_run(
        CASE_ID,
        run_unavailable.run_id,
        OWNER,
        lease_unavailable.owner_generation,
        error_code="test_release_owner",
        error_detail="Release the synthetic unavailable owner before the next matrix case.",
    )

    with pytest.raises(AgentRunNotFound):
        asyncio.run(
            AgentRunApplicationService(
                registry=FakeRegistry(
                    phase="unavailable", active=False, owner=("", 0), run_id=""
                )
            ).cancel_run(
                runtime,
                case_id=CASE_ID,
                run_id="AGRUN-" + "f" * 32,
            )
        )

    _store_409, run_409, lease_409 = new_run()
    with pytest.raises(RunConflict):
        asyncio.run(
            AgentRunApplicationService(
                registry=FakeRegistry(
                    phase="signalled", active=False, owner=("", 0), run_id=run_409.run_id
                )
            ).cancel_run(runtime, case_id=CASE_ID, run_id=run_409.run_id)
        )
    _store_409.interrupt_runtime_run(
        CASE_ID,
        run_409.run_id,
        OWNER,
        lease_409.owner_generation,
        error_code="test_release_conflict_owner",
        error_detail="Release the synthetic conflict owner before the mirror case.",
    )

    _store_500, run_500, lease_500 = new_run()

    def fail_mirror(*_args, **_kwargs):
        raise AuditMirrorError("synthetic mirror failure")

    monkeypatch.setattr(
        "app.services.investigation_store.mirror_existing_audit_event",
        fail_mirror,
    )
    status_500, payload_500 = asyncio.run(
        AgentRunApplicationService(
            registry=FakeRegistry(
                phase="signalled",
                active=False,
                owner=(OWNER, lease_500.owner_generation),
                run_id=run_500.run_id,
            )
        ).cancel_run(runtime, case_id=CASE_ID, run_id=run_500.run_id)
    )
    assert status_500 == 500
    assert payload_500["cancellation"]["decision_committed"] is True
