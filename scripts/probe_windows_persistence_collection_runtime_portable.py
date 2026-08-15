from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any
from uuid import uuid4


sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_windows_persistence_runtime_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260729-PORTABLE-WINDOWS-PERSISTENCE"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-WINDOWS-PERSISTENCE-PROBE"
SYNTHETIC_SECRET = "windows-persistence-probe-secret-must-not-leak"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run a Windows-only durable MCP Runtime persistence-collection probe "
            "against a TraceUSB source or packaged home."
        )
    )
    parser.add_argument(
        "--home",
        default="dist/TraceUSB-portable",
        help="TraceUSB source or portable root directory.",
    )
    parser.add_argument(
        "--case-id",
        default=DEFAULT_CASE_ID,
        help="Fresh local Case ID owned by this probe.",
    )
    parser.add_argument(
        "--backend-root",
        default=None,
        help=(
            "Optional backend directory for a source-tree probe. Defaults to "
            "<home>/backend for a packaged probe."
        ),
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help=(
            "Keep the local Case, including real persistence snapshot data. The "
            "default removes it after verification."
        ),
    )
    parser.add_argument(
        "--skip-manifest-verify",
        action="store_true",
        help="Skip strict package-manifest verification for a source-tree probe.",
    )
    return parser


def _print_results(results: dict[str, Any]) -> None:
    for key, value in results.items():
        print(f"{key}={value}")


