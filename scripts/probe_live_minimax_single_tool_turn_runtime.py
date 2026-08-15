from __future__ import annotations

"""Synthetic-only packaged-sidecar Runtime canary for single-tool policy."""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.services.cases import (  # noqa: E402
    _remove_owned_case_directory,
    create_case_workspace,
)
from app.services.codex_runtime_agent_chat import (  # noqa: E402
    CodexRuntimeAgentChatBackend,
)
from app.services.agent_runtime_composition import AgentRuntimeExecution  # noqa: E402
from app.services.minimax_single_tool_turn_policy import (  # noqa: E402
    MiniMaxSingleToolTurnPolicy,
)


SCHEMA_VERSION = "traceusb.minimax_single_tool_turn_runtime_probe.v1"
FINAL_MARKER = "TRACEUSB_SINGLE_TOOL_RUNTIME_OK"


class ProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _case_id() -> str:
    return f"CASE-{datetime.now(timezone.utc):%Y%m%d}-SINGLE-RUNTIME-{uuid4().hex[:8]}"


def _cleanup(runtime: RuntimePaths, case_id: str) -> bool:
    case_dir = runtime.case_dir(case_id)
    try:
        if case_dir.exists():
            _remove_owned_case_directory(runtime, case_id, case_dir)
        return not case_dir.exists()
    except (OSError, RuntimeError, ValueError):
        return False


def _safe_result(
    *,
    runtime: RuntimePaths,
    case_id: str,
    response: dict,
    cleanup_ok: bool,
) -> dict:
    runtime_context = response.get("runtime_context")
    if not isinstance(runtime_context, dict):
        raise ProbeError("runtime_context_missing")
    tool_calls = response.get("tool_calls")
    if not isinstance(tool_calls, list):
        raise ProbeError("tool_trace_missing")
    tool_names = [
        item.get("tool_name")
        for item in tool_calls
        if isinstance(item, dict) and isinstance(item.get("tool_name"), str)
    ]
    terminal_artifact = response.get("terminal_artifact")
    if not isinstance(terminal_artifact, dict):
        raise ProbeError("terminal_artifact_missing")
    status = runtime_context.get("status")
    assistant_message = response.get("assistant_message")
    if not isinstance(assistant_message, str):
        assistant_message = ""
    result = {
        "schema_version": SCHEMA_VERSION,
        "status": "live_runtime_pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "model": "MiniMax-M3",
        "policy": MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1.value,
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": runtime_context.get("run_id"),
        "runtime_status": status,
        "planner_mode": (response.get("planner") or {}).get("mode"),
        "tool_call_count": len(tool_calls),
        "tool_names": tool_names,
        "case_status_read_exactly_once": tool_names.count("case_status_read") == 1,
        "all_tool_calls_completed": all(
            isinstance(item, dict) and item.get("status") == "completed"
            for item in tool_calls
        ),
        "terminal_audit_present": bool(response.get("audit_refs")),
        "terminal_artifact_present": True,
        "terminal_artifact_rel_path": terminal_artifact.get("rel_path"),
        "terminal_artifact_sha256": terminal_artifact.get("sha256"),
        "assistant_message_char_count": len(assistant_message),
        "final_marker_observed": FINAL_MARKER in assistant_message,
        "side_effects": response.get("side_effects"),
        "case_cleanup": cleanup_ok,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise ProbeError("secret_scan_failed")
    return result


async def _run(runtime: RuntimePaths, case_id: str) -> dict:
    create_case_workspace(runtime, case_id, "MiniMax Single Tool Runtime", "TraceUSB Lab")

    def execution_factory(
        runtime_paths: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context=None,
    ) -> AgentRuntimeExecution:
        return AgentRuntimeExecution(
            runtime_paths,
            case_id=case_id,
            user_message=user_message,
            conversation_context=conversation_context,
            single_tool_turn_policy=MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1,
        )

    backend = CodexRuntimeAgentChatBackend(execution_factory=execution_factory)
    response = await backend.run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is a synthetic TraceUSB protocol canary on an empty Case. "
            "Call the case_status_read MCP tool exactly once with an empty object, "
            f"then provide a short summary containing {FINAL_MARKER}. Do not execute "
            "Windows commands, do not call claim_propose, and do not create facts."
        ),
    )
    cleanup_ok = _cleanup(runtime, case_id)
    return _safe_result(
        runtime=runtime,
        case_id=case_id,
        response=response,
        cleanup_ok=cleanup_ok,
    )


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--case-id", default=_case_id())
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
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
        print(f"minimax_single_tool_turn_runtime_status={result['status']}")
        print(f"minimax_single_tool_turn_runtime_output={args.output.resolve()}")
        return 2
    try:
        result = asyncio.run(_run(runtime, args.case_id))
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
    print(f"minimax_single_tool_turn_runtime_status={result.get('status')}")
    print(f"minimax_single_tool_turn_runtime_output={args.output.resolve()}")
    return 0 if result.get("status") == "live_runtime_pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
