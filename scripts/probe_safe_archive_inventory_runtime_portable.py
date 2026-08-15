from __future__ import annotations

import argparse
from io import BytesIO
import importlib.util
import json
import os
from pathlib import Path
import stat
import struct
import sys
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4
import warnings
import zipfile


sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_safe_archive_runtime_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260729-PORTABLE-SAFE-ARCHIVE"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-SAFE-ARCHIVE-PROBE"
SYNTHETIC_SECRET = "safe-archive-probe-secret-must-not-leak"
SYNTHETIC_MEMBER_CONTENT = "member-content-must-never-be-model-visible"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run an offline durable MCP Runtime Safe Archive Inventory probe "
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
        help="Fresh synthetic Case ID owned by this probe.",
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
        "--keep-case",
        action="store_true",
        help="Keep the synthetic Case directory after the probe.",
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
        "threadId": "thread-portable-safe-archive",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-safe-archive",
            "turn_id": "turn-portable-safe-archive",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _patch_member_headers(
    payload: bytes,
    name: str,
    *,
    flag_bits_or: int = 0,
    compression_method: int | None = None,
) -> bytes:
    data = bytearray(payload)
    encoded_name = name.encode("utf-8")
    for signature, name_length_offset, name_offset, flag_offset, method_offset in (
        (b"PK\x03\x04", 26, 30, 6, 8),
        (b"PK\x01\x02", 28, 46, 8, 10),
    ):
        offset = 0
        matched = False
        while True:
            offset = data.find(signature, offset)
            if offset < 0:
                break
            name_length = struct.unpack_from(
                "<H",
                data,
                offset + name_length_offset,
            )[0]
            member_name = bytes(
                data[
                    offset + name_offset : offset + name_offset + name_length
                ]
            )
            if member_name == encoded_name:
                flags = struct.unpack_from("<H", data, offset + flag_offset)[0]
                struct.pack_into(
                    "<H",
                    data,
                    offset + flag_offset,
                    flags | flag_bits_or,
                )
                if compression_method is not None:
                    struct.pack_into(
                        "<H",
                        data,
                        offset + method_offset,
                        compression_method,
                    )
                matched = True
            offset += 4
        if not matched:
            raise AssertionError(f"ZIP member header not found: {name}")
    return bytes(data)


def _patch_multidisk(payload: bytes) -> bytes:
    data = bytearray(payload)
    eocd = data.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise AssertionError("Synthetic ZIP EOCD not found.")
    struct.pack_into("<H", data, eocd + 4, 1)
    struct.pack_into("<H", data, eocd + 6, 1)
    return bytes(data)


def build_synthetic_safe_archive() -> bytes:
    payload = BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(
            payload,
            "w",
            compression=zipfile.ZIP_DEFLATED,
        ) as archive:
            archive.writestr(
                "logs/调查记录-"
                + ("非常长的Unicode路径-" * 12)
                + ".csv",
                SYNTHETIC_MEMBER_CONTENT,
            )
            archive.writestr("nested/sample.zip", "not-opened")
            archive.writestr("../escape.txt", "unsafe-name-only")
            archive.writestr("duplicate.txt", "one")
            archive.writestr("duplicate.txt", "two")
            archive.writestr("Readme.txt", "one")
            archive.writestr("README.TXT", "two")
            archive.writestr("caf\u00e9.txt", "one")
            archive.writestr("cafe\u0301.txt", "two")
            archive.writestr("encrypted.bin", "metadata-only")
            archive.writestr("unsupported.bin", "metadata-only")
            archive.writestr("empty/", b"")
            link = zipfile.ZipInfo("link-to-log")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, "logs/target.log")
    patched = _patch_member_headers(
        payload.getvalue(),
        "encrypted.bin",
        flag_bits_or=0x1,
    )
    return _patch_member_headers(
        patched,
        "unsupported.bin",
        compression_method=99,
    )


