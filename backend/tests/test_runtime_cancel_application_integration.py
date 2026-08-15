from __future__ import annotations

import asyncio
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

import pytest
from sqlmodel import select

from app.application.agent_runtime import (
    AgentMessageCompleted,
    McpToolCallStarted,
    TRACEUSB_MCP_SERVER_NAME,
    TurnCompleted,
    TurnStarted,
)
from app.application.agent_runs import AgentRunApplicationService
from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord
from app.db.session import create_session
from app.domain.investigation_runs import RunStatus, ToolCallStatus
from app.services.agent_runtime_composition import (
    AgentRuntimeAdmissionController,
    AgentRuntimeExecution,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig
from app.services.cases import create_case_workspace
from app.services.investigation_store import SQLiteRuntimeProjectionStore


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
CASE_ID = "CASE-20260810-CANCEL-APPLICATION"
THREAD_ID = "thread-cancel-application"
TURN_ID = "turn-cancel-application"
TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
DRIVER_ERRORS: list[str] = []


class ControlledRuntimeProcess:
    instances: list["ControlledRuntimeProcess"] = []

    def __init__(self, _config: AgentRuntimeProcessConfig):
        self.pid = 4242 + len(self.instances)
        self.cancel_calls: list[tuple[str, str]] = []
        self.initialized = False
        self.closed = False
        self.__class__.instances.append(self)

    async def initialize(self) -> None:
        self.initialized = True

    async def close(self) -> None:
        self.closed = True

    async def cancel_turn(self, thread_id: str, turn_id: str) -> None:
        self.cancel_calls.append((thread_id, turn_id))

    async def start_thread(self, **_kwargs: Any):  # pragma: no cover - guard only
        raise AssertionError("integration fixture must not start a provider Thread")

    async def start_turn(self, *_args: Any, **_kwargs: Any):  # pragma: no cover
        raise AssertionError("integration fixture must not start a provider Turn")

    async def resume_thread(self, *_args: Any, **_kwargs: Any):  # pragma: no cover
        raise AssertionError("integration fixture must not resume a provider Thread")

    async def _events(self):
        await asyncio.Future()
        yield None

    def events(self):
        return self._events()


def _sha256(data: bytes) -> str:
    return sha256(data).hexdigest()


def _runtime_home(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Cancel integration", "TraceUSB Lab")
    component_root = tmp_path / "runtime" / "agent"
    component = component_root / COMMIT
    config_root = component_root / "config"
    component.mkdir(parents=True)
    config_root.mkdir(parents=True)
    binary = component / "traceusb-agent-runtime.exe"
    template = config_root / "traceusb-runtime.toml"
    binary_bytes = b"synthetic-agent-runtime-cancel-application"
    template_bytes = (
        b'model = "traceusb-cancel-application"\n'
        b'model_provider = "traceusb_gateway"\n'
        b"[model_providers.traceusb_gateway]\n"
        b'base_url = "http://127.0.0.1:{TRACEUSB_GATEWAY_PORT}/v1"\n'
        b'wire_api = "responses"\nrequires_openai_auth = false\n'
    )
    binary.write_bytes(binary_bytes)
    template.write_bytes(template_bytes)
    (component_root / "codex-source.lock.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.codex_source_lock.v1",
                "repository": "https://github.com/openai/codex",
                "commit": COMMIT,
                "license": "Apache-2.0",
                "build_component": "traceusb-agent-runtime",
                "release_artifacts": {
                    "runtime_binary_sha256": _sha256(binary_bytes),
                    "runtime_config_sha256": _sha256(template_bytes),
                },
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return runtime


def _provider_script() -> str:
    return json.dumps(
        {
            "schema_version": "traceusb.test_codex_provider_script.v1",
            "required_request_text": "cancel-application-provider",
            "steps": [{"kind": "text", "text": "synthetic-cancel-provider"}],
        },
        separators=(",", ":"),
    )


class ControlledDriver:
    def __init__(
        self,
        execution: AgentRuntimeExecution,
        runtime: RuntimePaths,
        mode: str,
        started: asyncio.Event,
        release: asyncio.Event,
    ):
        self.execution = execution
        self.runtime = runtime
        self.mode = mode
        self.started = started
        self.release = release

    async def run(self) -> None:
        try:
            context = await self.execution.start()
            if self.mode != "pre_bind":
                context.projector.project(
                    TurnStarted(
                        thread_id=THREAD_ID,
                        turn_id=TURN_ID,
                        status="inProgress",
                    )
                )
                self.execution.bind_runtime_turn(THREAD_ID, TURN_ID)
            if self.mode == "active_child":
                claim = context.projector.project(
                    McpToolCallStarted(
                        thread_id=THREAD_ID,
                        turn_id=TURN_ID,
                        runtime_call_id="call-cancel-application",
                        server=TRACEUSB_MCP_SERVER_NAME,
                        tool="windows_command_execute",
                        arguments={
                            "command_text": "Write-Output synthetic-cancel-child",
                            "shell_type": "powershell",
                        },
                        started_at_ms=1,
                    )
                )
                assert claim is not None
                context.projector.mark_runtime_call_running(claim.tool_call_id)
            elif self.mode == "completed_race":
                context.projector.project(
                    AgentMessageCompleted(
                        thread_id=THREAD_ID,
                        turn_id=TURN_ID,
                        item_id="item-cancel-completed",
                        text="synthetic completed result",
                        completed_at_ms=2,
                    )
                )
                context.projector.project(
                    TurnCompleted(
                        thread_id=THREAD_ID,
                        turn_id=TURN_ID,
                        status="completed",
                    )
                )
            self.started.set()
            await self.release.wait()
        except BaseException as exc:
            DRIVER_ERRORS.append(f"{self.mode}:{type(exc).__name__}:{exc}")
            raise
        finally:
            try:
                await self.execution.close()
            except BaseException as exc:
                DRIVER_ERRORS.append(f"{self.mode}:close:{type(exc).__name__}:{exc}")


async def _run_case(
    runtime: RuntimePaths,
    *,
    mode: str,
    duplicate: bool = False,
) -> dict[str, Any]:
    DRIVER_ERRORS.clear()
    ControlledRuntimeProcess.instances.clear()
    admission = AgentRuntimeAdmissionController()
    started = asyncio.Event()
    release = asyncio.Event()
    created: list[AgentRuntimeExecution] = []

    def execution_factory(paths: RuntimePaths, **kwargs: Any) -> AgentRuntimeExecution:
        execution = AgentRuntimeExecution(
            paths,
            case_id=CASE_ID,
            user_message="cancel-application-provider",
            admission=admission,
            process_factory=ControlledRuntimeProcess,
            bootstrap_refs=kwargs.get("bootstrap_refs"),
            conversation_context=kwargs.get("conversation_context"),
        )
        created.append(execution)
        return execution

    def driver_factory(execution: AgentRuntimeExecution) -> ControlledDriver:
        return ControlledDriver(execution, runtime, mode, started, release)

    service = AgentRunApplicationService(
        execution_factory=execution_factory,
        driver_factory=driver_factory,
        runtime_graph_reconciler=lambda *_args, **_kwargs: {},
    )
    accepted = await service.start_run(
        runtime,
        case_id=CASE_ID,
        user_message="cancel-application-provider",
    )
    try:
        await asyncio.wait_for(started.wait(), timeout=10)
    except asyncio.TimeoutError as exc:
        raise AssertionError(f"controlled driver never reached bind: {DRIVER_ERRORS}") from exc
    first_status, first = await service.cancel_run(
        runtime,
        case_id=CASE_ID,
        run_id=accepted["run_id"],
    )
    second_status = None
    second = None
    if duplicate:
        second_status, second = await service.cancel_run(
            runtime,
            case_id=CASE_ID,
            run_id=accepted["run_id"],
        )
    release.set()
    for _ in range(200):
        if not service.registry.active_run_ids():
            break
        await asyncio.sleep(0.01)
    assert service.registry.active_run_ids() == ()
    assert created and created[0]._admission_lease is not None  # noqa: SLF001
    admission_lease = admission.acquire(CASE_ID)
    admission_lease.release()

    process = ControlledRuntimeProcess.instances[0]
    durable = SQLiteRuntimeProjectionStore(runtime).get_run(CASE_ID, accepted["run_id"])
    run = durable.run
    polled = service.get_run(runtime, run_id=accepted["run_id"])
    db_path = runtime.case_dir(CASE_ID) / "case.db"
    with create_session(db_path) as session:
        audits = session.exec(select(AuditEventRecord)).all()
    cancel_audits = [
        audit
        for audit in audits
        if audit.action_type
        in {"agent.runtime.cancel.requested", "agent.runtime.cancel.disposition"}
    ]
    payload = {
        "mode": mode,
        "first_status": first_status,
        "first_phase": first["cancellation"]["phase"],
        "first_terminal": first["terminal"],
        "run_status": run.status.value,
        "run_error_code": run.error_code,
        "terminal_artifact": bool(run.terminal_artifact_rel_path),
        "terminal_audit": bool(run.terminal_audit_id),
        "audit_count": len(cancel_audits),
        "cancel_calls": list(process.cancel_calls),
        "process_closed": process.closed,
        "case_db_exists": db_path.is_file(),
        "duplicate_status": second_status,
        "duplicate_phase": second["cancellation"]["phase"] if second else None,
        "first_payload": first,
        "polled": polled,
    }
    if mode == "active_child":
        payload["latest_tool_status"] = durable.tool_calls[-1].status.value
        payload["result_status"] = polled.get("result_status")
    if mode == "completed_race":
        payload["terminal_artifact_sha256"] = run.terminal_artifact_sha256
    return payload


@pytest.mark.parametrize(
    ("mode", "expected_status", "expected_phase"),
    [
        ("post_bind", 202, "cancelled"),
        ("active_child", 202, "interrupted"),
        ("completed_race", 202, "completed_race"),
    ],
)
def test_application_service_cancel_chain_is_durable_and_cooperative(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    expected_status: int,
    expected_phase: str,
):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    monkeypatch.setenv(TEST_PROVIDER_ENV, _provider_script())
    runtime = _runtime_home(tmp_path)

    async def exercise() -> dict[str, Any]:
        return await _run_case(runtime, mode=mode, duplicate=mode == "completed_race")

    payload = asyncio.run(exercise())
    assert payload["first_status"] == expected_status
    assert payload["first_phase"] == expected_phase
    assert payload["audit_count"] == 2
    assert payload["cancel_calls"] == [(THREAD_ID, TURN_ID)]
    assert payload["process_closed"] is True
    assert payload["case_db_exists"] is True
    assert payload["first_payload"]["cancellation"]["retry_allowed"] is False
    assert payload["first_payload"]["cancellation"]["automatic_replay"] is False
    assert payload["first_payload"]["cancellation"]["confirmed_fact"] is False
    if mode == "post_bind":
        assert payload["run_status"] == RunStatus.CANCELLED.value
        assert payload["terminal_artifact"] is True
        assert payload["terminal_audit"] is True
    elif mode == "active_child":
        assert payload["run_status"] == RunStatus.INTERRUPTED.value
        assert payload["latest_tool_status"] == ToolCallStatus.OUTCOME_UNKNOWN.value
        assert payload["terminal_artifact"] is False
        assert payload["terminal_audit"] is False
        assert payload["result_status"] == "outcome_unknown"
    else:
        assert payload["run_status"] == RunStatus.COMPLETED.value
        assert payload["terminal_artifact"] is True
        assert payload["terminal_audit"] is True
        assert payload["duplicate_status"] == 202
        assert payload["duplicate_phase"] == "completed_race"


def test_pre_bind_application_cancel_is_unavailable_without_process_kill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    monkeypatch.setenv(TEST_PROVIDER_ENV, _provider_script())
    runtime = _runtime_home(tmp_path)

    async def exercise() -> dict[str, Any]:
        return await _run_case(runtime, mode="pre_bind")

    payload = asyncio.run(exercise())
    assert payload["first_status"] == 200
    assert payload["first_phase"] == "unavailable"
    assert payload["cancel_calls"] == []
    assert payload["run_status"] == RunStatus.PLANNING_FAILED.value
    assert payload["terminal_artifact"] is False
    assert payload["terminal_audit"] is False
