from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.services.agent_runtime_config import (  # noqa: E402
    resolve_agent_runtime_component,
)
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_agent_chat import (  # noqa: E402
    CodexRuntimeAgentChatBackend,
)


FINAL_MARKER = "TRACEUSB_LIVE_RUNTIME_OK"


class LiveRuntimeProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-LIVE-RUNTIME-{uuid4().hex[:8]}"


async def run_live_runtime_probe(
    runtime: RuntimePaths,
    *,
    case_id: str,
) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    create_case_workspace(
        runtime,
        case_id,
        "Live Runtime Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    response = await CodexRuntimeAgentChatBackend().run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is a synthetic protocol probe on an empty Case. Use the "
            "case_status_read MCP tool exactly once, then summarize with marker "
            f"{FINAL_MARKER}. Do not execute Windows commands. Do not call "
            "claim_propose. Do not create confirmed facts."
        ),
    )

    runtime_context = response.get("runtime_context")
    terminal_artifact = response.get("terminal_artifact")
    tool_calls = response.get("tool_calls")
    if response.get("schema_version") != "traceusb.agent_chat.v1":
        raise LiveRuntimeProbeError("agent_chat_schema_invalid")
    planner = response.get("planner")
    if type(planner) is not dict or planner.get("mode") != "codex_runtime":
        raise LiveRuntimeProbeError("planner_mode_invalid")
    if type(runtime_context) is not dict or runtime_context.get("status") != "completed":
        raise LiveRuntimeProbeError("runtime_not_completed")
    if type(terminal_artifact) is not dict:
        raise LiveRuntimeProbeError("terminal_artifact_missing")
    if type(tool_calls) is not list:
        raise LiveRuntimeProbeError("tool_trace_missing")
    if any(
        type(item) is not dict or item.get("status") != "completed"
        for item in tool_calls
    ):
        raise LiveRuntimeProbeError("tool_terminal_status_invalid")
    tool_names = [
        item.get("tool_name")
        for item in tool_calls
        if type(item) is dict and type(item.get("tool_name")) is str
    ]
    if tool_names.count("case_status_read") != 1:
        raise LiveRuntimeProbeError("case_status_read_count_invalid")
    if "windows_command_execute" in tool_names:
        raise LiveRuntimeProbeError("unexpected_windows_command")
    if "claim_propose" in tool_names:
        raise LiveRuntimeProbeError("unexpected_claim_propose")
    if FINAL_MARKER not in str(response.get("assistant_message", "")):
        raise LiveRuntimeProbeError("final_marker_missing")
    if response.get("confirmed_fact") is not False or response.get("advisory") is not True:
        raise LiveRuntimeProbeError("advisory_boundary_invalid")
    audit_refs = response.get("audit_refs")
    if type(audit_refs) is not list or not audit_refs:
        raise LiveRuntimeProbeError("terminal_audit_missing")
    side_effects = response.get("side_effects")
    if (
        type(side_effects) is not dict
        or side_effects.get("calls_llm") is not True
        or side_effects.get("executes_commands") is not False
    ):
        raise LiveRuntimeProbeError("side_effects_invalid")

    result = {
        "schema_version": "traceusb.live_codex_runtime_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": runtime_context.get("run_id"),
        "runtime_thread_id_present": bool(runtime_context.get("thread_id")),
        "runtime_turn_id_present": bool(runtime_context.get("turn_id")),
        "runtime_status": runtime_context.get("status"),
        "agent_chat_schema_valid": True,
        "planner_mode": planner.get("mode"),
        "tool_names": tool_names,
        "tool_call_count": len(tool_calls),
        "tool_calls_completed": True,
        "case_status_read_exactly_once": True,
        "windows_command_executed": False,
        "claim_proposed": False,
        "terminal_audit_present": True,
        "final_marker_observed": True,
        "terminal_artifact_rel_path": terminal_artifact.get("rel_path"),
        "terminal_artifact_sha256": terminal_artifact.get("sha256"),
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise LiveRuntimeProbeError("secret_scan_failed")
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
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--case-id", default=_new_case_id())
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "logs" / "architecture_spikes" / "live-codex-runtime.json",
    )
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    try:
        result = asyncio.run(run_live_runtime_probe(runtime, case_id=args.case_id))
    except LiveRuntimeProbeError as exc:
        failure = {
            "schema_version": "traceusb.live_codex_runtime_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": exc.code,
        }
        _atomic_write_json(args.output, failure)
        print("live_codex_runtime_status=failed")
        print(f"live_codex_runtime_failure_code={exc.code}")
        print(f"live_codex_runtime_output={args.output.resolve()}")
        return 1
    except Exception as exc:
        failure = {
            "schema_version": "traceusb.live_codex_runtime_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": "runtime_probe_exception",
            "exception_type": type(exc).__name__,
        }
        _atomic_write_json(args.output, failure)
        print("live_codex_runtime_status=failed")
        print("live_codex_runtime_failure_code=runtime_probe_exception")
        print(f"live_codex_runtime_output={args.output.resolve()}")
        return 1
    _atomic_write_json(args.output, result)
    print("live_codex_runtime_status=pass")
    print(f"live_codex_runtime_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
