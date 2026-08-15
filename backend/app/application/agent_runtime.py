from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from enum import StrEnum
from typing import Any, Literal, Protocol, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, field_validator


MAX_RUNTIME_IDENTIFIER_CHARS = 256
MAX_RUNTIME_TEXT_CHARS = 16_000
MAX_RUNTIME_JSON_ITEMS = 200
MAX_RUNTIME_JSON_DEPTH = 12
TRACEUSB_MCP_SERVER_NAME = "traceusb"
TRACEUSB_DOMAIN_MCP_TOOL_ORDER = (
    "case_status_read",
    "evidence_search",
    "ioc_candidate_promote",
    "evidence_excerpt_share",
    "staged_attachment_list",
    "evidence_import_staged",
    "evidence_import_staged_batch",
    "confirmation_request",
    "confirmation_status_read",
    "notebook_summary",
    "timeline_read",
    "traceability_read",
    "investigation_review_generate",
    "final_report_draft_generate",
    "final_report_export",
    "case_evidence_bundle_generate",
    "windows_command_execute",
    "claim_propose",
    "graph_hypothesis_commit",
    "task_create",
    "task_block",
    "task_resume",
    "task_transition",
    "customer_request_pack_generate",
    "nat_trace_analyze",
    "triage_correlation_analyze",
    "pcap_analyze",
    "pcap_protocol_analyze",
    "web_log_analyze",
    "linux_triage_analyze",
    "persistence_analyze",
    "windows_evtx_parse",
    "windows_event_analyze",
    "file_sample_analyze",
    "safe_archive_inventory",
    "dns_log_analyze",
    "windows_host_collect",
    "windows_persistence_collect",
    "windows_authenticode_analyze",
    "image_ocr_analyze",
    "registry_hive_analyze",
    "yara_x_scan",
)
TRACEUSB_DOMAIN_MCP_TOOL_NAMES = frozenset(
    TRACEUSB_DOMAIN_MCP_TOOL_ORDER
)
TRACEUSB_RESOURCE_BOOKKEEPING_TOOL_NAMES = frozenset(
    {
        "list_mcp_resource_templates",
        "list_mcp_resources",
        "read_mcp_resource",
    }
)


class RuntimeMessageKind(StrEnum):
    RESPONSE = "response"
    REQUEST = "request"
    NOTIFICATION = "notification"


