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
from app.db.models import AuditEventRecord, GraphEdgeRecord, GraphNodeRecord  # noqa: E402
from app.db.session import create_session  # noqa: E402
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_agent_chat import CodexRuntimeAgentChatBackend  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from sqlmodel import select  # noqa: E402


COMMAND_MARKER = "TRACEUSB_LIVE_GRAPH_HYPOTHESIS_EVIDENCE"
FINAL_MARKER = "TRACEUSB_LIVE_GRAPH_HYPOTHESIS_OK"
CLAIM_TEXT = "The synthetic Command marker may represent activity requiring investigation."


class LiveGraphHypothesisProbeError(RuntimeError):
    pass


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-LIVE-GRAPH-{uuid4().hex[:8]}"


async def run_probe(runtime: RuntimePaths, *, case_id: str) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    case = create_case_workspace(
        runtime,
        case_id,
        "Live Runtime Graph Hypothesis Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    response = await CodexRuntimeAgentChatBackend().run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is an authorized synthetic Graph protocol probe. Perform exactly: "
            "(1) call windows_command_execute once with shell_type powershell and "
            f"command_text exactly \"Write-Output '{COMMAND_MARKER}'\"; "
            "(2) call claim_propose once with text exactly "
            f"\"{CLAIM_TEXT}\", requested_classification hypothesis, evidence_ids "
            "containing only the returned Evidence ID, and source_tool_call_ids "
            "containing only details.source_tool_call_id from the Command result; "
            "(3) call graph_hypothesis_commit once with claim_id from that Claim result; "
            f"(4) finish with marker {FINAL_MARKER}. Do not call any other tool and "
            "do not invent or transform any ID."
        ),
    )
    context = response.get("runtime_context")
    calls = response.get("tool_calls")
    if type(context) is not dict or context.get("status") != "completed":
        raise LiveGraphHypothesisProbeError("runtime_not_completed")
    if type(calls) is not list or any(
        type(call) is not dict or call.get("status") != "completed" for call in calls
    ):
        raise LiveGraphHypothesisProbeError("tool_trace_invalid")
    names = [call.get("tool_name") for call in calls]
    if names != [
        "windows_command_execute",
        "claim_propose",
        "graph_hypothesis_commit",
    ]:
        raise LiveGraphHypothesisProbeError("tool_sequence_invalid")
    if FINAL_MARKER not in str(response.get("assistant_message") or ""):
        raise LiveGraphHypothesisProbeError("final_marker_missing")

    store = SQLiteRuntimeProjectionStore(runtime)
    aggregate = store.get_run(case_id, str(context["run_id"]))
    command_call = next(
        item for item in aggregate.tool_calls if item.tool_name == "windows_command_execute"
    )
    claim_call = next(
        item for item in aggregate.tool_calls if item.tool_name == "claim_propose"
    )
    graph_call = next(
        item for item in aggregate.tool_calls if item.tool_name == "graph_hypothesis_commit"
    )
    command_outcome = store.get_runtime_outcome(case_id, command_call.tool_call_id)
    claim_outcome = store.get_runtime_outcome(case_id, claim_call.tool_call_id)
    graph_outcome = store.get_runtime_outcome(case_id, graph_call.tool_call_id)
    if command_outcome is None or claim_outcome is None or graph_outcome is None:
        raise LiveGraphHypothesisProbeError("durable_outcome_missing")
    projection = claim_outcome.details.get("claim_projection")
    if (
        type(projection) is not dict
        or projection.get("decision") != "accepted"
        or projection.get("effective_classification") != "hypothesis"
        or projection.get("confirmed_fact") is not False
        or projection.get("advisory") is not True
        or projection.get("text") != CLAIM_TEXT
        or projection.get("valid_evidence_ids") != command_outcome.evidence_refs
        or projection.get("source_tool_call_ids") != [command_call.tool_call_id]
    ):
        raise LiveGraphHypothesisProbeError("hypothesis_claim_invalid")
    if (
        graph_outcome.details.get("claim_id") != projection.get("claim_id")
        or graph_outcome.details.get("confirmed_fact") is not False
        or graph_outcome.details.get("advisory") is not True
        or graph_outcome.evidence_refs != command_outcome.evidence_refs
    ):
        raise LiveGraphHypothesisProbeError("graph_outcome_invalid")

    with create_session(case.case_dir_abs / "case.db") as session:
        node = session.get(
            GraphNodeRecord,
            graph_outcome.details.get("node_id"),
        )
        edges = session.exec(
            select(GraphEdgeRecord).where(
                GraphEdgeRecord.target_node_id == graph_outcome.details.get("node_id")
            )
        ).all()
        audit = session.get(
            AuditEventRecord,
            graph_outcome.details.get("audit_id"),
        )
    if (
        node is None
        or node.node_type != "HypothesisNode"
        or node.status != "unverified"
        or node.label != CLAIM_TEXT
        or len(edges) != 1
        or edges[0].evidence_id != command_outcome.evidence_refs[0]
        or audit is None
        or audit.action_type != "agent.hypothesis.graph_committed"
    ):
        raise LiveGraphHypothesisProbeError("graph_persistence_invalid")

    result = {
        "schema_version": "traceusb.live_runtime_graph_hypothesis_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": context["run_id"],
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "tool_names": names,
        "claim_id": projection["claim_id"],
        "graph_node_id": node.node_id,
        "evidence_id": command_outcome.evidence_refs[0],
        "hypothesis_claim_accepted": True,
        "graph_hypothesis_unverified": True,
        "graph_evidence_linkage_valid": True,
        "graph_audit_present": True,
        "confirmed_fact": False,
        "advisory": True,
        "final_marker_observed": True,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise LiveGraphHypothesisProbeError("secret_scan_failed")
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
            / "live-runtime-graph-hypothesis-v1.json"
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
                "schema_version": "traceusb.live_runtime_graph_hypothesis_probe.v1",
                "status": "failed",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "synthetic_input_only": True,
                "case_id": args.case_id,
                "failure_code": str(exc),
                "exception_type": type(exc).__name__,
            },
        )
        print("live_runtime_graph_hypothesis_status=failed")
        print(f"live_runtime_graph_hypothesis_failure={exc}")
        return 1
    _write_json(args.output, result)
    print("live_runtime_graph_hypothesis_status=pass")
    print(f"live_runtime_graph_hypothesis_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
