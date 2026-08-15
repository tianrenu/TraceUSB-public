from __future__ import annotations

from copy import deepcopy
import json
from ipaddress import ip_address
from typing import Any, Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from app.domain.investigation_runs import SideEffects, ToolCallStatus, ToolOutcome
from app.services.agent_mcp_sessions import (
    AgentMcpCapabilityRejected,
    AgentMcpMaxStepsReached,
    AgentMcpSessionBusy,
    AgentMcpSessionError,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.investigation_tools import ToolInputInvalid, ToolNotFound


MCP_PROTOCOL_VERSION = "2025-06-18"
MCP_ROUTE = "/internal/agent/mcp"


def create_internal_agent_mcp_app(
    bridge: AgentMcpToolBridge,
    *,
    method_observer: Callable[[str], None] | None = None,
    request_observer: Callable[[str, dict[str, Any]], None] | None = None,
) -> FastAPI:
    """创建只供独立 loopback listener 使用的 stateless MCP ASGI app。

    该 app 不挂载到正式 TraceUSB ``app.main``，因此 Task 4 不改变生产 API。
    """

    app = FastAPI(
        title="TraceUSB Internal Agent MCP",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.post(MCP_ROUTE, include_in_schema=False)
    async def post_mcp(request: Request):
        if not _is_loopback(request.client.host if request.client else ""):
            return _http_error(403, "loopback_required")
        origin = request.headers.get("origin")
        if origin and not _is_loopback_origin(origin):
            return _http_error(403, "origin_not_allowed")

        capability = _bearer_capability(request.headers.get("authorization", ""))
        runtime_instance_id = request.headers.get("x-traceusb-runtime-instance", "")
        if not capability or not runtime_instance_id:
            return _http_error(401, "invalid_capability", authenticate=True)
        try:
            bridge.authorize_session(
                capability,
                runtime_instance_id=runtime_instance_id,
            )
        except AgentMcpCapabilityRejected:
            return _http_error(401, "invalid_capability", authenticate=True)

        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            return _http_error(415, "content_type_required")
        accepts = {
            item.split(";", 1)[0].strip().lower()
            for item in request.headers.get("accept", "").split(",")
        }
        if not {"application/json", "text/event-stream"}.issubset(accepts):
            return _http_error(406, "mcp_accept_required")

        try:
            payload = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            return _jsonrpc_error(None, -32700, "Parse error")
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
            return _jsonrpc_error(payload.get("id") if isinstance(payload, dict) else None, -32600, "Invalid Request")

        method = payload.get("method")
        request_id = payload.get("id")
        params = payload["params"] if "params" in payload else {}
        if (
            not isinstance(method, str)
            or not 1 <= len(method) <= 256
            or not isinstance(params, dict)
        ):
            return _jsonrpc_error(request_id, -32600, "Invalid Request")
        if method_observer is not None:
            method_observer(method)
        if request_observer is not None:
            request_observer(method, deepcopy(params))

        if method.startswith("notifications/"):
            if "id" in payload:
                return _jsonrpc_error(request_id, -32600, "Invalid Request")
            if request.headers.get("mcp-protocol-version") != MCP_PROTOCOL_VERSION:
                return _http_error(400, "unsupported_protocol_version")
            return Response(status_code=202)

        if "id" not in payload or not _valid_request_id(request_id):
            return _jsonrpc_error(None, -32600, "Invalid Request")

        if method == "initialize":
            if request.headers.get("mcp-protocol-version"):
                return _http_error(400, "initialize_protocol_header_not_allowed")
            if params.get("protocolVersion") != MCP_PROTOCOL_VERSION:
                return _http_error(400, "unsupported_protocol_version")
            return _jsonrpc_result(
                request_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "traceusb-internal-mcp", "version": "0.1.0"},
                },
            )

        if request.headers.get("mcp-protocol-version") != MCP_PROTOCOL_VERSION:
            return _http_error(400, "unsupported_protocol_version")
        if method == "tools/list":
            try:
                tools = bridge.list_tools(
                    capability,
                    runtime_instance_id=runtime_instance_id,
                )
            except AgentMcpCapabilityRejected:
                return _http_error(401, "invalid_capability", authenticate=True)
            return _jsonrpc_result(request_id, {"tools": tools})
        if method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments", {})
            if (
                not isinstance(tool_name, str)
                or not 1 <= len(tool_name) <= 256
                or not isinstance(arguments, dict)
            ):
                return _jsonrpc_error(request_id, -32602, "Invalid params")
            try:
                outcome = await run_in_threadpool(
                    bridge.call_tool,
                    capability,
                    runtime_instance_id=runtime_instance_id,
                    tool_name=tool_name,
                    arguments=arguments,
                    runtime_metadata=params.get("_meta"),
                )
                return _jsonrpc_result(
                    request_id,
                    _call_tool_result(
                        bridge,
                        tool_name,
                        outcome,
                        is_error=outcome.status is not ToolCallStatus.COMPLETED,
                    ),
                )
            except AgentMcpCapabilityRejected:
                return _http_error(401, "invalid_capability", authenticate=True)
            except AgentMcpSessionBusy as exc:
                outcome = ToolOutcome(
                    status=ToolCallStatus.BLOCKED,
                    summary="Case already has an in-flight domain Tool step.",
                    error_code=exc.error_code,
                    side_effects=SideEffects(),
                )
                return _jsonrpc_result(
                    request_id,
                    _call_tool_result(bridge, tool_name, outcome, is_error=True),
                )
            except AgentMcpMaxStepsReached as exc:
                outcome = ToolOutcome(
                    status=ToolCallStatus.FAILED,
                    summary="Run reached the 10-step domain tool limit.",
                    error_code=exc.error_code,
                    side_effects=SideEffects(),
                )
                return _jsonrpc_result(
                    request_id,
                    _call_tool_result(bridge, tool_name, outcome, is_error=True),
                )
            except AgentMcpSessionError as exc:
                outcome = ToolOutcome(
                    status=ToolCallStatus.FAILED,
                    summary="Runtime Tool call was rejected before execution.",
                    error_code=exc.error_code,
                    side_effects=SideEffects(),
                )
                return _jsonrpc_result(
                    request_id,
                    _call_tool_result(bridge, tool_name, outcome, is_error=True),
                )
            except (ToolInputInvalid, ToolNotFound):
                outcome = ToolOutcome(
                    status=ToolCallStatus.FAILED,
                    summary="Tool call was rejected before execution.",
                    error_code="invalid_arguments",
                    side_effects=SideEffects(),
                )
                return _jsonrpc_result(
                    request_id,
                    _call_tool_result(bridge, tool_name, outcome, is_error=True),
                )
            except Exception:
                outcome = ToolOutcome(
                    status=ToolCallStatus.OUTCOME_UNKNOWN,
                    summary=(
                        "Tool execution outcome is unknown; do not retry automatically."
                    ),
                    error_code="tool_outcome_unknown",
                    side_effects=bridge.possible_side_effects(tool_name),
                )
                return _jsonrpc_result(
                    request_id,
                    _call_tool_result(bridge, tool_name, outcome, is_error=True),
                )

        return _jsonrpc_error(request_id, -32601, "Method not found")

    return app


