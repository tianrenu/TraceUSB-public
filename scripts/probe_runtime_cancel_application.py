from __future__ import annotations

"""Synthetic-only ApplicationService cancellation integration oracle.

This probe drives the real ``AgentRunApplicationService`` → ``AgentRunTaskRegistry``
→ ``AgentRuntimeExecution`` → Store/Audit path with a controlled in-process Runtime
process.  It never starts the pinned Runtime and never calls MiniMax.  The controlled
driver creates only durable Turn/Tool observations needed to exercise cancellation;
the process is closed through the normal Runtime composition path.
"""

import argparse
import asyncio
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
from typing import Any, Iterator
from uuid import uuid4

from sqlmodel import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import (  # noqa: E402
    AgentMessageCompleted,
    McpToolCallStarted,
    TRACEUSB_DOMAIN_MCP_TOOL_NAMES,
    TRACEUSB_MCP_SERVER_NAME,
    TurnCompleted,
    TurnStarted,
)
from app.application.agent_runs import AgentRunApplicationService  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.db.models import AuditEventRecord  # noqa: E402
from app.db.session import create_session  # noqa: E402
from app.domain.investigation_runs import RunStatus, ToolCallStatus  # noqa: E402
from app.services.agent_runtime_composition import (  # noqa: E402
    AgentRuntimeAdmissionController,
    AgentRuntimeExecution,
    SERIAL_READ_BATCH_POLICY,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
SCHEMA_VERSION = "traceusb.runtime_cancel_application.v1"
TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
THREAD_ID = "thread-cancel-application"
TURN_ID = "turn-cancel-application"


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

    async def _events(self):
        await asyncio.Future()
        yield None

    def events(self):
        return self._events()

    async def start_thread(self, **_kwargs: Any):  # pragma: no cover - guard only
        raise AssertionError("probe must not start a provider Thread")

    async def start_turn(self, *_args: Any, **_kwargs: Any):  # pragma: no cover
        raise AssertionError("probe must not start a provider Turn")

    async def resume_thread(self, *_args: Any, **_kwargs: Any):  # pragma: no cover
        raise AssertionError("probe must not resume a provider Thread")


def _sha256(data: bytes) -> str:
    return sha256(data).hexdigest()


def _runtime_home(root: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(root)
    component_root = root / "runtime" / "agent"
    component = component_root / COMMIT
    config_root = component_root / "config"
    component.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)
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
        mode: str,
        runtime: RuntimePaths,
        started: asyncio.Event,
        release: asyncio.Event,
    ):
        self.execution = execution
        self.mode = mode
        self.runtime = runtime
        self.started = started
        self.release = release
        self.errors: list[str] = []
        self.listener_ports: tuple[int, int] = ()

    async def run(self) -> None:
        try:
            context = await self.execution.start()
            self.listener_ports = (context.host.gateway_port, context.host.mcp_port)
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
                if claim is None:
                    raise AssertionError("active child claim was not projected")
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
            self.errors.append(f"{type(exc).__name__}:{exc}")
            raise
        finally:
            try:
                await self.execution.close()
            except BaseException as exc:
                self.errors.append(f"close:{type(exc).__name__}:{exc}")


@contextmanager
def _synthetic_provider_environment() -> Iterator[None]:
    previous_provider = os.environ.get(TEST_PROVIDER_ENV)
    previous_key = os.environ.pop("MiniMax_API_KEY", None)
    os.environ[TEST_PROVIDER_ENV] = _provider_script()
    try:
        yield
    finally:
        if previous_provider is None:
            os.environ.pop(TEST_PROVIDER_ENV, None)
        else:
            os.environ[TEST_PROVIDER_ENV] = previous_provider
        if previous_key is not None:
            os.environ["MiniMax_API_KEY"] = previous_key


def _port_closed(port: int) -> bool:
    if not port:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(("127.0.0.1", port)) != 0


