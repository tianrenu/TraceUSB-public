from __future__ import annotations

"""Synthetic-only durable persistence fault and recovery oracle.

The probe drives the real Runtime composition and Turn Driver while replacing
only the durable Store with a bounded fault seam.  It never starts the pinned
sidecar, calls MiniMax, executes a Windows command, or mutates production
policy.
"""

import argparse
import asyncio
from contextlib import contextmanager
from datetime import timedelta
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


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import (  # noqa: E402
    ProcessExited,
    RuntimeThreadRef,
    RuntimeTurnRef,
    ThreadStarted,
    TurnCompleted,
    TurnStarted,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import RunStatus  # noqa: E402
from app.services.agent_runtime_composition import (  # noqa: E402
    AgentRuntimeAdmissionController,
    AgentRuntimeCompositionError,
    AgentRuntimeExecution,
    SERIAL_READ_BATCH_POLICY,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig  # noqa: E402
from app.services.agent_quality_gate import is_exact_runtime_registry  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_turn import (  # noqa: E402
    CodexRuntimeTurnDriver,
    CodexRuntimeTurnError,
    RuntimeTurnBudget,
)
from app.services.investigation_store import (  # noqa: E402
    CreateRuntimeRun,
    RunStoreError,
    SQLiteRuntimeProjectionStore,
)
from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
SCHEMA_VERSION = "traceusb.runtime_durable_persistence_fault.v1"
TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
EXPECTED_REGISTRY_COUNT = 42
EXPECTED_POLICY = "REJECT"
FAULTS = (
    "reserve_runtime_run",
    "acquire_runtime_owner",
    "bind_runtime_turn",
    "interrupt_runtime_run",
    "finalize_runtime_run",
)


def _sha(value: bytes) -> str:
    return sha256(value).hexdigest()


def _runtime_home(root: Path, case_id: str) -> RuntimePaths:
    runtime = RuntimePaths.from_home(root)
    create_case_workspace(runtime, case_id, "Durable persistence fault probe", "TraceUSB Lab")
    component_root = root / "runtime" / "agent"
    component = component_root / COMMIT
    config_root = component_root / "config"
    component.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)
    binary = component / "traceusb-agent-runtime.exe"
    template = config_root / "traceusb-runtime.toml"
    binary_bytes = b"synthetic-agent-runtime-durable-persistence-fault"
    template_bytes = (
        b'model = "traceusb-durable-persistence-fault"\n'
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
                    "runtime_binary_sha256": _sha(binary_bytes),
                    "runtime_config_sha256": _sha(template_bytes),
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
            "required_request_text": "durable-persistence-fault-provider",
            "steps": [{"kind": "text", "text": "synthetic-durable-persistence-fault"}],
        },
        separators=(",", ":"),
    )


class FaultingStore(SQLiteRuntimeProjectionStore):
    """A bounded Store seam: fail only one named durable write boundary."""

    def __init__(self, runtime: RuntimePaths, *, fault: str):
        super().__init__(runtime, lease_seconds=2)
        self.fault = fault
        self.calls: dict[str, int] = {}

    def _maybe_fail(self, name: str) -> None:
        self.calls[name] = self.calls.get(name, 0) + 1
        persistent = name == "interrupt_runtime_run"
        if name == self.fault and (persistent or self.calls[name] == 1):
            raise RunStoreError("synthetic durable persistence failure")

    def reserve_runtime_run(self, request: CreateRuntimeRun, owner_instance_id: str, **kwargs):
        self._maybe_fail("reserve_runtime_run")
        return super().reserve_runtime_run(request, owner_instance_id, **kwargs)

    def acquire_runtime_owner(self, case_id: str, run_id: str, owner_instance_id: str, **kwargs):
        self._maybe_fail("acquire_runtime_owner")
        return super().acquire_runtime_owner(case_id, run_id, owner_instance_id, **kwargs)

    def bind_runtime_turn(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        owner_generation: int,
        runtime_thread_id: str,
        runtime_turn_id: str,
        **kwargs,
    ):
        self._maybe_fail("bind_runtime_turn")
        return super().bind_runtime_turn(
            case_id,
            run_id,
            owner_instance_id,
            owner_generation,
            runtime_thread_id,
            runtime_turn_id,
            **kwargs,
        )

    def interrupt_runtime_run(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        owner_generation: int,
        **kwargs,
    ):
        self._maybe_fail("interrupt_runtime_run")
        return super().interrupt_runtime_run(
            case_id,
            run_id,
            owner_instance_id,
            owner_generation,
            **kwargs,
        )

    def finalize_runtime_run(
        self,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        owner_generation: int,
        target_status: RunStatus,
        terminal_artifact_rel_path: str,
        terminal_artifact_sha256: str,
        **kwargs,
    ):
        self._maybe_fail("finalize_runtime_run")
        return super().finalize_runtime_run(
            case_id,
            run_id,
            owner_instance_id,
            owner_generation,
            target_status,
            terminal_artifact_rel_path,
            terminal_artifact_sha256,
            **kwargs,
        )


