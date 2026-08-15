from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import struct
from typing import Any
from uuid import uuid4

import pytest

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.pcap_protocol_analysis import (
    LOCKED_TSHARK_FIELDS,
    PCAP_PROTOCOL_PAGE_SIZE,
    EkPacket,
    PcapProtocolAnalysisError,
    PcapProtocolEvidenceInvalid,
    PcapProtocolOutputInvalid,
    analyze_pcap_protocol_scoped,
    build_tshark_environment,
    build_tshark_invocation,
    canonical_domain_hints_tuple,
    canonical_ip_hints_tuple,
    canonical_port_hints_tuple,
    parse_tshark_ek,
    project_pcap_protocol_packets,
    validate_packet_start,
)
from app.services.tshark_process import TsharkProcessResult
from app.services.tshark_toolpack import TsharkToolPack, resolve_tshark_toolpack


CASE_ID = "CASE-20260729-PCAP-PROTOCOL"


def _pack(root: Path) -> TsharkToolPack:
    root.mkdir(parents=True, exist_ok=True)
    executable = root / "tshark.exe"
    executable.write_bytes(b"synthetic executable fixture")
    return TsharkToolPack(
        root=root,
        executable=executable,
        engine_version="4.6.7",
        engine_version_first_line=(
            "TShark (Wireshark) 4.6.7 (v4.6.7-0-gb439fb7b47a9)."
        ),
        platform="windows-x64",
        file_count=44,
        total_bytes=115_217_362,
        files_manifest_sha256="d" * 64,
        lock_sha256="e" * 64,
    )


def _result(
    stdout: bytes,
    *,
    return_code: int = 0,
    cancelled: bool = False,
    timed_out: bool = False,
    memory_limit_exceeded: bool = False,
    stdout_limit_exceeded: bool = False,
) -> TsharkProcessResult:
    return TsharkProcessResult(
        pid=1234,
        return_code=return_code,
        stdout=stdout,
        stderr=b"synthetic stderr must never be returned",
        stdout_bytes_observed=len(stdout),
        stderr_bytes_observed=39,
        peak_private_commit_bytes=12_345_678,
        elapsed_seconds=0.125,
        cancelled=cancelled,
        timed_out=timed_out,
        memory_limit_exceeded=memory_limit_exceeded,
        stdout_limit_exceeded=stdout_limit_exceeded,
        stderr_limit_exceeded=False,
        stdout_line_limit_exceeded=False,
        job_object_used=True,
    )


def _ek(*documents: dict[str, Any]) -> bytes:
    lines: list[str] = []
    for document in documents:
        lines.append(json.dumps({"index": {"_index": "packets-synthetic"}}))
        lines.append(
            json.dumps(
                {
                    "timestamp": str(
                        int(float(document["layers"]["frame_time_epoch"][0]) * 1000)
                    ),
                    "layers": document["layers"],
                },
                separators=(",", ":"),
            )
        )
    return ("\n".join(lines) + ("\n" if lines else "")).encode()


def _document(number: int, **layers: list[str]) -> dict[str, Any]:
    return {
        "layers": {
            "frame_number": [str(number)],
            "frame_time_epoch": [f"1700000000.{number:09d}"],
            "frame_len": ["128"],
            "frame_cap_len": ["128"],
            **layers,
        }
    }


def _arp_packet_record() -> bytes:
    destination = b"\xff\xff\xff\xff\xff\xff"
    source = b"\x02\x00\x00\x00\x00\x01"
    ethernet = destination + source + b"\x08\x06"
    arp = (
        struct.pack("!HHBBH", 1, 0x0800, 6, 4, 1)
        + source
        + b"\xc0\x00\x02\x0a"
        + b"\x00" * 6
        + b"\xc0\x00\x02\x01"
    )
    packet = ethernet + arp
    return struct.pack("<IIII", 1_700_000_000, 0, len(packet), len(packet)) + packet