def _call_tool_result(
    bridge: AgentMcpToolBridge,
    tool_name: str,
    outcome: ToolOutcome,
    *,
    is_error: bool,
) -> dict[str, Any]:
    structured = bridge.structured_outcome(tool_name, outcome)
    return {
        "content": [{"type": "text", "text": outcome.summary[:4_000]}],
        "structuredContent": structured,
        "isError": is_error,
    }


def _bearer_capability(header: str) -> str:
    scheme, separator, value = header.partition(" ")
    if not separator or scheme.lower() != "bearer" or not value:
        return ""
    return value.strip()


def _is_loopback(host: str) -> bool:
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host.lower() == "localhost"


def _is_loopback_origin(origin: str) -> bool:
    try:
        parsed = urlsplit(origin)
        if not all(
            (
                origin == origin.strip(),
                parsed.scheme in {"http", "https"},
                bool(parsed.netloc),
                parsed.username is None,
                parsed.password is None,
                parsed.path == "",
                parsed.query == "",
                parsed.fragment == "",
                _is_loopback(parsed.hostname or ""),
            )
        ):
            return False

        # Accessing ``port`` validates numeric/range syntax.  Reconstructing the
        # serialized origin also rejects otherwise ambiguous forms such as a
        # dangling colon or empty query/fragment delimiter.
        port = parsed.port
        hostname = parsed.hostname or ""
        serialized_host = f"[{hostname}]" if ":" in hostname else hostname
        canonical = f"{parsed.scheme}://{serialized_host}"
        if port is not None:
            canonical += f":{port}"
        return origin.casefold() == canonical.casefold()
    except ValueError:
        return False


def _valid_request_id(value: Any) -> bool:
    if type(value) is int:
        return -(2**53 - 1) <= value <= 2**53 - 1
    return isinstance(value, str) and len(value) <= 256


def _jsonrpc_result(request_id: Any, result: Any) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": result})


def _jsonrpc_error(request_id: Any, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}},
        status_code=200,
    )


def _http_error(status_code: int, error_code: str, *, authenticate: bool = False) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if authenticate else None
    return JSONResponse(
        {"error": error_code},
        status_code=status_code,
        headers=headers,
    )


__all__ = ["MCP_PROTOCOL_VERSION", "MCP_ROUTE", "create_internal_agent_mcp_app"]