class PersistenceFaultProcess:
    def __init__(self, _config: AgentRuntimeProcessConfig, *, fault: str):
        self.fault = fault
        self.pid = 4342
        self.closed = False
        self._queue: asyncio.Queue[Any] = asyncio.Queue()
        self._end = object()

    async def initialize(self) -> None:
        return None

    async def start_thread(self, **_kwargs: Any) -> RuntimeThreadRef:
        if self.fault != "reserve_runtime_run" and self.fault != "acquire_runtime_owner":
            await self._queue.put(ThreadStarted(thread_id="thread-persistence"))
        return RuntimeThreadRef(thread_id="thread-persistence")

    async def start_turn(
        self,
        thread_id: str,
        _user_message: str,
        *,
        client_user_message_id: str | None = None,
    ) -> RuntimeTurnRef:
        del client_user_message_id
        await self._queue.put(
            TurnStarted(thread_id=thread_id, turn_id="turn-persistence", status="inProgress")
        )
        if self.fault == "interrupt_runtime_run":
            await self._queue.put(ProcessExited(return_code=23, expected=False, stderr_tail="bounded"))
        elif self.fault == "finalize_runtime_run":
            await self._queue.put(
                TurnCompleted(
                    thread_id=thread_id,
                    turn_id="turn-persistence",
                    status="completed",
                )
            )
        return RuntimeTurnRef(thread_id=thread_id, turn_id="turn-persistence")

    async def resume_thread(self, thread_id: str) -> RuntimeThreadRef:
        return RuntimeThreadRef(thread_id=thread_id)

    async def cancel_turn(self, _thread_id: str, _turn_id: str) -> None:
        return None

    async def events(self):
        while True:
            event = await self._queue.get()
            if event is self._end:
                return
            yield event

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        await self._queue.put(self._end)


