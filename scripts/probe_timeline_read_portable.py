from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any

sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_timeline_read_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260727-PORTABLE-TIMELINE-READ"
SYNTHETIC_SECRET = "timeline-secret-must-not-leak"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run an offline deterministic Runtime Evidence Timeline read probe "
            "against a TraceUSB portable layout."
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
        "timeline_read_tool_boundary_exact_42": False,
        "timeline_read_evidence_gate_fail_closed": False,
        "timeline_read_order_limit_and_refs_valid": False,
        "timeline_read_inclusive_window_valid": False,
        "timeline_read_zero_event_coverage_bounded": False,
        "timeline_read_projection_secret_path_raw_safe": False,
        "timeline_read_no_domain_side_effects": False,
        "timeline_read_synthetic_only": True,
    }
    tampered_path: Path | None = None
    original_bytes: bytes | None = None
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
        from app.services.log_import import import_pasted_text

        runtime = RuntimePaths.from_home(home)
        run_agent_tool(
            runtime,
            args.case_id,
            "scenario_load",
            {"scenario_id": "multi-hop-trace-002"},
        )
        secret_evidence = import_pasted_text(
            runtime,
            args.case_id,
            "offline synthetic timeline marker",
            "generic_log",
            f"{SYNTHETIC_SECRET}.log",
        )
        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["timeline_read_tool_boundary_exact_42"] = (
            len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and "ioc_candidate_promote" in manifest_names
            and "timeline_read" in manifest_names
            and "traceability_read" in manifest_names
            and "windows_evtx_parse" in manifest_names
            and "customer_request_pack_generate" in manifest_names
            and "windows_persistence_collect" in manifest_names
        )

        evidence_before = list_evidence(runtime, args.case_id)
        evidence_ids = [
            secret_evidence.evidence_id,
            next(
                item["evidence_id"]
                for item in evidence_before
                if item["evidence_id"] != secret_evidence.evidence_id
            ),
        ]
        graph_before = read_graph(runtime, args.case_id)
        tasks_before = list_tasks(runtime, args.case_id)
        commands_before = list_commands(runtime, args.case_id)
        audits_before = list_audit_events(runtime, args.case_id)

        arguments = registry.validate(
            "timeline_read",
            DURABLE_TOOL_VERSION,
            {
                "evidence_ids": evidence_ids,
                "source_types": ["evidence"],
                "order": "desc",
                "limit": 1,
            },
        )
        outcome = registry.execute(
            "timeline_read",
            DURABLE_TOOL_VERSION,
            args.case_id,
            arguments,
            runtime_tool_call_id="AGTC-PORTABLE-TIMELINE-READ",
            runtime_secret_values=(SYNTHETIC_SECRET,),
        )
        structured = AgentMcpToolBridge.structured_outcome(
            "timeline_read",
            outcome,
        )
        details = structured["details"]
        events = details["events"]
        results["timeline_read_order_limit_and_refs_valid"] = (
            structured["status"] == "completed"
            and structured["evidence_ids"] == sorted(evidence_ids)
            and details["order"] == "desc"
            and details["matched_event_count"] == 2
            and details["returned_event_count"] == 1
            and details["truncated"] is True
            and len(events) == 1
            and bool(events[0]["evidence_refs"])
            and set(events[0]["evidence_refs"]).issubset(set(evidence_ids))
        )

        selected_ts = events[0]["ts"]
        inclusive = registry.execute(
            "timeline_read",
            DURABLE_TOOL_VERSION,
            args.case_id,
            registry.validate(
                "timeline_read",
                DURABLE_TOOL_VERSION,
                {
                    "evidence_ids": evidence_ids,
                    "source_types": ["evidence"],
                    "start_time": selected_ts,
                    "end_time": selected_ts,
                    "order": "asc",
                    "limit": 100,
                },
            ),
            runtime_secret_values=(SYNTHETIC_SECRET,),
        )
        results["timeline_read_inclusive_window_valid"] = (
            inclusive.status.value == "completed"
            and inclusive.details["window_inclusive"] is True
            and inclusive.details["returned_event_count"] >= 1
            and all(
                item["ts"] == selected_ts
                for item in inclusive.details["events"]
            )
        )

        zero = registry.execute(
            "timeline_read",
            DURABLE_TOOL_VERSION,
            args.case_id,
            registry.validate(
                "timeline_read",
                DURABLE_TOOL_VERSION,
                {
                    "evidence_ids": evidence_ids,
                    "source_types": ["windows_event"],
                    "limit": 10,
                },
            ),
        )
        results["timeline_read_zero_event_coverage_bounded"] = (
            zero.status.value == "completed"
            and zero.details["matched_event_count"] == 0
            and zero.details["events"] == []
            and zero.details["coverage"]["negative_observation"] is True
            and zero.details["coverage"]["absence_not_proven"] is True
            and zero.details["confirmed_fact"] is False
        )

        serialized = json.dumps(
            [structured, inclusive.model_dump(mode="json"), zero.model_dump(mode="json")],
            ensure_ascii=False,
            sort_keys=True,
        )
        results["timeline_read_projection_secret_path_raw_safe"] = (
            SYNTHETIC_SECRET not in serialized
            and str(home) not in serialized
            and "abs_path" not in serialized
            and "stored_abs_path" not in serialized
            and "raw_message" not in serialized
            and "[secret]" in serialized
        )

        tampered_item = next(
            item
            for item in evidence_before
            if item["evidence_id"] == secret_evidence.evidence_id
        )
        tampered_path = runtime.abs_from_rel(tampered_item["stored_rel_path"])
        original_bytes = tampered_path.read_bytes()
        tampered_path.write_bytes(b"tampered portable timeline evidence")
        rejected = registry.execute(
            "timeline_read",
            DURABLE_TOOL_VERSION,
            args.case_id,
            registry.validate(
                "timeline_read",
                DURABLE_TOOL_VERSION,
                {"evidence_ids": [secret_evidence.evidence_id]},
            ),
            runtime_tool_call_id="AGTC-PORTABLE-TIMELINE-TAMPER",
        )
        results["timeline_read_evidence_gate_fail_closed"] = (
            rejected.status.value == "failed"
            and rejected.error_code == "timeline_evidence_invalid"
            and rejected.details["confirmed_fact"] is False
        )
        tampered_path.write_bytes(original_bytes)
        tampered_path = None
        original_bytes = None

        results["timeline_read_no_domain_side_effects"] = (
            read_graph(runtime, args.case_id) == graph_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and list_commands(runtime, args.case_id) == commands_before
            and list_evidence(runtime, args.case_id) == evidence_before
            and list_audit_events(runtime, args.case_id) == audits_before
        )

        required = [
            value
            for key, value in results.items()
            if key != "timeline_read_synthetic_only"
        ]
        results["timeline_read_portable_probe_pass"] = all(required)
        _print_results(results)
        return 0 if results["timeline_read_portable_probe_pass"] else 1
    finally:
        if tampered_path is not None and original_bytes is not None:
            tampered_path.write_bytes(original_bytes)
        if case_owned and not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
