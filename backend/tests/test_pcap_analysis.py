from __future__ import annotations

from ipaddress import ip_address
from pathlib import Path
import struct

import pytest

from app.core.paths import RuntimePaths
from app.services.agent_tools import run_agent_tool
from app.services.log_import import import_evidence_path
from app.services.pcap_analysis import (
    PcapFormatError,
    analyze_pcap_scoped,
    preview_packet_capture,
)


def _ipv4_packet(
    *,
    src: str = "192.0.2.10",
    dst: str = "203.0.113.23",
    src_port: int = 21831,
    dst_port: int = 443,
    protocol: int = 6,
    fragment_offset: int = 0,
    more_fragments: bool = False,
) -> bytes:
    transport = (
        struct.pack("!HH", src_port, dst_port) + b"\x00" * 16
        if protocol == 6
        else struct.pack("!HH", src_port, dst_port) + b"\x00" * 4
    )
    fragment = fragment_offset | (0x2000 if more_fragments else 0)
    header = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        20 + len(transport),
        1,
        fragment,
        64,
        protocol,
        0,
        ip_address(src).packed,
        ip_address(dst).packed,
    )
    return header + transport


def _ipv6_packet(
    *,
    src: str = "2001:db8::10",
    dst: str = "2001:db8::23",
    src_port: int = 5353,
    dst_port: int = 443,
    protocol: int = 6,
) -> bytes:
    if protocol == 6:
        transport = struct.pack("!HH", src_port, dst_port) + b"\x00" * 16
    elif protocol == 17:
        transport = struct.pack("!HH", src_port, dst_port) + b"\x00" * 4
    else:
        transport = b"\x80\x00" + b"\x00" * 6
    return (
        struct.pack(
            "!IHBB16s16s",
            6 << 28,
            len(transport),
            protocol,
            64,
            ip_address(src).packed,
            ip_address(dst).packed,
        )
        + transport
    )


def _ethernet(payload: bytes, ethertype: int, *, vlan: bool = False) -> bytes:
    base = b"\x00\x11\x22\x33\x44\x55" + b"\x66\x77\x88\x99\xaa\xbb"
    if vlan:
        return base + b"\x81\x00\x00\x64" + ethertype.to_bytes(2, "big") + payload
    return base + ethertype.to_bytes(2, "big") + payload


def _pcap(
    packets: list[tuple[int, int, bytes]],
    *,
    endian: str = "<",
    nanosecond: bool = False,
    link_type: int = 1,
) -> bytes:
    if endian == "<":
        magic = b"\x4d\x3c\xb2\xa1" if nanosecond else b"\xd4\xc3\xb2\xa1"
    else:
        magic = b"\xa1\xb2\x3c\x4d" if nanosecond else b"\xa1\xb2\xc3\xd4"
    output = bytearray(
        magic
        + struct.pack(
            f"{endian}HHIIII",
            2,
            4,
            0,
            0,
            65535,
            link_type,
        )
    )
    for seconds, subsecond, packet in packets:
        output.extend(
            struct.pack(
                f"{endian}IIII",
                seconds,
                subsecond,
                len(packet),
                len(packet),
            )
        )
        output.extend(packet)
    return bytes(output)


def _pad4(value: bytes) -> bytes:
    return value + b"\x00" * ((-len(value)) % 4)


def _pcapng_block(block_type: int, body: bytes, endian: str) -> bytes:
    total = 12 + len(_pad4(body))
    return (
        struct.pack(f"{endian}II", block_type, total)
        + _pad4(body)
        + struct.pack(f"{endian}I", total)
    )


def _pcapng_section(
    packets: list[tuple[int, bytes]],
    *,
    endian: str,
    tsresol: int = 6,
    tsoffset: int = 0,
    simple_packet: bytes | None = None,
) -> bytes:
    bom = 0x1A2B3C4D
    section = _pcapng_block(
        0x0A0D0D0A,
        struct.pack(f"{endian}IHHq", bom, 1, 0, -1),
        endian,
    )
    options = (
        struct.pack(f"{endian}HHB", 9, 1, tsresol)
        + b"\x00" * 3
        + struct.pack(f"{endian}HHq", 14, 8, tsoffset)
        + struct.pack(f"{endian}HH", 0, 0)
    )
    section += _pcapng_block(
        1,
        struct.pack(f"{endian}HHI", 1, 0, 65535) + options,
        endian,
    )
    for ticks, packet in packets:
        epb = (
            struct.pack(
                f"{endian}IIIII",
                0,
                ticks >> 32,
                ticks & 0xFFFFFFFF,
                len(packet),
                len(packet),
            )
            + _pad4(packet)
        )
        section += _pcapng_block(6, epb, endian)
    if simple_packet is not None:
        section += _pcapng_block(
            3,
            struct.pack(f"{endian}I", len(simple_packet)) + _pad4(simple_packet),
            endian,
        )
    return section


