from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, AsyncIterator

import pytest
from pydantic import ValidationError

from app.domain.codex_responses import CodexResponsesRequest
from app.services.codex_minimax_gateway import (
    CodexMiniMaxGateway,
    GatewayProtocolError,
    GatewayRequestInvalid,
    GatewayTimeout,
    GatewayTransportError,
    MiniMaxAnthropicTransport,
    encode_sse_event,
    parse_anthropic_sse,
    safe_failure_event,
    translate_minimax_stream,
    translate_responses_request,
)
from app.services.minimax_single_tool_turn_policy import MiniMaxSingleToolTurnPolicy


FIXTURES = Path(__file__).parent / "fixtures" / "minimax_protocol"


def _json(path: str) -> dict[str, Any]:
    return json.loads((FIXTURES / path).read_text(encoding="utf-8"))


def _jsonl(path: str) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in (FIXTURES / path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


async def _events(items: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    for item in items:
        yield item


async def _collect(stream: AsyncIterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item async for item in stream]


def test_basic_responses_request_matches_minimax_golden():
    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))

    translated = translate_responses_request(
        request,
        minimax_model="MiniMax-M3",
        max_tokens=4096,
    )

    assert translated.payload == _json("requests/basic.minimax.json")
    assert translated.provider_to_codex_tool == {
        "case_status_read": (None, "case_status_read")
    }
    serialized = json.dumps(translated.payload, ensure_ascii=False)
    assert "traceusb-runtime-probe" not in serialized
    assert "thread-demo-001" not in serialized
    assert "cache-demo-001" not in serialized
    assert "reasoning.encrypted_content" not in serialized


def test_native_single_tool_turn_policy_adds_only_provider_native_mapping():
    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))

    translated = translate_responses_request(
        request,
        single_tool_turn_policy=MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1,
    )

    assert translated.payload["tool_choice"] == {
        "type": "auto",
        "disable_parallel_tool_use": True,
    }
    assert "parallel_tool_calls" not in translated.payload


def test_single_tool_turn_policy_requires_server_owned_enum():
    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))

    with pytest.raises(GatewayRequestInvalid):
        translate_responses_request(request, single_tool_turn_policy="native_disable_parallel_v1")  # type: ignore[arg-type]


def test_gateway_candidate_policy_is_sent_to_provider_without_changing_default():
    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))
    observed: list[dict[str, Any]] = []

    async def provider(payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        observed.append(payload)
        if False:
            yield {}

    # The empty stream is intentionally not a success path; the assertion only
    # verifies the candidate policy is translated before provider invocation.
    gateway = CodexMiniMaxGateway(
        provider,
        response_id_factory=lambda: "resp-policy",
        single_tool_turn_policy=MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1,
    )
    result = asyncio.run(_collect(gateway.stream_events(request)))

    assert result[-1]["type"] == "response.failed"
    assert observed[0]["tool_choice"] == {
        "type": "auto",
        "disable_parallel_tool_use": True,
    }


def test_tool_result_continuation_matches_minimax_golden():
    request = CodexResponsesRequest.model_validate(
        _json("requests/tool_result_continuation.responses.json")
    )

    translated = translate_responses_request(request)

    assert translated.payload == _json("requests/tool_result_continuation.minimax.json")
    assert translated.provider_to_codex_tool == {
        "mcp__traceusb__case_status_read": ("mcp__traceusb", "case_status_read")
    }


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data.update({"store": True}),
        lambda data: data.update({"stream": False}),
        lambda data: data.update({"tool_choice": "required"}),
        lambda data: data.update({"parallel_tool_calls": True}),
        lambda data: data.update({"include": ["unknown.field"]}),
        lambda data: data.update({"reasoning": {"summary": "detailed"}}),
        lambda data: data["tools"].append(
            {"type": "web_search", "external_web_access": False}
        ),
    ],
)
def test_unsupported_request_modes_fail_closed(mutate):
    payload = _json("requests/basic.responses.json")
    mutate(payload)

    with pytest.raises((GatewayRequestInvalid, ValidationError)):
        request = CodexResponsesRequest.model_validate(payload)
        translate_responses_request(request)