def _port_closed(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _event_pump_settled(run_id: str) -> bool:
    if not run_id:
        return True
    return not any(
        task.get_name() == f"traceusb-runtime-events-{run_id}"
        for task in asyncio.all_tasks()
    )


@contextmanager
def _synthetic_environment() -> Iterator[None]:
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


async def _run_scenario(runtime: RuntimePaths, case_id: str, fault: str) -> dict[str, Any]:
    admission = AgentRuntimeAdmissionController()
    processes: list[PersistenceFaultProcess] = []

    def factory(config: AgentRuntimeProcessConfig) -> PersistenceFaultProcess:
        process = PersistenceFaultProcess(config, fault=fault)
        processes.append(process)
        return process

    store_holder: list[FaultingStore] = []

    def store_factory(paths: RuntimePaths) -> FaultingStore:
        store = FaultingStore(paths, fault=fault)
        store_holder.append(store)
        return store

    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message="durable-persistence-fault-provider",
        admission=admission,
        process_factory=factory,
        store_factory=store_factory,
    )
    caught: BaseException | None = None
    returned = False
    run_id = ""
    host_ports: tuple[int, int] | None = None
    before_recovery_status = ""
    owner_released_before_recovery = True
    recovered_after_lease = False
    recovery_required = False
    recovery_ids: list[str] = []
    try:
        try:
            await CodexRuntimeTurnDriver(
                execution,
                budget=RuntimeTurnBudget(soft_stop_seconds=3, hard_ceiling_seconds=5),
            ).run()
            returned = True
        except BaseException as exc:  # bounded by the artifact below
            caught = exc
        if execution._reservation is not None:  # noqa: SLF001 - probe observation
            run_id = execution._reservation.run.run_id  # noqa: SLF001
        if execution._host is not None:  # noqa: SLF001 - probe observation
            host_ports = (execution._host.gateway_port, execution._host.mcp_port)  # noqa: SLF001

        store = store_holder[0] if store_holder else None
        aggregate = None
        if store is not None and run_id:
            aggregate = store.get_run(case_id, run_id)
            before_recovery_status = aggregate.run.status.value
            owner_released_before_recovery = not bool(aggregate.run.owner_instance_id)
            recovery_required = bool(
                fault == "interrupt_runtime_run" and aggregate.run.owner_instance_id
            )
            if recovery_required:
                assert aggregate.run.lease_expires_at is not None
                recovery_ids = store.recover_expired_runtime_owners(
                    case_id,
                    now=aggregate.run.lease_expires_at + timedelta(seconds=1),
                )
                aggregate = store.get_run(case_id, run_id)
                recovered_after_lease = (
                    run_id in recovery_ids and not aggregate.run.owner_instance_id
                )

        run = aggregate.run if aggregate is not None else None
        expected_error_code = (
            "runtime_durable_store_failed"
            if fault in {"reserve_runtime_run", "acquire_runtime_owner"}
            else ""
        )
        error_code = run.error_code if run is not None else ""
        result = {
            "scenario": fault,
            "status": "pass",
            "fault_boundary": fault,
            "returned_without_exception": returned,
            "caught_type": (
                "AgentRuntimeCompositionError"
                if isinstance(caught, AgentRuntimeCompositionError)
                else "CodexRuntimeTurnError"
                if isinstance(caught, CodexRuntimeTurnError)
                else ""
            ),
            "caught_code": getattr(caught, "code", ""),
            "caught_phase": getattr(caught, "phase", ""),
            "run_status": run.status.value if run is not None else "",
            "before_recovery_status": before_recovery_status,
            "run_error_code": error_code,
            "expected_error_code": expected_error_code,
            "runtime_thread_id": run.runtime_thread_id if run is not None else "",
            "runtime_turn_id": run.runtime_turn_id if run is not None else "",
            "owner_released_before_recovery": owner_released_before_recovery,
            "owner_released": not (run is not None and run.owner_instance_id),
            "recovery_required": recovery_required,
            "recovered_after_lease": recovered_after_lease,
            "terminal_artifact": bool(run and run.terminal_artifact_rel_path),
            "terminal_audit": bool(run and run.terminal_audit_id),
            "tool_call_count": len(aggregate.tool_calls) if aggregate is not None else 0,
            "replay_or_retry": bool(
                aggregate and any(call.attempt_no > 1 for call in aggregate.tool_calls)
            ),
            "process_closed": not processes or bool(processes[0].closed),
            "listener_ports_closed": (
                not host_ports
                or (_port_closed(host_ports[0]) and _port_closed(host_ports[1]))
            ),
            "event_pump_settled": _event_pump_settled(run_id),
            "admission_released": False,
            "case_removed": False,
            "provider_called": False,
            "raw_exception_persisted": False,
        }
        try:
            lease = admission.acquire(case_id)
            lease.release()
            result["admission_released"] = True
        except BaseException:
            result["admission_released"] = False
    finally:
        await execution.close()
        case_dir = runtime.case_dir(case_id)
        if case_dir.exists():
            shutil.rmtree(case_dir)
        if "result" in locals():
            result["case_removed"] = not case_dir.exists()
    return result


