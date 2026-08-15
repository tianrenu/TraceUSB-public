from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import struct
import sys
from typing import Any
from uuid import uuid4

sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_pcap_protocol_runtime_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260729-PORTABLE-PCAP-PROTOCOL"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-PCAP-PROTOCOL-PROBE"
SYNTHETIC_SECRET = "pcap-protocol-probe-secret-must-not-leak"
EXPECTED_FIXTURE_SIZE = 518
EXPECTED_FIXTURE_SHA256 = (
    "7a73ed358e17f16430d580bd34db28354ac58ac4d463057f0e276a2ca9866987"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run an offline durable MCP Runtime deep-PCAP probe against a "
            "TraceUSB source or packaged home with a prepared locked TShark "
            "4.6.7 Tool Pack."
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
            "<home>/backend for a packaged probe."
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
        help=(
            "Skip strict package-manifest verification. Required only after "
            "an explicitly prepared local TShark Pack has been added to an "
            "otherwise verified source-only package."
        ),
    )
    return parser


def _print_results(results: dict[str, Any]) -> None:
    for key, value in results.items():
        print(f"{key}={value}")


def _runtime_metadata(call_id: str) -> dict[str, Any]:
    return {
        "threadId": "thread-portable-pcap-protocol",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-pcap-protocol",
            "turn_id": "turn-portable-pcap-protocol",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _ethernet_ipv4_packet(
    *,
    source_ip: str,
    destination_ip: str,
    protocol: int,
    identification: int,
    transport_payload: bytes,
) -> bytes:
    ethernet = (
        b"\x00\x11\x22\x33\x44\x55"
        + b"\x66\x77\x88\x99\xaa\xbb"
        + b"\x08\x00"
    )
    ipv4 = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        20 + len(transport_payload),
        identification,
        0,
        64,
        protocol,
        0,
        ipaddress.IPv4Address(source_ip).packed,
        ipaddress.IPv4Address(destination_ip).packed,
    )
    return ethernet + ipv4 + transport_payload


def _udp_packet(
    *,
    source_ip: str,
    destination_ip: str,
    source_port: int,
    destination_port: int,
    identification: int,
    payload: bytes,
) -> bytes:
    udp = struct.pack(
        "!HHHH",
        source_port,
        destination_port,
        8 + len(payload),
        0,
    )
    return _ethernet_ipv4_packet(
        source_ip=source_ip,
        destination_ip=destination_ip,
        protocol=17,
        identification=identification,
        transport_payload=udp + payload,
    )


def _tcp_packet(
    *,
    source_ip: str,
    destination_ip: str,
    source_port: int,
    destination_port: int,
    identification: int,
    payload: bytes,
) -> bytes:
    tcp = struct.pack(
        "!HHIIHHHH",
        source_port,
        destination_port,
        1,
        1,
        (5 << 12) | 0x018,
        65_535,
        0,
        0,
    )
    return _ethernet_ipv4_packet(
        source_ip=source_ip,
        destination_ip=destination_ip,
        protocol=6,
        identification=identification,
        transport_payload=tcp + payload,
    )


def _dns_name(value: str) -> bytes:
    return b"".join(
        bytes([len(label)]) + label.encode("ascii")
        for label in value.split(".")
    ) + b"\x00"


