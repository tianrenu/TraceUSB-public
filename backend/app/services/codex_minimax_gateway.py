from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
import json
import re
import time
from typing import Any

import httpx

from app.core.config import MINIMAX_BASE_URL
from app.services.cloud_evidence_egress import CloudEvidenceGatewayEgress
from app.services.minimax_gateway_diagnostics import MiniMaxGatewayDiagnostics
from app.services.minimax_single_tool_turn_policy import (
    MiniMaxSingleToolTurnPolicy,
    coerce_minimax_single_tool_turn_policy,
)
from app.services.serial_read_batch_policy import (
    SERIAL_READ_BATCH_MAX_ARGUMENT_BYTES,
    SERIAL_READ_BATCH_MAX_EVENT_BYTES,
    SERIAL_READ_BATCH_MAX_TEXT_BYTES,
    SERIAL_READ_BATCH_MAX_WALL_CLOCK_SECONDS,
    SerialReadBatchPolicy,
    SerialReadBatchValidationError,
    coerce_serial_read_batch_policy,
    parse_strict_json_object,
    validate_serial_read_batch_tool_calls,
)
from app.domain.codex_responses import (
    CodexFunctionCall,
    CodexFunctionCallOutput,
    CodexFunctionTool,
    CodexMessage,
    CodexNamespaceTool,
    CodexResponsesRequest,
)


_EXPECTED_INCLUDE = ["reasoning.encrypted_content"]
_PROVIDER_TOOL_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MESSAGES_ENDPOINT = "/v1/messages"
_ANTHROPIC_VERSION = "2023-06-01"
_ANTHROPIC_SSE_MAX_LINE_BYTES = 1 * 1024 * 1024
_ANTHROPIC_SSE_MAX_DATA_BYTES = 2 * 1024 * 1024
_ANTHROPIC_SSE_MAX_DATA_LINES = 4096
_ANTHROPIC_SSE_MAX_WIRE_BYTES = 2 * 1024 * 1024


class GatewayError(RuntimeError):
    code = "gateway_error"
    retryable = False
    public_message = "MiniMax gateway failed."

    def __init__(self) -> None:
        super().__init__(self.public_message)


class GatewayRequestInvalid(GatewayError):
    code = "invalid_request"
    public_message = "Codex runtime request is outside the supported gateway contract."


class GatewayProtocolError(GatewayError):
    code = "invalid_provider_stream"
    public_message = "MiniMax returned an invalid protocol stream."


class GatewayTimeout(GatewayError):
    code = "provider_timeout"
    retryable = True
    public_message = "MiniMax gateway timed out."


class GatewayTransportError(GatewayError):
    code = "provider_transport_error"
    retryable = True
    public_message = "MiniMax gateway transport failed."


@dataclass(frozen=True)
class GatewayTranslation:
    payload: dict[str, Any]
    provider_to_codex_tool: Mapping[str, tuple[str | None, str]]


@dataclass
class _StreamBlock:
    kind: str
    item_id: str
    text: str = ""
    call_id: str | None = None
    provider_name: str | None = None
    argument_chunks: list[str] | None = None
    stopped: bool = False


