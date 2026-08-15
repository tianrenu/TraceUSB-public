from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4


sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_registry_hive_runtime_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260730-PORTABLE-REGISTRY-HIVE"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-REGISTRY-HIVE-PROBE"
SYNTHETIC_SECRET = "registry-hive-probe-secret-must-not-leak"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MISSING_KEY = r"Software\TraceUSB\SyntheticMissingKey"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the Windows-only durable MCP Runtime Registry Hive probe "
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
        help="Fresh Case ID owned by this probe.",
    )
    parser.add_argument(
        "--backend-root",
        default=None,
        help=(
            "Optional backend directory for a source-tree probe. Defaults to "
            "<home>/backend."
        ),
    )
    parser.add_argument(
        "--hive-path",
        default=None,
        help=(
            "Optional OS-owned primary Hive used only by this verification "
            "probe. Defaults to C:\\Users\\Default\\NTUSER.DAT."
        ),
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help="Keep the probe-owned Case and imported Hive copy.",
    )
    parser.add_argument(
        "--skip-manifest-verify",
        action="store_true",
        help=(
            "Skip strict package-manifest verification for a source tree or "
            "an explicitly prepared post-package Tool Pack probe."
        ),
    )
    return parser


def _print_results(results: dict[str, Any]) -> None:
    for key, value in results.items():
        print(f"{key}={value}")


