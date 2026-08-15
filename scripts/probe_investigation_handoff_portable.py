from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any
import zipfile

sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_investigation_handoff_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

is_relative_to = _SMOKE.is_relative_to
prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
remove_smoke_case_archive_export = _SMOKE.remove_smoke_case_archive_export
remove_smoke_investigation_handoff_export = (
    _SMOKE.remove_smoke_investigation_handoff_export
)
remove_smoke_restore_tmp = _SMOKE.remove_smoke_restore_tmp
verify_package_manifest_before_smoke = (
    _SMOKE.verify_package_manifest_before_smoke
)

DEFAULT_CASE_ID = "CASE-20260729-PORTABLE-HANDOFF"
SYNTHETIC_SECRET = "portable-handoff-secret-must-not-leak"
RAW_LOG = (
    b"event_time,src_ip,src_port,dst_ip,dst_port,protocol,action\n"
    b"2026-07-29T02:03:04Z,192.0.2.10,51000,198.51.100.44,443,tcp,allow\n"
)
SCREENSHOT_BYTES = b"\x89PNG\r\n\x1a\ntraceusb-portable-handoff-synthetic"
EXPECTED_OUTER_MEMBERS = {
    "manifest.json",
    "README.zh-CN.md",
    "README.en-US.md",
    "open/case-snapshot.json",
    "traceusb/case-archive-manifest.json",
    "traceusb/case-archive-manifest.md",
    "traceusb/case-archive.zip",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run an offline synthetic Investigation Handoff export, integrity, "
            "history, download, conflict, and secondary-Home restore probe."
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
        help="Fresh synthetic Case ID owned by this probe.",
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help="Keep the synthetic source Case and exports after the probe.",
    )
    parser.add_argument(
        "--keep-restore-home",
        action="store_true",
        help="Keep the synthetic secondary TraceUSB Home after the probe.",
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


def _prepare_export_targets(home: Path, case_id: str) -> None:
    roots = (
        home / "exports" / "case-archives" / case_id,
        home / "exports" / "investigation-handoffs" / case_id,
    )
    for root in roots:
        if root.exists():
            raise RuntimeError(
                "Synthetic Handoff probe export root already exists; "
                f"use a fresh --case-id or remove it manually: {root}"
            )


def _has_absolute_metadata(value: Any) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered.endswith("_abs_path") or lowered.endswith("_abs"):
                return True
            if lowered in {
                "traceusb_home_abs",
                "case_dir_abs",
                "cwd_abs",
                "stored_abs_path",
                "stdout_abs_path",
                "stderr_abs_path",
            }:
                return True
            if _has_absolute_metadata(item):
                return True
        return False
    if isinstance(value, list):
        return any(_has_absolute_metadata(item) for item in value)
    return False


def _component_hashes_match(
    archive: zipfile.ZipFile,
    manifest: dict[str, Any],
) -> bool:
    components = manifest.get("components")
    if not isinstance(components, list) or len(components) != 6:
        return False
    for item in components:
        if not isinstance(item, dict):
            return False
        rel_path = str(item.get("bundle_rel_path") or "")
        expected_size = item.get("size")
        expected_sha = str(item.get("sha256") or "")
        try:
            payload = archive.read(rel_path)
        except KeyError:
            return False
        if (
            type(expected_size) is not int
            or len(payload) != expected_size
            or len(expected_sha) != 64
            or sha256(payload).hexdigest() != expected_sha
        ):
            return False
    return True


def _safe_remove_restore_home(target_home: Path, expected_parent: Path) -> None:
    resolved = target_home.resolve()
    parent = expected_parent.resolve()
    if (
        not is_relative_to(resolved, parent)
        or resolved == parent
        or not resolved.name.startswith("trusb-handoff-")
    ):
        raise RuntimeError(
            f"Refusing to remove unexpected Handoff restore Home: {resolved}"
        )
    if resolved.exists():
        shutil.rmtree(resolved)


def main() -> int:
    args = build_parser().parse_args()
    home = Path(args.home).resolve()
    if not home.is_dir():
        raise FileNotFoundError(f"TraceUSB home not found: {home}")
    if not (home / "backend" / "app").is_dir():
        raise FileNotFoundError(f"TraceUSB backend not found under Home: {home}")

    if not args.skip_manifest_verify:
        manifest_status = verify_package_manifest_before_smoke(home)
        if not manifest_status["manifest_verified"]:
            _print_results(manifest_status)
            return 1

    prepare_smoke_case_target(home, args.case_id)
    _prepare_export_targets(home, args.case_id)
    source_owned = True
    target_parent = home.parent
    target_home = Path(
        tempfile.mkdtemp(
            prefix="trusb-handoff-",
            dir=target_parent,
        )
    ).resolve()
    sys.path.insert(0, str(home / "backend"))

    results: dict[str, Any] = {
        "handoff_schema_v1": False,
        "handoff_fixed_seven_members": False,
        "handoff_component_hashes_valid": False,
        "handoff_open_projection_portable": False,
        "handoff_control_payload_secret_safe": False,
        "handoff_contains_complete_case_archive": False,
        "handoff_history_ready": False,
        "handoff_downloads_hash_valid": False,
        "handoff_same_home_conflict_rejected": False,
        "handoff_secondary_home_restored": False,
        "handoff_restored_evidence_bytes_exact": False,
        "handoff_restored_command_output_exact": False,
        "handoff_restored_paths_rewritten": False,
        "handoff_restored_audit_authority_valid": False,
        "handoff_no_llm_or_command_execution": False,
        "handoff_tool_boundary_current_exact_42": False,
        "handoff_synthetic_local_only": True,
    }
    exported: dict[str, Any] = {}
    archive_cleanup: dict[str, Any] = {}
    original_secret = os.environ.get("MiniMax_API_KEY")
    try:
        os.environ["MiniMax_API_KEY"] = SYNTHETIC_SECRET

        from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER
        from app.core.paths import RuntimePaths
        from app.services.case_archive import CaseArchiveConflictError
        from app.services.case_read import (
            list_audit_events,
            list_commands,
            list_evidence,
            read_case,
        )
        from app.services.command_executor import execute_command
        from app.services.evidence import import_file_as_evidence
        from app.services.investigation_handoff import (
            export_investigation_handoff,
            list_investigation_handoffs,
            resolve_investigation_handoff_download,
            restore_investigation_handoff,
        )
        from app.services.investigation_tools import InvestigationToolRegistry
        from app.services.log_import import import_evidence_path
        from app.services.reports import save_final_report_draft_artifact
        from app.services.agent_tools import run_agent_tool

        runtime = RuntimePaths.from_home(home)
        run_agent_tool(
            runtime,
            args.case_id,
            "scenario_load",
            {"scenario_id": "multi-hop-trace-002"},
        )
        case_dir = runtime.case_dir(args.case_id)
        raw_source = case_dir / "imports" / "handoff-portable-firewall.csv"
        raw_source.write_bytes(RAW_LOG)
        raw_evidence = import_evidence_path(
            runtime,
            args.case_id,
            raw_source,
            "firewall_log",
        )
        screenshot_source = case_dir / "imports" / "handoff-portable-screen.png"
        screenshot_source.write_bytes(SCREENSHOT_BYTES)
        screenshot_evidence = import_file_as_evidence(
            runtime,
            args.case_id,
            screenshot_source,
            "screenshot",
            99,
        )
        command = execute_command(
            runtime,
            case_id=args.case_id,
            command_id="CMD-HANDOFF-PORTABLE-0001",
            command_text="echo traceusb-handoff-portable",
            shell_type="cmd",
            timeout_seconds=30,
        )
        save_final_report_draft_artifact(runtime, args.case_id)

        exported = export_investigation_handoff(runtime, args.case_id)
        archive_id = str(exported.get("case_archive", {}).get("archive_id") or "")
        archive_cleanup = {
            "archive_dir_rel_path": (
                f"exports/case-archives/{args.case_id}/{archive_id}"
            )
        }
        results["handoff_schema_v1"] = (
            exported.get("schema_version")
            == "traceusb.investigation_handoff.v1"
            and exported.get("case_id") == args.case_id
            and exported.get("component_count") == 6
            and len(str(exported.get("zip_sha256") or "")) == 64
        )

        handoff_zip = Path(str(exported["zip_abs_path"]))
        outer_bytes = handoff_zip.read_bytes()
        with zipfile.ZipFile(io.BytesIO(outer_bytes)) as outer:
            outer_names = set(outer.namelist())
            outer_manifest = json.loads(
                outer.read("manifest.json").decode("utf-8")
            )
            snapshot = json.loads(
                outer.read("open/case-snapshot.json").decode("utf-8")
            )
            nested_bytes = outer.read("traceusb/case-archive.zip")
            control_payload = b"\n".join(
                outer.read(name)
                for name in (
                    "manifest.json",
                    "README.zh-CN.md",
                    "README.en-US.md",
                    "open/case-snapshot.json",
                    "traceusb/case-archive-manifest.json",
                    "traceusb/case-archive-manifest.md",
                )
            )
            results["handoff_fixed_seven_members"] = (
                len(outer.infolist()) == 7
                and outer_names == EXPECTED_OUTER_MEMBERS
            )
            results["handoff_component_hashes_valid"] = (
                _component_hashes_match(outer, outer_manifest)
                and sha256(outer_bytes).hexdigest()
                == exported.get("zip_sha256")
            )
            results["handoff_open_projection_portable"] = (
                snapshot.get("case_id") == args.case_id
                and snapshot.get("summary", {}).get("evidence_count", 0) >= 2
                and snapshot.get("summary", {}).get("command_count", 0) >= 1
                and snapshot.get("authority", {}).get(
                    "host_absolute_paths_omitted"
                )
                is True
                and not _has_absolute_metadata(snapshot)
                and str(home).encode("utf-8") not in control_payload
            )
            results["handoff_control_payload_secret_safe"] = (
                SYNTHETIC_SECRET.encode("utf-8") not in control_payload
                and b"MiniMax_API_KEY=" not in control_payload
            )

        with zipfile.ZipFile(io.BytesIO(nested_bytes)) as nested:
            nested_names = set(nested.namelist())
            nested_manifest = json.loads(
                nested.read("manifest.json").decode("utf-8")
            )
            results["handoff_contains_complete_case_archive"] = (
                nested_manifest.get("case_id") == args.case_id
                and nested_manifest.get("archive_id") == archive_id
                and f"case/{args.case_id}/case.db" in nested_names
                and any(
                    name.startswith(f"case/{args.case_id}/evidence/raw/")
                    for name in nested_names
                )
                and any(
                    name.startswith(f"case/{args.case_id}/evidence/commands/")
                    for name in nested_names
                )
            )

        history = list_investigation_handoffs(
            runtime,
            args.case_id,
            limit=20,
        )
        history_item = next(
            (
                item
                for item in history.get("handoffs", [])
                if item.get("handoff_id") == exported.get("handoff_id")
            ),
            {},
        )
        results["handoff_history_ready"] = (
            history.get("schema_version")
            == "traceusb.investigation_handoff.list.v2"
            and history_item.get("status") == "ready"
            and history_item.get("warnings") == []
            and history_item.get("zip_sha256") == exported.get("zip_sha256")
        )
        results["handoff_continuation_readiness_valid"] = (
            results["handoff_history_ready"]
            and isinstance(history_item.get("continuation_readiness"), dict)
            and history_item["continuation_readiness"].get("schema_version")
            == "traceusb.investigation_handoff.readiness.v1"
            and history_item["continuation_readiness"].get("status")
            in {"ready", "review_required"}
            and history_item["continuation_readiness"].get("confirmed_fact") is False
        )

        download_expectations = {
            "zip": exported["zip_sha256"],
            "manifest_json": exported["manifest_json_sha256"],
            "snapshot_json": exported["snapshot_json_sha256"],
            "readme_zh": exported["readme_zh_sha256"],
            "readme_en": exported["readme_en_sha256"],
        }
        download_checks = []
        for artifact, expected_sha in download_expectations.items():
            resolved = resolve_investigation_handoff_download(
                runtime,
                args.case_id,
                str(exported["handoff_id"]),
                artifact,
            )
            download_checks.append(
                resolved["path"].is_file()
                and resolved["sha256"] == expected_sha
                and sha256(resolved["path"].read_bytes()).hexdigest()
                == expected_sha
            )
        results["handoff_downloads_hash_valid"] = all(download_checks)

        try:
            restore_investigation_handoff(
                runtime,
                io.BytesIO(outer_bytes),
                "investigation-handoff.zip",
            )
        except CaseArchiveConflictError:
            results["handoff_same_home_conflict_rejected"] = True

        target_runtime = RuntimePaths.from_home(target_home)
        restored = restore_investigation_handoff(
            target_runtime,
            io.BytesIO(outer_bytes),
            "investigation-handoff.zip",
        )
        restored_case = read_case(target_runtime, args.case_id)
        restored_evidence = list_evidence(target_runtime, args.case_id)
        restored_commands = list_commands(target_runtime, args.case_id)
        restored_audits = list_audit_events(target_runtime, args.case_id)

        raw_restored = next(
            (
                item
                for item in restored_evidence
                if item.get("evidence_id") == raw_evidence.evidence_id
            ),
            {},
        )
        screenshot_restored = next(
            (
                item
                for item in restored_evidence
                if item.get("evidence_id") == screenshot_evidence.evidence_id
            ),
            {},
        )
        command_restored = next(
            (
                item
                for item in restored_commands
                if item.get("command_id") == command.command_id
            ),
            {},
        )
        results["handoff_secondary_home_restored"] = (
            restored.get("schema_version")
            == "traceusb.investigation_handoff.restore.v1"
            and restored_case.get("case_id") == args.case_id
            and is_relative_to(
                Path(str(restored_case.get("case_dir_abs") or "")),
                target_home,
            )
        )
        results["handoff_restored_evidence_bytes_exact"] = (
            Path(str(raw_restored.get("stored_abs_path") or "")).read_bytes()
            == RAW_LOG
            and Path(
                str(screenshot_restored.get("stored_abs_path") or "")
            ).read_bytes()
            == SCREENSHOT_BYTES
        )
        results["handoff_restored_command_output_exact"] = (
            command_restored.get("output_sha256") == command.output_sha256
            and Path(
                str(command_restored.get("stdout_abs_path") or "")
            ).read_bytes()
            == Path(command.stdout_abs_path).read_bytes()
            and Path(
                str(command_restored.get("stderr_abs_path") or "")
            ).read_bytes()
            == Path(command.stderr_abs_path).read_bytes()
        )
        rewrite_counts = restored.get("path_rewrite_counts", {})
        results["handoff_restored_paths_rewritten"] = (
            int(rewrite_counts.get("cases", 0)) >= 1
            and int(rewrite_counts.get("evidence", 0)) >= 1
            and int(rewrite_counts.get("commands", 0)) >= 1
            and all(
                is_relative_to(
                    Path(str(item.get("stored_abs_path") or "")),
                    target_home,
                )
                for item in restored_evidence
            )
            and all(
                is_relative_to(
                    Path(str(item.get("stdout_abs_path") or "")),
                    target_home,
                )
                and is_relative_to(
                    Path(str(item.get("stderr_abs_path") or "")),
                    target_home,
                )
                for item in restored_commands
            )
        )
        results["handoff_restored_audit_authority_valid"] = (
            restored.get("audit", {}).get("action_type")
            == "investigation.handoff.restored"
            and any(
                item.get("action_type") == "case.archive.restored"
                for item in restored_audits
            )
            and any(
                item.get("action_type") == "investigation.handoff.restored"
                for item in restored_audits
            )
        )
        results["handoff_no_llm_or_command_execution"] = (
            exported.get("side_effects", {}).get("calls_llm") is False
            and exported.get("side_effects", {}).get("executes_commands")
            is False
            and restored.get("side_effects", {}).get("calls_llm") is False
            and restored.get("side_effects", {}).get("executes_commands")
            is False
        )
        manifest_names = [
            item.name for item in InvestigationToolRegistry(runtime).manifest()
        ]
        results["handoff_tool_boundary_current_exact_42"] = (
            manifest_names == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
            and len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and "investigation_handoff_export" not in manifest_names
        )

        required = [
            key
            for key in results
            if key
            not in {
                "handoff_synthetic_local_only",
            }
        ]
        results["handoff_portable_probe_pass"] = all(
            results[key] is True for key in required
        )
        serialized = json.dumps(results, ensure_ascii=False, sort_keys=True)
        if SYNTHETIC_SECRET in serialized or "MiniMax_API_KEY=" in serialized:
            results["handoff_portable_probe_pass"] = False
        _print_results(results)
        return 0 if results["handoff_portable_probe_pass"] else 1
    finally:
        if original_secret is None:
            os.environ.pop("MiniMax_API_KEY", None)
        else:
            os.environ["MiniMax_API_KEY"] = original_secret
        if not args.keep_restore_home:
            _safe_remove_restore_home(target_home, target_parent)
        if source_owned and not args.keep_case:
            remove_smoke_investigation_handoff_export(
                home,
                args.case_id,
                exported,
                owned_by_this_run=True,
            )
            remove_smoke_case_archive_export(
                home,
                args.case_id,
                archive_cleanup,
                owned_by_this_run=True,
            )
            remove_smoke_restore_tmp(home, owned_by_this_run=True)
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