def _write_arp_pcap(path: Path, packet_count: int) -> None:
    global_header = b"\xd4\xc3\xb2\xa1" + struct.pack(
        "<HHIIII",
        2,
        4,
        0,
        0,
        65_535,
        1,
    )
    path.write_bytes(global_header + _arp_packet_record() * packet_count)


def _prepared_tshark_runtime() -> RuntimePaths:
    root = Path(__file__).resolve().parents[2]
    homes = sorted(
        (root / "build").glob("tshark-toolpack-prepare-probe-*"),
        key=lambda path: path.stat().st_mtime_ns,
        reverse=True,
    )
    for home in homes:
        if (
            home.joinpath(
                "packaging",
                "toolpacks",
                "wireshark-tshark-4.6.7.lock.json",
            ).is_file()
            and home.joinpath(
                "tools",
                "wireshark-tshark-4.6.7",
                "tshark.exe",
            ).is_file()
        ):
            return RuntimePaths.from_home(home)
    pytest.skip("prepared locked TShark Tool Pack is not available")


def test_protocol_input_canonicalization_and_packet_pages() -> None:
    assert validate_packet_start(1) == 1
    assert validate_packet_start(20_001) == 20_001
    with pytest.raises(ValueError):
        validate_packet_start(2)
    with pytest.raises(ValueError):
        validate_packet_start(260_001)

    assert canonical_ip_hints_tuple(["192.0.2.1", "2001:db8::1"]) == (
        "192.0.2.1",
        "2001:db8::1",
    )
    assert canonical_domain_hints_tuple(["example.test"]) == ("example.test",)
    assert canonical_port_hints_tuple([0, 443]) == (0, 443)
    with pytest.raises(ValueError):
        canonical_ip_hints_tuple(["192.0.2.01"])
    with pytest.raises(ValueError):
        canonical_domain_hints_tuple(["Example.Test"])
    with pytest.raises(ValueError):
        canonical_port_hints_tuple([443, 443])


def test_invocation_and_environment_are_server_owned_and_secret_free(
    tmp_path: Path,
) -> None:
    pack = _pack(tmp_path / "pack")
    evidence = tmp_path / "capture.pcap"
    scratch = tmp_path / "scratch"
    for name in ("config", "plugins", "extcap", "temp"):
        (scratch / name).mkdir(parents=True, exist_ok=True)

    invocation = build_tshark_invocation(
        pack,
        evidence_path=evidence,
        packet_start=20_001,
        read_endpoint=40_001,
    )
    environment = build_tshark_environment(
        pack,
        scratch,
        inherited={
            "SystemRoot": r"C:\Windows",
            "WINDIR": r"C:\Windows",
            "MiniMax_API_KEY": "must-not-leak",
            "SSLKEYLOGFILE": r"C:\secret.keys",
            "APPDATA": r"C:\Users\operator\AppData",
            "HTTPS_PROXY": "http://secret-proxy",
        },
    )

    assert invocation[:9] == [
        str(pack.executable),
        "-2",
        "-n",
        "-r",
        str(evidence),
        "-c",
        "40001",
        "-Y",
        "frame.number >= 20001",
    ]
    assert invocation.count("-e") == len(LOCKED_TSHARK_FIELDS)
    assert invocation[-2:] == ["-e", "http.content_type"]
    assert "must-not-leak" not in json.dumps(environment)
    assert "SSLKEYLOGFILE" not in environment
    assert "APPDATA" not in environment
    assert "HTTPS_PROXY" not in environment
    assert environment["PATH"] == str(pack.root)
    assert environment["WIRESHARK_PLUGIN_DIR"] == str(scratch / "plugins")


