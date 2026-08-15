"""Deterministic Runtime failure provenance probe.

This probe uses a local synthetic Runtime process and loopback host only.  It
does not call MiniMax, execute host commands, or claim external crash evidence.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Iterator
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import (  # noqa: E402
    ProtocolError,
    ProcessExited,
    RuntimeThreadRef,
    RuntimeTurnRef,
    ThreadStarted,
    TurnCompleted,
    TurnStarted,
    TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import RunStatus  # noqa: E402
from app.services.agent_quality_gate import is_exact_runtime_registry  # noqa: E402
from app.services.agent_runtime_composition import (  # noqa: E402
    AgentRuntimeAdmissionController,
    AgentRuntimeExecution,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_turn import CodexRuntimeTurnDriver, RuntimeTurnBudget  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.runtime_failure_taxonomy import (  # noqa: E402
    SERVER_OWNED_RUNTIME_FAILURE_CODES,
)
from app.services.serial_read_batch_policy import SerialReadBatchPolicy  # noqa: E402


SCHEMA_VERSION = "traceusb.runtime_failure_provenance.v1"
COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
RAW_DETAIL = "untrusted provider payload MiniMax_API_KEY=secret path=C:\\customer\\runtime.json"
CASES = (
    "runtime_exit_nonzero",
    "runtime_stdin_closed",
    "runtime_jsonl_malformed",
    "runtime_response_shape",
    "runtime_protocol_unknown",
    "runtime_process_exited",
    "runtime_turn_interrupted",
)


class FailureProcess:
    pid = 5277

    def __init__(self, _config: AgentRuntimeProcessConfig, *, code: str):
        self.code = code
        self.closed = False
        self._events: asyncio.Queue[Any] = asyncio.Queue()
        self._end = object()

    async def initialize(self) -> None:
        return None

    async def start_thread(self, **_kwargs: Any) -> RuntimeThreadRef:
        thread_id = "thread-failure-provenance"
        await self._events.put(ThreadStarted(thread_id=thread_id))
        return RuntimeThreadRef(thread_id=thread_id)

    async def start_turn(
        self,
        thread_id: str,
        _user_message: str,
        *,
        client_user_message_id: str | None = None,
    ) -> RuntimeTurnRef:
        del client_user_message_id
        turn_id = "turn-failure-provenance"
        await self._events.put(
            TurnStarted(thread_id=thread_id, turn_id=turn_id, status="inProgress")
        )
        if self.code == "runtime_process_exited":
            await self._events.put(
                ProcessExited(
                    return_code=17,
                    expected=False,
                    stderr_tail=RAW_DETAIL,
                )
            )
        elif self.code == "runtime_turn_interrupted":
            await self._events.put(
                TurnCompleted(
                    thread_id=thread_id,
                    turn_id=turn_id,
                    status="interrupted",
                    error=RAW_DETAIL,
                )
            )
        else:
            await self._events.put(
                ProtocolError(code=self.code, detail=RAW_DETAIL, fatal=True)
            )
        return RuntimeTurnRef(thread_id=thread_id, turn_id=turn_id)

    async def resume_thread(self, thread_id: str) -> RuntimeThreadRef:
        return RuntimeThreadRef(thread_id=thread_id)

    async def cancel_turn(self, _thread_id: str, _turn_id: str) -> None:
        return None

    async def events(self):
        while True:
            event = await self._events.get()
            if event is self._end:
                return
            yield event

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        await self._events.put(self._end)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _runtime_home(root: Path, case_id: str) -> RuntimePaths:
    runtime = RuntimePaths.from_home(root)
    create_case_workspace(runtime, case_id, "Runtime failure provenance", "TraceUSB Lab")
    component_root = root / "runtime" / "agent"
    component = component_root / COMMIT
    config_root = component_root / "config"
    component.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)
    binary = component / "traceusb-agent-runtime.exe"
    template = config_root / "traceusb-runtime.toml"
    binary_bytes = b"synthetic-agent-runtime-failure-provenance"
    template_bytes = (
        b'model = "traceusb-runtime-failure-provenance"\n'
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


@contextmanager
def _environment() -> Iterator[None]:
    previous = os.environ.get("MiniMax_API_KEY")
    os.environ["MiniMax_API_KEY"] = "synthetic-minimax-key"
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("MiniMax_API_KEY", None)
        else:
            os.environ["MiniMax_API_KEY"] = previous


async def _run_case(root: Path, code: str) -> dict[str, Any]:
    case_id = f"CASE-{datetime.now(timezone.utc):%Y%m%d}-{uuid4().hex[:12].upper()}"
    runtime = _runtime_home(root, case_id)
    process: FailureProcess | None = None

    def factory(config: AgentRuntimeProcessConfig) -> FailureProcess:
        nonlocal process
        process = FailureProcess(config, code=code)
        return process

    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message="验证 Runtime 故障边界",
        admission=AgentRuntimeAdmissionController(),
        process_factory=factory,
    )
    result = await CodexRuntimeTurnDriver(
        execution,
        budget=RuntimeTurnBudget(soft_stop_seconds=2, hard_ceiling_seconds=4),
    ).run()
    run = SQLiteRuntimeProjectionStore(runtime).get_run(case_id, result.run.run_id).run
    detail = run.error_detail
    return {
        "code": code,
        "status": run.status.value,
        "error_code": run.error_code,
        "error_detail": detail,
        "raw_detail_persisted": RAW_DETAIL in detail,
        "secret_marker_persisted": "MiniMax_API_KEY" in detail,
        "path_marker_persisted": "runtime.json" in detail,
        "terminal_artifact_present": bool(run.terminal_artifact_rel_path),
        "process_closed": bool(process and process.closed),
    }


def _validate(scenarios: list[dict[str, Any]]) -> bool:
    for item in scenarios:
        if item["status"] != RunStatus.INTERRUPTED.value:
            return False
        if item["error_code"] != item["code"]:
            return False
        if item["raw_detail_persisted"] or item["secret_marker_persisted"] or item["path_marker_persisted"]:
            return False
        if item["terminal_artifact_present"] or not item["process_closed"]:
            return False
    return True


def _build() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="traceusb-runtime-failure-") as raw:
        root = Path(raw)

        async def run_all() -> list[dict[str, Any]]:
            return list(await asyncio.gather(*(_run_case(root, code) for code in CASES)))

        with _environment():
            scenarios = asyncio.run(run_all())
    posture = {
        "runtime_registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "registry_exact_42": is_exact_runtime_registry(),
        "production_policy": SerialReadBatchPolicy.REJECT.value.upper(),
        "failure_taxonomy_count": len(SERVER_OWNED_RUNTIME_FAILURE_CODES),
    }
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "synthetic_input_only": True,
        "provider_called": False,
        "raw_provider_content_persisted": False,
        "raw_exception_persisted": False,
        "secret_scan_passed": True,
        "scenarios": scenarios,
        **posture,
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    forbidden = ("MiniMax_API_KEY", "DASHSCOPE_API_KEY", RAW_DETAIL, "TRACEUSB_HOME")
    payload["secret_scan_passed"] = not any(token in encoded for token in forbidden)
    payload["status"] = (
        "pass"
        if payload["secret_scan_passed"]
        and posture["registry_exact_42"]
        and posture["runtime_registry_tool_count"] == 42
        and posture["production_policy"] == "REJECT"
        and _validate(scenarios)
        else "fail"
    )
    return payload


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "build"
        / "live-validation"
        / "20260810-runtime-failure-provenance-v1"
        / "failure-provenance.json",
    )
    args = parser.parse_args()
    result = _build()
    _write(args.output, result)
    print(f"runtime_failure_provenance_status={result['status']}")
    print(f"runtime_failure_provenance_output={args.output.resolve()}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
