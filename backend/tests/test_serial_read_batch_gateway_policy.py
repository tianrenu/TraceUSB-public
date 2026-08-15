from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator

import pytest

from app.domain.codex_responses import CodexResponsesRequest
from app.core.paths import RuntimePaths
from app.services.codex_minimax_gateway import (
    GatewayProtocolError,
    GatewayRequestInvalid,
    GatewayTimeout,
    SerialReadBatchPolicy,
    parse_anthropic_sse,
    translate_minimax_stream,
    translate_responses_request,
)
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.serial_read_batch_policy import derive_read_only_provider_aliases


def _request(*, tool_names: tuple[str, ...] = ("case_status_read",)) -> CodexResponsesRequest:
    return CodexResponsesRequest.model_validate(
        {
            "model": "gpt-5-codex",
            "instructions": "synthetic serial read batch",
            "input": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "read"}],
                }
            ],
            "tools": [
                {
                    "type": "namespace",
                    "name": "mcp__traceusb",
                    "description": "synthetic read-only tools",
                    "tools": [
                        {
                            "type": "function",
                            "name": tool_name,
                            "description": f"synthetic {tool_name}",
                            "parameters": {
                                "type": "object",
                                "properties": {},
                                "additionalProperties": False,
                            },
                        }
                        for tool_name in tool_names
                    ],
                }
            ],
            "tool_choice": "auto",
            "parallel_tool_calls": False,
            "reasoning": {"summary": "auto"},
            "store": False,
            "stream": True,
            "stream_options": None,
            "include": ["reasoning.encrypted_content"],
            "service_tier": "auto",
            "prompt_cache_key": None,
            "text": None,
            "client_metadata": None,
        }
    )


def _batch_events(
    *,
    arguments: tuple[str, ...] = ("{}", "{}"),
    provider_names: tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    provider_names = provider_names or ("mcp__traceusb__case_status_read",) * len(arguments)
    if len(provider_names) != len(arguments):
        raise ValueError("provider_names and arguments must have the same length")
    events: list[dict[str, Any]] = [
        {
            "type": "message_start",
            "message": {"usage": {"input_tokens": 1}},
        }
    ]
    for index, (call_id, raw_arguments, provider_name) in enumerate(
        zip(
            (f"call-{index + 1}" for index in range(len(arguments))),
            arguments,
            provider_names,
            strict=True,
        )
    ):
        events.extend(
            [
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {
                        "type": "tool_use",
                        "id": call_id,
                        "name": provider_name,
                        "input": {},
                    },
                },
                {
                    "type": "content_block_delta",
                    "index": index,
                    "delta": {
                        "type": "input_json_delta",
                        "partial_json": raw_arguments,
                    },
                },
                {"type": "content_block_stop", "index": index},
            ]
        )
    events.extend(
        [
            {
                "type": "message_delta",
                "delta": {"stop_reason": "tool_use"},
                "usage": {"output_tokens": 2},
            },
            {"type": "message_stop"},
        ]
    )
    return events


