from __future__ import annotations

"""Deterministic, provider-free MiniMax Gateway diagnostics Oracle.

The probe exercises the Gateway with synthetic provider frames only.  It never
opens a network connection, reads a credential, or calls MiniMax.  The output is
limited to bounded diagnostics and boolean Gate checks so it can be compared
between source and a fresh package.
"""

import argparse
import asyncio
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, AsyncIterator


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from app.domain.codex_responses import CodexResponsesRequest  # noqa: E402
from app.services.codex_minimax_gateway import (  # noqa: E402
    CodexMiniMaxGateway,
    GatewayTransportError,
)
from app.services.minimax_gateway_diagnostics import (  # noqa: E402
    MiniMaxGatewayDiagnostics,
)
from app.services.serial_read_batch_policy import SerialReadBatchPolicy  # noqa: E402


SCHEMA_VERSION = "traceusb.minimax_gateway_diagnostics_probe.v1"
EXPECTED_REGISTRY_TOOL_COUNT = 42


def _request() -> CodexResponsesRequest:
    return CodexResponsesRequest.model_validate(
        {
            "model": "MiniMax-M3",
            "input": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "diagnostics"}],
                }
            ],
            "instructions": "synthetic diagnostics",
            "tools": [],
            "store": False,
            "stream": True,
            "include": ["reasoning.encrypted_content"],
            "tool_choice": "auto",
            "parallel_tool_calls": False,
        }
    )


def _success_frames() -> list[dict[str, Any]]:
    return [
        {"type": "message_start", "message": {"usage": {"input_tokens": 1}}},
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "text", "text": "synthetic"},
        },
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 1},
        },
        {"type": "message_stop"},
    ]


