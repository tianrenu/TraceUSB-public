from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sys
from typing import Any
from uuid import uuid4

sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_windows_evtx_runtime_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_native_evtx_smoke_fixture = _SMOKE.prepare_native_evtx_smoke_fixture
prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
timeline_has_event_level_entry_for_evidence = (
    _SMOKE.timeline_has_event_level_entry_for_evidence
)
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260727-PORTABLE-RUNTIME-EVTX"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-EVTX-PROBE"
SYNTHETIC_SECRET = "runtime-evtx-secret-must-not-leak"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run a Windows-only offline durable MCP Runtime native EVTX parse "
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


def _runtime_metadata(call_id: str) -> dict[str, Any]:
    return {
        "threadId": "thread-portable-runtime-evtx",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-runtime-evtx",
            "turn_id": "turn-portable-runtime-evtx",
        },
        "traceusb/runtimeCallId": call_id,
    }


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
        "runtime_evtx_windows_fixture_generated": False,
        "runtime_evtx_tool_boundary_exact_42": False,
        "runtime_evtx_real_fixed_converter_once": False,
        "runtime_evtx_durable_completed": False,
        "runtime_evtx_artifacts_valid": False,
        "runtime_evtx_audit_authority_valid": False,
        "runtime_evtx_timeline_projection_valid": False,
        "runtime_evtx_structured_authentication_v5": False,
        "runtime_evtx_authentication_status_semantics": False,
        "runtime_evtx_authentication_failure_bursts_v4": False,
        "runtime_evtx_authentication_failure_then_success_v5": False,
        "runtime_evtx_message_xml_auth_material_safe": False,
        "runtime_evtx_completed_replay_exact": False,
        "runtime_evtx_evidence_gate_fail_closed": False,
        "runtime_evtx_secret_path_raw_safe": False,
        "runtime_evtx_no_forbidden_domain_writes": False,
        "runtime_evtx_cleanup_owned_case": not args.keep_case,
        "runtime_evtx_synthetic_local_only": True,
    }
    tampered_path: Path | None = None
    original_bytes: bytes | None = None
    try:
        from app.application.agent_runtime import (
            TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
            TurnStarted,
        )
        from app.core.config import get_minimax_api_key_values
        from app.core.paths import RuntimePaths
        from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus
        from app.services.agent_mcp_sessions import AgentMcpSessionRegistry
        from app.services.agent_mcp_tools import (
            AgentMcpToolBridge,
            TraceUSBToolOutcomeV1,
        )
        from app.services.case_read import (
            list_audit_events,
            list_commands,
            list_evidence,
            list_tasks,
            read_graph,
        )
        from app.services.cases import create_case_workspace
        from app.services.evtx_events import (
            EVTX_CONVERTER_NAME,
            _run_get_winevent_converter,
        )
        from app.services.investigation_store import SQLiteRuntimeProjectionStore
        from app.services.investigation_tools import (
            InvestigationToolRegistry,
            _windows_evtx_authentication_model_details,
        )
        from app.services.log_import import import_evidence_path
        from app.services.runtime_event_projector import RuntimeEventProjector
        from app.services.timeline import build_case_timeline
        from app.services.windows_events import (
            analyze_windows_event_authentication_rows,
        )

        runtime = RuntimePaths.from_home(home)
        case = create_case_workspace(
            runtime,
            args.case_id,
            "Portable Runtime EVTX Probe",
            "TraceUSB Local Synthetic Lab",
        )
        fixture_path, fixture_status = prepare_native_evtx_smoke_fixture(
            case.case_dir_abs
        )
        results["runtime_evtx_windows_fixture_generated"] = (
            fixture_status == "generated"
            and fixture_path is not None
            and fixture_path.is_file()
            and fixture_path.stat().st_size > 0
        )
        if not results["runtime_evtx_windows_fixture_generated"]:
            results["runtime_evtx_fixture_status"] = fixture_status
            results["runtime_evtx_portable_probe_pass"] = False
            _print_results(results)
            return 1

        imported = import_evidence_path(
            runtime,
            args.case_id,
            fixture_path,
            "windows_event_log",
        )
        evidence_before = list_evidence(runtime, args.case_id)
        graph_before = read_graph(runtime, args.case_id)
        tasks_before = list_tasks(runtime, args.case_id)
        commands_before = list_commands(runtime, args.case_id)
        audits_before = list_audit_events(runtime, args.case_id)

        converter_calls: list[tuple[Path, int]] = []

        def observed_fixed_converter(
            evtx_path: Path,
            max_events: int,
        ):
            converter_calls.append((evtx_path, max_events))
            return _run_get_winevent_converter(evtx_path, max_events)

        registry = InvestigationToolRegistry(
            runtime,
            evtx_converter_runner=observed_fixed_converter,
        )
        manifest_names = [item.name for item in registry.manifest()]
        results["runtime_evtx_tool_boundary_exact_42"] = (
            manifest_names == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
            and len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and "ioc_candidate_promote" in manifest_names
            and "windows_evtx_parse" in manifest_names
            and "customer_request_pack_generate" in manifest_names
        )

        store = SQLiteRuntimeProjectionStore(runtime)
        run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=args.case_id,
                goal="Parse one current-Case native EVTX through durable MCP.",
            )
        )
        lease = store.acquire_runtime_owner(
            args.case_id,
            run.run_id,
            str(uuid4()),
            owner_observed_pid=os.getpid(),
        )
        projector = RuntimeEventProjector(
            runtime,
            store,
            registry,
            case_id=args.case_id,
            run_id=run.run_id,
            owner_instance_id=lease.owner_instance_id,
            owner_generation=lease.owner_generation,
            user_message="Parse the current-Case native EVTX Evidence.",
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-runtime-evtx",
                turn_id="turn-portable-runtime-evtx",
                status="inProgress",
            )
        )
        sessions = AgentMcpSessionRegistry()
        grant = sessions.issue(
            case_id=args.case_id,
            run_id=run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        bridge = AgentMcpToolBridge(
            runtime,
            sessions,
            tool_registry=registry,
            runtime_projector=projector,
        )
        arguments = {
            "evidence_id": imported.evidence_id,
            "max_events": 25,
        }
        metadata = _runtime_metadata("call-portable-runtime-evtx")
        first = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_evtx_parse",
            arguments=arguments,
            runtime_metadata=metadata,
        )
        structured = bridge.structured_outcome("windows_evtx_parse", first)
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(structured, ensure_ascii=False),
            strict=True,
        )
        audits_after_first = list_audit_events(runtime, args.case_id)
        files_after_first = {
            path.relative_to(case.case_dir_abs).as_posix(): (
                path.stat().st_size,
                sha256(path.read_bytes()).hexdigest(),
            )
            for path in case.case_dir_abs.rglob("*")
            if path.is_file()
        }

        results["runtime_evtx_real_fixed_converter_once"] = (
            len(converter_calls) == 1
            and converter_calls[0][1] == 25
            and converter_calls[0][0] == Path(imported.stored_abs_path)
        )
        results["runtime_evtx_durable_completed"] = (
            first.status is ToolCallStatus.COMPLETED
            and first.evidence_refs == [imported.evidence_id]
            and first.side_effects.writes_files is True
            and first.side_effects.writes_audit is True
            and first.side_effects.executes_command is True
            and first.details["confirmed_fact"] is False
            and first.details["timeline_projection_created"] is True
        )
        results["runtime_evtx_artifacts_valid"] = (
            len(first.artifact_refs) == 2
            and [item.kind for item in first.artifact_refs]
            == [
                "windows_evtx_converted_json",
                "windows_event_parsed_json",
            ]
            and all(
                runtime.abs_from_rel(item.rel_path).is_file()
                and sha256(runtime.abs_from_rel(item.rel_path).read_bytes()).hexdigest()
                == item.sha256
                for item in first.artifact_refs
            )
        )
        new_audits = audits_after_first[len(audits_before) :]
        results["runtime_evtx_audit_authority_valid"] = (
            len(first.audit_refs) == 2
            and len(set(first.audit_refs)) == 2
            and {item["audit_id"] for item in new_audits}
            == set(first.audit_refs)
            and {item["action_type"] for item in new_audits}
            == {
                "windows_events.evtx_converted",
                "windows_events.parsed",
            }
        )
        timeline = build_case_timeline(runtime, args.case_id)
        results["runtime_evtx_timeline_projection_valid"] = (
            first.details["event_count"] >= 1
            and timeline_has_event_level_entry_for_evidence(
                timeline,
                imported.evidence_id,
            )
        )
        authentication_analysis = first.details.get("authentication_analysis", {})
        extraction_status_counts = authentication_analysis.get(
            "extraction_status_counts",
            {},
        )
        results["runtime_evtx_structured_authentication_v5"] = (
            first.details.get("schema_version") == "traceusb.windows_evtx_parse.v5"
            and first.details.get("converter_name")
            == "windows_evtx_get_winevent_v2"
            and EVTX_CONVERTER_NAME == "windows_evtx_get_winevent_v2"
            and authentication_analysis.get("schema_version")
            == "traceusb.windows_evtx_authentication_projection.v4"
            and set(extraction_status_counts)
            == {"extracted", "missing", "failed", "unreported"}
            and sum(extraction_status_counts.values())
            == authentication_analysis.get("candidate_event_count")
            and isinstance(authentication_analysis.get("observations"), list)
            and authentication_analysis.get("confirmed_fact") is False
            and first.details.get("event_data_fields_closed") is True
        )
        synthetic_rows = [
                {
                    "TimeCreated": f"2026-08-15T00:0{index}:00Z",
                    "Id": 4625,
                    "ProviderName": "Microsoft-Windows-Security-Auditing",
                    "LogName": "Security",
                    "MachineName": "TRACEUSB-SYNTHETIC",
                    "EventData": {
                        "TargetUserName": "synthetic-status-user",
                        "IpAddress": "203.0.113.88",
                        "Status": "0xC000006D",
                        "SubStatus": "0",
                    },
                    "EventDataExtractionStatus": "extracted",
                    "Message": "forged semantic account_locked_out",
                }
                for index in range(3)
            ]
        synthetic_rows.append(
            {
                "TimeCreated": "2026-08-15T00:05:00Z",
                "Id": 4624,
                "ProviderName": "Microsoft-Windows-Security-Auditing",
                "LogName": "Security",
                "MachineName": "TRACEUSB-SYNTHETIC",
                "EventData": {
                    "TargetUserName": "synthetic-status-user",
                    "IpAddress": "203.0.113.88",
                },
                "EventDataExtractionStatus": "extracted",
            }
        )
        synthetic_authentication = analyze_windows_event_authentication_rows(
            synthetic_rows,
            case_id=args.case_id,
            evidence_id=imported.evidence_id,
            max_events=4,
        )
        synthetic_raw_observations = synthetic_authentication.get(
            "authentication_observations",
            [],
        )
        if synthetic_raw_observations:
            synthetic_raw_observations[0]["details"][
                "status_semantic"
            ] = "forged_status_semantic"
            synthetic_raw_observations[0]["details"][
                "sub_status_semantic"
            ] = "forged_sub_status_semantic"
        synthetic_authentication["authentication_failure_burst_analysis"] = {
            "candidate_count": 999,
            "candidates": [{"candidate_id": "FORGED-RUNTIME-BURST"}],
        }
        synthetic_authentication[
            "authentication_failure_then_success_analysis"
        ] = {
            "candidate_count": 999,
            "candidates": [
                {
                    "candidate_id": "FORGED-RUNTIME-TRANSITION",
                    "verdict": "credential_compromise",
                }
            ],
        }
        synthetic_projected = _windows_evtx_authentication_model_details(
            synthetic_authentication,
            (),
            allowed_evidence_id=imported.evidence_id,
        )
        synthetic_observation = next(
            iter(synthetic_projected.get("observations", [])),
            {},
        )
        synthetic_details = synthetic_observation["details"]
        results["runtime_evtx_authentication_status_semantics"] = (
            synthetic_projected.get("schema_version")
            == "traceusb.windows_evtx_authentication_projection.v4"
            and synthetic_details.get("status_semantic")
            == "bad_username_or_authentication_information"
            and synthetic_details.get("sub_status_semantic")
            == "no_additional_status"
            and "status_semantic"
            not in synthetic_observation.get("present_fields", [])
            and "sub_status_semantic"
            not in synthetic_observation.get("present_fields", [])
            and first.details.get("authentication_status_semantics_closed") is True
            and first.details.get(
                "authentication_status_semantics_server_recomputed"
            )
            is True
            and first.details.get(
                "authentication_status_semantics_not_credential_verdict"
            )
            is True
            and "forged_status_semantic" not in json.dumps(synthetic_projected)
            and "forged_sub_status_semantic"
            not in json.dumps(synthetic_projected)
        )
        synthetic_bursts = synthetic_projected.get(
            "authentication_failure_burst_analysis",
            {},
        )
        results["runtime_evtx_authentication_failure_bursts_v4"] = (
            synthetic_bursts.get("candidate_count") == 3
            and synthetic_bursts.get("returned_candidate_count") == 3
            and {
                item.get("group_type")
                for item in synthetic_bursts.get("candidates", [])
                if isinstance(item, dict)
            }
            == {"source_ip", "target_user", "source_ip_target_user"}
            and all(
                item.get("advisory") is True
                and item.get("confirmed_fact") is False
                for item in synthetic_bursts.get("candidates", [])
                if isinstance(item, dict)
            )
            and first.details.get("authentication_failure_bursts_bounded") is True
            and first.details.get(
                "authentication_failure_bursts_server_recomputed"
            )
            is True
            and first.details.get(
                "authentication_failure_bursts_not_attack_verdict"
            )
            is True
            and "FORGED-RUNTIME-BURST" not in json.dumps(synthetic_projected)
        )
        synthetic_transition = synthetic_projected.get(
            "authentication_failure_then_success_analysis",
            {},
        )
        transition_candidates = synthetic_transition.get("candidates", [])
        results["runtime_evtx_authentication_failure_then_success_v5"] = (
            synthetic_transition.get("schema_version")
            == "traceusb.windows_authentication_failure_then_success_candidates.v1"
            and synthetic_transition.get("candidate_count") == 1
            and synthetic_transition.get("returned_candidate_count") == 1
            and synthetic_transition.get("scan_complete") is True
            and len(transition_candidates) == 1
            and transition_candidates[0].get("target_computer")
            == "TRACEUSB-SYNTHETIC"
            and transition_candidates[0].get("source_ip") == "203.0.113.88"
            and transition_candidates[0].get("target_user")
            == "synthetic-status-user"
            and transition_candidates[0].get("failure_count") == 3
            and transition_candidates[0].get("lookback_duration_seconds") == 300
            and transition_candidates[0].get("advisory") is True
            and transition_candidates[0].get("confirmed_fact") is False
            and synthetic_projected.get(
                "authentication_failure_then_success_server_recomputed"
            )
            is True
            and synthetic_projected.get(
                "authentication_failure_then_success_not_credential_verdict"
            )
            is True
            and "FORGED-RUNTIME-TRANSITION"
            not in json.dumps(synthetic_projected)
            and "credential_compromise" not in json.dumps(synthetic_projected)
        )
        runtime_evtx_details_json = json.dumps(
            first.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        results["runtime_evtx_message_xml_auth_material_safe"] = (
            first.details.get("message_not_parsed_for_authentication") is True
            and first.details.get("raw_xml_not_returned") is True
            and first.details.get(
                "passwords_and_authentication_material_not_returned"
            )
            is True
            and "<Event" not in runtime_evtx_details_json
            and "xmlns=" not in runtime_evtx_details_json
            and '"password":' not in runtime_evtx_details_json
            and '"hash":' not in runtime_evtx_details_json
            and '"token":' not in runtime_evtx_details_json
            and '"sid":' not in runtime_evtx_details_json
        )

        replay = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_evtx_parse",
            arguments=arguments,
            runtime_metadata=metadata,
        )
        files_after_replay = {
            path.relative_to(case.case_dir_abs).as_posix(): (
                path.stat().st_size,
                sha256(path.read_bytes()).hexdigest(),
            )
            for path in case.case_dir_abs.rglob("*")
            if path.is_file()
        }
        durable = store.get_run(args.case_id, run.run_id)
        results["runtime_evtx_completed_replay_exact"] = (
            replay == first
            and len(converter_calls) == 1
            and list_audit_events(runtime, args.case_id) == audits_after_first
            and files_after_replay == files_after_first
            and len(durable.tool_calls) == 1
            and durable.tool_calls[0].attempt_no == 1
            and durable.tool_calls[0].status is ToolCallStatus.COMPLETED
        )

        source_record = next(
            item
            for item in evidence_before
            if item["evidence_id"] == imported.evidence_id
        )
        tampered_path = runtime.abs_from_rel(source_record["stored_rel_path"])
        original_bytes = tampered_path.read_bytes()
        tampered_path.write_bytes(b"tampered portable runtime EVTX")
        rejected = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_evtx_parse",
            arguments=arguments,
            runtime_metadata=_runtime_metadata("call-portable-runtime-evtx-tamper"),
        )
        results["runtime_evtx_evidence_gate_fail_closed"] = (
            rejected.status is ToolCallStatus.FAILED
            and rejected.error_code == "windows_evtx_evidence_invalid"
            and rejected.details["process_created"] is False
            and len(converter_calls) == 1
        )
        tampered_path.write_bytes(original_bytes)
        tampered_path = None
        original_bytes = None

        serialized = json.dumps(structured, ensure_ascii=False, sort_keys=True)
        known_secrets = (
            grant.capability,
            SYNTHETIC_SECRET,
            *get_minimax_api_key_values(runtime.config_dir),
        )
        results["runtime_evtx_secret_path_raw_safe"] = (
            not any(value and value in serialized for value in known_secrets)
            and str(home) not in serialized
            and "Message" not in serialized
            and "RecordId" not in serialized
            and "MachineName" not in serialized
            and "Get-WinEvent" not in serialized
            and "PowerShell" not in serialized
            and "stdout" not in serialized
            and "stderr" not in serialized
            and "source_abs_path" not in serialized
        )
        results["runtime_evtx_no_forbidden_domain_writes"] = (
            list_evidence(runtime, args.case_id) == evidence_before
            and read_graph(runtime, args.case_id) == graph_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and list_commands(runtime, args.case_id) == commands_before
        )

        required = [
            value
            for key, value in results.items()
            if key
            not in {
                "runtime_evtx_synthetic_local_only",
                "runtime_evtx_cleanup_owned_case",
            }
        ]
        results["runtime_evtx_portable_probe_pass"] = all(required)
        _print_results(results)
        return 0 if results["runtime_evtx_portable_probe_pass"] else 1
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