def translate_responses_request(
    request: CodexResponsesRequest,
    *,
    minimax_model: str = "MiniMax-M3",
    max_tokens: int = 4096,
    secret_values: Iterable[str] = (),
    single_tool_turn_policy: MiniMaxSingleToolTurnPolicy = (
        MiniMaxSingleToolTurnPolicy.REJECT
    ),
) -> GatewayTranslation:
    try:
        normalized_single_tool_turn_policy = coerce_minimax_single_tool_turn_policy(
            single_tool_turn_policy
        )
    except ValueError:
        raise GatewayRequestInvalid() from None
    _validate_request_mode(request, minimax_model=minimax_model, max_tokens=max_tokens)
    provider_tools, provider_to_codex, codex_to_provider = _translate_tools(request)
    system_parts = [request.instructions] if request.instructions else []
    messages: list[dict[str, Any]] = []
    history_started = False
    pending_calls: dict[str, str] = {}
    completed_calls: set[str] = set()

    for item in request.input:
        if isinstance(item, CodexMessage):
            text = "\n".join(part.text for part in item.content)
            if item.role in {"developer", "system"}:
                if history_started:
                    raise GatewayRequestInvalid()
                system_parts.append(f"[{item.role}]\n{text}\n[/{item.role}]")
                continue
            history_started = True
            _append_message(
                messages,
                item.role,
                {"type": "text", "text": text},
            )
            continue

        history_started = True
        if isinstance(item, CodexFunctionCall):
            if item.call_id in pending_calls or item.call_id in completed_calls:
                raise GatewayRequestInvalid()
            provider_name = codex_to_provider.get((item.namespace, item.name))
            if provider_name is None:
                raise GatewayRequestInvalid()
            arguments = _parse_json_object(item.arguments, request_side=True)
            _append_message(
                messages,
                "assistant",
                {
                    "type": "tool_use",
                    "id": item.call_id,
                    "name": provider_name,
                    "input": arguments,
                },
            )
            pending_calls[item.call_id] = provider_name
            continue

        if isinstance(item, CodexFunctionCallOutput):
            if item.call_id not in pending_calls or item.call_id in completed_calls:
                raise GatewayRequestInvalid()
            _append_message(
                messages,
                "user",
                {
                    "type": "tool_result",
                    "tool_use_id": item.call_id,
                    "content": item.output,
                },
            )
            completed_calls.add(item.call_id)
            pending_calls.pop(item.call_id, None)
            continue

        raise GatewayRequestInvalid()

    if pending_calls:
        raise GatewayRequestInvalid()

    payload: dict[str, Any] = {
        "model": minimax_model,
        "max_tokens": max_tokens,
        "messages": messages,
        "stream": True,
    }
    if system_parts:
        payload["system"] = "\n\n".join(system_parts)
    if provider_tools:
        payload["tools"] = provider_tools
        payload["tool_choice"] = {"type": "auto"}
        if (
            normalized_single_tool_turn_policy
            == MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1
        ):
            payload["tool_choice"]["disable_parallel_tool_use"] = True
    payload = _ordered_provider_payload(payload)
    if _contains_secret(payload, secret_values):
        raise GatewayRequestInvalid()
    return GatewayTranslation(
        payload=payload,
        provider_to_codex_tool=provider_to_codex,
    )


def _ordered_provider_payload(payload: dict[str, Any]) -> dict[str, Any]:
    order = (
        "model",
        "max_tokens",
        "system",
        "messages",
        "tools",
        "tool_choice",
        "stream",
    )
    return {key: payload[key] for key in order if key in payload}


def _validate_request_mode(
    request: CodexResponsesRequest,
    *,
    minimax_model: str,
    max_tokens: int,
) -> None:
    if not minimax_model or type(max_tokens) is not int or not 1 <= max_tokens <= 64_000:
        raise GatewayRequestInvalid()
    if request.store or not request.stream:
        raise GatewayRequestInvalid()
    if request.tool_choice != "auto" or request.parallel_tool_calls:
        raise GatewayRequestInvalid()
    if request.stream_options is not None or request.text is not None:
        raise GatewayRequestInvalid()
    if request.include != _EXPECTED_INCLUDE:
        raise GatewayRequestInvalid()
    if request.reasoning is not None and request.reasoning.summary != "auto":
        raise GatewayRequestInvalid()
    if request.service_tier not in {None, "auto", "default"}:
        raise GatewayRequestInvalid()


def _translate_tools(
    request: CodexResponsesRequest,
) -> tuple[
    list[dict[str, Any]],
    dict[str, tuple[str | None, str]],
    dict[tuple[str | None, str], str],
]:
    provider_tools: list[dict[str, Any]] = []
    provider_to_codex: dict[str, tuple[str | None, str]] = {}
    codex_to_provider: dict[tuple[str | None, str], str] = {}
    for tool in request.tools or []:
        if isinstance(tool, CodexFunctionTool):
            _register_tool(
                provider_tools,
                provider_to_codex,
                codex_to_provider,
                namespace=None,
                tool=tool,
            )
            continue
        if isinstance(tool, CodexNamespaceTool):
            if not tool.tools:
                raise GatewayRequestInvalid()
            for nested in tool.tools:
                _register_tool(
                    provider_tools,
                    provider_to_codex,
                    codex_to_provider,
                    namespace=tool.name,
                    tool=nested,
                )
            continue
        raise GatewayRequestInvalid()
    return provider_tools, provider_to_codex, codex_to_provider


def _register_tool(
    provider_tools: list[dict[str, Any]],
    provider_to_codex: dict[str, tuple[str | None, str]],
    codex_to_provider: dict[tuple[str | None, str], str],
    *,
    namespace: str | None,
    tool: CodexFunctionTool,
) -> None:
    provider_name = f"{namespace}__{tool.name}" if namespace else tool.name
    codex_name = (namespace, tool.name)
    if (
        _PROVIDER_TOOL_NAME.fullmatch(provider_name) is None
        or provider_name in provider_to_codex
        or codex_name in codex_to_provider
    ):
        raise GatewayRequestInvalid()
    provider_to_codex[provider_name] = codex_name
    codex_to_provider[codex_name] = provider_name
    provider_tools.append(
        {
            "name": provider_name,
            "description": tool.description,
            "input_schema": json.loads(json.dumps(tool.parameters)),
        }
    )