def _runtime_metadata(call_id: str) -> dict[str, Any]:
    return {
        "threadId": "thread-portable-registry-hive",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-registry-hive",
            "turn_id": "turn-portable-registry-hive",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _default_hive_path() -> Path:
    system_drive = os.environ.get("SystemDrive", "C:")
    return Path(system_drive + r"\Users\Default\NTUSER.DAT").resolve()


def _completed_registry_result(
    outcome: Any,
    *,
    evidence_id: str,
    schema: str,
    commit: str,
    helper_sha256: str,
) -> bool:
    details = outcome.details
    engine = details.get("engine")
    hive = details.get("hive")
    keys = details.get("keys")
    coverage = details.get("coverage")
    if (
        type(engine) is not dict
        or type(hive) is not dict
        or type(keys) is not list
        or type(coverage) is not dict
    ):
        return False
    by_path = {
        item.get("requested_path"): item
        for item in keys
        if type(item) is dict
    }
    root = by_path.get("@ROOT")
    missing = by_path.get(MISSING_KEY)
    return (
        outcome.status.value == "completed"
        and details.get("schema_version") == schema
        and details.get("requested_evidence_ids") == [evidence_id]
        and details.get("consumed_evidence_ids") == [evidence_id]
        and details.get("requested_key_paths")
        == ["@ROOT", RUN_KEY, MISSING_KEY]
        and outcome.evidence_refs == [evidence_id]
        and engine.get("name") == "python-registry"
        and engine.get("commit") == commit
        and engine.get("helper_sha256") == helper_sha256
        and engine.get("job_object_used") is True
        and type(engine.get("pack_manifest_sha256")) is str
        and len(engine["pack_manifest_sha256"]) == 64
        and hive.get("primary_file") is True
        and type(hive.get("checksum_valid")) is bool
        and type(hive.get("sequence_numbers_match")) is bool
        and hive.get("transaction_logs_applied") is False
        and type(hive.get("base_hive_may_be_stale_or_inconsistent")) is bool
        and type(root) is dict
        and root.get("found") is True
        and type(root.get("direct_subkeys")) is list
        and type(missing) is dict
        and missing.get("found") is False
        and missing.get("values") == []
        and coverage.get("source_evidence_verified_before") is True
        and coverage.get("source_evidence_verified_after") is True
        and coverage.get("tool_pack_verified_before") is True
        and coverage.get("tool_pack_verified_after") is True
        and coverage.get("helper_verified_before") is True
        and coverage.get("helper_verified_after") is True
        and coverage.get("request_verified_before") is True
        and coverage.get("request_verified_after") is True
        and coverage.get("transaction_logs_applied") is False
        and coverage.get("network_used") is False
        and coverage.get("raw_hive_returned") is False
        and details.get("raw_hive_not_returned") is True
        and details.get("raw_binary_values_not_returned") is True
        and details.get("host_path_not_returned") is True
        and details.get("internal_hive_path_not_returned") is True
        and details.get("missing_key_is_not_absence_proof") is True
        and details.get("registry_observation_is_not_malware_verdict") is True
        and details.get("confirmed_fact") is False
        and details.get("malware_confirmed") is False
        and details.get("host_infection_confirmed") is False
        and details.get("persistence_confirmed") is False
        and details.get("incident_attribution") is False
        and outcome.side_effects.executes_command is True
        and outcome.side_effects.writes_case_db is False
        and outcome.side_effects.writes_files is False
        and outcome.side_effects.writes_audit is False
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

    results: dict[str, Any] = {
        "registry_hive_probe_windows": os.name == "nt",
        "registry_hive_tool_boundary_exact_42": False,
        "registry_hive_toolpack_ready": False,
        "registry_hive_os_primary_hive_imported": False,
        "registry_hive_actual_engine_once": False,
        "registry_hive_root_run_missing_observations_valid": False,
        "registry_hive_job_memory_output_coverage_valid": False,
        "registry_hive_durable_replay_without_engine_rerun": False,
        "registry_hive_tamper_new_call_fail_closed": False,
        "registry_hive_source_type_fail_closed": False,
        "registry_hive_projection_secret_path_raw_safe": False,
        "registry_hive_no_fact_or_case_domain_writes": False,
        "registry_hive_scratch_cleanup": False,
        "registry_hive_cleanup_owned_case": not args.keep_case,
        "registry_hive_os_fixture_not_exported": True,
    }
    if os.name != "nt":
        results["registry_hive_portable_probe_pass"] = False
        _print_results(results)
        return 1

    hive_source = (
        Path(args.hive_path).resolve()
        if args.hive_path
        else _default_hive_path()
    )
    if not hive_source.is_file():
        results["registry_hive_probe_error_type"] = "HiveFixtureNotFound"
        results["registry_hive_portable_probe_pass"] = False
        _print_results(results)
        return 1

    prepare_smoke_case_target(home, args.case_id)
    case_owned = True
    sys.path.insert(0, str(backend_root))
    temp_dir = TemporaryDirectory(prefix="traceusb-registry-hive-probe-")
    temp_root = Path(temp_dir.name)
    original_key = os.environ.get("MiniMax_API_KEY")
    original_analyze = None
    tampered_path: Path | None = None
    original_hive_bytes: bytes | None = None
    os.environ["MiniMax_API_KEY"] = SYNTHETIC_SECRET
    try:
        from app.application.agent_runtime import (
            TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
            TurnStarted,
        )
        from app.core.config import get_minimax_api_key_values
        from app.core.paths import RuntimePaths
        from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus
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
        from app.services.investigation_store import SQLiteRuntimeProjectionStore
        from app.services.investigation_tools import InvestigationToolRegistry
        from app.services.log_import import import_evidence_path
        from app.services.registry_hive_profile import (
            REGISTRY_HIVE_ANALYSIS_SCHEMA,
            REGISTRY_HIVE_ENGINE_COMMIT,
            REGISTRY_HIVE_HELPER_SHA256,
        )
        from app.services.registry_toolpack import inspect_registry_toolpack
        from app.services.runtime_event_projector import RuntimeEventProjector

        runtime = RuntimePaths.from_home(home)
        readiness = inspect_registry_toolpack(runtime).as_dict()
        results["registry_hive_toolpack_ready"] = (
            readiness.get("status") == "ready"
            and readiness.get("analysis_available") is True
            and readiness.get("expected_commit") == REGISTRY_HIVE_ENGINE_COMMIT
            and readiness.get("file_count") == 5
            and readiness.get("total_bytes") == 106_122
            and readiness.get("transaction_log_recovery_included") is False
            and readiness.get("network_required") is False
            and "path" not in readiness
        )
        if not results["registry_hive_toolpack_ready"]:
            results["registry_hive_probe_error_type"] = (
                "RegistryToolPackNotReady"
            )
            results["registry_hive_portable_probe_pass"] = False
            _print_results(results)
            return 1
        create_case_workspace(
            runtime,
            args.case_id,
            "Portable Registry Hive Probe",
            "TraceUSB Local OS-owned Fixture",
        )
        imported = import_evidence_path(
            runtime,
            args.case_id,
            hive_source,
            "registry_hive",
        )
        results["registry_hive_os_primary_hive_imported"] = (
            imported.source_type == "registry_hive"
            and imported.detected_format == "registry_hive"
            and imported.size == hive_source.stat().st_size
            and imported.size > 4_096
            and str(imported.raw_preview.get("leading_magic_hex", "")).startswith(
                "72656766"
            )
            and imported.raw_preview.get("header_valid") is True
            and imported.raw_preview.get("primary_file") is True
            and all(
                values == []
                for values in imported.ioc_summary.values()
            )
        )
        wrong_source = temp_root / "wrong-source.log"
        wrong_source.write_text(
            "synthetic local log fixture\n",
            encoding="utf-8",
        )
        wrong = import_evidence_path(
            runtime,
            args.case_id,
            wrong_source,
            "web_log",
        )

        engine_calls: list[str] = []
        original_analyze = investigation_tools_module.analyze_registry_hive_scoped

        def observed_analyze(*call_args, **call_kwargs):
            engine_calls.append(str(call_kwargs.get("evidence_id") or ""))
            return original_analyze(*call_args, **call_kwargs)

        investigation_tools_module.analyze_registry_hive_scoped = observed_analyze

        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["registry_hive_tool_boundary_exact_42"] = (
            manifest_names == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
            and len(manifest_names) == 42
            and len(set(manifest_names)) == 42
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
                goal="Read exact keys from the OS-owned Default User Hive.",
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
            user_message="Analyze exact Registry keys from imported Hive Evidence.",
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-registry-hive",
                turn_id="turn-portable-registry-hive",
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

        evidence_before = list_evidence(runtime, args.case_id)
        audits_before = list_audit_events(runtime, args.case_id)
        commands_before = list_commands(runtime, args.case_id)
        tasks_before = list_tasks(runtime, args.case_id)
        graph_before = read_graph(runtime, args.case_id)

        metadata = _runtime_metadata("call-portable-registry-hive")
        outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="registry_hive_analyze",
            arguments={
                "evidence_id": imported.evidence_id,
                "key_paths": ["@ROOT", RUN_KEY, MISSING_KEY],
            },
            runtime_metadata=metadata,
        )
        structured = bridge.structured_outcome(
            "registry_hive_analyze",
            outcome,
        )
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(structured, ensure_ascii=False),
            strict=True,
        )
        completed_valid = _completed_registry_result(
            outcome,
            evidence_id=imported.evidence_id,
            schema=REGISTRY_HIVE_ANALYSIS_SCHEMA,
            commit=REGISTRY_HIVE_ENGINE_COMMIT,
            helper_sha256=REGISTRY_HIVE_HELPER_SHA256,
        )
        results["registry_hive_actual_engine_once"] = (
            completed_valid and engine_calls == [imported.evidence_id]
        )
        keys = {
            item.get("requested_path"): item
            for item in outcome.details.get("keys", [])
            if type(item) is dict
        }
        results["registry_hive_root_run_missing_observations_valid"] = (
            completed_valid
            and keys.get("@ROOT", {}).get("found") is True
            and type(keys.get(RUN_KEY, {}).get("found")) is bool
            and keys.get(MISSING_KEY, {}).get("found") is False
            and keys.get(MISSING_KEY, {}).get("values") == []
            and outcome.details.get("missing_key_is_not_absence_proof") is True
        )
        engine = outcome.details.get("engine", {})
        results["registry_hive_job_memory_output_coverage_valid"] = (
            completed_valid
            and engine.get("job_object_used") is True
            and type(engine.get("peak_private_commit_bytes")) is int
            and 0 < engine["peak_private_commit_bytes"] < 896 * 1024 * 1024
            and type(outcome.details.get("captured_stdout_bytes")) is int
            and outcome.details["captured_stdout_bytes"] > 0
            and type(outcome.details.get("captured_stderr_bytes")) is int
            and outcome.details["captured_stderr_bytes"] == 0
        )

        imported_record = next(
            item
            for item in evidence_before
            if item["evidence_id"] == imported.evidence_id
        )
        tampered_path = runtime.abs_from_rel(imported_record["stored_rel_path"])
        original_hive_bytes = tampered_path.read_bytes()
        changed = bytearray(original_hive_bytes)
        changed[-1] ^= 0x01
        tampered_path.write_bytes(changed)
        calls_before_replay = list(engine_calls)
        replay = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="registry_hive_analyze",
            arguments={
                "evidence_id": imported.evidence_id,
                "key_paths": ["@ROOT", RUN_KEY, MISSING_KEY],
            },
            runtime_metadata=metadata,
        )
        results["registry_hive_durable_replay_without_engine_rerun"] = (
            replay == outcome and engine_calls == calls_before_replay
        )

        rejected = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="registry_hive_analyze",
            arguments={
                "evidence_id": imported.evidence_id,
                "key_paths": ["@ROOT"],
            },
            runtime_metadata=_runtime_metadata(
                "call-portable-registry-hive-tampered-new"
            ),
        )
        results["registry_hive_tamper_new_call_fail_closed"] = (
            rejected.status is ToolCallStatus.FAILED
            and rejected.error_code == "registry_hive_evidence_invalid"
            and rejected.details.get("partial_result_returned") is False
            and rejected.details.get("confirmed_fact") is False
            and engine_calls == calls_before_replay
        )
        tampered_path.write_bytes(original_hive_bytes)
        tampered_path = None
        original_hive_bytes = None

        wrong_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="registry_hive_analyze",
            arguments={
                "evidence_id": wrong.evidence_id,
                "key_paths": ["@ROOT"],
            },
            runtime_metadata=_runtime_metadata(
                "call-portable-registry-hive-wrong-source"
            ),
        )
        results["registry_hive_source_type_fail_closed"] = (
            wrong_outcome.status is ToolCallStatus.FAILED
            and wrong_outcome.error_code == "registry_hive_source_type_invalid"
            and wrong_outcome.details.get("consumed_evidence_ids") == []
            and wrong_outcome.details.get("partial_result_returned") is False
            and len(engine_calls) == 1
        )

        serialized = json.dumps(
            structured,
            ensure_ascii=False,
            sort_keys=True,
        )
        known_secrets = (
            grant.capability,
            SYNTHETIC_SECRET,
            *get_minimax_api_key_values(runtime.config_dir),
        )
        projection_checks = {
            "known_secret": not any(
                value and value in serialized for value in known_secrets
            ),
            "home_path": str(home) not in serialized,
            "source_path": str(hive_source) not in serialized,
            "source_parent": str(hive_source.parent) not in serialized,
            "scratch_path": str(temp_root) not in serialized,
            "stored_abs_path": '"stored_abs_path":' not in serialized,
            "stored_rel_path": '"stored_rel_path":' not in serialized,
            "internal_hive_path": '"internal_hive_path":' not in serialized,
            "raw_hive": '"raw_hive":' not in serialized,
            "raw_binary": '"raw_binary":' not in serialized,
            "raw_hive_not_returned": (
                outcome.details.get("raw_hive_not_returned") is True
            ),
            "raw_binary_values_not_returned": (
                outcome.details.get("raw_binary_values_not_returned") is True
            ),
            "host_path_not_returned": (
                outcome.details.get("host_path_not_returned") is True
            ),
        }
        results["registry_hive_projection_secret_path_raw_safe"] = all(
            projection_checks.values()
        )
        if not results["registry_hive_projection_secret_path_raw_safe"]:
            results["registry_hive_projection_failed_checks"] = ",".join(
                name
                for name, passed in projection_checks.items()
                if not passed
            )
        results["registry_hive_no_fact_or_case_domain_writes"] = (
            list_evidence(runtime, args.case_id) == evidence_before
            and list_audit_events(runtime, args.case_id) == audits_before
            and list_commands(runtime, args.case_id) == commands_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and read_graph(runtime, args.case_id) == graph_before
            and outcome.details.get("advisory_only") is True
            and outcome.details.get("confirmed_fact") is False
            and outcome.details.get("malware_confirmed") is False
            and outcome.details.get("host_infection_confirmed") is False
            and outcome.details.get("persistence_confirmed") is False
            and outcome.details.get("incident_attribution") is False
            and outcome.details.get("transaction_logs_applied") is False
        )
        registry_scratch = runtime.traceusb_home / "_rt" / "registry-hive"
        results["registry_hive_scratch_cleanup"] = (
            not registry_scratch.exists()
            or not any(registry_scratch.iterdir())
        )

        required_keys = (
            "registry_hive_probe_windows",
            "registry_hive_tool_boundary_exact_42",
            "registry_hive_toolpack_ready",
            "registry_hive_os_primary_hive_imported",
            "registry_hive_actual_engine_once",
            "registry_hive_root_run_missing_observations_valid",
            "registry_hive_job_memory_output_coverage_valid",
            "registry_hive_durable_replay_without_engine_rerun",
            "registry_hive_tamper_new_call_fail_closed",
            "registry_hive_source_type_fail_closed",
            "registry_hive_projection_secret_path_raw_safe",
            "registry_hive_no_fact_or_case_domain_writes",
            "registry_hive_scratch_cleanup",
            "registry_hive_cleanup_owned_case",
            "registry_hive_os_fixture_not_exported",
        )
        results["registry_hive_portable_probe_pass"] = all(
            results[key] is True for key in required_keys
        )
        _print_results(results)
        return 0 if results["registry_hive_portable_probe_pass"] else 1
    except Exception as exc:  # pragma: no cover - probe diagnostic
        results["registry_hive_probe_error_type"] = type(exc).__name__
        results["registry_hive_portable_probe_pass"] = False
        _print_results(results)
        return 1
    finally:
        if original_analyze is not None:
            try:
                from app.services import investigation_tools as investigation_tools_module

                investigation_tools_module.analyze_registry_hive_scoped = (
                    original_analyze
                )
            except Exception:
                pass
        if tampered_path is not None and original_hive_bytes is not None:
            tampered_path.write_bytes(original_hive_bytes)
        if original_key is None:
            os.environ.pop("MiniMax_API_KEY", None)
        else:
            os.environ["MiniMax_API_KEY"] = original_key
        temp_dir.cleanup()
        if case_owned and not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
