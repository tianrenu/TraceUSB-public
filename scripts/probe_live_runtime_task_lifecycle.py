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
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402
from app.services.case_read import list_audit_events, list_tasks  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_agent_chat import CodexRuntimeAgentChatBackend  # noqa: E402
from app.services.evidence import import_file_as_evidence  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402


CONTENT_MARKER = "TRACEUSB_LIVE_TASK_LIFECYCLE_EVIDENCE"
FINAL_MARKER = "TRACEUSB_LIVE_TASK_LIFECYCLE_OK"


class LiveTaskLifecycleProbeError(RuntimeError):
    pass


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-LIVE-TASK-{uuid4().hex[:8]}"


async def run_probe(runtime: RuntimePaths, *, case_id: str) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    create_case_workspace(
        runtime,
        case_id,
        "Live Runtime Task Lifecycle Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    source = runtime.traceusb_home / "build" / f"{case_id}-task-evidence.log"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(f"{CONTENT_MARKER}\n", encoding="utf-8")
    evidence = import_file_as_evidence(
        runtime,
        case_id,
        source,
        "generic_log",
        1,
    )
    source.unlink(missing_ok=True)

    response = await CodexRuntimeAgentChatBackend().run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is a synthetic Task lifecycle protocol probe. Perform exactly: "
            f"(1) evidence_search once with query exactly {CONTENT_MARKER}; "
            "(2) task_create once with title exactly 'Validate lifecycle Evidence' "
            "and initial_status ready; "
            "(3) use its returned Task ID in task_transition once to in_progress; "
            "(4) use the same Task ID in task_transition once to completed, with "
            "evidence_ids containing only the Evidence ID returned by evidence_search; "
            f"(5) finish with marker {FINAL_MARKER}. Do not call any other tool."
        ),
    )
    context = response.get("runtime_context")
    calls = response.get("tool_calls")
    if type(context) is not dict or context.get("status") != "completed":
        raise LiveTaskLifecycleProbeError("runtime_not_completed")
    if type(calls) is not list or any(
        type(call) is not dict or call.get("status") != "completed" for call in calls
    ):
        raise LiveTaskLifecycleProbeError("tool_trace_invalid")
    names = [call.get("tool_name") for call in calls]
    if names != [
        "evidence_search",
        "task_create",
        "task_transition",
        "task_transition",
    ]:
        raise LiveTaskLifecycleProbeError("tool_sequence_invalid")
    if FINAL_MARKER not in str(response.get("assistant_message") or ""):
        raise LiveTaskLifecycleProbeError("final_marker_missing")

    store = SQLiteRuntimeProjectionStore(runtime)
    aggregate = store.get_run(case_id, str(context["run_id"]))
    calls_by_name: dict[str, list[Any]] = {}
    for call in aggregate.tool_calls:
        calls_by_name.setdefault(call.tool_name, []).append(call)
    if (
        len(calls_by_name.get("evidence_search", [])) != 1
        or len(calls_by_name.get("task_create", [])) != 1
        or len(calls_by_name.get("task_transition", [])) != 2
    ):
        raise LiveTaskLifecycleProbeError("durable_tool_count_invalid")
    create_outcome = store.get_runtime_outcome(
        case_id,
        calls_by_name["task_create"][0].tool_call_id,
    )
    transition_outcomes = [
        store.get_runtime_outcome(case_id, call.tool_call_id)
        for call in calls_by_name["task_transition"]
    ]
    if create_outcome is None or any(item is None for item in transition_outcomes):
        raise LiveTaskLifecycleProbeError("durable_outcome_missing")
    task_id = create_outcome.details.get("task", {}).get("task_id")
    if (
        not isinstance(task_id, str)
        or transition_outcomes[0].details.get("from_status") != "ready"
        or transition_outcomes[0].details.get("to_status") != "in_progress"
        or transition_outcomes[1].details.get("from_status") != "in_progress"
        or transition_outcomes[1].details.get("to_status") != "completed"
        or transition_outcomes[1].evidence_refs != [evidence.evidence_id]
        or not transition_outcomes[1].details.get(
            "workflow_state_not_confirmed_fact"
        )
    ):
        raise LiveTaskLifecycleProbeError("task_transition_outcome_invalid")

    task = next(
        (item for item in list_tasks(runtime, case_id) if item["task_id"] == task_id),
        None,
    )
    audits = [
        item
        for item in list_audit_events(runtime, case_id)
        if item.get("action_type", "").startswith("agent.task.")
    ]
    if (
        task is None
        or task["status"] != "completed"
        or task["related_evidence_id"] != evidence.evidence_id
        or [item["action_type"] for item in audits]
        != [
            "agent.task.created",
            "agent.task.transitioned",
            "agent.task.transitioned",
        ]
    ):
        raise LiveTaskLifecycleProbeError("task_or_audit_linkage_invalid")

    result = {
        "schema_version": "traceusb.live_runtime_task_lifecycle_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": context["run_id"],
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "tool_names": names,
        "task_id": task_id,
        "evidence_id": evidence.evidence_id,
        "task_completed": True,
        "task_evidence_gate_linkage_valid": True,
        "task_audits_present": True,
        "workflow_state_not_confirmed_fact": True,
        "final_marker_observed": True,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise LiveTaskLifecycleProbeError("secret_scan_failed")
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
        default=(
            ROOT
            / "logs"
            / "architecture_spikes"
            / "live-runtime-task-lifecycle-v1.json"
        ),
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
                "schema_version": "traceusb.live_runtime_task_lifecycle_probe.v1",
                "status": "failed",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "synthetic_input_only": True,
                "case_id": args.case_id,
                "failure_code": str(exc),
                "exception_type": type(exc).__name__,
            },
        )
        print("live_runtime_task_lifecycle_status=failed")
        print(f"live_runtime_task_lifecycle_failure={exc}")
        return 1
    _write_json(args.output, result)
    print("live_runtime_task_lifecycle_status=pass")
    print(f"live_runtime_task_lifecycle_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
