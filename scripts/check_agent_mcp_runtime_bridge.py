from __future__ import annotations

import argparse
from io import BytesIO
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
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
from zipfile import ZipFile

import uvicorn
from sqlmodel import select


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
SCRIPTS_ROOT = REPO_ROOT / "scripts"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))

from app.api.internal_agent_mcp import create_internal_agent_mcp_app  # noqa: E402
from app.application.agent_runtime import (  # noqa: E402
    AgentMessageCompleted,
    RuntimeProtocolFailure,
    TRACEUSB_DOMAIN_MCP_TOOL_NAMES,
    TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
    TRACEUSB_MCP_SERVER_NAME,
    TRACEUSB_RESOURCE_BOOKKEEPING_TOOL_NAMES,
    TurnCompleted,
    TurnStarted,
    parse_runtime_notification,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.db.models import (  # noqa: E402
    AgentConfirmationRecord,
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    StagedAttachmentRecord,
    TaskRecord,
)
from app.db.session import create_session  # noqa: E402
from app.domain.investigation_claims import (  # noqa: E402
    ClaimDecision,
    ClaimProjection,
)
from app.domain.investigation_runs import (  # noqa: E402
    CreateRuntimeRun,
    EvidenceGateStatus,
    RunStatus,
    StepStatus,
    ToolCallStatus,
    runtime_command_id,
)
from app.services.agent_mcp_sessions import (  # noqa: E402
    AgentMcpSessionRegistry,
    AgentMcpSessionState,
)
from app.services.agent_mcp_tools import (  # noqa: E402
    AgentMcpToolBridge,
    TraceUSBToolOutcomeV1,
)
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.investigation_tools import (  # noqa: E402
    InvestigationToolRegistry,
    WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS,
    WindowsCommandExecuteInput,
)
from app.services.investigation_store import (  # noqa: E402
    SQLiteRuntimeProjectionStore,
)
from app.services.log_import import ALLOWED_SOURCE_TYPES  # noqa: E402
from app.services.staged_attachments import stage_attachment  # noqa: E402
from app.services.investigation_claims import (  # noqa: E402
    CLAIM_AUDIT_ACTION,
    graph_confirmed_inputs,
    report_confirmed_inputs,
    verified_claim_projection_from_durable_store,
)
from app.services.runtime_event_projector import RuntimeEventProjector  # noqa: E402
from app.services.runtime_confirmations import (  # noqa: E402
    CONFIRMATION_REQUEST_ACTION,
    CONFIRMATION_RESOLVED_ACTION,
    RuntimeConfirmationService,
)
from app.services import runtime_attachments as runtime_attachment_module  # noqa: E402
from app.services.runtime_graph import (  # noqa: E402
    RUNTIME_GRAPH_HYPOTHESIS_AUDIT,
    RUNTIME_GRAPH_HYPOTHESIS_SCHEMA,
)

from check_agent_runtime_capabilities import (  # noqa: E402
    _completed_response,
    _read_json_until,
    _sanitized_environment,
    _send_json,
    _sse_event,
    _start_output_reader,
)


CASE_ID = "CASE-20260716-MCP-RUNTIME"
RUNTIME_INSTANCE_ID = "RUNTIME-MCP-LIVE-PROBE"
PROBE_USER_MESSAGE = (
    "Exercise MCP resource isolation, read Case status, execute one command, "
    "propose one Evidence-backed confirmed Claim, then finish."
)
EXPECTED_DOMAIN_TOOL_COUNT = 42
if len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) != EXPECTED_DOMAIN_TOOL_COUNT:
    raise RuntimeError(
        "Update the packaged Runtime probe for the new exact domain Tool boundary."
    )
