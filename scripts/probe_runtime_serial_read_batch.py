from __future__ import annotations

"""Deterministic pinned-runtime preflight for a two-call read-only Responses batch.

This probe bypasses the production MiniMax Gateway on purpose.  The fake Responses
server emits one response containing two TraceUSB read ToolCalls so that the pinned
Codex-derived Runtime and the existing MCP/durable boundary can be observed before
any Gateway compatibility mode is enabled.
"""

import argparse
from io import BytesIO
import json
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import uuid4
from datetime import datetime, timezone

import uvicorn


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for path in (BACKEND, SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.api.internal_agent_mcp import create_internal_agent_mcp_app  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    CreateRuntimeRun,
    RunStatus,
    ToolCallStatus,
)
from app.services.agent_mcp_sessions import AgentMcpSessionRegistry  # noqa: E402
from app.services.agent_mcp_tools import AgentMcpToolBridge  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.investigation_store import (  # noqa: E402
    SQLiteRuntimeProjectionStore,
)
from app.services.investigation_tools import InvestigationToolRegistry  # noqa: E402
from app.services.runtime_event_projector import RuntimeEventProjector  # noqa: E402
from app.application.agent_runtime import (  # noqa: E402
    TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
    parse_runtime_notification,
)

from check_agent_mcp_runtime_bridge import (  # noqa: E402
    RUNTIME_INSTANCE_ID,
    _free_loopback_port,
    _materialize_config,
    _read_json_until,
    _redact_probe_secret,
    _sanitized_environment,
    _send_json,
    _sse_event,
    _start_output_reader,
    _wait_for_server,
)


PROBE_GOAL = "Run two read-only TraceUSB status checks in the supplied order and finish."
CALLS = (
    ("serial-read-call-1", "case_status_read", {}),
    ("serial-read-call-2", "case_status_read", {}),
)


class _Capture:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []

    def append(self, body: dict[str, Any]) -> int:
        with self.lock:
            self.requests.append(body)
            return len(self.requests)


class _McpCapture:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.methods: list[str] = []
        self.calls: list[dict[str, Any]] = []

    def method(self, name: str) -> None:
        with self.lock:
            self.methods.append(name)

    def request(self, name: str, params: dict[str, Any]) -> None:
        if name != "tools/call":
            return
        with self.lock:
            self.calls.append(json.loads(json.dumps(params, ensure_ascii=False)))


class _TrackingBridge(AgentMcpToolBridge):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._tracking_lock = threading.Lock()
        self.active_calls = 0
        self.max_in_flight = 0
        self.completed_call_ids: list[str] = []

    def call_tool(self, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        with self._tracking_lock:
            self.active_calls += 1
            self.max_in_flight = max(self.max_in_flight, self.active_calls)
        try:
            result = super().call_tool(*args, **kwargs)
            runtime_metadata = kwargs.get("runtime_metadata")
            call_id = (
                runtime_metadata.get("traceusb/runtimeCallId")
                if isinstance(runtime_metadata, dict)
                else None
            )
            if isinstance(call_id, str):
                with self._tracking_lock:
                    self.completed_call_ids.append(call_id)
            return result
        finally:
            with self._tracking_lock:
                self.active_calls -= 1


def _batch_response(response_id: str) -> bytes:
    events: list[dict[str, Any]] = [
        {"type": "response.created", "response": {"id": response_id}},
    ]
    for call_id, tool_name, arguments in CALLS:
        events.append(
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "function_call",
                    "id": f"fc-{call_id}",
                    "namespace": "mcp__traceusb",
                    "name": tool_name,
                    "arguments": json.dumps(arguments, separators=(",", ":")),
                    "call_id": call_id,
                },
            }
        )
    events.append(
        {
            "type": "response.completed",
            "response": {
                "id": response_id,
                "end_turn": False,
                "usage": {
                    "input_tokens": 0,
                    "input_tokens_details": None,
                    "output_tokens": 0,
                    "output_tokens_details": None,
                    "total_tokens": 0,
                },
            },
        }
    )
    return "".join(_sse_event(event) for event in events).encode("utf-8")


def _completed_response(response_id: str) -> bytes:
    events = [
        {"type": "response.created", "response": {"id": response_id}},
        {
            "type": "response.output_item.done",
            "item": {
                "type": "message",
                "role": "assistant",
                "id": f"message-{response_id}",
                "content": [{"type": "output_text", "text": "serial batch complete"}],
            },
        },
        {
            "type": "response.completed",
            "response": {
                "id": response_id,
                "end_turn": True,
                "usage": {
                    "input_tokens": 0,
                    "input_tokens_details": None,
                    "output_tokens": 0,
                    "output_tokens_details": None,
                    "total_tokens": 0,
                },
            },
        },
    ]
    return "".join(_sse_event(event) for event in events).encode("utf-8")


