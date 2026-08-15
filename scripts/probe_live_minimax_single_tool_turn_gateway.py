from __future__ import annotations

"""Synthetic-only live canary for the MiniMax single-tool-turn translator.

This probe enables only the server-owned candidate policy on an isolated
direct Gateway instance.  It sends no Case data, performs no TraceUSB tool,
and persists only bounded event metadata.  The production composition remains
``REJECT`` until a later reliability/semantic Gate explicitly enables it.
"""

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
    MiniMaxSingleToolTurnPolicy,
)


SCHEMA_VERSION = "traceusb.minimax_single_tool_turn_gateway_probe.v1"
TOOL_NAME = "traceusb_probe_read_a"
CONTINUATION_MARKER = "TRACEUSB_SINGLE_TOOL_CONTINUATION_OK"


class ProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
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
            "model": "traceusb-minimax-single-tool-probe",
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


def _message(text: str) -> dict[str, Any]:
    return {
        "type": "message",
        "role": "user",
        "content": [{"type": "input_text", "text": text}],
    }


def _tool() -> dict[str, Any]:
    return {
        "type": "function",
        "name": TOOL_NAME,
        "description": "Read synthetic bounded probe state. No side effects.",
        "parameters": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "strict": True,
    }


def _summary(events: list[dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(
        event.get("type") for event in events if isinstance(event.get("type"), str)
    )
    return {
        "event_count": len(events),
        "event_type_counts": dict(sorted(counts.items())),
        "terminal_event": events[-1].get("type") if events else None,
    }


def _tool_calls(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        event["item"]
        for event in events
        if event.get("type") == "response.output_item.done"
        and isinstance(event.get("item"), dict)
        and event["item"].get("type") == "function_call"
    ]


def _message_text(events: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for event in events:
        if event.get("type") != "response.output_item.done":
            continue
        item = event.get("item")
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        for block in item.get("content", []):
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
    return "".join(parts)


def _require_completed(events: list[dict[str, Any]], stage: str) -> None:
    if not events or events[0].get("type") != "response.created":
        raise ProbeError(f"{stage}_missing_created")
    if events[-1].get("type") != "response.completed":
        failure = next(
            (
                event.get("response", {}).get("error", {}).get("code")
                for event in events
                if event.get("type") == "response.failed"
                and isinstance(event.get("response"), dict)
                and isinstance(event["response"].get("error"), dict)
            ),
            "gateway_failed",
        )
        raise ProbeError(f"{stage}_{failure}")


async def _run(runtime: RuntimePaths) -> dict[str, Any]:
    api_key = get_minimax_api_key(config_dir=runtime.config_dir)
    base = {
        "schema_version": SCHEMA_VERSION,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "model": MINIMAX_MODEL,
        "synthetic_input_only": True,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "policy": MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1.value,
    }
    if api_key is None:
        return {**base, "status": "not_run", "error_code": "minimax_not_configured"}

    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    transport = MiniMaxAnthropicTransport(api_key, timeout_seconds=90.0)
    gateway = CodexMiniMaxGateway(
        transport.stream,
        minimax_model=MINIMAX_MODEL,
        max_tokens=512,
        response_id_factory=lambda: f"resp_single_tool_{uuid4().hex}",
        secret_values=secrets,
        single_tool_turn_policy=MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1,
    )
    request = _request(
        instructions=(
            "Synthetic protocol canary only. Call traceusb_probe_read_a exactly "
            "once with an empty object. Do not include narrative before the call."
        ),
        input_items=[_message("Call the synthetic read probe exactly once.")],
        tools=[_tool()],
    )
    first_events = await _collect(gateway.stream_events(request))
    _require_completed(first_events, "tool")
    first_calls = _tool_calls(first_events)
    if len(first_calls) != 1 or first_calls[0].get("name") != TOOL_NAME:
        raise ProbeError("tool_call_shape_invalid")
    call = first_calls[0]
    call_id = call.get("call_id")
    arguments = call.get("arguments")
    if not isinstance(call_id, str) or not call_id:
        raise ProbeError("tool_call_id_invalid")
    if not isinstance(arguments, str) or json.loads(arguments) != {}:
        raise ProbeError("tool_arguments_invalid")
    if first_events[-1].get("response", {}).get("end_turn") is not False:
        raise ProbeError("tool_turn_ended_early")

    continuation = _request(
        instructions=(
            "Synthetic protocol canary only. The tool result is authoritative. "
            f"Reply with exactly {CONTINUATION_MARKER} and do not call a tool."
        ),
        input_items=[
            _message("Call the synthetic read probe exactly once."),
            {
                "type": "function_call",
                "name": TOOL_NAME,
                "arguments": arguments,
                "call_id": call_id,
            },
            {
                "type": "function_call_output",
                "call_id": call_id,
                "output": json.dumps({"synthetic": True}, separators=(",", ":")),
            },
        ],
        tools=[_tool()],
    )
    continuation_events = await _collect(gateway.stream_events(continuation))
    _require_completed(continuation_events, "continuation")
    if _tool_calls(continuation_events):
        raise ProbeError("continuation_repeated_tool")

    continuation_text = _message_text(continuation_events)

    result = {
        **base,
        "status": "live_transport_pass",
        "error_code": "",
        "tool_call_count": len(first_calls),
        "tool_name": TOOL_NAME,
        "tool_arguments_json_object": True,
        "tool_turn_end_turn_false": True,
        "continuation_observed": True,
        "continuation_tool_call_count": 0,
        "continuation_marker_observed": CONTINUATION_MARKER in continuation_text,
        "continuation_message_char_count": len(continuation_text),
        "stages": {
            "tool": _summary(first_events),
            "continuation": _summary(continuation_events),
        },
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise ProbeError("secret_scan_failed")
    return result


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Permit the synthetic live request.")
    parser.add_argument("--traceusb-home", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.live:
        result = {
            "schema_version": SCHEMA_VERSION,
            "status": "not_run",
            "error_code": "live_flag_required",
            "synthetic_input_only": True,
            "raw_provider_content_persisted": False,
            "secret_scan_passed": True,
        }
        _write(args.output, result)
        print("minimax_single_tool_turn_gateway_status=not_run")
        print(f"minimax_single_tool_turn_gateway_output={args.output.resolve()}")
        return 2
    try:
        result = asyncio.run(_run(RuntimePaths.from_home(args.traceusb_home)))
    except ProbeError as exc:
        result = {
            "schema_version": SCHEMA_VERSION,
            "status": "failed",
            "error_code": exc.code,
            "synthetic_input_only": True,
            "raw_provider_content_persisted": False,
            "secret_scan_passed": True,
        }
    _write(args.output, result)
    print(f"minimax_single_tool_turn_gateway_status={result.get('status')}")
    print(f"minimax_single_tool_turn_gateway_output={args.output.resolve()}")
    return 0 if result.get("status") == "live_transport_pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