def _case_with_capture(
    tmp_path: Path,
    capture: bytes,
    *,
    name: str = "capture.pcap",
    case_id: str = "CASE-20260726-PCAP",
) -> tuple[RuntimePaths, str]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    run_agent_tool(
        runtime,
        case_id,
        "scenario_load",
        {"scenario_id": "multi-hop-trace-001"},
    )
    source = tmp_path / name
    source.write_bytes(capture)
    imported = import_evidence_path(
        runtime,
        case_id,
        source,
        "packet_capture",
    )
    return runtime, imported.evidence_id


def _filter(**overrides):
    value = {
        "filter_id": "target",
        "ip_address": "203.0.113.23",
        "ip_network": None,
        "ip_direction": "any",
        "src_port": None,
        "dst_port": 443,
        "any_port": None,
        "protocol": "tcp",
    }
    value.update(overrides)
    return value


def test_packet_capture_import_uses_binary_preview_without_ioc_scan(tmp_path: Path):
    packet = _ethernet(_ipv4_packet(), 0x0800)
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcap([(1_700_000_000, 123456, packet)]),
    )
    preview = preview_packet_capture(tmp_path / "capture.pcap")

    assert preview == {
        "format": "pcap",
        "binary": True,
        "size": len(_pcap([(1_700_000_000, 123456, packet)])),
        "message": (
            "Raw packet capture Evidence; use pcap_analyze for bounded "
            "Evidence-scoped analysis."
        ),
    }
    from app.services.case_read import list_evidence

    evidence = next(
        item
        for item in list_evidence(runtime, "CASE-20260726-PCAP")
        if item["evidence_id"] == evidence_id
    )
    assert evidence["source_type"] == "packet_capture"
    assert evidence["notes"]["detected_format"] == "pcap"
    assert all(not values for values in evidence["notes"]["ioc_summary"].values())


@pytest.mark.parametrize(
    ("endian", "nanosecond", "subsecond", "expected"),
    [
        ("<", False, 123456, "2023-11-14T22:13:20.123456000Z"),
        (">", False, 123456, "2023-11-14T22:13:20.123456000Z"),
        ("<", True, 123456789, "2023-11-14T22:13:20.123456789Z"),
        (">", True, 123456789, "2023-11-14T22:13:20.123456789Z"),
    ],
)
def test_classic_pcap_variants_match_exact_filter_and_timestamp(
    tmp_path: Path,
    endian: str,
    nanosecond: bool,
    subsecond: int,
    expected: str,
):
    packet = _ethernet(_ipv4_packet(), 0x0800, vlan=True)
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcap(
            [(1_700_000_000, subsecond, packet)],
            endian=endian,
            nanosecond=nanosecond,
        ),
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(_filter(),),
    )

    assert result["match_count"] == 1
    observation = result["filter_results"][0]["observations"][0]
    assert observation["timestamp"] == expected
    assert observation["src_ip"] == "192.0.2.10"
    assert observation["dst_ip"] == "203.0.113.23"
    assert observation["src_port"] == 21831
    assert observation["dst_port"] == 443
    assert observation["link_type"] == {"value": 1, "name": "ethernet"}
    assert result["coverage"][0]["scan_complete"] is True


def test_classic_out_of_range_subsecond_is_uncertain_not_silently_rolled(
    tmp_path: Path,
):
    packet = _ethernet(_ipv4_packet(), 0x0800)
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcap([(1_700_000_000, 1_000_000, packet)]),
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(_filter(),),
    )

    observation = result["filter_results"][0]["observations"][0]
    assert observation["timestamp"] is None
    assert "timestamp_subsecond_out_of_range" in result["coverage"][0]["limitations"]