def test_strict_ek_parser_accepts_arrays_and_rejects_schema_drift() -> None:
    stdout = _ek(
        _document(
            1,
            frame_protocols=["eth:ip:udp:dns"],
            ip_src=["192.0.2.10"],
            ip_dst=["198.51.100.53"],
            udp_srcport=["53000"],
            udp_dstport=["53"],
            dns_qry_name=["example.test"],
        )
    )
    packets = parse_tshark_ek(stdout, packet_start=1, read_endpoint=20_001)

    assert len(packets) == 1
    assert packets[0].number == 1
    assert packets[0].values["dns_qry_name"] == ("example.test",)

    malformed = stdout.replace(b'"dns_qry_name"', b'"dns_unknown_field"')
    with pytest.raises(PcapProtocolOutputInvalid):
        parse_tshark_ek(malformed, packet_start=1, read_endpoint=20_001)
    with pytest.raises(PcapProtocolOutputInvalid):
        parse_tshark_ek(stdout.splitlines()[0] + b"\n", packet_start=1, read_endpoint=20_001)
    duplicate = stdout.replace(
        b'"frame_number":["1"]',
        b'"frame_number":["1"],"frame_number":["1"]',
    )
    with pytest.raises(PcapProtocolOutputInvalid):
        parse_tshark_ek(duplicate, packet_start=1, read_endpoint=20_001)


@pytest.mark.parametrize(
    "stdout",
    [
        b"\xff\n",
        b'{"index":{"_index":"packets"}}\n',
        (
            b'{"index":{"_index":"packets"}}\n'
            b'{"timestamp":"1","layers":{"frame_number":"1"}}\n'
        ),
        (
            b'{"index":{"_index":"packets"},"unexpected":true}\n'
            b'{"timestamp":"1","layers":{"frame_number":["1"]}}\n'
        ),
        (
            b'{"index":{"_index":"packets"}}\n'
            b'{"timestamp":"1","layers":{"frame_number":["01"]}}\n'
        ),
    ],
)
def test_strict_ek_parser_rejects_malformed_odd_type_and_shape(
    stdout: bytes,
) -> None:
    with pytest.raises(PcapProtocolOutputInvalid):
        parse_tshark_ek(stdout, packet_start=1, read_endpoint=20_001)


def test_strict_ek_parser_requires_contiguous_frame_coverage() -> None:
    gap = _ek(_document(1), _document(3))
    duplicate = _ek(_document(1), _document(1))
    reversed_order = _ek(_document(2), _document(1))

    for stdout in (gap, duplicate, reversed_order):
        with pytest.raises(PcapProtocolOutputInvalid):
            parse_tshark_ek(stdout, packet_start=1, read_endpoint=20_001)


