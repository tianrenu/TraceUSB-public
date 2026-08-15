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

from sqlmodel import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.db.models import (  # noqa: E402
    AgentConfirmationRecord,
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    TaskRecord,
)
from app.db.session import create_session  # noqa: E402
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402
from app.services.cases import create_case_workspace, safe_case_dir  # noqa: E402
from app.services.codex_runtime_agent_chat import CodexRuntimeAgentChatBackend  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.runtime_confirmations import (  # noqa: E402
    CONFIRMATION_REQUEST_ACTION,
    CONFIRMATION_RESOLVED_ACTION,
    RuntimeConfirmationService,
)


REQUEST_FINAL_MARKER = "TRACEUSB_LIVE_CONFIRMATION_REQUEST_OK"
STATUS_FINAL_MARKER = "TRACEUSB_LIVE_CONFIRMATION_STATUS_OK"


class LiveRuntimeConfirmationProbeError(RuntimeError):
    pass


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-LIVE-CONF-{uuid4().hex[:8]}"


async def run_probe(runtime: RuntimePaths, *, case_id: str) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    create_case_workspace(
        runtime,
        case_id,
        "Live Runtime Confirmation Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    backend = CodexRuntimeAgentChatBackend()
    requested = await backend.run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is a synthetic operator-confirmation protocol probe. Do not call "
            "any tool except confirmation_request. Call confirmation_request exactly "
            "once with question exactly 'Approve synthetic continuation?', context "
            "exactly 'Validate cross-Run confirmation authority.', requested_action "
            "exactly 'Read this decision from the next Runtime Run.', and an empty "
            f"evidence_ids list. Then finish with marker {REQUEST_FINAL_MARKER}. "
            "The confirmation is workflow state and not a confirmed fact."
        ),
    )
    request_context = requested.get("runtime_context")
    request_calls = requested.get("tool_calls")
    if (
        type(request_context) is not dict
        or request_context.get("status") != "completed"
        or type(request_calls) is not list
        or [item.get("tool_name") for item in request_calls if type(item) is dict]
        != ["confirmation_request"]
        or any(
            type(item) is not dict or item.get("status") != "completed"
            for item in request_calls
        )
        or REQUEST_FINAL_MARKER
        not in str(requested.get("assistant_message") or "")
    ):
        raise LiveRuntimeConfirmationProbeError("confirmation_request_turn_invalid")
    request_projection = request_calls[0].get("confirmation_request")
    if (
        type(request_projection) is not dict
        or request_projection.get("status") != "pending"
        or request_projection.get("question") != "Approve synthetic continuation?"
        or request_projection.get("context")
        != "Validate cross-Run confirmation authority."
        or request_projection.get("requested_action")
        != "Read this decision from the next Runtime Run."
        or request_projection.get("confirmed_fact") is not False
    ):
        raise LiveRuntimeConfirmationProbeError(
            "confirmation_request_projection_invalid"
        )
    confirmation_id = request_projection.get("confirmation_id")
    if not isinstance(confirmation_id, str):
        raise LiveRuntimeConfirmationProbeError("confirmation_id_missing")

    resolved = RuntimeConfirmationService(runtime).resolve(
        case_id=case_id,
        confirmation_id=confirmation_id,
        decision="approved",
        note="Synthetic live probe approval.",
    )
    continuation_message = resolved.get("continuation_message")
    if (
        resolved.get("confirmation", {}).get("status") != "approved"
        or resolved.get("already_resolved") is not False
        or not isinstance(continuation_message, str)
        or confirmation_id not in continuation_message
        or "confirmation_status_read" not in continuation_message
    ):
        raise LiveRuntimeConfirmationProbeError("confirmation_resolve_invalid")

    status_response = await backend.run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            f"{continuation_message} This is the synthetic continuation Run. "
            "Call confirmation_status_read exactly once for the ID in the preceding "
            "sentence, do not call any other tool, report the durable decision as "
            f"workflow state, and finish with marker {STATUS_FINAL_MARKER}."
        ),
    )
    status_context = status_response.get("runtime_context")
    status_calls = status_response.get("tool_calls")
    if (
        type(status_context) is not dict
        or status_context.get("status") != "completed"
        or type(status_calls) is not list
        or [item.get("tool_name") for item in status_calls if type(item) is dict]
        != ["confirmation_status_read"]
        or any(
            type(item) is not dict or item.get("status") != "completed"
            for item in status_calls
        )
        or STATUS_FINAL_MARKER
        not in str(status_response.get("assistant_message") or "")
        or request_context.get("run_id") == status_context.get("run_id")
    ):
        raise LiveRuntimeConfirmationProbeError("confirmation_status_turn_invalid")

    if (
        len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) != 20
        or TRACEUSB_DOMAIN_MCP_TOOL_ORDER[5] != "confirmation_request"
        or TRACEUSB_DOMAIN_MCP_TOOL_ORDER[6] != "confirmation_status_read"
        or TRACEUSB_DOMAIN_MCP_TOOL_ORDER[10] != "case_evidence_bundle_generate"
    ):
        raise LiveRuntimeConfirmationProbeError("exact_20_tool_manifest_invalid")

    store = SQLiteRuntimeProjectionStore(runtime)
    request_run_id = str(request_context["run_id"])
    status_run_id = str(status_context["run_id"])
    request_aggregate = store.get_run(case_id, request_run_id)
    status_aggregate = store.get_run(case_id, status_run_id)
    if (
        len(request_aggregate.tool_calls) != 1
        or request_aggregate.tool_calls[0].tool_name != "confirmation_request"
        or len(status_aggregate.tool_calls) != 1
        or status_aggregate.tool_calls[0].tool_name != "confirmation_status_read"
    ):
        raise LiveRuntimeConfirmationProbeError("durable_tool_trace_invalid")
    request_outcome = store.get_runtime_outcome(
        case_id,
        request_aggregate.tool_calls[0].tool_call_id,
    )
    status_outcome = store.get_runtime_outcome(
        case_id,
        status_aggregate.tool_calls[0].tool_call_id,
    )
    if (
        request_outcome is None
        or request_outcome.details.get("content_type")
        != "operator_confirmation_request"
        or request_outcome.details.get("confirmation", {}).get("confirmation_id")
        != confirmation_id
        or status_outcome is None
        or status_outcome.details.get("content_type")
        != "operator_confirmation_status"
        or status_outcome.details.get("confirmation", {}).get("confirmation_id")
        != confirmation_id
        or status_outcome.details.get("confirmation", {}).get("status")
        != "approved"
        or status_outcome.details.get("confirmation", {}).get("confirmed_fact")
        is not False
    ):
        raise LiveRuntimeConfirmationProbeError("durable_tool_outcome_invalid")

    with create_session(safe_case_dir(runtime, case_id) / "case.db") as session:
        confirmation = session.get(AgentConfirmationRecord, confirmation_id)
        audits = list(
            session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.case_id == case_id,
                    AuditEventRecord.action_type.in_(
                        [CONFIRMATION_REQUEST_ACTION, CONFIRMATION_RESOLVED_ACTION]
                    ),
                )
            ).all()
        )
        fact_side_effect_counts = {
            "evidence": len(
                session.exec(
                    select(EvidenceRecord).where(EvidenceRecord.case_id == case_id)
                ).all()
            ),
            "commands": len(
                session.exec(
                    select(CommandRecord).where(CommandRecord.case_id == case_id)
                ).all()
            ),
            "tasks": len(
                session.exec(
                    select(TaskRecord).where(TaskRecord.case_id == case_id)
                ).all()
            ),
            "graph_nodes": len(
                session.exec(
                    select(GraphNodeRecord).where(GraphNodeRecord.case_id == case_id)
                ).all()
            ),
            "graph_edges": len(
                session.exec(
                    select(GraphEdgeRecord).where(GraphEdgeRecord.case_id == case_id)
                ).all()
            ),
        }
    if (
        confirmation is None
        or confirmation.status != "approved"
        or confirmation.source_run_id != request_run_id
        or len(audits) != 2
        or {item.action_type for item in audits}
        != {CONFIRMATION_REQUEST_ACTION, CONFIRMATION_RESOLVED_ACTION}
        or any(fact_side_effect_counts.values())
    ):
        raise LiveRuntimeConfirmationProbeError("durable_authority_invalid")

    result = {
        "schema_version": "traceusb.live_runtime_confirmation_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "request_run_id": request_run_id,
        "status_run_id": status_run_id,
        "confirmation_id": confirmation_id,
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "domain_tool_manifest_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "request_tool_names": ["confirmation_request"],
        "status_tool_names": ["confirmation_status_read"],
        "request_session_barrier_observed": True,
        "decision_status": "approved",
        "continuation_message_exact": True,
        "status_read_from_new_run": True,
        "durable_authority_valid": True,
        "fact_side_effect_counts": fact_side_effect_counts,
        "confirmed_fact": False,
        "request_final_marker_observed": True,
        "status_final_marker_observed": True,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise LiveRuntimeConfirmationProbeError("secret_scan_failed")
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
            / "live-runtime-confirmation-v1.json"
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
                "schema_version": "traceusb.live_runtime_confirmation_probe.v1",
                "status": "failed",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "synthetic_input_only": True,
                "case_id": args.case_id,
                "failure_code": str(exc),
                "exception_type": type(exc).__name__,
            },
        )
        print("live_runtime_confirmation_status=failed")
        print(f"live_runtime_confirmation_failure={exc}")
        return 1
    _write_json(args.output, result)
    print("live_runtime_confirmation_status=pass")
    print(f"live_runtime_confirmation_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
