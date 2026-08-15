from __future__ import annotations

"""One-shot, synthetic-only MiniMax-M3 serial-read compatibility canary.

The canary is intentionally separate from the product default decision.  It
uses the real Agent Runtime, Gateway, MCP bridge and durable Store, but creates
only an empty synthetic Case.  The output contains bounded authority metadata;
provider raw content, arguments and secrets are never persisted.
"""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runs import AgentRunApplicationService  # noqa: E402
from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from app.core.config import MINIMAX_MODEL, get_minimax_api_key  # noqa: E402
from app.core.io_paths import io_path  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import RunStatus, SideEffects, ToolCallStatus, ToolCategory  # noqa: E402
from app.services.cases import (  # noqa: E402
    _remove_owned_case_directory,
    create_case_workspace,
)
from app.services.codex_runtime_turn import CodexRuntimeTurnDriver, RuntimeTurnBudget  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.agent_runtime_composition import AgentRuntimeExecution  # noqa: E402
from app.services.serial_read_batch_policy import SerialReadBatchPolicy  # noqa: E402
from app.services.runtime_conversation_context import RuntimeConversationContext  # noqa: E402


TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
CANARY_GOAL = (
    "这是 TraceUSB 的 synthetic compatibility canary，不包含客户数据，也不要执行命令。"
    "在同一个 assistant response/frame 中、在任何文字之前，必须恰好调用两次"
    " TraceUSB 的只读工具 `case_status_read`，两次参数都必须是空对象 {}，"
    "不得调用任何其他工具。等待两个 ToolCall 都返回后，再用一句简短文字结束。"
)


def _new_case_id() -> str:
    return f"CASE-{datetime.now(timezone.utc):%Y%m%d}-LIVE-SERIAL-{uuid4().hex[:10].upper()}"


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _safe_payload(payload: dict, *, secrets: tuple[str, ...]) -> dict:
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    if "MiniMax_API_KEY" in serialized or any(secret and secret in serialized for secret in secrets):
        raise RuntimeError("secret_scan_failed")
    return payload


def _bounded_exception_code(exc: Exception) -> str:
    """Return a stable, non-sensitive diagnostic label for a canary failure."""

    candidate = getattr(exc, "code", None)
    if type(candidate) is str and candidate.isidentifier() and len(candidate) <= 96:
        return candidate
    return type(exc).__name__[:96] or "Exception"


def _cleanup_case_workspace(runtime: RuntimePaths, case_id: str) -> bool:
    """Remove the probe-owned Case through the canonical long-path guard.

    Runtime rollout files can exceed ordinary Win32 path limits even when the
    Case root itself is short.  ``shutil.rmtree(runtime.case_dir(...))`` uses
    the ordinary path representation and can therefore leave a synthetic Case
    behind.  Reuse the Case service's ownership/reparse checks and its
    ``io_path``-aware removal instead; this is cleanup only and never changes
    durable Case authority.
    """

    case_dir = runtime.case_dir(case_id)
    try:
        if io_path(case_dir).exists():
            _remove_owned_case_directory(runtime, case_id, case_dir)
        return not io_path(case_dir).exists()
    except (OSError, RuntimeError, ValueError):
        return False