def test_projection_covers_protocols_flows_dns_tls_http_arp_icmp_and_hints(
    tmp_path: Path,
) -> None:
    packets = parse_tshark_ek(
        _ek(
            _document(
                1,
                frame_protocols=["eth:ethertype:ip:udp:dns"],
                eth_src=["66:77:88:99:aa:bb"],
                eth_dst=["00:11:22:33:44:55"],
                ip_src=["192.0.2.10"],
                ip_dst=["198.51.100.53"],
                udp_srcport=["53000"],
                udp_dstport=["53"],
                udp_stream=["0"],
                udp_length=["48"],
                dns_id=["1234"],
                dns_flags_response=["0"],
                dns_qry_name=["example.test"],
                dns_qry_type=["1"],
            ),
            _document(
                2,
                frame_protocols=["eth:ethertype:ip:udp:dns"],
                ip_src=["198.51.100.53"],
                ip_dst=["192.0.2.10"],
                udp_srcport=["53"],
                udp_dstport=["53000"],
                udp_stream=["0"],
                udp_length=["64"],
                dns_id=["1234"],
                dns_flags_response=["1"],
                dns_qry_name=["example.test"],
                dns_flags_rcode=["0"],
                dns_a=["203.0.113.23"],
                dns_aaaa=["2001:db8::23"],
                dns_cname=["alias.example.test"],
            ),
            _document(
                3,
                frame_protocols=["eth:ethertype:ip:tcp:http"],
                ip_src=["192.0.2.10"],
                ip_dst=["203.0.113.80"],
                tcp_srcport=["51000"],
                tcp_dstport=["80"],
                tcp_stream=["1"],
                tcp_len=["79"],
                tcp_flags_syn=["0"],
                tcp_flags_ack=["1"],
                tcp_analysis_retransmission=["1"],
                http_request_method=["GET"],
                http_host=["example.test:80"],
                http_request_uri=["/" + "x" * 600],
                http_request_version=["HTTP/1.1"],
            ),
            _document(
                4,
                frame_protocols=["eth:ethertype:ip:tcp:tls"],
                ip_src=["192.0.2.10"],
                ip_dst=["203.0.113.23"],
                tcp_srcport=["52000"],
                tcp_dstport=["443"],
                tcp_stream=["2"],
                tcp_len=["83"],
                tls_record_version=["0x0301"],
                tls_handshake_type=["1"],
                tls_handshake_extensions_server_name=["c2.example.test"],
                tls_handshake_version=["0x0303"],
                tls_handshake_ciphersuite=["0x1301"],
            ),
            _document(
                5,
                frame_protocols=["eth:ethertype:arp"],
                arp_src_proto_ipv4=["192.0.2.10"],
                arp_src_hw_mac=["66:77:88:99:aa:bb"],
                arp_dst_proto_ipv4=["192.0.2.1"],
                arp_dst_hw_mac=["00:00:00:00:00:00"],
            ),
            _document(
                6,
                frame_protocols=["eth:ethertype:ip:icmp"],
                ip_src=["192.0.2.10"],
                ip_dst=["192.0.2.1"],
                icmp_type=["8"],
                icmp_code=["0"],
            ),
        ),
        packet_start=1,
        read_endpoint=20_001,
    )
    pack = _pack(tmp_path / "pack")
    details = project_pcap_protocol_packets(
        packets,
        evidence_id="EV-PCAP-1",
        packet_start=1,
        page_end=20_000,
        read_endpoint=20_001,
        ip_hints=("203.0.113.23", "192.0.2.1"),
        domain_hints=("example.test", "c2.example.test"),
        port_hints=(443,),
        source_tool_call_id="AGTC-PCAP-PROTOCOL",
        pack=pack,
        process_result=_result(b""),
    )

    assert details["schema_version"] == "traceusb.pcap_protocol_analysis.v1"
    assert details["coverage"]["page_packet_count"] == 6
    assert details["coverage"]["capture_eof_observed"] is True
    assert details["coverage"]["has_more"] is False
    assert details["protocol_counts"]["total"] >= 7
    assert details["flow_summary"]["total"] == 3
    assert details["arp_observations"]["total"] == 1
    assert details["icmp_summary"]["items"][0]["type"] == 8
    assert details["dns_observations"]["total"] == 2
    assert details["tls_observations"]["items"][0]["server_names"] == [
        "c2.example.test"
    ]
    assert len(details["http_observations"]["items"][0]["request_uris"][0]) == 512
    assert details["hint_matches"]["total"] >= 6
    assert details["truncated_counts"]["field_text"] == 1
    assert details["confirmed_fact"] is False
    assert details["malware_confirmed"] is False
    assert details["raw_packet_returned"] is False
    serialized = json.dumps(details)
    assert str(pack.root) not in serialized
    assert "synthetic stderr" not in serialized


def test_projection_reports_page_sentinel_and_scan_boundary(tmp_path: Path) -> None:
    pack = _pack(tmp_path / "pack")
    result = project_pcap_protocol_packets(
        (
            EkPacket(
                number=240_001,
                values={
                    "frame_number": ("240001",),
                    "frame_time_epoch": ("1700000000.000000001",),
                },
            ),
            EkPacket(
                number=250_001,
                values={
                    "frame_number": ("250001",),
                    "frame_time_epoch": ("1700000001.000000001",),
                },
            ),
        ),
        evidence_id="EV-PCAP-BOUNDARY",
        packet_start=240_001,
        page_end=250_000,
        read_endpoint=250_001,
        ip_hints=(),
        domain_hints=(),
        port_hints=(),
        source_tool_call_id=None,
        pack=pack,
        process_result=_result(b""),
    )

    assert result["coverage"]["page_packet_count"] == 1
    assert result["coverage"]["scan_boundary_reached"] is True
    assert result["coverage"]["coverage_complete_for_capture"] is False
    assert result["coverage"]["next_packet_start"] is None