def _case_file_names(case_dir: Path) -> set[str]:
    return {
        path.relative_to(case_dir).as_posix()
        for path in case_dir.rglob("*")
        if path.is_file()
    }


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
    temp_dir = TemporaryDirectory(prefix="traceusb-safe-archive-probe-")
    temp_root = Path(temp_dir.name)

    results: dict[str, Any] = {
        "safe_archive_tool_boundary_exact_42": False,
        "safe_archive_import_binary_safe": False,
        "safe_archive_durable_completed": False,
        "safe_archive_metadata_observations_valid": False,
        "safe_archive_local_headers_valid": False,
        "safe_archive_completed_replay_without_reread": False,
        "safe_archive_tamper_new_call_fail_closed": False,
        "safe_archive_controlled_failures_valid": False,
        "safe_archive_projection_secret_path_raw_safe": False,
        "safe_archive_no_extraction_or_domain_side_effects": False,
        "safe_archive_cleanup_owned_case": not args.keep_case,
        "safe_archive_synthetic_local_only": True,
    }
    original_key = os.environ.get("MiniMax_API_KEY")
    os.environ["MiniMax_API_KEY"] = SYNTHETIC_SECRET
    tampered_path: Path | None = None
    original_archive_bytes: bytes | None = None
    try:
        from app.application.agent_runtime import (
            TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
            TurnStarted,
        )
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
        from app.services.investigation_store import SQLiteRuntimeProjectionStore
        from app.services.investigation_tools import InvestigationToolRegistry
        from app.services.log_import import import_evidence_path
        from app.services.runtime_event_projector import RuntimeEventProjector

        runtime = RuntimePaths.from_home(home)
        case = create_case_workspace(
            runtime,
            args.case_id,
            "Portable Safe Archive Inventory Probe",
            "TraceUSB Local Synthetic Lab",
        )
        archive_bytes = build_synthetic_safe_archive()
        archive_source = temp_root / "synthetic-safe-archive.zip"
        archive_source.write_bytes(archive_bytes)
        imported = import_evidence_path(
            runtime,
            args.case_id,
            archive_source,
            "archive_file",
        )

        invalid_source = temp_root / "invalid.zip"
        invalid_source.write_bytes(b"not-a-zip")
        invalid = import_evidence_path(
            runtime,
            args.case_id,
            invalid_source,
            "archive_file",
        )
        truncated_source = temp_root / "truncated.zip"
        truncated_source.write_bytes(archive_bytes[:-22])
        truncated = import_evidence_path(
            runtime,
            args.case_id,
            truncated_source,
            "archive_file",
        )
        multidisk_source = temp_root / "multidisk.zip"
        multidisk_source.write_bytes(_patch_multidisk(archive_bytes))
        multidisk = import_evidence_path(
            runtime,
            args.case_id,
            multidisk_source,
            "archive_file",
        )
        results["safe_archive_import_binary_safe"] = (
            imported.source_type == "archive_file"
            and imported.detected_format == "zip"
            and imported.raw_preview.get("binary") is True
            and imported.raw_preview.get("members_inventory_performed") is False
            and all(not values for values in imported.ioc_summary.values())
        )

        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["safe_archive_tool_boundary_exact_42"] = (
            manifest_names == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
            and len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and "safe_archive_inventory" in manifest_names
            and "windows_host_collect" in manifest_names
            and "windows_persistence_collect" in manifest_names
        )

        store = SQLiteRuntimeProjectionStore(runtime)
        run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=args.case_id,
                goal="Inventory a synthetic ZIP without reading member content.",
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
            user_message="Inspect the synthetic archive metadata only.",
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-safe-archive",
                turn_id="turn-portable-safe-archive",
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
        tasks_before = list_tasks(runtime, args.case_id)
        commands_before = list_commands(runtime, args.case_id)
        graph_before = read_graph(runtime, args.case_id)
        files_before = _case_file_names(case.case_dir_abs)

        metadata = _runtime_metadata("call-portable-safe-archive")
        first = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="safe_archive_inventory",
            arguments={"evidence_id": imported.evidence_id},
            runtime_metadata=metadata,
        )
        structured = bridge.structured_outcome(
            "safe_archive_inventory",
            first,
        )
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(structured, ensure_ascii=False),
            strict=True,
        )
        details = first.details
        archive = details.get("archive", {})
        collisions = archive.get("collision_group_counts", {})
        results["safe_archive_durable_completed"] = (
            first.status is ToolCallStatus.COMPLETED
            and details.get("schema_version")
            == "traceusb.safe_archive_inventory.v2"
            and first.evidence_refs == [imported.evidence_id]
            and not any(first.side_effects.model_dump().values())
        )
        results["safe_archive_metadata_observations_valid"] = (
            archive.get("member_count") == 13
            and archive.get("encrypted_member_count") == 1
            and archive.get("nested_archive_candidate_count") == 1
            and archive.get("unsafe_path_member_count") == 1
            and archive.get("unsupported_compression_member_count") == 1
            and archive.get("link_member_count") == 1
            and collisions.get("exact_duplicate", 0) >= 1
            and collisions.get("casefold", 0) >= 1
            and collisions.get("unicode_nfc", 0) >= 1
            and details.get("extraction_policy", {}).get("blocked") is True
            and details.get("coverage", {}).get("central_directory_complete")
            is True
            and details.get("coverage", {}).get("local_headers_complete") is True
            and details.get("coverage", {}).get("local_headers_consistent") is True
            and archive.get("local_header_inconsistent_member_count") == 0
            and archive.get("member_extent_overlap_count") == 0
            and details.get("member_content_read") is False
            and details.get("members_extracted") is False
            and details.get("confirmed_fact") is False
            and details.get("malware_confirmed") is False
            and details.get("incident_attribution") is False
        )
        results["safe_archive_local_headers_valid"] = (
            details.get("coverage", {}).get("local_headers_complete") is True
            and details.get("coverage", {}).get("local_headers_consistent") is True
            and details.get("coverage", {}).get("local_headers_validated") is True
            and archive.get("local_header_inconsistent_member_count") == 0
            and archive.get("member_extent_overlap_count") == 0
            and all(
                item.get("local_header", {}).get("status") == "consistent"
                for item in details.get("members", [])
                if isinstance(item, dict)
            )
        )

        imported_record = next(
            item
            for item in evidence_before
            if item["evidence_id"] == imported.evidence_id
        )
        tampered_path = runtime.abs_from_rel(imported_record["stored_rel_path"])
        original_archive_bytes = tampered_path.read_bytes()
        tampered_path.write_bytes(b"tampered-after-completed-tool-call")
        replay = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="safe_archive_inventory",
            arguments={"evidence_id": imported.evidence_id},
            runtime_metadata=metadata,
        )
        results["safe_archive_completed_replay_without_reread"] = replay == first

        rejected = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="safe_archive_inventory",
            arguments={"evidence_id": imported.evidence_id},
            runtime_metadata=_runtime_metadata(
                "call-portable-safe-archive-tampered-new"
            ),
        )
        results["safe_archive_tamper_new_call_fail_closed"] = (
            rejected.status is ToolCallStatus.FAILED
            and rejected.error_code == "safe_archive_evidence_invalid"
            and rejected.details.get("members_extracted") is False
            and rejected.details.get("confirmed_fact") is False
        )
        tampered_path.write_bytes(original_archive_bytes)
        tampered_path = None
        original_archive_bytes = None

        failure_expectations = (
            (invalid.evidence_id, "archive_invalid_zip", "invalid"),
            (truncated.evidence_id, "archive_invalid_zip", "truncated"),
            (
                multidisk.evidence_id,
                "archive_multidisk_unsupported",
                "multidisk",
            ),
        )
        controlled = []
        for evidence_id, expected_code, suffix in failure_expectations:
            outcome = bridge.call_tool(
                grant.capability,
                runtime_instance_id=RUNTIME_INSTANCE_ID,
                tool_name="safe_archive_inventory",
                arguments={"evidence_id": evidence_id},
                runtime_metadata=_runtime_metadata(
                    f"call-portable-safe-archive-{suffix}"
                ),
            )
            controlled.append(
                outcome.status is ToolCallStatus.FAILED
                and outcome.error_code == expected_code
                and outcome.details.get("members_extracted") is False
                and outcome.details.get("confirmed_fact") is False
            )
        results["safe_archive_controlled_failures_valid"] = all(controlled)

        serialized = json.dumps(
            structured,
            ensure_ascii=False,
            sort_keys=True,
        )
        results["safe_archive_projection_secret_path_raw_safe"] = (
            SYNTHETIC_SECRET not in serialized
            and SYNTHETIC_MEMBER_CONTENT not in serialized
            and str(home) not in serialized
            and "stored_abs_path" not in serialized
            and '"archive_comment":' not in serialized
            and '"member_comment":' not in serialized
            and '"extra_field":' not in serialized
            and '"raw_member_bytes":' not in serialized
        )
        results["safe_archive_no_extraction_or_domain_side_effects"] = (
            list_evidence(runtime, args.case_id) == evidence_before
            and list_audit_events(runtime, args.case_id) == audits_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and list_commands(runtime, args.case_id) == commands_before
            and read_graph(runtime, args.case_id) == graph_before
            and _case_file_names(case.case_dir_abs) == files_before
            and not any(
                value in path.lower()
                for path in files_before
                for value in (
                    "escape.txt",
                    "duplicate.txt",
                    "readme.txt",
                    "encrypted.bin",
                    "unsupported.bin",
                    "sample.zip",
                )
            )
        )

        required = [
            value
            for key, value in results.items()
            if key != "safe_archive_synthetic_local_only"
        ]
        results["safe_archive_portable_probe_pass"] = all(required)
        _print_results(results)
        return 0 if results["safe_archive_portable_probe_pass"] else 1
    finally:
        if tampered_path is not None and original_archive_bytes is not None:
            tampered_path.write_bytes(original_archive_bytes)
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