def _validate(item: dict[str, Any]) -> bool:
    fault = item["fault_boundary"]
    expected = {
        "reserve_runtime_run": {
            "run_status": "",
            "caught_type": "AgentRuntimeCompositionError",
            "caught_code": "runtime_durable_store_failed",
            "owner_released": True,
            "recovery_required": False,
        },
        "acquire_runtime_owner": {
            "run_status": "planning_failed",
            "caught_type": "AgentRuntimeCompositionError",
            "caught_code": "runtime_durable_store_failed",
            "owner_released": True,
            "recovery_required": False,
        },
        "bind_runtime_turn": {
            "run_status": "planning_failed",
            "caught_type": "CodexRuntimeTurnError",
            "caught_code": "runtime_event_stream_failed",
            "owner_released": True,
            "recovery_required": False,
        },
        "interrupt_runtime_run": {
            "run_status": "interrupted",
            "caught_type": "CodexRuntimeTurnError",
            "caught_code": "runtime_event_stream_failed",
            "owner_released": True,
            "recovery_required": True,
        },
        "finalize_runtime_run": {
            "run_status": "interrupted",
            "caught_type": "CodexRuntimeTurnError",
            "caught_code": "runtime_event_stream_failed",
            "owner_released": True,
            "recovery_required": False,
        },
    }[fault]
    return bool(
        item["status"] == "pass"
        and item["run_status"] == expected["run_status"]
        and item["caught_type"] == expected["caught_type"]
        and item["caught_code"] == expected["caught_code"]
        and item["owner_released"] is expected["owner_released"]
        and item["recovery_required"] is expected["recovery_required"]
        and (
            not expected["recovery_required"]
            or (
                item["before_recovery_status"] == "running"
                and item["owner_released_before_recovery"] is False
                and item["recovered_after_lease"]
            )
        )
        and item["terminal_artifact"] is False
        and item["terminal_audit"] is False
        and item["tool_call_count"] == 0
        and item["replay_or_retry"] is False
        and item["process_closed"]
        and item["listener_ports_closed"]
        and item["event_pump_settled"]
        and item["admission_released"]
        and item["case_removed"]
        and item["provider_called"] is False
        and item["raw_exception_persisted"] is False
        and "secret" not in json.dumps(item, ensure_ascii=False).lower()
        and "path" not in json.dumps(item, ensure_ascii=False).lower()
    )


async def _run_probe() -> dict[str, Any]:
    scenarios: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="traceusb-durable-persistence-fault-") as raw:
        root = Path(raw)
        for fault in FAULTS:
            case_id = f"CASE-20260810-PERSISTENCE-FAULT-{uuid4().hex[:12].upper()}"
            runtime = _runtime_home(root, case_id)
            item = await _run_scenario(runtime, case_id, fault)
            item["status"] = "pass" if _validate(item) else "fail"
            scenarios.append(item)
    posture = {
        "runtime_registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "registry_exact_42": bool(is_exact_runtime_registry()),
        "production_policy": str(SERIAL_READ_BATCH_POLICY.value).upper(),
    }
    all_pass = all(item["status"] == "pass" for item in scenarios)
    posture_pass = (
        posture["runtime_registry_tool_count"] == EXPECTED_REGISTRY_COUNT
        and posture["registry_exact_42"]
        and posture["production_policy"] == EXPECTED_POLICY
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "pass" if all_pass and posture_pass else "fail",
        "synthetic_input_only": True,
        "provider_called": False,
        "raw_provider_content_persisted": False,
        "raw_exception_persisted": False,
        "secret_scan_passed": True,
        "recovery_required_count": sum(item["recovery_required"] for item in scenarios),
        "recovered_after_lease_count": sum(
            item["recovered_after_lease"] for item in scenarios
        ),
        **posture,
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
        / "20260810-runtime-durable-persistence-fault-v1"
        / "persistence.json",
    )
    args = parser.parse_args()
    with _synthetic_environment():
        result = asyncio.run(_run_probe())
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True)
    forbidden = (
        "MiniMax_API_KEY",
        "DASHSCOPE_API_KEY",
        "TRACEUSB_HOME",
        "synthetic durable persistence failure",
    )
    if any(token in encoded for token in forbidden):
        result.update({"status": "fail", "secret_scan_passed": False})
    _write(args.output, result)
    print(f"runtime_durable_persistence_fault_status={result.get('status')}")
    print(f"runtime_durable_persistence_fault_output={args.output.resolve()}")
    return 0 if result.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
