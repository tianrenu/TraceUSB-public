from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import sys
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4


sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_windows_authenticode_runtime_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260729-PORTABLE-WINDOWS-AUTHENTICODE"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-WINDOWS-AUTHENTICODE-PROBE"
SYNTHETIC_SECRET = "authenticode-probe-secret-must-not-leak"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the Windows-only durable MCP Runtime Authenticode probe "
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
        help="Keep the synthetic Case and imported fixture Evidence.",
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
        "threadId": "thread-portable-windows-authenticode",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-windows-authenticode",
            "turn_id": "turn-portable-windows-authenticode",
        },
        "traceusb/runtimeCallId": call_id,
    }


def build_unsigned_synthetic_pe() -> bytes:
    """Build a harmless PE-shaped fixture that is never executed."""

    dos = bytearray(0x80)
    dos[:2] = b"MZ"
    struct.pack_into("<I", dos, 0x3C, 0x80)
    coff = struct.pack(
        "<4sHHIIIHH",
        b"PE\x00\x00",
        0x8664,
        1,
        1_700_000_000,
        0,
        0,
        0xF0,
        0x2022,
    )
    optional = bytearray(0xF0)
    struct.pack_into("<H", optional, 0, 0x20B)
    struct.pack_into("<I", optional, 16, 0x1000)
    struct.pack_into("<Q", optional, 24, 0x140000000)
    struct.pack_into("<I", optional, 32, 0x1000)
    struct.pack_into("<I", optional, 36, 0x200)
    struct.pack_into("<I", optional, 56, 0x2000)
    struct.pack_into("<H", optional, 68, 3)
    struct.pack_into("<I", optional, 108, 16)
    section = struct.pack(
        "<8sIIIIIIHHI",
        b".text\x00\x00\x00",
        0x200,
        0x1000,
        0x200,
        0x200,
        0,
        0,
        0,
        0,
        0x60000020,
    )
    headers = bytes(dos) + coff + bytes(optional) + section
    headers += b"\x00" * (0x200 - len(headers))
    marker = b"TRACEUSB HARMLESS UNSIGNED AUTHENTICODE FIXTURE"
    return headers + marker + b"\x90" * (0x200 - len(marker))


