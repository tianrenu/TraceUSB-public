from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator

from app.domain.codex_responses import CodexResponsesRequest
from app.services.codex_minimax_gateway import (
    CodexMiniMaxGateway,
    GatewayTransportError,
)
from app.services.minimax_gateway_diagnostics import MiniMaxGatewayDiagnostics


def _request() -> CodexResponsesRequest:
    return CodexResponsesRequest.model_validate(
        {
            "model": "MiniMax-M3",
            "input": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "status"}],
                }
            ],
            "instructions": "synthetic",
            "tools": [],
            "store": False,
            "stream": True,
            "include": ["reasoning.encrypted_content"],
            "tool_choice": "auto",
            "parallel_tool_calls": False,
        }
    )


async def _events(items: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    for item in items:
        yield item


async def _collect(stream) -> list[dict[str, Any]]:
    return [item async for item in stream]


def _success_stream() -> list[dict[str, Any]]:
    return [
        {
            "type": "message_start",
            "message": {"usage": {"input_tokens": 1, "cache_read_input_tokens": 0}},
        },
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "text", "text": "done"},
        },
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 1},
        },
        {"type": "message_stop"},
    ]


def test_diagnostics_records_closed_success_metadata_only():
    diagnostics = MiniMaxGatewayDiagnostics()
    handle = diagnostics.begin_request()
    diagnostics.record_provider_event(handle, "message_start")
    diagnostics.record_provider_event(handle, "content_block_start")
    diagnostics.record_translated_event(handle, "response.created")
    diagnostics.record_translated_event(
        handle,
        "response.output_item.added",
        is_tool_call=True,
    )
    diagnostics.record_translated_event(handle, "response.completed")
    diagnostics.finish(handle)

    snapshot = diagnostics.snapshot()
    assert snapshot["schema_version"] == "traceusb.minimax_gateway_diagnostics.v1"
    assert snapshot["observer_failed"] is False
    assert snapshot["overflow"] is False
    assert snapshot["closure_complete"] is True
    assert snapshot["candidate_ordinal"] == 1
    assert snapshot["request_observations"] == [
        {
            "ordinal": 1,
            "response_started": True,
            "provider_event_count": 2,
            "translated_tool_call_count": 1,
            "result_code": "completed",
        }
    ]
    serialized = json.dumps(snapshot, ensure_ascii=False)
    assert "function_call" not in serialized
    assert "case_status_read" not in serialized


def test_diagnostics_unknown_failure_is_closed_and_overflow_is_bounded():
    diagnostics = MiniMaxGatewayDiagnostics(max_requests=1, max_provider_events=1)
    handle = diagnostics.begin_request()
    diagnostics.record_provider_event(handle, "message_start")
    diagnostics.record_provider_event(handle, "provider_raw_secret_marker")
    diagnostics.record_translated_event(
        handle,
        "response.failed",
        result_code="untrusted_provider_code",
    )
    diagnostics.finish(handle)
    assert diagnostics.begin_request() is None

    snapshot = diagnostics.snapshot()
    assert snapshot["overflow"] is True
    assert snapshot["closure_complete"] is True
    assert snapshot["request_observations"][0]["result_code"] == "gateway_error"
    serialized = json.dumps(snapshot, ensure_ascii=False)
    assert "provider_raw_secret_marker" not in serialized
    assert "untrusted_provider_code" not in serialized


def test_diagnostics_marks_unclosed_and_duplicate_finish_invalid():
    diagnostics = MiniMaxGatewayDiagnostics()
    handle = diagnostics.begin_request()
    diagnostics.record_provider_event(handle, "message_start")
    assert diagnostics.snapshot()["closure_complete"] is False
    diagnostics.finish(handle)
    assert diagnostics.snapshot()["closure_complete"] is True
    diagnostics.finish(handle)
    snapshot = diagnostics.snapshot()
    assert snapshot["observer_failed"] is True
    assert snapshot["closure_complete"] is True


def test_diagnostics_marks_translated_tool_overflow():
    diagnostics = MiniMaxGatewayDiagnostics()
    handle = diagnostics.begin_request()
    for _ in range(11):
        diagnostics.record_translated_event(
            handle,
            "response.output_item.added",
            is_tool_call=True,
        )
    diagnostics.finish(handle)
    snapshot = diagnostics.snapshot()
    assert snapshot["overflow"] is True
    assert snapshot["request_observations"][0]["translated_tool_call_count"] == 10


