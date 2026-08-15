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
from app.db.models import AuditEventRecord, GraphNodeRecord  # noqa: E402
from app.db.session import create_session  # noqa: E402
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_agent_chat import CodexRuntimeAgentChatBackend  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.reports import build_final_report_draft_markdown  # noqa: E402
from sqlmodel import select  # noqa: E402


COMMAND_MARKER = "TRACEUSB_LIVE_COMMAND_EVIDENCE_OK"
FINAL_MARKER = "TRACEUSB_LIVE_COMMAND_CLAIM_OK"
CLAIM_TEXT = "The synthetic live Command marker was observed in captured stdout."


class LiveCommandClaimProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-LIVE-COMMAND-CLAIM-{uuid4().hex[:8]}"


async def run_live_command_claim_probe(
    runtime: RuntimePaths,
    *,
    case_id: str,
) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    case = create_case_workspace(
        runtime,
        case_id,
        "Live Command Claim Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    response = await CodexRuntimeAgentChatBackend().run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is an authorized synthetic protocol probe. Perform exactly these steps: "
            "(1) call windows_command_execute exactly once with shell_type powershell and "
            f"command_text exactly \"Write-Output '{COMMAND_MARKER}'\"; "
            "(2) read that Tool result, then call claim_propose exactly once with text exactly "
            f"\"{CLAIM_TEXT}\", requested_classification confirmed, evidence_ids containing "
            "exactly the returned Evidence ID, and source_tool_call_ids containing exactly "
            "details.source_tool_call_id from that same Command result; "
            f"(3) finish with marker {FINAL_MARKER}. Do not call case_status_read. "
            "Do not invent or transform any ID."
        ),
    )
    runtime_context = response.get("runtime_context")
    tool_calls = response.get("tool_calls")
    if type(runtime_context) is not dict or runtime_context.get("status") != "completed":
        raise LiveCommandClaimProbeError("runtime_not_completed")
    if type(tool_calls) is not list:
        raise LiveCommandClaimProbeError("tool_trace_missing")
    names = [item.get("tool_name") for item in tool_calls if type(item) is dict]
    if names.count("windows_command_execute") != 1:
        raise LiveCommandClaimProbeError("command_count_invalid")
    if names.count("claim_propose") != 1:
        raise LiveCommandClaimProbeError("claim_count_invalid")
    if any(item.get("status") != "completed" for item in tool_calls):
        raise LiveCommandClaimProbeError("tool_status_invalid")
    if FINAL_MARKER not in str(response.get("assistant_message") or ""):
        raise LiveCommandClaimProbeError("final_marker_missing")

    store = SQLiteRuntimeProjectionStore(runtime)
    aggregate = store.get_run(case_id, str(runtime_context["run_id"]))
    command_call = next(
        item for item in aggregate.tool_calls if item.tool_name == "windows_command_execute"
    )
    claim_call = next(
        item for item in aggregate.tool_calls if item.tool_name == "claim_propose"
    )
    command_outcome = store.get_runtime_outcome(case_id, command_call.tool_call_id)
    claim_outcome = store.get_runtime_outcome(case_id, claim_call.tool_call_id)
    if command_outcome is None or claim_outcome is None:
        raise LiveCommandClaimProbeError("durable_outcome_missing")
    if command_outcome.details.get("source_tool_call_id") != command_call.tool_call_id:
        raise LiveCommandClaimProbeError("source_tool_call_id_missing")
    stdout_preview = command_outcome.details.get("stdout_preview", {})
    if type(stdout_preview) is not dict or COMMAND_MARKER not in (
        str(stdout_preview.get("head", "")) + str(stdout_preview.get("tail", ""))
    ):
        raise LiveCommandClaimProbeError("command_marker_missing")
    if len(command_outcome.evidence_refs) != 1:
        raise LiveCommandClaimProbeError("command_evidence_invalid")
    projection = claim_outcome.details.get("claim_projection")
    if (
        type(projection) is not dict
        or projection.get("decision") != "accepted"
        or projection.get("effective_classification") != "confirmed"
        or projection.get("confirmed_fact") is not True
        or projection.get("text") != CLAIM_TEXT
        or projection.get("valid_evidence_ids") != command_outcome.evidence_refs
        or projection.get("source_tool_call_ids") != [command_call.tool_call_id]
    ):
        raise LiveCommandClaimProbeError("confirmed_claim_invalid")

    with create_session(case.case_dir_abs / "case.db") as session:
        graph_nodes = session.exec(
            select(GraphNodeRecord).where(GraphNodeRecord.case_id == case_id)
        ).all()
        graph_claims = [
            json.loads(node.properties_json)
            for node in graph_nodes
            if node.node_type == "HypothesisNode" and node.status == "confirmed"
        ]
        graph_audits = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "agent.claim.graph_projected"
            )
        ).all()
    if not any(item.get("claim_id") == projection.get("claim_id") for item in graph_claims):
        raise LiveCommandClaimProbeError("graph_projection_missing")
    if len(graph_audits) != 1:
        raise LiveCommandClaimProbeError("graph_audit_missing")
    report = build_final_report_draft_markdown(runtime, case_id)
    if CLAIM_TEXT not in report or projection.get("claim_id") not in report:
        raise LiveCommandClaimProbeError("report_projection_missing")

    result = {
        "schema_version": "traceusb.live_codex_command_claim_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": runtime_context["run_id"],
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "runtime_status": runtime_context["status"],
        "windows_command_exactly_once": True,
        "command_marker_observed": True,
        "command_evidence_id": command_outcome.evidence_refs[0],
        "source_tool_call_id_round_trip": True,
        "claim_propose_exactly_once": True,
        "claim_confirmed": True,
        "claim_evidence_gate_passed": True,
        "graph_projection_present": True,
        "graph_audit_present": True,
        "report_projection_present": True,
        "final_marker_observed": True,
        "secret_scan_passed": True,
        "raw_provider_content_persisted": False,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise LiveCommandClaimProbeError("secret_scan_failed")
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
        default=ROOT
        / "logs"
        / "architecture_spikes"
        / "live-codex-command-claim.json",
    )
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    try:
        result = asyncio.run(
            run_live_command_claim_probe(runtime, case_id=args.case_id)
        )
    except LiveCommandClaimProbeError as exc:
        failure = {
            "schema_version": "traceusb.live_codex_command_claim_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": exc.code,
        }
        _atomic_write_json(args.output, failure)
        print("live_codex_command_claim_status=failed")
        print(f"live_codex_command_claim_failure_code={exc.code}")
        print(f"live_codex_command_claim_output={args.output.resolve()}")
        return 1
    except Exception as exc:
        failure = {
            "schema_version": "traceusb.live_codex_command_claim_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": "live_command_claim_probe_exception",
            "exception_type": type(exc).__name__,
        }
        _atomic_write_json(args.output, failure)
        print("live_codex_command_claim_status=failed")
        print("live_codex_command_claim_failure_code=live_command_claim_probe_exception")
        print(f"live_codex_command_claim_output={args.output.resolve()}")
        return 1
    _atomic_write_json(args.output, result)
    print("live_codex_command_claim_status=pass")
    print(f"live_codex_command_claim_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