def _gateway_handler(capture: _Capture):
    class Handler(BaseHTTPRequestHandler):
        server_version = "TraceUSBSerialReadBatchProbe/1"

        def do_POST(self) -> None:  # noqa: N802
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
                self.send_error(400)
                return
            request_number = capture.append(body)
            payload = (
                _batch_response("serial-response-1")
                if request_number == 1
                else _completed_response(f"serial-response-{request_number}")
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    return Handler


def _request_items(request: dict[str, Any], item_type: str) -> list[dict[str, Any]]:
    items = request.get("input")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict) and item.get("type") == item_type]


def _read_json_until_projecting(
    output_queue: queue.Queue[str],
    predicate,
    *,
    projector: RuntimeEventProjector,
    secret_values: tuple[str, ...],
    timeout_seconds: float,
) -> dict[str, Any]:
    """Read JSONL while projecting every Runtime notification into the durable store.

    The historical preflight used a response-only reader and a fixed sleep after
    ``turn/completed``.  That could observe a wire terminal notification while
    leaving the authoritative Run in ``running``.  This reader keeps the same
    request/response control flow but sends each notification through the exact
    production parser/projector contract before evaluating the caller predicate.
    """

    deadline = time.monotonic() + timeout_seconds
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Runtime JSONL response timed out.")
        raw = output_queue.get(timeout=remaining)
        item = json.loads(raw)
        if not isinstance(item, dict):
            raise RuntimeError("Runtime JSONL message is not an object.")
        if isinstance(item.get("method"), str):
            event = parse_runtime_notification(item, secret_values=secret_values)
            if event is not None:
                projector.project(event)
        if predicate(item):
            return item