def _append_message(
    messages: list[dict[str, Any]],
    role: str,
    block: dict[str, Any],
) -> None:
    if role not in {"user", "assistant"}:
        raise GatewayRequestInvalid()
    if messages and messages[-1]["role"] == role:
        messages[-1]["content"].append(block)
    else:
        messages.append({"role": role, "content": [block]})


def _parse_json_object(raw: str, *, request_side: bool) -> dict[str, Any]:
    try:
        parsed = parse_strict_json_object(raw)
    except (SerialReadBatchValidationError, TypeError, ValueError):
        if request_side:
            raise GatewayRequestInvalid() from None
        raise GatewayProtocolError() from None
    return parsed


async def translate_minimax_stream(
    upstream: AsyncIterator[dict[str, Any]],
    translation: GatewayTranslation,
    *,
    response_id: str,
    secret_values: Iterable[str] = (),
    serial_read_batch_policy: SerialReadBatchPolicy = SerialReadBatchPolicy.REJECT,
    serial_read_batch_read_aliases: Collection[str] = (),
    serial_read_batch_argument_validator: Callable[[str, dict[str, Any]], None] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    if not response_id:
        raise GatewayProtocolError()
    try:
        policy = coerce_serial_read_batch_policy(serial_read_batch_policy)
    except SerialReadBatchValidationError:
        raise GatewayRequestInvalid() from None
    if (
        policy == SerialReadBatchPolicy.SERIAL_READ_BATCH_V1
        and (
            not serial_read_batch_read_aliases
            or serial_read_batch_argument_validator is None
        )
    ):
        raise GatewayRequestInvalid()
    deferred_emission = policy == SerialReadBatchPolicy.SERIAL_READ_BATCH_V1
    iterator = upstream.__aiter__()
    started = False
    terminal = False
    stop_reason: str | None = None
    input_tokens = 0
    cached_tokens = 0
    output_tokens = 0
    blocks: dict[int, _StreamBlock] = {}
    tool_blocks = 0
    seen_call_ids: set[str] = set()
    last_block_index: int | None = None
    pending_events: list[dict[str, Any]] = []
    deadline = (
        time.monotonic() + SERIAL_READ_BATCH_MAX_WALL_CLOCK_SECONDS
        if deferred_emission
        else None
    )
    provider_event_bytes = 0

    def _emit(event: dict[str, Any]) -> tuple[dict[str, Any], ...]:
        if deferred_emission:
            pending_events.append(event)
            return ()
        return (event,)

    def _flush_pending() -> tuple[dict[str, Any], ...]:
        events = tuple(pending_events)
        pending_events.clear()
        return events

    try:
        while True:
            try:
                if deadline is None:
                    event = await iterator.__anext__()
                else:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise GatewayTimeout()
                    event = await asyncio.wait_for(iterator.__anext__(), remaining)
            except StopAsyncIteration:
                break
            except asyncio.TimeoutError:
                raise GatewayTimeout() from None
            if not isinstance(event, dict) or _contains_secret(event, secret_values):
                raise GatewayProtocolError()
            if deferred_emission:
                try:
                    provider_event_bytes += len(
                        json.dumps(
                            event,
                            ensure_ascii=False,
                            separators=(",", ":"),
                            allow_nan=False,
                        ).encode("utf-8")
                    )
                except (TypeError, ValueError):
                    raise GatewayProtocolError() from None
                if provider_event_bytes > SERIAL_READ_BATCH_MAX_EVENT_BYTES:
                    raise GatewayProtocolError()
            event_type = event.get("type")

            if event_type == "ping":
                if terminal:
                    raise GatewayProtocolError()
                continue

            if event_type == "message_start":
                if started:
                    raise GatewayProtocolError()
                message = _dict(event.get("message"))
                usage = _dict(message.get("usage", {}))
                input_tokens = _non_negative_int(usage.get("input_tokens", 0))
                cached_tokens = _non_negative_int(usage.get("cache_read_input_tokens", 0))
                started = True
                for output in _emit(
                    {"type": "response.created", "response": {"id": response_id}}
                ):
                    yield output
                continue

            if not started or terminal:
                raise GatewayProtocolError()

            if event_type == "content_block_start":
                index = _block_index(event)
                if index in blocks or (
                    deferred_emission
                    and last_block_index is not None
                    and index <= last_block_index
                ):
                    raise GatewayProtocolError()
                last_block_index = index
                content = _dict(event.get("content_block"))
                kind = content.get("type")
                if kind == "text":
                    initial = content.get("text", "")
                    if not isinstance(initial, str):
                        raise GatewayProtocolError()
                    if (
                        len(initial.encode("utf-8")) > SERIAL_READ_BATCH_MAX_TEXT_BYTES
                    ):
                        raise GatewayProtocolError()
                    item_id = f"msg_{index}"
                    blocks[index] = _StreamBlock(kind="text", item_id=item_id, text=initial)
                    for output in _emit(
                        {
                            "type": "response.output_item.added",
                            "item": {
                                "type": "message",
                                "id": item_id,
                                "role": "assistant",
                                "content": [],
                            },
                        }
                    ):
                        yield output
                    continue
                if kind == "tool_use":
                    tool_blocks += 1
                    if (
                        tool_blocks > (2 if deferred_emission else 1)
                        or content.get("input") != {}
                    ):
                        raise GatewayProtocolError()
                    call_id = content.get("id")
                    provider_name = content.get("name")
                    if (
                        not isinstance(call_id, str)
                        or not call_id
                        or not isinstance(provider_name, str)
                        or provider_name not in translation.provider_to_codex_tool
                        or call_id in seen_call_ids
                    ):
                        raise GatewayProtocolError()
                    seen_call_ids.add(call_id)
                    item_id = f"fc_{index}"
                    namespace, name = translation.provider_to_codex_tool[provider_name]
                    item = {
                        "type": "function_call",
                        "id": item_id,
                        "name": name,
                        "arguments": "",
                        "call_id": call_id,
                    }
                    if namespace is not None:
                        item["namespace"] = namespace
                        item = _ordered_function_call(item)
                    blocks[index] = _StreamBlock(
                        kind="tool_use",
                        item_id=item_id,
                        call_id=call_id,
                        provider_name=provider_name,
                        argument_chunks=[],
                    )
                    for output in _emit(
                        {"type": "response.output_item.added", "item": item}
                    ):
                        yield output
                    continue
                raise GatewayProtocolError()

            if event_type == "content_block_delta":
                index = _block_index(event)
                block = blocks.get(index)
                if block is None or block.stopped:
                    raise GatewayProtocolError()
                delta = _dict(event.get("delta"))
                if block.kind == "text" and delta.get("type") == "text_delta":
                    text = delta.get("text")
                    if not isinstance(text, str):
                        raise GatewayProtocolError()
                    block.text += text
                    if (
                        len(block.text.encode("utf-8")) > SERIAL_READ_BATCH_MAX_TEXT_BYTES
                    ):
                        raise GatewayProtocolError()
                    for output in _emit(
                        {
                            "type": "response.output_text.delta",
                            "delta": text,
                            "item_id": block.item_id,
                        }
                    ):
                        yield output
                    continue
                if block.kind == "tool_use" and delta.get("type") == "input_json_delta":
                    partial = delta.get("partial_json")
                    if not isinstance(partial, str) or block.argument_chunks is None:
                        raise GatewayProtocolError()
                    block.argument_chunks.append(partial)
                    if (
                        sum(len(chunk.encode("utf-8")) for chunk in block.argument_chunks)
                        > SERIAL_READ_BATCH_MAX_ARGUMENT_BYTES
                    ):
                        raise GatewayProtocolError()
                    for output in _emit(
                        {
                            "type": "response.function_call_arguments.delta",
                            "delta": partial,
                            "item_id": block.item_id,
                            "call_id": block.call_id,
                        }
                    ):
                        yield output
                    continue
                raise GatewayProtocolError()

            if event_type == "content_block_stop":
                index = _block_index(event)
                block = blocks.get(index)
                if block is None or block.stopped:
                    raise GatewayProtocolError()
                block.stopped = True
                if block.kind == "text":
                    for output in _emit(
                        {
                            "type": "response.output_item.done",
                            "item": {
                                "type": "message",
                                "id": block.item_id,
                                "role": "assistant",
                                "content": [{"type": "output_text", "text": block.text}],
                            },
                        }
                    ):
                        yield output
                    continue
                raw_arguments = "".join(block.argument_chunks or []) or "{}"
                _parse_json_object(raw_arguments, request_side=False)
                assert block.provider_name is not None and block.call_id is not None
                namespace, name = translation.provider_to_codex_tool[block.provider_name]
                item = {
                    "type": "function_call",
                    "id": block.item_id,
                    "name": name,
                    "arguments": raw_arguments,
                    "call_id": block.call_id,
                }
                if namespace is not None:
                    item["namespace"] = namespace
                    item = _ordered_function_call(item)
                for output in _emit({"type": "response.output_item.done", "item": item}):
                    yield output
                continue

            if event_type == "message_delta":
                if stop_reason is not None or any(not block.stopped for block in blocks.values()):
                    raise GatewayProtocolError()
                delta = _dict(event.get("delta"))
                reason = delta.get("stop_reason")
                if reason not in {"tool_use", "end_turn", "stop_sequence", "max_tokens"}:
                    raise GatewayProtocolError()
                stop_reason = reason
                usage = _dict(event.get("usage", {}))
                output_tokens = _non_negative_int(usage.get("output_tokens", 0))
                continue

            if event_type == "message_stop":
                if stop_reason is None or any(not block.stopped for block in blocks.values()):
                    raise GatewayProtocolError()
                if stop_reason == "tool_use" and tool_blocks != 1 and not deferred_emission:
                    raise GatewayProtocolError()
                if deferred_emission and stop_reason == "tool_use":
                    if tool_blocks not in {1, 2}:
                        raise GatewayProtocolError()
                    if any(block.kind == "text" for block in blocks.values()):
                        raise GatewayProtocolError()
                    if sorted(blocks) != list(range(len(blocks))):
                        raise GatewayProtocolError()
                if stop_reason != "tool_use" and tool_blocks:
                    raise GatewayProtocolError()
                if deferred_emission and tool_blocks == 2:
                    # The compatibility policy must not break the ordinary
                    # single-call path.  Only a provider frame containing two
                    # tool calls is a serial-read batch candidate and therefore
                    # requires the exact read-only catalog/schema Oracle.  A
                    # single call (including a write/command Tool) keeps the
                    # normal Full-Access Prototype semantics; its arguments
                    # have already passed the strict JSON/protocol checks
                    # above and the server Tool Registry validates execution.
                    frames: list[dict[str, Any]] = []
                    for index, block in blocks.items():
                        if block.kind != "tool_use":
                            continue
                        raw_arguments = "".join(block.argument_chunks or []) or "{}"
                        if block.call_id is None or block.provider_name is None:
                            raise GatewayProtocolError()
                        frames.append(
                            {
                                "block_index": index,
                                "call_id": block.call_id,
                                "provider_name": block.provider_name,
                                "raw_arguments": raw_arguments,
                            }
                        )
                    try:
                        validate_serial_read_batch_tool_calls(
                            frames,
                            allowed_provider_aliases=serial_read_batch_read_aliases,
                            max_calls=2,
                            argument_validator=serial_read_batch_argument_validator,
                        )
                    except SerialReadBatchValidationError:
                        raise GatewayProtocolError() from None
                terminal = True
                if stop_reason == "max_tokens":
                    for output in _emit(
                        {
                            "type": "response.incomplete",
                            "response": {
                                "id": response_id,
                                "incomplete_details": {"reason": "max_output_tokens"},
                            },
                        }
                    ):
                        yield output
                    for output in _flush_pending():
                        yield output
                    return
                for output in _emit(
                    {
                        "type": "response.completed",
                        "response": {
                            "id": response_id,
                            "end_turn": stop_reason != "tool_use",
                            "usage": _responses_usage(
                                input_tokens=input_tokens,
                                cached_tokens=cached_tokens,
                                output_tokens=output_tokens,
                            ),
                        },
                    }
                ):
                    yield output
                for output in _flush_pending():
                    yield output
                return

            if event_type == "error":
                terminal = True
                pending_events.clear()
                yield safe_failure_event(GatewayTransportError(), response_id=response_id)
                return

            raise GatewayProtocolError()
    except asyncio.CancelledError:
        await _close_async_iterator(iterator)
        raise
    except (TimeoutError, httpx.TimeoutException):
        raise GatewayTimeout() from None
    except (httpx.TransportError, OSError):
        raise GatewayTransportError() from None
    finally:
        await _close_async_iterator(iterator)

    if not terminal:
        raise GatewayProtocolError()


def _ordered_function_call(item: dict[str, Any]) -> dict[str, Any]:
    order = ("type", "id", "namespace", "name", "arguments", "call_id")
    return {key: item[key] for key in order if key in item}


def _responses_usage(
    *,
    input_tokens: int,
    cached_tokens: int,
    output_tokens: int,
) -> dict[str, Any]:
    return {
        "input_tokens": input_tokens,
        "input_tokens_details": {"cached_tokens": cached_tokens},
        "output_tokens": output_tokens,
        "output_tokens_details": {"reasoning_tokens": 0},
        "total_tokens": input_tokens + output_tokens,
    }


def _dict(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise GatewayProtocolError()
    return value


def _block_index(event: Mapping[str, Any]) -> int:
    index = event.get("index")
    if type(index) is not int or index < 0:
        raise GatewayProtocolError()
    return index


def _non_negative_int(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise GatewayProtocolError()
    return value


async def _close_async_iterator(iterator: Any) -> None:
    close = getattr(iterator, "aclose", None)
    if close is not None:
        try:
            await close()
        except (RuntimeError, StopAsyncIteration):
            pass


def _safe_diagnostics_call(
    diagnostics: MiniMaxGatewayDiagnostics | None,
    method: str,
    *args: Any,
    **kwargs: Any,
) -> Any:
    """Keep a probe observer outside the Gateway behavior boundary."""

    if diagnostics is None:
        return None
    try:
        return getattr(diagnostics, method)(*args, **kwargs)
    except Exception:  # noqa: BLE001 - observer failure must not affect Runtime
        try:
            diagnostics.mark_observer_failed()
        except Exception:
            pass
        return None


def _provider_diagnostic_type(event: Any) -> str | None:
    """Extract only a bounded provider event type before observer delivery."""

    event_type = event.get("type") if isinstance(event, dict) else None
    return event_type if isinstance(event_type, str) else None


def _translated_diagnostic_metadata(
    event: Any,
) -> tuple[str | None, bool, str | None]:
    """Project a translated event to primitive observer metadata only."""

    event_type = _provider_diagnostic_type(event)
    is_tool_call = False
    result_code: str | None = None
    if event_type == "response.output_item.added" and isinstance(event, dict):
        item = event.get("item")
        is_tool_call = isinstance(item, dict) and item.get("type") == "function_call"
    elif event_type == "response.failed" and isinstance(event, dict):
        response = event.get("response")
        error = response.get("error") if isinstance(response, dict) else None
        candidate = error.get("code") if isinstance(error, dict) else None
        result_code = candidate if isinstance(candidate, str) else None
    return event_type, is_tool_call, result_code
def _contains_secret(value: Any, secret_values: Iterable[str]) -> bool:
    secrets = tuple(dict.fromkeys(str(secret) for secret in secret_values if str(secret)))
    if not secrets:
        return False
    try:
        serialized = json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        serialized = str(value)
    return any(secret in serialized for secret in secrets)


def safe_failure_event(error: GatewayError, *, response_id: str) -> dict[str, Any]:
    safe_error = error if isinstance(error, GatewayError) else GatewayError()
    return {
        "type": "response.failed",
        "response": {
            "id": response_id,
            "error": {
                "code": safe_error.code,
                "message": safe_error.public_message,
            },
        },
    }


def encode_sse_event(event: Mapping[str, Any]) -> bytes:
    event_type = event.get("type")
    if not isinstance(event_type, str) or not event_type:
        raise GatewayProtocolError()
    data = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event_type}\ndata: {data}\n\n".encode("utf-8")


async def parse_anthropic_sse(
    lines: AsyncIterator[str | bytes],
) -> AsyncIterator[dict[str, Any]]:
    event_name: str | None = None
    data_lines: list[str] = []
    data_bytes = 0
    data_line_count = 0
    wire_bytes = 0
    async for raw_line in lines:
        try:
            line = (
                raw_line.decode("utf-8", errors="strict")
                if isinstance(raw_line, bytes)
                else raw_line
            )
        except UnicodeDecodeError:
            raise GatewayProtocolError() from None
        if not isinstance(line, str):
            raise GatewayProtocolError()
        encoded_line = line.encode("utf-8")
        if len(encoded_line) > _ANTHROPIC_SSE_MAX_LINE_BYTES:
            raise GatewayProtocolError()
        wire_bytes += len(encoded_line)
        if wire_bytes > _ANTHROPIC_SSE_MAX_WIRE_BYTES:
            raise GatewayProtocolError()
        line = line.rstrip("\r\n")
        if not line:
            if event_name is None and not data_lines:
                wire_bytes = 0
                continue
            if not data_lines:
                raise GatewayProtocolError()
            raw_data = "\n".join(data_lines)
            try:
                event = json.loads(
                    raw_data,
                    object_pairs_hook=_strict_json_object,
                    parse_constant=_reject_json_constant,
                )
            except (GatewayProtocolError, json.JSONDecodeError, ValueError):
                raise GatewayProtocolError() from None
            if not isinstance(event, dict):
                raise GatewayProtocolError()
            payload_type = event.get("type")
            if event_name is not None and payload_type != event_name:
                raise GatewayProtocolError()
            yield event
            event_name = None
            data_lines = []
            data_bytes = 0
            data_line_count = 0
            wire_bytes = 0
            continue
        if line.startswith(":"):
            continue
        field, separator, value = line.partition(":")
        if not separator or field not in {"event", "data"}:
            raise GatewayProtocolError()
        value = value[1:] if value.startswith(" ") else value
        if field == "event":
            if event_name is not None or not value:
                raise GatewayProtocolError()
            event_name = value
        else:
            data_lines.append(value)
            data_line_count += 1
            if data_line_count > _ANTHROPIC_SSE_MAX_DATA_LINES:
                raise GatewayProtocolError()
            data_bytes += len(value.encode("utf-8"))
            if data_bytes > _ANTHROPIC_SSE_MAX_DATA_BYTES:
                raise GatewayProtocolError()
    if event_name is not None or data_lines:
        raise GatewayProtocolError()


def _strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise GatewayProtocolError()
        result[key] = value
    return result


def _reject_json_constant(_value: str) -> None:
    raise GatewayProtocolError()


ProviderStreamFactory = Callable[[dict[str, Any]], AsyncIterator[dict[str, Any]]]


class MiniMaxAnthropicTransport:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = MINIMAX_BASE_URL,
        timeout_seconds: float = 60.0,
        client_factory: Callable[..., Any] = httpx.AsyncClient,
    ):
        if not api_key or not base_url.startswith(("http://", "https://")):
            raise GatewayRequestInvalid()
        if timeout_seconds <= 0:
            raise GatewayRequestInvalid()
        self._api_key = api_key
        self._url = f"{base_url.rstrip('/')}{_MESSAGES_ENDPOINT}"
        self._timeout_seconds = timeout_seconds
        self._client_factory = client_factory

    async def stream(self, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        try:
            async with self._client_factory(timeout=self._timeout_seconds) as client:
                async with client.stream(
                    "POST",
                    self._url,
                    json=payload,
                    headers=headers,
                ) as response:
                    if not 200 <= response.status_code < 300:
                        raise GatewayTransportError()
                    async for event in parse_anthropic_sse(response.aiter_lines()):
                        yield event
        except asyncio.CancelledError:
            raise
        except GatewayError:
            raise
        except (TimeoutError, httpx.TimeoutException):
            raise GatewayTimeout() from None
        except (httpx.TransportError, OSError):
            raise GatewayTransportError() from None


class CodexMiniMaxGateway:
    def __init__(
        self,
        provider_stream: ProviderStreamFactory,
        *,
        minimax_model: str = "MiniMax-M3",
        max_tokens: int = 4096,
        response_id_factory: Callable[[], str],
        secret_values: Iterable[str] = (),
        single_tool_turn_policy: MiniMaxSingleToolTurnPolicy = (
            MiniMaxSingleToolTurnPolicy.REJECT
        ),
        evidence_egress: CloudEvidenceGatewayEgress | None = None,
        serial_read_batch_policy: SerialReadBatchPolicy = SerialReadBatchPolicy.REJECT,
        serial_read_batch_read_aliases: Collection[str] = (),
        serial_read_batch_argument_validator: Callable[[str, dict[str, Any]], None] | None = None,
        diagnostics: MiniMaxGatewayDiagnostics | None = None,
    ):
        try:
            normalized_policy = coerce_serial_read_batch_policy(serial_read_batch_policy)
        except SerialReadBatchValidationError:
            raise GatewayRequestInvalid() from None
        if (
            normalized_policy == SerialReadBatchPolicy.SERIAL_READ_BATCH_V1
            and (
                not serial_read_batch_read_aliases
                or serial_read_batch_argument_validator is None
            )
        ):
            raise GatewayRequestInvalid()
        try:
            normalized_single_tool_turn_policy = coerce_minimax_single_tool_turn_policy(
                single_tool_turn_policy
            )
        except ValueError:
            raise GatewayRequestInvalid() from None
        self._provider_stream = provider_stream
        self._minimax_model = minimax_model
        self._max_tokens = max_tokens
        self._response_id_factory = response_id_factory
        self._secret_values = tuple(secret_values)
        self._single_tool_turn_policy = normalized_single_tool_turn_policy
        self._evidence_egress = evidence_egress
        self._serial_read_batch_policy = normalized_policy
        self._serial_read_batch_read_aliases = frozenset(serial_read_batch_read_aliases)
        self._serial_read_batch_argument_validator = serial_read_batch_argument_validator
        self._diagnostics = diagnostics

    async def stream_events(
        self, request: CodexResponsesRequest
    ) -> AsyncIterator[dict[str, Any]]:
        response_id = self._response_id_factory()
        diagnostic_handle = _safe_diagnostics_call(
            self._diagnostics,
            "begin_request",
        )
        transfer_ids: tuple[str, ...] = ()
        provider_accepted = False
        try:
            translation = translate_responses_request(
                request,
                minimax_model=self._minimax_model,
                max_tokens=self._max_tokens,
                secret_values=self._secret_values,
                single_tool_turn_policy=self._single_tool_turn_policy,
            )
            provider_payload = translation.payload
            if self._evidence_egress is not None:
                rewrite = await asyncio.to_thread(
                    self._evidence_egress.prepare,
                    request,
                    provider_payload,
                )
                provider_payload = rewrite.payload
                transfer_ids = rewrite.newly_sending_transfer_ids

            async def observed_provider_stream() -> AsyncIterator[dict[str, Any]]:
                nonlocal provider_accepted
                upstream_events = self._provider_stream(provider_payload)
                try:
                    async for upstream_event in upstream_events:
                        _safe_diagnostics_call(
                            self._diagnostics,
                            "record_provider_event",
                            diagnostic_handle,
                            _provider_diagnostic_type(upstream_event),
                        )
                        if (
                            transfer_ids
                            and not provider_accepted
                            and self._evidence_egress is not None
                        ):
                            await asyncio.to_thread(
                                self._evidence_egress.mark_provider_accepted,
                                transfer_ids,
                            )
                            provider_accepted = True
                        yield upstream_event
                finally:
                    await _close_async_iterator(upstream_events)

            async for event in translate_minimax_stream(
                observed_provider_stream(),
                translation,
                response_id=response_id,
                secret_values=self._secret_values,
                serial_read_batch_policy=self._serial_read_batch_policy,
                serial_read_batch_read_aliases=self._serial_read_batch_read_aliases,
                serial_read_batch_argument_validator=self._serial_read_batch_argument_validator,
            ):
                diagnostic_type, is_tool_call, result_code = _translated_diagnostic_metadata(event)
                _safe_diagnostics_call(
                    self._diagnostics,
                    "record_translated_event",
                    diagnostic_handle,
                    diagnostic_type,
                    is_tool_call=is_tool_call,
                    result_code=result_code,
                )
                yield event
            _safe_diagnostics_call(self._diagnostics, "finish", diagnostic_handle)
        except asyncio.CancelledError:
            _safe_diagnostics_call(
                self._diagnostics,
                "finish",
                diagnostic_handle,
                "cancelled",
            )
            await self._mark_evidence_unknown(
                transfer_ids,
                provider_accepted=provider_accepted,
                reason="provider_request_cancelled_before_acceptance",
            )
            raise
        except GatewayError as exc:
            _safe_diagnostics_call(
                self._diagnostics,
                "finish",
                diagnostic_handle,
                exc.code,
            )
            await self._mark_evidence_unknown(
                transfer_ids,
                provider_accepted=provider_accepted,
                reason=exc.code,
            )
            yield safe_failure_event(exc, response_id=response_id)
        except Exception:
            _safe_diagnostics_call(
                self._diagnostics,
                "finish",
                diagnostic_handle,
                "gateway_error",
            )
            await self._mark_evidence_unknown(
                transfer_ids,
                provider_accepted=provider_accepted,
                reason="gateway_unexpected_before_acceptance",
            )
            yield safe_failure_event(GatewayError(), response_id=response_id)

    async def _mark_evidence_unknown(
        self,
        transfer_ids: tuple[str, ...],
        *,
        provider_accepted: bool,
        reason: str,
    ) -> None:
        if (
            provider_accepted
            or not transfer_ids
            or self._evidence_egress is None
        ):
            return
        await asyncio.to_thread(
            self._evidence_egress.mark_outcome_unknown,
            transfer_ids,
            reason=reason,
        )


__all__ = [
    "CodexMiniMaxGateway",
    "GatewayError",
    "GatewayProtocolError",
    "GatewayRequestInvalid",
    "GatewayTimeout",
    "GatewayTranslation",
    "GatewayTransportError",
    "MiniMaxAnthropicTransport",
    "MiniMaxGatewayDiagnostics",
    "MiniMaxSingleToolTurnPolicy",
    "SerialReadBatchPolicy",
    "encode_sse_event",
    "parse_anthropic_sse",
    "safe_failure_event",
    "translate_minimax_stream",
    "translate_responses_request",
]