def test_pcapng_mixed_endian_sections_exact_timestamp_and_spb_limitation(
    tmp_path: Path,
):
    packet_v4 = _ethernet(_ipv4_packet(), 0x0800)
    packet_v6 = _ethernet(_ipv6_packet(), 0x86DD)
    capture = _pcapng_section(
        [(500_000, packet_v4)],
        endian="<",
        tsresol=6,
        tsoffset=1_700_000_000,
        simple_packet=packet_v4,
    ) + _pcapng_section(
        [(1024, packet_v6)],
        endian=">",
        tsresol=0x80 | 10,
        tsoffset=1_700_000_000,
    )
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        capture,
        name="capture.pcapng",
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(
            _filter(),
            _filter(
                filter_id="ipv6",
                ip_address="2001:db8::23",
                dst_port=443,
            ),
        ),
    )

    coverage = result["coverage"][0]
    assert coverage["container"] == "pcapng"
    assert coverage["endian_sections"] == ["little", "big"]
    assert coverage["interface_count"] == 2
    assert coverage["timestamp_missing_packets"] == 1
    assert "simple_packet_block_has_no_timestamp" in coverage["limitations"]
    assert result["filter_results"][0]["first_match_time"] == (
        "2023-11-14T22:13:20.500000000Z"
    )
    assert result["filter_results"][1]["first_match_time"] == (
        "2023-11-14T22:13:21.000000000Z"
    )


def test_pcapng_unknown_block_is_counted_and_skipped_without_losing_sync(
    tmp_path: Path,
):
    packet = _ethernet(_ipv4_packet(), 0x0800)
    base = _pcapng_section([(1, packet)], endian="<")
    section_header_length = struct.unpack("<I", base[4:8])[0]
    capture = (
        base[:section_header_length]
        + _pcapng_block(0x00000BAD, b"bounded-unknown", "<")
        + base[section_header_length:]
    )
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        capture,
        name="capture.pcapng",
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(_filter(),),
    )

    assert result["match_count"] == 1
    assert result["coverage"][0]["unknown_blocks"] == 1
    assert result["coverage"][0]["scan_complete"] is True


def test_nonfirst_fragment_never_matches_port_but_matches_ip(tmp_path: Path):
    first = _ethernet(
        _ipv4_packet(more_fragments=True, fragment_offset=0),
        0x0800,
    )
    nonfirst = _ethernet(
        _ipv4_packet(fragment_offset=1),
        0x0800,
    )
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcap([(1, 0, first), (2, 0, nonfirst)]),
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(
            _filter(filter_id="port"),
            _filter(
                filter_id="ip_only",
                dst_port=None,
                protocol=None,
            ),
        ),
    )

    port_result, ip_result = result["filter_results"]
    assert port_result["match_count"] == 1
    assert port_result["observations"][0]["fragmented"] is True
    assert port_result["observations"][0]["non_first_fragment"] is False
    assert ip_result["match_count"] == 2
    assert result["coverage"][0]["fragments_without_transport"] == 1


@pytest.mark.parametrize(
    ("link_type", "wrapped"),
    [
        (101, lambda packet: packet),
        (228, lambda packet: packet),
        (113, lambda packet: b"\x00" * 14 + b"\x08\x00" + packet),
        (276, lambda packet: b"\x08\x00" + b"\x00" * 18 + packet),
        (0, lambda packet: b"\x02\x00\x00\x00" + packet),
        (108, lambda packet: b"\x00\x00\x00\x02" + packet),
    ],
)
def test_supported_link_types_decode_same_ipv4_observation(
    tmp_path: Path,
    link_type: int,
    wrapped,
):
    packet = wrapped(_ipv4_packet())
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcap([(1, 0, packet)], link_type=link_type),
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(_filter(),),
    )

    assert result["match_count"] == 1
    assert result["filter_results"][0]["observations"][0]["dst_ip"] == (
        "203.0.113.23"
    )


def test_cidr_direction_protocol_and_port_filters_use_and_semantics(tmp_path: Path):
    packet = _ethernet(
        _ipv4_packet(
            src="192.0.2.10",
            dst="203.0.113.23",
            src_port=21831,
            dst_port=443,
        ),
        0x0800,
    )
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcap([(1, 0, packet)]),
    )
    filters = (
        _filter(
            filter_id="network-hit",
            ip_address=None,
            ip_network="203.0.113.0/24",
            ip_direction="destination",
            dst_port=443,
        ),
        _filter(
            filter_id="wrong-direction",
            ip_address=None,
            ip_network="203.0.113.0/24",
            ip_direction="source",
            dst_port=443,
        ),
        _filter(
            filter_id="source-port",
            ip_address=None,
            src_port=21831,
            dst_port=None,
        ),
        _filter(
            filter_id="any-port",
            ip_address=None,
            dst_port=None,
            any_port=443,
        ),
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=filters,
    )

    assert [item["match_count"] for item in result["filter_results"]] == [1, 0, 1, 1]


