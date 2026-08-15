from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4


sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_yara_x_runtime_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260730-PORTABLE-YARA-X"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-YARA-X-PROBE"
SYNTHETIC_SECRET = "yara-x-probe-secret-must-not-leak"
RAW_MATCH_MARKER = b"TRACEUSB_YARA_X_PORTABLE_RAW_MATCH_42"
NO_HIT_MARKER = b"TRACEUSB_YARA_X_PORTABLE_NO_HIT"
RULE_IDENTIFIER = "TraceUSB_Yara_X_Portable_Hit"
RULE_SOURCE = f'''rule {RULE_IDENTIFIER} : synthetic benign {{
  meta:
    author = "TraceUSB"
    description = "Repository-owned synthetic YARA-X verification rule"
    reference = "https://example.invalid/traceusb/yara-x-portable"
    severity = "informational"
    license = "Apache-2.0"
    source = "TraceUSB"
    date = "2026-07-30"
    version = "1.0"
  strings:
    $marker = "{RAW_MATCH_MARKER.decode("ascii")}"
  condition:
    $marker
}}
'''.encode("utf-8")
COMPILE_INVALID_RULE_SOURCE = b'''rule TraceUSB_Yara_X_Compile_Invalid {
  strings:
    $marker = "TRACEUSB_YARA_X_COMPILE_INVALID"
  condition:
    $marker and
}
'''
LICENSE_BYTES = (
    b"Apache-2.0 synthetic TraceUSB verification fixture. "
    b"No third-party rules are bundled.\n"
)
HIT_SAMPLE = b"MZ\x00\x00" + RAW_MATCH_MARKER
NO_HIT_SAMPLE = b"MZ\x00\x00" + NO_HIT_MARKER


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the Windows-only durable MCP Runtime YARA-X actual-engine "
            "probe against a TraceUSB source or packaged home."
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
        "--prepare-archive",
        default=None,
        help=(
            "Optional pinned official YARA-X Windows ZIP. When supplied with "
            "--prepare-license, the probe prepares the local Tool Pack after "
            "strict package-manifest verification and removes it on exit."
        ),
    )
    parser.add_argument(
        "--prepare-license",
        default=None,
        help=(
            "Optional pinned exact source-commit YARA-X LICENSE. Must be "
            "supplied together with --prepare-archive."
        ),
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help="Keep the probe-owned Case and synthetic Evidence.",
    )
    parser.add_argument(
        "--skip-manifest-verify",
        action="store_true",
        help="Skip strict package-manifest verification for a source tree.",
    )
    return parser


def _print_results(results: dict[str, Any]) -> None:
    for key, value in results.items():
        print(f"{key}={value}")


def _runtime_metadata(call_id: str) -> dict[str, Any]:
    return {
        "threadId": "thread-portable-yara-x",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-yara-x",
            "turn_id": "turn-portable-yara-x",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _run_ruleset_builder(
    *,
    home: Path,
    rules_root: Path,
    license_path: Path,
    output_path: Path,
    name: str,
    revision: str,
) -> bool:
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            str(home / "scripts" / "build_yara_ruleset_pack.py"),
            "--rules-dir",
            str(rules_root),
            "--license-file",
            str(license_path),
            "--output",
            str(output_path),
            "--name",
            name,
            "--version",
            "1.0",
            "--source-kind",
            "local_curated",
            "--source-uri",
            "https://example.invalid/traceusb/yara-x-portable",
            "--revision",
            revision,
            "--license-expression",
            "Apache-2.0",
        ],
        cwd=home,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    return (
        completed.returncode == 0
        and output_path.is_file()
        and "yara_ruleset_pack_built=True" in completed.stdout
        and "provenance_status="
        "operator_declared_not_cryptographically_verified"
        in completed.stdout
        and "license_review_status="
        "operator_declared_not_legally_verified"
        in completed.stdout
    )