def test_scoped_service_verifies_evidence_runs_once_and_cleans_scratch(
    tmp_path: Path,
) -> None:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "PCAP protocol", "Synthetic")
    source = tmp_path / "capture.pcap"
    source.write_bytes(b"synthetic packet capture fixture")
    imported = import_evidence_path(
        runtime,
        CASE_ID,
        source,
        "packet_capture",
    )
    pack = _pack(tmp_path / "pack")
    captured: dict[str, Any] = {}
    stdout = _ek(
        _document(
            1,
            frame_protocols=["eth:ip:tcp:tls"],
            ip_src=["192.0.2.10"],
            ip_dst=["203.0.113.23"],
            tcp_srcport=["51000"],
            tcp_dstport=["443"],
            tcp_stream=["1"],
            tcp_len=["64"],
            tls_handshake_extensions_server_name=["c2.example.test"],
        )
    )

    def runner(invocation, **kwargs):
        captured["invocation"] = invocation
        captured.update(kwargs)
        assert Path(kwargs["cwd"]).is_dir()
        assert Path(kwargs["environment"]["WIRESHARK_CONFIG_DIR"]).is_dir()
        return _result(stdout)

    details = analyze_pcap_protocol_scoped(
        runtime,
        CASE_ID,
        evidence_id=imported.evidence_id,
        ip_hints=("203.0.113.23",),
        domain_hints=("c2.example.test",),
        port_hints=(443,),
        source_tool_call_id="AGTC-SCOPED",
        process_runner=runner,
        toolpack_resolver=lambda _runtime: pack,
    )

    assert details["consumed_evidence_id"] == imported.evidence_id
    assert details["source_tool_call_id"] == "AGTC-SCOPED"
    assert details["coverage"]["page_packet_count"] == 1
    assert captured["invocation"][0] == str(pack.executable)
    assert not list(runtime.traceusb_home.glob(".traceusb-tshark-*"))


def test_scoped_service_discards_result_when_evidence_changes_during_analysis(
    tmp_path: Path,
) -> None:
    runtime = RuntimePaths.from_home(tmp_path / "tamper-home")
    create_case_workspace(runtime, CASE_ID, "PCAP protocol", "Synthetic")
    source = tmp_path / "tamper-capture.pcap"
    source.write_bytes(b"original synthetic packet capture")
    imported = import_evidence_path(
        runtime,
        CASE_ID,
        source,
        "packet_capture",
    )
    pack = _pack(tmp_path / "tamper-pack")
    stdout = _ek(_document(1, frame_protocols=["eth:arp"]))

    def tampering_runner(invocation, **_kwargs):
        Path(invocation[4]).write_bytes(b"changed while parser was running")
        return _result(stdout)

    with pytest.raises(PcapProtocolEvidenceInvalid):
        analyze_pcap_protocol_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=tampering_runner,
            toolpack_resolver=lambda _runtime: pack,
        )

    assert not list(runtime.traceusb_home.glob(".traceusb-tshark-*"))


