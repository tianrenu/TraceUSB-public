from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any, AsyncIterator
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import (  # noqa: E402
    MINIMAX_MODEL,
    get_minimax_api_key,
    get_minimax_api_key_values,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.codex_responses import CodexResponsesRequest  # noqa: E402
from app.services.codex_minimax_gateway import (  # noqa: E402
    CodexMiniMaxGateway,
    MiniMaxAnthropicTransport,
    translate_responses_request,
)


TEXT_MARKER = "TRACEUSB_LIVE_TEXT_OK"
CONTINUATION_MARKER = "TRACEUSB_LIVE_CONTINUATION_OK"
TOOL_NAME = "case_status_read"


class LiveProbeError(RuntimeError):
    def __init__(self, code: str, *, diagnostics: dict[str, Any] | None = None):
        self.code = code
        self.diagnostics = diagnostics or {}
        super().__init__(code)


async def _collect(stream: AsyncIterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event async for event in stream]


def _request(
    *,
    instructions: str,
    input_items: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> CodexResponsesRequest:
    return CodexResponsesRequest.model_validate(
        {
            "model": "traceusb-live-gateway-probe",
            "instructions": instructions,
            "input": input_items,
            "tools": tools,
            "tool_choice": "auto",
            "parallel_tool_calls": False,
            "reasoning": {"summary": "auto"},
            "store": False,
            "stream": True,
            "stream_options": None,
            "include": ["reasoning.encrypted_content"],
            "service_tier": None,
            "prompt_cache_key": None,
            "text": None,
            "client_metadata": None,
        }
    )


def _user_message(text: str) -> dict[str, Any]:
    return {
        "type": "message",
        "role": "user",
        "content": [{"type": "input_text", "text": text}],
    }


def _tool_schema() -> dict[str, Any]:
    return {
        "type": "function",
        "name": TOOL_NAME,
        "description": "Read synthetic bounded case status for a protocol probe.",
        "parameters": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "strict": True,
    }


def _require_success(events: list[dict[str, Any]], stage: str) -> None:
    for event in events:
        if event.get("type") != "response.failed":
            continue
        response = event.get("response")
        error = response.get("error") if type(response) is dict else None
        safe_code = error.get("code") if type(error) is dict else None
        suffix = safe_code if type(safe_code) is str and safe_code else "gateway_failed"
        raise LiveProbeError(f"{stage}_{suffix}")
    if not events or events[0].get("type") != "response.created":
        raise LiveProbeError(f"{stage}_missing_created")
    if events[-1].get("type") != "response.completed":
        raise LiveProbeError(f"{stage}_missing_completed")


def _message_text(events: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for event in events:
        if event.get("type") != "response.output_item.done":
            continue
        item = event.get("item")
        if type(item) is not dict or item.get("type") != "message":
            continue
        for block in item.get("content", []):
            if type(block) is dict and type(block.get("text")) is str:
                parts.append(block["text"])
    return "".join(parts)


def _single_tool_call(events: list[dict[str, Any]]) -> dict[str, Any]:
    calls = [
        event["item"]
        for event in events
        if event.get("type") == "response.output_item.done"
        and type(event.get("item")) is dict
        and event["item"].get("type") == "function_call"
    ]
    if len(calls) != 1 or calls[0].get("name") != TOOL_NAME:
        raise LiveProbeError("tool_call_shape_invalid")
    call = calls[0]
    try:
        arguments = json.loads(call.get("arguments", ""))
    except (TypeError, json.JSONDecodeError):
        raise LiveProbeError("tool_arguments_invalid") from None
    if type(arguments) is not dict:
        raise LiveProbeError("tool_arguments_invalid")
    call_id = call.get("call_id")
    if type(call_id) is not str or not call_id:
        raise LiveProbeError("tool_call_id_invalid")
    return call


def _event_summary(events: list[dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(
        event.get("type") for event in events if type(event.get("type")) is str
    )
    completed = events[-1].get("response", {}) if events else {}
    return {
        "event_count": len(events),
        "event_type_counts": dict(sorted(counts.items())),
        "end_turn": completed.get("end_turn") if type(completed) is dict else None,
    }


def _provider_event_shape(event: dict[str, Any]) -> dict[str, Any]:
    shape: dict[str, Any] = {
        "type": event.get("type"),
        "keys": sorted(event),
    }
    content = event.get("content_block")
    if type(content) is dict:
        shape["content_block_type"] = content.get("type")
        shape["content_block_keys"] = sorted(content)
    delta = event.get("delta")
    if type(delta) is dict:
        shape["delta_type"] = delta.get("type")
        shape["delta_keys"] = sorted(delta)
        if "stop_reason" in delta:
            shape["stop_reason"] = delta.get("stop_reason")
    return shape


async def _diagnose_provider_shape(
    transport: MiniMaxAnthropicTransport,
    request: CodexResponsesRequest,
) -> dict[str, Any]:
    try:
        translation = translate_responses_request(
            request,
            minimax_model=MINIMAX_MODEL,
            max_tokens=512,
        )
        events = await _collect(transport.stream(translation.payload))
    except Exception as exc:
        return {"diagnostic_error_type": type(exc).__name__}
    return {
        "provider_event_count": len(events),
        "provider_event_shapes": [_provider_event_shape(event) for event in events],
    }


async def _probe_live_cancellation(gateway: CodexMiniMaxGateway) -> bool:
    request = _request(
        instructions=(
            "This is a synthetic cancellation probe with no customer data. "
            "Produce a long plain-text explanation of generic incident response "
            "principles so the client can cancel the live stream."
        ),
        input_items=[_user_message("Begin the long synthetic response now.")],
        tools=[],
    )
    first_event = asyncio.Event()

    async def consume() -> None:
        async for _event in gateway.stream_events(request):
            first_event.set()

    task = asyncio.create_task(consume(), name="traceusb-live-minimax-cancel")
    try:
        await asyncio.wait_for(first_event.wait(), timeout=30.0)
        if task.done():
            raise LiveProbeError("cancel_stream_completed_before_cancel")
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            return True
        raise LiveProbeError("cancel_did_not_propagate")
    finally:
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


async def run_live_probe(runtime: RuntimePaths) -> dict[str, Any]:
    api_key = get_minimax_api_key(config_dir=runtime.config_dir)
    if api_key is None:
        raise LiveProbeError("minimax_not_configured")
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    transport = MiniMaxAnthropicTransport(api_key, timeout_seconds=90.0)
    gateway = CodexMiniMaxGateway(
        transport.stream,
        minimax_model=MINIMAX_MODEL,
        max_tokens=512,
        response_id_factory=lambda: f"resp_live_{uuid4().hex}",
        secret_values=secrets,
    )

    text_request = _request(
        instructions=(
            "This is a synthetic protocol conformance probe with no customer "
            f"data. Reply with exactly {TEXT_MARKER}."
        ),
        input_items=[_user_message("Return the required marker now.")],
        tools=[],
    )
    text_events = await _collect(gateway.stream_events(text_request))
    try:
        _require_success(text_events, "text")
    except LiveProbeError as exc:
        if exc.code == "text_invalid_provider_stream":
            raise LiveProbeError(
                exc.code,
                diagnostics=await _diagnose_provider_shape(transport, text_request),
            ) from None
        raise
    if TEXT_MARKER not in _message_text(text_events):
        raise LiveProbeError("text_marker_missing")

    tool_request = _request(
        instructions=(
            "This is a synthetic protocol conformance probe. Call the supplied "
            "case_status_read tool exactly once with an empty object. Do not answer "
            "with narrative before the ToolCall."
        ),
        input_items=[_user_message("Read the synthetic case status now.")],
        tools=[_tool_schema()],
    )
    tool_events = await _collect(gateway.stream_events(tool_request))
    _require_success(tool_events, "tool")
    tool_call = _single_tool_call(tool_events)
    if tool_events[-1]["response"].get("end_turn") is not False:
        raise LiveProbeError("tool_turn_ended_early")

    continuation_request = _request(
        instructions=(
            "This is a synthetic protocol conformance probe. The Tool result is "
            f"authoritative. Reply with exactly {CONTINUATION_MARKER}; do not call "
            "another tool."
        ),
        input_items=[
            _user_message("Read the synthetic case status now."),
            {
                "type": "function_call",
                "name": TOOL_NAME,
                "arguments": tool_call["arguments"],
                "call_id": tool_call["call_id"],
            },
            {
                "type": "function_call_output",
                "call_id": tool_call["call_id"],
                "output": json.dumps(
                    {"status": "active", "synthetic": True},
                    separators=(",", ":"),
                ),
            },
        ],
        tools=[_tool_schema()],
    )
    continuation_events = await _collect(gateway.stream_events(continuation_request))
    _require_success(continuation_events, "continuation")
    if CONTINUATION_MARKER not in _message_text(continuation_events):
        raise LiveProbeError("continuation_marker_missing")
    if any(
        type(event.get("item")) is dict
        and event["item"].get("type") == "function_call"
        for event in continuation_events
    ):
        raise LiveProbeError("continuation_repeated_tool")

    cancellation_propagated = await _probe_live_cancellation(gateway)

    result = {
        "schema_version": "traceusb.live_minimax_gateway_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "model": MINIMAX_MODEL,
        "synthetic_input_only": True,
        "raw_provider_content_persisted": False,
        "text_marker_observed": True,
        "tool_call_observed": True,
        "tool_name": TOOL_NAME,
        "tool_arguments_json_object": True,
        "tool_result_continuation_observed": True,
        "live_cancellation_propagated": cancellation_propagated,
        "secret_scan_passed": True,
        "stages": {
            "text": _event_summary(text_events),
            "tool": _event_summary(tool_events),
            "continuation": _event_summary(continuation_events),
        },
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise LiveProbeError("secret_scan_failed")
    return result


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp_path, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--traceusb-home", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    output = args.output or (
        runtime.logs_dir / "architecture_spikes" / "live-minimax-gateway.json"
    )
    try:
        result = asyncio.run(run_live_probe(runtime))
    except LiveProbeError as exc:
        failure = {
            "schema_version": "traceusb.live_minimax_gateway_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "raw_provider_content_persisted": False,
            "failure_code": exc.code,
        }
        if exc.diagnostics:
            failure["diagnostics"] = exc.diagnostics
        _atomic_write_json(output, failure)
        print(f"live_minimax_gateway_status=failed")
        print(f"live_minimax_gateway_failure_code={exc.code}")
        print(f"live_minimax_gateway_output={output.resolve()}")
        return 1
    _atomic_write_json(output, result)
    print("live_minimax_gateway_status=pass")
    print(f"live_minimax_gateway_output={output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