def test_late_system_message_and_orphan_tool_result_are_rejected():
    late_system = _json("requests/basic.responses.json")
    late_system["input"].append(
        {
            "type": "message",
            "role": "system",
            "content": [{"type": "input_text", "text": "Too late."}],
        }
    )
    orphan = _json("requests/basic.responses.json")
    orphan["input"].append(
        {"type": "function_call_output", "call_id": "missing", "output": "{}"}
    )

    with pytest.raises(GatewayRequestInvalid):
        translate_responses_request(CodexResponsesRequest.model_validate(late_system))
    with pytest.raises(GatewayRequestInvalid):
        translate_responses_request(CodexResponsesRequest.model_validate(orphan))


def test_image_and_structured_tool_output_are_rejected_by_wire_model():
    payload = _json("requests/basic.responses.json")
    payload["input"][1]["content"] = [
        {"type": "input_image", "image_url": "https://example.invalid/demo.png"}
    ]
    with pytest.raises(ValidationError):
        CodexResponsesRequest.model_validate(payload)

    payload = _json("requests/basic.responses.json")
    payload["input"].append(
        {"type": "function_call_output", "call_id": "x", "output": [{"type": "text"}]}
    )
    with pytest.raises(ValidationError):
        CodexResponsesRequest.model_validate(payload)


def test_text_stream_matches_responses_golden():
    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))
    translation = translate_responses_request(request)

    result = asyncio.run(
        _collect(
            translate_minimax_stream(
                _events(_jsonl("streams/text.minimax.jsonl")),
                translation,
                response_id="resp_demo_text",
            )
        )
    )

    assert result == _jsonl("streams/text.responses.jsonl")


@pytest.mark.parametrize("insert_at", [0, 1], ids=["before_start", "after_start"])
def test_provider_ping_keepalive_is_ignored_without_changing_responses_stream(
    insert_at: int,
):
    events = _jsonl("streams/text.minimax.jsonl")
    events.insert(insert_at, {"type": "ping"})
    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))
    translation = translate_responses_request(request)

    result = asyncio.run(
        _collect(
            translate_minimax_stream(
                _events(events),
                translation,
                response_id="resp_demo_text",
            )
        )
    )

    assert result == _jsonl("streams/text.responses.jsonl")


def test_tool_stream_preserves_raw_partial_json_and_matches_golden():
    request = CodexResponsesRequest.model_validate(
        _json("requests/tool_result_continuation.responses.json")
    )
    translation = translate_responses_request(request)

    result = asyncio.run(
        _collect(
            translate_minimax_stream(
                _events(_jsonl("streams/tool_use.minimax.jsonl")),
                translation,
                response_id="resp_demo_tool",
            )
        )
    )

    assert result == _jsonl("streams/tool_use.responses.jsonl")
    done = next(item for item in result if item["type"] == "response.output_item.done")
    assert done["item"]["arguments"] == '{"scope":"summary"}'


def test_malformed_tool_arguments_never_emit_authoritative_done_or_completed():
    request = CodexResponsesRequest.model_validate(
        _json("requests/tool_result_continuation.responses.json")
    )
    translation = translate_responses_request(request)

    with pytest.raises(GatewayProtocolError) as exc_info:
        asyncio.run(
            _collect(
                translate_minimax_stream(
                    _events(_jsonl("errors/malformed_tool_args.minimax.jsonl")),
                    translation,
                    response_id="resp_bad_tool",
                )
            )
        )

    assert str(exc_info.value) == "MiniMax returned an invalid protocol stream."


def test_max_tokens_emits_incomplete_not_completed():
    events = _jsonl("streams/text.minimax.jsonl")
    events[-2]["delta"]["stop_reason"] = "max_tokens"
    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))
    translation = translate_responses_request(request)

    result = asyncio.run(
        _collect(
            translate_minimax_stream(
                _events(events), translation, response_id="resp_incomplete"
            )
        )
    )

    assert result[-1] == {
        "type": "response.incomplete",
        "response": {
            "id": "resp_incomplete",
            "incomplete_details": {"reason": "max_output_tokens"},
        },
    }
    assert all(item["type"] != "response.completed" for item in result)


def test_provider_timeout_is_bounded_and_secret_free():
    secret = "synthetic-secret-only-in-memory"

    async def timed_out() -> AsyncIterator[dict[str, Any]]:
        if False:
            yield {}
        raise TimeoutError(f"provider echoed {secret}")

    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))
    translation = translate_responses_request(request)

    with pytest.raises(GatewayTimeout) as exc_info:
        asyncio.run(
            _collect(
                translate_minimax_stream(
                    timed_out(), translation, response_id="resp_timeout"
                )
            )
        )

    assert str(exc_info.value) == "MiniMax gateway timed out."
    assert secret not in str(exc_info.value)
    failure = safe_failure_event(exc_info.value, response_id="resp_timeout")
    assert secret not in json.dumps(failure)


