from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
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
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.case_read import list_tasks  # noqa: E402
from app.services.codex_runtime_agent_chat import CodexRuntimeAgentChatBackend  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402


QUERY_MARKER = "TRACEUSB_LIVE_INVESTIGATION_SEARCH_MISSING"
FINAL_MARKER = "TRACEUSB_LIVE_INVESTIGATION_TOOLS_OK"
TASK_TITLE = "等待客户补充 synthetic router NAT 日志"
TASK_REASON = "Synthetic empty Case 缺少 router NAT Evidence"


class LiveInvestigationToolsProbeError(RuntimeError):
    pass


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-LIVE-INVESTIGATION-{uuid4().hex[:8]}"


async def run_probe(runtime: RuntimePaths, *, case_id: str) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    create_case_workspace(
        runtime,
        case_id,
        "Live Investigation Tools Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    response = await CodexRuntimeAgentChatBackend().run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is a synthetic empty-Case protocol probe. Perform exactly these steps: "
            f"(1) call evidence_search exactly once with query exactly {QUERY_MARKER}; "
            "(2) after reading the empty result, call task_create exactly once with "
            f"title exactly {TASK_TITLE}, initial_status waiting_customer, and "
            f"blocker_reason exactly {TASK_REASON}; "
            "(3) call investigation_review_generate exactly once; "
            f"(4) finish with marker {FINAL_MARKER}. Do not call any other tool."
        ),
    )
    context = response.get("runtime_context")
    calls = response.get("tool_calls")
    if type(context) is not dict or context.get("status") != "completed":
        raise LiveInvestigationToolsProbeError("runtime_not_completed")
    if type(calls) is not list or any(
        type(call) is not dict or call.get("status") != "completed" for call in calls
    ):
        raise LiveInvestigationToolsProbeError("tool_trace_invalid")
    names = [call.get("tool_name") for call in calls]
    if names != ["evidence_search", "task_create", "investigation_review_generate"]:
        raise LiveInvestigationToolsProbeError("tool_sequence_invalid")
    if FINAL_MARKER not in str(response.get("assistant_message") or ""):
        raise LiveInvestigationToolsProbeError("final_marker_missing")

    store = SQLiteRuntimeProjectionStore(runtime)
    aggregate = store.get_run(case_id, str(context["run_id"]))
    durable_by_name = {call.tool_name: call for call in aggregate.tool_calls}
    search = store.get_runtime_outcome(
        case_id, durable_by_name["evidence_search"].tool_call_id
    )
    review = store.get_runtime_outcome(
        case_id, durable_by_name["investigation_review_generate"].tool_call_id
    )
    task_outcome = store.get_runtime_outcome(
        case_id, durable_by_name["task_create"].tool_call_id
    )
    if (
        search is None
        or search.details.get("content_type") != "evidence_search_results"
        or search.details.get("query") != QUERY_MARKER
        or search.details.get("total_matched_evidence") != 0
        or search.details.get("results") != []
    ):
        raise LiveInvestigationToolsProbeError("search_outcome_invalid")
    if review is None or not review.artifact_refs or not review.audit_refs:
        raise LiveInvestigationToolsProbeError("review_outcome_invalid")
    tasks = list_tasks(runtime, case_id)
    if (
        task_outcome is None
        or task_outcome.details.get("confirmed_fact") is not False
        or len(task_outcome.audit_refs) != 1
        or len(tasks) != 1
        or tasks[0].get("title") != TASK_TITLE
        or tasks[0].get("status") != "waiting_customer"
        or tasks[0].get("blocker_reason") != TASK_REASON
        or tasks[0].get("source") != "codex_runtime"
    ):
        raise LiveInvestigationToolsProbeError("task_outcome_invalid")
    for artifact in review.artifact_refs:
        if not artifact.rel_path.startswith(f"cases/{case_id}/"):
            raise LiveInvestigationToolsProbeError("artifact_path_invalid")
        path = runtime.abs_from_rel(artifact.rel_path)
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != artifact.sha256:
            raise LiveInvestigationToolsProbeError("artifact_hash_invalid")

    terminal = response.get("terminal_artifact")
    if type(terminal) is not dict or not terminal.get("rel_path"):
        raise LiveInvestigationToolsProbeError("terminal_artifact_missing")
    result = {
        "schema_version": "traceusb.live_codex_investigation_tools_probe.v2",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": context["run_id"],
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "tool_names": names,
        "evidence_search_zero_result_completed": True,
        "runtime_task_create_completed": True,
        "runtime_task_id": tasks[0]["task_id"],
        "runtime_task_audit_present": True,
        "review_artifact_count": len(review.artifact_refs),
        "review_audit_present": True,
        "review_portable_hashes_valid": True,
        "terminal_artifact_rel_path": terminal["rel_path"],
        "final_marker_observed": True,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise LiveInvestigationToolsProbeError("secret_scan_failed")
    return result


def _write_json(path: Path, payload: dict[str, Any]) -> None:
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
        default=ROOT / "logs" / "architecture_spikes" / "live-investigation-tools.json",
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(
            run_probe(RuntimePaths.from_home(args.traceusb_home), case_id=args.case_id)
        )
    except Exception as exc:  # noqa: BLE001 - observational probe fails closed
        _write_json(
            args.output,
            {
                "schema_version": "traceusb.live_codex_investigation_tools_probe.v2",
                "status": "failed",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "synthetic_input_only": True,
                "case_id": args.case_id,
                "failure_code": str(exc),
                "exception_type": type(exc).__name__,
            },
        )
        print("live_investigation_tools_status=failed")
        print(f"live_investigation_tools_failure={exc}")
        return 1
    _write_json(args.output, result)
    print("live_investigation_tools_status=pass")
    print(f"live_investigation_tools_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
