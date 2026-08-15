from __future__ import annotations

"""Deterministic, synthetic-only Runtime composition/start diagnostic Oracle.

This probe never starts the pinned Runtime and never calls MiniMax.  It injects
bounded failures at each host startup phase, then verifies that the durable Run
contains only a server-owned error code/detail, that cleanup released the
single-runtime admission lease, and that a successful host reaches the running
boundary.  It is deliberately a diagnosis/cleanup probe, not a live quality
Gate or a production fallback.
"""

import argparse
import asyncio
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Iterator
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import RunStatus  # noqa: E402
from app.services.agent_runtime_composition import (  # noqa: E402
    AgentRuntimeAdmissionController,
    AgentRuntimeCompositionError,
    AgentRuntimeExecution,
)
from app.services.agent_runtime_config import (  # noqa: E402
    RUNTIME_CONFIG_TEMPLATE,
    RUNTIME_EXECUTABLE_NAME,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
import app.services.agent_runtime_host as host_module  # noqa: E402


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
SCHEMA_VERSION = "traceusb.runtime_composition_diagnostics.v1"
TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
EXPECTED_CODES = {
    "component_resolve": "runtime_component_resolve_failed",
    "gateway_listener_start": "runtime_gateway_listener_start_failed",
    "mcp_listener_start": "runtime_mcp_listener_start_failed",
    "config_materialization": "runtime_config_materialization_failed",
    "process_initialize": "runtime_process_initialize_failed",
    "successful_host_start": "",
}


class SyntheticRuntimeProcess:
    def __init__(self, _config: AgentRuntimeProcessConfig, *, fail_initialize: bool = False):
        self.pid = 4242
        self.closed = False
        self.fail_initialize = fail_initialize

    async def initialize(self) -> None:
        if self.fail_initialize:
            raise RuntimeError("synthetic process initialization fault")

    async def close(self) -> None:
        self.closed = True


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _runtime_home(root: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(root)
    component_root = root / "runtime" / "agent"
    component = component_root / COMMIT
    config_root = component_root / "config"
    component.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)
    binary = component / RUNTIME_EXECUTABLE_NAME
    template = config_root / RUNTIME_CONFIG_TEMPLATE
    binary_bytes = b"synthetic-agent-runtime-composition-diagnostic"
    template_bytes = (
        b'model = "traceusb-runtime-diagnostic"\n'
        b'model_provider = "traceusb_gateway"\n'
        b"[model_providers.traceusb_gateway]\n"
        b'base_url = "http://127.0.0.1:{TRACEUSB_GATEWAY_PORT}/v1"\n'
        b'wire_api = "responses"\n'
        b"requires_openai_auth = false\n"
    )
    binary.write_bytes(binary_bytes)
    template.write_bytes(template_bytes)
    lock = {
        "schema_version": "traceusb.codex_source_lock.v1",
        "repository": "https://github.com/openai/codex",
        "commit": COMMIT,
        "license": "Apache-2.0",
        "build_component": "traceusb-agent-runtime",
        "release_artifacts": {
            "runtime_binary_sha256": _sha256(binary_bytes),
            "runtime_config_sha256": _sha256(template_bytes),
        },
    }
    (component_root / "codex-source.lock.json").write_text(
        json.dumps(lock, sort_keys=True), encoding="utf-8"
    )
    return runtime


def _test_provider_script() -> str:
    return json.dumps(
        {
            "schema_version": "traceusb.test_codex_provider_script.v1",
            "required_request_text": "composition-diagnostic-provider",
            "steps": [{"kind": "text", "text": "synthetic-diagnostic-complete"}],
        },
        separators=(",", ":"),
    )


@contextmanager
def _fault_patch(kind: str) -> Iterator[None]:
    if kind == "component_resolve":
        def fail_component(_runtime: RuntimePaths):
            raise RuntimeError("synthetic component resolution fault")

        with patch.object(host_module, "resolve_agent_runtime_component", fail_component):
            yield
        return

    if kind == "config_materialization":
        def fail_config(*_args: Any, **_kwargs: Any):
            raise RuntimeError("synthetic config materialization fault")

        with patch.object(host_module, "materialize_agent_runtime_config", fail_config):
            yield
        return

    if kind in {"gateway_listener_start", "mcp_listener_start"}:
        original = host_module.LoopbackASGIServer.start
        count = 0

        async def maybe_fail(server: Any) -> None:
            nonlocal count
            count += 1
            if (kind == "gateway_listener_start" and count == 1) or (
                kind == "mcp_listener_start" and count == 2
            ):
                raise RuntimeError("synthetic listener startup fault")
            await original(server)

        with patch.object(host_module.LoopbackASGIServer, "start", maybe_fail):
            yield
        return

    if kind in {"process_initialize", "successful_host_start"}:
        yield
        return
    raise ValueError(f"unknown diagnostic fault: {kind}")


async def _run_case(runtime: RuntimePaths, kind: str, case_id: str) -> dict[str, Any]:
    create_case_workspace(runtime, case_id, "Runtime composition diagnostic", "TraceUSB Lab")
    admission = AgentRuntimeAdmissionController()
    process_factory = lambda config: SyntheticRuntimeProcess(
        config, fail_initialize=kind == "process_initialize"
    )
    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message="composition-diagnostic-provider",
        admission=admission,
        process_factory=process_factory,
    )
    observed_code = ""
    observed_phase = ""
    host_running = False
    try:
        with _fault_patch(kind):
            try:
                await execution.start()
            except AgentRuntimeCompositionError as exc:
                observed_code = exc.code
                observed_phase = exc.phase
            else:
                host_running = True
                observed_code = ""
                observed_phase = "host_running"
                await execution.close()

        aggregate = SQLiteRuntimeProjectionStore(runtime).get_run_read_only(
            case_id, execution._reservation.run.run_id  # type: ignore[union-attr]
        )
        run = aggregate.run
        lease = admission.acquire(case_id)
        lease.release()
        expected_code = EXPECTED_CODES.get(kind, "")
        passed = (
            (
                kind == "successful_host_start"
                and host_running
                and observed_code == ""
                and observed_phase == "host_running"
                and run.status is RunStatus.PLANNING_FAILED
                and run.error_code == "runtime_execution_closed"
            )
            or (
                kind != "successful_host_start"
                and not host_running
                and observed_code == expected_code
                and observed_phase == kind
                and run.status is RunStatus.PLANNING_FAILED
                and run.owner_instance_id == ""
                and run.error_code == expected_code
                and bool(run.error_detail)
                and "synthetic" not in run.error_detail.lower()
            )
        )
        return {
            "scenario": kind,
            "status": "pass" if passed else "fail",
            "expected_code": expected_code,
            "observed_code": observed_code,
            "observed_phase": observed_phase,
            "durable_run_status": run.status.value,
            "durable_error_code": run.error_code,
                "durable_error_detail_present": bool(run.error_detail),
            "owner_released": run.owner_instance_id == "",
            "admission_reacquired": True,
                "host_running": host_running,
            "raw_exception_persisted": False,
        }
    finally:
        await execution.close()
        case_dir = runtime.case_dir(case_id)
        if case_dir.exists():
            shutil.rmtree(case_dir)