def test_cancellation_closes_upstream_and_propagates():
    class CancelledStream:
        def __init__(self):
            self.closed = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            raise asyncio.CancelledError

        async def aclose(self):
            self.closed = True

    upstream = CancelledStream()
    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))
    translation = translate_responses_request(request)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            _collect(
                translate_minimax_stream(
                    upstream, translation, response_id="resp_cancelled"
                )
            )
        )

    assert upstream.closed is True


def test_secret_value_is_rejected_without_leaking_from_error():
    secret = "synthetic-secret-only-in-memory"
    payload = _json("requests/basic.responses.json")
    payload["input"][1]["content"][0]["text"] = f"echo {secret}"

    with pytest.raises(GatewayRequestInvalid) as exc_info:
        translate_responses_request(
            CodexResponsesRequest.model_validate(payload),
            secret_values=(secret,),
        )

    assert secret not in str(exc_info.value)


def test_provider_secret_echo_is_rejected_without_leaking():
    secret = "synthetic-secret-only-in-memory"
    events = _jsonl("streams/text.minimax.jsonl")
    events[2]["delta"]["text"] = secret
    request = CodexResponsesRequest.model_validate(_json("requests/basic.responses.json"))
    translation = translate_responses_request(request)

    with pytest.raises(GatewayProtocolError) as exc_info:
        asyncio.run(
            _collect(
                translate_minimax_stream(
                    _events(events),
                    translation,
                    response_id="resp_secret_echo",
                    secret_values=(secret,),
                )
            )
        )

    assert secret not in str(exc_info.value)


def test_namespace_alias_collision_fails_closed():
    payload = _json("requests/basic.responses.json")
    payload["tools"] = [
        {
            "type": "namespace",
            "name": "a",
            "tools": [
                {
                    "type": "function",
                    "name": "b__c",
                    "description": "first",
                    "parameters": {"type": "object"},
                }
            ],
        },
        {
            "type": "namespace",
            "name": "a__b",
            "tools": [
                {
                    "type": "function",
                    "name": "c",
                    "description": "second",
                    "parameters": {"type": "object"},
                }
            ],
        },
    ]

    with pytest.raises(GatewayRequestInvalid):
        translate_responses_request(CodexResponsesRequest.model_validate(payload))


def test_second_tool_use_block_is_rejected_when_parallel_calls_are_disabled():
    events = _jsonl("streams/tool_use.minimax.jsonl")
    duplicate_start = json.loads(json.dumps(events[1]))
    duplicate_start["index"] = 1
    duplicate_start["content_block"]["id"] = "call_demo_003"
    events.insert(2, duplicate_start)
    request = CodexResponsesRequest.model_validate(
        _json("requests/tool_result_continuation.responses.json")
    )
    translation = translate_responses_request(request)

    with pytest.raises(GatewayProtocolError):
        asyncio.run(
            _collect(
                translate_minimax_stream(
                    _events(events), translation, response_id="resp_parallel"
                )
            )
        )


def test_sse_encoder_is_compact_utf8_and_exactly_framed():
    event = {"type": "response.output_text.delta", "delta": "证据"}

    encoded = encode_sse_event(event)

    assert encoded == (
        'event: response.output_text.delta\n'
        'data: {"type":"response.output_text.delta","delta":"证据"}\n\n'
    ).encode("utf-8")


def test_raw_anthropic_sse_parser_accepts_exact_framing():
    source = _jsonl("streams/text.minimax.jsonl")[:2]
    framed: list[str] = []
    for event in source:
        framed.extend(
            [
                f"event: {event['type']}\n",
                f"data: {json.dumps(event, ensure_ascii=False, separators=(',', ':'))}\n",
                "\n",
            ]
        )

    parsed = asyncio.run(_collect(parse_anthropic_sse(_line_events(framed))))

    assert parsed == source


@pytest.mark.parametrize(
    "lines",
    [
        ["event: message_start\n", "data: not-json\n", "\n"],
        [
            "event: message_start\n",
            'data: {"type":"message_stop"}\n',
            "\n",
        ],
        ["data: {\"type\":\"message_start\"}\n"],
        [b"data: \xff\n", b"\n"],
    ],
    ids=["invalid_json", "event_mismatch", "unterminated", "invalid_utf8"],
)
def test_raw_anthropic_sse_parser_rejects_invalid_frames(lines):
    with pytest.raises(GatewayProtocolError):
        asyncio.run(_collect(parse_anthropic_sse(_line_events(lines))))


