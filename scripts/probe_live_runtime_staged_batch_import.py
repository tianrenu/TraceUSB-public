from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from io import BytesIO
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

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.db.models import AuditEventRecord, StagedAttachmentRecord  # noqa: E402
from app.db.session import create_session  # noqa: E402
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402
from app.services.case_read import list_audit_events, list_evidence  # noqa: E402
from app.services.cases import create_case_workspace, safe_case_dir  # noqa: E402
from app.services.codex_runtime_agent_chat import CodexRuntimeAgentChatBackend  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.staged_attachments import stage_attachment  # noqa: E402


CONTENT_MARKER = "TRACEUSB_LIVE_STAGED_BATCH_MARKER"
FINAL_MARKER = "TRACEUSB_LIVE_STAGED_BATCH_OK"


class LiveStagedBatchImportProbeError(RuntimeError):
    pass


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-LIVE-BATCH-{uuid4().hex[:8]}"


async def run_probe(runtime: RuntimePaths, *, case_id: str) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    create_case_workspace(
        runtime,
        case_id,
        "Live Runtime Staged Batch Import Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    staged = (
        stage_attachment(
            runtime,
            case_id,
            "synthetic-batch-a.log",
            BytesIO(f"{CONTENT_MARKER} A\n".encode("utf-8")),
        ),
        stage_attachment(
            runtime,
            case_id,
            "synthetic-batch-b.log",
            BytesIO(f"{CONTENT_MARKER} B\n".encode("utf-8")),
        ),
    )
    response = await CodexRuntimeAgentChatBackend().run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is a synthetic staged-attachment batch protocol probe. Do not "
            "infer or invent any attachment identity. Perform exactly these steps: "
            "(1) call staged_attachment_list exactly once with limit 20; "
            "(2) select both returned status=staged handles and call "
            "evidence_import_staged_batch exactly once, with both items in the "
            "same order returned by the list and source_type generic_log for each; "
            f"(3) call evidence_search exactly once with query exactly {CONTENT_MARKER}; "
            f"(4) finish with marker {FINAL_MARKER}. Do not call any other tool."
        ),
    )
    context = response.get("runtime_context")
    calls = response.get("tool_calls")
    if type(context) is not dict or context.get("status") != "completed":
        raise LiveStagedBatchImportProbeError("runtime_not_completed")
    if type(calls) is not list or any(
        type(call) is not dict or call.get("status") != "completed" for call in calls
    ):
        raise LiveStagedBatchImportProbeError("tool_trace_invalid")
    names = [call.get("tool_name") for call in calls]
    if names != [
        "staged_attachment_list",
        "evidence_import_staged_batch",
        "evidence_search",
    ]:
        raise LiveStagedBatchImportProbeError("tool_sequence_invalid")
    if FINAL_MARKER not in str(response.get("assistant_message") or ""):
        raise LiveStagedBatchImportProbeError("final_marker_missing")
    if (
        len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) != 20
        or TRACEUSB_DOMAIN_MCP_TOOL_ORDER[4] != "evidence_import_staged_batch"
        or TRACEUSB_DOMAIN_MCP_TOOL_ORDER[10] != "case_evidence_bundle_generate"
    ):
        raise LiveStagedBatchImportProbeError("exact_20_tool_manifest_invalid")

    store = SQLiteRuntimeProjectionStore(runtime)
    aggregate = store.get_run(case_id, str(context["run_id"]))
    durable_by_name = {call.tool_name: call for call in aggregate.tool_calls}
    listed = store.get_runtime_outcome(
        case_id,
        durable_by_name["staged_attachment_list"].tool_call_id,
    )
    imported = store.get_runtime_outcome(
        case_id,
        durable_by_name["evidence_import_staged_batch"].tool_call_id,
    )
    searched = store.get_runtime_outcome(
        case_id,
        durable_by_name["evidence_search"].tool_call_id,
    )
    staged_ids = {item.attachment_id for item in staged}
    listed_ids = (
        {
            item.get("attachment_id")
            for item in listed.details.get("attachments", [])
            if type(item) is dict and item.get("status") == "staged"
        }
        if listed is not None
        else set()
    )
    if (
        listed is None
        or listed.details.get("content_type") != "staged_attachment_list"
        or listed_ids != staged_ids
        or "staged_abs_path" in json.dumps(listed.details)
        or "staged_rel_path" in json.dumps(listed.details)
    ):
        raise LiveStagedBatchImportProbeError("attachment_list_outcome_invalid")
    batch_results = (
        imported.details.get("results", []) if imported is not None else []
    )
    result_ids = [
        item.get("attachment_id")
        for item in batch_results
        if type(item) is dict
    ]
    if (
        imported is None
        or imported.details.get("content_type")
        != "staged_attachment_batch_import"
        or imported.details.get("batch_status") != "completed"
        or imported.details.get("counts", {}).get("imported") != 2
        or len(result_ids) != 2
        or set(result_ids) != staged_ids
        or any(item.get("status") != "imported" for item in batch_results)
        or len(imported.evidence_refs) != 2
        or len(imported.audit_refs) != 2
    ):
        raise LiveStagedBatchImportProbeError("attachment_batch_outcome_invalid")
    if (
        searched is None
        or searched.details.get("query") != CONTENT_MARKER
        or searched.details.get("total_matched_evidence") != 2
        or set(searched.evidence_refs) != set(imported.evidence_refs)
    ):
        raise LiveStagedBatchImportProbeError("evidence_search_outcome_invalid")

    evidence = list_evidence(runtime, case_id)
    audits = list_audit_events(runtime, case_id)
    with create_session(safe_case_dir(runtime, case_id) / "case.db") as session:
        for batch_index, item_result in enumerate(batch_results):
            attachment_id = str(item_result["attachment_id"])
            record = session.get(StagedAttachmentRecord, attachment_id)
            audit = session.get(AuditEventRecord, str(item_result["audit_id"]))
            audit_details = json.loads(audit.details_json) if audit is not None else {}
            if (
                record is None
                or record.status != "imported"
                or record.evidence_id
                != item_result.get("evidence", {}).get("evidence_id")
                or record.import_audit_id != item_result.get("audit_id")
                or audit is None
                or audit.target != attachment_id
                or audit.action_type != "agent.evidence.imported_staged"
                or audit_details.get("tool_name")
                != "evidence_import_staged_batch"
                or audit_details.get("batch_index") != batch_index
            ):
                raise LiveStagedBatchImportProbeError(
                    "attachment_batch_durable_linkage_invalid"
                )
    if len(evidence) != 2 or {
        item.get("evidence_id") for item in evidence
    } != set(imported.evidence_refs):
        raise LiveStagedBatchImportProbeError("evidence_records_invalid")
    actions = [item.get("action_type") for item in audits]
    if (
        actions.count("agent.attachment.staged") != 2
        or actions.count("agent.evidence.imported_staged") != 2
    ):
        raise LiveStagedBatchImportProbeError("attachment_audits_invalid")

    result = {
        "schema_version": "traceusb.live_runtime_staged_batch_import_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": context["run_id"],
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "tool_names": names,
        "domain_tool_manifest_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "attachment_ids": result_ids,
        "evidence_ids": list(imported.evidence_refs),
        "attachment_list_path_free": True,
        "attachment_batch_linkage_valid": True,
        "evidence_search_found_both_imported_items": True,
        "attachment_audits_present": True,
        "final_marker_observed": True,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise LiveStagedBatchImportProbeError("secret_scan_failed")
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
            / "live-runtime-staged-batch-v1.json"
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
                "schema_version": (
                    "traceusb.live_runtime_staged_batch_import_probe.v1"
                ),
                "status": "failed",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "synthetic_input_only": True,
                "case_id": args.case_id,
                "failure_code": str(exc),
                "exception_type": type(exc).__name__,
            },
        )
        print("live_runtime_staged_batch_import_status=failed")
        print(f"live_runtime_staged_batch_import_failure={exc}")
        return 1
    _write_json(args.output, result)
    print("live_runtime_staged_batch_import_status=pass")
    print(f"live_runtime_staged_batch_import_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