def build_synthetic_deep_pcap() -> bytes:
    """Build four harmless RFC-reserved DNS, HTTP and TLS packets."""

    qname = _dns_name("example.test")
    dns_query = (
        struct.pack("!HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0)
        + qname
        + struct.pack("!HH", 1, 1)
    )
    dns_response = (
        struct.pack("!HHHHHH", 0x1234, 0x8180, 1, 1, 0, 0)
        + qname
        + struct.pack("!HH", 1, 1)
        + b"\xc0\x0c"
        + struct.pack("!HHIH", 1, 1, 60, 4)
        + ipaddress.IPv4Address("203.0.113.23").packed
    )
    http_request = (
        b"GET /login?x=1 HTTP/1.1\r\n"
        b"Host: example.test\r\n"
        b"User-Agent: TraceUSB-Synthetic\r\n\r\n"
    )
    tls_client_hello = bytes.fromhex(
        "160301004e0100004a0303"
        "000102030405060708090a0b0c0d0e0f"
        "101112131415161718191a1b1c1d1e1f"
        "00000213010100001f"
        "00000014001200000f63322e6578616d706c652e74657374"
        "002b0003020304"
    )
    packets = [
        _udp_packet(
            source_ip="192.0.2.10",
            destination_ip="198.51.100.53",
            source_port=53_000,
            destination_port=53,
            identification=1,
            payload=dns_query,
        ),
        _udp_packet(
            source_ip="198.51.100.53",
            destination_ip="192.0.2.10",
            source_port=53,
            destination_port=53_000,
            identification=2,
            payload=dns_response,
        ),
        _tcp_packet(
            source_ip="192.0.2.10",
            destination_ip="203.0.113.80",
            source_port=51_000,
            destination_port=80,
            identification=3,
            payload=http_request,
        ),
        _tcp_packet(
            source_ip="192.0.2.10",
            destination_ip="203.0.113.23",
            source_port=52_000,
            destination_port=443,
            identification=4,
            payload=tls_client_hello,
        ),
    ]
    content = bytearray(
        b"\xd4\xc3\xb2\xa1"
        + struct.pack("<HHIIII", 2, 4, 0, 0, 65_535, 1)
    )
    for offset, packet in enumerate(packets):
        content.extend(
            struct.pack(
                "<IIII",
                1_700_000_000 + offset,
                123_456,
                len(packet),
                len(packet),
            )
        )
        content.extend(packet)
    return bytes(content)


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
        "pcap_protocol_fixture_deterministic": False,
        "pcap_protocol_toolpack_ready_sanitized": False,
        "pcap_protocol_tool_boundary_exact_42": False,
        "pcap_protocol_actual_engine_once": False,
        "pcap_protocol_durable_completed": False,
        "pcap_protocol_coverage_complete": False,
        "pcap_protocol_dns_tls_http_flow_valid": False,
        "pcap_protocol_hint_projection_valid": False,
        "pcap_protocol_process_bounds_valid": False,
        "pcap_protocol_completed_replay_exact": False,
        "pcap_protocol_evidence_gate_fail_closed": False,
        "pcap_protocol_projection_secret_path_raw_safe": False,
        "pcap_protocol_no_forbidden_domain_writes": False,
        "pcap_protocol_scratch_cleanup_complete": False,
        "pcap_protocol_cleanup_owned_case": not args.keep_case,
        "pcap_protocol_synthetic_local_only": True,
    }
    tampered_path: Path | None = None
    original_bytes: bytes | None = None
    original_analyzer = None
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
        from app.services.tshark_toolpack import inspect_tshark_toolpack

        runtime = RuntimePaths.from_home(home)
        readiness = inspect_tshark_toolpack(runtime).as_dict()
        readiness_json = json.dumps(readiness, ensure_ascii=False, sort_keys=True)
        results["pcap_protocol_toolpack_ready_sanitized"] = (
            readiness["status"] == "ready"
            and readiness["engine_version"] == "4.6.7"
            and readiness["expected_version"] == "4.6.7"
            and readiness["file_count"] == 44
            and readiness["total_bytes"] == 115_217_362
            and readiness["deep_protocol_analysis_available"] is True
            and readiness["header_pcap_analysis_available"] is True
            and "path" not in readiness_json.lower()
            and str(home) not in readiness_json
        )
        if not results["pcap_protocol_toolpack_ready_sanitized"]:
            results["pcap_protocol_portable_probe_pass"] = False
            _print_results(results)
            return 1

        case = create_case_workspace(
            runtime,
            args.case_id,
            "Portable Runtime PCAP Protocol Probe",
            "TraceUSB Local Synthetic Lab",
        )
        fixture = build_synthetic_deep_pcap()
        fixture_path = case.case_dir_abs / "imports" / "synthetic-deep.pcap"
        fixture_path.parent.mkdir(parents=True, exist_ok=True)
        fixture_path.write_bytes(fixture)
        results["pcap_protocol_fixture_deterministic"] = (
            len(fixture) == EXPECTED_FIXTURE_SIZE
            and sha256(fixture).hexdigest() == EXPECTED_FIXTURE_SHA256
        )
        imported = import_evidence_path(
            runtime,
            args.case_id,
            fixture_path,
            "packet_capture",
        )
        evidence_before = list_evidence(runtime, args.case_id)
        graph_before = read_graph(runtime, args.case_id)
        tasks_before = list_tasks(runtime, args.case_id)
        commands_before = list_commands(runtime, args.case_id)
        audits_before = list_audit_events(runtime, args.case_id)

        engine_calls: list[dict[str, Any]] = []
        original_analyzer = investigation_tools_module.analyze_pcap_protocol_scoped

        def observed_analyzer(*call_args, **call_kwargs):
            engine_calls.append(
                {
                    "evidence_id": call_kwargs.get("evidence_id"),
                    "packet_start": call_kwargs.get("packet_start"),
                }
            )
            return original_analyzer(*call_args, **call_kwargs)

        investigation_tools_module.analyze_pcap_protocol_scoped = observed_analyzer
        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["pcap_protocol_tool_boundary_exact_42"] = (
            manifest_names == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
            and len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and "pcap_analyze" in manifest_names
            and "pcap_protocol_analyze" in manifest_names
        )

        store = SQLiteRuntimeProjectionStore(runtime)
        run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=args.case_id,
                goal=(
                    "Analyze one current-Case synthetic PCAP through the "
                    "locked local protocol Tool."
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
            user_message="Analyze the current-Case packet capture Evidence.",
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-pcap-protocol",
                turn_id="turn-portable-pcap-protocol",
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
            "packet_start": 1,
            "ip_hints": [
                "192.0.2.10",
                "198.51.100.53",
                "203.0.113.23",
            ],
            "domain_hints": [
                "example.test",
                "c2.example.test",
                "absent.example.test",
            ],
            "port_hints": [53, 80, 443],
        }
        metadata = _runtime_metadata("call-portable-pcap-protocol")
        first = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="pcap_protocol_analyze",
            arguments=arguments,
            runtime_metadata=metadata,
        )
        structured = bridge.structured_outcome("pcap_protocol_analyze", first)
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(structured, ensure_ascii=False),
            strict=True,
        )
        details = first.details
        serialized = json.dumps(structured, ensure_ascii=False, sort_keys=True)
        results["pcap_protocol_actual_engine_once"] = (
            len(engine_calls) == 1
            and engine_calls[0]["evidence_id"] == imported.evidence_id
            and engine_calls[0]["packet_start"] == 1
        )
        results["pcap_protocol_durable_completed"] = (
            first.status is ToolCallStatus.COMPLETED
            and first.evidence_refs == [imported.evidence_id]
            and first.artifact_refs == []
            and first.audit_refs == []
            and first.side_effects.executes_command is True
            and first.side_effects.writes_case_db is False
            and first.side_effects.writes_files is False
            and first.side_effects.writes_audit is False
            and first.side_effects.calls_llm is False
            and details["content_type"] == "pcap_protocol_analysis"
            and details["schema_version"] == "traceusb.pcap_protocol_analysis.v1"
            and details["engine"]["name"] == "tshark"
            and details["engine"]["version"] == "4.6.7"
            and details["confirmed_fact"] is False
            and details["malware_confirmed"] is False
            and details["incident_attribution"] is False
        )
        coverage = details["coverage"]
        results["pcap_protocol_coverage_complete"] = (
            coverage["requested_packet_start"] == 1
            and coverage["page_packet_start"] == 1
            and coverage["page_packet_end"] == 4
            and coverage["page_packet_count"] == 4
            and coverage["has_more"] is False
            and coverage["next_packet_start"] is None
            and coverage["capture_eof_observed"] is True
            and coverage["scan_boundary_reached"] is False
            and coverage["coverage_complete_for_capture"] is True
            and coverage["page_boundary_may_limit_reassembly"] is True
        )
        results["pcap_protocol_dns_tls_http_flow_valid"] = (
            details["dns_observations"]["total"] == 2
            and details["dns_observations"]["items"][0]["query_names"]
            == ["example.test"]
            and details["dns_observations"]["items"][1]["answers_ipv4"]
            == ["203.0.113.23"]
            and details["tls_observations"]["total"] == 1
            and details["tls_observations"]["items"][0]["server_names"]
            == ["c2.example.test"]
            and details["http_observations"]["total"] == 1
            and details["http_observations"]["items"][0]["request_methods"]
            == ["GET"]
            and details["http_observations"]["items"][0]["hosts"]
            == ["example.test"]
            and details["flow_summary"]["total"] == 3
        )
        hint_values = {
            (item["kind"], item["value"], item["source"])
            for item in details["hint_matches"]["items"]
        }
        results["pcap_protocol_hint_projection_valid"] = (
            details["hint_matches"]["total"] == 13
            and ("domain", "example.test", "dns.qry.name") in hint_values
            and ("domain", "c2.example.test", "tls.handshake.extensions_server_name")
            in hint_values
            and ("ip", "203.0.113.23", "dns.a") in hint_values
            and ("port", "443", "tcp.dstport") in hint_values
            and "absent.example.test" not in serialized
        )
        results["pcap_protocol_process_bounds_valid"] = (
            0 < details["process_metrics"]["elapsed_seconds"] < 120
            and 0 < details["process_metrics"]["stdout_bytes"] <= 64 * 1024 * 1024
            and 0 <= details["process_metrics"]["stderr_bytes"] <= 256 * 1024
            and 0 < details["process_metrics"]["peak_private_commit_bytes"] < 1024**3
            and details["name_resolution_disabled"] is True
            and details["raw_packet_returned"] is False
            and details["raw_stream_returned"] is False
            and details["file_extraction_performed"] is False
        )

        replay = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="pcap_protocol_analyze",
            arguments=arguments,
            runtime_metadata=metadata,
        )
        durable_after_replay = store.get_run(args.case_id, run.run_id)
        completed_calls = [
            item
            for item in durable_after_replay.tool_calls
            if item.tool_name == "pcap_protocol_analyze"
            and item.status is ToolCallStatus.COMPLETED
        ]
        results["pcap_protocol_completed_replay_exact"] = (
            replay == first
            and len(engine_calls) == 1
            and len(completed_calls) == 1
            and completed_calls[0].attempt_no == 1
        )

        source_record = next(
            item
            for item in evidence_before
            if item["evidence_id"] == imported.evidence_id
        )
        tampered_path = runtime.abs_from_rel(source_record["stored_rel_path"])
        original_bytes = tampered_path.read_bytes()
        tampered_path.write_bytes(b"tampered portable PCAP Evidence")
        rejected = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="pcap_protocol_analyze",
            arguments=arguments,
            runtime_metadata=_runtime_metadata(
                "call-portable-pcap-protocol-tamper"
            ),
        )
        results["pcap_protocol_evidence_gate_fail_closed"] = (
            rejected.status is ToolCallStatus.FAILED
            and rejected.error_code == "pcap_protocol_evidence_invalid"
            and rejected.details["partial_results_returned"] is False
            and rejected.details["confirmed_fact"] is False
            and len(engine_calls) == 1
        )
        tampered_path.write_bytes(original_bytes)
        tampered_path = None
        original_bytes = None

        known_secrets = (
            grant.capability,
            SYNTHETIC_SECRET,
            *get_minimax_api_key_values(runtime.config_dir),
        )
        results["pcap_protocol_projection_secret_path_raw_safe"] = (
            not any(value and value in serialized for value in known_secrets)
            and str(home) not in serialized
            and str(fixture_path) not in serialized
            and "stored_abs_path" not in serialized
            and "source_abs_path" not in serialized
            and '"raw_packet":' not in serialized
            and '"raw_stream":' not in serialized
            and '"packet_bytes":' not in serialized
            and '"payload":' not in serialized
            and "TRACEUSB_RAW_PACKET_MARKER" not in serialized
        )
        results["pcap_protocol_no_forbidden_domain_writes"] = (
            list_evidence(runtime, args.case_id) == evidence_before
            and read_graph(runtime, args.case_id) == graph_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and list_commands(runtime, args.case_id) == commands_before
            and list_audit_events(runtime, args.case_id) == audits_before
        )
        results["pcap_protocol_scratch_cleanup_complete"] = (
            not list(home.glob(".traceusb-tshark-*"))
            and not list(home.glob("**/.traceusb-tshark-*"))
        )

        required = [
            value
            for key, value in results.items()
            if key
            not in {
                "pcap_protocol_cleanup_owned_case",
                "pcap_protocol_synthetic_local_only",
            }
        ]
        results["pcap_protocol_portable_probe_pass"] = all(required)
        _print_results(results)
        return 0 if results["pcap_protocol_portable_probe_pass"] else 1
    finally:
        if original_analyzer is not None:
            investigation_tools_module.analyze_pcap_protocol_scoped = (
                original_analyzer
            )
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
