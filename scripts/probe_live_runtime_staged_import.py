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

from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.db.models import StagedAttachmentRecord  # noqa: E402
from app.db.session import create_session  # noqa: E402
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402
from app.services.case_read import list_audit_events, list_evidence  # noqa: E402
from app.services.cases import create_case_workspace, safe_case_dir  # noqa: E402
from app.services.codex_runtime_agent_chat import CodexRuntimeAgentChatBackend  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.staged_attachments import stage_attachment  # noqa: E402


CONTENT_MARKER = "TRACEUSB_LIVE_STAGED_ATTACHMENT_MARKER"
FINAL_MARKER = "TRACEUSB_LIVE_STAGED_IMPORT_OK"


class LiveStagedImportProbeError(RuntimeError):
    pass


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-LIVE-STAGED-{uuid4().hex[:8]}"


async def run_probe(runtime: RuntimePaths, *, case_id: str) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    create_case_workspace(
        runtime,
        case_id,
        "Live Runtime Staged Import Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    staged = stage_attachment(
        runtime,
        case_id,
        "synthetic-customer-note.log",
        BytesIO(f"{CONTENT_MARKER}\n".encode("utf-8")),
    )
    response = await CodexRuntimeAgentChatBackend().run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is a synthetic staged-attachment protocol probe. Do not infer or "
            "invent any attachment identity. Perform exactly these steps: "
            "(1) call staged_attachment_list exactly once with limit 20; "
            "(2) select the only returned status=staged handle and call "
            "evidence_import_staged exactly once with source_type generic_log; "
            f"(3) call evidence_search exactly once with query exactly {CONTENT_MARKER}; "
            f"(4) finish with marker {FINAL_MARKER}. Do not call any other tool."
        ),
    )
    context = response.get("runtime_context")
    calls = response.get("tool_calls")
    if type(context) is not dict or context.get("status") != "completed":
        raise LiveStagedImportProbeError("runtime_not_completed")
    if type(calls) is not list or any(
        type(call) is not dict or call.get("status") != "completed" for call in calls
    ):
        raise LiveStagedImportProbeError("tool_trace_invalid")
    names = [call.get("tool_name") for call in calls]
    if names != [
        "staged_attachment_list",
        "evidence_import_staged",
        "evidence_search",
    ]:
        raise LiveStagedImportProbeError("tool_sequence_invalid")
    if FINAL_MARKER not in str(response.get("assistant_message") or ""):
        raise LiveStagedImportProbeError("final_marker_missing")

    store = SQLiteRuntimeProjectionStore(runtime)
    aggregate = store.get_run(case_id, str(context["run_id"]))
    durable_by_name = {call.tool_name: call for call in aggregate.tool_calls}
    listed = store.get_runtime_outcome(
        case_id,
        durable_by_name["staged_attachment_list"].tool_call_id,
    )
    imported = store.get_runtime_outcome(
        case_id,
        durable_by_name["evidence_import_staged"].tool_call_id,
    )
    searched = store.get_runtime_outcome(
        case_id,
        durable_by_name["evidence_search"].tool_call_id,
    )
    if (
        listed is None
        or listed.details.get("content_type") != "staged_attachment_list"
        or len(listed.details.get("attachments", [])) != 1
        or listed.details["attachments"][0].get("attachment_id")
        != staged.attachment_id
        or "staged_abs_path" in json.dumps(listed.details)
        or "staged_rel_path" in json.dumps(listed.details)
    ):
        raise LiveStagedImportProbeError("attachment_list_outcome_invalid")
    if (
        imported is None
        or imported.details.get("content_type") != "staged_attachment_import"
        or imported.details.get("attachment", {}).get("attachment_id")
        != staged.attachment_id
        or imported.details.get("attachment", {}).get("status") != "imported"
        or len(imported.evidence_refs) != 1
        or len(imported.audit_refs) != 1
    ):
        raise LiveStagedImportProbeError("attachment_import_outcome_invalid")
    if (
        searched is None
        or searched.details.get("query") != CONTENT_MARKER
        or searched.details.get("total_matched_evidence") != 1
        or searched.evidence_refs != imported.evidence_refs
    ):
        raise LiveStagedImportProbeError("evidence_search_outcome_invalid")

    evidence = list_evidence(runtime, case_id)
    audits = list_audit_events(runtime, case_id)
    with create_session(safe_case_dir(runtime, case_id) / "case.db") as session:
        record = session.get(StagedAttachmentRecord, staged.attachment_id)
        if (
            record is None
            or record.status != "imported"
            or record.evidence_id != imported.evidence_refs[0]
            or record.import_audit_id != imported.audit_refs[0]
        ):
            raise LiveStagedImportProbeError("attachment_durable_linkage_invalid")
    if len(evidence) != 1 or evidence[0].get("evidence_id") != imported.evidence_refs[0]:
        raise LiveStagedImportProbeError("evidence_record_invalid")
    actions = [item.get("action_type") for item in audits]
    if (
        actions.count("agent.attachment.staged") != 1
        or actions.count("agent.evidence.imported_staged") != 1
    ):
        raise LiveStagedImportProbeError("attachment_audit_invalid")

    result = {
        "schema_version": "traceusb.live_runtime_staged_import_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": context["run_id"],
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "tool_names": names,
        "attachment_id": staged.attachment_id,
        "evidence_id": imported.evidence_refs[0],
        "attachment_list_path_free": True,
        "attachment_import_linkage_valid": True,
        "evidence_search_found_imported_content": True,
        "attachment_audits_present": True,
        "final_marker_observed": True,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise LiveStagedImportProbeError("secret_scan_failed")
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
            / "live-runtime-staged-import-v1.json"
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
                "schema_version": "traceusb.live_runtime_staged_import_probe.v1",
                "status": "failed",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "synthetic_input_only": True,
                "case_id": args.case_id,
                "failure_code": str(exc),
                "exception_type": type(exc).__name__,
            },
        )
        print("live_runtime_staged_import_status=failed")
        print(f"live_runtime_staged_import_failure={exc}")
        return 1
    _write_json(args.output, result)
    print("live_runtime_staged_import_status=pass")
    print(f"live_runtime_staged_import_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