@pytest.mark.parametrize(
    ("result", "code"),
    [
        (_result(b"", cancelled=True), "tshark_cancelled"),
        (_result(b"", timed_out=True), "tshark_timeout"),
        (
            _result(b"", memory_limit_exceeded=True),
            "tshark_memory_limit_exceeded",
        ),
        (
            _result(b"", stdout_limit_exceeded=True),
            "tshark_output_limit_exceeded",
        ),
        (_result(b"", return_code=14), "tshark_capture_parse_failed"),
    ],
)
def test_scoped_service_maps_process_failures_without_raw_stderr(
    tmp_path: Path,
    result: TsharkProcessResult,
    code: str,
) -> None:
    runtime = RuntimePaths.from_home(tmp_path / code)
    create_case_workspace(runtime, CASE_ID, "PCAP protocol", "Synthetic")
    source = tmp_path / f"{code}.pcap"
    source.write_bytes(b"synthetic packet capture fixture")
    imported = import_evidence_path(
        runtime,
        CASE_ID,
        source,
        "packet_capture",
    )
    pack = _pack(tmp_path / f"{code}-pack")

    with pytest.raises(PcapProtocolAnalysisError) as raised:
        analyze_pcap_protocol_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=lambda *_args, **_kwargs: result,
            toolpack_resolver=lambda _runtime: pack,
        )

    assert raised.value.code == code
    assert "synthetic stderr" not in str(raised.value)
    assert raised.value.stderr_bytes == 39
    assert not list(runtime.traceusb_home.glob(".traceusb-tshark-*"))


def test_actual_locked_service_handles_empty_beyond_eof_and_arp_only(
    tmp_path: Path,
) -> None:
    runtime = _prepared_tshark_runtime()
    pack = resolve_tshark_toolpack(runtime)
    case_id = f"CASE-20260729-PCAP-ACTUAL-{uuid4().hex[:8].upper()}"
    case = create_case_workspace(
        runtime,
        case_id,
        "Actual PCAP protocol edges",
        "Synthetic",
    )
    try:
        empty = tmp_path / "empty.pcap"
        arp = tmp_path / "arp-only.pcap"
        _write_arp_pcap(empty, 0)
        _write_arp_pcap(arp, 1)
        empty_evidence = import_evidence_path(
            runtime,
            case_id,
            empty,
            "packet_capture",
        )
        arp_evidence = import_evidence_path(
            runtime,
            case_id,
            arp,
            "packet_capture",
        )
        resolver = lambda _runtime: pack

        empty_result = analyze_pcap_protocol_scoped(
            runtime,
            case_id,
            evidence_id=empty_evidence.evidence_id,
            toolpack_resolver=resolver,
        )
        arp_result = analyze_pcap_protocol_scoped(
            runtime,
            case_id,
            evidence_id=arp_evidence.evidence_id,
            ip_hints=("192.0.2.10", "192.0.2.1"),
            toolpack_resolver=resolver,
        )
        beyond_result = analyze_pcap_protocol_scoped(
            runtime,
            case_id,
            evidence_id=arp_evidence.evidence_id,
            packet_start=20_001,
            toolpack_resolver=resolver,
        )

        assert empty_result["coverage"]["page_packet_count"] == 0
        assert empty_result["coverage"]["capture_eof_observed"] is True
        assert "capture_contains_no_projected_packets" in empty_result["limitations"]
        assert arp_result["coverage"]["page_packet_count"] == 1
        assert arp_result["arp_observations"]["total"] == 1
        assert arp_result["hint_matches"]["total"] == 2
        assert beyond_result["coverage"]["page_packet_count"] == 0
        assert beyond_result["coverage"]["page_start_beyond_last_packet"] is True
        assert beyond_result["coverage"]["capture_eof_observed"] is True
        assert "page_start_beyond_last_packet" in beyond_result["limitations"]
        assert not list(runtime.traceusb_home.glob(".traceusb-tshark-*"))
    finally:
        shutil.rmtree(case.case_dir_abs, ignore_errors=True)