def _prepare_toolpack(
    *,
    home: Path,
    archive_path: Path,
    license_path: Path,
) -> bool:
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell:
        return False
    completed = subprocess.run(
        [
            powershell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(home / "scripts" / "prepare_yara_x_toolpack.ps1"),
            "-TraceUsbHome",
            str(home),
            "-ArchivePath",
            str(archive_path),
            "-LicensePath",
            str(license_path),
        ],
        cwd=home,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    return (
        completed.returncode == 0
        and "yara_x_toolpack_prepared=True" in completed.stdout
        and (home / "tools" / "yara-x-v1.19.0" / "yr.exe").is_file()
    )


def _remove_prepared_toolpack(home: Path) -> None:
    root = (home / "tools" / "yara-x-v1.19.0").resolve(strict=True)
    tools_root = (home / "tools").resolve(strict=True)
    if (
        root.parent != tools_root
        or root.name != "yara-x-v1.19.0"
        or root.is_symlink()
    ):
        raise RuntimeError("Refusing unsafe YARA-X Tool Pack cleanup.")
    shutil.rmtree(root)


def _completed_yara_result(
    outcome: Any,
    *,
    sample_evidence_id: str,
    ruleset_evidence_id: str,
    expected_matches: int,
) -> bool:
    details = outcome.details
    sample = details.get("sample")
    ruleset = details.get("ruleset")
    engine = details.get("engine")
    matches = details.get("matches")
    coverage = details.get("coverage")
    if (
        type(sample) is not dict
        or type(ruleset) is not dict
        or type(engine) is not dict
        or type(matches) is not list
        or type(coverage) is not dict
    ):
        return False
    return (
        outcome.status.value == "completed"
        and details.get("schema_version") == "traceusb.yara_x_scan.v1"
        and details.get("requested_evidence_ids")
        == [sample_evidence_id, ruleset_evidence_id]
        and details.get("consumed_evidence_ids")
        == [sample_evidence_id, ruleset_evidence_id]
        and outcome.evidence_refs
        == [sample_evidence_id, ruleset_evidence_id]
        and sample.get("evidence_id") == sample_evidence_id
        and type(sample.get("size")) is int
        and sample["size"] > 0
        and type(sample.get("sha256")) is str
        and len(sample["sha256"]) == 64
        and ruleset.get("evidence_id") == ruleset_evidence_id
        and ruleset.get("name") == "TraceUSB Synthetic Portable Rules"
        and ruleset.get("version") == "1.0"
        and ruleset.get("namespace") == "traceusb_rules"
        and ruleset.get("source", {}).get("kind") == "local_curated"
        and ruleset.get("source", {}).get("provenance_status")
        == "operator_declared_not_cryptographically_verified"
        and ruleset.get("license", {}).get("expression") == "Apache-2.0"
        and ruleset.get("license", {}).get("review_status")
        == "operator_declared_not_legally_verified"
        and ruleset.get("compile_policy", {}).get("includes_allowed") is False
        and ruleset.get("compile_policy", {}).get(
            "external_variables_allowed"
        )
        is False
        and ruleset.get("compile_policy", {}).get("module_data_allowed")
        is False
        and ruleset.get("compile_policy", {}).get("imported_modules") == []
        and engine.get("name") == "yara-x"
        and engine.get("version") == "1.19.0"
        and engine.get("tag") == "v1.19.0"
        and engine.get("source_commit")
        == "fe40349ea12c5ccb89aae9f304b979c4fb410f66"
        and type(engine.get("pack_manifest_sha256")) is str
        and len(engine["pack_manifest_sha256"]) == 64
        and engine.get("binary_authenticode_signed") is False
        and engine.get("public_binary_ready") is False
        and engine.get("network_required") is False
        and details.get("matching_rule_count") == expected_matches
        and len(matches) == expected_matches
        and coverage.get("sample_scan_complete") is True
        and coverage.get("result_truncated") is False
        and coverage.get("match_bytes_returned") is False
        and coverage.get("include_allowed") is False
        and coverage.get("external_variables_used") is False
        and coverage.get("module_data_used") is False
        and coverage.get("max_matches_per_pattern") == 8
        and coverage.get("matching_rule_limit") == 256
        and coverage.get("string_occurrence_limit") == 1024
        and coverage.get("job_object_used") is True
        and type(coverage.get("captured_stdout_bytes")) is int
        and coverage["captured_stdout_bytes"] > 0
        and type(coverage.get("captured_stderr_bytes")) is int
        and coverage["captured_stderr_bytes"] >= 0
        and type(coverage.get("peak_private_commit_bytes")) is int
        and 0 < coverage["peak_private_commit_bytes"] < 2048 * 1024 * 1024
        and details.get("advisory_only") is True
        and details.get("confirmed_fact") is False
        and details.get("malware_confirmed") is False
        and details.get("host_infection_confirmed") is False
        and details.get("incident_attribution") is False
        and details.get("sample_executed") is False
        and details.get("network_used") is False
        and details.get("external_lookup_performed") is False
        and details.get("raw_sample_not_returned") is True
        and details.get("raw_rules_not_returned") is True
        and details.get("matched_bytes_not_returned") is True
        and details.get("host_path_not_returned") is True
        and details.get("rule_match_is_not_malware_verdict") is True
        and details.get("no_match_is_not_safety_or_absence_proof") is True
        and details.get("ruleset_provenance_is_operator_declaration") is True
        and details.get("license_legality_not_verified") is True
        and outcome.side_effects.executes_command is True
        and outcome.side_effects.writes_case_db is False
        and outcome.side_effects.writes_files is False
        and outcome.side_effects.writes_audit is False
    )


def _controlled_failure(
    outcome: Any,
    *,
    status: str,
    error_code: str,
) -> bool:
    return (
        outcome.status.value == status
        and outcome.error_code == error_code
        and outcome.details.get("error_code") == error_code
        and outcome.details.get("consumed_evidence_ids") == []
        and outcome.details.get("partial_results_discarded") is True
        and outcome.details.get("partial_result_returned") is False
        and outcome.details.get("confirmed_fact") is False
        and outcome.details.get("malware_confirmed") is False
        and outcome.details.get("host_infection_confirmed") is False
        and outcome.details.get("incident_attribution") is False
        and outcome.details.get("raw_sample_not_returned") is True
        and outcome.details.get("raw_rules_not_returned") is True
        and outcome.details.get("matched_bytes_not_returned") is True
        and outcome.details.get("raw_stderr_returned") is False
        and outcome.details.get("host_path_not_returned") is True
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

    prepare_requested = bool(args.prepare_archive or args.prepare_license)
    if bool(args.prepare_archive) != bool(args.prepare_license):
        raise ValueError(
            "--prepare-archive and --prepare-license must be supplied together"
        )
    if not args.skip_manifest_verify:
        manifest = verify_package_manifest_before_smoke(home)
        if not manifest["manifest_verified"]:
            _print_results(manifest)
            return 1

    results: dict[str, Any] = {
        "yara_x_probe_windows": os.name == "nt",
        "yara_x_tool_boundary_exact_42": False,
        "yara_x_explicit_toolpack_prepare": not prepare_requested,
        "yara_x_toolpack_ready_sanitized": False,
        "yara_x_synthetic_ruleset_builder_valid": False,
        "yara_x_sample_ruleset_imports_valid": False,
        "yara_x_actual_engine_hit_valid": False,
        "yara_x_actual_engine_no_hit_valid": False,
        "yara_x_job_resource_output_coverage_valid": False,
        "yara_x_durable_replay_without_engine_rerun": False,
        "yara_x_sample_tamper_new_call_fail_closed": False,
        "yara_x_ruleset_tamper_new_call_fail_closed": False,
        "yara_x_sample_source_type_fail_closed": False,
        "yara_x_ruleset_source_type_fail_closed": False,
        "yara_x_invalid_ruleset_fail_closed": False,
        "yara_x_compile_failure_no_partial": False,
        "yara_x_missing_toolpack_blocked": False,
        "yara_x_projection_secret_path_raw_safe": False,
        "yara_x_no_fact_or_case_domain_writes": False,
        "yara_x_scratch_cleanup": False,
        "yara_x_cleanup_owned_case": False,
        "yara_x_prepared_toolpack_cleanup": not prepare_requested,
        "yara_x_synthetic_fixtures_not_exported": True,
    }
    if os.name != "nt":
        results["yara_x_portable_probe_pass"] = False
        _print_results(results)
        return 1

    case_owned = False
    prepared_by_probe = False
    original_key = os.environ.get("MiniMax_API_KEY")
    original_analyze = None
    tampered_path: Path | None = None
    tampered_original: bytes | None = None
    pack_root = home / "tools" / "yara-x-v1.19.0"
    hidden_pack_root: Path | None = None
    hidden_parent_created = False
    temp_dir = TemporaryDirectory(prefix="traceusb-yara-x-probe-")
    temp_root = Path(temp_dir.name)
    os.environ["MiniMax_API_KEY"] = SYNTHETIC_SECRET
    try:
        if prepare_requested:
            archive_path = Path(args.prepare_archive).resolve(strict=True)
            license_path = Path(args.prepare_license).resolve(strict=True)
            if pack_root.exists():
                raise RuntimeError(
                    "Explicit package probe requires a clean home without "
                    "a prepared YARA-X Tool Pack."
                )
            prepared_by_probe = _prepare_toolpack(
                home=home,
                archive_path=archive_path,
                license_path=license_path,
            )
            results["yara_x_explicit_toolpack_prepare"] = prepared_by_probe
            if not prepared_by_probe:
                raise RuntimeError("Pinned YARA-X Tool Pack preparation failed.")

        prepare_smoke_case_target(home, args.case_id)
        case_owned = True
        sys.path.insert(0, str(backend_root))

        from sqlmodel import Session

        from app.application.agent_runtime import (
            TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
            TurnStarted,
        )
        from app.core.config import get_minimax_api_key_values
        from app.core.paths import RuntimePaths
        from app.db.models import EvidenceRecord
        from app.db.session import create_sqlite_engine
        from app.domain.investigation_runs import (
            CreateRuntimeRun,
            ToolCallStatus,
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
        from app.services.investigation_store import SQLiteRuntimeProjectionStore
        from app.services.investigation_tools import InvestigationToolRegistry
        from app.services.log_import import import_evidence_path
        from app.services.runtime_event_projector import RuntimeEventProjector
        from app.services.yara_x_toolpack import inspect_yara_x_toolpack

        runtime = RuntimePaths.from_home(home)
        readiness = inspect_yara_x_toolpack(runtime).as_dict()
        results["yara_x_toolpack_ready_sanitized"] = (
            readiness.get("status") == "ready"
            and readiness.get("analysis_available") is True
            and readiness.get("engine_version") == "1.19.0"
            and readiness.get("source_commit")
            == "fe40349ea12c5ccb89aae9f304b979c4fb410f66"
            and readiness.get("file_count") == 2
            and readiness.get("total_bytes") == 24_886_245
            and readiness.get("pack_manifest_sha256")
            == "10baa412a5e8ef5fee441fe1cb216ef7815401f74e4a5be76a91c280b94793ff"
            and readiness.get("binary_authenticode_signed") is False
            and readiness.get("public_binary_ready") is False
            and readiness.get(
                "transitive_dependency_license_review_complete"
            )
            is False
            and readiness.get("network_required") is False
            and readiness.get("preparation_script_rel_path")
            == "scripts/prepare_yara_x_toolpack.ps1"
            and "path" not in readiness
        )
        if not results["yara_x_toolpack_ready_sanitized"]:
            raise RuntimeError("YARA-X Tool Pack is not ready.")

        create_case_workspace(
            runtime,
            args.case_id,
            "Portable YARA-X Probe",
            "TraceUSB repository-owned synthetic lab",
        )
        rules_root = temp_root / "rules"
        invalid_rules_root = temp_root / "invalid-rules"
        rules_root.mkdir()
        invalid_rules_root.mkdir()
        (rules_root / "synthetic.yar").write_bytes(RULE_SOURCE)
        (invalid_rules_root / "compile-invalid.yar").write_bytes(
            COMPILE_INVALID_RULE_SOURCE
        )
        license_path = temp_root / "RULESET_LICENSE.txt"
        license_path.write_bytes(LICENSE_BYTES)
        ruleset_source = temp_root / "synthetic-ruleset.zip"
        compile_invalid_source = temp_root / "compile-invalid-ruleset.zip"
        builder_valid = _run_ruleset_builder(
            home=home,
            rules_root=rules_root,
            license_path=license_path,
            output_path=ruleset_source,
            name="TraceUSB Synthetic Portable Rules",
            revision="synthetic-portable-v1",
        )
        invalid_builder_valid = _run_ruleset_builder(
            home=home,
            rules_root=invalid_rules_root,
            license_path=license_path,
            output_path=compile_invalid_source,
            name="TraceUSB Synthetic Compile Invalid Rules",
            revision="synthetic-compile-invalid-v1",
        )
        results["yara_x_synthetic_ruleset_builder_valid"] = (
            builder_valid and invalid_builder_valid
        )

        hit_source = temp_root / "hit-sample.bin"
        no_hit_source = temp_root / "no-hit-sample.bin"
        wrong_source = temp_root / "wrong-source.log"
        hit_source.write_bytes(HIT_SAMPLE)
        no_hit_source.write_bytes(NO_HIT_SAMPLE)
        wrong_source.write_text(
            "synthetic local log fixture without YARA marker\n",
            encoding="utf-8",
        )
        hit_sample = import_evidence_path(
            runtime,
            args.case_id,
            hit_source,
            "file_sample",
        )
        no_hit_sample = import_evidence_path(
            runtime,
            args.case_id,
            no_hit_source,
            "file_sample",
        )
        ruleset = import_evidence_path(
            runtime,
            args.case_id,
            ruleset_source,
            "yara_ruleset",
        )
        compile_invalid_ruleset = import_evidence_path(
            runtime,
            args.case_id,
            compile_invalid_source,
            "yara_ruleset",
        )
        wrong = import_evidence_path(
            runtime,
            args.case_id,
            wrong_source,
            "web_log",
        )

        invalid_bytes = b"PK\x03\x04TRACEUSB_INVALID_RULESET_PACK"
        invalid_path = (
            runtime.case_dir(args.case_id)
            / "evidence"
            / "probe"
            / "invalid-ruleset.zip"
        )
        invalid_path.parent.mkdir(parents=True, exist_ok=True)
        invalid_path.write_bytes(invalid_bytes)
        invalid_evidence_id = "EV-20260730-9001"
        with Session(
            create_sqlite_engine(runtime.case_dir(args.case_id) / "case.db")
        ) as session:
            session.add(
                EvidenceRecord(
                    evidence_id=invalid_evidence_id,
                    case_id=args.case_id,
                    source_type="yara_ruleset",
                    original_filename=invalid_path.name,
                    stored_abs_path=str(invalid_path.resolve()),
                    stored_rel_path=runtime.rel_to_home(
                        invalid_path
                    ).as_posix(),
                    sha256=sha256(invalid_bytes).hexdigest(),
                    size=len(invalid_bytes),
                    parser_status="error",
                    notes=json.dumps(
                        {
                            "detected_format": "yara_ruleset_pack",
                            "parse_error": "synthetic invalid pack fixture",
                        },
                        sort_keys=True,
                    ),
                )
            )
            session.commit()

        results["yara_x_sample_ruleset_imports_valid"] = (
            hit_sample.source_type == "file_sample"
            and hit_sample.detected_format == "binary"
            and hit_sample.size == len(HIT_SAMPLE)
            and no_hit_sample.source_type == "file_sample"
            and no_hit_sample.detected_format == "binary"
            and no_hit_sample.size == len(NO_HIT_SAMPLE)
            and ruleset.source_type == "yara_ruleset"
            and ruleset.detected_format == "yara_ruleset_pack"
            and ruleset.raw_preview.get("name")
            == "TraceUSB Synthetic Portable Rules"
            and ruleset.raw_preview.get("rule_file_count") == 1
            and compile_invalid_ruleset.source_type == "yara_ruleset"
            and wrong.source_type == "web_log"
        )

        analysis_attempts: list[tuple[str, str]] = []
        original_analyze = investigation_tools_module.analyze_yara_x_scoped

        def observed_analyze(*call_args, **call_kwargs):
            analysis_attempts.append(
                (
                    str(call_kwargs.get("sample_evidence_id") or ""),
                    str(call_kwargs.get("ruleset_evidence_id") or ""),
                )
            )
            return original_analyze(*call_args, **call_kwargs)

        investigation_tools_module.analyze_yara_x_scoped = observed_analyze

        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["yara_x_tool_boundary_exact_42"] = (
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
                goal="Run bounded synthetic YARA-X hit and no-hit scans.",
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
            user_message=(
                "Scan repository-owned synthetic samples with an explicit "
                "repository-owned synthetic Ruleset Evidence."
            ),
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-yara-x",
                turn_id="turn-portable-yara-x",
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
        records_by_id = {
            item["evidence_id"]: item for item in evidence_before
        }
        structured_outcomes: list[dict[str, Any]] = []

        def call_yara(
            call_id: str,
            sample_evidence_id: str,
            ruleset_evidence_id: str,
        ):
            outcome = bridge.call_tool(
                grant.capability,
                runtime_instance_id=RUNTIME_INSTANCE_ID,
                tool_name="yara_x_scan",
                arguments={
                    "sample_evidence_id": sample_evidence_id,
                    "ruleset_evidence_id": ruleset_evidence_id,
                },
                runtime_metadata=_runtime_metadata(call_id),
            )
            structured = bridge.structured_outcome("yara_x_scan", outcome)
            TraceUSBToolOutcomeV1.model_validate_json(
                json.dumps(structured, ensure_ascii=False),
                strict=True,
            )
            structured_outcomes.append(structured)
            return outcome

        hit_call_id = "call-portable-yara-x-hit"
        hit_outcome = call_yara(
            hit_call_id,
            hit_sample.evidence_id,
            ruleset.evidence_id,
        )
        hit_valid = _completed_yara_result(
            hit_outcome,
            sample_evidence_id=hit_sample.evidence_id,
            ruleset_evidence_id=ruleset.evidence_id,
            expected_matches=1,
        )
        hit_match = (
            hit_outcome.details.get("matches", [{}])[0]
            if hit_valid
            else {}
        )
        hit_strings = (
            hit_match.get("strings", [])
            if type(hit_match) is dict
            else []
        )
        results["yara_x_actual_engine_hit_valid"] = (
            hit_valid
            and hit_match.get("identifier") == RULE_IDENTIFIER
            and hit_match.get("namespace") == "traceusb_rules"
            and set(hit_match.get("tags", [])) == {"synthetic", "benign"}
            and len(hit_strings) == 1
            and hit_strings[0].get("identifier") == "$marker"
            and hit_strings[0].get("offset") == 4
            and hit_strings[0].get("match_length") == len(RAW_MATCH_MARKER)
            and hit_strings[0].get("matched_bytes_returned") is False
            and analysis_attempts
            == [(hit_sample.evidence_id, ruleset.evidence_id)]
        )

        no_hit_outcome = call_yara(
            "call-portable-yara-x-no-hit",
            no_hit_sample.evidence_id,
            ruleset.evidence_id,
        )
        no_hit_valid = _completed_yara_result(
            no_hit_outcome,
            sample_evidence_id=no_hit_sample.evidence_id,
            ruleset_evidence_id=ruleset.evidence_id,
            expected_matches=0,
        )
        results["yara_x_actual_engine_no_hit_valid"] = (
            no_hit_valid
            and no_hit_outcome.details.get("matches") == []
            and no_hit_outcome.details.get(
                "no_match_is_not_safety_or_absence_proof"
            )
            is True
            and analysis_attempts
            == [
                (hit_sample.evidence_id, ruleset.evidence_id),
                (no_hit_sample.evidence_id, ruleset.evidence_id),
            ]
        )
        hit_coverage = hit_outcome.details.get("coverage", {})
        no_hit_coverage = no_hit_outcome.details.get("coverage", {})
        results["yara_x_job_resource_output_coverage_valid"] = (
            hit_coverage.get("job_object_used") is True
            and no_hit_coverage.get("job_object_used") is True
            and hit_coverage.get("captured_stdout_bytes", 0) > 0
            and no_hit_coverage.get("captured_stdout_bytes", 0) > 0
            and 0
            < hit_coverage.get("peak_private_commit_bytes", 0)
            < 2048 * 1024 * 1024
            and 0
            < no_hit_coverage.get("peak_private_commit_bytes", 0)
            < 2048 * 1024 * 1024
        )

        hit_stored_path = runtime.abs_from_rel(
            records_by_id[hit_sample.evidence_id]["stored_rel_path"]
        )
        tampered_path = hit_stored_path
        tampered_original = tampered_path.read_bytes()
        tampered = bytearray(tampered_original)
        tampered[-1] ^= 0x01
        tampered_path.write_bytes(tampered)
        attempts_before_replay = list(analysis_attempts)
        replay = call_yara(
            hit_call_id,
            hit_sample.evidence_id,
            ruleset.evidence_id,
        )
        results["yara_x_durable_replay_without_engine_rerun"] = (
            replay == hit_outcome
            and analysis_attempts == attempts_before_replay
        )
        tampered_sample_outcome = call_yara(
            "call-portable-yara-x-sample-tampered-new",
            hit_sample.evidence_id,
            ruleset.evidence_id,
        )
        results["yara_x_sample_tamper_new_call_fail_closed"] = (
            _controlled_failure(
                tampered_sample_outcome,
                status=ToolCallStatus.FAILED.value,
                error_code="yara_x_evidence_invalid",
            )
            and analysis_attempts == attempts_before_replay
        )
        tampered_path.write_bytes(tampered_original)
        tampered_path = None
        tampered_original = None

        ruleset_stored_path = runtime.abs_from_rel(
            records_by_id[ruleset.evidence_id]["stored_rel_path"]
        )
        tampered_path = ruleset_stored_path
        tampered_original = tampered_path.read_bytes()
        tampered = bytearray(tampered_original)
        tampered[-1] ^= 0x01
        tampered_path.write_bytes(tampered)
        attempts_before_ruleset_tamper = list(analysis_attempts)
        tampered_ruleset_outcome = call_yara(
            "call-portable-yara-x-ruleset-tampered-new",
            no_hit_sample.evidence_id,
            ruleset.evidence_id,
        )
        results["yara_x_ruleset_tamper_new_call_fail_closed"] = (
            _controlled_failure(
                tampered_ruleset_outcome,
                status=ToolCallStatus.FAILED.value,
                error_code="yara_x_evidence_invalid",
            )
            and analysis_attempts == attempts_before_ruleset_tamper
        )
        tampered_path.write_bytes(tampered_original)
        tampered_path = None
        tampered_original = None

        wrong_sample_outcome = call_yara(
            "call-portable-yara-x-wrong-sample-source",
            wrong.evidence_id,
            ruleset.evidence_id,
        )
        results["yara_x_sample_source_type_fail_closed"] = (
            _controlled_failure(
                wrong_sample_outcome,
                status=ToolCallStatus.FAILED.value,
                error_code="yara_x_sample_source_type_invalid",
            )
            and analysis_attempts == attempts_before_ruleset_tamper
        )
        if not results["yara_x_sample_source_type_fail_closed"]:
            results["yara_x_sample_source_type_observed"] = (
                f"{wrong_sample_outcome.status.value}:"
                f"{wrong_sample_outcome.error_code}:"
                f"{len(analysis_attempts)}"
            )
        wrong_ruleset_outcome = call_yara(
            "call-portable-yara-x-wrong-ruleset-source",
            hit_sample.evidence_id,
            wrong.evidence_id,
        )
        results["yara_x_ruleset_source_type_fail_closed"] = (
            _controlled_failure(
                wrong_ruleset_outcome,
                status=ToolCallStatus.FAILED.value,
                error_code="yara_x_ruleset_source_type_invalid",
            )
            and analysis_attempts == attempts_before_ruleset_tamper
        )

        invalid_outcome = call_yara(
            "call-portable-yara-x-invalid-ruleset",
            hit_sample.evidence_id,
            invalid_evidence_id,
        )
        results["yara_x_invalid_ruleset_fail_closed"] = (
            _controlled_failure(
                invalid_outcome,
                status=ToolCallStatus.FAILED.value,
                error_code="yara_ruleset_pack_invalid",
            )
            and len(analysis_attempts)
            == len(attempts_before_ruleset_tamper) + 1
        )

        compile_outcome = call_yara(
            "call-portable-yara-x-compile-failure",
            hit_sample.evidence_id,
            compile_invalid_ruleset.evidence_id,
        )
        results["yara_x_compile_failure_no_partial"] = (
            _controlled_failure(
                compile_outcome,
                status=ToolCallStatus.FAILED.value,
                error_code="yara_x_scan_failed",
            )
            and compile_outcome.details.get("captured_stderr_bytes", 0) > 0
            and len(analysis_attempts)
            == len(attempts_before_ruleset_tamper) + 2
        )

        hidden_parent = home / "_rt"
        if not hidden_parent.exists():
            hidden_parent.mkdir()
            hidden_parent_created = True
        hidden_pack_root = hidden_parent / (
            f"yara-x-v1.19.0-hidden-{uuid4().hex}"
        )
        pack_root.replace(hidden_pack_root)
        blocked_outcome = call_yara(
            "call-portable-yara-x-toolpack-missing",
            hit_sample.evidence_id,
            ruleset.evidence_id,
        )
        results["yara_x_missing_toolpack_blocked"] = (
            _controlled_failure(
                blocked_outcome,
                status=ToolCallStatus.BLOCKED.value,
                error_code="yara_x_tool_pack_unavailable",
            )
            and len(analysis_attempts)
            == len(attempts_before_ruleset_tamper) + 3
        )
        hidden_pack_root.replace(pack_root)
        hidden_pack_root = None
        if hidden_parent_created and not any(hidden_parent.iterdir()):
            hidden_parent.rmdir()
            hidden_parent_created = False

        serialized = json.dumps(
            structured_outcomes,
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
            "temp_path": str(temp_root) not in serialized,
            "hit_source_path": str(hit_source) not in serialized,
            "ruleset_source_path": str(ruleset_source) not in serialized,
            "toolpack_path": str(pack_root) not in serialized,
            "raw_match": RAW_MATCH_MARKER.decode("ascii") not in serialized,
            "raw_rule": RULE_SOURCE.decode("utf-8") not in serialized,
            "compile_error_source": (
                COMPILE_INVALID_RULE_SOURCE.decode("utf-8")
                not in serialized
            ),
            "stored_abs_path": '"stored_abs_path":' not in serialized,
            "stored_rel_path": '"stored_rel_path":' not in serialized,
            "binary_path": '"binary_path":' not in serialized,
            "command_line": '"command_line":' not in serialized,
            "host_path": '"host_path":' not in serialized,
            "raw_sample": '"raw_sample":' not in serialized,
            "raw_rules": '"raw_rules":' not in serialized,
            "matched_bytes": '"matched_bytes":' not in serialized,
            "raw_stderr": '"raw_stderr":' not in serialized,
            "compiler_diagnostic": "compile-invalid.yar" not in serialized,
        }
        results["yara_x_projection_secret_path_raw_safe"] = all(
            projection_checks.values()
        )
        if not results["yara_x_projection_secret_path_raw_safe"]:
            results["yara_x_projection_failed_checks"] = ",".join(
                name
                for name, passed in projection_checks.items()
                if not passed
            )

        results["yara_x_no_fact_or_case_domain_writes"] = (
            list_evidence(runtime, args.case_id) == evidence_before
            and list_audit_events(runtime, args.case_id) == audits_before
            and list_commands(runtime, args.case_id) == commands_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and read_graph(runtime, args.case_id) == graph_before
            and all(
                structured.get("details", {}).get("confirmed_fact") is False
                for structured in structured_outcomes
            )
        )
        yara_scratch = runtime.traceusb_home / "_rt" / "yara-x"
        results["yara_x_scratch_cleanup"] = (
            not yara_scratch.exists() or not any(yara_scratch.iterdir())
        )

        if case_owned and not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )
            case_owned = False
            results["yara_x_cleanup_owned_case"] = not runtime.case_dir(
                args.case_id
            ).exists()
        elif args.keep_case:
            results["yara_x_cleanup_owned_case"] = False

        if prepared_by_probe:
            _remove_prepared_toolpack(home)
            prepared_by_probe = False
            results["yara_x_prepared_toolpack_cleanup"] = (
                not pack_root.exists()
            )

        required_keys = (
            "yara_x_probe_windows",
            "yara_x_tool_boundary_exact_42",
            "yara_x_explicit_toolpack_prepare",
            "yara_x_toolpack_ready_sanitized",
            "yara_x_synthetic_ruleset_builder_valid",
            "yara_x_sample_ruleset_imports_valid",
            "yara_x_actual_engine_hit_valid",
            "yara_x_actual_engine_no_hit_valid",
            "yara_x_job_resource_output_coverage_valid",
            "yara_x_durable_replay_without_engine_rerun",
            "yara_x_sample_tamper_new_call_fail_closed",
            "yara_x_ruleset_tamper_new_call_fail_closed",
            "yara_x_sample_source_type_fail_closed",
            "yara_x_ruleset_source_type_fail_closed",
            "yara_x_invalid_ruleset_fail_closed",
            "yara_x_compile_failure_no_partial",
            "yara_x_missing_toolpack_blocked",
            "yara_x_projection_secret_path_raw_safe",
            "yara_x_no_fact_or_case_domain_writes",
            "yara_x_scratch_cleanup",
            "yara_x_cleanup_owned_case",
            "yara_x_prepared_toolpack_cleanup",
            "yara_x_synthetic_fixtures_not_exported",
        )
        results["yara_x_portable_probe_pass"] = all(
            results[key] is True for key in required_keys
        )
        _print_results(results)
        return 0 if results["yara_x_portable_probe_pass"] else 1
    except Exception as exc:  # pragma: no cover - probe diagnostic
        results["yara_x_probe_error_type"] = type(exc).__name__
        results["yara_x_portable_probe_pass"] = False
        _print_results(results)
        return 1
    finally:
        if original_analyze is not None:
            try:
                from app.services import investigation_tools as investigation_tools_module

                investigation_tools_module.analyze_yara_x_scoped = (
                    original_analyze
                )
            except Exception:
                pass
        if tampered_path is not None and tampered_original is not None:
            tampered_path.write_bytes(tampered_original)
        if hidden_pack_root is not None and hidden_pack_root.exists():
            if not pack_root.exists():
                hidden_pack_root.replace(pack_root)
        if hidden_parent_created:
            hidden_parent = home / "_rt"
            if hidden_parent.exists() and not any(hidden_parent.iterdir()):
                hidden_parent.rmdir()
        if prepared_by_probe and pack_root.exists():
            try:
                _remove_prepared_toolpack(home)
            except Exception:
                pass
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