async def _run_canary(runtime: RuntimePaths) -> dict:
    if os.environ.get(TEST_PROVIDER_ENV):
        return {
            "status": "rejected_or_inconclusive",
            "reason": "test_provider_environment_present",
        }
    if MINIMAX_MODEL != "MiniMax-M3":
        return {
            "status": "rejected_or_inconclusive",
            "reason": "unexpected_minimax_model",
        }
    if get_minimax_api_key(config_dir=runtime.config_dir) is None:
        return {
            "status": "rejected_or_inconclusive",
            "reason": "provider_unavailable",
        }

    case_id = _new_case_id()
    create_case_workspace(runtime, case_id, "MiniMax serial-read canary", "TraceUSB Synthetic Lab")

    def candidate_execution_factory(
        runtime_paths: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        bootstrap_refs: dict[str, object] | None = None,
        conversation_context: RuntimeConversationContext | None = None,
    ) -> AgentRuntimeExecution:
        return AgentRuntimeExecution(
            runtime_paths,
            case_id=case_id,
            user_message=user_message,
            bootstrap_refs=bootstrap_refs,
            conversation_context=conversation_context,
            serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
        )

    service = AgentRunApplicationService(
        execution_factory=candidate_execution_factory,
        driver_factory=lambda execution: CodexRuntimeTurnDriver(
            execution,
            budget=RuntimeTurnBudget(soft_stop_seconds=180.0, hard_ceiling_seconds=240.0),
        )
    )
    started = time.monotonic()
    try:
        accepted = await service.start_run(runtime, case_id=case_id, user_message=CANARY_GOAL)
        run_id = str(accepted.get("run_id") or "")
        if not run_id:
            return {
                "status": "rejected_or_inconclusive",
                "reason": "run_acceptance_invalid",
                "case_id": case_id,
            }
        deadline = time.monotonic() + 270.0
        terminal = None
        while time.monotonic() < deadline:
            current = service.get_run(runtime, run_id=run_id)
            if current.get("terminal") is True:
                terminal = current
                break
            await asyncio.sleep(0.25)
        if terminal is None:
            return {
                "status": "rejected_or_inconclusive",
                "reason": "runtime_poll_timeout",
                "case_id": case_id,
                "run_id": run_id,
            }

        aggregate = SQLiteRuntimeProjectionStore(runtime).get_run_read_only(case_id, run_id)
        calls = list(aggregate.tool_calls)
        call_summary = [
            {
                "tool_name": call.tool_name,
                "status": call.status.value,
                "tool_call_id_present": bool(call.tool_call_id),
                "category": call.category.value,
                "side_effects_empty": call.side_effects == SideEffects(),
            }
            for call in calls
        ]
        call_names = [call.tool_name for call in calls]
        exact_read_calls = (
            len(calls) == 2
            and call_names == ["case_status_read", "case_status_read"]
            and all(call.status is ToolCallStatus.COMPLETED for call in calls)
            and all(
                call.category is ToolCategory.READ and call.side_effects == SideEffects()
                for call in calls
            )
        )
        completed = aggregate.run.status is RunStatus.COMPLETED
        result = {
            "status": "live_transport_pass" if exact_read_calls and completed else "rejected_or_inconclusive",
            "reason": None
            if exact_read_calls and completed
            else (
                "terminal_run_not_completed"
                if not completed
                else "provider_did_not_return_exact_two_read_calls"
            ),
            "schema_version": "traceusb.live_minimax_serial_read_batch_canary.v1",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "model": MINIMAX_MODEL,
            "synthetic_input_only": True,
            "case_id": case_id,
            "run_id": run_id,
            "runtime_registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            "durable_run_status": aggregate.run.status.value,
            "run_error_code": aggregate.run.error_code or None,
            "call_order": call_names,
            "tool_calls": call_summary,
            "terminal_artifact_present": bool(aggregate.run.terminal_artifact_rel_path),
            "terminal_audit_present": bool(aggregate.run.terminal_audit_id),
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "raw_provider_content_persisted": False,
            "secret_scan_passed": True,
        }
        return result
    except Exception as exc:
        return {
            "status": "rejected_or_inconclusive",
            "reason": "transport_or_runtime_failure",
            "schema_version": "traceusb.live_minimax_serial_read_batch_canary.v1",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "model": MINIMAX_MODEL,
            "synthetic_input_only": True,
            "case_id": case_id,
            "runtime_exception_code": _bounded_exception_code(exc),
            "raw_provider_content_persisted": False,
            "secret_scan_passed": True,
        }
    finally:
        try:
            await service.registry.shutdown()
        finally:
            cleanup_ok = _cleanup_case_workspace(runtime, case_id)
            if not cleanup_ok:
                # The caller records this as an inconclusive canary result.  Do not
                # silently turn a leaked synthetic Case into a transport pass.
                result = locals().get("result")
                if isinstance(result, dict):
                    result["case_cleanup"] = False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.live:
        payload = {
            "schema_version": "traceusb.live_minimax_serial_read_batch_canary.v1",
            "status": "not_run",
            "synthetic_input_only": True,
            "reason": "live_flag_required",
        }
        _atomic_write_json(args.output, payload)
        return 2

    runtime = RuntimePaths.from_home(args.traceusb_home)
    secrets = tuple(
        value
        for value in (
            os.environ.get("MiniMax_API_KEY", ""),
            os.environ.get("DASHSCOPE_API_KEY", ""),
        )
        if value
    )
    try:
        result = asyncio.run(_run_canary(runtime))
        case_id = result.get("case_id")
        cleanup_ok = result.get("case_cleanup") is not False
        if case_id and cleanup_ok:
            cleanup_ok = _cleanup_case_workspace(runtime, str(case_id))
        result["case_cleanup"] = cleanup_ok
        if not cleanup_ok:
            result["status"] = "rejected_or_inconclusive"
            result["reason"] = "case_cleanup_failed"
        result = _safe_payload(result, secrets=secrets)
    except Exception:
        result = {
            "schema_version": "traceusb.live_minimax_serial_read_batch_canary.v1",
            "status": "rejected_or_inconclusive",
            "reason": "canary_guard_failure",
            "synthetic_input_only": True,
            "raw_provider_content_persisted": False,
            "secret_scan_passed": True,
        }
    _atomic_write_json(args.output, result)
    print(f"live_minimax_serial_read_batch_canary_status={result.get('status')}")
    print(f"live_minimax_serial_read_batch_canary_output={args.output.resolve()}")
    return 0 if result.get("status") == "live_transport_pass" else 4


if __name__ == "__main__":
    raise SystemExit(main())
