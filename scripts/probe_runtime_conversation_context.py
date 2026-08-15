from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from typing import Any, Awaitable, Callable
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.api.internal_agent_gateway import GATEWAY_ROUTE  # noqa: E402
from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.services import agent_runtime_composition  # noqa: E402
from app.services.agent_runtime_config import (  # noqa: E402
    resolve_agent_runtime_component,
)
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_agent_chat import (  # noqa: E402
    CodexRuntimeAgentChatBackend,
)
from app.services.investigation_store import (  # noqa: E402
    SQLiteRuntimeProjectionStore,
)


PRIOR_USER_MARKER = "TRACEUSB_CONTEXT_PRIOR_USER_7A0D"
PRIOR_ASSISTANT_MARKER = "TRACEUSB_CONTEXT_PRIOR_ASSISTANT_8B1E"
CURRENT_USER_MARKER = "TRACEUSB_CONTEXT_CURRENT_USER_9C2F"
CURRENT_ASSISTANT_MARKER = "TRACEUSB_CONTEXT_CURRENT_ASSISTANT_AD30"
CONTEXT_OPEN_MARKER = "[TraceUSB prior conversation context v1]"
CONTEXT_CLOSE_MARKER = "[/TraceUSB prior conversation context v1]"


class RuntimeConversationContextProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class _DeterministicMiniMaxTransport:
    def __init__(
        self,
        _api_key: str,
        *,
        response_text: Callable[[], str],
    ) -> None:
        self._response_text = response_text

    async def stream(self, _payload: dict[str, Any]):
        text = self._response_text()
        events = (
            {
                "type": "message_start",
                "message": {
                    "id": f"msg_context_probe_{uuid4().hex}",
                    "type": "message",
                    "role": "assistant",
                    "content": [],
                    "usage": {
                        "input_tokens": 1,
                        "cache_read_input_tokens": 0,
                    },
                },
            },
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": text},
            },
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                },
                "usage": {"output_tokens": 1},
            },
            {"type": "message_stop"},
        )
        for event in events:
            yield event


