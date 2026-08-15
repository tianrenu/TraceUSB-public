from __future__ import annotations

import asyncio
from hashlib import sha256
import json
from pathlib import Path

import pytest
from sqlmodel import select

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_NAMES
from app.core.paths import RuntimePaths
from app.db.models import InvestigationRunRecord
from app.db.session import create_session
from app.domain.investigation_runs import PlannerMode, RunStatus
from app.services.agent_runtime_composition import (
    AgentRuntimeAdmissionController,
    AgentRuntimeCapacityExceeded,
    AgentRuntimeCompositionError,
    AgentRuntimeExecution,
    SERIAL_READ_BATCH_POLICY,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig
from app.services.cases import create_case_workspace
from app.services.serial_read_batch_policy import SerialReadBatchPolicy
from app.services.minimax_single_tool_turn_policy import MiniMaxSingleToolTurnPolicy


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
CASE_ID = "CASE-20260718-COMPOSITION"


class FakeRuntimeProcess:
    def __init__(self, config: AgentRuntimeProcessConfig, *, fail=False):
        self.config = config
        self.fail = fail
        self.initialized = False
        self.closed = False
        self.pid = 4242

    async def initialize(self) -> None:
        if self.fail:
            raise RuntimeError("synthetic runtime init failure")
        self.initialized = True

    async def close(self) -> None:
        self.closed = True


def _sha(data: bytes) -> str:
    return sha256(data).hexdigest()


def _runtime_home(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Composition", "TraceUSB Lab")
    root = tmp_path / "runtime" / "agent"
    component = root / COMMIT
    config_dir = root / "config"
    component.mkdir(parents=True)
    config_dir.mkdir(parents=True)
    binary = component / "traceusb-agent-runtime.exe"
    template = config_dir / "traceusb-runtime.toml"
    binary_bytes = b"synthetic-agent-runtime"
    template_bytes = (
        b'model = "traceusb-runtime-probe"\n'
        b'model_provider = "traceusb_gateway"\n'
        b'[model_providers.traceusb_gateway]\n'
        b'base_url = "http://127.0.0.1:{TRACEUSB_GATEWAY_PORT}/v1"\n'
        b'wire_api = "responses"\n'
        b'requires_openai_auth = false\n'
    )
    binary.write_bytes(binary_bytes)
    template.write_bytes(template_bytes)
    (root / "codex-source.lock.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.codex_source_lock.v1",
                "repository": "https://github.com/openai/codex",
                "commit": COMMIT,
                "license": "Apache-2.0",
                "build_component": "traceusb-agent-runtime",
                "release_artifacts": {
                    "runtime_binary_sha256": _sha(binary_bytes),
                    "runtime_config_sha256": _sha(template_bytes),
                },
            }
        ),
        encoding="utf-8",
    )
    return runtime


def _runs(runtime: RuntimePaths) -> list[InvestigationRunRecord]:
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        return list(session.exec(select(InvestigationRunRecord)).all())


def test_product_composition_keeps_fail_closed_default_and_supports_explicit_candidate(
    tmp_path: Path,
):
    runtime = _runtime_home(tmp_path)
    assert SERIAL_READ_BATCH_POLICY is SerialReadBatchPolicy.REJECT

    candidate = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="candidate default",
        process_factory=FakeRuntimeProcess,
        serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
    )
    rollback = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="explicit rollback",
        process_factory=FakeRuntimeProcess,
        serial_read_batch_policy=SerialReadBatchPolicy.REJECT,
    )

    assert candidate._serial_read_batch_policy is SerialReadBatchPolicy.SERIAL_READ_BATCH_V1
    assert rollback._serial_read_batch_policy is SerialReadBatchPolicy.REJECT
    assert candidate._single_tool_turn_policy is MiniMaxSingleToolTurnPolicy.REJECT
    assert rollback._single_tool_turn_policy is MiniMaxSingleToolTurnPolicy.REJECT

    native_candidate = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="native single-tool candidate",
        process_factory=FakeRuntimeProcess,
        single_tool_turn_policy=MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1,
    )
    assert (
        native_candidate._single_tool_turn_policy
        is MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1
    )
    with pytest.raises(ValueError, match="single_tool_turn_policy must be server-owned"):
        AgentRuntimeExecution(
            runtime,
            case_id=CASE_ID,
            user_message="string policy must reject",
            process_factory=FakeRuntimeProcess,
            single_tool_turn_policy="native_disable_parallel_v1",  # type: ignore[arg-type]
        )