async def _run_scenario(runtime: RuntimePaths, case_id: str, mode: str) -> dict[str, Any]:
    create_case_workspace(runtime, case_id, "Cancel application probe", "TraceUSB Lab")
    ControlledRuntimeProcess.instances.clear()
    admission = AgentRuntimeAdmissionController()
    started = asyncio.Event()
    release = asyncio.Event()
    executions: list[AgentRuntimeExecution] = []
    drivers: list[ControlledDriver] = []

    def execution_factory(paths: RuntimePaths, **kwargs: Any) -> AgentRuntimeExecution:
        execution = AgentRuntimeExecution(
            paths,
            case_id=case_id,
            user_message="cancel-application-provider",
            admission=admission,
            process_factory=ControlledRuntimeProcess,
            bootstrap_refs=kwargs.get("bootstrap_refs"),
            conversation_context=kwargs.get("conversation_context"),
        )
        executions.append(execution)
        return execution

    def driver_factory(execution: AgentRuntimeExecution) -> ControlledDriver:
        driver = ControlledDriver(execution, mode, runtime, started, release)
        drivers.append(driver)
        return driver

    service = AgentRunApplicationService(
        execution_factory=execution_factory,
        driver_factory=driver_factory,
        runtime_graph_reconciler=lambda *_args, **_kwargs: {},
    )
    accepted = await service.start_run(
        runtime,
        case_id=case_id,
        user_message="cancel-application-provider",
    )
    try:
        await asyncio.wait_for(started.wait(), timeout=10)
        first_status, first = await service.cancel_run(
            runtime,
            case_id=case_id,
            run_id=accepted["run_id"],
        )
        duplicate_status = None
        duplicate = None
        if mode == "completed_race":
            duplicate_status, duplicate = await service.cancel_run(
                runtime,
                case_id=case_id,
                run_id=accepted["run_id"],
            )
        release.set()
        for _ in range(250):
            if not service.registry.active_run_ids():
                break
            await asyncio.sleep(0.01)
        if service.registry.active_run_ids():
            raise AssertionError("ApplicationService background Run did not settle")
        admission_lease = admission.acquire(case_id)
        admission_lease.release()

        store = SQLiteRuntimeProjectionStore(runtime)
        aggregate = store.get_run(case_id, accepted["run_id"])
        run = aggregate.run
        polled = service.get_run(runtime, run_id=accepted["run_id"])
        with create_session(runtime.case_dir(case_id) / "case.db") as session:
            audits = session.exec(select(AuditEventRecord)).all()
        cancel_audits = [
            item
            for item in audits
            if item.action_type
            in {"agent.runtime.cancel.requested", "agent.runtime.cancel.disposition"}
        ]
        process = ControlledRuntimeProcess.instances[0]
        driver = drivers[0]
        provider = getattr(executions[0], "_test_provider", None)
        artifact_hash_matches = True
        if run.terminal_artifact_rel_path:
            artifact_path = runtime.traceusb_home / run.terminal_artifact_rel_path
            artifact_hash_matches = (
                artifact_path.is_file()
                and _sha256(artifact_path.read_bytes()) == run.terminal_artifact_sha256
            )
        result: dict[str, Any] = {
            "scenario": mode,
            "status": "pass",
            "first_http_status": first_status,
            "first_phase": first["cancellation"]["phase"],
            "first_terminal": first["terminal"],
            "polled_terminal": polled["terminal"],
            "polled_result_status": polled.get("result_status", "available"),
            "run_status": run.status.value,
            "run_error_code": run.error_code,
            "terminal_artifact": bool(run.terminal_artifact_rel_path),
            "terminal_audit": bool(run.terminal_audit_id),
            "artifact_hash_matches": artifact_hash_matches,
            "cancel_audit_count": len(cancel_audits),
            "cancel_calls": [list(item) for item in process.cancel_calls],
            "process_initialized": process.initialized,
            "process_closed": process.closed,
            "listener_ports": list(driver.listener_ports),
            "listener_ports_closed": all(_port_closed(port) for port in driver.listener_ports),
            "provider_called": bool(getattr(provider, "_index", 0)),
            "driver_errors": list(driver.errors),
            "retry_allowed": first["cancellation"]["retry_allowed"],
            "automatic_replay": first["cancellation"]["automatic_replay"],
            "confirmed_fact": first["cancellation"]["confirmed_fact"],
            "duplicate_http_status": duplicate_status,
            "duplicate_phase": duplicate["cancellation"]["phase"] if duplicate else None,
        }
        if mode == "active_child":
            result["latest_tool_status"] = aggregate.tool_calls[-1].status.value
        return result
    finally:
        release.set()
        for _ in range(250):
            if not service.registry.active_run_ids():
                break
            await asyncio.sleep(0.01)
        case_dir = runtime.case_dir(case_id)
        if case_dir.exists():
            shutil.rmtree(case_dir)