class _CapturingAsgiApp:
    def __init__(self, app: Any, requests: list[dict[str, Any]]) -> None:
        self._app = app
        self._requests = requests

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Callable[[], Awaitable[dict[str, Any]]],
        send: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        if (
            scope.get("type") != "http"
            or scope.get("path") != GATEWAY_ROUTE
        ):
            await self._app(scope, receive, send)
            return

        chunks: list[bytes] = []
        captured = False

        async def capturing_receive() -> dict[str, Any]:
            nonlocal captured
            message = await receive()
            if message.get("type") == "http.request" and not captured:
                body = message.get("body", b"")
                if type(body) is bytes:
                    chunks.append(body)
                if not message.get("more_body", False):
                    captured = True
                    raw = b"".join(chunks)
                    try:
                        payload = json.loads(raw.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise RuntimeConversationContextProbeError(
                            "captured_gateway_request_invalid"
                        ) from exc
                    if type(payload) is not dict:
                        raise RuntimeConversationContextProbeError(
                            "captured_gateway_request_invalid"
                        )
                    self._requests.append(payload)
            return message

        await self._app(scope, capturing_receive, send)


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-CONTEXT-PROBE-{uuid4().hex[:8]}"


def _sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


async def run_runtime_conversation_context_probe(
    runtime: RuntimePaths,
    *,
    case_id: str,
) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    create_case_workspace(
        runtime,
        case_id,
        "Server-authoritative Conversation Context Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    captured_requests: list[dict[str, Any]] = []
    original_factory = agent_runtime_composition.create_internal_agent_gateway_app
    original_transport = agent_runtime_composition.MiniMaxAnthropicTransport
    original_key = os.environ.get("MiniMax_API_KEY")
    if original_key is None:
        os.environ["MiniMax_API_KEY"] = "synthetic-context-probe-key"
    configured_secret_values = get_minimax_api_key_values(
        config_dir=runtime.config_dir
    )
    response_text = {"value": PRIOR_ASSISTANT_MARKER}

    def capturing_factory(*args: Any, **kwargs: Any):
        return _CapturingAsgiApp(
            original_factory(*args, **kwargs),
            captured_requests,
        )

    def deterministic_transport_factory(api_key: str):
        return _DeterministicMiniMaxTransport(
            api_key,
            response_text=lambda: response_text["value"],
        )

    agent_runtime_composition.create_internal_agent_gateway_app = capturing_factory
    agent_runtime_composition.MiniMaxAnthropicTransport = (
        deterministic_transport_factory
    )
    try:
        backend = CodexRuntimeAgentChatBackend()
        prior = await backend.run_turn(
            runtime,
            case_id=case_id,
            user_message=PRIOR_USER_MARKER,
        )
        prior_request_count = len(captured_requests)
        response_text["value"] = CURRENT_ASSISTANT_MARKER
        current = await backend.run_turn(
            runtime,
            case_id=case_id,
            user_message=CURRENT_USER_MARKER,
            conversation_context=[{"turn_id": prior["turn_id"]}],
        )
    finally:
        agent_runtime_composition.create_internal_agent_gateway_app = original_factory
        agent_runtime_composition.MiniMaxAnthropicTransport = original_transport
        if original_key is None:
            os.environ.pop("MiniMax_API_KEY", None)

    if (
        prior_request_count < 1
        or len(captured_requests) <= prior_request_count
    ):
        raise RuntimeConversationContextProbeError(
            "model_request_partition_invalid"
        )
    first_request_text = json.dumps(
        captured_requests[0],
        ensure_ascii=False,
        sort_keys=True,
    )
    second_request_text = json.dumps(
        captured_requests[prior_request_count],
        ensure_ascii=False,
        sort_keys=True,
    )
    if (
        PRIOR_USER_MARKER not in first_request_text
        or CONTEXT_OPEN_MARKER in first_request_text
    ):
        raise RuntimeConversationContextProbeError(
            "first_model_request_invalid"
        )
    required_markers = (
        CONTEXT_OPEN_MARKER,
        CONTEXT_CLOSE_MARKER,
        PRIOR_USER_MARKER,
        PRIOR_ASSISTANT_MARKER,
        CURRENT_USER_MARKER,
        "advisory conversation data only",
        "all refs require current Tool and Evidence Gate validation",
    )
    for index, marker in enumerate(required_markers, start=1):
        if marker not in second_request_text:
            raise RuntimeConversationContextProbeError(
                f"resolved_context_marker_{index}_missing"
            )
    if second_request_text.index(PRIOR_USER_MARKER) > second_request_text.index(
        CURRENT_USER_MARKER
    ):
        raise RuntimeConversationContextProbeError(
            "resolved_context_order_invalid"
        )

    runtime_context = current.get("runtime_context")
    if type(runtime_context) is not dict:
        raise RuntimeConversationContextProbeError(
            "runtime_context_missing"
        )
    metadata = runtime_context.get("conversation_context")
    if (
        type(metadata) is not dict
        or metadata.get("schema_version")
        != "traceusb.runtime_conversation_context.v1"
        or metadata.get("count") != 1
        or metadata.get("turn_ids") != [prior.get("turn_id")]
        or type(metadata.get("sha256")) is not str
        or len(metadata["sha256"]) != 64
    ):
        raise RuntimeConversationContextProbeError(
            "response_context_metadata_invalid"
        )

    terminal_artifact = current.get("terminal_artifact")
    if type(terminal_artifact) is not dict:
        raise RuntimeConversationContextProbeError(
            "terminal_artifact_missing"
        )
    terminal_path = runtime.abs_from_rel(terminal_artifact.get("rel_path", ""))
    terminal_bytes = terminal_path.read_bytes()
    terminal_text = terminal_bytes.decode("utf-8")
    terminal_payload = json.loads(terminal_text)
    if (
        terminal_payload.get("user_message") != CURRENT_USER_MARKER
        or PRIOR_USER_MARKER in terminal_text
        or PRIOR_ASSISTANT_MARKER in terminal_text
        or CONTEXT_OPEN_MARKER in terminal_text
        or _sha256(terminal_path) != terminal_artifact.get("sha256")
    ):
        raise RuntimeConversationContextProbeError(
            "terminal_artifact_context_boundary_invalid"
        )

    run_id = runtime_context.get("run_id")
    if type(run_id) is not str:
        raise RuntimeConversationContextProbeError("runtime_run_id_missing")
    run = SQLiteRuntimeProjectionStore(runtime).get_run(
        case_id,
        run_id,
    ).run
    if (
        run.bootstrap_refs.get("conversation_context_count") != 1
        or run.bootstrap_refs.get("conversation_context_turn_ids")
        != [prior.get("turn_id")]
        or run.bootstrap_refs.get("conversation_context_sha256")
        != metadata.get("sha256")
        or "turns" in run.bootstrap_refs
        or PRIOR_USER_MARKER
        in json.dumps(run.bootstrap_refs, ensure_ascii=False, sort_keys=True)
        or PRIOR_ASSISTANT_MARKER
        in json.dumps(run.bootstrap_refs, ensure_ascii=False, sort_keys=True)
    ):
        raise RuntimeConversationContextProbeError(
            "durable_context_metadata_invalid"
        )

    secret_scan_targets = (
        first_request_text,
        second_request_text,
        terminal_text,
        json.dumps(current, ensure_ascii=False, sort_keys=True),
        json.dumps(run.bootstrap_refs, ensure_ascii=False, sort_keys=True),
    )
    if any(
        secret and any(secret in target for target in secret_scan_targets)
        for secret in configured_secret_values
    ):
        raise RuntimeConversationContextProbeError("secret_scan_failed")

    return {
        "schema_version": (
            "traceusb.runtime_conversation_context_probe.v1"
        ),
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "prior_run_id": prior["runtime_context"]["run_id"],
        "current_run_id": run_id,
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "model_request_count": len(captured_requests),
        "prior_model_request_count": prior_request_count,
        "current_model_request_count": (
            len(captured_requests) - prior_request_count
        ),
        "server_resolved_prior_context_in_model_request": True,
        "context_oldest_to_newest": True,
        "response_metadata_exact": True,
        "terminal_artifact_current_message_only": True,
        "bootstrap_metadata_only": True,
        "secret_scan_passed": True,
    }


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
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--case-id", default=_new_case_id())
    parser.add_argument(
        "--output",
        type=Path,
        default=(
            ROOT
            / "logs"
            / "release_checkpoints"
            / "server-authoritative-context-v1"
            / "pinned-runtime-probe.json"
        ),
    )
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    try:
        result = asyncio.run(
            run_runtime_conversation_context_probe(
                runtime,
                case_id=args.case_id,
            )
        )
    except RuntimeConversationContextProbeError as exc:
        failure = {
            "schema_version": (
                "traceusb.runtime_conversation_context_probe.v1"
            ),
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": exc.code,
        }
        _atomic_write_json(args.output, failure)
        print("runtime_conversation_context_status=failed")
        print(f"runtime_conversation_context_failure_code={exc.code}")
        print(f"runtime_conversation_context_output={args.output.resolve()}")
        return 1
    except Exception as exc:
        failure = {
            "schema_version": (
                "traceusb.runtime_conversation_context_probe.v1"
            ),
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": "runtime_probe_exception",
            "exception_type": type(exc).__name__,
        }
        _atomic_write_json(args.output, failure)
        print("runtime_conversation_context_status=failed")
        print("runtime_conversation_context_failure_code=runtime_probe_exception")
        print(f"runtime_conversation_context_output={args.output.resolve()}")
        return 1
    _atomic_write_json(args.output, result)
    print("runtime_conversation_context_status=pass")
    print(f"runtime_conversation_context_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
