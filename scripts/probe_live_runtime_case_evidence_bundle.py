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
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.db.models import AuditEventRecord  # noqa: E402
from app.db.session import create_session  # noqa: E402
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402
from app.services.case_read import (  # noqa: E402
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_runtime_agent_chat import (  # noqa: E402
    CodexRuntimeAgentChatBackend,
)
from app.services.investigation_store import (  # noqa: E402
    SQLiteRuntimeProjectionStore,
)
from app.services.log_import import import_evidence_path  # noqa: E402


CONTENT_MARKER = "TRACEUSB_LIVE_BUNDLE_RAW_EVIDENCE_MARKER"
FINAL_MARKER = "TRACEUSB_LIVE_CASE_EVIDENCE_BUNDLE_OK"
EXPECTED_ARTIFACT_KINDS = [
    "case_evidence_bundle_manifest_json",
    "case_evidence_bundle_manifest_md",
    "case_evidence_bundle_zip",
]


class LiveCaseEvidenceBundleProbeError(RuntimeError):
    pass


def _new_case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-LIVE-BUNDLE-{uuid4().hex[:8]}"


async def run_probe(runtime: RuntimePaths, *, case_id: str) -> dict[str, Any]:
    component = resolve_agent_runtime_component(runtime)
    workspace = create_case_workspace(
        runtime,
        case_id,
        "Live Runtime Case Evidence Bundle Synthetic Probe",
        "TraceUSB Synthetic Lab",
    )
    source_path = workspace.case_dir_abs / "imports" / "synthetic-bundle-source.log"
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_text(f"{CONTENT_MARKER}\n", encoding="utf-8")
    imported = import_evidence_path(runtime, case_id, source_path, "generic_log")

    evidence_before = list_evidence(runtime, case_id)
    commands_before = list_commands(runtime, case_id)
    tasks_before = list_tasks(runtime, case_id)
    graph_before = read_graph(runtime, case_id)
    audits_before = list_audit_events(runtime, case_id)

    response = await CodexRuntimeAgentChatBackend().run_turn(
        runtime,
        case_id=case_id,
        user_message=(
            "This is a synthetic Case Evidence Bundle protocol probe. Call "
            "case_evidence_bundle_generate exactly once with an empty object. Do not "
            "call any other tool. Treat Raw Evidence as manifest-only metadata, do not "
            "claim the bundle creates new Evidence authority or a confirmed fact, and "
            f"finish with marker {FINAL_MARKER}."
        ),
    )
    context = response.get("runtime_context")
    calls = response.get("tool_calls")
    if type(context) is not dict or context.get("status") != "completed":
        raise LiveCaseEvidenceBundleProbeError("runtime_not_completed")
    if (
        type(calls) is not list
        or len(calls) != 1
        or calls[0].get("tool_name") != "case_evidence_bundle_generate"
        or calls[0].get("status") != "completed"
    ):
        raise LiveCaseEvidenceBundleProbeError("tool_trace_invalid")
    if FINAL_MARKER not in str(response.get("assistant_message") or ""):
        raise LiveCaseEvidenceBundleProbeError("final_marker_missing")
    if (
        len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) != 20
        or TRACEUSB_DOMAIN_MCP_TOOL_ORDER[10]
        != "case_evidence_bundle_generate"
    ):
        raise LiveCaseEvidenceBundleProbeError("exact_20_tool_manifest_invalid")

    store = SQLiteRuntimeProjectionStore(runtime)
    aggregate = store.get_run(case_id, str(context["run_id"]))
    if (
        len(aggregate.tool_calls) != 1
        or aggregate.tool_calls[0].tool_name
        != "case_evidence_bundle_generate"
    ):
        raise LiveCaseEvidenceBundleProbeError("durable_tool_trace_invalid")
    outcome = store.get_runtime_outcome(
        case_id,
        aggregate.tool_calls[0].tool_call_id,
    )
    if (
        outcome is None
        or outcome.status.value != "completed"
        or outcome.details.get("content_type") != "case_evidence_bundle"
        or outcome.details.get("schema_version")
        != "traceusb.case_evidence_bundle.v1"
        or outcome.details.get("confirmed_fact") is not False
        or outcome.evidence_refs != []
        or len(outcome.audit_refs) != 1
        or [item.kind for item in outcome.artifact_refs]
        != EXPECTED_ARTIFACT_KINDS
    ):
        raise LiveCaseEvidenceBundleProbeError("bundle_outcome_invalid")
    serialized_outcome = outcome.model_dump_json()
    if (
        str(runtime.traceusb_home) in serialized_outcome
        or "source_abs_path" in serialized_outcome
        or '"items"' in serialized_outcome
    ):
        raise LiveCaseEvidenceBundleProbeError("bundle_outcome_unbounded")

    bundle_id = outcome.details.get("bundle_id")
    artifacts = {item.kind: item for item in outcome.artifact_refs}
    if not isinstance(bundle_id, str) or not bundle_id.startswith("BUNDLE-"):
        raise LiveCaseEvidenceBundleProbeError("bundle_id_invalid")
    for artifact in outcome.artifact_refs:
        path = runtime.abs_from_rel(artifact.rel_path)
        if (
            not artifact.rel_path.startswith(
                f"cases/{case_id}/exports/bundles/{bundle_id}/"
            )
            or not path.is_file()
            or sha256(path.read_bytes()).hexdigest() != artifact.sha256
        ):
            raise LiveCaseEvidenceBundleProbeError("bundle_artifact_invalid")

    manifest = json.loads(
        runtime.abs_from_rel(
            artifacts["case_evidence_bundle_manifest_json"].rel_path
        ).read_text(encoding="utf-8")
    )
    items = manifest.get("items", [])
    copied_items = [
        item
        for item in items
        if isinstance(item, dict) and item.get("inclusion") == "copied"
    ]
    manifest_only_items = [
        item
        for item in items
        if isinstance(item, dict)
        and item.get("inclusion") == "manifest_only"
    ]
    if (
        len(evidence_before) != 1
        or evidence_before[0].get("evidence_id") != imported.evidence_id
        or len(manifest_only_items) != 1
        or manifest_only_items[0].get("category") != "raw_evidence"
        or manifest_only_items[0].get("evidence_ids") != [imported.evidence_id]
        or manifest_only_items[0].get("bundle_rel_path") != ""
        or outcome.details.get("manifest_only_count") != 1
        or outcome.details.get("evidence_manifest_summary")
        != {
            "total_count": 1,
            "raw_evidence_manifest_only": True,
        }
    ):
        raise LiveCaseEvidenceBundleProbeError("manifest_only_boundary_invalid")

    with ZipFile(
        runtime.abs_from_rel(
            artifacts["case_evidence_bundle_zip"].rel_path
        ),
        "r",
    ) as archive:
        zip_names = set(archive.namelist())
    expected_zip_names = {
        "manifest.json",
        "manifest.md",
        *(
            str(item.get("bundle_rel_path"))
            for item in copied_items
            if item.get("bundle_rel_path")
        ),
    }
    if (
        zip_names != expected_zip_names
        or any(name.startswith("artifacts/evidence/") for name in zip_names)
    ):
        raise LiveCaseEvidenceBundleProbeError("zip_members_invalid")

    evidence_after = list_evidence(runtime, case_id)
    commands_after = list_commands(runtime, case_id)
    tasks_after = list_tasks(runtime, case_id)
    graph_after = read_graph(runtime, case_id)
    audits_after = list_audit_events(runtime, case_id)
    with create_session(workspace.case_dir_abs / "case.db") as session:
        bundle_audit = session.get(AuditEventRecord, outcome.audit_refs[0])
    audit_details = (
        json.loads(bundle_audit.details_json)
        if bundle_audit is not None and bundle_audit.details_json
        else {}
    )
    if (
        bundle_audit is None
        or bundle_audit.action_type != "export.bundle.saved"
        or bundle_audit.case_id != case_id
        or audit_details.get("bundle_id") != bundle_id
        or sum(
            item.get("action_type") == "export.bundle.saved"
            for item in audits_after
        )
        - sum(
            item.get("action_type") == "export.bundle.saved"
            for item in audits_before
        )
        != 1
    ):
        raise LiveCaseEvidenceBundleProbeError("bundle_audit_invalid")
    if (
        evidence_after != evidence_before
        or commands_after != commands_before
        or tasks_after != tasks_before
        or graph_after != graph_before
    ):
        raise LiveCaseEvidenceBundleProbeError("bundle_fact_side_effect_invalid")

    result = {
        "schema_version": "traceusb.live_runtime_case_evidence_bundle_probe.v1",
        "status": "pass",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "case_id": case_id,
        "run_id": context["run_id"],
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "domain_tool_manifest_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "tool_names": ["case_evidence_bundle_generate"],
        "bundle_id": bundle_id,
        "artifact_kinds": EXPECTED_ARTIFACT_KINDS,
        "artifact_hashes_valid": True,
        "manifest_only_raw_evidence": True,
        "zip_members_exact": True,
        "bundle_audit_present": True,
        "no_fact_side_effects": True,
        "confirmed_fact": False,
        "final_marker_observed": True,
        "secret_scan_passed": True,
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
    if "MiniMax_API_KEY" in serialized or any(
        secret in serialized for secret in secrets
    ):
        raise LiveCaseEvidenceBundleProbeError("secret_scan_failed")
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
            / "live-runtime-case-evidence-bundle-v1.json"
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
                    "traceusb.live_runtime_case_evidence_bundle_probe.v1"
                ),
                "status": "failed",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "synthetic_input_only": True,
                "case_id": args.case_id,
                "failure_code": str(exc),
                "exception_type": type(exc).__name__,
            },
        )
        print("live_runtime_case_evidence_bundle_status=failed")
        print(f"live_runtime_case_evidence_bundle_failure={exc}")
        return 1
    _write_json(args.output, result)
    print("live_runtime_case_evidence_bundle_status=pass")
    print(f"live_runtime_case_evidence_bundle_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