def _run_probe(
    *,
    runtime_path: Path,
    config_template: Path,
    probe_root: Path,
    timeout_seconds: float,
) -> dict[str, Any]:
    case_id = (
        f"CASE-{datetime.now(timezone.utc):%Y%m%d}-SERIAL-READ-BATCH-"
        f"{uuid4().hex[:10].upper()}"
    )
    traceusb_home = probe_root.resolve() / "traceusb-home"
    codex_home = traceusb_home / "cases" / case_id / "ai" / "runtime" / "codex-home"
    codex_home.mkdir(parents=True, exist_ok=True)
    runtime = RuntimePaths.from_home(traceusb_home)
    create_case_workspace(runtime, case_id, "Serial read batch preflight", "TraceUSB Synthetic Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=case_id, goal=PROBE_GOAL, bootstrap_refs={"probe": "serial_read_batch_v1"})
    )
    owner = store.acquire_runtime_owner(case_id, run.run_id, str(uuid4()))
    tools = InvestigationToolRegistry(runtime)
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=max(60, int(timeout_seconds * 4)),
    )
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=owner.owner_instance_id,
        owner_generation=owner.owner_generation,
        user_message=PROBE_GOAL,
        secret_values=(grant.capability,),
    )
    bridge = _TrackingBridge(runtime, sessions, tool_registry=tools, runtime_projector=projector)
    mcp_capture = _McpCapture()
    mcp_port = _free_loopback_port()
    mcp_server = uvicorn.Server(
        uvicorn.Config(
            create_internal_agent_mcp_app(
                bridge,
                method_observer=mcp_capture.method,
                request_observer=mcp_capture.request,
            ),
            host="127.0.0.1",
            port=mcp_port,
            access_log=False,
            log_level="error",
        )
    )
    mcp_thread = threading.Thread(target=mcp_server.run, daemon=True)
    mcp_thread.start()
    _wait_for_server(mcp_port, mcp_thread)
    capture = _Capture()
    gateway = ThreadingHTTPServer(("127.0.0.1", 0), _gateway_handler(capture))
    gateway_thread = threading.Thread(target=gateway.serve_forever, daemon=True)
    gateway_thread.start()
    (codex_home / "config.toml").write_text(
        _materialize_config(config_template, gateway.server_address[1], mcp_port),
        encoding="utf-8",
    )
    environment = _sanitized_environment(codex_home)
    environment["TRACEUSB_MCP_CAPABILITY"] = grant.capability
    environment["TRACEUSB_MCP_RUNTIME_INSTANCE_ID"] = RUNTIME_INSTANCE_ID
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    output_queue: queue.Queue[str] = queue.Queue()
    process: subprocess.Popen[str] | None = None
    error: str | None = None
    initialized = False
    turn_completed = False
    thread_id = ""
    turn_id = ""
    try:
        process = subprocess.Popen(
            [str(runtime_path.resolve()), "--listen", "stdio://", "--strict-config"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=environment,
            cwd=codex_home,
        )
        assert process.stdout is not None and process.stderr is not None
        _start_output_reader(process.stdout, output_queue, stdout_lines)
        _start_output_reader(process.stderr, queue.Queue(), stderr_lines)
        _send_json(
            process,
            {
                "method": "initialize",
                "id": 1,
                "params": {
                    "clientInfo": {"name": "traceusb_serial_batch_probe", "version": "0.1.0"},
                    "capabilities": {"experimentalApi": False},
                },
            },
        )
        read_until = lambda predicate: _read_json_until_projecting(
            output_queue,
            predicate,
            projector=projector,
            secret_values=(grant.capability,),
            timeout_seconds=timeout_seconds,
        )
        initialize = read_until(lambda item: item.get("id") == 1)
        if "error" in initialize:
            raise RuntimeError("initialize failed")
        initialized = True
        _send_json(process, {"method": "initialized"})
        _send_json(
            process,
            {
                "method": "thread/start",
                "id": 2,
                "params": {
                    "model": "traceusb-runtime-probe",
                    "modelProvider": "traceusb_gateway",
                    "cwd": str(codex_home),
                    "approvalPolicy": "never",
                    "sandbox": "read-only",
                    "ephemeral": True,
                    "baseInstructions": "Use only the supplied TraceUSB MCP tools.",
                },
            },
        )
        thread = read_until(lambda item: item.get("id") == 2)
        if "error" in thread:
            raise RuntimeError("thread/start failed")
        thread_id = str(thread["result"]["thread"]["id"])
        _send_json(
            process,
            {
                "method": "turn/start",
                "id": 3,
                "params": {
                    "threadId": thread_id,
                    "input": [{"type": "text", "text": PROBE_GOAL, "textElements": []}],
                },
            },
        )
        turn = read_until(lambda item: item.get("id") == 3)
        if "error" in turn:
            raise RuntimeError("turn/start failed")
        turn_id = str(turn["result"]["turn"]["id"])
        read_until(lambda item: item.get("method") == "turn/completed")
        turn_completed = True
    except Exception as exc:  # noqa: BLE001 - probe is fail closed
        error = type(exc).__name__
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        gateway.shutdown()
        gateway.server_close()
        gateway_thread.join(timeout=5)
        mcp_server.should_exit = True
        mcp_thread.join(timeout=10)

    with capture.lock:
        requests = list(capture.requests)
    with mcp_capture.lock:
        mcp_calls = list(mcp_capture.calls)
    aggregate = store.get_run_read_only(case_id, run.run_id)
    tool_calls = list(aggregate.tool_calls)
    first_request = requests[0] if requests else {}
    continuation = requests[1] if len(requests) > 1 else {}
    function_calls = _request_items(continuation, "function_call")
    function_outputs = _request_items(continuation, "function_call_output")
    output_call_ids = [str(item.get("call_id")) for item in function_outputs]
    input_call_ids = [str(item.get("call_id")) for item in function_calls]
    expected_call_ids = [item[0] for item in CALLS]
    result = {
        "schema_version": "traceusb.runtime_serial_read_batch_probe.v2",
        "status": "fail",
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": run.run_id,
        "runtime_status": aggregate.run.status.value,
        "durable_run_completed": aggregate.run.status is RunStatus.COMPLETED,
        "initialized": initialized,
        "turn_completed": turn_completed,
        "error": error,
        "model_request_count": len(requests),
        "model_request_count_is_two": len(requests) == 2,
        "probe_error_absent": error is None,
        "request_parallel_tool_calls_false": first_request.get("parallel_tool_calls") is False,
        "batch_function_calls_ordered": input_call_ids == expected_call_ids,
        "batch_function_outputs_ordered": output_call_ids == expected_call_ids,
        "continuation_contains_two_calls_and_results": len(function_calls) == 2 and len(function_outputs) == 2,
        "mcp_call_count": len(mcp_calls),
        "mcp_call_order": [str(item.get("_meta", {}).get("traceusb/runtimeCallId", "")) for item in mcp_calls],
        "mcp_calls_ordered": [
            str(item.get("_meta", {}).get("traceusb/runtimeCallId", ""))
            for item in mcp_calls
        ] == expected_call_ids,
        "max_in_flight": bridge.max_in_flight,
        "max_in_flight_is_one": bridge.max_in_flight == 1,
        "completed_runtime_call_ids": sorted(bridge.completed_call_ids),
        "durable_tool_call_count": len(tool_calls),
        "durable_tool_call_statuses": [item.status.value for item in tool_calls],
        "durable_steps_plus_two": len(tool_calls) == 2,
        "all_tool_calls_completed": len(tool_calls) == 2 and all(item.status is ToolCallStatus.COMPLETED for item in tool_calls),
        "no_session_busy": all(
            item.status is not ToolCallStatus.BLOCKED or item.error_code != "session_busy"
            for item in tool_calls
        ),
        "runtime_ids_present": bool(thread_id and turn_id),
        "secret_scan_passed": grant.capability not in json.dumps(requests, ensure_ascii=False)
        and grant.capability not in "\n".join(stdout_lines + stderr_lines),
    }
    result["status"] = "pass" if all(
        result[key]
        for key in (
            "initialized",
            "turn_completed",
            "durable_run_completed",
            "model_request_count_is_two",
            "probe_error_absent",
            "request_parallel_tool_calls_false",
            "batch_function_calls_ordered",
            "batch_function_outputs_ordered",
            "continuation_contains_two_calls_and_results",
            "mcp_calls_ordered",
            "max_in_flight_is_one",
            "durable_steps_plus_two",
            "all_tool_calls_completed",
            "no_session_busy",
            "runtime_ids_present",
            "secret_scan_passed",
        )
    ) else "fail"
    return result


def _aggregate_probe_results(iteration_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Require every independent trial to satisfy the compatibility contract.

    The pinned dispatcher may race two MCP requests.  A single successful trial
    is therefore not evidence of stable provider-ordinal execution.  Repeating
    the bounded synthetic trial is observation, not a production retry or model
    fallback; the aggregate only passes when every trial passes.
    """

    all_ordered = all(bool(item.get("mcp_calls_ordered")) for item in iteration_results)
    all_pass = all(item.get("status") == "pass" for item in iteration_results)
    all_runtime_runs_completed = all(
        item.get("runtime_status") == RunStatus.COMPLETED.value
        and item.get("durable_run_completed") is True
        for item in iteration_results
    )
    return {
        "schema_version": "traceusb.runtime_serial_read_batch_probe.v3",
        "status": (
            "pass"
            if iteration_results and all_pass and all_ordered and all_runtime_runs_completed
            else "fail"
        ),
        "synthetic_input_only": all(bool(item.get("synthetic_input_only")) for item in iteration_results),
        "iteration_count": len(iteration_results),
        "iteration_statuses": [str(item.get("status", "unknown")) for item in iteration_results],
        "mcp_call_orders": [list(item.get("mcp_call_order", [])) for item in iteration_results],
        "all_mcp_calls_ordered": all_ordered,
        "all_max_in_flight_is_one": all(bool(item.get("max_in_flight_is_one")) for item in iteration_results),
        "all_model_request_count_is_two": all(
            bool(item.get("model_request_count_is_two")) for item in iteration_results
        ),
        "all_probe_errors_absent": all(bool(item.get("probe_error_absent")) for item in iteration_results),
        "all_tool_calls_completed": all(bool(item.get("all_tool_calls_completed")) for item in iteration_results),
        "all_runtime_runs_completed": all_runtime_runs_completed,
        "runtime_statuses": [str(item.get("runtime_status", "unknown")) for item in iteration_results],
        "iteration_results": iteration_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-path", type=Path, required=True)
    parser.add_argument(
        "--config-template",
        type=Path,
        default=ROOT / "runtime" / "agent" / "config" / "traceusb-runtime.toml",
    )
    parser.add_argument("--probe-root", type=Path)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--timeout-seconds", type=float, default=45.0)
    parser.add_argument(
        "--iterations",
        type=int,
        default=5,
        help="独立 synthetic trial 次数；至少 3 次，避免单次偶然顺序被误报为稳定顺序。",
    )
    args = parser.parse_args()
    if not 3 <= args.iterations <= 8:
        parser.error("--iterations must be between 3 and 8")
    temporary_root: Path | None = None
    probe_root = args.probe_root
    if probe_root is None:
        temporary_root = Path(tempfile.mkdtemp(prefix="traceusb-serial-read-batch-"))
        probe_root = temporary_root
    try:
        iteration_results = [
            _run_probe(
                runtime_path=args.runtime_path,
                config_template=args.config_template,
                probe_root=probe_root / f"iteration-{index + 1}",
                timeout_seconds=args.timeout_seconds,
            )
            for index in range(args.iterations)
        ]
        result = _aggregate_probe_results(iteration_results)
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"serial_read_batch_status={result['status']}")
        print(f"serial_read_batch_output={args.output_json.resolve()}")
        return 0 if result["status"] == "pass" else 1
    finally:
        if temporary_root is not None:
            shutil.rmtree(temporary_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