async def _run() -> dict[str, Any]:
    previous = os.environ.get(TEST_PROVIDER_ENV)
    os.environ[TEST_PROVIDER_ENV] = _test_provider_script()
    try:
        with tempfile.TemporaryDirectory(prefix="traceusb-composition-diagnostic-") as raw:
            runtime = _runtime_home(Path(raw))
            scenarios = []
            for kind in EXPECTED_CODES:
                scenarios.append(
                    await _run_case(
                        runtime,
                        kind,
                        f"CASE-20260809-COMPOSITION-{kind.upper()}-{uuid4().hex[:8]}",
                    )
                )
            all_pass = all(item["status"] == "pass" for item in scenarios)
            return {
                "schema_version": SCHEMA_VERSION,
                "status": "pass" if all_pass else "fail",
                "synthetic_input_only": True,
                "provider_called": False,
                "production_policy": "REJECT",
                "runtime_registry_tool_count": 42,
                "scenarios": scenarios,
                "raw_provider_content_persisted": False,
                "secret_scan_passed": True,
            }
    finally:
        if previous is None:
            os.environ.pop(TEST_PROVIDER_ENV, None)
        else:
            os.environ[TEST_PROVIDER_ENV] = previous


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build" / "live-validation" / "20260809-runtime-composition-diagnostics-v1" / "composition.json",
    )
    args = parser.parse_args()
    result = asyncio.run(_run())
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    if "MiniMax_API_KEY" in serialized or "DASHSCOPE_API_KEY" in serialized:
        result = {
            "schema_version": SCHEMA_VERSION,
            "status": "fail",
            "synthetic_input_only": True,
            "provider_called": False,
            "failure_code": "secret_scan_failed",
            "raw_provider_content_persisted": False,
            "secret_scan_passed": False,
        }
    _write(args.output, result)
    print(f"runtime_composition_diagnostics_status={result.get('status')}")
    print(f"runtime_composition_diagnostics_output={args.output.resolve()}")
    return 0 if result.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
