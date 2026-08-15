from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any

sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_final_report_export_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260727-PORTABLE-FINAL-REPORT-EXPORT"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run an offline deterministic Final Report DOCX/PDF Runtime Tool "
            "probe against a TraceUSB portable layout."
        )
    )
    parser.add_argument(
        "--home",
        default="dist/TraceUSB-portable",
        help="TraceUSB portable root directory.",
    )
    parser.add_argument(
        "--case-id",
        default=DEFAULT_CASE_ID,
        help="Fresh synthetic Case ID owned by this probe.",
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help="Keep the synthetic Case directory after the probe.",
    )
    parser.add_argument(
        "--skip-manifest-verify",
        action="store_true",
        help="Skip strict package-manifest verification before mutation.",
    )
    return parser


def _print_results(results: dict[str, Any]) -> None:
    for key, value in results.items():
        print(f"{key}={value}")


def main() -> int:
    args = build_parser().parse_args()
    home = Path(args.home).resolve()
    if not home.is_dir():
        raise FileNotFoundError(f"TraceUSB home not found: {home}")

    if not args.skip_manifest_verify:
        manifest = verify_package_manifest_before_smoke(home)
        if not manifest["manifest_verified"]:
            _print_results(manifest)
            return 1

    prepare_smoke_case_target(home, args.case_id)
    case_owned = True
    sys.path.insert(0, str(home / "backend"))

    results: dict[str, Any] = {
        "final_report_export_tool_boundary_exact_42": False,
        "final_report_export_docx_completed": False,
        "final_report_export_pdf_completed": False,
        "final_report_export_structured_outcomes_exact": False,
        "final_report_export_artifacts_hash_valid": False,
        "final_report_export_portable_paths_valid": False,
        "final_report_export_audit_authority_valid": False,
        "final_report_export_no_fact_side_effects": False,
        "final_report_export_synthetic_only": True,
    }
    try:
        from app.core.paths import RuntimePaths
        from app.services.agent_mcp_tools import AgentMcpToolBridge
        from app.services.agent_tools import run_agent_tool
        from app.services.case_read import (
            list_audit_events,
            list_commands,
            list_evidence,
            list_tasks,
            read_graph,
        )
        from app.services.investigation_tools import (
            DURABLE_TOOL_VERSION,
            InvestigationToolRegistry,
        )

        runtime = RuntimePaths.from_home(home)
        run_agent_tool(
            runtime,
            args.case_id,
            "scenario_load",
            {"scenario_id": "multi-hop-trace-002"},
        )
        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["final_report_export_tool_boundary_exact_42"] = (
            len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and "ioc_candidate_promote" in manifest_names
            and "final_report_export" in manifest_names
            and "timeline_read" in manifest_names
            and "traceability_read" in manifest_names
            and "windows_evtx_parse" in manifest_names
            and "customer_request_pack_generate" in manifest_names
            and "windows_persistence_collect" in manifest_names
        )

        graph_before = read_graph(runtime, args.case_id)
        tasks_before = list_tasks(runtime, args.case_id)
        commands_before = list_commands(runtime, args.case_id)
        evidence_before = list_evidence(runtime, args.case_id)
        audits_before = list_audit_events(runtime, args.case_id)

        structured: list[dict[str, Any]] = []
        artifacts = []
        for report_format, variant in (("docx", "full"), ("pdf", "brief")):
            arguments = registry.validate(
                "final_report_export",
                DURABLE_TOOL_VERSION,
                {"variant": variant, "format": report_format},
            )
            outcome = registry.execute(
                "final_report_export",
                DURABLE_TOOL_VERSION,
                args.case_id,
                arguments,
                runtime_tool_call_id=(
                    f"AGTC-PORTABLE-FINAL-REPORT-{report_format.upper()}"
                ),
            )
            structured.append(
                AgentMcpToolBridge.structured_outcome(
                    "final_report_export",
                    outcome,
                )
            )
            artifacts.extend(outcome.artifact_refs)

        by_format = {
            item["details"]["format"]: item
            for item in structured
        }
        results["final_report_export_docx_completed"] = (
            by_format["docx"]["status"] == "completed"
            and len(by_format["docx"]["artifact_refs"]) == 1
            and by_format["docx"]["artifact_refs"][0]["kind"]
            == "final_report_docx"
        )
        results["final_report_export_pdf_completed"] = (
            by_format["pdf"]["status"] == "completed"
            and len(by_format["pdf"]["artifact_refs"]) == 1
            and by_format["pdf"]["artifact_refs"][0]["kind"]
            == "final_report_pdf"
        )
        results["final_report_export_structured_outcomes_exact"] = all(
            item["details"].get("content_type") == "final_report_export"
            and item["details"].get("schema_version")
            == "traceusb.final_report.v2"
            and item["details"].get("draft") is True
            and item["details"].get("confirmed_fact") is False
            and item["evidence_ids"] == []
            and len(item["artifact_refs"]) == 1
            and len(item["audit_ids"]) == 1
            for item in structured
        )

        content_by_kind: dict[str, bytes] = {}
        path_checks = []
        hash_checks = []
        for artifact in artifacts:
            path = runtime.abs_from_rel(artifact.rel_path)
            content = path.read_bytes()
            content_by_kind[artifact.kind] = content
            path_checks.append(
                artifact.rel_path.startswith(
                    f"cases/{args.case_id}/reports/final-drafts/"
                )
            )
            hash_checks.append(
                sha256(content).hexdigest() == artifact.sha256
            )
        results["final_report_export_artifacts_hash_valid"] = (
            all(hash_checks)
            and content_by_kind["final_report_docx"].startswith(b"PK")
            and content_by_kind["final_report_pdf"].startswith(b"%PDF")
        )
        results["final_report_export_portable_paths_valid"] = all(path_checks)

        audits_after = list_audit_events(runtime, args.case_id)
        new_audits = audits_after[len(audits_before) :]
        expected_audit_ids = {
            audit_id
            for item in structured
            for audit_id in item["audit_ids"]
        }
        results["final_report_export_audit_authority_valid"] = (
            len(new_audits) == 2
            and {item["audit_id"] for item in new_audits}
            == expected_audit_ids
            and {item["action_type"] for item in new_audits}
            == {
                "report.final_draft_docx.saved",
                "report.final_draft_pdf.saved",
            }
        )
        results["final_report_export_no_fact_side_effects"] = (
            read_graph(runtime, args.case_id) == graph_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and list_commands(runtime, args.case_id) == commands_before
            and list_evidence(runtime, args.case_id) == evidence_before
        )

        required = [
            value
            for key, value in results.items()
            if key != "final_report_export_synthetic_only"
        ]
        results["final_report_export_portable_probe_pass"] = all(required)
        serialized = json.dumps(results, ensure_ascii=False, sort_keys=True)
        if "MiniMax_API_KEY=" in serialized:
            results["final_report_export_portable_probe_pass"] = False
        _print_results(results)
        return 0 if results["final_report_export_portable_probe_pass"] else 1
    finally:
        if case_owned and not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
