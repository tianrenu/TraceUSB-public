from __future__ import annotations

import asyncio
import json

import pytest

from app.services.codex_test_provider import (
    CodexTestProviderScriptInvalid,
    ScriptedCodexTestProvider,
    TEST_CODEX_PROVIDER_SCRIPT_ENV,
)


def _script() -> str:
    return json.dumps(
        {
            "schema_version": "traceusb.test_codex_provider_script.v1",
            "required_request_text": "TRACEUSB_SYNTHETIC_MARKER",
            "steps": [
                {
                    "kind": "tool",
                    "tool_name": "case_status_read",
                    "call_id": "call-test-status",
                    "arguments": {"scope": "summary"},
                },
                {
                    "kind": "text",
                    "text": "TRACEUSB_SYNTHETIC_DONE",
                },
            ],
        }
    )


def _request(*, with_result: bool = False) -> dict:
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "TRACEUSB_SYNTHETIC_MARKER"}
            ],
        }
    ]
    if with_result:
        messages.extend(
            [
                {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "call-test-status",
                            "name": "mcp__traceusb__case_status_read",
                            "input": {"scope": "summary"},
                        }
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "call-test-status",
                            "content": "{}",
                        }
                    ],
                },
            ]
        )
    return {
        "messages": messages,
        "tools": [
            {
                "name": "mcp__traceusb__case_status_read",
                "description": "Read case status.",
                "input_schema": {
                    "type": "object",
                    "properties": {},
                    "additionalProperties": False,
                },
            }
        ],
    }


def _batch_script() -> str:
    return json.dumps(
        {
            "schema_version": "traceusb.test_codex_provider_script.v1",
            "required_request_text": "TRACEUSB_BATCH_MARKER",
            "steps": [
                {
                    "kind": "tool_batch",
                    "calls": [
                        {
                            "tool_name": "case_status_read",
                            "call_id": "batch-call-1",
                            "arguments": {},
                        },
                        {
                            "tool_name": "case_status_read",
                            "call_id": "batch-call-2",
                            "arguments": {},
                        },
                    ],
                },
                {"kind": "text", "text": "TRACEUSB_BATCH_DONE"},
            ],
        }
    )


def _batch_request(*, with_results: bool = False) -> dict:
    request = _request()
    request["messages"] = [
        {"role": "user", "content": [{"type": "text", "text": "TRACEUSB_BATCH_MARKER"}]}
    ]
    if with_results:
        request["messages"].extend(
            [
                {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "batch-call-1",
                            "name": "mcp__traceusb__case_status_read",
                            "input": {},
                        },
                        {
                            "type": "tool_use",
                            "id": "batch-call-2",
                            "name": "mcp__traceusb__case_status_read",
                            "input": {},
                        },
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": "batch-call-1", "content": "{}"},
                        {"type": "tool_result", "tool_use_id": "batch-call-2", "content": "{}"},
                    ],
                },
            ]
        )
    return request


async def _collect(provider: ScriptedCodexTestProvider, payload: dict) -> list[dict]:
    return [event async for event in provider.stream(payload)]


def test_scripted_provider_emits_one_tool_then_terminal_text():
    provider = ScriptedCodexTestProvider.from_environment(
        {TEST_CODEX_PROVIDER_SCRIPT_ENV: _script()}
    )
    assert provider is not None

    first = asyncio.run(_collect(provider, _request()))
    second = asyncio.run(_collect(provider, _request(with_result=True)))

    tool_start = next(
        item for item in first if item["type"] == "content_block_start"
    )
    assert tool_start["content_block"]["name"] == (
        "mcp__traceusb__case_status_read"
    )
    assert tool_start["content_block"]["id"] == "call-test-status"
    assert first[-2]["delta"]["stop_reason"] == "tool_use"
    text_delta = next(
        item for item in second if item["type"] == "content_block_delta"
    )
    assert text_delta["delta"]["text"] == "TRACEUSB_SYNTHETIC_DONE"
    assert second[-2]["delta"]["stop_reason"] == "end_turn"


def test_scripted_provider_emits_two_read_tools_in_provider_order():
    provider = ScriptedCodexTestProvider.from_environment(
        {TEST_CODEX_PROVIDER_SCRIPT_ENV: _batch_script()}
    )
    assert provider is not None

    first = asyncio.run(_collect(provider, _batch_request()))
    second = asyncio.run(_collect(provider, _batch_request(with_results=True)))

    starts = [
        item for item in first if item["type"] == "content_block_start"
    ]
    assert [item["index"] for item in starts] == [0, 1]
    assert [item["content_block"]["id"] for item in starts] == [
        "batch-call-1",
        "batch-call-2",
    ]
    assert first[-2]["delta"]["stop_reason"] == "tool_use"
    assert second[-2]["delta"]["stop_reason"] == "end_turn"


def test_scripted_provider_fails_closed_on_missing_marker_or_tool_result():
    provider = ScriptedCodexTestProvider.from_environment(
        {TEST_CODEX_PROVIDER_SCRIPT_ENV: _script()}
    )
    assert provider is not None
    request = _request()
    request["messages"][0]["content"][0]["text"] = "unexpected request"
    with pytest.raises(CodexTestProviderScriptInvalid, match="marker"):
        asyncio.run(_collect(provider, request))

    provider = ScriptedCodexTestProvider.from_environment(
        {TEST_CODEX_PROVIDER_SCRIPT_ENV: _script()}
    )
    assert provider is not None
    asyncio.run(_collect(provider, _request()))
    with pytest.raises(CodexTestProviderScriptInvalid, match="Tool result"):
        asyncio.run(_collect(provider, _request()))


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "{}",
        json.dumps(
            {
                "schema_version": "traceusb.test_codex_provider_script.v1",
                "required_request_text": "x",
                "steps": [
                    {
                        "kind": "tool",
                        "tool_name": "case_status_read",
                        "call_id": "duplicate",
                        "arguments": {},
                    },
                    {
                        "kind": "tool",
                        "tool_name": "case_status_read",
                        "call_id": "duplicate",
                        "arguments": {},
                    },
                    {"kind": "text", "text": "done"},
                ],
            }
        ),
    ],
)
def test_scripted_provider_rejects_invalid_scripts(raw: str):
    with pytest.raises(CodexTestProviderScriptInvalid):
        ScriptedCodexTestProvider.from_environment(
            {TEST_CODEX_PROVIDER_SCRIPT_ENV: raw}
        )


def test_scripted_provider_rejects_protected_secret():
    raw = _script().replace(
        "TRACEUSB_SYNTHETIC_DONE",
        "TRACEUSB_SYNTHETIC_DONE protected-value",
    )

    with pytest.raises(CodexTestProviderScriptInvalid, match="protected secret"):
        ScriptedCodexTestProvider.from_environment(
            {TEST_CODEX_PROVIDER_SCRIPT_ENV: raw},
            secret_values=("protected-value",),
        )