@pytest.mark.skipif(
    os.environ.get("TRACEUSB_RUN_TSHARK_BOUNDARY") != "1",
    reason="explicit actual 250000/250001 TShark boundary Gate",
)
def test_actual_locked_service_distinguishes_250000_eof_and_250001_sentinel(
    tmp_path: Path,
) -> None:
    runtime = _prepared_tshark_runtime()
    pack = resolve_tshark_toolpack(runtime)
    case_id = f"CASE-20260729-PCAP-BOUNDARY-{uuid4().hex[:8].upper()}"
    case = create_case_workspace(
        runtime,
        case_id,
        "Actual PCAP protocol boundary",
        "Synthetic",
    )
    try:
        exact_250000 = tmp_path / "exact-250000.pcap"
        exact_250001 = tmp_path / "exact-250001.pcap"
        _write_arp_pcap(exact_250001, 250_001)
        record_size = len(_arp_packet_record())
        with exact_250001.open("rb") as source, exact_250000.open("wb") as target:
            shutil.copyfileobj(source, target)
        with exact_250000.open("r+b") as stream:
            stream.truncate(exact_250000.stat().st_size - record_size)
        evidence_250000 = import_evidence_path(
            runtime,
            case_id,
            exact_250000,
            "packet_capture",
        )
        evidence_250001 = import_evidence_path(
            runtime,
            case_id,
            exact_250001,
            "packet_capture",
        )
        resolver = lambda _runtime: pack

        eof_result = analyze_pcap_protocol_scoped(
            runtime,
            case_id,
            evidence_id=evidence_250000.evidence_id,
            packet_start=240_001,
            toolpack_resolver=resolver,
        )
        sentinel_result = analyze_pcap_protocol_scoped(
            runtime,
            case_id,
            evidence_id=evidence_250001.evidence_id,
            packet_start=240_001,
            toolpack_resolver=resolver,
        )

        assert eof_result["coverage"]["page_packet_count"] == 10_000
        assert eof_result["coverage"]["capture_eof_observed"] is True
        assert eof_result["coverage"]["scan_boundary_reached"] is False
        assert eof_result["coverage"]["coverage_complete_for_capture"] is True
        assert sentinel_result["coverage"]["page_packet_count"] == 10_000
        assert sentinel_result["coverage"]["sentinel_packet_observed"] is True
        assert sentinel_result["coverage"]["scan_boundary_reached"] is True
        assert sentinel_result["coverage"]["coverage_complete_for_capture"] is False
        assert sentinel_result["coverage"]["next_packet_start"] is None
    finally:
        shutil.rmtree(case.case_dir_abs, ignore_errors=True)


@pytest.mark.skipif(
    os.environ.get("TRACEUSB_RUN_TSHARK_STRESS") != "1",
    reason="explicit actual 250k incomplete-TLS-flow stress Gate",
)
def test_actual_locked_service_250k_reassembly_stress_stays_within_limits(
    tmp_path: Path,
) -> None:
    runtime = _prepared_tshark_runtime()
    pack = resolve_tshark_toolpack(runtime)
    fixture = (
        Path(__file__).resolve().parents[2]
        / "build"
        / "tool-research"
        / "wireshark-4.6.7"
        / "synthetic-250k-reassembly-stress.pcap"
    )
    if not fixture.is_file():
        pytest.skip("250k synthetic reassembly stress fixture is unavailable")
    case_id = f"CASE-20260729-PCAP-STRESS-{uuid4().hex[:8].upper()}"
    case = create_case_workspace(
        runtime,
        case_id,
        "Actual PCAP protocol stress",
        "Synthetic",
    )
    try:
        evidence = import_evidence_path(
            runtime,
            case_id,
            fixture,
            "packet_capture",
        )
        result = analyze_pcap_protocol_scoped(
            runtime,
            case_id,
            evidence_id=evidence.evidence_id,
            packet_start=240_001,
            toolpack_resolver=lambda _runtime: pack,
        )

        assert result["coverage"]["page_packet_count"] == 10_000
        assert result["coverage"]["capture_eof_observed"] is True
        assert result["coverage"]["coverage_complete_for_capture"] is True
        assert result["process_metrics"]["peak_private_commit_bytes"] < 1024**3
        assert result["process_metrics"]["elapsed_seconds"] < 120
        assert result["flow_summary"]["truncated"] is True
        assert result["confirmed_fact"] is False
    finally:
        shutil.rmtree(case.case_dir_abs, ignore_errors=True)