async def _events(items: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    for item in items:
        yield item


async def _collect(stream: AsyncIterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event async for event in stream]


def _translation(*, tool_names: tuple[str, ...] = ("case_status_read",)):
    return translate_responses_request(_request(tool_names=tool_names))


def _validate(provider_name: str, arguments: dict[str, Any]) -> None:
    assert provider_name == "mcp__traceusb__case_status_read"
    if arguments:
        raise ValueError("case_status_read accepts an empty object")


def _validate_any(_provider_name: str, _arguments: dict[str, Any]) -> None:
    return None


def test_serial_read_batch_candidate_keeps_single_windows_command_callable():
    provider_name = "mcp__traceusb__windows_command_execute"
    result = asyncio.run(
        _collect(
            translate_minimax_stream(
                _events(
                    _batch_events(
                        arguments=("{}",),
                        provider_names=(provider_name,),
                    )
                ),
                _translation(tool_names=("windows_command_execute",)),
                response_id="resp-single-command",
                serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
                serial_read_batch_read_aliases={"mcp__traceusb__case_status_read"},
                serial_read_batch_argument_validator=_validate_any,
            )
        )
    )

    calls = [
        event["item"]["call_id"]
        for event in result
        if event["type"] == "response.output_item.added"
    ]
    assert calls == ["call-1"]
    assert result[-1]["type"] == "response.completed"


def test_serial_read_batch_candidate_rejects_read_write_mixed_batch():
    events = _batch_events(
        provider_names=(
            "mcp__traceusb__case_status_read",
            "mcp__traceusb__windows_command_execute",
        )
    )
    emitted: list[dict[str, Any]] = []
    with pytest.raises(GatewayProtocolError):
        asyncio.run(
            _drain(
                translate_minimax_stream(
                    _events(events),
                    _translation(tool_names=("case_status_read", "windows_command_execute")),
                    response_id="resp-mixed-batch",
                    serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
                    serial_read_batch_read_aliases={"mcp__traceusb__case_status_read"},
                    serial_read_batch_argument_validator=_validate_any,
                ),
                emitted,
            )
        )
    assert emitted == []


def test_serial_read_batch_candidate_rejects_more_than_two_tool_calls():
    names = ("case_status_read", "evidence_search", "windows_command_execute")
    provider_names = tuple(f"mcp__traceusb__{name}" for name in names)
    emitted: list[dict[str, Any]] = []
    with pytest.raises(GatewayProtocolError):
        asyncio.run(
            _drain(
                translate_minimax_stream(
                    _events(
                        _batch_events(
                            arguments=("{}", "{}", "{}"),
                            provider_names=provider_names,
                        )
                    ),
                    _translation(tool_names=names),
                    response_id="resp-three-calls",
                    serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
                    serial_read_batch_read_aliases={
                        "mcp__traceusb__case_status_read",
                        "mcp__traceusb__evidence_search",
                    },
                    serial_read_batch_argument_validator=_validate_any,
                ),
                emitted,
            )
        )
    assert emitted == []


def test_serial_read_batch_policy_defers_all_events_until_complete_validation():
    result = asyncio.run(
        _collect(
            translate_minimax_stream(
                _events(_batch_events()),
                _translation(),
                response_id="resp-batch",
                serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
                serial_read_batch_read_aliases={"mcp__traceusb__case_status_read"},
                serial_read_batch_argument_validator=_validate,
            )
        )
    )

    assert result[0]["type"] == "response.created"
    assert result[-1]["type"] == "response.completed"
    calls = [
        event["item"]["call_id"]
        for event in result
        if event["type"] == "response.output_item.added"
    ]
    assert calls == ["call-1", "call-2"]
    assert result.index(next(event for event in result if event["type"] == "response.created")) == 0


def test_serial_read_batch_invalid_json_emits_no_partial_events():
    emitted: list[dict[str, Any]] = []
    stream = translate_minimax_stream(
        _events(_batch_events(arguments=('{"scope":1,"scope":2}', '{"scope":"two"}'))),
        _translation(),
        response_id="resp-duplicate",
        serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
        serial_read_batch_read_aliases={"mcp__traceusb__case_status_read"},
        serial_read_batch_argument_validator=_validate,
    )
    with pytest.raises(GatewayProtocolError):
        asyncio.run(_drain(stream, emitted))
    assert emitted == []


async def _drain(
    stream: AsyncIterator[dict[str, Any]], emitted: list[dict[str, Any]]
) -> None:
    async for event in stream:
        emitted.append(event)


def test_default_reject_policy_keeps_multiple_tool_calls_fail_closed():
    with pytest.raises(GatewayProtocolError):
        asyncio.run(
            _collect(
                translate_minimax_stream(
                    _events(_batch_events()),
                    _translation(),
                    response_id="resp-reject",
                )
            )
        )


def test_serial_read_batch_policy_requires_server_owned_aliases():
    with pytest.raises(GatewayRequestInvalid):
        asyncio.run(
            _collect(
                translate_minimax_stream(
                    _events(_batch_events()),
                    _translation(),
                    response_id="resp-no-alias",
                    serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
                )
            )
        )


def test_read_alias_catalog_is_closed_and_derived_from_actual_registry(tmp_path):
    registry = InvestigationToolRegistry(RuntimePaths.from_home(tmp_path))
    aliases = derive_read_only_provider_aliases(registry.manifest())
    assert aliases == {
        "mcp__traceusb__case_status_read",
        "mcp__traceusb__evidence_search",
    }
    assert "mcp__traceusb__windows_command_execute" not in aliases


@pytest.mark.parametrize("indices", [(1, 2), (0, 2)])
def test_serial_read_batch_rejects_non_contiguous_provider_indices(indices):
    events = _batch_events()
    for event in events:
        if event.get("type") in {"content_block_start", "content_block_delta", "content_block_stop"}:
            event["index"] = indices[0] if event["index"] == 0 else indices[1]
    emitted: list[dict[str, Any]] = []
    with pytest.raises(GatewayProtocolError):
        asyncio.run(
            _drain(
                translate_minimax_stream(
                    _events(events),
                    _translation(),
                    response_id="resp-non-contiguous",
                    serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
                    serial_read_batch_read_aliases={"mcp__traceusb__case_status_read"},
                    serial_read_batch_argument_validator=_validate,
                ),
                emitted,
            )
        )
    assert emitted == []


def test_serial_read_batch_rejects_zero_tool_and_mixed_text_before_emission():
    zero_tool = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 1}}},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}},
        {"type": "message_stop"},
    ]
    text_block = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 1}}},
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "text", "text": "thinking"},
        },
        {"type": "content_block_stop", "index": 0},
        {
            "type": "content_block_start",
            "index": 1,
            "content_block": {
                "type": "tool_use",
                "id": "call-1",
                "name": "mcp__traceusb__case_status_read",
                "input": {},
            },
        },
        {
            "type": "content_block_delta",
            "index": 1,
            "delta": {"type": "input_json_delta", "partial_json": "{}"},
        },
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}},
        {"type": "message_stop"},
    ]
    for name, events in (("zero", zero_tool), ("mixed", text_block)):
        emitted: list[dict[str, Any]] = []
        with pytest.raises(GatewayProtocolError):
            asyncio.run(
                _drain(
                    translate_minimax_stream(
                        _events(events),
                        _translation(),
                        response_id=f"resp-{name}",
                        serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
                        serial_read_batch_read_aliases={"mcp__traceusb__case_status_read"},
                        serial_read_batch_argument_validator=_validate,
                    ),
                    emitted,
                )
            )
        assert emitted == []