def _runtime_metadata(call_id: str) -> dict[str, Any]:
    return {
        "threadId": "thread-portable-windows-persistence",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-windows-persistence",
            "turn_id": "turn-portable-windows-persistence",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _file_fingerprints(root: Path) -> dict[str, tuple[int, str]]:
    return {
        path.relative_to(root).as_posix(): (
            path.stat().st_size,
            sha256(path.read_bytes()).hexdigest(),
        )
        for path in root.rglob("*")
        if path.is_file()
    }


def _is_case_file(
    runtime: Any,
    case_dir: Path,
    rel_path: str,
    expected_sha256: str,
    expected_size: int,
) -> bool:
    try:
        path = runtime.abs_from_rel(rel_path)
        path.relative_to(case_dir)
    except (OSError, RuntimeError, ValueError):
        return False
    return (
        path.is_file()
        and path.stat().st_size == expected_size
        and sha256(path.read_bytes()).hexdigest() == expected_sha256
    )


def main() -> int:
    args = build_parser().parse_args()
    home = Path(args.home).resolve()
    if not home.is_dir():
        raise FileNotFoundError(f"TraceUSB home not found: {home}")
    backend_root = (
        Path(args.backend_root).resolve()
        if args.backend_root
        else home / "backend"
    )
    if not backend_root.joinpath("app").is_dir():
        raise FileNotFoundError(f"TraceUSB backend not found: {backend_root}")

    if not args.skip_manifest_verify:
        manifest = verify_package_manifest_before_smoke(home)
        if not manifest["manifest_verified"]:
            _print_results(manifest)
            return 1

    prepare_smoke_case_target(home, args.case_id)
    case_owned = True
    sys.path.insert(0, str(backend_root))

    results: dict[str, Any] = {
        "windows_persistence_probe_windows": os.name == "nt",
        "windows_persistence_tool_boundary_exact_42": False,
        "windows_persistence_actual_fixed_collectors_once": False,
        "windows_persistence_durable_completed": False,
        "windows_persistence_four_command_chains_valid": False,
        "windows_persistence_derived_evidence_valid": False,
        "windows_persistence_analyzer_consumption_valid": False,
        "windows_persistence_partial_semantics_valid": False,
        "windows_persistence_completed_replay_exact": False,
        "windows_persistence_tamper_fail_closed": False,
        "windows_persistence_cancel_unknown_semantics": False,
        "windows_persistence_projection_secret_path_raw_safe": False,
        "windows_persistence_no_forbidden_fact_or_domain_writes": False,
        "windows_persistence_cleanup_owned_case": not args.keep_case,
        "windows_persistence_local_host_data_not_exported": True,
    }
    if os.name != "nt":
        results["windows_persistence_portable_probe_pass"] = False
        _print_results(results)
        return 1

    original_key = os.environ.get("MiniMax_API_KEY")
    os.environ["MiniMax_API_KEY"] = SYNTHETIC_SECRET
    tampered_path: Path | None = None
    tampered_bytes: bytes | None = None
    original_collect = None
    try:
        from app.application.agent_runtime import (
            TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
            TurnStarted,
        )
        from app.core.config import get_minimax_api_key_values
        from app.core.paths import RuntimePaths
        from app.domain.investigation_runs import (
            CreateRuntimeRun,
            ToolCallStatus,
            ToolOutcome,
        )
        from app.services import investigation_tools as investigation_tools_module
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
        from app.services.command_executor import execute_command
        from app.services.evidence_gate import EvidenceGate
        from app.services.investigation_store import SQLiteRuntimeProjectionStore
        from app.services.investigation_tools import InvestigationToolRegistry
        from app.services.runtime_event_projector import RuntimeEventProjector
        from app.services.windows_persistence_collection import (
            WindowsPersistenceCollectionOutcomeUnknown,
        )
        from app.services.windows_persistence_collection_profile import (
            WINDOWS_PERSISTENCE_COLLECTOR_PROFILES,
        )

        runtime = RuntimePaths.from_home(home)
        case = create_case_workspace(
            runtime,
            args.case_id,
            "Portable Windows Persistence Collection Probe",
            "TraceUSB Local Authorized Host",
        )
        graph_before = read_graph(runtime, args.case_id)
        tasks_before = list_tasks(runtime, args.case_id)

        runner_mode = {"value": "actual"}
        runner_calls: list[dict[str, str]] = []

        def observed_runner(**kwargs):
            profile = next(
                item
                for item in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES
                if item.command_text == kwargs["command_text"]
            )
            runner_calls.append(
                {
                    "mode": runner_mode["value"],
                    "collector": profile.collector,
                    "command_id": kwargs["command_id"],
                }
            )
            if (
                runner_mode["value"] == "partial"
                and profile.collector == "wmi_persistence"
            ):
                raise RuntimeError(
                    "synthetic pre-start WMI persistence collector failure"
                )
            return execute_command(**kwargs)

        registry = InvestigationToolRegistry(
            runtime,
            windows_host_command_runner=observed_runner,
        )
        manifest_names = [item.name for item in registry.manifest()]
        results["windows_persistence_tool_boundary_exact_42"] = (
            manifest_names == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
            and len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and manifest_names[-6:]
            == [
                "windows_host_collect",
                "windows_persistence_collect",
                "windows_authenticode_analyze",
                "image_ocr_analyze",
                "registry_hive_analyze",
                "yara_x_scan",
            ]
        )

        store = SQLiteRuntimeProjectionStore(runtime)
        run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=args.case_id,
                goal=(
                    "Collect and consume a fixed local Windows persistence snapshot "
                    "through the durable MCP Runtime."
                ),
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
            user_message="Collect the current Windows persistence snapshot.",
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-windows-persistence",
                turn_id="turn-portable-windows-persistence",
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

        full_metadata = _runtime_metadata(
            "call-portable-windows-persistence-full"
        )
        first = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_persistence_collect",
            arguments={},
            runtime_metadata=full_metadata,
        )
        structured = bridge.structured_outcome("windows_persistence_collect", first)
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(structured, ensure_ascii=False),
            strict=True,
        )
        aggregate_after_first = store.get_run(args.case_id, run.run_id)
        full_call = next(
            item
            for item in aggregate_after_first.tool_calls
            if item.tool_name == "windows_persistence_collect"
        )
        commands_after_first = list_commands(runtime, args.case_id)
        evidence_after_first = list_evidence(runtime, args.case_id)
        audits_after_first = list_audit_events(runtime, args.case_id)
        files_after_first = _file_fingerprints(case.case_dir_abs)

        results["windows_persistence_actual_fixed_collectors_once"] = (
            [item["collector"] for item in runner_calls]
            == [item.collector for item in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES]
            and all(item["mode"] == "actual" for item in runner_calls)
        )
        results["windows_persistence_durable_completed"] = (
            first.status is ToolCallStatus.COMPLETED
            and full_call.status is ToolCallStatus.COMPLETED
            and first.details["collection_status"] == "completed"
            and first.details["coverage"]["completed_collectors"] == 4
            and first.details["coverage"]["failed_collectors"] == 0
            and len(first.details["sections"]) == 4
            and first.side_effects.writes_case_db is True
            and first.side_effects.writes_files is True
            and first.side_effects.writes_audit is True
            and first.side_effects.executes_command is True
        )

        command_evidence = {
            item["evidence_id"]: item
            for item in evidence_after_first
            if item["source_type"] == "command_output"
        }
        command_audits = {
            item["target"]: item
            for item in audits_after_first
            if item["action_type"] == "command.finished"
        }
        audit_log_text = (case.case_dir_abs / "audit.log").read_text(
            encoding="utf-8",
            errors="strict",
        )
        gate = EvidenceGate(runtime)
        command_chains_valid = len(commands_after_first) == 4
        for command in commands_after_first:
            evidence = command_evidence.get(command["evidence_id"])
            audit = command_audits.get(command["command_id"])
            gated = gate.evaluate(
                args.case_id,
                full_call.tool_call_id,
                ToolOutcome(
                    status=ToolCallStatus.COMPLETED,
                    evidence_refs=[command["evidence_id"]],
                ),
            )
            command_chains_valid = command_chains_valid and (
                command["generated_by"] == "windows_persistence_collection"
                and command["prompt_context_id"] == full_call.tool_call_id
                and command["exit_code"] == 0
                and evidence is not None
                and evidence["related_command_id"] == command["command_id"]
                and evidence["sha256"] == command["output_sha256"]
                and audit is not None
                and audit["details"]["evidence_id"] == command["evidence_id"]
                and audit["details"]["output_sha256"]
                == command["output_sha256"]
                and audit["details"]["prompt_context_id"]
                == full_call.tool_call_id
                and gated.warnings == []
                and gated.evidence_refs == [command["evidence_id"]]
                and f'"audit_id":"{audit["audit_id"]}"' in audit_log_text
            )
        results["windows_persistence_four_command_chains_valid"] = (
            command_chains_valid
            and len(command_evidence) == 4
            and len(command_audits) == 4
            and len(first.audit_refs) == 5
        )

        derived_by_source = {
            item["source_type"]: item
            for item in evidence_after_first
            if item["source_type"] != "command_output"
        }
        expected_derived_sources = {
            "windows_scheduled_tasks",
            "windows_startup_commands",
            "windows_run_keys",
            "windows_wmi_persistence",
            "windows_persistence_collection_manifest",
        }
        collection_audit = next(
            (
                item
                for item in audits_after_first
                if item["action_type"] == "windows_persistence_collection.completed"
            ),
            None,
        )
        results["windows_persistence_derived_evidence_valid"] = (
            set(derived_by_source) == expected_derived_sources
            and len(first.artifact_refs) == 5
            and all(
                _is_case_file(
                    runtime,
                    case.case_dir_abs,
                    item["stored_rel_path"],
                    item["sha256"],
                    item["size"],
                )
                for item in derived_by_source.values()
            )
            and collection_audit is not None
            and collection_audit["target"] == first.details["collection_id"]
            and collection_audit["details"]["run_id"] == run.run_id
            and collection_audit["details"]["source_tool_call_id"]
            == full_call.tool_call_id
            and collection_audit["details"]["confirmed_fact"] is False
        )

        replay = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_persistence_collect",
            arguments={},
            runtime_metadata=full_metadata,
        )
        results["windows_persistence_completed_replay_exact"] = (
            replay == first
            and len(runner_calls) == 4
            and list_commands(runtime, args.case_id) == commands_after_first
            and list_evidence(runtime, args.case_id) == evidence_after_first
            and list_audit_events(runtime, args.case_id) == audits_after_first
            and _file_fingerprints(case.case_dir_abs) == files_after_first
        )

        persistence_evidence_ids = [
            derived_by_source[source_type]["evidence_id"]
            for source_type in (
                "windows_scheduled_tasks",
                "windows_startup_commands",
                "windows_run_keys",
                "windows_wmi_persistence",
            )
        ]
        persistence = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="persistence_analyze",
            arguments={
                "evidence_ids": persistence_evidence_ids,
                "indicator_hints": [],
            },
            runtime_metadata=_runtime_metadata(
                "call-portable-windows-persistence-analyze"
            ),
        )
        results["windows_persistence_analyzer_status"] = persistence.status.value
        results["windows_persistence_analyzer_error_code"] = persistence.error_code
        analyzer_schema_valid = (
            persistence.details["schema_version"]
            == "traceusb.persistence_analysis.v1"
        )
        analyzer_evidence_scope_valid = (
            sorted(persistence.evidence_refs) == sorted(persistence_evidence_ids)
        )
        analyzer_no_raw_valid = (
            persistence.details["raw_records_not_returned"] is True
        )
        analyzer_query_hint_valid = (
            persistence.details["indicator_values_are_query_hints"] is True
        )
        analyzer_read_only_valid = not any(
            persistence.side_effects.model_dump().values()
        )
        results["windows_persistence_analyzer_consumption_valid"] = (
            persistence.status is ToolCallStatus.COMPLETED
            and analyzer_schema_valid
            and analyzer_evidence_scope_valid
            and analyzer_no_raw_valid
            and analyzer_query_hint_valid
            and analyzer_read_only_valid
        )

        runner_mode["value"] = "partial"
        partial_commands_before = list_commands(runtime, args.case_id)
        partial = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_persistence_collect",
            arguments={},
            runtime_metadata=_runtime_metadata(
                "call-portable-windows-persistence-partial"
            ),
        )
        partial_sections = {
            item["collector"]: item for item in partial.details["sections"]
        }
        results["windows_persistence_partial_semantics_valid"] = (
            partial.status is ToolCallStatus.COMPLETED
            and partial.details["collection_status"] == "partial"
            and partial.details["coverage"]["completed_collectors"] == 3
            and partial.details["coverage"]["failed_collectors"] == 1
            and partial_sections["wmi_persistence"]["status"] == "failed"
            and partial_sections["wmi_persistence"]["error_code"]
            == "collector_start_failed"
            and partial_sections["wmi_persistence"]["evidence_id"] == ""
            and len(list_commands(runtime, args.case_id))
            == len(partial_commands_before) + 3
            and partial.details["confirmed_fact"] is False
        )
        runner_mode["value"] = "actual"

        wmi_path = runtime.abs_from_rel(
            derived_by_source["windows_wmi_persistence"]["stored_rel_path"]
        )
        tampered_path = wmi_path
        tampered_bytes = wmi_path.read_bytes()
        wmi_path.write_bytes(tampered_bytes + b"\n")
        commands_before_tamper_check = list_commands(runtime, args.case_id)
        tampered = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="persistence_analyze",
            arguments={
                "evidence_ids": persistence_evidence_ids,
                "indicator_hints": [],
            },
            runtime_metadata=_runtime_metadata(
                "call-portable-windows-persistence-tamper"
            ),
        )
        results["windows_persistence_tamper_status"] = tampered.status.value
        results["windows_persistence_tamper_error_code"] = tampered.error_code
        results["windows_persistence_tamper_fail_closed"] = (
            tampered.status is ToolCallStatus.FAILED
            and tampered.error_code == "persistence_evidence_invalid"
            and list_commands(runtime, args.case_id)
            == commands_before_tamper_check
        )
        wmi_path.write_bytes(tampered_bytes)
        tampered_path = None
        tampered_bytes = None

        serialized = json.dumps(structured, ensure_ascii=False, sort_keys=True)
        known_secrets = (
            grant.capability,
            SYNTHETIC_SECRET,
            *get_minimax_api_key_values(runtime.config_dir),
        )
        results["windows_persistence_projection_secret_path_raw_safe"] = (
            not any(value and value in serialized for value in known_secrets)
            and str(home) not in serialized
            and "Get-ScheduledTask" not in serialized
            and "Get-CimInstance" not in serialized
            and "TaskName" not in serialized
            and "KeyPath" not in serialized
            and "UserSID" not in serialized
            and "RunAsUser" not in serialized
            and "ExecutablePath" not in serialized
            and "CommandLineTemplate" not in serialized
            and "ScriptText" not in serialized
            and "stdout_abs_path" not in serialized
            and "stderr_abs_path" not in serialized
        )
        results["windows_persistence_no_forbidden_fact_or_domain_writes"] = (
            first.details["advisory_only"] is True
            and first.details["confirmed_fact"] is False
            and first.details["malware_confirmed"] is False
            and first.details["incident_attribution"] is False
            and first.details["host_compromise_confirmed"] is False
            and persistence.details["indicator_values_are_query_hints"] is True
            and read_graph(runtime, args.case_id) == graph_before
            and list_tasks(runtime, args.case_id) == tasks_before
        )

        original_collect = investigation_tools_module.collect_windows_persistence
        cancel_started = threading.Event()
        cancel_outcomes: list[Any] = []
        cancel_errors: list[str] = []

        def cancellable_collect(*_args, **kwargs):
            cancellation = kwargs.get("cancellation")
            if cancellation is None:
                raise RuntimeError("Cancellation authority was not supplied.")
            cancel_started.set()
            if not cancellation.wait(timeout=30):
                raise RuntimeError("Cancellation signal was not observed.")
            raise WindowsPersistenceCollectionOutcomeUnknown(
                "Synthetic packaged cancellation after collection start.",
                {
                    "schema_version": "traceusb.windows_persistence_collection.v1",
                    "collection_id": "WPC-PROBE-CANCEL",
                    "collection_status": "failed",
                    "sections": [],
                    "advisory_only": True,
                    "confirmed_fact": False,
                },
            )

        investigation_tools_module.collect_windows_persistence = cancellable_collect

        def run_cancelled_tool() -> None:
            try:
                cancel_outcomes.append(
                    bridge.call_tool(
                        grant.capability,
                        runtime_instance_id=RUNTIME_INSTANCE_ID,
                        tool_name="windows_persistence_collect",
                        arguments={},
                        runtime_metadata=_runtime_metadata(
                            "call-portable-windows-persistence-cancel"
                        ),
                    )
                )
            except Exception as exc:  # pragma: no cover - probe diagnostic
                cancel_errors.append(type(exc).__name__)

        cancel_worker = threading.Thread(
            target=run_cancelled_tool,
            name="traceusb-windows-persistence-portable-cancel",
        )
        cancel_worker.start()
        cancel_started_ok = cancel_started.wait(timeout=30)
        cancelled_count = bridge.cancel_active_tools() if cancel_started_ok else 0
        cancel_worker.join(timeout=30)
        investigation_tools_module.collect_windows_persistence = original_collect
        original_collect = None
        aggregate_final = store.get_run(args.case_id, run.run_id)
        cancel_calls = [
            item
            for item in aggregate_final.tool_calls
            if item.tool_name == "windows_persistence_collect"
            and item.status is ToolCallStatus.OUTCOME_UNKNOWN
        ]
        results["windows_persistence_cancel_unknown_semantics"] = (
            cancel_started_ok
            and cancelled_count == 1
            and not cancel_worker.is_alive()
            and not cancel_errors
            and len(cancel_outcomes) == 1
            and cancel_outcomes[0].status is ToolCallStatus.OUTCOME_UNKNOWN
            and cancel_outcomes[0].error_code == "tool_outcome_unknown"
            and len(cancel_calls) == 1
            and bridge.cancel_active_tools() == 0
        )

        required_keys = (
            "windows_persistence_probe_windows",
            "windows_persistence_tool_boundary_exact_42",
            "windows_persistence_actual_fixed_collectors_once",
            "windows_persistence_durable_completed",
            "windows_persistence_four_command_chains_valid",
            "windows_persistence_derived_evidence_valid",
            "windows_persistence_analyzer_consumption_valid",
            "windows_persistence_partial_semantics_valid",
            "windows_persistence_completed_replay_exact",
            "windows_persistence_tamper_fail_closed",
            "windows_persistence_cancel_unknown_semantics",
            "windows_persistence_projection_secret_path_raw_safe",
            "windows_persistence_no_forbidden_fact_or_domain_writes",
            "windows_persistence_local_host_data_not_exported",
        )
        results["windows_persistence_portable_probe_pass"] = all(
            results[key] is True for key in required_keys
        )
        _print_results(results)
        return 0 if results["windows_persistence_portable_probe_pass"] else 1
    except Exception as exc:  # pragma: no cover - probe diagnostic
        if os.environ.get("TRACEUSB_PROBE_DEBUG") == "1":
            raise
        results["windows_persistence_probe_error_type"] = type(exc).__name__
        results["windows_persistence_portable_probe_pass"] = False
        _print_results(results)
        return 1
    finally:
        if original_collect is not None:
            try:
                from app.services import (
                    investigation_tools as investigation_tools_module,
                )

                investigation_tools_module.collect_windows_persistence = original_collect
            except Exception:
                pass
        if tampered_path is not None and tampered_bytes is not None:
            tampered_path.write_bytes(tampered_bytes)
        if original_key is None:
            os.environ.pop("MiniMax_API_KEY", None)
        else:
            os.environ["MiniMax_API_KEY"] = original_key
        if case_owned and not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