@pytest.mark.parametrize(
    "lines",
    [
        [f"data: {'x' * (1024 * 1024)}\n", "\n"],
        [
            "event: message_start\n",
            f"data: {'x' * (2 * 1024 * 1024)}\n",
            "\n",
        ],
    ],
    ids=["oversize_wire_line", "oversize_wire_event"],
)
def test_raw_anthropic_sse_parser_rejects_oversize_wire_data(lines):
    with pytest.raises(GatewayProtocolError):
        asyncio.run(_collect(parse_anthropic_sse(_line_events(lines))))


def test_raw_anthropic_sse_parser_rejects_multiline_wire_budget_before_json_parse():
    lines = ["event: message_start\n"]
    lines.extend(f"data: {'x' * 1000}\n" for _ in range(2090))
    lines.append("\n")

    with pytest.raises(GatewayProtocolError):
        asyncio.run(_collect(parse_anthropic_sse(_line_events(lines))))


def test_raw_anthropic_sse_parser_rejects_excessive_data_line_count():
    lines = ["event: message_start\n"]
    lines.extend("data: \n" for _ in range(4097))
    lines.append("\n")

    with pytest.raises(GatewayProtocolError):
        asyncio.run(_collect(parse_anthropic_sse(_line_events(lines))))


def test_minimax_transport_posts_streaming_payload_and_keeps_key_in_header_only():
    secret = "synthetic-secret-only-in-memory"
    captured: list[dict[str, Any]] = []
    source = _jsonl("streams/text.minimax.jsonl")[:1]

    class FakeResponse:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def aiter_lines(self):
            for event in source:
                yield f"event: {event['type']}"
                yield f"data: {json.dumps(event, ensure_ascii=False)}"
                yield ""

    class FakeClient:
        def __init__(self, *, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def stream(self, method, url, *, json, headers):
            captured.append(
                {
                    "method": method,
                    "url": url,
                    "payload": json,
                    "headers": headers,
                    "timeout": self.timeout,
                }
            )
            return FakeResponse()

    payload = {"model": "MiniMax-M3", "stream": True, "messages": []}
    transport = MiniMaxAnthropicTransport(
        secret,
        client_factory=FakeClient,
    )

    result = asyncio.run(_collect(transport.stream(payload)))

    assert result == source
    assert captured == [
        {
            "method": "POST",
            "url": "https://api.minimaxi.com/anthropic/v1/messages",
            "payload": payload,
            "headers": {
                "x-api-key": secret,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            "timeout": 60.0,
        }
    ]
    assert secret not in json.dumps(result, ensure_ascii=False)
    assert secret not in json.dumps(payload, ensure_ascii=False)


@pytest.mark.parametrize("status_code", [429, 503])
def test_minimax_transport_non_success_is_bounded_and_does_not_read_body(
    status_code: int,
):
    secret = "synthetic-secret-only-in-memory"

    class FakeResponse:
        def __init__(self):
            self.status_code = status_code

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def aiter_lines(self):
            yield f"data: provider echoed {secret}"

    class FakeClient:
        def __init__(self, *, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def stream(self, method, url, *, json, headers):
            return FakeResponse()

    transport = MiniMaxAnthropicTransport(secret, client_factory=FakeClient)

    with pytest.raises(GatewayTransportError) as exc_info:
        asyncio.run(_collect(transport.stream({"stream": True})))

    assert str(exc_info.value) == "MiniMax gateway transport failed."
    assert secret not in str(exc_info.value)


def test_golden_fixtures_are_synthetic_parseable_and_secret_free():
    blocked = (
        "MiniMax_API_KEY",
        "x-api-key",
        "authorization",
        "bearer ",
        "sk-",
        "C:\\Users",
        "D:\\Projects",
    )
    files = sorted(path for path in FIXTURES.rglob("*") if path.is_file())

    assert _json("manifest.json")["provenance"] == "sanitized_synthetic"
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert not any(marker.casefold() in text.casefold() for marker in blocked), path
        if path.suffix == ".json":
            json.loads(text)
        elif path.suffix == ".jsonl":
            for line in text.splitlines():
                json.loads(line)


async def _line_events(lines: list[str | bytes]) -> AsyncIterator[str | bytes]:
    for line in lines:
        yield line