EXPECTED_TOOLS = sorted(
    [
        "update_plan",
        *TRACEUSB_RESOURCE_BOOKKEEPING_TOOL_NAMES,
        *(f"mcp__traceusb.{name}" for name in TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
    ]
)
TRACEUSB_RUNTIME_CALL_ID_META_KEY = "traceusb/runtimeCallId"
MCP_TOOL_TIMEOUT_SECONDS = 240
MCP_TOOL_DEADLINE_MARGIN_SECONDS = (
    MCP_TOOL_TIMEOUT_SECONDS - WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS
)
if MCP_TOOL_DEADLINE_MARGIN_SECONDS <= 0:
    raise RuntimeError("MCP Tool timeout must exceed the Windows command timeout.")
COMMAND_PREVIEW_MARKER = "traceusb-runtime-mcp-command"
PROBE_COMMAND_TEXT = f"Write-Output {COMMAND_PREVIEW_MARKER}"
PROBE_CLAIM_TEXT = "The command Evidence contains the TraceUSB runtime MCP marker."
PROBE_FINAL_NARRATIVE = (
    "Final narrative says the runtime MCP marker is conclusively confirmed."
)
CLAIM_RUNTIME_CALL_ID = "call-traceusb-claim-propose"
HYPOTHESIS_CLAIM_RUNTIME_CALL_ID = "call-traceusb-hypothesis-claim"
GRAPH_COMMIT_RUNTIME_CALL_ID = "call-traceusb-graph-hypothesis-commit"
TASK_CREATE_RUNTIME_CALL_ID = "call-traceusb-task-create"
TASK_BLOCK_RUNTIME_CALL_ID = "call-traceusb-task-block"
TASK_RESUME_RUNTIME_CALL_ID = "call-traceusb-task-resume"
ATTACHMENT_LIST_RUNTIME_CALL_ID = "call-traceusb-staged-attachment-list"
REVIEW_RUNTIME_CALL_ID = "call-traceusb-investigation-review"
ATTACHMENT_IMPORT_RUNTIME_CALL_ID = "call-traceusb-evidence-import-staged-batch"
EXPECTED_COMMAND_STDOUT = f"{COMMAND_PREVIEW_MARKER}\r\n".encode("utf-8")
EXPECTED_COMMAND_STDERR = b""
EXPECTED_COMMAND_STDOUT_PREVIEW = {
    "byte_count": len(EXPECTED_COMMAND_STDOUT),
    "encoding": "utf-8-errors-replace",
    "truncated": False,
    "head": EXPECTED_COMMAND_STDOUT.decode("utf-8"),
    "tail": "",
}
EXPECTED_COMMAND_STDERR_PREVIEW = {
    "byte_count": len(EXPECTED_COMMAND_STDERR),
    "encoding": "utf-8-errors-replace",
    "truncated": False,
    "head": EXPECTED_COMMAND_STDERR.decode("utf-8"),
    "tail": "",
}
TRACEUSB_NAMESPACE_DESCRIPTION = "Tools in the mcp__traceusb namespace."

FORBIDDEN_MODEL_SCHEMA_KEYS = frozenset(
    {
        "capability",
        "caseid",
        "casepath",
        "casesroot",
        "commandid",
        "cwd",
        "runid",
        "runtimeinstanceid",
        "runtimeroot",
        "sessionid",
        "traceusbhome",
    }
)
EXPECTED_RESOURCE_ERRORS = {
    "call-list-mcp-resources": (
        "resources/list failed: resources/list failed for `traceusb`: "
        "Mcp error: -32601: Method not found"
    ),
    "call-list-mcp-resource-templates": (
        "resources/templates/list failed: resources/templates/list failed for `traceusb`: "
        "Mcp error: -32601: Method not found"
    ),
    "call-read-mcp-resource": (
        "resources/read failed: resources/read failed for `traceusb` "
        "(traceusb://resource-access-must-fail): Mcp error: -32601: Method not found"
    ),
}
EXPECTED_RESOURCE_RUNTIME_CALLS = {
    "call-list-mcp-resources": "list_mcp_resources",
    "call-list-mcp-resource-templates": "list_mcp_resource_templates",
    "call-read-mcp-resource": "read_mcp_resource",
}
EXPECTED_DOMAIN_RUNTIME_CALLS = {
    "call-traceusb-case-status": "case_status_read",
    ATTACHMENT_LIST_RUNTIME_CALL_ID: "staged_attachment_list",
    ATTACHMENT_IMPORT_RUNTIME_CALL_ID: "evidence_import_staged_batch",
    "call-traceusb-windows-command": "windows_command_execute",
    CLAIM_RUNTIME_CALL_ID: "claim_propose",
    HYPOTHESIS_CLAIM_RUNTIME_CALL_ID: "claim_propose",
    GRAPH_COMMIT_RUNTIME_CALL_ID: "graph_hypothesis_commit",
    TASK_CREATE_RUNTIME_CALL_ID: "task_create",
    TASK_BLOCK_RUNTIME_CALL_ID: "task_block",
    TASK_RESUME_RUNTIME_CALL_ID: "task_resume",
}


class _GatewayCapture:
    def __init__(self, *, staged_attachment_ids: tuple[str, ...] = ()) -> None:
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self.model_calls: list[dict[str, Any]] = []
        self.staged_attachment_ids = staged_attachment_ids

    def append(self, body: dict[str, Any]) -> int:
        with self.lock:
            self.requests.append(body)
            return len(self.requests)

    def append_model_call(
        self,
        *,
        runtime_call_id: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> None:
        with self.lock:
            self.model_calls.append(
                {
                    "runtime_call_id": runtime_call_id,
                    "tool_name": tool_name,
                    "arguments": json.loads(
                        json.dumps(arguments, ensure_ascii=False)
                    ),
                }
            )


class _McpMethodCapture:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.methods: list[str] = []
        self.requests: list[dict[str, Any]] = []

    def append(self, method: str) -> None:
        with self.lock:
            self.methods.append(method)

    def append_request(self, method: str, params: dict[str, Any]) -> None:
        if method != "tools/call":
            return
        with self.lock:
            self.requests.append(
                json.loads(json.dumps(params, ensure_ascii=False))
            )


def _function_tool_response(
    response_id: str,
    *,
    call_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    namespace: str | None = None,
) -> bytes:
    item = {
        "type": "function_call",
        "id": f"fc-{call_id}",
        "name": tool_name,
        "arguments": json.dumps(arguments, separators=(",", ":")),
        "call_id": call_id,
    }
    if namespace is not None:
        item["namespace"] = namespace
    events = [
        {"type": "response.created", "response": {"id": response_id}},
        {
            "type": "response.output_item.done",
            "item": item,
        },
        {
            "type": "response.completed",
            "response": {
                "id": response_id,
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


def _gateway_handler(capture: _GatewayCapture):
    class Handler(BaseHTTPRequestHandler):
        server_version = "TraceUSBMcpRuntimeProbe/1"

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self.send_error(400)
                return
            request_number = capture.append(body)
            if request_number == 1:
                payload = _function_tool_response(
                    "response-mcp-probe-1",
                    call_id="call-list-mcp-resources",
                    tool_name="list_mcp_resources",
                    arguments={"server": "traceusb"},
                )
            elif request_number == 2:
                payload = _function_tool_response(
                    "response-mcp-probe-2",
                    call_id="call-list-mcp-resource-templates",
                    tool_name="list_mcp_resource_templates",
                    arguments={"server": "traceusb"},
                )
            elif request_number == 3:
                payload = _function_tool_response(
                    "response-mcp-probe-3",
                    call_id="call-read-mcp-resource",
                    tool_name="read_mcp_resource",
                    arguments={
                        "server": "traceusb",
                        "uri": "traceusb://resource-access-must-fail",
                    },
                )
            elif request_number == 4:
                capture.append_model_call(
                    runtime_call_id="call-traceusb-case-status",
                    tool_name="case_status_read",
                    arguments={},
                )
                payload = _function_tool_response(
                    "response-mcp-probe-4",
                    call_id="call-traceusb-case-status",
                    tool_name="case_status_read",
                    arguments={},
                    namespace="mcp__traceusb",
                )
            elif request_number == 5:
                arguments = {"limit": 20}
                capture.append_model_call(
                    runtime_call_id=ATTACHMENT_LIST_RUNTIME_CALL_ID,
                    tool_name="staged_attachment_list",
                    arguments=arguments,
                )
                payload = _function_tool_response(
                    "response-mcp-probe-5",
                    call_id=ATTACHMENT_LIST_RUNTIME_CALL_ID,
                    tool_name="staged_attachment_list",
                    arguments=arguments,
                    namespace="mcp__traceusb",
                )
            elif request_number == 6:
                arguments = {
                    "items": [
                        {
                            "attachment_id": attachment_id,
                            "source_type": "generic_log",
                        }
                        for attachment_id in capture.staged_attachment_ids
                    ]
                }
                capture.append_model_call(
                    runtime_call_id=ATTACHMENT_IMPORT_RUNTIME_CALL_ID,
                    tool_name="evidence_import_staged_batch",
                    arguments=arguments,
                )
                payload = _function_tool_response(
                    "response-mcp-probe-6",
                    call_id=ATTACHMENT_IMPORT_RUNTIME_CALL_ID,
                    tool_name="evidence_import_staged_batch",
                    arguments=arguments,
                    namespace="mcp__traceusb",
                )
            elif request_number == 7:
                arguments = {
                    "command_text": PROBE_COMMAND_TEXT,
                    "shell_type": "powershell",
                }
                capture.append_model_call(
                    runtime_call_id="call-traceusb-windows-command",
                    tool_name="windows_command_execute",
                    arguments=arguments,
                )
                payload = _function_tool_response(
                    "response-mcp-probe-7",
                    call_id="call-traceusb-windows-command",
                    tool_name="windows_command_execute",
                    arguments=arguments,
                    namespace="mcp__traceusb",
                )
            elif request_number == 8:
                with capture.lock:
                    captured_requests = list(capture.requests)
                arguments = _claim_arguments_from_command_outcome(
                    _parse_tool_outcome(
                        captured_requests,
                        call_id="call-traceusb-windows-command",
                    )
                )
                if arguments is None:
                    self.send_error(500, "Command ToolOutcome is not Claim-authoritative")
                    return
                capture.append_model_call(
                    runtime_call_id=CLAIM_RUNTIME_CALL_ID,
                    tool_name="claim_propose",
                    arguments=arguments,
                )
                payload = _function_tool_response(
                    "response-mcp-probe-8",
                    call_id=CLAIM_RUNTIME_CALL_ID,
                    tool_name="claim_propose",
                    arguments=arguments,
                    namespace="mcp__traceusb",
                )
            elif request_number == 9:
                with capture.lock:
                    captured_requests = list(capture.requests)
                arguments = _hypothesis_claim_arguments_from_command_outcome(
                    _parse_tool_outcome(
                        captured_requests,
                        call_id="call-traceusb-windows-command",
                    )
                )
                if arguments is None:
                    self.send_error(500, "Command ToolOutcome is not hypothesis-authoritative")
                    return
                capture.append_model_call(
                    runtime_call_id=HYPOTHESIS_CLAIM_RUNTIME_CALL_ID,
                    tool_name="claim_propose",
                    arguments=arguments,
                )
                payload = _function_tool_response(
                    "response-mcp-probe-9",
                    call_id=HYPOTHESIS_CLAIM_RUNTIME_CALL_ID,
                    tool_name="claim_propose",
                    arguments=arguments,
                    namespace="mcp__traceusb",
                )
            elif request_number == 10:
                with capture.lock:
                    captured_requests = list(capture.requests)
                arguments = _graph_arguments_from_claim_outcome(
                    _parse_tool_outcome(
                        captured_requests,
                        call_id=HYPOTHESIS_CLAIM_RUNTIME_CALL_ID,
                    )
                )
                if arguments is None:
                    self.send_error(500, "Hypothesis Claim is not Graph-authoritative")
                    return
                capture.append_model_call(
                    runtime_call_id=GRAPH_COMMIT_RUNTIME_CALL_ID,
                    tool_name="graph_hypothesis_commit",
                    arguments=arguments,
                )
                payload = _function_tool_response(
                    "response-mcp-probe-10",
                    call_id=GRAPH_COMMIT_RUNTIME_CALL_ID,
                    tool_name="graph_hypothesis_commit",
                    arguments=arguments,
                    namespace="mcp__traceusb",
                )
            elif request_number == 11:
                arguments = {
                    "title": "Investigate the runtime MCP marker",
                    "priority": 90,
                }
                capture.append_model_call(
                    runtime_call_id=TASK_CREATE_RUNTIME_CALL_ID,
                    tool_name="task_create",
                    arguments=arguments,
                )
                payload = _function_tool_response(
                    "response-mcp-probe-11",
                    call_id=TASK_CREATE_RUNTIME_CALL_ID,
                    tool_name="task_create",
                    arguments=arguments,
                    namespace="mcp__traceusb",
                )
            elif request_number == 12:
                with capture.lock:
                    captured_requests = list(capture.requests)
                task_id = _task_id_from_outcome(
                    _parse_tool_outcome(
                        captured_requests,
                        call_id=TASK_CREATE_RUNTIME_CALL_ID,
                    )
                )
                if task_id is None:
                    self.send_error(500, "Task create ToolOutcome is invalid")
                    return
                arguments = {
                    "task_id": task_id,
                    "to_status": "waiting_customer",
                    "blocker_reason": "Awaiting command Evidence for the marker",
                }
                capture.append_model_call(
                    runtime_call_id=TASK_BLOCK_RUNTIME_CALL_ID,
                    tool_name="task_block",
                    arguments=arguments,
                )
                payload = _function_tool_response(
                    "response-mcp-probe-12",
                    call_id=TASK_BLOCK_RUNTIME_CALL_ID,
                    tool_name="task_block",
                    arguments=arguments,
                    namespace="mcp__traceusb",
                )
            elif request_number == 13:
                with capture.lock:
                    captured_requests = list(capture.requests)
                task_id = _task_id_from_outcome(
                    _parse_tool_outcome(
                        captured_requests,
                        call_id=TASK_CREATE_RUNTIME_CALL_ID,
                    )
                )
                command_outcome = _parse_tool_outcome(
                    captured_requests,
                    call_id="call-traceusb-windows-command",
                )
                evidence_id = (
                    command_outcome.evidence_ids[0]
                    if command_outcome is not None
                    and len(command_outcome.evidence_ids) == 1
                    else None
                )
                if task_id is None or evidence_id is None:
                    self.send_error(500, "Task resume authority is invalid")
                    return
                arguments = {
                    "task_id": task_id,
                    "new_evidence_id": evidence_id,
                }
                capture.append_model_call(
                    runtime_call_id=TASK_RESUME_RUNTIME_CALL_ID,
                    tool_name="task_resume",
                    arguments=arguments,
                )
                payload = _function_tool_response(
                    "response-mcp-probe-13",
                    call_id=TASK_RESUME_RUNTIME_CALL_ID,
                    tool_name="task_resume",
                    arguments=arguments,
                    namespace="mcp__traceusb",
                )
            else:
                payload = _completed_response(
                    f"response-mcp-probe-{request_number}",
                    assistant_text=PROBE_FINAL_NARRATIVE,
                )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    return Handler


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _wait_for_server(port: int, thread: threading.Thread, timeout_seconds: float = 10.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if not thread.is_alive():
            raise RuntimeError("Internal MCP server stopped during startup.")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
            client.settimeout(0.2)
            if client.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.05)
    raise TimeoutError("Timed out waiting for Internal MCP loopback server.")


def _materialize_config(template: Path, gateway_port: int, mcp_port: int) -> str:
    base = template.read_text(encoding="utf-8").replace(
        "{TRACEUSB_GATEWAY_PORT}", str(gateway_port)
    )
    return (
        base.rstrip()
        + "\n\n"
        + "[mcp_servers.traceusb]\n"
        + f'url = "http://127.0.0.1:{mcp_port}/internal/agent/mcp"\n'
        + 'bearer_token_env_var = "TRACEUSB_MCP_CAPABILITY"\n'
        + "enabled = true\n"
        + "required = true\n"
        + "supports_parallel_tool_calls = false\n"
        + "startup_timeout_sec = 10\n"
        + f"tool_timeout_sec = {MCP_TOOL_TIMEOUT_SECONDS}\n"
        + 'default_tools_approval_mode = "approve"\n'
        + "enabled_tools = ["
        + ", ".join(json.dumps(name) for name in TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
        + "]\n\n"
        + "[mcp_servers.traceusb.env_http_headers]\n"
        + '"X-TraceUSB-Runtime-Instance" = "TRACEUSB_MCP_RUNTIME_INSTANCE_ID"\n'
    )


def _request_manifest_identities(request: dict[str, Any]) -> list[str]:
    identities: list[str] = []
    tools = request.get("tools")
    if not isinstance(tools, list):
        return ["<malformed-tools-manifest>"]
    for index, tool in enumerate(tools):
        if not isinstance(tool, dict):
            identities.append(f"<malformed-tool-{index}>")
            continue
        if tool.get("type") == "namespace":
            namespace = tool.get("name")
            nested_tools = tool.get("tools")
            if not isinstance(namespace, str) or not namespace or not isinstance(nested_tools, list):
                identities.append(f"<malformed-namespace-{index}>")
                continue
            if not nested_tools:
                identities.append(f"<empty-namespace:{namespace}>")
                continue
            for nested_index, nested in enumerate(nested_tools):
                if not isinstance(nested, dict):
                    identities.append(
                        f"<malformed-namespace-tool:{namespace}:{nested_index}>"
                    )
                    continue
                nested_name = nested.get("name")
                if not isinstance(nested_name, str) or not nested_name:
                    identities.append(
                        f"<unnamed-namespace-tool:{namespace}:{nested_index}>"
                    )
                    continue
                identities.append(f"{namespace}.{nested_name}")
            continue
        name = tool.get("name")
        if isinstance(name, str) and name:
            identities.append(name)
            continue
        tool_type = tool.get("type")
        if isinstance(tool_type, str) and tool_type and tool_type != "function":
            identities.append(tool_type)
            continue
        identities.append(f"<unnamed-tool-{index}>")
    return sorted(identities)


def _canonical_schema_key(value: Any) -> str:
    return "".join(character for character in str(value).lower() if character.isalnum())


def _contains_forbidden_model_schema_key(value: Any) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            if _canonical_schema_key(key) in FORBIDDEN_MODEL_SCHEMA_KEYS:
                return True
            if _contains_forbidden_model_schema_key(item):
                return True
    elif isinstance(value, list):
        return any(_contains_forbidden_model_schema_key(item) for item in value)
    return False


_PINNED_RUNTIME_SCHEMA_KEYS = frozenset(
    {
        "$ref",
        "additionalProperties",
        "allOf",
        "anyOf",
        "definitions",
        "description",
        "encrypted",
        "enum",
        "items",
        "oneOf",
        "required",
        "type",
    }
)


def _normalize_schema_for_pinned_runtime(value: Any) -> Any:
    """Mirror the pinned Codex Runtime's supported JSON Schema projection."""
    if isinstance(value, list):
        return [_normalize_schema_for_pinned_runtime(item) for item in value]
    if not isinstance(value, dict):
        return value

    normalized: dict[str, Any] = {}
    for key, item in value.items():
        if key in {"$defs", "definitions", "properties"} and isinstance(item, dict):
            normalized[key] = {
                name: _normalize_schema_for_pinned_runtime(schema)
                for name, schema in item.items()
            }
        elif key in _PINNED_RUNTIME_SCHEMA_KEYS:
            normalized[key] = _normalize_schema_for_pinned_runtime(item)

    if "const" in value and "enum" not in normalized:
        normalized["enum"] = [value["const"]]
    if "type" not in normalized and not any(
        key in normalized for key in ("$ref", "allOf", "anyOf", "oneOf")
    ):
        if any(
            key in normalized
            for key in ("additionalProperties", "properties", "required")
        ):
            normalized["type"] = "object"
        elif "items" in normalized:
            normalized["type"] = "array"
        elif "enum" in normalized:
            normalized["type"] = "string"
        else:
            return {}
    if normalized.get("type") == "object" and "properties" not in normalized:
        normalized["properties"] = {}
    if normalized.get("type") == "array" and "items" not in normalized:
        normalized["items"] = {"type": "string"}
    return normalized


def _expected_traceusb_wire_namespace(
    tools: InvestigationToolRegistry,
) -> dict[str, Any]:
    manifests = {manifest.name: manifest for manifest in tools.manifest()}
    expected_names = set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
    if set(manifests) != expected_names:
        raise RuntimeError("Investigation Tool Registry does not match the exact Runtime boundary.")
    return {
        "description": TRACEUSB_NAMESPACE_DESCRIPTION,
        "name": "mcp__traceusb",
        "tools": [
            {
                "description": manifests[name].description,
                "name": name,
                "parameters": _normalize_schema_for_pinned_runtime(
                    manifests[name].input_schema
                ),
                "strict": False,
                "type": "function",
            }
            for name in sorted(expected_names)
        ],
        "type": "namespace",
    }


def _inspect_manifests(
    requests: list[dict[str, Any]],
    *,
    expected_traceusb_namespace: dict[str, Any],
) -> dict[str, Any]:
    names_by_request: list[list[str]] = []
    namespace_exact_by_request: list[bool] = []
    forbidden_keys_absent_by_request: list[bool] = []
    output_schema_present = False
    tool_fields: dict[str, list[str]] = {}

    for request in requests:
        names_by_request.append(_request_manifest_identities(request))
        traceusb_namespaces = [
            tool
            for tool in (request.get("tools") or [])
            if isinstance(tool, dict)
            and tool.get("type") == "namespace"
            and tool.get("name") == "mcp__traceusb"
        ]
        namespace_exact_by_request.append(
            traceusb_namespaces == [expected_traceusb_namespace]
        )
        forbidden_keys_absent_by_request.append(
            len(traceusb_namespaces) == 1
            and not _contains_forbidden_model_schema_key(traceusb_namespaces[0])
        )
        for namespace in traceusb_namespaces:
            for nested in namespace.get("tools") or []:
                if not isinstance(nested, dict) or not isinstance(nested.get("name"), str):
                    continue
                identity = f"mcp__traceusb.{nested['name']}"
                tool_fields[identity] = sorted(str(key) for key in nested)
                output_schema_present = output_schema_present or any(
                    key in nested for key in ("output_schema", "outputSchema")
                )

    exact_names = all(names == EXPECTED_TOOLS for names in names_by_request)
    return {
        "names_by_request": names_by_request,
        "manifest_exact_each_request": bool(requests) and exact_names,
        "traceusb_wire_schema_exact_each_request": bool(requests)
        and all(namespace_exact_by_request),
        "forbidden_schema_keys_absent_each_request": bool(requests)
        and all(forbidden_keys_absent_by_request),
        "namespace_exact_by_request": namespace_exact_by_request,
        "forbidden_keys_absent_by_request": forbidden_keys_absent_by_request,
        "output_schema_present": output_schema_present,
        "tool_fields": tool_fields,
    }


def _canonical_runtime_arguments(value: Any) -> str | None:
    if type(value) is not dict:
        return None
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError):
        return None


def _runtime_call_index(
    calls: list[dict[str, Any]],
    *,
    require_thread_turn: bool,
) -> dict[str, Any]:
    arrival_call_ids: list[str] = []
    tool_inputs: dict[str, tuple[str, str]] = {}
    thread_turns: dict[str, tuple[str, str]] = {}
    tool_input_valid = True
    thread_turn_valid = True
    tool_input_conflict = False
    thread_turn_conflict = False

    for call in calls:
        if type(call) is not dict:
            tool_input_valid = False
            if require_thread_turn:
                thread_turn_valid = False
            continue
        runtime_call_id = call.get("runtime_call_id")
        if type(runtime_call_id) is not str or not runtime_call_id:
            tool_input_valid = False
            if require_thread_turn:
                thread_turn_valid = False
            continue
        arrival_call_ids.append(runtime_call_id)

        tool_name = call.get("tool_name")
        arguments_key = _canonical_runtime_arguments(call.get("arguments"))
        if type(tool_name) is not str or not tool_name or arguments_key is None:
            tool_input_valid = False
        else:
            tool_input = (tool_name, arguments_key)
            previous_tool_input = tool_inputs.get(runtime_call_id)
            if previous_tool_input is not None and previous_tool_input != tool_input:
                tool_input_conflict = True
            else:
                tool_inputs[runtime_call_id] = tool_input

        if require_thread_turn:
            thread_id = call.get("thread_id")
            turn_id = call.get("turn_id")
            if (
                type(thread_id) is not str
                or not thread_id
                or type(turn_id) is not str
                or not turn_id
            ):
                thread_turn_valid = False
            else:
                thread_turn = (thread_id, turn_id)
                previous_thread_turn = thread_turns.get(runtime_call_id)
                if (
                    previous_thread_turn is not None
                    and previous_thread_turn != thread_turn
                ):
                    thread_turn_conflict = True
                else:
                    thread_turns[runtime_call_id] = thread_turn

    return {
        "arrival_call_ids": arrival_call_ids,
        "call_ids": set(arrival_call_ids),
        "tool_inputs": tool_inputs,
        "thread_turns": thread_turns,
        "tool_input_valid": tool_input_valid,
        "thread_turn_valid": thread_turn_valid,
        "tool_input_conflict": tool_input_conflict,
        "thread_turn_conflict": thread_turn_conflict,
    }


def _inspect_runtime_call_correlation(
    *,
    model_calls: list[dict[str, Any]],
    started_calls: list[dict[str, Any]],
    mcp_calls: list[dict[str, Any]],
    expected_thread_id: str,
    expected_turn_id: str,
) -> dict[str, Any]:
    model = _runtime_call_index(model_calls, require_thread_turn=False)
    started = _runtime_call_index(started_calls, require_thread_turn=True)
    mcp = _runtime_call_index(mcp_calls, require_thread_turn=True)

    runtime_call_occurrences_exact = bool(model["call_ids"]) and all(
        len(index["arrival_call_ids"]) == len(index["call_ids"])
        for index in (model, started, mcp)
    )
    runtime_call_id_triplets_exact = runtime_call_occurrences_exact and (
        model["call_ids"] == started["call_ids"] == mcp["call_ids"]
    )
    runtime_call_tool_input_exact = bool(
        runtime_call_id_triplets_exact
        and model["tool_input_valid"]
        and started["tool_input_valid"]
        and mcp["tool_input_valid"]
        and not model["tool_input_conflict"]
        and not started["tool_input_conflict"]
        and not mcp["tool_input_conflict"]
        and all(
            model["tool_inputs"].get(runtime_call_id)
            == started["tool_inputs"].get(runtime_call_id)
            == mcp["tool_inputs"].get(runtime_call_id)
            for runtime_call_id in model["call_ids"]
        )
    )
    expected_thread_turn = (expected_thread_id, expected_turn_id)
    runtime_call_thread_turn_exact = bool(
        runtime_call_id_triplets_exact
        and started["thread_turn_valid"]
        and mcp["thread_turn_valid"]
        and not started["thread_turn_conflict"]
        and not mcp["thread_turn_conflict"]
        and all(
            started["thread_turns"].get(runtime_call_id)
            == mcp["thread_turns"].get(runtime_call_id)
            == expected_thread_turn
            for runtime_call_id in model["call_ids"]
        )
    )
    passed = all(
        (
            runtime_call_id_triplets_exact,
            runtime_call_tool_input_exact,
            runtime_call_thread_turn_exact,
        )
    )
    return {
        "status": "pass" if passed else "fail",
        "runtime_call_occurrences_exact": runtime_call_occurrences_exact,
        "runtime_call_id_triplets_exact": runtime_call_id_triplets_exact,
        "runtime_call_tool_input_exact": runtime_call_tool_input_exact,
        "runtime_call_thread_turn_exact": runtime_call_thread_turn_exact,
        "model_call_ids": model["arrival_call_ids"],
        "started_call_ids": started["arrival_call_ids"],
        "mcp_arrival_call_ids": mcp["arrival_call_ids"],
    }


def _inspect_runtime_stdout_traceusb_tool_calls(
    stdout_lines: list[str],
) -> dict[str, Any]:
    domain_items: list[dict[str, Any]] = []
    resource_items: list[dict[str, Any]] = []
    unknown_traceusb_tool_count = 0
    for line in stdout_lines:
        try:
            message = json.loads(line)
        except (TypeError, json.JSONDecodeError):
            continue
        if type(message) is not dict or message.get("method") not in {
            "item/started",
            "item/completed",
        }:
            continue
        params = message.get("params")
        item = params.get("item") if type(params) is dict else None
        if (
            type(item) is not dict
            or item.get("type") != "mcpToolCall"
            or item.get("server") != TRACEUSB_MCP_SERVER_NAME
        ):
            continue
        record = {
            "method": message["method"],
            "thread_id": params.get("threadId"),
            "turn_id": params.get("turnId"),
            "runtime_call_id": item.get("id"),
            "tool_name": item.get("tool"),
            "arguments": item.get("arguments"),
        }
        tool_name = item.get("tool")
        if tool_name in TRACEUSB_DOMAIN_MCP_TOOL_NAMES:
            domain_items.append(record)
        elif tool_name in TRACEUSB_RESOURCE_BOOKKEEPING_TOOL_NAMES:
            resource_items.append(record)
        else:
            unknown_traceusb_tool_count += 1

    expected_resource_identities = {
        (method, call_id, tool_name)
        for call_id, tool_name in EXPECTED_RESOURCE_RUNTIME_CALLS.items()
        for method in ("item/started", "item/completed")
    }
    observed_resource_identities = [
        (
            item["method"],
            item["runtime_call_id"],
            item["tool_name"],
        )
        for item in resource_items
    ]
    resource_items_exact = bool(
        len(observed_resource_identities) == len(expected_resource_identities)
        and set(observed_resource_identities) == expected_resource_identities
    )

    expected_domain_identities = {
        (method, call_id, tool_name)
        for call_id, tool_name in EXPECTED_DOMAIN_RUNTIME_CALLS.items()
        for method in ("item/started", "item/completed")
    }
    observed_domain_identities = [
        (
            item["method"],
            item["runtime_call_id"],
            item["tool_name"],
        )
        for item in domain_items
    ]
    domain_items_exact = bool(
        len(observed_domain_identities) == len(expected_domain_identities)
        and set(observed_domain_identities) == expected_domain_identities
    )
    passed = bool(
        resource_items_exact
        and domain_items_exact
        and unknown_traceusb_tool_count == 0
    )
    return {
        "runtime_traceusb_tool_classification_status": (
            "pass" if passed else "fail"
        ),
        "runtime_resource_bookkeeping_items_exact": resource_items_exact,
        "runtime_resource_bookkeeping_started_count": sum(
            item["method"] == "item/started" for item in resource_items
        ),
        "runtime_resource_bookkeeping_completed_count": sum(
            item["method"] == "item/completed" for item in resource_items
        ),
        "runtime_resource_bookkeeping_call_ids": sorted(
            {
                item["runtime_call_id"]
                for item in resource_items
                if type(item["runtime_call_id"]) is str
            }
        ),
        "runtime_domain_tool_items_exact": domain_items_exact,
        "runtime_domain_tool_started_count": sum(
            item["method"] == "item/started" for item in domain_items
        ),
        "runtime_domain_tool_completed_count": sum(
            item["method"] == "item/completed" for item in domain_items
        ),
        "runtime_traceusb_unknown_tool_count": unknown_traceusb_tool_count,
        "domain_started_calls": [
            {key: value for key, value in item.items() if key != "method"}
            for item in domain_items
            if item["method"] == "item/started"
        ],
    }


def _extract_mcp_runtime_calls(
    requests: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for params in requests:
        meta = params.get("_meta") if type(params) is dict else None
        turn_metadata = (
            meta.get("x-codex-turn-metadata") if type(meta) is dict else None
        )
        direct_thread_id = meta.get("threadId") if type(meta) is dict else None
        metadata_thread_id = (
            turn_metadata.get("thread_id")
            if type(turn_metadata) is dict
            else None
        )
        thread_id = (
            direct_thread_id
            if direct_thread_id == metadata_thread_id
            else None
        )
        calls.append(
            {
                "thread_id": thread_id,
                "turn_id": (
                    turn_metadata.get("turn_id")
                    if type(turn_metadata) is dict
                    else None
                ),
                "runtime_call_id": (
                    meta.get(TRACEUSB_RUNTIME_CALL_ID_META_KEY)
                    if type(meta) is dict
                    else None
                ),
                "tool_name": params.get("name") if type(params) is dict else None,
                "arguments": (
                    params.get("arguments") if type(params) is dict else None
                ),
            }
        )
    return calls


def _runtime_call_metadata_absent_from_model_requests(value: Any) -> bool:
    if type(value) is dict:
        return all(
            key != TRACEUSB_RUNTIME_CALL_ID_META_KEY
            and _runtime_call_metadata_absent_from_model_requests(item)
            for key, item in value.items()
        )
    if type(value) is list:
        return all(
            _runtime_call_metadata_absent_from_model_requests(item)
            for item in value
        )
    return True


def _tool_result_output(
    requests: list[dict[str, Any]],
    *,
    call_id: str,
) -> str | None:
    for request in requests[1:]:
        for item in request.get("input") or []:
            if not isinstance(item, dict):
                continue
            if (
                item.get("type") == "function_call_output"
                and item.get("call_id") == call_id
            ):
                output = item.get("output")
                return output if isinstance(output, str) else json.dumps(output)
    return None


def _parse_tool_outcome(
    requests: list[dict[str, Any]],
    *,
    call_id: str,
) -> TraceUSBToolOutcomeV1 | None:
    output = _tool_result_output(requests, call_id=call_id)
    if output is None or not 1 <= len(output) <= 128_000:
        return None
    prefix, separator, payload = output.partition("\nOutput:\n")
    if not separator or not prefix.startswith("Wall time: ") or not prefix.endswith(" seconds"):
        return None
    elapsed_text = prefix.removeprefix("Wall time: ").removesuffix(" seconds")
    try:
        elapsed = float(elapsed_text)
    except ValueError:
        return None
    if not elapsed >= 0 or not math.isfinite(elapsed):
        return None
    try:
        return TraceUSBToolOutcomeV1.model_validate_json(payload, strict=True)
    except (TypeError, ValueError):
        return None


def _task_id_from_outcome(outcome: TraceUSBToolOutcomeV1 | None) -> str | None:
    if outcome is None or outcome.status is not ToolCallStatus.COMPLETED:
        return None
    task = outcome.details.get("task")
    task_id = task.get("task_id") if type(task) is dict else None
    return task_id if type(task_id) is str and task_id else None


def _completed_tool_outcome_is_exact(
    outcome: TraceUSBToolOutcomeV1 | None,
    *,
    tool_name: str,
) -> bool:
    return bool(
        outcome is not None
        and outcome.tool_name == tool_name
        and outcome.status.value == "completed"
        and outcome.error_code == ""
        and outcome.error_detail == ""
        and outcome.retryable is False
    )


def _claim_arguments_from_command_outcome(
    outcome: TraceUSBToolOutcomeV1 | None,
) -> dict[str, Any] | None:
    if (
        not _completed_tool_outcome_is_exact(
            outcome,
            tool_name="windows_command_execute",
        )
        or outcome is None
        or len(outcome.evidence_ids) != 1
    ):
        return None
    return {
        "text": PROBE_CLAIM_TEXT,
        "requested_classification": "confirmed",
        "evidence_ids": [outcome.evidence_ids[0]],
        "source_tool_call_ids": ["call-traceusb-windows-command"],
    }


def _hypothesis_claim_arguments_from_command_outcome(
    outcome: TraceUSBToolOutcomeV1 | None,
) -> dict[str, Any] | None:
    arguments = _claim_arguments_from_command_outcome(outcome)
    if arguments is None:
        return None
    return {
        **arguments,
        "text": f"Hypothesis: {PROBE_CLAIM_TEXT}",
        "requested_classification": "hypothesis",
    }


def _graph_arguments_from_claim_outcome(
    outcome: TraceUSBToolOutcomeV1 | None,
) -> dict[str, Any] | None:
    projection = _claim_projection_from_outcome(outcome)
    if (
        projection is None
        or projection.decision is not ClaimDecision.ACCEPTED
        or projection.effective_classification.value != "hypothesis"
        or projection.confirmed_fact
        or not projection.valid_evidence_ids
    ):
        return None
    return {"claim_id": projection.claim_id}


def _claim_projection_from_outcome(
    outcome: TraceUSBToolOutcomeV1 | None,
) -> ClaimProjection | None:
    if (
        not _completed_tool_outcome_is_exact(outcome, tool_name="claim_propose")
        or outcome is None
        or set(outcome.details) != {"claim_projection"}
    ):
        return None
    try:
        return ClaimProjection.model_validate(outcome.details["claim_projection"])
    except (TypeError, ValueError):
        return None


def _claim_tool_outcome_is_exact(
    outcome: TraceUSBToolOutcomeV1 | None,
    *,
    expected_evidence_id: str,
) -> bool:
    projection = _claim_projection_from_outcome(outcome)
    return bool(
        outcome is not None
        and projection is not None
        and projection.decision is ClaimDecision.ACCEPTED
        and projection.requested_classification.value == "confirmed"
        and projection.effective_classification.value == "confirmed"
        and projection.text == PROBE_CLAIM_TEXT
        and projection.requested_evidence_ids == [expected_evidence_id]
        and projection.valid_evidence_ids == [expected_evidence_id]
        and len(projection.source_tool_call_ids) == 1
        and projection.warnings == []
        and projection.advisory is False
        and projection.confirmed_fact is True
        and outcome.summary
        == (
            f"Claim {projection.claim_id} was accepted; "
            "effective_classification=confirmed."
        )
        and outcome.evidence_ids == [expected_evidence_id]
        and outcome.artifact_refs == []
        and outcome.audit_ids == [projection.audit_id]
        and outcome.side_effects.model_dump(mode="json")
        == {
            "writes_case_db": True,
            "writes_files": True,
            "writes_audit": True,
            "calls_llm": False,
            "executes_command": False,
        }
    )


def _graph_tool_outcome_is_exact(
    outcome: TraceUSBToolOutcomeV1 | None,
    *,
    hypothesis_claim_outcome: TraceUSBToolOutcomeV1 | None,
) -> bool:
    projection = _claim_projection_from_outcome(hypothesis_claim_outcome)
    return bool(
        outcome is not None
        and projection is not None
        and _completed_tool_outcome_is_exact(
            outcome,
            tool_name="graph_hypothesis_commit",
        )
        and outcome.details.get("content_type")
        == "graph_hypothesis_mutation"
        and outcome.details.get("claim_id") == projection.claim_id
        and outcome.details.get("advisory") is True
        and outcome.details.get("confirmed_fact") is False
        and outcome.details.get("workflow_state_not_confirmed_fact") is True
        and outcome.evidence_ids == projection.valid_evidence_ids
        and len(outcome.audit_ids) == 2
    )


def _case_status_outcome_is_exact(
    outcome: TraceUSBToolOutcomeV1 | None,
) -> bool:
    if not _completed_tool_outcome_is_exact(outcome, tool_name="case_status_read"):
        return False
    assert outcome is not None
    return outcome.model_dump(mode="json") == {
        "schema_version": "traceusb.tool_outcome.v1",
        "tool_name": "case_status_read",
        "status": "completed",
        "summary": "当前 Case 包含 0 Evidence、0 Task、0 blocker。",
        "details": {},
        "evidence_ids": [],
        "artifact_refs": [],
        "audit_ids": [],
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_command": False,
        },
        "error_code": "",
        "error_detail": "",
        "retryable": False,
    }


def _artifact_outcome_is_portable_exact(
    runtime_paths: RuntimePaths,
    outcome: TraceUSBToolOutcomeV1 | None,
    *,
    tool_name: str,
) -> bool:
    if (
        not _completed_tool_outcome_is_exact(outcome, tool_name=tool_name)
        or outcome is None
        or not outcome.artifact_refs
        or not outcome.audit_ids
        or outcome.side_effects.writes_files is not True
        or outcome.side_effects.writes_audit is not True
        or outcome.side_effects.executes_command is not False
    ):
        return False
    for artifact in outcome.artifact_refs:
        if not artifact.rel_path.startswith(f"cases/{CASE_ID}/"):
            return False
        path = runtime_paths.abs_from_rel(artifact.rel_path)
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != artifact.sha256:
            return False
    serialized = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False)
    return str(runtime_paths.traceusb_home) not in serialized


def _resource_result_is_exact_error(
    requests: list[dict[str, Any]],
    *,
    call_id: str,
) -> bool:
    output = _tool_result_output(requests, call_id=call_id)
    return output == EXPECTED_RESOURCE_ERRORS.get(call_id)


def _request_bodies_absent_secret(
    requests: list[dict[str, Any]],
    secret: str,
) -> bool:
    try:
        canonical = json.dumps(
            requests,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError):
        return False
    return bool(secret) and secret not in canonical


def _project_runtime_stdout_notifications(
    stdout_lines: list[str],
    projector: RuntimeEventProjector,
    *,
    secret_values: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Project real runtime notifications in their exact stdout JSONL order."""

    result: dict[str, Any] = {
        "runtime_stdout_projection_status": "fail",
        "runtime_stdout_json_line_count": 0,
        "runtime_response_or_request_count": 0,
        "runtime_notification_count": 0,
        "runtime_event_count": 0,
        "runtime_ignored_notification_count": 0,
        "runtime_projected_event_types": [],
        "runtime_stdout_projection_error": None,
        "runtime_stdout_projection_error_line": None,
        "runtime_stdout_projection_error_method": None,
        "runtime_stdout_projection_error_code": None,
    }
    projected_event_types: list[str] = []
    message: Any = None
    line_number = 0
    try:
        for line_number, line in enumerate(stdout_lines, start=1):
            message = json.loads(line)
            if type(message) is not dict:
                raise ValueError("Runtime stdout JSONL entry is not an object.")
            result["runtime_stdout_json_line_count"] += 1
            # Responses and server requests carry an id. They belong to the
            # stdio control plane, not the ordered notification projection.
            if "id" in message:
                result["runtime_response_or_request_count"] += 1
                continue
            result["runtime_notification_count"] += 1
            event = parse_runtime_notification(
                message,
                secret_values=secret_values,
            )
            if event is None:
                result["runtime_ignored_notification_count"] += 1
                continue
            projector.project(event)
            projected_event_types.append(event.event_type)
            result["runtime_event_count"] += 1
    except Exception as exc:  # noqa: BLE001 - integration gate must fail closed
        method = message.get("method") if type(message) is dict else None
        if type(method) is not str or not method or len(method) > 256:
            method = None
        else:
            for secret in secret_values:
                if secret:
                    method = method.replace(secret, "[secret]")
        result["runtime_projected_event_types"] = projected_event_types
        result["runtime_stdout_projection_error"] = (
            f"stdout_line_{line_number}:{type(exc).__name__}"
        )
        result["runtime_stdout_projection_error_line"] = line_number
        result["runtime_stdout_projection_error_method"] = method
        result["runtime_stdout_projection_error_code"] = (
            exc.code if isinstance(exc, RuntimeProtocolFailure) else None
        )
        return result

    result["runtime_projected_event_types"] = projected_event_types
    result["runtime_stdout_projection_status"] = "pass"
    return result


def _contains_json_key(value: Any, key: str) -> bool:
    if type(value) is dict:
        return key in value or any(
            _contains_json_key(item, key) for item in value.values()
        )
    if type(value) is list:
        return any(_contains_json_key(item, key) for item in value)
    return False


def _verify_durable_projection(
    runtime_paths: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    run_id: str,
    *,
    expected_thread_id: str,
    expected_turn_id: str,
    read_tool_outcome: TraceUSBToolOutcomeV1 | None,
    attachment_list_outcome: TraceUSBToolOutcomeV1 | None,
    attachment_import_outcome: TraceUSBToolOutcomeV1 | None,
    command_tool_outcome: TraceUSBToolOutcomeV1 | None,
    claim_tool_outcome: TraceUSBToolOutcomeV1 | None,
    hypothesis_claim_outcome: TraceUSBToolOutcomeV1 | None,
    graph_commit_outcome: TraceUSBToolOutcomeV1 | None,
    task_create_outcome: TraceUSBToolOutcomeV1 | None,
    task_block_outcome: TraceUSBToolOutcomeV1 | None,
    task_resume_outcome: TraceUSBToolOutcomeV1 | None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "durable_projection_status": "fail",
        "durable_step_count": 0,
        "durable_completed_tool_call_count": 0,
        "durable_terminal_status": "",
        "durable_runtime_correlation_exact": False,
        "durable_tool_outcomes_exact": False,
        "durable_owner_released": False,
        "durable_command_tool_call_id": "",
        "durable_claim_tool_call_id": "",
        "claim_evidence_gate_passed": False,
        "claim_projection_exact": False,
        "claim_audit_db_exact": False,
        "claim_audit_log_mirror_exact": False,
        "graph_hypothesis_projection_exact": False,
        "graph_hypothesis_audit_exact": False,
        "runtime_task_chain_exact": False,
        "store_backed_confirmed_adapter_exact": False,
        "terminal_narrative_advisory_not_confirmed": False,
        "terminal_artifact_path": "",
        "terminal_artifact_sha256": "",
        "terminal_artifact_exists": False,
        "terminal_artifact_sha256_matches": False,
        "terminal_artifact_deterministic_bytes_exact": False,
        "terminal_artifact_exact": False,
        "terminal_investigation_artifacts_exact": False,
        "terminal_artifact_has_no_runtime_call_id": False,
        "terminal_audit_db_exact": False,
        "terminal_audit_log_mirror_exact": False,
        "pending_terminal_checkpoint_absent": False,
        "durable_projection_error": None,
    }
    try:
        aggregate = store.get_run(CASE_ID, run_id)
        run = aggregate.run
        steps = sorted(aggregate.steps, key=lambda item: (item.sequence, item.step_id))
        calls = sorted(
            aggregate.tool_calls,
            key=lambda item: (item.step_id, item.attempt_no, item.tool_call_id),
        )
        result["durable_step_count"] = len(steps)
        result["durable_completed_tool_call_count"] = sum(
            call.status is ToolCallStatus.COMPLETED for call in calls
        )
        result["durable_terminal_status"] = run.status.value
        result["durable_owner_released"] = run.owner_instance_id == ""

        calls_by_step_id = {call.step_id: call for call in calls}
        calls_by_runtime_id = {
            step.runtime_call_id: calls_by_step_id.get(step.step_id) for step in steps
        }
        expected_claim_arguments = _claim_arguments_from_command_outcome(
            command_tool_outcome
        )
        expected_hypothesis_arguments = (
            _hypothesis_claim_arguments_from_command_outcome(
                command_tool_outcome
            )
        )
        expected_graph_arguments = _graph_arguments_from_claim_outcome(
            hypothesis_claim_outcome
        )
        expected_task_id = _task_id_from_outcome(task_create_outcome)
        expected_evidence_id = (
            command_tool_outcome.evidence_ids[0]
            if command_tool_outcome is not None
            and len(command_tool_outcome.evidence_ids) == 1
            else ""
        )
        expected_runtime_calls = {
            "call-traceusb-case-status": ("case_status_read", {}),
            ATTACHMENT_LIST_RUNTIME_CALL_ID: (
                "staged_attachment_list",
                {"limit": 20},
            ),
            ATTACHMENT_IMPORT_RUNTIME_CALL_ID: (
                "evidence_import_staged_batch",
                {
                    "items": [
                        {
                            "attachment_id": item.get("attachment_id", ""),
                            "source_type": "generic_log",
                        }
                        for item in (
                            attachment_import_outcome.details.get("results", [])
                            if attachment_import_outcome is not None
                            else []
                        )
                        if type(item) is dict
                    ]
                },
            ),
            "call-traceusb-windows-command": (
                "windows_command_execute",
                {
                    "command_text": PROBE_COMMAND_TEXT,
                    "shell_type": "powershell",
                },
            ),
            CLAIM_RUNTIME_CALL_ID: (
                "claim_propose",
                expected_claim_arguments or {},
            ),
            HYPOTHESIS_CLAIM_RUNTIME_CALL_ID: (
                "claim_propose",
                expected_hypothesis_arguments or {},
            ),
            GRAPH_COMMIT_RUNTIME_CALL_ID: (
                "graph_hypothesis_commit",
                expected_graph_arguments or {},
            ),
            TASK_CREATE_RUNTIME_CALL_ID: (
                "task_create",
                {
                    "title": "Investigate the runtime MCP marker",
                    "priority": 90,
                },
            ),
            TASK_BLOCK_RUNTIME_CALL_ID: (
                "task_block",
                {
                    "task_id": expected_task_id or "",
                    "to_status": "waiting_customer",
                    "blocker_reason": "Awaiting command Evidence for the marker",
                },
            ),
            TASK_RESUME_RUNTIME_CALL_ID: (
                "task_resume",
                {
                    "task_id": expected_task_id or "",
                    "new_evidence_id": expected_evidence_id,
                },
            ),
        }
        result["durable_runtime_correlation_exact"] = bool(
            expected_claim_arguments is not None
            and expected_hypothesis_arguments is not None
            and expected_graph_arguments is not None
            and expected_task_id is not None
            and expected_evidence_id
            and len(steps) == 10
            and len(calls) == 10
            and set(calls_by_runtime_id) == set(expected_runtime_calls)
            and all(step.status is StepStatus.COMPLETED for step in steps)
            and all(
                call is not None
                and call.attempt_no == 1
                and call.status is ToolCallStatus.COMPLETED
                and (call.tool_name, call.input)
                == expected_runtime_calls[runtime_call_id]
                for runtime_call_id, call in calls_by_runtime_id.items()
            )
        )

        read_call = calls_by_runtime_id.get("call-traceusb-case-status")
        attachment_list_call = calls_by_runtime_id.get(
            ATTACHMENT_LIST_RUNTIME_CALL_ID
        )
        attachment_import_call = calls_by_runtime_id.get(
            ATTACHMENT_IMPORT_RUNTIME_CALL_ID
        )
        command_call = calls_by_runtime_id.get("call-traceusb-windows-command")
        claim_call = calls_by_runtime_id.get(CLAIM_RUNTIME_CALL_ID)
        hypothesis_claim_call = calls_by_runtime_id.get(
            HYPOTHESIS_CLAIM_RUNTIME_CALL_ID
        )
        graph_commit_call = calls_by_runtime_id.get(GRAPH_COMMIT_RUNTIME_CALL_ID)
        task_create_call = calls_by_runtime_id.get(TASK_CREATE_RUNTIME_CALL_ID)
        task_block_call = calls_by_runtime_id.get(TASK_BLOCK_RUNTIME_CALL_ID)
        task_resume_call = calls_by_runtime_id.get(TASK_RESUME_RUNTIME_CALL_ID)
        if command_call is not None:
            result["durable_command_tool_call_id"] = command_call.tool_call_id
        if claim_call is not None:
            result["durable_claim_tool_call_id"] = claim_call.tool_call_id
            result["claim_evidence_gate_passed"] = (
                claim_call.evidence_gate_status is EvidenceGateStatus.PASSED
            )
        if all(
            call is not None
            for call in (
                read_call,
                attachment_list_call,
                attachment_import_call,
                command_call,
                claim_call,
                hypothesis_claim_call,
                graph_commit_call,
                task_create_call,
                task_block_call,
                task_resume_call,
            )
        ):
            assert read_call is not None
            assert attachment_list_call is not None
            assert attachment_import_call is not None
            assert command_call is not None
            assert claim_call is not None
            assert hypothesis_claim_call is not None
            assert graph_commit_call is not None
            assert task_create_call is not None
            assert task_block_call is not None
            assert task_resume_call is not None
            durable_read = store.get_runtime_outcome(CASE_ID, read_call.tool_call_id)
            durable_attachment_list = store.get_runtime_outcome(
                CASE_ID, attachment_list_call.tool_call_id
            )
            durable_attachment_import = store.get_runtime_outcome(
                CASE_ID, attachment_import_call.tool_call_id
            )
            durable_command = store.get_runtime_outcome(
                CASE_ID,
                command_call.tool_call_id,
            )
            durable_claim = store.get_runtime_outcome(
                CASE_ID,
                claim_call.tool_call_id,
            )
            durable_hypothesis_claim = store.get_runtime_outcome(
                CASE_ID,
                hypothesis_claim_call.tool_call_id,
            )
            durable_graph_commit = store.get_runtime_outcome(
                CASE_ID,
                graph_commit_call.tool_call_id,
            )
            durable_task_create = store.get_runtime_outcome(
                CASE_ID, task_create_call.tool_call_id
            )
            durable_task_block = store.get_runtime_outcome(
                CASE_ID, task_block_call.tool_call_id
            )
            durable_task_resume = store.get_runtime_outcome(
                CASE_ID, task_resume_call.tool_call_id
            )
            result["durable_tool_outcomes_exact"] = bool(
                durable_read is not None
                and durable_attachment_list is not None
                and durable_attachment_import is not None
                and durable_command is not None
                and durable_claim is not None
                and durable_hypothesis_claim is not None
                and durable_graph_commit is not None
                and durable_task_create is not None
                and durable_task_block is not None
                and durable_task_resume is not None
                and read_tool_outcome is not None
                and attachment_list_outcome is not None
                and attachment_import_outcome is not None
                and command_tool_outcome is not None
                and claim_tool_outcome is not None
                and hypothesis_claim_outcome is not None
                and graph_commit_outcome is not None
                and task_create_outcome is not None
                and task_block_outcome is not None
                and task_resume_outcome is not None
                and AgentMcpToolBridge.structured_outcome(
                    "case_status_read",
                    durable_read,
                )
                == read_tool_outcome.model_dump(mode="json")
                and AgentMcpToolBridge.structured_outcome(
                    "staged_attachment_list", durable_attachment_list
                )
                == attachment_list_outcome.model_dump(mode="json")
                and AgentMcpToolBridge.structured_outcome(
                    "evidence_import_staged_batch", durable_attachment_import
                )
                == attachment_import_outcome.model_dump(mode="json")
                and AgentMcpToolBridge.structured_outcome(
                    "windows_command_execute",
                    durable_command,
                )
                == command_tool_outcome.model_dump(mode="json")
                and AgentMcpToolBridge.structured_outcome(
                    "claim_propose",
                    durable_claim,
                )
                == claim_tool_outcome.model_dump(mode="json")
                and AgentMcpToolBridge.structured_outcome(
                    "claim_propose",
                    durable_hypothesis_claim,
                )
                == hypothesis_claim_outcome.model_dump(mode="json")
                and AgentMcpToolBridge.structured_outcome(
                    "graph_hypothesis_commit",
                    durable_graph_commit,
                )
                == graph_commit_outcome.model_dump(mode="json")
                and AgentMcpToolBridge.structured_outcome(
                    "task_create", durable_task_create
                )
                == task_create_outcome.model_dump(mode="json")
                and AgentMcpToolBridge.structured_outcome(
                    "task_block", durable_task_block
                )
                == task_block_outcome.model_dump(mode="json")
                and AgentMcpToolBridge.structured_outcome(
                    "task_resume", durable_task_resume
                )
                == task_resume_outcome.model_dump(mode="json")
            )
            result["runtime_task_chain_exact"] = bool(
                _task_id_from_outcome(task_create_outcome)
                == _task_id_from_outcome(task_block_outcome)
                == _task_id_from_outcome(task_resume_outcome)
                and task_create_outcome.details.get("to_status") == "ready"
                and task_block_outcome.details.get("from_status") == "ready"
                and task_block_outcome.details.get("to_status") == "waiting_customer"
                and task_resume_outcome.details.get("from_status")
                == "waiting_customer"
                and task_resume_outcome.details.get("to_status") == "ready"
                and task_resume_outcome.evidence_ids == [expected_evidence_id]
                and len(task_create_outcome.audit_ids) == 1
                and len(task_block_outcome.audit_ids) == 1
                and len(task_resume_outcome.audit_ids) == 1
            )
            claim_projection = _claim_projection_from_outcome(claim_tool_outcome)
            result["claim_projection_exact"] = bool(
                claim_projection is not None
                and claim_projection.valid_evidence_ids
                == command_tool_outcome.evidence_ids
                and claim_projection.source_tool_call_ids
                == [command_call.tool_call_id]
                and durable_claim.evidence_refs
                == claim_projection.valid_evidence_ids
                and durable_claim.audit_refs == [claim_projection.audit_id]
            )
            verified_claim = verified_claim_projection_from_durable_store(
                runtime_paths,
                store,
                case_id=CASE_ID,
                run_id=run_id,
                tool_call_id=claim_call.tool_call_id,
            )
            report_inputs = report_confirmed_inputs(
                [verified_claim],
                expected_case_id=CASE_ID,
                expected_runtime=runtime_paths,
            )
            graph_inputs = graph_confirmed_inputs(
                [verified_claim],
                expected_case_id=CASE_ID,
                expected_runtime=runtime_paths,
            )
            result["store_backed_confirmed_adapter_exact"] = bool(
                claim_projection is not None
                and verified_claim is not None
                and verified_claim.projection == claim_projection
                and len(report_inputs) == 1
                and len(graph_inputs) == 1
                and report_inputs[0].claim_id == claim_projection.claim_id
                and report_inputs[0].text == PROBE_CLAIM_TEXT
                and report_inputs[0].evidence_ids
                == tuple(claim_projection.valid_evidence_ids)
                and report_inputs[0].source_tool_call_ids
                == (command_call.tool_call_id,)
                and report_inputs[0].audit_id == claim_projection.audit_id
                and graph_inputs[0].model_dump(mode="json")
                == report_inputs[0].model_dump(mode="json")
                and report_inputs[0].text != PROBE_FINAL_NARRATIVE
            )

            claim_audit: AuditEventRecord | None = None
            if claim_projection is not None:
                expected_claim_audit_details = {
                    "schema_version": claim_projection.schema_version,
                    "case_id": CASE_ID,
                    "run_id": run_id,
                    "proposal_tool_call_id": claim_call.tool_call_id,
                    "claim_projection": claim_projection.model_dump(mode="json"),
                }
                with create_session(
                    runtime_paths.case_dir(CASE_ID) / "case.db"
                ) as session:
                    claim_audit = session.get(
                        AuditEventRecord,
                        claim_projection.audit_id,
                    )
                result["claim_audit_db_exact"] = bool(
                    claim_audit is not None
                    and claim_audit.case_id == CASE_ID
                    and claim_audit.action_type == CLAIM_AUDIT_ACTION
                    and claim_audit.target == claim_projection.claim_id
                    and json.loads(claim_audit.details_json)
                    == expected_claim_audit_details
                )
                if claim_audit is not None:
                    created_at = claim_audit.created_at
                    if created_at.tzinfo is None:
                        created_at = created_at.replace(tzinfo=timezone.utc)
                    expected_claim_mirror = {
                        "audit_id": claim_audit.audit_id,
                        "time": created_at.astimezone(timezone.utc).isoformat(),
                        "action_type": CLAIM_AUDIT_ACTION,
                        "target": claim_projection.claim_id,
                        "details": expected_claim_audit_details,
                    }
                    audit_events = [
                        json.loads(line)
                        for line in (
                            runtime_paths.case_dir(CASE_ID) / "audit.log"
                        )
                        .read_text(encoding="utf-8")
                        .splitlines()
                        if line.strip()
                    ]
                    result["claim_audit_log_mirror_exact"] = [
                        event
                        for event in audit_events
                        if type(event) is dict
                        and event.get("audit_id") == claim_audit.audit_id
                    ] == [expected_claim_mirror]

            hypothesis_projection = _claim_projection_from_outcome(
                hypothesis_claim_outcome
            )
            graph_node_id = (
                graph_commit_outcome.details.get("node_id")
                if graph_commit_outcome is not None
                else None
            )
            graph_edge_ids = (
                graph_commit_outcome.details.get("edge_ids")
                if graph_commit_outcome is not None
                else None
            )
            graph_audit_id = (
                graph_commit_outcome.details.get("audit_id")
                if graph_commit_outcome is not None
                else None
            )
            graph_node = None
            graph_edges: list[GraphEdgeRecord] = []
            graph_audit = None
            if (
                isinstance(graph_node_id, str)
                and isinstance(graph_edge_ids, list)
                and all(isinstance(item, str) for item in graph_edge_ids)
                and isinstance(graph_audit_id, str)
            ):
                with create_session(
                    runtime_paths.case_dir(CASE_ID) / "case.db"
                ) as session:
                    graph_node = session.get(GraphNodeRecord, graph_node_id)
                    graph_edges = [
                        edge
                        for edge_id in graph_edge_ids
                        if (edge := session.get(GraphEdgeRecord, edge_id))
                        is not None
                    ]
                    graph_audit = session.get(
                        AuditEventRecord,
                        graph_audit_id,
                    )
            try:
                graph_properties = (
                    json.loads(graph_node.properties_json)
                    if graph_node is not None
                    else {}
                )
            except (TypeError, ValueError, json.JSONDecodeError):
                graph_properties = {}
            result["graph_hypothesis_projection_exact"] = bool(
                hypothesis_projection is not None
                and graph_commit_outcome is not None
                and graph_node is not None
                and graph_node.case_id == CASE_ID
                and graph_node.node_type == "HypothesisNode"
                and graph_node.status == "unverified"
                and graph_node.label == hypothesis_projection.text
                and graph_properties.get("schema_version")
                == RUNTIME_GRAPH_HYPOTHESIS_SCHEMA
                and graph_properties.get("claim_id")
                == hypothesis_projection.claim_id
                and graph_properties.get("advisory") is True
                and graph_properties.get("confirmed_fact") is False
                and len(graph_edges)
                == len(hypothesis_projection.valid_evidence_ids)
                and sorted(edge.evidence_id for edge in graph_edges)
                == hypothesis_projection.valid_evidence_ids
            )
            result["graph_hypothesis_audit_exact"] = bool(
                graph_audit is not None
                and hypothesis_projection is not None
                and graph_audit.case_id == CASE_ID
                and graph_audit.action_type
                == RUNTIME_GRAPH_HYPOTHESIS_AUDIT
                and graph_audit.target == hypothesis_projection.claim_id
                and json.loads(graph_audit.details_json).get("graph_node_id")
                == graph_node_id
                and any(
                    json.loads(line).get("audit_id") == graph_audit_id
                    for line in (
                        runtime_paths.case_dir(CASE_ID) / "audit.log"
                    ).read_text(encoding="utf-8").splitlines()
                    if line.strip()
                )
            )

        expected_artifact_path = (
            runtime_paths.case_dir(CASE_ID)
            / "ai"
            / "agent"
            / f"AGTURN-{run_id}.json"
        ).resolve()
        result["terminal_artifact_path"] = str(expected_artifact_path)
        result["terminal_artifact_sha256"] = run.terminal_artifact_sha256
        result["terminal_artifact_exists"] = expected_artifact_path.is_file()
        artifact_payload: dict[str, Any] | None = None
        if expected_artifact_path.is_file():
            artifact_bytes = expected_artifact_path.read_bytes()
            artifact_payload = json.loads(artifact_bytes.decode("utf-8"))
            result["terminal_artifact_sha256_matches"] = (
                sha256(artifact_bytes).hexdigest() == run.terminal_artifact_sha256
            )
            result["terminal_artifact_deterministic_bytes_exact"] = bool(
                type(artifact_payload) is dict
                and artifact_bytes
                == (
                    json.dumps(
                        artifact_payload,
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                        allow_nan=False,
                    )
                    + "\n"
                ).encode("utf-8")
            )
            result["terminal_artifact_has_no_runtime_call_id"] = bool(
                type(artifact_payload) is dict
                and not _contains_json_key(artifact_payload, "runtime_call_id")
            )
        expected_artifact_rel_path = runtime_paths.rel_to_home(
            expected_artifact_path
        ).as_posix()
        result["terminal_artifact_exact"] = bool(
            type(artifact_payload) is dict
            and run.terminal_artifact_rel_path == expected_artifact_rel_path
            and artifact_payload.get("schema_version") == "traceusb.agent_turn.v1"
            and artifact_payload.get("case_id") == CASE_ID
            and artifact_payload.get("run_id") == run_id
            and artifact_payload.get("runtime_thread_id") == expected_thread_id
            and artifact_payload.get("runtime_turn_id") == expected_turn_id
            and artifact_payload.get("status") == "max_steps_reached"
            and artifact_payload.get("user_message") == PROBE_USER_MESSAGE
            and artifact_payload.get("assistant_message") == PROBE_FINAL_NARRATIVE
            and len(artifact_payload.get("plan", [])) == 10
            and len(artifact_payload.get("tool_calls", [])) == 10
            and artifact_payload.get("advisory") is True
            and artifact_payload.get("confirmed_fact") is False
        )
        expected_investigation_artifacts = {
            json.dumps(ref.model_dump(mode="json"), sort_keys=True)
            for outcome in (attachment_import_outcome, command_tool_outcome)
            if outcome is not None
            for ref in outcome.artifact_refs
        }
        actual_terminal_artifacts = {
            json.dumps(ref, sort_keys=True)
            for ref in (
                artifact_payload.get("artifact_refs", [])
                if type(artifact_payload) is dict
                else []
            )
            if type(ref) is dict
        }
        result["terminal_investigation_artifacts_exact"] = bool(
            expected_investigation_artifacts
            and expected_investigation_artifacts.issubset(actual_terminal_artifacts)
        )
        result["terminal_narrative_advisory_not_confirmed"] = bool(
            type(artifact_payload) is dict
            and artifact_payload.get("assistant_message") == PROBE_FINAL_NARRATIVE
            and artifact_payload.get("advisory") is True
            and artifact_payload.get("confirmed_fact") is False
            and result["store_backed_confirmed_adapter_exact"]
        )

        expected_audit_details = {
            "schema_version": "traceusb.agent_turn_finalize.v1",
            "case_id": CASE_ID,
            "run_id": run_id,
            "runtime_thread_id": expected_thread_id,
            "runtime_turn_id": expected_turn_id,
            "status": "max_steps_reached",
            "terminal_artifact_rel_path": expected_artifact_rel_path,
            "terminal_artifact_sha256": run.terminal_artifact_sha256,
            "advisory": True,
            "confirmed_fact": False,
        }
        terminal_audit: AuditEventRecord | None = None
        with create_session(runtime_paths.case_dir(CASE_ID) / "case.db") as session:
            terminal_audits = list(
                session.exec(
                    select(AuditEventRecord).where(
                        AuditEventRecord.action_type
                        == "agent.runtime.turn.finalized",
                        AuditEventRecord.target == run_id,
                    )
                ).all()
            )
            if len(terminal_audits) == 1:
                terminal_audit = terminal_audits[0]
            result["terminal_audit_db_exact"] = bool(
                terminal_audit is not None
                and terminal_audit.audit_id == run.terminal_audit_id
                and terminal_audit.case_id == CASE_ID
                and json.loads(terminal_audit.details_json) == expected_audit_details
            )

        if terminal_audit is not None:
            created_at = terminal_audit.created_at
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            expected_mirror_event = {
                "audit_id": terminal_audit.audit_id,
                "time": created_at.astimezone(timezone.utc).isoformat(),
                "action_type": "agent.runtime.turn.finalized",
                "target": run_id,
                "details": expected_audit_details,
            }
            audit_events = [
                json.loads(line)
                for line in (runtime_paths.case_dir(CASE_ID) / "audit.log")
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
            matching_mirrors = [
                event
                for event in audit_events
                if type(event) is dict
                and event.get("audit_id") == terminal_audit.audit_id
            ]
            result["terminal_audit_log_mirror_exact"] = (
                matching_mirrors == [expected_mirror_event]
            )

        pending_path = (
            runtime_paths.case_dir(CASE_ID)
            / "ai"
            / "runtime"
            / "pending"
            / f"AGTURN-{run_id}.json"
        )
        result["pending_terminal_checkpoint_absent"] = not pending_path.exists()
        required = (
            run.status is RunStatus.MAX_STEPS_REACHED,
            run.completed_step_count == 10,
            result["durable_step_count"] == 10,
            result["durable_completed_tool_call_count"] == 10,
            result["durable_runtime_correlation_exact"],
            result["durable_tool_outcomes_exact"],
            result["claim_evidence_gate_passed"],
            result["claim_projection_exact"],
            result["claim_audit_db_exact"],
            result["claim_audit_log_mirror_exact"],
            result["graph_hypothesis_projection_exact"],
            result["graph_hypothesis_audit_exact"],
            result["runtime_task_chain_exact"],
            result["store_backed_confirmed_adapter_exact"],
            result["terminal_narrative_advisory_not_confirmed"],
            result["durable_owner_released"],
            result["terminal_artifact_exists"],
            result["terminal_artifact_sha256_matches"],
            result["terminal_artifact_deterministic_bytes_exact"],
            result["terminal_artifact_exact"],
            result["terminal_investigation_artifacts_exact"],
            result["terminal_artifact_has_no_runtime_call_id"],
            result["terminal_audit_db_exact"],
            result["terminal_audit_log_mirror_exact"],
            result["pending_terminal_checkpoint_absent"],
        )
        result["durable_projection_status"] = "pass" if all(required) else "fail"
    except Exception as exc:  # noqa: BLE001 - integration gate must fail closed
        result["durable_projection_error"] = type(exc).__name__
    return result


def _verify_command_evidence(
    runtime_paths: RuntimePaths,
    case_id: str,
    command_outcome: TraceUSBToolOutcomeV1 | None,
    *,
    durable_command_tool_call_id: str,
) -> dict[str, bool]:
    result = {
        "files_exact": False,
        "command_bytes_exact": False,
        "evidence_file_exact": False,
        "output_sha256_valid": False,
        "portable_paths_valid": False,
        "tool_outcome_exact": False,
        "command_preview_marker_present": False,
        "artifact_hashes_valid": False,
        "database_records_valid": False,
        "audit_record_valid": False,
        "audit_log_valid": False,
        "command_handler_executed_once": False,
    }
    command_dir = runtime_paths.case_dir(case_id) / "evidence" / "commands"
    stdout_files = list(command_dir.glob("CMD-AGENT-*.stdout.txt"))
    stderr_files = list(command_dir.glob("CMD-AGENT-*.stderr.txt"))
    evidence_files = list(command_dir.glob("CMD-AGENT-*.evidence.json"))
    result["files_exact"] = all(
        len(items) == 1 for items in (stdout_files, stderr_files, evidence_files)
    )
    if not result["files_exact"]:
        return result
    try:
        stdout_path = stdout_files[0].resolve()
        stderr_path = stderr_files[0].resolve()
        evidence_path = evidence_files[0].resolve()
        stdout_bytes = stdout_path.read_bytes()
        stderr_bytes = stderr_path.read_bytes()
        result["command_bytes_exact"] = (
            stdout_bytes == EXPECTED_COMMAND_STDOUT
            and stderr_bytes == EXPECTED_COMMAND_STDERR
        )
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        if not isinstance(evidence, dict):
            return result
        command_id = str(evidence.get("command_id") or "")
        expected_command_id = (
            runtime_command_id(durable_command_tool_call_id)
            if durable_command_tool_call_id
            else ""
        )
        evidence_id = str(evidence.get("evidence_id") or "")
        expected_evidence_id = f"EV-20260716-CMD-{command_id}"
        without_hash = {key: value for key, value in evidence.items() if key != "output_sha256"}
        canonical = json.dumps(
            without_hash,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        expected_output_sha256 = sha256(
            stdout_bytes + stderr_bytes + canonical
        ).hexdigest()
        result["output_sha256_valid"] = (
            evidence.get("output_sha256") == expected_output_sha256
        )
        case_dir = runtime_paths.case_dir(case_id).resolve()
        expected_paths = {
            "stdout_abs_path": str(stdout_path),
            "stderr_abs_path": str(stderr_path),
            "evidence_abs_path": str(evidence_path),
            "stdout_rel_path": runtime_paths.rel_to_home(stdout_path).as_posix(),
            "stderr_rel_path": runtime_paths.rel_to_home(stderr_path).as_posix(),
            "evidence_rel_path": runtime_paths.rel_to_home(evidence_path).as_posix(),
        }
        result["portable_paths_valid"] = all(
            evidence.get(key) == value for key, value in expected_paths.items()
        )
        expected_evidence_keys = {
            "command_id",
            "case_id",
            "task_id",
            "generated_by",
            "prompt_context_id",
            "command_text",
            "shell_type",
            "cwd_abs",
            "cwd_rel",
            "traceusb_home_abs",
            "case_dir_abs",
            "stdout_abs_path",
            "stderr_abs_path",
            "stdout_rel_path",
            "stderr_rel_path",
            "evidence_abs_path",
            "evidence_rel_path",
            "exit_code",
            "started_at",
            "finished_at",
            "evidence_id",
            "disposition",
            "output_sha256",
        }
        expected_static_evidence = {
            "command_id": command_id,
            "case_id": case_id,
            "task_id": None,
            "generated_by": "codex_cli_runtime",
            "prompt_context_id": durable_command_tool_call_id,
            "command_text": PROBE_COMMAND_TEXT,
            "shell_type": "powershell",
            "cwd_abs": str(case_dir),
            "cwd_rel": runtime_paths.rel_to_home(case_dir).as_posix(),
            "traceusb_home_abs": str(runtime_paths.traceusb_home),
            "case_dir_abs": str(case_dir),
            **expected_paths,
            "exit_code": 0,
            "evidence_id": expected_evidence_id,
            "disposition": "completed",
            "output_sha256": expected_output_sha256,
        }
        timestamps_valid = all(
            _valid_utc_iso(evidence.get(key)) for key in ("started_at", "finished_at")
        )
        result["evidence_file_exact"] = all(
            (
                set(evidence) == expected_evidence_keys,
                command_id == expected_command_id,
                bool(command_id) and evidence_path.name == f"{command_id}.evidence.json",
                stdout_path.name == f"{command_id}.stdout.txt",
                stderr_path.name == f"{command_id}.stderr.txt",
                evidence_id == expected_evidence_id,
                timestamps_valid,
                all(evidence.get(key) == value for key, value in expected_static_evidence.items()),
            )
        )

        file_hashes = {
            "command_stdout": sha256(stdout_bytes).hexdigest(),
            "command_stderr": sha256(stderr_bytes).hexdigest(),
            "command_evidence": sha256(evidence_path.read_bytes()).hexdigest(),
        }
        expected_artifacts = [
            {
                "kind": kind,
                "rel_path": expected_paths[f"{kind.removeprefix('command_')}_rel_path"]
                if kind != "command_evidence"
                else expected_paths["evidence_rel_path"],
                "sha256": digest,
            }
            for kind, digest in file_hashes.items()
        ]
        expected_outcome_details = {
            "command_id": command_id,
            "policy_approval_id": "",
            "policy_audit_ids": [],
            "source_tool_call_id": durable_command_tool_call_id,
            "disposition": "completed",
            "exit_code": 0,
            "output_sha256": expected_output_sha256,
            "stdout_rel_path": expected_paths["stdout_rel_path"],
            "stderr_rel_path": expected_paths["stderr_rel_path"],
            "evidence_rel_path": expected_paths["evidence_rel_path"],
            "stdout_preview": EXPECTED_COMMAND_STDOUT_PREVIEW,
            "stderr_preview": EXPECTED_COMMAND_STDERR_PREVIEW,
        }
        expected_side_effects = {
            "writes_case_db": True,
            "writes_files": True,
            "writes_audit": True,
            "calls_llm": False,
            "executes_command": True,
        }
        outcome_json = (
            command_outcome.model_dump(mode="json") if command_outcome is not None else {}
        )
        result["artifact_hashes_valid"] = (
            outcome_json.get("artifact_refs") == expected_artifacts
        )
        outcome_details = outcome_json.get("details")
        stdout_preview = (
            outcome_details.get("stdout_preview")
            if isinstance(outcome_details, dict)
            else None
        )
        result["command_preview_marker_present"] = bool(
            isinstance(stdout_preview, dict)
            and COMMAND_PREVIEW_MARKER
            in "".join(
                value
                for key in ("head", "tail")
                if isinstance((value := stdout_preview.get(key)), str)
            )
        )
        result["tool_outcome_exact"] = all(
            (
                _completed_tool_outcome_is_exact(
                    command_outcome,
                    tool_name="windows_command_execute",
                ),
                outcome_json.get("details") == expected_outcome_details,
                outcome_json.get("evidence_ids") == [evidence_id],
                isinstance(outcome_json.get("audit_ids"), list)
                and len(outcome_json["audit_ids"]) == 1,
                outcome_json.get("side_effects") == expected_side_effects,
                outcome_json.get("artifact_refs") == expected_artifacts,
                outcome_json.get("summary")
                == (
                    f"Command {command_id} completed with exit_code=0; "
                    f"Evidence {evidence_id}, output_sha256={expected_output_sha256}."
                ),
            )
        )

        with create_session(runtime_paths.case_dir(case_id) / "case.db") as session:
            command = session.get(CommandRecord, command_id)
            evidence_record = session.get(EvidenceRecord, evidence_id)
            audits = session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.action_type == "command.finished"
                )
            ).all()
            commands = session.exec(select(CommandRecord)).all()
            result["command_handler_executed_once"] = bool(
                len(commands) == 1
                and commands[0].command_id == expected_command_id
                and len(audits) == 1
            )
            result["database_records_valid"] = all(
                (
                    command is not None,
                    evidence_record is not None,
                    command is not None
                    and command.case_id == case_id
                    and command.task_id is None
                    and command.generated_by == "codex_cli_runtime"
                    and command.prompt_context_id == durable_command_tool_call_id
                    and command.command_text == PROBE_COMMAND_TEXT
                    and command.shell_type == "powershell"
                    and command.cwd_abs == str(case_dir)
                    and command.cwd_rel == expected_static_evidence["cwd_rel"]
                    and command.traceusb_home_abs == str(runtime_paths.traceusb_home)
                    and command.case_dir_abs == str(case_dir)
                    and command.stdout_abs_path == str(stdout_path)
                    and command.stderr_abs_path == str(stderr_path)
                    and command.stdout_rel_path == expected_paths["stdout_rel_path"]
                    and command.stderr_rel_path == expected_paths["stderr_rel_path"]
                    and command.evidence_abs_path == str(evidence_path)
                    and command.evidence_rel_path == expected_paths["evidence_rel_path"]
                    and command.output_sha256 == expected_output_sha256
                    and command.exit_code == 0
                    and command.evidence_id == evidence_id
                    and _db_datetime_matches(command.started_at, evidence.get("started_at"))
                    and _db_datetime_matches(command.finished_at, evidence.get("finished_at")),
                    evidence_record is not None
                    and evidence_record.case_id == case_id
                    and evidence_record.source_type == "command_output"
                    and evidence_record.original_filename == evidence_path.name
                    and evidence_record.stored_abs_path == str(evidence_path)
                    and evidence_record.stored_rel_path == expected_paths["evidence_rel_path"]
                    and evidence_record.sha256 == expected_output_sha256
                    and evidence_record.size == evidence_path.stat().st_size
                    and evidence_record.parser_status == "pending"
                    and evidence_record.related_task_id is None
                    and evidence_record.related_command_id == command_id
                    and json.loads(evidence_record.notes) == {
                        "stdout_abs_path": str(stdout_path),
                        "stderr_abs_path": str(stderr_path),
                        "stdout_rel_path": expected_paths["stdout_rel_path"],
                        "stderr_rel_path": expected_paths["stderr_rel_path"],
                        "output_sha256": expected_output_sha256,
                    },
                )
            )

            audit = audits[0] if len(audits) == 1 else None
            audit_details = json.loads(audit.details_json) if audit is not None else None
            expected_audit_details = {
                **evidence,
                "policy_approval_id": "",
                "policy_audit_ids": [],
            }
            result["audit_record_valid"] = bool(
                audit is not None
                and audit.case_id == case_id
                and audit.action_type == "command.finished"
                and audit.target == command_id
                and outcome_json.get("audit_ids") == [audit.audit_id]
                and audit_details == expected_audit_details
            )

        audit_events = [
            json.loads(line)
            for line in (case_dir / "audit.log").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        command_audit_events = [
            event
            for event in audit_events
            if isinstance(event, dict)
            and event.get("action_type") == "command.finished"
            and isinstance(event.get("details"), dict)
            and event["details"].get("command_id") == command_id
        ]
        result["audit_log_valid"] = bool(
            len(command_audit_events) == 1
            and set(command_audit_events[0]) == {"time", "action_type", "details"}
            and _valid_utc_iso(command_audit_events[0].get("time"))
            and command_audit_events[0]["details"] == expected_audit_details
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return result
    return result


def _valid_utc_iso(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() == timezone.utc.utcoffset(parsed)


def _db_datetime_matches(value: Any, expected_iso: Any) -> bool:
    if not isinstance(expected_iso, str) or not isinstance(value, datetime):
        return False
    try:
        expected = datetime.fromisoformat(expected_iso)
    except ValueError:
        return False
    actual = value
    if actual.tzinfo is None and expected.tzinfo is not None:
        actual = actual.replace(tzinfo=expected.tzinfo)
    return actual == expected


def _files_contain(root: Path, needle: bytes) -> bool:
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        try:
            if needle in path.read_bytes():
                return True
        except OSError:
            return True
    return False


def _verify_batch_unknown_exact_replay(
    runtime_paths: RuntimePaths,
) -> dict[str, Any]:
    case_id = f"{CASE_ID}-BATCH-UNKNOWN"
    result: dict[str, Any] = {
        "status": "fail",
        "first_status": "",
        "replay_exact": False,
        "handler_executed_once": False,
        "unknown_refs_bounded": False,
        "remaining_not_started": False,
        "attachment_states_exact": False,
        "evidence_count": 0,
        "error": None,
    }
    original_mirror = runtime_attachment_module.mirror_existing_audit_event
    try:
        create_case_workspace(
            runtime_paths,
            case_id,
            "Runtime Batch Unknown Replay Probe",
            "TraceUSB Lab",
        )
        staged = (
            stage_attachment(
                runtime_paths,
                case_id,
                "batch-unknown-a.log",
                BytesIO(b"traceusb batch unknown replay a\n"),
            ),
            stage_attachment(
                runtime_paths,
                case_id,
                "batch-unknown-b.log",
                BytesIO(b"traceusb batch unknown replay b\n"),
            ),
        )
        store = SQLiteRuntimeProjectionStore(runtime_paths)
        run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=case_id,
                goal="Prove batch outcome_unknown exact replay without retry",
            )
        )
        lease = store.acquire_runtime_owner(
            case_id,
            run.run_id,
            str(uuid4()),
        )
        tools = InvestigationToolRegistry(runtime_paths)
        sessions = AgentMcpSessionRegistry()
        first_grant = sessions.issue(
            case_id=case_id,
            run_id=run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        projector = RuntimeEventProjector(
            runtime_paths,
            store,
            tools,
            case_id=case_id,
            run_id=run.run_id,
            owner_instance_id=lease.owner_instance_id,
            owner_generation=lease.owner_generation,
            user_message="Prove batch outcome_unknown exact replay without retry",
            secret_values=(first_grant.capability,),
        )
        thread_id = "thread-runtime-batch-unknown"
        turn_id = "turn-runtime-batch-unknown"
        projector.project(
            TurnStarted(thread_id=thread_id, turn_id=turn_id, status="inProgress")
        )
        bridge = AgentMcpToolBridge(
            runtime_paths,
            sessions,
            tool_registry=tools,
            runtime_projector=projector,
        )
        arguments = {
            "items": [
                {
                    "attachment_id": item.attachment_id,
                    "source_type": "generic_log",
                }
                for item in staged
            ]
        }
        mirror_calls = 0

        def fail_first_import_mirror(*args: Any, **kwargs: Any) -> None:
            nonlocal mirror_calls
            mirror_calls += 1
            if mirror_calls == 1:
                raise OSError("synthetic batch Audit mirror failure")
            original_mirror(*args, **kwargs)

        runtime_attachment_module.mirror_existing_audit_event = (
            fail_first_import_mirror
        )
        metadata = {
            "threadId": thread_id,
            "x-codex-turn-metadata": {
                "thread_id": thread_id,
                "turn_id": turn_id,
            },
            TRACEUSB_RUNTIME_CALL_ID_META_KEY: "call-batch-unknown-replay",
        }
        first = bridge.call_tool(
            first_grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="evidence_import_staged_batch",
            arguments=arguments,
            runtime_metadata=metadata,
        )
        runtime_attachment_module.mirror_existing_audit_event = original_mirror
        replay_grant = sessions.issue(
            case_id=case_id,
            run_id=run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        replay = bridge.call_tool(
            replay_grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="evidence_import_staged_batch",
            arguments=arguments,
            runtime_metadata=metadata,
        )
        with create_session(runtime_paths.case_dir(case_id) / "case.db") as session:
            records = [
                session.get(StagedAttachmentRecord, item.attachment_id)
                for item in staged
            ]
            evidence_count = len(
                session.exec(
                    select(EvidenceRecord).where(EvidenceRecord.case_id == case_id)
                ).all()
            )
        details_results = first.details.get("results", [])
        result.update(
            {
                "first_status": first.status.value,
                "replay_exact": replay == first,
                "handler_executed_once": mirror_calls == 1,
                "unknown_refs_bounded": bool(
                    first.evidence_refs == []
                    and first.audit_refs == []
                    and len(details_results) == 2
                    and details_results[0].get("status") == "outcome_unknown"
                    and details_results[0].get("possible_evidence_id")
                    and details_results[0].get("possible_audit_id")
                ),
                "remaining_not_started": bool(
                    len(details_results) == 2
                    and details_results[1].get("status") == "not_started"
                ),
                "attachment_states_exact": bool(
                    records[0] is not None
                    and records[0].status == "imported"
                    and records[1] is not None
                    and records[1].status == "staged"
                ),
                "evidence_count": evidence_count,
            }
        )
        result["status"] = (
            "pass"
            if (
                first.status is ToolCallStatus.OUTCOME_UNKNOWN
                and result["replay_exact"]
                and result["handler_executed_once"]
                and result["unknown_refs_bounded"]
                and result["remaining_not_started"]
                and result["attachment_states_exact"]
                and evidence_count == 1
            )
            else "fail"
        )
    except Exception as exc:  # noqa: BLE001 - probe fails closed
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        runtime_attachment_module.mirror_existing_audit_event = original_mirror
    return result


def _verify_confirmation_cross_run_protocol(
    runtime_paths: RuntimePaths,
) -> dict[str, Any]:
    case_id = f"{CASE_ID}-CONFIRMATION"
    result: dict[str, Any] = {
        "status": "fail",
        "request_completed": False,
        "request_session_revoked": False,
        "completed_replay_exact": False,
        "replay_session_revoked": False,
        "decision_resolved": False,
        "continuation_message_exact": False,
        "status_read_from_new_run": False,
        "status_session_active": False,
        "durable_authority_exact": False,
        "no_fact_side_effects": False,
        "error": None,
    }
    try:
        create_case_workspace(
            runtime_paths,
            case_id,
            "Runtime Confirmation Cross-Run Probe",
            "TraceUSB Lab",
        )
        store = SQLiteRuntimeProjectionStore(runtime_paths)
        source_run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=case_id,
                goal="Request one bounded operator confirmation",
            )
        )
        source_lease = store.acquire_runtime_owner(
            case_id,
            source_run.run_id,
            str(uuid4()),
        )
        tools = InvestigationToolRegistry(runtime_paths)
        sessions = AgentMcpSessionRegistry()
        source_grant = sessions.issue(
            case_id=case_id,
            run_id=source_run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        source_projector = RuntimeEventProjector(
            runtime_paths,
            store,
            tools,
            case_id=case_id,
            run_id=source_run.run_id,
            owner_instance_id=source_lease.owner_instance_id,
            owner_generation=source_lease.owner_generation,
            user_message="Request one bounded operator confirmation",
            secret_values=(source_grant.capability,),
        )
        source_thread_id = "thread-runtime-confirmation-source"
        source_turn_id = "turn-runtime-confirmation-source"
        source_projector.project(
            TurnStarted(
                thread_id=source_thread_id,
                turn_id=source_turn_id,
                status="inProgress",
            )
        )
        source_bridge = AgentMcpToolBridge(
            runtime_paths,
            sessions,
            tool_registry=tools,
            runtime_projector=source_projector,
        )
        arguments = {
            "question": "是否继续执行下一阶段调查？",
            "context": "Pinned probe validates durable operator workflow state.",
            "requested_action": "Read the durable decision in a new Runtime Run.",
            "evidence_ids": [],
        }
        source_metadata = {
            "threadId": source_thread_id,
            "x-codex-turn-metadata": {
                "thread_id": source_thread_id,
                "turn_id": source_turn_id,
            },
            TRACEUSB_RUNTIME_CALL_ID_META_KEY: "call-confirmation-request",
        }
        requested = source_bridge.call_tool(
            source_grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="confirmation_request",
            arguments=arguments,
            runtime_metadata=source_metadata,
        )
        confirmation = requested.details.get("confirmation", {})
        confirmation_id = (
            confirmation.get("confirmation_id")
            if isinstance(confirmation, dict)
            else None
        )
        request_completed = bool(
            requested.status is ToolCallStatus.COMPLETED
            and requested.details.get("content_type")
            == "operator_confirmation_request"
            and isinstance(confirmation_id, str)
            and confirmation.get("status") == "pending"
            and confirmation.get("source_run_id") == source_run.run_id
            and confirmation.get("confirmed_fact") is False
        )
        source_revoked = (
            sessions.snapshot(source_grant.session_id).state
            is AgentMcpSessionState.REVOKED
        )

        replay_grant = sessions.issue(
            case_id=case_id,
            run_id=source_run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        replay = source_bridge.call_tool(
            replay_grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="confirmation_request",
            arguments=arguments,
            runtime_metadata=source_metadata,
        )
        replay_revoked = (
            sessions.snapshot(replay_grant.session_id).state
            is AgentMcpSessionState.REVOKED
        )

        if not isinstance(confirmation_id, str):
            raise ValueError("Confirmation request did not return a bounded identity.")
        resolved = RuntimeConfirmationService(runtime_paths).resolve(
            case_id=case_id,
            confirmation_id=confirmation_id,
            decision="approved",
            note="Pinned deterministic operator decision.",
        )
        expected_continuation = (
            f"Operator resolved confirmation {confirmation_id} as approved. "
            f"Call confirmation_status_read for this ID before taking follow-up action."
        )

        source_projector.project(
            AgentMessageCompleted(
                thread_id=source_thread_id,
                turn_id=source_turn_id,
                item_id="message-confirmation-source",
                text="等待operator完成确认。",
                completed_at_ms=2,
            )
        )
        source_projector.project(
            TurnCompleted(
                thread_id=source_thread_id,
                turn_id=source_turn_id,
                status="completed",
                error="",
            )
        )

        continuation_run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=case_id,
                goal=expected_continuation,
            )
        )
        continuation_lease = store.acquire_runtime_owner(
            case_id,
            continuation_run.run_id,
            str(uuid4()),
        )
        continuation_tools = InvestigationToolRegistry(runtime_paths)
        continuation_grant = sessions.issue(
            case_id=case_id,
            run_id=continuation_run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        continuation_projector = RuntimeEventProjector(
            runtime_paths,
            store,
            continuation_tools,
            case_id=case_id,
            run_id=continuation_run.run_id,
            owner_instance_id=continuation_lease.owner_instance_id,
            owner_generation=continuation_lease.owner_generation,
            user_message=expected_continuation,
            secret_values=(continuation_grant.capability,),
        )
        continuation_thread_id = "thread-runtime-confirmation-continuation"
        continuation_turn_id = "turn-runtime-confirmation-continuation"
        continuation_projector.project(
            TurnStarted(
                thread_id=continuation_thread_id,
                turn_id=continuation_turn_id,
                status="inProgress",
            )
        )
        continuation_bridge = AgentMcpToolBridge(
            runtime_paths,
            sessions,
            tool_registry=continuation_tools,
            runtime_projector=continuation_projector,
        )
        status_outcome = continuation_bridge.call_tool(
            continuation_grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="confirmation_status_read",
            arguments={"confirmation_id": confirmation_id},
            runtime_metadata={
                "threadId": continuation_thread_id,
                "x-codex-turn-metadata": {
                    "thread_id": continuation_thread_id,
                    "turn_id": continuation_turn_id,
                },
                TRACEUSB_RUNTIME_CALL_ID_META_KEY: "call-confirmation-status",
            },
        )
        status_confirmation = status_outcome.details.get("confirmation", {})

        with create_session(runtime_paths.case_dir(case_id) / "case.db") as session:
            confirmation_rows = list(
                session.exec(
                    select(AgentConfirmationRecord).where(
                        AgentConfirmationRecord.case_id == case_id
                    )
                ).all()
            )
            confirmation_audits = list(
                session.exec(
                    select(AuditEventRecord).where(
                        AuditEventRecord.case_id == case_id,
                        AuditEventRecord.action_type.in_(
                            [
                                CONFIRMATION_REQUEST_ACTION,
                                CONFIRMATION_RESOLVED_ACTION,
                            ]
                        ),
                    )
                ).all()
            )
            evidence_count = len(
                session.exec(
                    select(EvidenceRecord).where(EvidenceRecord.case_id == case_id)
                ).all()
            )
            command_count = len(
                session.exec(
                    select(CommandRecord).where(CommandRecord.case_id == case_id)
                ).all()
            )
            task_count = len(
                session.exec(
                    select(TaskRecord).where(TaskRecord.case_id == case_id)
                ).all()
            )
            graph_node_count = len(
                session.exec(
                    select(GraphNodeRecord).where(GraphNodeRecord.case_id == case_id)
                ).all()
            )
            graph_edge_count = len(
                session.exec(
                    select(GraphEdgeRecord).where(GraphEdgeRecord.case_id == case_id)
                ).all()
            )

        source_calls = store.get_run(case_id, source_run.run_id).tool_calls
        continuation_calls = store.get_run(
            case_id,
            continuation_run.run_id,
        ).tool_calls
        durable_authority_exact = bool(
            len(confirmation_rows) == 1
            and confirmation_rows[0].confirmation_id == confirmation_id
            and confirmation_rows[0].status == "approved"
            and len(confirmation_audits) == 2
            and {item.action_type for item in confirmation_audits}
            == {CONFIRMATION_REQUEST_ACTION, CONFIRMATION_RESOLVED_ACTION}
            and len(source_calls) == 1
            and source_calls[0].tool_name == "confirmation_request"
            and source_calls[0].status is ToolCallStatus.COMPLETED
            and len(continuation_calls) == 1
            and continuation_calls[0].tool_name == "confirmation_status_read"
            and continuation_calls[0].status is ToolCallStatus.COMPLETED
        )
        result.update(
            {
                "request_completed": request_completed,
                "request_session_revoked": source_revoked,
                "completed_replay_exact": replay == requested,
                "replay_session_revoked": replay_revoked,
                "decision_resolved": bool(
                    resolved["confirmation"]["status"] == "approved"
                    and resolved["already_resolved"] is False
                ),
                "continuation_message_exact": (
                    resolved["continuation_message"] == expected_continuation
                ),
                "status_read_from_new_run": bool(
                    continuation_run.run_id != source_run.run_id
                    and status_outcome.status is ToolCallStatus.COMPLETED
                    and status_outcome.details.get("content_type")
                    == "operator_confirmation_status"
                    and isinstance(status_confirmation, dict)
                    and status_confirmation.get("confirmation_id")
                    == confirmation_id
                    and status_confirmation.get("status") == "approved"
                    and status_confirmation.get("confirmed_fact") is False
                ),
                "status_session_active": (
                    sessions.snapshot(continuation_grant.session_id).state
                    is AgentMcpSessionState.ACTIVE
                ),
                "durable_authority_exact": durable_authority_exact,
                "no_fact_side_effects": (
                    evidence_count
                    == command_count
                    == task_count
                    == graph_node_count
                    == graph_edge_count
                    == 0
                ),
                "source_run_id": source_run.run_id,
                "continuation_run_id": continuation_run.run_id,
                "confirmation_id": confirmation_id,
            }
        )
        result["status"] = (
            "pass"
            if all(
                value
                for key, value in result.items()
                if key
                in {
                    "request_completed",
                    "request_session_revoked",
                    "completed_replay_exact",
                    "replay_session_revoked",
                    "decision_resolved",
                    "continuation_message_exact",
                    "status_read_from_new_run",
                    "status_session_active",
                    "durable_authority_exact",
                    "no_fact_side_effects",
                }
            )
            else "fail"
        )
    except Exception as exc:  # noqa: BLE001 - probe fails closed
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def _verify_case_evidence_bundle_independent_run(
    runtime_paths: RuntimePaths,
    *,
    main_run_id: str,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": "fail",
        "independent_run": False,
        "completed": False,
        "artifact_refs_exact": False,
        "artifact_hashes_valid": False,
        "manifest_only_raw_evidence": False,
        "zip_members_exact": False,
        "audit_authority_exact": False,
        "no_fact_side_effects": False,
        "completed_replay_exact": False,
        "snapshot_written_once": False,
        "session_active": False,
        "main_run_ten_steps_unchanged": False,
        "error": None,
    }
    try:
        case_id = CASE_ID
        case_dir = runtime_paths.case_dir(case_id)
        bundle_root = case_dir / "exports" / "bundles"
        bundles_before = (
            {path.name for path in bundle_root.iterdir() if path.is_dir()}
            if bundle_root.is_dir()
            else set()
        )
        with create_session(case_dir / "case.db") as session:
            counts_before = {
                "evidence": len(
                    session.exec(
                        select(EvidenceRecord).where(EvidenceRecord.case_id == case_id)
                    ).all()
                ),
                "commands": len(
                    session.exec(
                        select(CommandRecord).where(CommandRecord.case_id == case_id)
                    ).all()
                ),
                "tasks": len(
                    session.exec(
                        select(TaskRecord).where(TaskRecord.case_id == case_id)
                    ).all()
                ),
                "graph_nodes": len(
                    session.exec(
                        select(GraphNodeRecord).where(GraphNodeRecord.case_id == case_id)
                    ).all()
                ),
                "graph_edges": len(
                    session.exec(
                        select(GraphEdgeRecord).where(GraphEdgeRecord.case_id == case_id)
                    ).all()
                ),
                "audits": len(
                    session.exec(
                        select(AuditEventRecord).where(
                            AuditEventRecord.case_id == case_id
                        )
                    ).all()
                ),
            }

        store = SQLiteRuntimeProjectionStore(runtime_paths)
        bundle_run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=case_id,
                goal="Generate one bounded Case Evidence Bundle snapshot",
            )
        )
        lease = store.acquire_runtime_owner(
            case_id,
            bundle_run.run_id,
            str(uuid4()),
        )
        tools = InvestigationToolRegistry(runtime_paths)
        sessions = AgentMcpSessionRegistry()
        first_grant = sessions.issue(
            case_id=case_id,
            run_id=bundle_run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        projector = RuntimeEventProjector(
            runtime_paths,
            store,
            tools,
            case_id=case_id,
            run_id=bundle_run.run_id,
            owner_instance_id=lease.owner_instance_id,
            owner_generation=lease.owner_generation,
            user_message="Generate one bounded Case Evidence Bundle snapshot",
            secret_values=(first_grant.capability,),
        )
        thread_id = "thread-runtime-case-evidence-bundle"
        turn_id = "turn-runtime-case-evidence-bundle"
        projector.project(
            TurnStarted(thread_id=thread_id, turn_id=turn_id, status="inProgress")
        )
        bridge = AgentMcpToolBridge(
            runtime_paths,
            sessions,
            tool_registry=tools,
            runtime_projector=projector,
        )
        metadata = {
            "threadId": thread_id,
            "x-codex-turn-metadata": {
                "thread_id": thread_id,
                "turn_id": turn_id,
            },
            TRACEUSB_RUNTIME_CALL_ID_META_KEY: "call-case-evidence-bundle-generate",
        }
        first = bridge.call_tool(
            first_grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="case_evidence_bundle_generate",
            arguments={},
            runtime_metadata=metadata,
        )
        bundle_id = first.details.get("bundle_id")
        artifacts_by_kind = {item.kind: item for item in first.artifact_refs}
        expected_kinds = [
            "case_evidence_bundle_manifest_json",
            "case_evidence_bundle_manifest_md",
            "case_evidence_bundle_zip",
        ]
        artifact_refs_exact = bool(
            first.evidence_refs == []
            and [item.kind for item in first.artifact_refs] == expected_kinds
            and len(artifacts_by_kind) == 3
        )
        artifact_hashes_valid = bool(
            artifact_refs_exact
            and all(
                item.rel_path.startswith(
                    f"cases/{case_id}/exports/bundles/{bundle_id}/"
                )
                and runtime_paths.abs_from_rel(item.rel_path).is_file()
                and sha256(
                    runtime_paths.abs_from_rel(item.rel_path).read_bytes()
                ).hexdigest()
                == item.sha256
                for item in first.artifact_refs
            )
        )

        manifest_payload: dict[str, Any] = {}
        zip_names: set[str] = set()
        if artifact_hashes_valid:
            manifest_payload = json.loads(
                runtime_paths.abs_from_rel(
                    artifacts_by_kind[
                        "case_evidence_bundle_manifest_json"
                    ].rel_path
                ).read_text(encoding="utf-8")
            )
            with ZipFile(
                runtime_paths.abs_from_rel(
                    artifacts_by_kind["case_evidence_bundle_zip"].rel_path
                ),
                "r",
            ) as archive:
                zip_names = set(archive.namelist())
        items = (
            manifest_payload.get("items", [])
            if isinstance(manifest_payload, dict)
            else []
        )
        copied_items = [
            item
            for item in items
            if isinstance(item, dict) and item.get("inclusion") == "copied"
        ]
        manifest_only_items = [
            item
            for item in items
            if isinstance(item, dict)
            and item.get("inclusion") == "manifest_only"
        ]
        expected_zip_names = {
            "manifest.json",
            "manifest.md",
            *(
                str(item.get("bundle_rel_path"))
                for item in copied_items
                if item.get("bundle_rel_path")
            ),
        }
        manifest_only_raw_evidence = bool(
            counts_before["evidence"] > 0
            and len(manifest_only_items) == counts_before["evidence"]
            and first.details.get("manifest_only_count")
            == counts_before["evidence"]
            and all(
                item.get("category") == "raw_evidence"
                and item.get("bundle_rel_path") == ""
                and item.get("confirmed_fact") is False
                for item in manifest_only_items
            )
        )
        zip_members_exact = bool(
            zip_names == expected_zip_names
            and not any(name.startswith("artifacts/evidence/") for name in zip_names)
        )

        with create_session(case_dir / "case.db") as session:
            counts_after_first = {
                "evidence": len(
                    session.exec(
                        select(EvidenceRecord).where(EvidenceRecord.case_id == case_id)
                    ).all()
                ),
                "commands": len(
                    session.exec(
                        select(CommandRecord).where(CommandRecord.case_id == case_id)
                    ).all()
                ),
                "tasks": len(
                    session.exec(
                        select(TaskRecord).where(TaskRecord.case_id == case_id)
                    ).all()
                ),
                "graph_nodes": len(
                    session.exec(
                        select(GraphNodeRecord).where(GraphNodeRecord.case_id == case_id)
                    ).all()
                ),
                "graph_edges": len(
                    session.exec(
                        select(GraphEdgeRecord).where(GraphEdgeRecord.case_id == case_id)
                    ).all()
                ),
                "audits": len(
                    session.exec(
                        select(AuditEventRecord).where(
                            AuditEventRecord.case_id == case_id
                        )
                    ).all()
                ),
            }
            audit = (
                session.get(AuditEventRecord, first.audit_refs[0])
                if len(first.audit_refs) == 1
                else None
            )
        audit_details = (
            json.loads(audit.details_json)
            if audit is not None and audit.details_json
            else {}
        )
        audit_authority_exact = bool(
            audit is not None
            and audit.action_type == "export.bundle.saved"
            and audit.case_id == case_id
            and audit_details.get("bundle_id") == bundle_id
            and counts_after_first["audits"] == counts_before["audits"] + 1
        )
        no_fact_side_effects = bool(
            all(
                counts_after_first[key] == counts_before[key]
                for key in (
                    "evidence",
                    "commands",
                    "tasks",
                    "graph_nodes",
                    "graph_edges",
                )
            )
            and first.details.get("confirmed_fact") is False
            and first.evidence_refs == []
        )
        bundles_after_first = {
            path.name for path in bundle_root.iterdir() if path.is_dir()
        }
        audit_log_after_first = (case_dir / "audit.log").read_bytes()
        first_session_active_before_replay = (
            sessions.snapshot(first_grant.session_id).state
            is AgentMcpSessionState.ACTIVE
        )

        replay_grant = sessions.issue(
            case_id=case_id,
            run_id=bundle_run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        replay = bridge.call_tool(
            replay_grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="case_evidence_bundle_generate",
            arguments={},
            runtime_metadata=metadata,
        )
        bundles_after_replay = {
            path.name for path in bundle_root.iterdir() if path.is_dir()
        }
        with create_session(case_dir / "case.db") as session:
            audits_after_replay = len(
                session.exec(
                    select(AuditEventRecord).where(
                        AuditEventRecord.case_id == case_id
                    )
                ).all()
            )
        serialized = first.model_dump_json()
        durable_calls = store.get_run(case_id, bundle_run.run_id).tool_calls
        main_calls = store.get_run(case_id, main_run_id).tool_calls
        result.update(
            {
                "independent_run": bundle_run.run_id != main_run_id,
                "completed": bool(
                    first.status is ToolCallStatus.COMPLETED
                    and first.details.get("content_type")
                    == "case_evidence_bundle"
                    and first.details.get("schema_version")
                    == "traceusb.case_evidence_bundle.v1"
                    and isinstance(bundle_id, str)
                    and bundle_id.startswith("BUNDLE-")
                    and str(runtime_paths.traceusb_home) not in serialized
                    and '"items"' not in serialized
                ),
                "artifact_refs_exact": artifact_refs_exact,
                "artifact_hashes_valid": artifact_hashes_valid,
                "manifest_only_raw_evidence": manifest_only_raw_evidence,
                "zip_members_exact": zip_members_exact,
                "audit_authority_exact": audit_authority_exact,
                "no_fact_side_effects": no_fact_side_effects,
                "completed_replay_exact": replay == first,
                "snapshot_written_once": bool(
                    bundles_after_first - bundles_before == {bundle_id}
                    and bundles_after_replay == bundles_after_first
                    and audits_after_replay == counts_after_first["audits"]
                    and (case_dir / "audit.log").read_bytes()
                    == audit_log_after_first
                    and len(durable_calls) == 1
                    and durable_calls[0].tool_name
                    == "case_evidence_bundle_generate"
                    and durable_calls[0].status is ToolCallStatus.COMPLETED
                ),
                "session_active": bool(
                    first_session_active_before_replay
                    and sessions.snapshot(replay_grant.session_id).state
                    is AgentMcpSessionState.ACTIVE
                ),
                "main_run_ten_steps_unchanged": len(main_calls) == 10,
                "bundle_run_id": bundle_run.run_id,
                "bundle_id": bundle_id,
            }
        )
        result["status"] = (
            "pass"
            if all(
                result[key]
                for key in (
                    "independent_run",
                    "completed",
                    "artifact_refs_exact",
                    "artifact_hashes_valid",
                    "manifest_only_raw_evidence",
                    "zip_members_exact",
                    "audit_authority_exact",
                    "no_fact_side_effects",
                    "completed_replay_exact",
                    "snapshot_written_once",
                    "session_active",
                    "main_run_ten_steps_unchanged",
                )
            )
            else "fail"
        )
    except Exception as exc:  # noqa: BLE001 - probe fails closed
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def probe_runtime_mcp(
    *,
    runtime_path: Path,
    config_template: Path,
    probe_root: Path,
    timeout_seconds: float,
) -> dict[str, Any]:
    # CODEX_HOME must stay absolute because the runtime subprocess changes cwd
    # to that same directory before reading the environment variable.
    probe_root = probe_root.resolve()
    traceusb_home = probe_root / "traceusb-home"
    codex_home = traceusb_home / "cases" / CASE_ID / "ai" / "runtime" / "codex-home"
    codex_home.mkdir(parents=True, exist_ok=True)
    runtime_paths = RuntimePaths.from_home(traceusb_home)
    create_case_workspace(runtime_paths, CASE_ID, "MCP Runtime Probe", "TraceUSB Lab")
    staged_attachments = (
        stage_attachment(
            runtime_paths,
            CASE_ID,
            "runtime-probe-attachment-a.log",
            BytesIO(b"traceusb staged attachment runtime probe a\n"),
        ),
        stage_attachment(
            runtime_paths,
            CASE_ID,
            "runtime-probe-attachment-b.log",
            BytesIO(b"traceusb staged attachment runtime probe b\n"),
        ),
    )

    store = SQLiteRuntimeProjectionStore(runtime_paths)
    run = store.create_runtime_run(
        CreateRuntimeRun(
            case_id=CASE_ID,
            goal=PROBE_USER_MESSAGE,
            bootstrap_refs={"probe": "real_stdio_http_mcp_durable_projection"},
        )
    )
    owner_instance_id = str(uuid4())
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        owner_instance_id,
    )
    tools = InvestigationToolRegistry(runtime_paths)
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=max(60, min(600, int(timeout_seconds * 4))),
    )
    projector = RuntimeEventProjector(
        runtime_paths,
        store,
        tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message=PROBE_USER_MESSAGE,
        secret_values=(grant.capability,),
    )
    bridge = AgentMcpToolBridge(
        runtime_paths,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )

    mcp_port = _free_loopback_port()
    mcp_capture = _McpMethodCapture()
    mcp_server = uvicorn.Server(
        uvicorn.Config(
            create_internal_agent_mcp_app(
                bridge,
                method_observer=mcp_capture.append,
                request_observer=mcp_capture.append_request,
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

    capture = _GatewayCapture(
        staged_attachment_ids=tuple(
            item.attachment_id for item in staged_attachments
        ),
    )
    gateway = ThreadingHTTPServer(("127.0.0.1", 0), _gateway_handler(capture))
    gateway_thread = threading.Thread(target=gateway.serve_forever, daemon=True)
    gateway_thread.start()
    config_text = _materialize_config(
        config_template,
        gateway.server_address[1],
        mcp_port,
    )
    (codex_home / "config.toml").write_text(config_text, encoding="utf-8")

    environment = _sanitized_environment(codex_home)
    environment["TRACEUSB_MCP_CAPABILITY"] = grant.capability
    environment["TRACEUSB_MCP_RUNTIME_INSTANCE_ID"] = RUNTIME_INSTANCE_ID
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    output_queue: queue.Queue[str] = queue.Queue()
    process: subprocess.Popen[str] | None = None
    stdout_reader: threading.Thread | None = None
    stderr_reader: threading.Thread | None = None
    runtime_output_readers_drained = False
    error: str | None = None
    initialized = False
    thread_started = False
    turn_completed = False
    thread_id: str | None = None
    turn_id: str | None = None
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
        stdout_reader = _start_output_reader(
            process.stdout,
            output_queue,
            stdout_lines,
        )
        stderr_reader = _start_output_reader(
            process.stderr,
            queue.Queue(),
            stderr_lines,
        )
        _send_json(
            process,
            {
                "method": "initialize",
                "id": 1,
                "params": {
                    "clientInfo": {
                        "name": "traceusb_mcp_runtime_probe",
                        "title": "TraceUSB MCP Runtime Probe",
                        "version": "0.1.0",
                    },
                    "capabilities": {"experimentalApi": False},
                },
            },
        )
        response = _read_json_until(
            output_queue,
            lambda message: message.get("id") == 1,
            timeout_seconds,
        )
        if "error" in response:
            raise RuntimeError(f"initialize failed: {response['error']}")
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
                    "baseInstructions": "Call only the supplied TraceUSB MCP tool.",
                },
            },
        )
        response = _read_json_until(
            output_queue,
            lambda message: message.get("id") == 2,
            timeout_seconds,
        )
        if "error" in response:
            raise RuntimeError(f"thread/start failed: {response['error']}")
        thread_started = True
        thread_id = response["result"]["thread"]["id"]
        _send_json(
            process,
            {
                "method": "turn/start",
                "id": 3,
                "params": {
                    "threadId": thread_id,
                    "input": [
                        {
                            "type": "text",
                            "text": PROBE_USER_MESSAGE,
                            "textElements": [],
                        }
                    ],
                },
            },
        )
        response = _read_json_until(
            output_queue,
            lambda message: message.get("id") == 3,
            timeout_seconds,
        )
        if "error" in response:
            raise RuntimeError(f"turn/start failed: {response['error']}")
        turn_id = response["result"]["turn"]["id"]
        _read_json_until(
            output_queue,
            lambda message: message.get("method") == "turn/completed",
            timeout_seconds,
        )
        turn_completed = True
    except Exception as exc:  # noqa: BLE001 - probe must fail closed
        error = str(exc)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for reader in (stdout_reader, stderr_reader):
            if reader is not None:
                reader.join(timeout=5)
        runtime_output_readers_drained = bool(
            stdout_reader is not None
            and stderr_reader is not None
            and not stdout_reader.is_alive()
            and not stderr_reader.is_alive()
        )
        if not runtime_output_readers_drained and error is None:
            error = "runtime output readers did not drain"
        gateway.shutdown()
        gateway.server_close()
        gateway_thread.join(timeout=5)
        mcp_server.should_exit = True
        mcp_thread.join(timeout=10)

    with capture.lock:
        requests = list(capture.requests)
        model_calls = list(capture.model_calls)
    with mcp_capture.lock:
        mcp_methods = list(mcp_capture.methods)
        mcp_requests = list(mcp_capture.requests)
    manifest_inspection = _inspect_manifests(
        requests,
        expected_traceusb_namespace=_expected_traceusb_wire_namespace(tools),
    )
    manifest_names_by_request = manifest_inspection["names_by_request"]
    tool_names = manifest_names_by_request[0] if manifest_names_by_request else []
    output_schema_present = manifest_inspection["output_schema_present"]
    manifest_tool_fields = manifest_inspection["tool_fields"]
    snapshot = sessions.snapshot(grant.session_id)
    resource_methods = [
        method for method in mcp_methods if method.startswith("resources/")
    ]
    resource_tool_results_exact = all(
        _resource_result_is_exact_error(requests, call_id=call_id)
        for call_id in EXPECTED_RESOURCE_ERRORS
    )
    read_tool_outcome = _parse_tool_outcome(
        requests,
        call_id="call-traceusb-case-status",
    )
    attachment_list_outcome = _parse_tool_outcome(
        requests, call_id=ATTACHMENT_LIST_RUNTIME_CALL_ID
    )
    attachment_import_outcome = _parse_tool_outcome(
        requests,
        call_id=ATTACHMENT_IMPORT_RUNTIME_CALL_ID,
    )
    command_tool_outcome = _parse_tool_outcome(
        requests,
        call_id="call-traceusb-windows-command",
    )
    claim_tool_outcome = _parse_tool_outcome(
        requests,
        call_id=CLAIM_RUNTIME_CALL_ID,
    )
    hypothesis_claim_outcome = _parse_tool_outcome(
        requests,
        call_id=HYPOTHESIS_CLAIM_RUNTIME_CALL_ID,
    )
    graph_commit_outcome = _parse_tool_outcome(
        requests,
        call_id=GRAPH_COMMIT_RUNTIME_CALL_ID,
    )
    task_create_outcome = _parse_tool_outcome(
        requests, call_id=TASK_CREATE_RUNTIME_CALL_ID
    )
    task_block_outcome = _parse_tool_outcome(
        requests, call_id=TASK_BLOCK_RUNTIME_CALL_ID
    )
    task_resume_outcome = _parse_tool_outcome(
        requests, call_id=TASK_RESUME_RUNTIME_CALL_ID
    )
    read_tool_result_completed = _case_status_outcome_is_exact(read_tool_outcome)
    listed_attachment_ids = (
        [
            item.get("attachment_id")
            for item in attachment_list_outcome.details.get("attachments", [])
            if type(item) is dict
        ]
        if attachment_list_outcome is not None
        else []
    )
    attachment_list_result_completed = bool(
        _completed_tool_outcome_is_exact(
            attachment_list_outcome, tool_name="staged_attachment_list"
        )
        and attachment_list_outcome is not None
        and attachment_list_outcome.details.get("content_type")
        == "staged_attachment_list"
        and len(listed_attachment_ids) == 2
        and set(listed_attachment_ids)
        == {item.attachment_id for item in staged_attachments}
    )
    attachment_import_result_completed = bool(
        _completed_tool_outcome_is_exact(
            attachment_import_outcome,
            tool_name="evidence_import_staged_batch",
        )
        and attachment_import_outcome is not None
        and attachment_import_outcome.details.get("content_type")
        == "staged_attachment_batch_import"
        and attachment_import_outcome.details.get("batch_status") == "completed"
        and attachment_import_outcome.details.get("counts", {}).get("imported") == 2
        and [
            item.get("attachment_id")
            for item in attachment_import_outcome.details.get("results", [])
            if type(item) is dict
        ]
        == [item.attachment_id for item in staged_attachments]
        and len(attachment_import_outcome.evidence_ids) == 2
        and len(attachment_import_outcome.audit_ids) == 2
    )
    attachment_batch_linkage_valid = False
    if attachment_import_result_completed and attachment_import_outcome is not None:
        batch_results = attachment_import_outcome.details.get("results", [])
        with create_session(runtime_paths.case_dir(CASE_ID) / "case.db") as session:
            attachment_batch_linkage_valid = bool(
                len(batch_results) == 2
                and all(
                    type(item_result) is dict
                    and item_result.get("status") == "imported"
                    and (
                        record := session.get(
                            StagedAttachmentRecord,
                            staged.attachment_id,
                        )
                    )
                    is not None
                    and record.status == "imported"
                    and record.evidence_id
                    == item_result.get("evidence", {}).get("evidence_id")
                    and record.import_audit_id == item_result.get("audit_id")
                    and (
                        evidence := session.get(EvidenceRecord, record.evidence_id)
                    )
                    is not None
                    and evidence.case_id == CASE_ID
                    and (
                        audit := session.get(AuditEventRecord, record.import_audit_id)
                    )
                    is not None
                    and audit.case_id == CASE_ID
                    and audit.target == staged.attachment_id
                    and audit.action_type == "agent.evidence.imported_staged"
                    and json.loads(audit.details_json).get("batch_index") == index
                    and json.loads(audit.details_json).get("tool_name")
                    == "evidence_import_staged_batch"
                    for index, (staged, item_result) in enumerate(
                        zip(staged_attachments, batch_results, strict=True)
                    )
                )
            )
    command_tool_result_completed = _completed_tool_outcome_is_exact(
        command_tool_outcome,
        tool_name="windows_command_execute",
    )
    completed_call_exact_replay = False
    if (
        command_tool_outcome is not None
        and thread_id is not None
        and turn_id is not None
    ):
        try:
            replay_outcome = bridge.call_tool(
                grant.capability,
                runtime_instance_id=RUNTIME_INSTANCE_ID,
                tool_name="windows_command_execute",
                arguments={
                    "command_text": PROBE_COMMAND_TEXT,
                    "shell_type": "powershell",
                },
                runtime_metadata={
                    "threadId": thread_id,
                    "x-codex-turn-metadata": {
                        "thread_id": thread_id,
                        "turn_id": turn_id,
                    },
                    TRACEUSB_RUNTIME_CALL_ID_META_KEY: "call-traceusb-windows-command",
                },
            )
            completed_call_exact_replay = (
                bridge.structured_outcome(
                    "windows_command_execute", replay_outcome
                )
                == command_tool_outcome.model_dump(mode="json")
            )
        except Exception:  # noqa: BLE001 - probe must fail closed
            completed_call_exact_replay = False
    claim_tool_result_completed = bool(
        command_tool_outcome is not None
        and len(command_tool_outcome.evidence_ids) == 1
        and _claim_tool_outcome_is_exact(
            claim_tool_outcome,
            expected_evidence_id=command_tool_outcome.evidence_ids[0],
        )
    )
    graph_tool_result_completed = _graph_tool_outcome_is_exact(
        graph_commit_outcome,
        hypothesis_claim_outcome=hypothesis_claim_outcome,
    )
    task_tool_results_completed = bool(
        command_tool_outcome is not None
        and len(command_tool_outcome.evidence_ids) == 1
        and _completed_tool_outcome_is_exact(
            task_create_outcome, tool_name="task_create"
        )
        and _completed_tool_outcome_is_exact(
            task_block_outcome, tool_name="task_block"
        )
        and _completed_tool_outcome_is_exact(
            task_resume_outcome, tool_name="task_resume"
        )
        and _task_id_from_outcome(task_create_outcome)
        == _task_id_from_outcome(task_block_outcome)
        == _task_id_from_outcome(task_resume_outcome)
        and task_create_outcome is not None
        and task_create_outcome.details.get("to_status") == "ready"
        and task_block_outcome is not None
        and task_block_outcome.details.get("from_status") == "ready"
        and task_block_outcome.details.get("to_status") == "waiting_customer"
        and task_resume_outcome is not None
        and task_resume_outcome.details.get("from_status") == "waiting_customer"
        and task_resume_outcome.details.get("to_status") == "ready"
        and task_resume_outcome.evidence_ids == command_tool_outcome.evidence_ids
    )
    runtime_stdout_projection = _project_runtime_stdout_notifications(
        stdout_lines,
        projector,
        secret_values=(grant.capability,),
    )
    durable_projection = _verify_durable_projection(
        runtime_paths,
        store,
        run.run_id,
        expected_thread_id=thread_id or "",
        expected_turn_id=turn_id or "",
        read_tool_outcome=read_tool_outcome,
        attachment_list_outcome=attachment_list_outcome,
        attachment_import_outcome=attachment_import_outcome,
        command_tool_outcome=command_tool_outcome,
        claim_tool_outcome=claim_tool_outcome,
        hypothesis_claim_outcome=hypothesis_claim_outcome,
        graph_commit_outcome=graph_commit_outcome,
        task_create_outcome=task_create_outcome,
        task_block_outcome=task_block_outcome,
        task_resume_outcome=task_resume_outcome,
    )
    command_evidence_checks = _verify_command_evidence(
        runtime_paths,
        CASE_ID,
        command_tool_outcome,
        durable_command_tool_call_id=durable_projection[
            "durable_command_tool_call_id"
        ],
    )
    command_evidence_complete = all(command_evidence_checks.values())
    capability_absent_from_model_requests = _request_bodies_absent_secret(
        requests,
        grant.capability,
    )
    capability_absent_from_state = not _files_contain(
        traceusb_home,
        grant.capability.encode("utf-8"),
    )
    capability_absent_from_process_output = grant.capability not in "\n".join(
        [*stdout_lines, *stderr_lines]
    )
    auth_json_absent = not any(traceusb_home.rglob("auth.json"))
    minimax_key = os.environ.get("MiniMax_API_KEY", "")
    minimax_key_absent_from_model_requests = bool(
        not minimax_key or _request_bodies_absent_secret(requests, minimax_key)
    )
    minimax_key_absent_from_state = bool(
        not minimax_key
        or not _files_contain(traceusb_home, minimax_key.encode("utf-8"))
    )
    minimax_key_absent_from_process_output = bool(
        not minimax_key or minimax_key not in "\n".join([*stdout_lines, *stderr_lines])
    )
    windows_command_max_timeout_seconds = (
        WindowsCommandExecuteInput.model_json_schema()["properties"]["timeout_seconds"][
            "maximum"
        ]
    )
    command_timeout_schema_matches_contract = (
        windows_command_max_timeout_seconds == WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS
    )
    mcp_tool_deadline_exceeds_command_timeout = (
        MCP_TOOL_TIMEOUT_SECONDS > windows_command_max_timeout_seconds
    )
    runtime_stdout_tool_classification = (
        _inspect_runtime_stdout_traceusb_tool_calls(stdout_lines)
    )
    started_calls = runtime_stdout_tool_classification["domain_started_calls"]
    mcp_calls = _extract_mcp_runtime_calls(mcp_requests)
    runtime_call_correlation = _inspect_runtime_call_correlation(
        model_calls=model_calls,
        started_calls=started_calls,
        mcp_calls=mcp_calls,
        expected_thread_id=thread_id or "",
        expected_turn_id=turn_id or "",
    )
    runtime_call_metadata_absent_from_model_requests = (
        _runtime_call_metadata_absent_from_model_requests(requests)
    )
    batch_unknown_replay = _verify_batch_unknown_exact_replay(runtime_paths)
    confirmation_cross_run = _verify_confirmation_cross_run_protocol(runtime_paths)
    case_evidence_bundle = _verify_case_evidence_bundle_independent_run(
        runtime_paths,
        main_run_id=run.run_id,
    )
    passed = all(
        (
            error is None,
            initialized,
            thread_started,
            turn_completed,
            len(requests) == 14,
            tool_names == EXPECTED_TOOLS,
            manifest_inspection["manifest_exact_each_request"],
            manifest_inspection["traceusb_wire_schema_exact_each_request"],
            manifest_inspection["forbidden_schema_keys_absent_each_request"],
            not output_schema_present,
            resource_methods
            == ["resources/list", "resources/templates/list", "resources/read"],
            resource_tool_results_exact,
            read_tool_result_completed,
            attachment_list_result_completed,
            attachment_import_result_completed,
            attachment_batch_linkage_valid,
            batch_unknown_replay["status"] == "pass",
            confirmation_cross_run["status"] == "pass",
            case_evidence_bundle["status"] == "pass",
            command_tool_result_completed,
            claim_tool_result_completed,
            graph_tool_result_completed,
            task_tool_results_completed,
            command_evidence_complete,
            snapshot.steps_reserved == 10,
            capability_absent_from_model_requests,
            capability_absent_from_state,
            capability_absent_from_process_output,
            auth_json_absent,
            command_timeout_schema_matches_contract,
            mcp_tool_deadline_exceeds_command_timeout,
            runtime_call_correlation["status"] == "pass",
            runtime_call_metadata_absent_from_model_requests,
            runtime_output_readers_drained,
            runtime_stdout_tool_classification[
                "runtime_traceusb_tool_classification_status"
            ]
            == "pass",
            runtime_stdout_projection["runtime_stdout_projection_status"] == "pass",
            durable_projection["durable_projection_status"] == "pass",
            command_evidence_checks["command_handler_executed_once"],
            completed_call_exact_replay,
            minimax_key_absent_from_model_requests,
            minimax_key_absent_from_state,
            minimax_key_absent_from_process_output,
        )
    )
    return {
        "status": "pass" if passed else "fail",
        "initialized": initialized,
        "thread_started": thread_started,
        "turn_completed": turn_completed,
        "model_request_count": len(requests),
        "tool_names": tool_names,
        "expected_tool_names": EXPECTED_TOOLS,
        "manifest_names_by_request": manifest_names_by_request,
        "manifest_exact_each_request": manifest_inspection[
            "manifest_exact_each_request"
        ],
        "traceusb_wire_schema_exact_each_request": manifest_inspection[
            "traceusb_wire_schema_exact_each_request"
        ],
        "forbidden_schema_keys_absent_each_request": manifest_inspection[
            "forbidden_schema_keys_absent_each_request"
        ],
        "traceusb_namespace_exact_by_request": manifest_inspection[
            "namespace_exact_by_request"
        ],
        "forbidden_keys_absent_by_request": manifest_inspection[
            "forbidden_keys_absent_by_request"
        ],
        "mcp_output_schema_omitted_from_responses_wire": not output_schema_present,
        "manifest_tool_fields": manifest_tool_fields,
        "mcp_resource_methods_observed": resource_methods,
        "mcp_resource_calls_fail_closed": resource_tool_results_exact,
        "mcp_resource_errors_exact": resource_tool_results_exact,
        "mcp_tool_results_strict_json_valid": bool(
            read_tool_outcome is not None
            and attachment_list_outcome is not None
            and attachment_import_outcome is not None
            and command_tool_outcome is not None
            and claim_tool_outcome is not None
            and hypothesis_claim_outcome is not None
            and graph_commit_outcome is not None
        ),
        "mcp_read_tool_result_completed": read_tool_result_completed,
        "mcp_attachment_list_result_completed": attachment_list_result_completed,
        "mcp_attachment_batch_import_result_completed": (
            attachment_import_result_completed
        ),
        "mcp_attachment_batch_linkage_valid": attachment_batch_linkage_valid,
        "batch_unknown_exact_replay": batch_unknown_replay,
        "confirmation_cross_run_protocol": confirmation_cross_run,
        "case_evidence_bundle_independent_run": case_evidence_bundle,
        "mcp_command_tool_result_completed": command_tool_result_completed,
        "mcp_claim_tool_result_completed": claim_tool_result_completed,
        "mcp_graph_hypothesis_result_completed": graph_tool_result_completed,
        "mcp_task_tool_results_completed": task_tool_results_completed,
        "durable_run_id": run.run_id,
        **runtime_stdout_projection,
        **durable_projection,
        "command_evidence_complete": command_evidence_complete,
        "command_evidence_checks": command_evidence_checks,
        "command_handler_executed_once": command_evidence_checks[
            "command_handler_executed_once"
        ],
        "completed_call_exact_replay": completed_call_exact_replay,
        "domain_steps_reserved": snapshot.steps_reserved,
        "capability_absent_from_model_requests": capability_absent_from_model_requests,
        "capability_absent_from_runtime_and_case_state": capability_absent_from_state,
        "capability_absent_from_runtime_process_output": (
            capability_absent_from_process_output
        ),
        "auth_json_absent": auth_json_absent,
        "minimax_key_absent_from_model_requests": (
            minimax_key_absent_from_model_requests
        ),
        "minimax_key_absent_from_runtime_and_case_state": (
            minimax_key_absent_from_state
        ),
        "minimax_key_absent_from_runtime_process_output": (
            minimax_key_absent_from_process_output
        ),
        "windows_command_max_timeout_seconds": windows_command_max_timeout_seconds,
        "mcp_tool_timeout_seconds": MCP_TOOL_TIMEOUT_SECONDS,
        "mcp_tool_deadline_margin_seconds": MCP_TOOL_DEADLINE_MARGIN_SECONDS,
        "mcp_tool_deadline_exceeds_command_timeout": (
            mcp_tool_deadline_exceeds_command_timeout
        ),
        "command_timeout_schema_matches_contract": (
            command_timeout_schema_matches_contract
        ),
        "runtime_call_occurrences_exact": runtime_call_correlation[
            "runtime_call_occurrences_exact"
        ],
        "runtime_call_id_triplets_exact": runtime_call_correlation[
            "runtime_call_id_triplets_exact"
        ],
        "runtime_call_tool_input_exact": runtime_call_correlation[
            "runtime_call_tool_input_exact"
        ],
        "runtime_call_thread_turn_exact": runtime_call_correlation[
            "runtime_call_thread_turn_exact"
        ],
        "runtime_call_model_call_ids": runtime_call_correlation["model_call_ids"],
        "runtime_call_started_call_ids": runtime_call_correlation[
            "started_call_ids"
        ],
        "runtime_call_mcp_arrival_call_ids": runtime_call_correlation[
            "mcp_arrival_call_ids"
        ],
        "runtime_call_metadata_absent_from_model_requests": (
            runtime_call_metadata_absent_from_model_requests
        ),
        "runtime_output_readers_drained": runtime_output_readers_drained,
        **{
            key: value
            for key, value in runtime_stdout_tool_classification.items()
            if key != "domain_started_calls"
        },
        "error": _redact_probe_secret(error, grant.capability) if error else None,
        "stderr_tail": [
            _redact_probe_secret(line, grant.capability) for line in stderr_lines[-20:]
        ],
        "non_json_stdout_tail": [
            _redact_probe_secret(line, grant.capability)
            for line in stdout_lines[-20:]
            if not line.lstrip().startswith("{")
        ],
    }


def _redact_probe_secret(value: str, capability: str) -> str:
    return value.replace(capability, "[capability]")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Probe real Codex-derived runtime against TraceUSB stable MCP bridge."
    )
    parser.add_argument("--runtime-path", type=Path, required=True)
    parser.add_argument(
        "--config-template",
        type=Path,
        default=REPO_ROOT / "runtime" / "agent" / "config" / "traceusb-runtime.toml",
    )
    parser.add_argument("--probe-root", type=Path)
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--timeout-seconds", type=float, default=45.0)
    args = parser.parse_args()

    temporary_root: Path | None = None
    probe_root = args.probe_root
    if probe_root is None:
        temporary_root = Path(tempfile.mkdtemp(prefix="traceusb-mcp-runtime-probe-"))
        probe_root = temporary_root
    try:
        result = {
            "schema_version": "traceusb.agent_mcp_runtime_probe.v1",
            **probe_runtime_mcp(
                runtime_path=args.runtime_path,
                config_template=args.config_template,
                probe_root=probe_root,
                timeout_seconds=args.timeout_seconds,
            ),
        }
        serialized = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output_json is not None:
            args.output_json.parent.mkdir(parents=True, exist_ok=True)
            args.output_json.write_text(serialized, encoding="utf-8")
        print(serialized)
        return 0 if result["status"] == "pass" else 1
    finally:
        if temporary_root is not None:
            shutil.rmtree(temporary_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