def mutate_signed_pe(payload: bytes) -> bytes:
    """Flip one byte inside the first section while retaining the certificate."""

    data = bytearray(payload)
    if len(data) < 0x100:
        raise ValueError("Signed fixture is too small.")
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_offset : pe_offset + 4] != b"PE\x00\x00":
        raise ValueError("Signed fixture is not a PE file.")
    section_count = struct.unpack_from("<H", data, pe_offset + 6)[0]
    optional_size = struct.unpack_from("<H", data, pe_offset + 20)[0]
    section_table = pe_offset + 24 + optional_size
    if section_count < 1 or section_table + 40 > len(data):
        raise ValueError("Signed fixture has no bounded section table.")
    raw_size = struct.unpack_from("<I", data, section_table + 16)[0]
    raw_offset = struct.unpack_from("<I", data, section_table + 20)[0]
    if raw_size < 1 or raw_offset + raw_size > len(data):
        raise ValueError("Signed fixture has an invalid first section.")
    mutation_offset = raw_offset + min(raw_size - 1, max(0, raw_size // 2))
    data[mutation_offset] ^= 0x01
    return bytes(data)


def _find_signed_fixture(home: Path) -> Path:
    candidates = (
        home / "runtime" / "python" / "python.exe",
        Path(sys.executable),
    )
    for candidate in candidates:
        try:
            if candidate.is_file() and candidate.suffix.lower() == ".exe":
                return candidate.resolve()
        except OSError:
            continue
    raise FileNotFoundError("No local signed Windows executable fixture found.")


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
        "windows_authenticode_probe_windows": os.name == "nt",
        "windows_authenticode_tool_boundary_exact_42": False,
        "windows_authenticode_signed_valid": False,
        "windows_authenticode_unsigned_not_signed": False,
        "windows_authenticode_mutated_hash_mismatch": False,
        "windows_authenticode_job_object_and_engine_valid": False,
        "windows_authenticode_durable_replay_without_wintrust_rerun": False,
        "windows_authenticode_tamper_new_call_fail_closed": False,
        "windows_authenticode_source_type_fail_closed": False,
        "windows_authenticode_projection_secret_path_raw_safe": False,
        "windows_authenticode_no_fact_or_case_domain_writes": False,
        "windows_authenticode_scratch_cleanup": False,
        "windows_authenticode_cleanup_owned_case": not args.keep_case,
        "windows_authenticode_fixtures_local_only": True,
    }
    if os.name != "nt":
        results["windows_authenticode_portable_probe_pass"] = False
        _print_results(results)
        return 1

    prepare_smoke_case_target(home, args.case_id)
    case_owned = True
    sys.path.insert(0, str(backend_root))
    temp_dir = TemporaryDirectory(prefix="traceusb-authenticode-probe-")
    temp_root = Path(temp_dir.name)

    original_key = os.environ.get("MiniMax_API_KEY")
    os.environ["MiniMax_API_KEY"] = SYNTHETIC_SECRET
    original_analyze = None
    tampered_path: Path | None = None
    original_signed_bytes: bytes | None = None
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
        from app.services.runtime_event_projector import RuntimeEventProjector
        from app.services.windows_authenticode_profile import (
            WINDOWS_AUTHENTICODE_ANALYSIS_SCHEMA,
            WINDOWS_AUTHENTICODE_SCRIPT_SHA256,
        )

        runtime = RuntimePaths.from_home(home)
        case = create_case_workspace(
            runtime,
            args.case_id,
            "Portable Windows Authenticode Probe",
            "TraceUSB Local Synthetic Lab",
        )

        signed_source = temp_root / "signed-python.exe"
        shutil.copyfile(_find_signed_fixture(home), signed_source)
        signed_bytes = signed_source.read_bytes()
        unsigned_source = temp_root / "unsigned-synthetic.exe"
        unsigned_source.write_bytes(build_unsigned_synthetic_pe())
        mutated_source = temp_root / "mutated-signed-python.exe"
        mutated_source.write_bytes(mutate_signed_pe(signed_bytes))
        wrong_source = temp_root / "wrong-source.log"
        wrong_source.write_text("synthetic local log fixture\n", encoding="utf-8")

        signed = import_evidence_path(
            runtime,
            args.case_id,
            signed_source,
            "file_sample",
        )
        unsigned = import_evidence_path(
            runtime,
            args.case_id,
            unsigned_source,
            "file_sample",
        )
        mutated = import_evidence_path(
            runtime,
            args.case_id,
            mutated_source,
            "file_sample",
        )
        wrong = import_evidence_path(
            runtime,
            args.case_id,
            wrong_source,
            "web_log",
        )

        wintrust_calls: list[str] = []
        original_analyze = (
            investigation_tools_module.analyze_windows_authenticode_scoped
        )

        def observed_analyze(*call_args, **call_kwargs):
            wintrust_calls.append(str(call_kwargs.get("evidence_id") or ""))
            return original_analyze(*call_args, **call_kwargs)

        investigation_tools_module.analyze_windows_authenticode_scoped = (
            observed_analyze
        )

        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["windows_authenticode_tool_boundary_exact_42"] = (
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
                goal="Verify three local Authenticode fixtures without execution.",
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
            user_message="Verify local embedded Authenticode signatures offline.",
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-windows-authenticode",
                turn_id="turn-portable-windows-authenticode",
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

        signed_metadata = _runtime_metadata(
            "call-portable-windows-authenticode-signed"
        )
        signed_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_authenticode_analyze",
            arguments={"evidence_id": signed.evidence_id},
            runtime_metadata=signed_metadata,
        )
        signed_structured = bridge.structured_outcome(
            "windows_authenticode_analyze",
            signed_outcome,
        )
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(signed_structured, ensure_ascii=False),
            strict=True,
        )
        signed_details = signed_outcome.details
        signed_trust = signed_details.get("trust", {})
        signed_certificate = signed_details.get("signer_certificate")
        results["windows_authenticode_signed_valid"] = (
            signed_outcome.status is ToolCallStatus.COMPLETED
            and signed_details.get("schema_version")
            == WINDOWS_AUTHENTICODE_ANALYSIS_SCHEMA
            and signed_outcome.evidence_refs == [signed.evidence_id]
            and signed_trust.get("status") == "valid"
            and signed_trust.get("hresult") == "0x00000000"
            and signed_trust.get("signature_present") is True
            and signed_trust.get("signature_integrity_valid") is True
            and isinstance(signed_certificate, dict)
            and bool(signed_certificate.get("subject"))
            and signed_details.get("confirmed_fact") is False
            and signed_details.get("malware_confirmed") is False
        )
        results["windows_authenticode_job_object_and_engine_valid"] = (
            signed_details.get("engine", {}).get("name")
            == "winverifytrust_embedded_offline"
            and signed_details.get("engine", {}).get("job_object_used") is True
            and signed_details.get("engine", {}).get("script_sha256")
            == WINDOWS_AUTHENTICODE_SCRIPT_SHA256
            and signed_details.get("coverage", {}).get(
                "network_retrieval_disabled"
            )
            is True
            and signed_details.get("coverage", {}).get("revocation_checked")
            is False
            and signed_details.get("coverage", {}).get(
                "catalog_signature_checked"
            )
            is False
            and signed_details.get("sample_executed") is False
            and signed_outcome.side_effects.executes_command is True
            and signed_outcome.side_effects.writes_case_db is False
            and signed_outcome.side_effects.writes_files is False
            and signed_outcome.side_effects.writes_audit is False
        )

        signed_record = next(
            item
            for item in evidence_before
            if item["evidence_id"] == signed.evidence_id
        )
        tampered_path = runtime.abs_from_rel(signed_record["stored_rel_path"])
        original_signed_bytes = tampered_path.read_bytes()
        changed = bytearray(original_signed_bytes)
        changed[0x40] ^= 0x01
        tampered_path.write_bytes(changed)
        calls_before_replay = list(wintrust_calls)
        replay = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_authenticode_analyze",
            arguments={"evidence_id": signed.evidence_id},
            runtime_metadata=signed_metadata,
        )
        results[
            "windows_authenticode_durable_replay_without_wintrust_rerun"
        ] = replay == signed_outcome and wintrust_calls == calls_before_replay

        rejected = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_authenticode_analyze",
            arguments={"evidence_id": signed.evidence_id},
            runtime_metadata=_runtime_metadata(
                "call-portable-windows-authenticode-tampered-new"
            ),
        )
        results["windows_authenticode_tamper_new_call_fail_closed"] = (
            rejected.status is ToolCallStatus.FAILED
            and rejected.error_code == "authenticode_evidence_invalid"
            and rejected.details.get("partial_result_returned") is False
            and rejected.details.get("confirmed_fact") is False
            and wintrust_calls == calls_before_replay
        )
        tampered_path.write_bytes(original_signed_bytes)
        tampered_path = None
        original_signed_bytes = None

        unsigned_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_authenticode_analyze",
            arguments={"evidence_id": unsigned.evidence_id},
            runtime_metadata=_runtime_metadata(
                "call-portable-windows-authenticode-unsigned"
            ),
        )
        unsigned_trust = unsigned_outcome.details.get("trust", {})
        results["windows_authenticode_unsigned_not_signed"] = (
            unsigned_outcome.status is ToolCallStatus.COMPLETED
            and unsigned_trust.get("status") == "not_signed"
            and unsigned_trust.get("hresult") == "0x800b0100"
            and unsigned_trust.get("signature_present") is False
            and unsigned_trust.get("signature_integrity_valid") is None
            and unsigned_outcome.details.get("signer_certificate") is None
        )

        mutated_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_authenticode_analyze",
            arguments={"evidence_id": mutated.evidence_id},
            runtime_metadata=_runtime_metadata(
                "call-portable-windows-authenticode-mutated"
            ),
        )
        mutated_trust = mutated_outcome.details.get("trust", {})
        results["windows_authenticode_mutated_hash_mismatch"] = (
            mutated_outcome.status is ToolCallStatus.COMPLETED
            and mutated_trust.get("status") == "hash_mismatch"
            and mutated_trust.get("hresult") == "0x80096010"
            and mutated_trust.get("signature_present") is True
            and mutated_trust.get("signature_integrity_valid") is False
            and isinstance(
                mutated_outcome.details.get("signer_certificate"),
                dict,
            )
        )

        wrong_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="windows_authenticode_analyze",
            arguments={"evidence_id": wrong.evidence_id},
            runtime_metadata=_runtime_metadata(
                "call-portable-windows-authenticode-wrong-source"
            ),
        )
        results["windows_authenticode_source_type_fail_closed"] = (
            wrong_outcome.status is ToolCallStatus.FAILED
            and wrong_outcome.error_code == "authenticode_source_type_invalid"
            and wrong_outcome.details.get("consumed_evidence_ids") == []
            and wrong_outcome.details.get("partial_result_returned") is False
            and len(wintrust_calls) == 3
        )

        serialized = json.dumps(
            [
                signed_structured,
                bridge.structured_outcome(
                    "windows_authenticode_analyze",
                    unsigned_outcome,
                ),
                bridge.structured_outcome(
                    "windows_authenticode_analyze",
                    mutated_outcome,
                ),
            ],
            ensure_ascii=False,
            sort_keys=True,
        )
        known_secrets = (
            grant.capability,
            SYNTHETIC_SECRET,
            *get_minimax_api_key_values(runtime.config_dir),
        )
        results["windows_authenticode_projection_secret_path_raw_safe"] = (
            not any(value and value in serialized for value in known_secrets)
            and str(home) not in serialized
            and str(temp_root) not in serialized
            and signed_source.name not in serialized
            and unsigned_source.name not in serialized
            and mutated_source.name not in serialized
            and "stored_abs_path" not in serialized
            and "stored_rel_path" not in serialized
            and "TargetPath" not in serialized
            and '"raw_payload":' not in serialized
            and signed_details.get("raw_payload_not_returned") is True
            and signed_details.get("host_path_not_returned") is True
        )
        results["windows_authenticode_no_fact_or_case_domain_writes"] = (
            list_evidence(runtime, args.case_id) == evidence_before
            and list_audit_events(runtime, args.case_id) == audits_before
            and list_commands(runtime, args.case_id) == commands_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and read_graph(runtime, args.case_id) == graph_before
            and signed_details.get("advisory_only") is True
            and signed_details.get("confirmed_fact") is False
            and signed_details.get("host_infection_confirmed") is False
            and signed_details.get("incident_attribution") is False
        )
        results["windows_authenticode_scratch_cleanup"] = not (
            runtime.traceusb_home / "_rt"
        ).exists()

        required_keys = (
            "windows_authenticode_probe_windows",
            "windows_authenticode_tool_boundary_exact_42",
            "windows_authenticode_signed_valid",
            "windows_authenticode_unsigned_not_signed",
            "windows_authenticode_mutated_hash_mismatch",
            "windows_authenticode_job_object_and_engine_valid",
            "windows_authenticode_durable_replay_without_wintrust_rerun",
            "windows_authenticode_tamper_new_call_fail_closed",
            "windows_authenticode_source_type_fail_closed",
            "windows_authenticode_projection_secret_path_raw_safe",
            "windows_authenticode_no_fact_or_case_domain_writes",
            "windows_authenticode_scratch_cleanup",
            "windows_authenticode_cleanup_owned_case",
        )
        results["windows_authenticode_portable_probe_pass"] = all(
            results[key] is True for key in required_keys
        )
        _print_results(results)
        return 0 if results["windows_authenticode_portable_probe_pass"] else 1
    except Exception as exc:  # pragma: no cover - probe diagnostic
        results["windows_authenticode_probe_error_type"] = type(exc).__name__
        results["windows_authenticode_portable_probe_pass"] = False
        _print_results(results)
        return 1
    finally:
        if original_analyze is not None:
            try:
                from app.services import (
                    investigation_tools as investigation_tools_module,
                )

                investigation_tools_module.analyze_windows_authenticode_scoped = (
                    original_analyze
                )
            except Exception:
                pass
        if tampered_path is not None and original_signed_bytes is not None:
            tampered_path.write_bytes(original_signed_bytes)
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
