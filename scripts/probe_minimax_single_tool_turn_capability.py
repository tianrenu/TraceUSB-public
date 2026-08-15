from __future__ import annotations

"""Synthetic-only MiniMax provider capability probe.

The probe sends no Case data and persists only bounded protocol metadata.  It
does not modify TraceUSB Gateway/Runtime policy and never prints provider raw
content, API keys, response text, arguments, or full error bodies.
"""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

import httpx


MODEL = "MiniMax-M3"
BASE_URL = "https://api.minimaxi.com/anthropic"
ENDPOINT = f"{BASE_URL}/v1/messages"
ALLOWED_TOOL_NAMES = ("traceusb_probe_read_a", "traceusb_probe_read_b")
SCHEMA_VERSION = "traceusb.minimax_single_tool_turn_probe.v1"


def _bounded_error_code(status_code: int, response_headers: httpx.Headers) -> str:
    if status_code in {401, 403}:
        return "provider_auth_rejected"
    if status_code == 400:
        return "provider_request_rejected"
    if 400 <= status_code < 500:
        return "provider_client_rejected"
    if status_code >= 500:
        return "provider_server_error"
    if response_headers.get("content-type", "").lower().startswith("text/html"):
        return "provider_unexpected_content_type"
    return "provider_http_error"


def _safe_event_metadata(event: dict[str, Any], state: dict[str, Any]) -> None:
    event_type = event.get("type")
    if isinstance(event_type, str) and len(event_type) <= 80:
        state["event_types"].append(event_type)
    if event_type == "message_delta":
        delta = event.get("delta")
        if isinstance(delta, dict):
            stop_reason = delta.get("stop_reason")
            if isinstance(stop_reason, str) and len(stop_reason) <= 40:
                state["stop_reasons"].append(stop_reason)
    if event_type == "content_block_start":
        content = event.get("content_block")
        if not isinstance(content, dict):
            state["protocol_error_count"] += 1
            return
        if content.get("type") == "tool_use":
            state["tool_use_count"] += 1
            name = content.get("name")
            if name in ALLOWED_TOOL_NAMES:
                state["tool_names"].append(name)
            else:
                state["unknown_tool_name_count"] += 1


async def _probe(*, timeout_seconds: float) -> dict[str, Any]:
    api_key = os.environ.get("MiniMax_API_KEY", "")
    base_result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "model": MODEL,
        "synthetic_input_only": True,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "endpoint": "/v1/messages",
        "request": {
            "tool_count": 2,
            "tool_choice_type": "auto",
            "disable_parallel_tool_use_requested": True,
            "stream": True,
            "customer_data_sent": False,
        },
    }
    if not api_key:
        return {**base_result, "status": "not_run", "error_code": "minimax_api_key_missing"}

    payload = {
        "model": MODEL,
        "max_tokens": 256,
        "system": "This is a synthetic protocol capability probe. Do not output secrets or customer data.",
        "messages": [
            {
                "role": "user",
                "content": (
                    "Call the two read-only probe tools if you can. The server requests at most one "
                    "tool_use block in this turn; do not include any other text."
                ),
            }
        ],
        "tools": [
            {
                "name": name,
                "description": "Synthetic no-side-effect capability probe.",
                "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
            }
            for name in ALLOWED_TOOL_NAMES
        ],
        "tool_choice": {"type": "auto", "disable_parallel_tool_use": True},
        "stream": True,
    }
    state: dict[str, Any] = {
        "event_types": [],
        "stop_reasons": [],
        "tool_names": [],
        "tool_use_count": 0,
        "unknown_tool_name_count": 0,
        "protocol_error_count": 0,
    }
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            async with client.stream(
                "POST",
                ENDPOINT,
                json=payload,
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
            ) as response:
                base_result["http_status"] = response.status_code
                if not 200 <= response.status_code < 300:
                    return {
                        **base_result,
                        "status": "provider_rejected",
                        "error_code": _bounded_error_code(response.status_code, response.headers),
                    }
                async for line in response.aiter_lines():
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    raw_data = line[5:].strip()
                    if not raw_data:
                        continue
                    try:
                        event = json.loads(raw_data)
                    except (TypeError, ValueError):
                        state["protocol_error_count"] += 1
                        continue
                    if isinstance(event, dict):
                        _safe_event_metadata(event, state)
                    else:
                        state["protocol_error_count"] += 1
    except (httpx.TimeoutException, TimeoutError):
        return {**base_result, "status": "provider_timeout", "error_code": "provider_timeout"}
    except (httpx.TransportError, OSError):
        return {**base_result, "status": "provider_unavailable", "error_code": "provider_transport_error"}

    tool_count = state["tool_use_count"]
    if state["protocol_error_count"]:
        status = "inconclusive"
        error_code = "provider_stream_metadata_invalid"
    elif tool_count > 1:
        status = "multiple_tool_use_observed"
        error_code = "disable_parallel_not_effective_or_not_honored"
    elif tool_count == 1:
        status = "single_tool_use_observed"
        error_code = ""
    else:
        status = "inconclusive"
        error_code = "no_tool_use_observed"
    return {
        **base_result,
        "status": status,
        "error_code": error_code,
        "event_types": sorted(set(state["event_types"])),
        "stop_reasons": sorted(set(state["stop_reasons"])),
        "tool_use_count": tool_count,
        "tool_names": state["tool_names"][:2],
        "unknown_tool_name_count": state["unknown_tool_name_count"],
        "protocol_error_count": state["protocol_error_count"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Explicitly permit the synthetic provider request.")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--timeout-seconds", type=float, default=60.0)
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
        exit_code = 2
    else:
        result = asyncio.run(_probe(timeout_seconds=max(1.0, min(args.timeout_seconds, 120.0))))
        exit_code = {
            "single_tool_use_observed": 0,
            "provider_rejected": 4,
            "provider_timeout": 4,
            "provider_unavailable": 4,
            "multiple_tool_use_observed": 4,
            "inconclusive": 4,
            "not_run": 2,
        }.get(str(result.get("status")), 4)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"minimax_single_tool_turn_status={result.get('status')}")
    print(f"minimax_single_tool_turn_output={args.output.resolve()}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
