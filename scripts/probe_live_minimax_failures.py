from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import sys
from typing import Any, AsyncIterator
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import get_minimax_api_key, get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.services.codex_minimax_gateway import (  # noqa: E402
    GatewayTimeout,
    GatewayTransportError,
    MiniMaxAnthropicTransport,
)


class LiveFailureProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


async def _collect(stream: AsyncIterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event async for event in stream]


def _payload() -> dict[str, Any]:
    return {
        "model": "MiniMax-M3",
        "max_tokens": 8,
        "stream": True,
        "messages": [
            {
                "role": "user",
                "content": "Synthetic timeout probe. Reply with OK.",
            }
        ],
    }


def _reserve_then_close_loopback_port() -> int:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])
    finally:
        listener.close()


async def run_live_failure_probe(
    runtime: RuntimePaths,
    *,
    provider_timeout_seconds: float,
) -> dict[str, Any]:
    api_key = get_minimax_api_key(config_dir=runtime.config_dir)
    if api_key is None:
        raise LiveFailureProbeError("minimax_not_configured")
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    provider_transport = MiniMaxAnthropicTransport(
        api_key,
        timeout_seconds=provider_timeout_seconds,
    )
    try:
        await _collect(provider_transport.stream(_payload()))
    except GatewayTimeout as exc:
        if str(exc) != "MiniMax gateway timed out.":
            raise LiveFailureProbeError("provider_timeout_message_invalid") from None
    except GatewayTransportError:
        raise LiveFailureProbeError("provider_timeout_became_transport_error") from None
    else:
        raise LiveFailureProbeError("provider_timeout_not_observed")

    loopback_secret = f"synthetic-loopback-secret-{uuid4().hex}"
    closed_port = _reserve_then_close_loopback_port()
    network_transport = MiniMaxAnthropicTransport(
        loopback_secret,
        base_url=f"https://127.0.0.1:{closed_port}/anthropic",
        timeout_seconds=5.0,
    )
    try:
        await _collect(network_transport.stream(_payload()))
    except GatewayTransportError as exc:
        if str(exc) != "MiniMax gateway transport failed.":
            raise LiveFailureProbeError("network_failure_message_invalid") from None
    except GatewayTimeout:
        raise LiveFailureProbeError("network_failure_became_timeout") from None
    else:
        raise LiveFailureProbeError("network_failure_not_observed")

    result = {
        "schema_version": "traceusb.live_minimax_failure_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "provider_endpoint_timeout_observed": True,
        "provider_timeout_seconds": provider_timeout_seconds,
        "controlled_loopback_network_failure_observed": True,
        "controlled_network_failure_is_provider_response": False,
        "provider_429_observed": False,
        "provider_503_observed": False,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    blocked = ("MiniMax_API_KEY", loopback_secret, *secrets)
    if any(value and value in serialized for value in blocked):
        raise LiveFailureProbeError("secret_scan_failed")
    return result


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--traceusb-home", type=Path, default=ROOT)
    parser.add_argument("--provider-timeout-seconds", type=float, default=0.001)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "logs" / "architecture_spikes" / "live-minimax-failures.json",
    )
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    try:
        result = asyncio.run(
            run_live_failure_probe(
                runtime,
                provider_timeout_seconds=args.provider_timeout_seconds,
            )
        )
    except LiveFailureProbeError as exc:
        failure = {
            "schema_version": "traceusb.live_minimax_failure_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "failure_code": exc.code,
        }
        _atomic_write_json(args.output, failure)
        print("live_minimax_failure_status=failed")
        print(f"live_minimax_failure_code={exc.code}")
        print(f"live_minimax_failure_output={args.output.resolve()}")
        return 1
    _atomic_write_json(args.output, result)
    print("live_minimax_failure_status=pass")
    print(f"live_minimax_failure_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