def test_udp_icmp_and_icmpv6_protocol_filters_do_not_invent_ports(tmp_path: Path):
    udp = _ethernet(_ipv4_packet(protocol=17, src_port=5353, dst_port=53), 0x0800)
    icmp = _ethernet(_ipv4_packet(protocol=1), 0x0800)
    icmpv6 = _ethernet(_ipv6_packet(protocol=58), 0x86DD)
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcap([(1, 0, udp), (2, 0, icmp), (3, 0, icmpv6)]),
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(
            _filter(
                filter_id="udp",
                ip_address=None,
                protocol="udp",
                dst_port=53,
            ),
            _filter(
                filter_id="icmp",
                ip_address=None,
                protocol="icmp",
                dst_port=None,
            ),
            _filter(
                filter_id="icmpv6",
                ip_address=None,
                protocol="icmpv6",
                dst_port=None,
            ),
        ),
    )

    assert [item["match_count"] for item in result["filter_results"]] == [1, 1, 1]
    assert result["filter_results"][1]["observations"][0]["src_port"] is None
    assert result["filter_results"][2]["observations"][0]["dst_port"] is None


def test_packet_bound_produces_partial_zero_hit_truth_surface(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import pcap_analysis

    monkeypatch.setattr(pcap_analysis, "MAX_PACKET_RECORDS", 1)
    benign = _ethernet(
        _ipv4_packet(dst="198.51.100.8"),
        0x0800,
    )
    target = _ethernet(_ipv4_packet(), 0x0800)
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcap([(1, 0, benign), (2, 0, target)]),
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(_filter(),),
    )

    assert result["match_count"] == 0
    assert result["coverage"][0]["scan_complete"] is False
    assert result["coverage"][0]["truncation_reason"] == "packet_record_limit"
    assert "packet_record_limit_reached" in result["coverage"][0]["limitations"]


def test_pcapng_nonpacket_block_bound_is_deterministic_partial_coverage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import pcap_analysis

    monkeypatch.setattr(pcap_analysis, "MAX_PCAPNG_BLOCKS", 1)
    packet = _ethernet(_ipv4_packet(), 0x0800)
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcapng_section([(1, packet)], endian="<"),
        name="capture.pcapng",
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(_filter(),),
    )

    coverage = result["coverage"][0]
    assert result["match_count"] == 0
    assert coverage["scan_complete"] is False
    assert coverage["truncation_reason"] == "block_limit"
    assert "pcapng_block_limit_reached" in coverage["limitations"]


def test_observation_global_cap_has_stable_packet_filter_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import pcap_analysis

    monkeypatch.setattr(pcap_analysis, "MAX_OBSERVATIONS_TOTAL", 2)
    packet = _ethernet(_ipv4_packet(), 0x0800)
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        _pcap([(1, 0, packet), (2, 0, packet)]),
    )

    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(
            _filter(filter_id="first"),
            _filter(filter_id="second"),
        ),
    )

    first, second = result["filter_results"]
    assert result["returned_observation_count"] == 2
    assert [item["packet_index"] for item in first["observations"]] == [1]
    assert [item["packet_index"] for item in second["observations"]] == [1]
    assert first["truncated"] is True
    assert second["truncated"] is True


def test_pcapng_bad_trailer_and_extreme_timestamp_resolution_fail_or_limit(
    tmp_path: Path,
):
    packet = _ethernet(_ipv4_packet(), 0x0800)
    extreme = _pcapng_section(
        [(1, packet)],
        endian="<",
        tsresol=0xFF,
    )
    runtime, evidence_id = _case_with_capture(
        tmp_path,
        extreme,
        name="capture.pcapng",
    )
    result = analyze_pcap_scoped(
        runtime,
        "CASE-20260726-PCAP",
        evidence_ids=(evidence_id,),
        filters=(_filter(),),
    )
    assert result["filter_results"][0]["observations"][0]["timestamp"] is None
    assert "timestamp_resolution_unsupported" in result["coverage"][0]["limitations"]
    assert "timestamp_unavailable_due_to_resolution" in result["coverage"][0]["limitations"]

    broken = bytearray(extreme)
    broken[-4:] = b"\x00\x00\x00\x00"
    runtime2, evidence_id2 = _case_with_capture(
        tmp_path / "broken",
        bytes(broken),
        name="capture.pcapng",
        case_id="CASE-20260726-PCAP-BROKEN",
    )
    with pytest.raises(PcapFormatError):
        analyze_pcap_scoped(
            runtime2,
            "CASE-20260726-PCAP-BROKEN",
            evidence_ids=(evidence_id2,),
            filters=(_filter(),),
        )