def test_admission_controller_allows_exactly_one_active_runtime_turn():
    admission = AgentRuntimeAdmissionController()
    first = admission.acquire(CASE_ID)

    with pytest.raises(AgentRuntimeCapacityExceeded):
        admission.acquire("CASE-20260718-SECOND")

    first.release()
    first.release()
    second = admission.acquire("CASE-20260718-SECOND")
    second.release()


def test_composition_wires_single_writer_authorities_and_interrupts_on_close(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    admission = AgentRuntimeAdmissionController()
    processes: list[FakeRuntimeProcess] = []

    def factory(config: AgentRuntimeProcessConfig):
        process = FakeRuntimeProcess(config)
        processes.append(process)
        return process

    async def exercise():
        execution = AgentRuntimeExecution(
            runtime,
            case_id=CASE_ID,
            user_message="分析当前案件",
            admission=admission,
            process_factory=factory,
        )
        context = await execution.start()
        binding = context.sessions.snapshot(context.grant.session_id)
        config_text = context.host.config_path.read_text(encoding="utf-8")
        await execution.close()
        return context, binding, config_text

    context, binding, config_text = asyncio.run(exercise())

    assert context.run.planner_mode is PlannerMode.CODEX_RUNTIME
    assert context.lease.case_id == CASE_ID
    assert context.projector.case_id == CASE_ID
    assert context.projector.run_id == context.run.run_id
    assert binding.run_id == context.run.run_id
    assert binding.runtime_instance_id == context.runtime_instance_id
    assert binding.allowed_tools == TRACEUSB_DOMAIN_MCP_TOOL_NAMES
    assert processes[0].initialized is True
    assert processes[0].closed is True
    assert "synthetic-minimax-key" not in config_text
    assert context.grant.capability not in config_text
    durable = _runs(runtime)
    assert len(durable) == 1
    assert durable[0].status == RunStatus.PLANNING_FAILED.value
    assert durable[0].owner_instance_id == ""

    lease = admission.acquire(CASE_ID)
    lease.release()


def test_capacity_rejection_happens_before_second_run_is_created(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    admission = AgentRuntimeAdmissionController()

    async def exercise():
        first = AgentRuntimeExecution(
            runtime,
            case_id=CASE_ID,
            user_message="first",
            admission=admission,
            process_factory=FakeRuntimeProcess,
        )
        await first.start()
        second = AgentRuntimeExecution(
            runtime,
            case_id=CASE_ID,
            user_message="second",
            admission=admission,
            process_factory=FakeRuntimeProcess,
        )
        with pytest.raises(AgentRuntimeCapacityExceeded):
            await second.start()
        count = len(_runs(runtime))
        await first.close()
        return count

    assert asyncio.run(exercise()) == 1


def test_missing_minimax_configuration_fails_before_run_creation_and_releases_gate(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    runtime = _runtime_home(tmp_path)
    admission = AgentRuntimeAdmissionController()
    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=admission,
        process_factory=FakeRuntimeProcess,
    )

    with pytest.raises(AgentRuntimeCompositionError, match="MiniMax is not configured"):
        asyncio.run(execution.start())

    assert _runs(runtime) == []
    lease = admission.acquire(CASE_ID)
    lease.release()


def test_explicit_test_provider_allows_runtime_without_live_minimax_key(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    monkeypatch.setenv(
        "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT",
        json.dumps(
            {
                "schema_version": "traceusb.test_codex_provider_script.v1",
                "required_request_text": "synthetic-provider",
                "steps": [
                    {
                        "kind": "text",
                        "text": "synthetic-provider-complete",
                    }
                ],
            }
        ),
    )
    runtime = _runtime_home(tmp_path)
    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="synthetic-provider",
        admission=AgentRuntimeAdmissionController(),
        process_factory=FakeRuntimeProcess,
    )

    async def exercise():
        context = await execution.start()
        await execution.close()
        return context

    context = asyncio.run(exercise())

    assert context.process.initialized is True
    assert len(_runs(runtime)) == 1


def test_host_start_failure_interrupts_run_and_releases_admission(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    admission = AgentRuntimeAdmissionController()

    def failed_factory(config: AgentRuntimeProcessConfig):
        return FakeRuntimeProcess(config, fail=True)

    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="分析当前案件",
        admission=admission,
        process_factory=failed_factory,
    )

    with pytest.raises(AgentRuntimeCompositionError, match="did not start"):
        asyncio.run(execution.start())

    durable = _runs(runtime)
    assert len(durable) == 1
    assert durable[0].status == RunStatus.PLANNING_FAILED.value
    assert durable[0].error_code == "runtime_process_initialize_failed"
    assert durable[0].error_detail == (
        "Agent Runtime process could not initialize before the Turn started."
    )
    assert durable[0].owner_instance_id == ""
    lease = admission.acquire(CASE_ID)
    lease.release()


def test_composition_uses_injected_runtime_store_factory(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    observed: list[RuntimePaths] = []

    def store_factory(paths: RuntimePaths):
        observed.append(paths)
        from app.services.investigation_store import SQLiteRuntimeProjectionStore

        return SQLiteRuntimeProjectionStore(paths, lease_seconds=7)

    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="store factory",
        admission=AgentRuntimeAdmissionController(),
        process_factory=FakeRuntimeProcess,
        store_factory=store_factory,
    )

    async def exercise():
        context = await execution.start()
        await execution.close()
        return context

    context = asyncio.run(exercise())
    assert observed == [runtime]
    assert 7 <= (
        context.lease.lease_expires_at - context.run.created_at
    ).total_seconds() < 8


def test_reserved_execution_starts_without_creating_or_claiming_a_second_run(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="async reservation",
        admission=AgentRuntimeAdmissionController(),
        process_factory=FakeRuntimeProcess,
    )

    reservation = execution.reserve()
    before = _runs(runtime)

    async def exercise():
        context = await execution.start()
        await execution.close()
        return context

    context = asyncio.run(exercise())

    assert len(before) == 1
    assert before[0].run_id == reservation.run.run_id
    assert before[0].owner_instance_id == reservation.owner_instance_id
    assert context.run.run_id == reservation.run.run_id
    assert len(_runs(runtime)) == 1


def test_aborted_reservation_is_durably_interrupted_and_releases_admission(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-minimax-key")
    runtime = _runtime_home(tmp_path)
    admission = AgentRuntimeAdmissionController()
    execution = AgentRuntimeExecution(
        runtime,
        case_id=CASE_ID,
        user_message="registration failure",
        admission=admission,
        process_factory=FakeRuntimeProcess,
    )

    reservation = execution.reserve()
    asyncio.run(
        execution.abort_reservation(
            error_code="runtime_task_registration_failed",
            error_detail="Background task registration failed.",
        )
    )

    durable = _runs(runtime)
    assert len(durable) == 1
    assert durable[0].run_id == reservation.run.run_id
    assert durable[0].status == RunStatus.PLANNING_FAILED.value
    assert durable[0].error_code == "runtime_task_registration_failed"
    assert durable[0].owner_instance_id == ""
    lease = admission.acquire(CASE_ID)
    lease.release()