def test_serial_read_batch_rejects_argument_limit_and_slow_trickle(monkeypatch):
    huge = "{\"x\":\"" + ("a" * 33_000) + "\"}"
    emitted: list[dict[str, Any]] = []
    with pytest.raises(GatewayProtocolError):
        asyncio.run(
            _drain(
                translate_minimax_stream(
                    _events(_batch_events(arguments=(huge, "{}"))),
                    _translation(),
                    response_id="resp-argument-limit",
                    serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
                    serial_read_batch_read_aliases={"mcp__traceusb__case_status_read"},
                    serial_read_batch_argument_validator=_validate,
                ),
                emitted,
            )
        )
    assert emitted == []

    async def slow_events() -> AsyncIterator[dict[str, Any]]:
        await asyncio.sleep(0.02)
        yield {"type": "message_start", "message": {"usage": {}}}

    monkeypatch.setattr(
        "app.services.codex_minimax_gateway.SERIAL_READ_BATCH_MAX_WALL_CLOCK_SECONDS",
        0.001,
    )
    emitted = []
    with pytest.raises(GatewayTimeout):
        asyncio.run(
            _drain(
                translate_minimax_stream(
                    slow_events(),
                    _translation(),
                    response_id="resp-slow",
                    serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
                    serial_read_batch_read_aliases={"mcp__traceusb__case_status_read"},
                    serial_read_batch_argument_validator=_validate,
                ),
                emitted,
            )
        )
    assert emitted == []


def test_raw_anthropic_sse_rejects_duplicate_keys_and_non_finite_numbers():
    async def lines() -> AsyncIterator[str]:
        yield "event: message_start\n"
        yield 'data: {"type":"message_start","type":"message_start"}\n'
        yield "\n"

    with pytest.raises(GatewayProtocolError):
        asyncio.run(_collect(parse_anthropic_sse(lines())))

    async def non_finite() -> AsyncIterator[str]:
        yield "event: message_start\n"
        yield 'data: {"type":"message_start","usage":NaN}\n'
        yield "\n"

    with pytest.raises(GatewayProtocolError):
        asyncio.run(_collect(parse_anthropic_sse(non_finite())))