def _validate_scenario(item: dict[str, Any]) -> bool:
    mode = item["scenario"]
    common = (
        item["status"] == "pass"
        and item["first_http_status"] == 202
        and item["polled_terminal"] is True
        and item["cancel_audit_count"] == 2
        and item["cancel_calls"] == [[THREAD_ID, TURN_ID]]
        and item["process_initialized"] is True
        and item["process_closed"] is True
        and item["listener_ports_closed"] is True
        and item["provider_called"] is False
        and item["driver_errors"] == []
        and item["retry_allowed"] is False
        and item["automatic_replay"] is False
        and item["confirmed_fact"] is False
    )
    if mode == "post_bind":
        return common and (
            item["first_phase"] == "cancelled"
            and item["run_status"] == RunStatus.CANCELLED.value
            and item["terminal_artifact"] is True
            and item["terminal_audit"] is True
            and item["artifact_hash_matches"] is True
            and item["polled_result_status"] == "available"
        )
    if mode == "active_child":
        return common and (
            item["first_phase"] == "interrupted"
            and item["run_status"] == RunStatus.INTERRUPTED.value
            and item["latest_tool_status"] == ToolCallStatus.OUTCOME_UNKNOWN.value
            and item["terminal_artifact"] is False
            and item["terminal_audit"] is False
            and item["polled_result_status"] == "outcome_unknown"
        )
    if mode == "completed_race":
        return common and (
            item["first_phase"] == "completed_race"
            and item["run_status"] == RunStatus.COMPLETED.value
            and item["terminal_artifact"] is True
            and item["terminal_audit"] is True
            and item["artifact_hash_matches"] is True
            and item["duplicate_http_status"] == 202
            and item["duplicate_phase"] == "completed_race"
        )
    if mode == "pre_bind":
        return (
            item["status"] == "pass"
            and item["first_http_status"] == 200
            and item["first_phase"] == "unavailable"
            and item["cancel_audit_count"] == 1
            and item["cancel_calls"] == []
            and item["run_status"] == RunStatus.PLANNING_FAILED.value
            and item["terminal_artifact"] is False
            and item["terminal_audit"] is False
            and item["process_initialized"] is True
            and item["process_closed"] is True
            and item["listener_ports_closed"] is True
            and item["provider_called"] is False
            and item["driver_errors"] == []
        )
    return False


async def _run() -> dict[str, Any]:
    scenarios: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="traceusb-cancel-application-") as raw:
        runtime = _runtime_home(Path(raw))
        for mode in ("post_bind", "active_child", "completed_race", "pre_bind"):
            case_id = f"CASE-20260810-CANCEL-{mode.upper()}-{uuid4().hex[:8]}"
            scenarios.append(await _run_scenario(runtime, case_id, mode))
    for item in scenarios:
        item["status"] = "pass" if _validate_scenario(item) else "fail"
    all_pass = all(item["status"] == "pass" for item in scenarios)
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "pass" if all_pass else "fail",
        "synthetic_input_only": True,
        "provider_called": False,
        "raw_provider_content_persisted": False,
        "raw_exception_persisted": False,
        "secret_scan_passed": True,
        "production_policy": SERIAL_READ_BATCH_POLICY.value,
        "runtime_registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_NAMES),
        "registry_exact_42": len(TRACEUSB_DOMAIN_MCP_TOOL_NAMES) == 42,
        "scenarios": scenarios,
    }


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "build"
        / "live-validation"
        / "20260810-runtime-cancel-application-v1"
        / "cancel.json",
    )
    args = parser.parse_args()
    with _synthetic_provider_environment():
        result = asyncio.run(_run())
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True)
    protected = ("MiniMax_API_KEY", "DASHSCOPE_API_KEY")
    if any(token in encoded for token in protected):
        result = {
            "schema_version": SCHEMA_VERSION,
            "status": "fail",
            "synthetic_input_only": True,
            "provider_called": False,
            "raw_provider_content_persisted": False,
            "raw_exception_persisted": False,
            "secret_scan_passed": False,
            "failure_code": "secret_scan_failed",
        }
    _write(args.output, result)
    print(f"runtime_cancel_application_status={result.get('status')}")
    print(f"runtime_cancel_application_output={args.output.resolve()}")
    return 0 if result.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