class RuntimeProtocolFailure(ValueError):
    """Pinned app-server wire contract violation."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


class RuntimeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class RuntimeWireMessage(RuntimeModel):
    kind: RuntimeMessageKind
    payload: dict[str, Any]

    @field_validator("payload", mode="before")
    @classmethod
    def _bounded_payload(cls, value: Any) -> dict[str, Any]:
        if type(value) is not dict:
            raise ValueError("Runtime wire payload must be a JSON object.")
        _validate_bounded_json(value, depth=0)
        return value


class ThreadStarted(RuntimeModel):
    event_type: Literal["thread_started"] = "thread_started"
    thread_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)


class TurnStarted(RuntimeModel):
    event_type: Literal["turn_started"] = "turn_started"
    thread_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    turn_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    status: Literal["inProgress"]


class McpToolCallStarted(RuntimeModel):
    event_type: Literal["mcp_tool_call_started"] = "mcp_tool_call_started"
    thread_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    turn_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    runtime_call_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    server: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    tool: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    arguments: dict[str, Any]
    started_at_ms: int = Field(ge=0)

    @field_validator("arguments", mode="before")
    @classmethod
    def _bounded_arguments(cls, value: Any) -> dict[str, Any]:
        if type(value) is not dict:
            raise ValueError("MCP Tool arguments must be a JSON object.")
        _validate_bounded_json(value, depth=0)
        return value


class McpToolCallCompleted(RuntimeModel):
    event_type: Literal["mcp_tool_call_completed"] = "mcp_tool_call_completed"
    thread_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    turn_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    runtime_call_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    server: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    tool: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    arguments: dict[str, Any]
    status: Literal["completed", "failed"]
    result: dict[str, Any] | None = None
    error: str = Field(default="", max_length=MAX_RUNTIME_TEXT_CHARS)
    completed_at_ms: int = Field(ge=0)

    @field_validator("arguments", mode="before")
    @classmethod
    def _bounded_arguments(cls, value: Any) -> dict[str, Any]:
        if type(value) is not dict:
            raise ValueError("MCP Tool arguments must be a JSON object.")
        _validate_bounded_json(value, depth=0)
        return value

    @field_validator("result", mode="before")
    @classmethod
    def _bounded_result(cls, value: Any) -> dict[str, Any] | None:
        if value is None:
            return None
        if type(value) is not dict:
            raise ValueError("MCP Tool result must be a JSON object.")
        _validate_bounded_json(value, depth=0)
        return value


class AgentMessageCompleted(RuntimeModel):
    event_type: Literal["agent_message_completed"] = "agent_message_completed"
    thread_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    turn_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    item_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    text: str = Field(max_length=MAX_RUNTIME_TEXT_CHARS)
    completed_at_ms: int = Field(ge=0)


class TurnCompleted(RuntimeModel):
    event_type: Literal["turn_completed"] = "turn_completed"
    thread_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    turn_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    status: Literal["completed", "interrupted", "failed"]
    error: str = Field(default="", max_length=MAX_RUNTIME_TEXT_CHARS)


class ProcessExited(RuntimeModel):
    event_type: Literal["process_exited"] = "process_exited"
    return_code: int
    expected: bool
    stderr_tail: str = Field(default="", max_length=MAX_RUNTIME_TEXT_CHARS)


class ProtocolError(RuntimeModel):
    event_type: Literal["protocol_error"] = "protocol_error"
    code: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    detail: str = Field(default="", max_length=MAX_RUNTIME_TEXT_CHARS)
    fatal: bool = True


RuntimeEvent: TypeAlias = (
    ThreadStarted
    | TurnStarted
    | McpToolCallStarted
    | McpToolCallCompleted
    | AgentMessageCompleted
    | TurnCompleted
    | ProcessExited
    | ProtocolError
)


class RuntimeThreadRef(RuntimeModel):
    thread_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)


class RuntimeTurnRef(RuntimeModel):
    thread_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)
    turn_id: str = Field(min_length=1, max_length=MAX_RUNTIME_IDENTIFIER_CHARS)


class AgentRuntimePort(Protocol):
    async def start_thread(
        self,
        *,
        model: str,
        model_provider: str,
        base_instructions: str,
        developer_instructions: str = "",
        ephemeral: bool = False,
    ) -> RuntimeThreadRef: ...

    async def start_turn(
        self,
        thread_id: str,
        user_message: str,
        *,
        client_user_message_id: str | None = None,
    ) -> RuntimeTurnRef: ...

    async def resume_thread(self, thread_id: str) -> RuntimeThreadRef: ...

    async def cancel_turn(self, thread_id: str, turn_id: str) -> None: ...

    def events(self) -> AsyncIterator[RuntimeEvent]: ...


_IGNORED_NOTIFICATION_METHODS = frozenset(
    {
        "account/rateLimits/updated",
        "item/agentMessage/delta",
        "item/plan/delta",
        "item/mcpToolCall/progress",
        "item/reasoning/summaryTextDelta",
        "item/reasoning/summaryPartAdded",
        "item/reasoning/textDelta",
        "mcpServer/startupStatus/updated",
        "rawResponseItem/completed",
        "remoteControl/status/changed",
        "serverRequest/resolved",
        "thread/status/changed",
        "thread/tokenUsage/updated",
        "turn/diff/updated",
        "turn/plan/updated",
    }
)

# Pinned app-server source (b24aa201, protocol/v2/item.rs::ThreadItem) can
# emit these conversation-only items even when every host-side capability is
# disabled.  Keep this allowlist deliberately smaller than the upstream enum:
# any tool/capability item is a capability-boundary violation and must stop the
# runtime instead of disappearing from the TraceUSB projection.
_IGNORED_CONVERSATION_ITEM_TYPES = frozenset(
    {
        "contextCompaction",
        "plan",
        "reasoning",
        "userMessage",
    }
)


def classify_runtime_message(payload: Any) -> RuntimeWireMessage:
    if type(payload) is not dict:
        raise RuntimeProtocolFailure("wire_not_object", "Runtime JSONL message is not an object.")
    if not payload:
        raise RuntimeProtocolFailure("wire_empty_object", "Runtime JSONL message is empty.")
    unknown = set(payload) - {
        "id",
        "method",
        "params",
        "result",
        "error",
        "jsonrpc",
        "emittedAtMs",
    }
    if unknown:
        raise RuntimeProtocolFailure(
            "wire_unknown_fields",
            "Runtime JSONL envelope contains unsupported top-level fields.",
        )
    if "jsonrpc" in payload and payload["jsonrpc"] != "2.0":
        raise RuntimeProtocolFailure("wire_jsonrpc_version", "Unsupported JSON-RPC version.")
    if "emittedAtMs" in payload and not _is_non_negative_int(payload["emittedAtMs"]):
        raise RuntimeProtocolFailure("wire_emitted_at", "Invalid emittedAtMs value.")

    method = payload.get("method")
    has_id = "id" in payload
    if method is not None:
        if type(method) is not str or not method or len(method) > MAX_RUNTIME_IDENTIFIER_CHARS:
            raise RuntimeProtocolFailure("wire_method", "Runtime method is invalid.")
        if "result" in payload or "error" in payload:
            raise RuntimeProtocolFailure(
                "wire_mixed_envelope", "Runtime request/notification contains response fields."
            )
        params = payload.get("params", {})
        if type(params) is not dict:
            raise RuntimeProtocolFailure("wire_params", "Runtime params must be an object.")
        if has_id:
            _validate_request_id(payload["id"])
            kind = RuntimeMessageKind.REQUEST
        else:
            kind = RuntimeMessageKind.NOTIFICATION
        return RuntimeWireMessage(kind=kind, payload=payload)

    if not has_id:
        raise RuntimeProtocolFailure("wire_unclassified", "Runtime JSONL message is unclassified.")
    _validate_request_id(payload["id"])
    if "params" in payload:
        raise RuntimeProtocolFailure("wire_response_params", "Runtime response contains params.")
    has_result = "result" in payload
    has_error = "error" in payload
    if has_result == has_error:
        raise RuntimeProtocolFailure(
            "wire_response_shape", "Runtime response must contain exactly one result or error."
        )
    if has_error and type(payload["error"]) is not dict:
        raise RuntimeProtocolFailure("wire_error_shape", "Runtime response error must be an object.")
    return RuntimeWireMessage(kind=RuntimeMessageKind.RESPONSE, payload=payload)


def parse_runtime_notification(
    payload: Mapping[str, Any],
    *,
    secret_values: tuple[str, ...] = (),
) -> RuntimeEvent | None:
    envelope = classify_runtime_message(dict(payload))
    if envelope.kind is not RuntimeMessageKind.NOTIFICATION:
        raise RuntimeProtocolFailure(
            "wire_not_notification", "Runtime message is not a notification."
        )
    method = _required_string(envelope.payload, "method")
    params = _required_mapping(envelope.payload, "params")

    if method == "thread/started":
        thread = _required_mapping(params, "thread")
        return ThreadStarted(thread_id=_required_string(thread, "id"))

    if method == "turn/started":
        turn = _required_mapping(params, "turn")
        status = _required_string(turn, "status")
        if status != "inProgress":
            raise RuntimeProtocolFailure("turn_started_status", "turn/started status is invalid.")
        return TurnStarted(
            thread_id=_required_string(params, "threadId"),
            turn_id=_required_string(turn, "id"),
            status="inProgress",
        )

    if method in {"item/started", "item/completed"}:
        item = _required_mapping(params, "item")
        item_type = _required_string(item, "type")
        thread_id = _required_string(params, "threadId")
        turn_id = _required_string(params, "turnId")
        if item_type == "mcpToolCall":
            arguments = item.get("arguments")
            if type(arguments) is not dict:
                raise RuntimeProtocolFailure(
                    "mcp_arguments", "MCP ToolCall arguments must be an object."
                )
            server = _required_string(item, "server")
            tool = _required_string(item, "tool")
            traceusb_bookkeeping = False
            if server != TRACEUSB_MCP_SERVER_NAME:
                raise RuntimeProtocolFailure(
                    "mcp_server",
                    "TraceUSB runtime emitted an MCP ToolCall for an unsupported server.",
                )
            if tool in TRACEUSB_RESOURCE_BOOKKEEPING_TOOL_NAMES:
                traceusb_bookkeeping = True
            elif tool not in TRACEUSB_DOMAIN_MCP_TOOL_NAMES:
                raise RuntimeProtocolFailure(
                    "traceusb_mcp_tool",
                    "TraceUSB runtime emitted an unsupported MCP Tool identity.",
                )
            common = {
                "thread_id": thread_id,
                "turn_id": turn_id,
                "runtime_call_id": _required_string(item, "id"),
                "server": server,
                "tool": tool,
                "arguments": arguments,
            }
            if method == "item/started":
                started_at_ms = _required_non_negative_int(params, "startedAtMs")
                if traceusb_bookkeeping:
                    return None
                return McpToolCallStarted(
                    **common,
                    started_at_ms=started_at_ms,
                )
            status = _required_string(item, "status")
            if status not in {"completed", "failed"}:
                raise RuntimeProtocolFailure(
                    "mcp_completed_status", "Completed MCP ToolCall status is invalid."
                )
            raw_result = item.get("result")
            if raw_result is not None and type(raw_result) is not dict:
                raise RuntimeProtocolFailure("mcp_result", "MCP ToolCall result is invalid.")
            raw_error = item.get("error")
            error = ""
            if raw_error is not None:
                if type(raw_error) is not dict:
                    raise RuntimeProtocolFailure("mcp_error", "MCP ToolCall error is invalid.")
                error = redact_runtime_secrets(
                    _required_string(raw_error, "message"), secret_values=secret_values
                )
            completed_at_ms = _required_non_negative_int(params, "completedAtMs")
            if traceusb_bookkeeping:
                return None
            return McpToolCallCompleted(
                **common,
                status=status,
                result=raw_result,
                error=error,
                completed_at_ms=completed_at_ms,
            )
        if item_type == "agentMessage":
            item_id = _required_string(item, "id")
            if method == "item/completed":
                return AgentMessageCompleted(
                    thread_id=thread_id,
                    turn_id=turn_id,
                    item_id=item_id,
                    text=redact_runtime_secrets(
                        _required_string(item, "text", allow_empty=True),
                        secret_values=secret_values,
                    ),
                    completed_at_ms=_required_non_negative_int(params, "completedAtMs"),
                )
            _required_non_negative_int(params, "startedAtMs")
            return None
        if item_type in _IGNORED_CONVERSATION_ITEM_TYPES:
            _required_string(item, "id")
            timestamp_key = "startedAtMs" if method == "item/started" else "completedAtMs"
            _required_non_negative_int(params, timestamp_key)
            return None
        raise RuntimeProtocolFailure(
            "runtime_item_type",
            "Runtime emitted an unsupported item type.",
        )

    if method == "turn/completed":
        turn = _required_mapping(params, "turn")
        status = _required_string(turn, "status")
        if status not in {"completed", "interrupted", "failed"}:
            raise RuntimeProtocolFailure(
                "turn_completed_status", "turn/completed status is invalid."
            )
        raw_error = turn.get("error")
        error = ""
        if raw_error is not None:
            if type(raw_error) is not dict:
                raise RuntimeProtocolFailure("turn_error", "Turn error is invalid.")
            error = redact_runtime_secrets(
                _required_string(raw_error, "message"), secret_values=secret_values
            )
        return TurnCompleted(
            thread_id=_required_string(params, "threadId"),
            turn_id=_required_string(turn, "id"),
            status=status,
            error=error,
        )

    if method in {"error", "warning", "guardianWarning", "configWarning", "deprecationNotice"}:
        message = params.get("message")
        if type(message) is not str:
            message = method
        return ProtocolError(
            code=f"runtime_{method.replace('/', '_')}",
            detail=redact_runtime_secrets(message, secret_values=secret_values),
            fatal=method == "error",
        )

    if method in _IGNORED_NOTIFICATION_METHODS:
        return None
    raise RuntimeProtocolFailure(
        "notification_method", "Runtime emitted an unsupported notification method."
    )


def redact_runtime_secrets(text: str, *, secret_values: tuple[str, ...] = ()) -> str:
    import re

    value = str(text)
    assignment = re.compile(
        r"(?i)\b(?:MiniMax_API_KEY|TRACEUSB_MCP_[A-Za-z0-9_]+)\s*[:=]\s*(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s;,\r\n]+)"
    )
    value = assignment.sub("[secret]", value)
    value = re.sub(r"(?i)\bMiniMax_API_KEY\b", "[secret]", value)
    for secret in sorted({item for item in secret_values if item}, key=len, reverse=True):
        value = value.replace(secret, "[secret]")
    return value[:MAX_RUNTIME_TEXT_CHARS]


def contains_runtime_secret_value(
    text: str,
    *,
    secret_values: tuple[str, ...] = (),
) -> bool:
    """Return whether text contains a current or retained system-secret value.

    Public configuration names such as ``MiniMax_API_KEY`` are not themselves
    secret.  This predicate is therefore intentionally narrower than the
    display redactor, which also hides system-secret field names in persisted
    runtime text.
    """

    value = str(text)
    return any(
        type(secret) is str and bool(secret) and secret in value
        for secret in secret_values
    )


def _validate_request_id(value: Any) -> None:
    if type(value) is int:
        if value < 0:
            raise RuntimeProtocolFailure("wire_id", "Runtime request id is invalid.")
        return
    if type(value) is str and 0 < len(value) <= MAX_RUNTIME_IDENTIFIER_CHARS:
        return
    raise RuntimeProtocolFailure("wire_id", "Runtime request id is invalid.")


def _required_mapping(value: Mapping[str, Any], key: str) -> dict[str, Any]:
    item = value.get(key)
    if type(item) is not dict:
        raise RuntimeProtocolFailure("notification_shape", f"Runtime field {key} is invalid.")
    return item


def _required_string(
    value: Mapping[str, Any],
    key: str,
    *,
    allow_empty: bool = False,
) -> str:
    item = value.get(key)
    if type(item) is not str or (not allow_empty and not item) or len(item) > MAX_RUNTIME_TEXT_CHARS:
        raise RuntimeProtocolFailure("notification_shape", f"Runtime field {key} is invalid.")
    return item


def _required_non_negative_int(value: Mapping[str, Any], key: str) -> int:
    item = value.get(key)
    if not _is_non_negative_int(item):
        raise RuntimeProtocolFailure("notification_shape", f"Runtime field {key} is invalid.")
    return item


def _is_non_negative_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _validate_bounded_json(value: Any, *, depth: int) -> None:
    if depth > MAX_RUNTIME_JSON_DEPTH:
        raise ValueError("Runtime JSON exceeds the maximum nesting depth.")
    if value is None or type(value) in {bool, int, float}:
        return
    if type(value) is str:
        if len(value) > MAX_RUNTIME_TEXT_CHARS:
            raise ValueError("Runtime JSON string exceeds the maximum length.")
        return
    if type(value) is list:
        if len(value) > MAX_RUNTIME_JSON_ITEMS:
            raise ValueError("Runtime JSON list exceeds the maximum item count.")
        for item in value:
            _validate_bounded_json(item, depth=depth + 1)
        return
    if type(value) is dict:
        if len(value) > MAX_RUNTIME_JSON_ITEMS:
            raise ValueError("Runtime JSON object exceeds the maximum item count.")
        for key, item in value.items():
            if type(key) is not str or not key or len(key) > MAX_RUNTIME_IDENTIFIER_CHARS:
                raise ValueError("Runtime JSON object key is invalid.")
            _validate_bounded_json(item, depth=depth + 1)
        return
    raise ValueError("Runtime JSON contains an unsupported value.")


__all__ = [
    "AgentMessageCompleted",
    "AgentRuntimePort",
    "McpToolCallCompleted",
    "McpToolCallStarted",
    "ProcessExited",
    "ProtocolError",
    "RuntimeEvent",
    "RuntimeMessageKind",
    "RuntimeProtocolFailure",
    "RuntimeThreadRef",
    "RuntimeTurnRef",
    "RuntimeWireMessage",
    "TRACEUSB_DOMAIN_MCP_TOOL_NAMES",
    "TRACEUSB_DOMAIN_MCP_TOOL_ORDER",
    "TRACEUSB_MCP_SERVER_NAME",
    "TRACEUSB_RESOURCE_BOOKKEEPING_TOOL_NAMES",
    "ThreadStarted",
    "TurnCompleted",
    "TurnStarted",
    "classify_runtime_message",
    "contains_runtime_secret_value",
    "parse_runtime_notification",
    "redact_runtime_secrets",
]