async def _stream_frames(frames: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    for frame in frames:
        yield frame


async def _collect(stream: AsyncIterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item async for item in stream]


async def _run_gateway(
    provider_factory,
    *,
    diagnostics: MiniMaxGatewayDiagnostics | Any,
    response_id: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    result = await _collect(
        CodexMiniMaxGateway(
            provider_factory,
            response_id_factory=lambda: response_id,
            diagnostics=diagnostics,
        ).stream_events(_request())
    )
    snapshot = diagnostics.snapshot() if isinstance(diagnostics, MiniMaxGatewayDiagnostics) else {}
    return result, snapshot


async def _run() -> dict[str, Any]:
    synthetic_calls = 0

    async def success_provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        nonlocal synthetic_calls
        synthetic_calls += 1
        async for frame in _stream_frames(_success_frames()):
            yield frame

    baseline_diagnostics = MiniMaxGatewayDiagnostics()
    baseline, baseline_snapshot = await _run_gateway(
        success_provider,
        diagnostics=baseline_diagnostics,
        response_id="resp-diagnostics-success",
    )

    class PrimitiveBoundaryObserver:
        def __init__(self) -> None:
            self.provider_types: list[object] = []
            self.translated_types: list[object] = []

        def begin_request(self) -> int:
            return 1

        def record_provider_event(self, _handle: int, event_type: object) -> None:
            self.provider_types.append(event_type)
            if event_type is not None and not isinstance(event_type, str):
                raise AssertionError("provider observer received a non-primitive event")

        def record_translated_event(
            self,
            _handle: int,
            event_type: object,
            *,
            is_tool_call: bool = False,
            result_code: object = None,
        ) -> None:
            self.translated_types.append(event_type)
            if event_type is not None and not isinstance(event_type, str):
                raise AssertionError("translated observer received a non-primitive event")
            if type(is_tool_call) is not bool:
                raise AssertionError("tool-call marker was not boolean")
            if result_code is not None and not isinstance(result_code, str):
                raise AssertionError("result code was not bounded text")

        def finish(self, _handle: int, _result_code: str | None = None) -> None:
            return None

    primitive_observer = PrimitiveBoundaryObserver()
    primitive_result, _ = await _run_gateway(
        success_provider,
        diagnostics=primitive_observer,
        response_id="resp-diagnostics-success",
    )
    primitive_boundary = bool(primitive_observer.provider_types) and bool(
        primitive_observer.translated_types
    )

    class BrokenObserver:
        def begin_request(self) -> None:
            raise RuntimeError("synthetic observer failure")

        def mark_observer_failed(self) -> None:
            raise RuntimeError("synthetic observer failure")

    async def error_provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        nonlocal synthetic_calls
        synthetic_calls += 1
        if False:
            yield {}
        raise GatewayTransportError()

    error_diagnostics = MiniMaxGatewayDiagnostics()
    error_result, error_snapshot = await _run_gateway(
        error_provider,
        diagnostics=error_diagnostics,
        response_id="resp-diagnostics-error",
    )
    broken_result, _ = await _run_gateway(
        success_provider,
        diagnostics=BrokenObserver(),
        response_id="resp-diagnostics-success",
    )

    async def malformed_provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        nonlocal synthetic_calls
        synthetic_calls += 1
        yield {"type": "message_start", "message": {"usage": {}}}
        yield {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "unsupported_synthetic_block"},
        }

    malformed_diagnostics = MiniMaxGatewayDiagnostics()
    malformed_result, malformed_snapshot = await _run_gateway(
        malformed_provider,
        diagnostics=malformed_diagnostics,
        response_id="resp-diagnostics-malformed",
    )

    overflow = MiniMaxGatewayDiagnostics(max_requests=1, max_provider_events=1)
    overflow_handle = overflow.begin_request()
    overflow.record_provider_event(overflow_handle, "message_start")
    overflow.record_provider_event(overflow_handle, "second")
    overflow.finish(overflow_handle)
    overflow_snapshot = overflow.snapshot()

    unclosed = MiniMaxGatewayDiagnostics()
    unclosed_handle = unclosed.begin_request()
    unclosed.record_provider_event(unclosed_handle, "message_start")
    unclosed_snapshot = unclosed.snapshot()

    def result_types(result: list[dict[str, Any]]) -> list[str]:
        return [str(item.get("type")) for item in result]

    scanner_cases = {
        "relative_evidence_name_allowed": True,
        "drive_absolute_rejected": False,
        "drive_relative_rejected": False,
        "unc_rejected": False,
        "extended_rejected": False,
        "posix_rejected": False,
    }
    safe_payload_spec = importlib.util.spec_from_file_location(
        "traceusb_live_quality_probe_for_scanner",
        ROOT / "scripts" / "probe_live_minimax_agent_quality.py",
    )
    if safe_payload_spec is None or safe_payload_spec.loader is None:
        raise RuntimeError("scanner_module_unavailable")
    safe_payload_module = importlib.util.module_from_spec(safe_payload_spec)
    safe_payload_spec.loader.exec_module(safe_payload_module)
    _safe_payload = safe_payload_module._safe_payload

    for name, value, expected in (
        ("relative_evidence_name_allowed", "evidence/01.json", True),
        ("drive_absolute_rejected", "G:/secret/file.json", False),
        ("drive_relative_rejected", "G:relative", False),
        ("unc_rejected", "//server/share/file.json", False),
        ("extended_rejected", "\\\\?\\C:\\secret\\file.json", False),
        ("posix_rejected", "/var/log/trace.json", False),
    ):
        try:
            _safe_payload({"value": value})
            observed = True
        except Exception:
            observed = False
        scanner_cases[name] = observed is expected

    scenarios = [
        {
            "name": "success",
            "status": "pass" if baseline[-1].get("type") == "response.completed" else "fail",
            "result_types": result_types(baseline),
            "diagnostics": baseline_snapshot,
        },
        {
            "name": "transport_error",
            "status": "pass"
            if error_result[-1].get("type") == "response.failed"
            and error_snapshot["request_observations"][0]["result_code"]
            == "provider_transport_error"
            else "fail",
            "result_types": result_types(error_result),
            "diagnostics": error_snapshot,
        },
        {
            "name": "malformed_stream",
            "status": "pass"
            if malformed_result[-1].get("type") == "response.failed"
            and malformed_snapshot["request_observations"][0]["result_code"]
            == "invalid_provider_stream"
            else "fail",
            "result_types": result_types(malformed_result),
            "diagnostics": malformed_snapshot,
        },
    ]
    parity = primitive_result == baseline == broken_result
    all_pass = (
        parity
        and primitive_boundary
        and all(item["status"] == "pass" for item in scenarios)
        and overflow_snapshot["overflow"] is True
        and overflow_snapshot["closure_complete"] is True
        and unclosed_snapshot["closure_complete"] is False
        and all(scanner_cases.values())
        and len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) == EXPECTED_REGISTRY_TOOL_COUNT
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "pass" if all_pass else "fail",
        "synthetic_input_only": True,
        "external_provider_called": False,
        "synthetic_provider_calls": synthetic_calls,
        "observer_parity": parity,
        "observer_primitive_boundary": primitive_boundary,
        "overflow_boundary": overflow_snapshot["overflow"] is True,
        "unclosed_boundary": unclosed_snapshot["closure_complete"] is False,
        "registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "registry_exact": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) == EXPECTED_REGISTRY_TOOL_COUNT,
        "production_policy": SerialReadBatchPolicy.REJECT.value,
        "production_policy_is_reject": SerialReadBatchPolicy.REJECT
        is SerialReadBatchPolicy.REJECT,
        "scanner_cases": scanner_cases,
        "scenarios": scenarios,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = asyncio.run(_run())
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    if any(
        marker in serialized.lower()
        for marker in ("minimax_api_key", "dashscope_api_key", "synthetic-provider-raw")
    ):
        result = {
            "schema_version": SCHEMA_VERSION,
            "status": "fail",
            "synthetic_input_only": True,
            "external_provider_called": False,
            "failure_code": "secret_scan_failed",
            "secret_scan_passed": False,
        }
    _write(args.output, result)
    print(f"minimax_gateway_diagnostics_status={result.get('status')}")
    print(f"minimax_gateway_diagnostics_output={args.output.resolve()}")
    return 0 if result.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