def test_observer_failure_does_not_change_gateway_stream():
    request = _request()

    class BrokenObserver:
        def begin_request(self):
            raise RuntimeError("observer failure")

        def mark_observer_failed(self):
            raise RuntimeError("observer failure")

    async def provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        async for event in _events(_success_stream()):
            yield event

    expected = asyncio.run(
        _collect(
            CodexMiniMaxGateway(
                provider,
                response_id_factory=lambda: "resp-parity",
            ).stream_events(request)
        )
    )
    observed = asyncio.run(
        _collect(
            CodexMiniMaxGateway(
                provider,
                response_id_factory=lambda: "resp-parity",
                diagnostics=BrokenObserver(),  # type: ignore[arg-type]
            ).stream_events(request)
        )
    )
    assert observed == expected


def test_observer_record_and_finish_faults_do_not_change_gateway_stream():
    request = _request()

    class BrokenObserver:
        def begin_request(self):
            return 1

        def record_provider_event(self, *_args, **_kwargs):
            raise RuntimeError("observer failure")

        def record_translated_event(self, *_args, **_kwargs):
            raise RuntimeError("observer failure")

        def finish(self, *_args, **_kwargs):
            raise RuntimeError("observer failure")

        def mark_observer_failed(self):
            return None

    async def provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        async for event in _events(_success_stream()):
            yield event

    expected = asyncio.run(
        _collect(
            CodexMiniMaxGateway(
                provider,
                response_id_factory=lambda: "resp-record-parity",
            ).stream_events(request)
        )
    )
    observed = asyncio.run(
        _collect(
            CodexMiniMaxGateway(
                provider,
                response_id_factory=lambda: "resp-record-parity",
                diagnostics=BrokenObserver(),  # type: ignore[arg-type]
            ).stream_events(request)
        )
    )
    assert observed == expected


def test_gateway_populates_diagnostics_without_raw_provider_content():
    diagnostics = MiniMaxGatewayDiagnostics()
    request = _request()

    async def provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        async for event in _events(_success_stream()):
            yield event

    result = asyncio.run(
        _collect(
            CodexMiniMaxGateway(
                provider,
                response_id_factory=lambda: "resp-diagnostics",
                diagnostics=diagnostics,
            ).stream_events(request)
        )
    )
    assert result[-1]["type"] == "response.completed"
    snapshot = diagnostics.snapshot()
    assert snapshot["observer_failed"] is False
    assert snapshot["request_observations"][0]["response_started"] is True
    assert snapshot["request_observations"][0]["result_code"] == "completed"
    assert "done" not in json.dumps(snapshot, ensure_ascii=False)


def test_gateway_diagnostics_classifies_provider_transport_failure():
    diagnostics = MiniMaxGatewayDiagnostics()

    async def provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        if False:
            yield {}
        raise GatewayTransportError()

    result = asyncio.run(
        _collect(
            CodexMiniMaxGateway(
                provider,
                response_id_factory=lambda: "resp-error",
                diagnostics=diagnostics,
            ).stream_events(_request())
        )
    )
    assert result[-1]["type"] == "response.failed"
    assert diagnostics.snapshot()["request_observations"][0]["result_code"] == (
        "provider_transport_error"
    )


def test_gateway_diagnostics_classifies_cancelled_stream():
    diagnostics = MiniMaxGatewayDiagnostics()
    gate = asyncio.Event()

    async def provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        yield {"type": "message_start", "message": {"usage": {}}}
        await gate.wait()

    async def run_cancelled() -> None:
        stream = CodexMiniMaxGateway(
            provider,
            response_id_factory=lambda: "resp-cancel",
            diagnostics=diagnostics,
        ).stream_events(_request())
        iterator = stream.__aiter__()
        assert (await iterator.__anext__())["type"] == "response.created"
        pending = asyncio.create_task(iterator.__anext__())
        await asyncio.sleep(0)
        pending.cancel()
        try:
            await pending
        except asyncio.CancelledError:
            pass

    asyncio.run(run_cancelled())
    assert diagnostics.snapshot()["request_observations"][0]["result_code"] == "cancelled"
