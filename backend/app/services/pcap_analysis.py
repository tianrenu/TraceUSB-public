from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from fractions import Fraction
from ipaddress import (
    IPv4Address,
    IPv4Network,
    IPv6Address,
    IPv6Network,
    ip_address,
    ip_network,
)
from pathlib import Path
import struct
from typing import Any, BinaryIO, Iterator

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.cases import safe_case_dir


PCAP_SOURCE_TYPE = "packet_capture"
MAX_EVIDENCE = 4
MAX_FILTERS = 16
MAX_PACKET_RECORDS = 250_000
MAX_PCAPNG_BLOCKS = 300_000
MAX_RECORD_BYTES = 16 * 1024 * 1024
MAX_IPV6_EXTENSION_HEADERS = 8
MAX_IPV6_EXTENSION_BYTES = 2 * 1024
MAX_OBSERVATIONS_TOTAL = 32
MAX_OBSERVATIONS_PER_FILTER = 8
MAX_INTERFACES = 256
MAX_SECTIONS = 64
MAX_OPTIONS_PER_BLOCK = 256
MAX_LIMITATIONS = 64
PACKET_HEADER_READ_BYTES = 4 * 1024

_PCAP_MAGIC = {
    b"\xd4\xc3\xb2\xa1": ("<", 1_000_000, "microsecond"),
    b"\xa1\xb2\xc3\xd4": (">", 1_000_000, "microsecond"),
    b"\x4d\x3c\xb2\xa1": ("<", 1_000_000_000, "nanosecond"),
    b"\xa1\xb2\x3c\x4d": (">", 1_000_000_000, "nanosecond"),
}
_PCAPNG_SHB_MAGIC = b"\x0a\x0d\x0d\x0a"

DLT_NULL = 0
DLT_EN10MB = 1
DLT_RAW = 101
DLT_LOOP = 108
DLT_LINUX_SLL = 113
DLT_IPV4 = 228
DLT_IPV6 = 229
DLT_LINUX_SLL2 = 276

_LINK_TYPE_NAMES = {
    DLT_NULL: "null",
    DLT_EN10MB: "ethernet",
    DLT_RAW: "raw_ip",
    DLT_LOOP: "loop",
    DLT_LINUX_SLL: "linux_sll",
    DLT_IPV4: "ipv4",
    DLT_IPV6: "ipv6",
    DLT_LINUX_SLL2: "linux_sll2",
}


class PcapAnalysisError(ValueError):
    """Base class for deterministic packet-capture analysis failures."""


class PcapFormatError(PcapAnalysisError):
    """Raised when a capture container cannot be parsed safely."""


class PcapAnalysisNotFound(FileNotFoundError):
    """Raised when the requested Case or Evidence scope cannot be read."""


@dataclass(frozen=True)
class FilterSpec:
    filter_id: str
    ip_value: IPv4Address | IPv6Address | None
    network: IPv4Network | IPv6Network | None
    ip_direction: str
    src_port: int | None
    dst_port: int | None
    any_port: int | None
    protocol: str | None

    def public(self) -> dict[str, Any]:
        return {
            "filter_id": self.filter_id,
            "ip_address": str(self.ip_value) if self.ip_value is not None else None,
            "ip_network": str(self.network) if self.network is not None else None,
            "ip_direction": self.ip_direction,
            "src_port": self.src_port,
            "dst_port": self.dst_port,
            "any_port": self.any_port,
            "protocol": self.protocol,
        }


@dataclass(frozen=True)
class PacketObservation:
    packet_index: int
    timestamp: str | None
    src_ip: IPv4Address | IPv6Address
    dst_ip: IPv4Address | IPv6Address
    protocol: str
    src_port: int | None
    dst_port: int | None
    captured_length: int
    original_length: int
    link_type: int
    fragmented: bool
    non_first_fragment: bool


@dataclass
class Coverage:
    evidence_id: str
    container: str
    byte_size: int
    endian_sections: list[str] = field(default_factory=list)
    timestamp_precisions: set[str] = field(default_factory=set)
    interface_count: int = 0
    link_types: set[int] = field(default_factory=set)
    blocks_seen: int = 0
    unknown_blocks: int = 0
    packet_records_seen: int = 0
    ip_packets_decoded: int = 0
    captured_bytes_seen: int = 0
    unsupported_link_packets: int = 0
    unsupported_network_packets: int = 0
    malformed_packets: int = 0
    fragments_without_transport: int = 0
    timestamp_missing_packets: int = 0
    scan_complete: bool = True
    truncation_reason: str | None = None
    capture_start: str | None = None
    capture_end: str | None = None
    limitations: list[str] = field(default_factory=list)

    def limitation(self, code: str) -> None:
        if code not in self.limitations and len(self.limitations) < MAX_LIMITATIONS:
            self.limitations.append(code)

    def observe_timestamp(self, value: str | None) -> None:
        if value is None:
            self.timestamp_missing_packets += 1
            return
        if self.capture_start is None or value < self.capture_start:
            self.capture_start = value
        if self.capture_end is None or value > self.capture_end:
            self.capture_end = value

    def public(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "container": self.container,
            "byte_size": self.byte_size,
            "endian_sections": list(self.endian_sections),
            "timestamp_precisions": sorted(self.timestamp_precisions),
            "interface_count": self.interface_count,
            "link_types": [
                {
                    "value": value,
                    "name": _LINK_TYPE_NAMES.get(value, "unsupported"),
                }
                for value in sorted(self.link_types)
            ],
            "blocks_seen": self.blocks_seen,
            "unknown_blocks": self.unknown_blocks,
            "packet_records_seen": self.packet_records_seen,
            "ip_packets_decoded": self.ip_packets_decoded,
            "captured_bytes_seen": self.captured_bytes_seen,
            "unsupported_link_packets": self.unsupported_link_packets,
            "unsupported_network_packets": self.unsupported_network_packets,
            "malformed_packets": self.malformed_packets,
            "fragments_without_transport": self.fragments_without_transport,
            "timestamp_missing_packets": self.timestamp_missing_packets,
            "scan_complete": self.scan_complete,
            "truncation_reason": self.truncation_reason,
            "capture_start": self.capture_start,
            "capture_end": self.capture_end,
            "limitations": list(self.limitations),
        }


@dataclass(frozen=True)
class InterfaceSpec:
    link_type: int
    snaplen: int
    timestamp_units_per_second: int | None
    timestamp_precision: str
    timestamp_offset_seconds: int


@dataclass
class FilterResult:
    spec: FilterSpec
    match_count: int = 0
    first_match_time: str | None = None
    last_match_time: str | None = None
    observations: list[dict[str, Any]] = field(default_factory=list)


def analyze_pcap_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_ids: tuple[str, ...],
    filters: tuple[dict[str, Any], ...],
) -> dict[str, Any]:
    if not evidence_ids or len(evidence_ids) > MAX_EVIDENCE:
        raise ValueError("evidence_ids must contain between 1 and 4 items")
    if len(evidence_ids) != len(set(evidence_ids)):
        raise ValueError("evidence_ids must be unique")
    compiled_filters = _compile_filters(filters)
    captures = _load_capture_evidence(runtime, case_id, evidence_ids)
    results = {item.filter_id: FilterResult(item) for item in compiled_filters}
    coverage_items: list[Coverage] = []
    for evidence_id, path in captures:
        coverage = _analyze_capture(
            path,
            evidence_id=evidence_id,
            filters=compiled_filters,
            results=results,
        )
        coverage_items.append(coverage)

    filter_results: list[dict[str, Any]] = []
    for spec in compiled_filters:
        result = results[spec.filter_id]
        filter_results.append(
            {
                "filter": spec.public(),
                "match_count": result.match_count,
                "returned_count": len(result.observations),
                "truncated": result.match_count > len(result.observations),
                "first_match_time": result.first_match_time,
                "last_match_time": result.last_match_time,
                "observations": list(result.observations),
            }
        )

    return {
        "requested_evidence_ids": list(evidence_ids),
        "consumed_evidence_ids": [item[0] for item in captures],
        "filters": [item.public() for item in compiled_filters],
        "coverage": [item.public() for item in coverage_items],
        "filter_results": filter_results,
        "match_count": sum(item.match_count for item in results.values()),
        "returned_observation_count": sum(
            len(item.observations) for item in results.values()
        ),
    }


def preview_packet_capture(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    size = source.stat().st_size
    with source.open("rb") as file_obj:
        magic = file_obj.read(12)
    if magic[:4] in _PCAP_MAGIC:
        candidate = "pcap"
    elif magic[:4] == _PCAPNG_SHB_MAGIC:
        candidate = "pcapng"
    else:
        candidate = "unknown_binary"
    return {
        "format": candidate,
        "binary": True,
        "size": size,
        "message": (
            "Raw packet capture Evidence; use pcap_analyze for bounded "
            "Evidence-scoped analysis."
        ),
    }


def _compile_filters(filters: tuple[dict[str, Any], ...]) -> tuple[FilterSpec, ...]:
    if not filters or len(filters) > MAX_FILTERS:
        raise ValueError("filters must contain between 1 and 16 items")
    compiled: list[FilterSpec] = []
    seen_ids: set[str] = set()
    for item in filters:
        filter_id = str(item.get("filter_id") or "")
        if not filter_id or filter_id in seen_ids:
            raise ValueError("filter_id values must be nonempty and unique")
        seen_ids.add(filter_id)
        ip_text = item.get("ip_address")
        network_text = item.get("ip_network")
        if ip_text is not None and network_text is not None:
            raise ValueError("ip_address and ip_network are mutually exclusive")
        ip_value = ip_address(ip_text) if ip_text is not None else None
        network = ip_network(network_text, strict=True) if network_text is not None else None
        compiled.append(
            FilterSpec(
                filter_id=filter_id,
                ip_value=ip_value,
                network=network,
                ip_direction=str(item.get("ip_direction") or "any"),
                src_port=item.get("src_port"),
                dst_port=item.get("dst_port"),
                any_port=item.get("any_port"),
                protocol=item.get("protocol"),
            )
        )
    return tuple(compiled)


def _load_capture_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_ids: tuple[str, ...],
) -> list[tuple[str, Path]]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir() or not db_path.is_file():
        raise PcapAnalysisNotFound("Case workspace is unavailable")
    with create_session(db_path) as session:
        records = session.exec(
            select(EvidenceRecord).where(
                EvidenceRecord.case_id == case_id,
                EvidenceRecord.evidence_id.in_(evidence_ids),
            )
        ).all()
    by_id = {record.evidence_id: record for record in records}
    captures: list[tuple[str, Path]] = []
    for evidence_id in evidence_ids:
        record = by_id.get(evidence_id)
        if record is None:
            raise PcapAnalysisNotFound("Requested packet capture Evidence is unavailable")
        if record.source_type != PCAP_SOURCE_TYPE:
            raise ValueError("Requested Evidence is not packet_capture")
        try:
            path = runtime.abs_from_rel(record.stored_rel_path)
        except ValueError as exc:
            raise PcapAnalysisNotFound("Packet capture path is invalid") from exc
        if not path.is_file():
            raise PcapAnalysisNotFound("Packet capture file is unavailable")
        captures.append((evidence_id, path))
    return captures


def _analyze_capture(
    path: Path,
    *,
    evidence_id: str,
    filters: tuple[FilterSpec, ...],
    results: dict[str, FilterResult],
) -> Coverage:
    file_size = path.stat().st_size
    with path.open("rb") as file_obj:
        magic = file_obj.read(4)
        file_obj.seek(0)
        if magic in _PCAP_MAGIC:
            coverage, packets = _iter_classic_pcap(file_obj, evidence_id, file_size)
        elif magic == _PCAPNG_SHB_MAGIC:
            coverage, packets = _iter_pcapng(file_obj, evidence_id, file_size)
        else:
            raise PcapFormatError("Unsupported packet capture container")
        for packet in packets:
            _apply_filters(
                evidence_id,
                packet,
                filters,
                results,
            )
        return coverage


def _iter_classic_pcap(
    file_obj: BinaryIO,
    evidence_id: str,
    file_size: int,
) -> tuple[Coverage, Iterator[PacketObservation]]:
    header = _read_exact(file_obj, 24)
    if len(header) != 24 or header[:4] not in _PCAP_MAGIC:
        raise PcapFormatError("Invalid classic PCAP header")
    endian, units, precision = _PCAP_MAGIC[header[:4]]
    major, minor, _thiszone, _sigfigs, snaplen, link_type = struct.unpack(
        f"{endian}HHIIII", header[4:]
    )
    if (major, minor) != (2, 4):
        raise PcapFormatError("Unsupported classic PCAP version")
    if snaplen <= 0 or snaplen > MAX_RECORD_BYTES:
        raise PcapFormatError("Invalid classic PCAP snaplen")
    coverage = Coverage(
        evidence_id=evidence_id,
        container="pcap",
        byte_size=file_size,
        endian_sections=["little" if endian == "<" else "big"],
        timestamp_precisions={precision},
        interface_count=1,
        link_types={link_type},
    )

    def packets() -> Iterator[PacketObservation]:
        packet_index = 0
        while file_obj.tell() < file_size:
            if packet_index >= MAX_PACKET_RECORDS:
                coverage.scan_complete = False
                coverage.truncation_reason = "packet_record_limit"
                coverage.limitation("packet_record_limit_reached")
                return
            remaining = file_size - file_obj.tell()
            if remaining < 16:
                coverage.scan_complete = False
                coverage.truncation_reason = "truncated_record_header"
                coverage.limitation("truncated_record_header")
                return
            record_header = _read_exact(file_obj, 16)
            ts_sec, ts_subsec, captured_length, original_length = struct.unpack(
                f"{endian}IIII", record_header
            )
            if (
                captured_length > MAX_RECORD_BYTES
                or captured_length > snaplen
                or original_length < captured_length
            ):
                coverage.scan_complete = False
                coverage.truncation_reason = "invalid_record_length"
                coverage.limitation("invalid_record_length")
                return
            if file_obj.tell() + captured_length > file_size:
                coverage.scan_complete = False
                coverage.truncation_reason = "truncated_packet_data"
                coverage.limitation("truncated_packet_data")
                return
            packet_index += 1
            coverage.packet_records_seen += 1
            coverage.captured_bytes_seen += captured_length
            packet_data = _read_packet_prefix(file_obj, captured_length)
            if ts_subsec >= units:
                timestamp = None
                coverage.limitation("timestamp_subsecond_out_of_range")
            else:
                timestamp = _format_epoch_fraction(
                    Fraction(ts_sec, 1) + Fraction(ts_subsec, units)
                )
                if timestamp is None:
                    coverage.limitation("timestamp_out_of_range")
            coverage.observe_timestamp(timestamp)
            decoded = _decode_packet(
                packet_data,
                packet_index=packet_index,
                timestamp=timestamp,
                captured_length=captured_length,
                original_length=original_length,
                link_type=link_type,
                coverage=coverage,
            )
            if decoded is not None:
                yield decoded

    return coverage, packets()


def _iter_pcapng(
    file_obj: BinaryIO,
    evidence_id: str,
    file_size: int,
) -> tuple[Coverage, Iterator[PacketObservation]]:
    coverage = Coverage(
        evidence_id=evidence_id,
        container="pcapng",
        byte_size=file_size,
    )

    def packets() -> Iterator[PacketObservation]:
        endian: str | None = None
        interfaces: list[InterfaceSpec] = []
        packet_index = 0
        while file_obj.tell() < file_size:
            if coverage.blocks_seen >= MAX_PCAPNG_BLOCKS:
                coverage.scan_complete = False
                coverage.truncation_reason = "block_limit"
                coverage.limitation("pcapng_block_limit_reached")
                return
            start = file_obj.tell()
            remaining = file_size - start
            if remaining < 12:
                coverage.scan_complete = False
                coverage.truncation_reason = "truncated_block_header"
                coverage.limitation("truncated_pcapng_block_header")
                return
            first_eight = _read_exact(file_obj, 8)
            block_type_bytes = first_eight[:4]
            if block_type_bytes == _PCAPNG_SHB_MAGIC:
                bom = _read_exact(file_obj, 4)
                if bom == b"\x4d\x3c\x2b\x1a":
                    block_endian = "<"
                elif bom == b"\x1a\x2b\x3c\x4d":
                    block_endian = ">"
                else:
                    raise PcapFormatError("Invalid PCAPNG byte-order magic")
                total_length = struct.unpack(
                    f"{block_endian}I", first_eight[4:8]
                )[0]
                block = first_eight + bom + _read_validated_block_remainder(
                    file_obj,
                    total_length,
                    already_read=12,
                    remaining_at_start=remaining,
                )
                _validate_block(block, block_endian, expected_type=0x0A0D0D0A)
                major, minor = struct.unpack(f"{block_endian}HH", block[12:16])
                if (major, minor) != (1, 0):
                    raise PcapFormatError("Unsupported PCAPNG version")
                endian = block_endian
                interfaces = []
                if len(coverage.endian_sections) >= MAX_SECTIONS:
                    raise PcapFormatError("PCAPNG section count exceeds limit")
                coverage.endian_sections.append(
                    "little" if endian == "<" else "big"
                )
                coverage.blocks_seen += 1
                if file_obj.tell() <= start:
                    raise PcapFormatError("PCAPNG parser did not advance")
                continue

            if endian is None:
                raise PcapFormatError("PCAPNG must start with a Section Header Block")
            block_type, total_length = struct.unpack(f"{endian}II", first_eight)
            block = first_eight + _read_validated_block_remainder(
                file_obj,
                total_length,
                already_read=8,
                remaining_at_start=remaining,
            )
            _validate_block(block, endian, expected_type=block_type)
            coverage.blocks_seen += 1
            body = block[8:-4]

            if block_type == 1:
                if len(body) < 8 or len(interfaces) >= MAX_INTERFACES:
                    raise PcapFormatError("Invalid or excessive PCAPNG interfaces")
                link_type, _reserved, snaplen = struct.unpack(
                    f"{endian}HHI", body[:8]
                )
                if snaplen > MAX_RECORD_BYTES:
                    raise PcapFormatError("PCAPNG interface snaplen exceeds limit")
                units, precision, offset, option_limitations = _interface_options(
                    body[8:], endian
                )
                for limitation in option_limitations:
                    coverage.limitation(limitation)
                interfaces.append(
                    InterfaceSpec(
                        link_type=link_type,
                        snaplen=snaplen,
                        timestamp_units_per_second=units,
                        timestamp_precision=precision,
                        timestamp_offset_seconds=offset,
                    )
                )
                coverage.interface_count += 1
                coverage.link_types.add(link_type)
                coverage.timestamp_precisions.add(precision)
            elif block_type == 6:
                if packet_index >= MAX_PACKET_RECORDS:
                    coverage.scan_complete = False
                    coverage.truncation_reason = "packet_record_limit"
                    coverage.limitation("packet_record_limit_reached")
                    return
                if len(body) < 20:
                    raise PcapFormatError("Invalid PCAPNG Enhanced Packet Block")
                interface_id, ts_high, ts_low, captured_length, original_length = (
                    struct.unpack(f"{endian}IIIII", body[:20])
                )
                if interface_id >= len(interfaces):
                    raise PcapFormatError("PCAPNG packet references unknown interface")
                interface = interfaces[interface_id]
                _validate_packet_lengths(
                    captured_length,
                    original_length,
                    interface.snaplen,
                )
                padded_length = _align4(captured_length)
                if 20 + padded_length > len(body):
                    raise PcapFormatError("Truncated PCAPNG packet data")
                packet_index += 1
                coverage.packet_records_seen += 1
                coverage.captured_bytes_seen += captured_length
                timestamp = _pcapng_timestamp(
                    (ts_high << 32) | ts_low,
                    interface,
                    coverage,
                )
                coverage.observe_timestamp(timestamp)
                packet_data = body[20 : 20 + min(captured_length, PACKET_HEADER_READ_BYTES)]
                decoded = _decode_packet(
                    packet_data,
                    packet_index=packet_index,
                    timestamp=timestamp,
                    captured_length=captured_length,
                    original_length=original_length,
                    link_type=interface.link_type,
                    coverage=coverage,
                )
                if decoded is not None:
                    yield decoded
            elif block_type == 3:
                if packet_index >= MAX_PACKET_RECORDS:
                    coverage.scan_complete = False
                    coverage.truncation_reason = "packet_record_limit"
                    coverage.limitation("packet_record_limit_reached")
                    return
                if len(body) < 4 or not interfaces:
                    raise PcapFormatError("Invalid PCAPNG Simple Packet Block")
                original_length = struct.unpack(f"{endian}I", body[:4])[0]
                interface = interfaces[0]
                captured_length = (
                    min(original_length, interface.snaplen)
                    if interface.snaplen
                    else original_length
                )
                _validate_packet_lengths(
                    captured_length,
                    original_length,
                    interface.snaplen,
                )
                if 4 + _align4(captured_length) > len(body):
                    raise PcapFormatError("Truncated PCAPNG Simple Packet data")
                packet_index += 1
                coverage.packet_records_seen += 1
                coverage.captured_bytes_seen += captured_length
                coverage.observe_timestamp(None)
                coverage.limitation("simple_packet_block_has_no_timestamp")
                packet_data = body[4 : 4 + min(captured_length, PACKET_HEADER_READ_BYTES)]
                decoded = _decode_packet(
                    packet_data,
                    packet_index=packet_index,
                    timestamp=None,
                    captured_length=captured_length,
                    original_length=original_length,
                    link_type=interface.link_type,
                    coverage=coverage,
                )
                if decoded is not None:
                    yield decoded
            else:
                coverage.unknown_blocks += 1

            if file_obj.tell() <= start:
                raise PcapFormatError("PCAPNG parser did not advance")

    return coverage, packets()


def _interface_options(
    data: bytes,
    endian: str,
) -> tuple[int | None, str, int, list[str]]:
    units: int | None = 1_000_000
    precision = "decimal_6"
    offset = 0
    limitations: list[str] = []
    option_count = 0
    cursor = 0
    while cursor + 4 <= len(data):
        option_count += 1
        if option_count > MAX_OPTIONS_PER_BLOCK:
            raise PcapFormatError("PCAPNG option count exceeds limit")
        code, length = struct.unpack(f"{endian}HH", data[cursor : cursor + 4])
        cursor += 4
        if code == 0:
            if length != 0:
                raise PcapFormatError("Invalid PCAPNG end-of-options")
            break
        padded = _align4(length)
        if cursor + padded > len(data):
            raise PcapFormatError("Truncated PCAPNG option")
        value = data[cursor : cursor + length]
        cursor += padded
        if code == 9 and length == 1:
            raw = value[0]
            if raw & 0x80:
                exponent = raw & 0x7F
                if exponent > 63:
                    units = None
                    precision = "unsupported_binary_resolution"
                    limitations.append("timestamp_resolution_unsupported")
                else:
                    units = 1 << exponent
                    precision = f"binary_{exponent}"
            else:
                exponent = raw
                if exponent > 18:
                    units = None
                    precision = "unsupported_decimal_resolution"
                    limitations.append("timestamp_resolution_unsupported")
                else:
                    units = 10**exponent
                    precision = f"decimal_{exponent}"
        elif code == 14 and length == 8:
            offset = struct.unpack(f"{endian}q", value)[0]
    return units, precision, offset, limitations


def _pcapng_timestamp(
    ticks: int,
    interface: InterfaceSpec,
    coverage: Coverage,
) -> str | None:
    if interface.timestamp_units_per_second is None:
        coverage.limitation("timestamp_unavailable_due_to_resolution")
        return None
    timestamp = _format_epoch_fraction(
        Fraction(interface.timestamp_offset_seconds, 1)
        + Fraction(ticks, interface.timestamp_units_per_second)
    )
    if timestamp is None:
        coverage.limitation("timestamp_out_of_range")
    return timestamp


def _decode_packet(
    data: bytes,
    *,
    packet_index: int,
    timestamp: str | None,
    captured_length: int,
    original_length: int,
    link_type: int,
    coverage: Coverage,
) -> PacketObservation | None:
    network = _network_payload(data, link_type)
    if network is None:
        coverage.unsupported_link_packets += 1
        coverage.limitation("unsupported_or_truncated_link_layer")
        return None
    ethertype, payload = network
    if ethertype == 0x0800:
        decoded = _decode_ipv4(payload)
    elif ethertype == 0x86DD:
        decoded = _decode_ipv6(payload)
    else:
        coverage.unsupported_network_packets += 1
        return None
    if decoded is None:
        coverage.malformed_packets += 1
        coverage.limitation("malformed_or_truncated_ip_header")
        return None
    (
        src_ip,
        dst_ip,
        protocol,
        src_port,
        dst_port,
        fragmented,
        non_first_fragment,
        transport_unavailable,
    ) = decoded
    if transport_unavailable:
        if fragmented:
            coverage.fragments_without_transport += 1
            coverage.limitation("fragment_without_transport_ports")
        else:
            coverage.limitation("truncated_or_bounded_transport_header")
        if protocol == "other":
            coverage.limitation("unsupported_or_bounded_ipv6_extension_chain")
    coverage.ip_packets_decoded += 1
    return PacketObservation(
        packet_index=packet_index,
        timestamp=timestamp,
        src_ip=src_ip,
        dst_ip=dst_ip,
        protocol=protocol,
        src_port=src_port,
        dst_port=dst_port,
        captured_length=captured_length,
        original_length=original_length,
        link_type=link_type,
        fragmented=fragmented,
        non_first_fragment=non_first_fragment,
    )


def _network_payload(data: bytes, link_type: int) -> tuple[int, bytes] | None:
    if link_type == DLT_EN10MB:
        if len(data) < 14:
            return None
        ethertype = int.from_bytes(data[12:14], "big")
        offset = 14
        vlan_count = 0
        while ethertype in {0x8100, 0x88A8, 0x9100} and vlan_count < 2:
            if len(data) < offset + 4:
                return None
            ethertype = int.from_bytes(data[offset + 2 : offset + 4], "big")
            offset += 4
            vlan_count += 1
        return ethertype, data[offset:]
    if link_type in {DLT_RAW, DLT_IPV4, DLT_IPV6}:
        if not data:
            return None
        version = data[0] >> 4
        if link_type == DLT_IPV4 or version == 4:
            return 0x0800, data
        if link_type == DLT_IPV6 or version == 6:
            return 0x86DD, data
        return None
    if link_type == DLT_LINUX_SLL:
        if len(data) < 16:
            return None
        return int.from_bytes(data[14:16], "big"), data[16:]
    if link_type == DLT_LINUX_SLL2:
        if len(data) < 20:
            return None
        return int.from_bytes(data[:2], "big"), data[20:]
    if link_type in {DLT_NULL, DLT_LOOP}:
        if len(data) < 5:
            return None
        version = data[4] >> 4
        if version == 4:
            return 0x0800, data[4:]
        if version == 6:
            return 0x86DD, data[4:]
    return None


def _decode_ipv4(data: bytes):
    if len(data) < 20 or data[0] >> 4 != 4:
        return None
    ihl = (data[0] & 0x0F) * 4
    if ihl < 20 or len(data) < ihl:
        return None
    total_length = int.from_bytes(data[2:4], "big")
    if total_length < ihl:
        return None
    protocol_number = data[9]
    src_ip = ip_address(data[12:16])
    dst_ip = ip_address(data[16:20])
    fragment_field = int.from_bytes(data[6:8], "big")
    fragment_offset = fragment_field & 0x1FFF
    more_fragments = bool(fragment_field & 0x2000)
    fragmented = more_fragments or fragment_offset != 0
    non_first = fragment_offset != 0
    protocol = _protocol_name(protocol_number, ipv6=False)
    src_port = dst_port = None
    transport_unavailable = non_first
    if not non_first:
        src_port, dst_port, missing = _transport_ports(data[ihl:], protocol)
        transport_unavailable = missing
    return (
        src_ip,
        dst_ip,
        protocol,
        src_port,
        dst_port,
        fragmented,
        non_first,
        transport_unavailable,
    )


def _decode_ipv6(data: bytes):
    if len(data) < 40 or data[0] >> 4 != 6:
        return None
    src_ip = ip_address(data[8:24])
    dst_ip = ip_address(data[24:40])
    next_header = data[6]
    offset = 40
    extension_count = 0
    extension_bytes = 0
    fragmented = False
    non_first = False
    while next_header in {0, 43, 44, 51, 60}:
        extension_count += 1
        if extension_count > MAX_IPV6_EXTENSION_HEADERS:
            return (
                src_ip,
                dst_ip,
                "other",
                None,
                None,
                fragmented,
                non_first,
                True,
            )
        if next_header == 44:
            if len(data) < offset + 8:
                return None
            following = data[offset]
            fragment_field = int.from_bytes(data[offset + 2 : offset + 4], "big")
            fragment_offset = (fragment_field >> 3) & 0x1FFF
            fragmented = True
            non_first = fragment_offset != 0
            header_length = 8
        elif next_header == 51:
            if len(data) < offset + 2:
                return None
            following = data[offset]
            header_length = (data[offset + 1] + 2) * 4
        else:
            if len(data) < offset + 2:
                return None
            following = data[offset]
            header_length = (data[offset + 1] + 1) * 8
        if header_length <= 0 or len(data) < offset + header_length:
            return None
        extension_bytes += header_length
        if extension_bytes > MAX_IPV6_EXTENSION_BYTES:
            return (
                src_ip,
                dst_ip,
                "other",
                None,
                None,
                fragmented,
                non_first,
                True,
            )
        offset += header_length
        next_header = following
        if non_first:
            break
    protocol = _protocol_name(next_header, ipv6=True)
    src_port = dst_port = None
    transport_unavailable = non_first
    if not non_first:
        src_port, dst_port, missing = _transport_ports(data[offset:], protocol)
        transport_unavailable = missing
    return (
        src_ip,
        dst_ip,
        protocol,
        src_port,
        dst_port,
        fragmented,
        non_first,
        transport_unavailable,
    )


def _transport_ports(data: bytes, protocol: str) -> tuple[int | None, int | None, bool]:
    if protocol in {"tcp", "udp"}:
        if len(data) < 4:
            return None, None, True
        return int.from_bytes(data[:2], "big"), int.from_bytes(data[2:4], "big"), False
    return None, None, False


def _protocol_name(value: int, *, ipv6: bool) -> str:
    if value == 6:
        return "tcp"
    if value == 17:
        return "udp"
    if value == 1 and not ipv6:
        return "icmp"
    if value == 58 and ipv6:
        return "icmpv6"
    return "other"


def _apply_filters(
    evidence_id: str,
    packet: PacketObservation,
    filters: tuple[FilterSpec, ...],
    results: dict[str, FilterResult],
) -> None:
    for spec in filters:
        if not _packet_matches(packet, spec):
            continue
        result = results[spec.filter_id]
        result.match_count += 1
        if packet.timestamp is not None:
            if result.first_match_time is None or packet.timestamp < result.first_match_time:
                result.first_match_time = packet.timestamp
            if result.last_match_time is None or packet.timestamp > result.last_match_time:
                result.last_match_time = packet.timestamp
        current_total = sum(len(item.observations) for item in results.values())
        if (
            len(result.observations) >= MAX_OBSERVATIONS_PER_FILTER
            or current_total >= MAX_OBSERVATIONS_TOTAL
        ):
            continue
        result.observations.append(
            {
                "evidence_id": evidence_id,
                "packet_index": packet.packet_index,
                "timestamp": packet.timestamp,
                "src_ip": str(packet.src_ip),
                "dst_ip": str(packet.dst_ip),
                "protocol": packet.protocol,
                "src_port": packet.src_port,
                "dst_port": packet.dst_port,
                "captured_length": packet.captured_length,
                "original_length": packet.original_length,
                "link_type": {
                    "value": packet.link_type,
                    "name": _LINK_TYPE_NAMES.get(packet.link_type, "unsupported"),
                },
                "fragmented": packet.fragmented,
                "non_first_fragment": packet.non_first_fragment,
                "evidence_refs": [evidence_id],
            }
        )


def _packet_matches(packet: PacketObservation, spec: FilterSpec) -> bool:
    if spec.protocol is not None and packet.protocol != spec.protocol:
        return False
    if spec.src_port is not None and packet.src_port != spec.src_port:
        return False
    if spec.dst_port is not None and packet.dst_port != spec.dst_port:
        return False
    if (
        spec.any_port is not None
        and packet.src_port != spec.any_port
        and packet.dst_port != spec.any_port
    ):
        return False
    if spec.ip_value is None and spec.network is None:
        return True
    candidates = (
        (packet.src_ip, packet.dst_ip)
        if spec.ip_direction == "any"
        else ((packet.src_ip,) if spec.ip_direction == "source" else (packet.dst_ip,))
    )
    if spec.ip_value is not None:
        return any(candidate == spec.ip_value for candidate in candidates)
    return any(
        candidate.version == spec.network.version and candidate in spec.network
        for candidate in candidates
    )


def _read_validated_block_remainder(
    file_obj: BinaryIO,
    total_length: int,
    *,
    already_read: int,
    remaining_at_start: int,
) -> bytes:
    if (
        total_length < 12
        or total_length % 4
        or total_length > MAX_RECORD_BYTES
        or total_length > remaining_at_start
        or total_length < already_read
    ):
        raise PcapFormatError("Invalid PCAPNG block length")
    return _read_exact(file_obj, total_length - already_read)


def _validate_block(block: bytes, endian: str, *, expected_type: int) -> None:
    if len(block) < 12:
        raise PcapFormatError("PCAPNG block is too short")
    block_type, total_length = struct.unpack(f"{endian}II", block[:8])
    trailer = struct.unpack(f"{endian}I", block[-4:])[0]
    if (
        block_type != expected_type
        or total_length != len(block)
        or trailer != total_length
    ):
        raise PcapFormatError("PCAPNG block framing mismatch")


def _validate_packet_lengths(
    captured_length: int,
    original_length: int,
    snaplen: int,
) -> None:
    if (
        captured_length > MAX_RECORD_BYTES
        or original_length < captured_length
        or (snaplen and captured_length > snaplen)
    ):
        raise PcapFormatError("Invalid PCAPNG packet length")


def _read_packet_prefix(file_obj: BinaryIO, captured_length: int) -> bytes:
    read_length = min(captured_length, PACKET_HEADER_READ_BYTES)
    prefix = _read_exact(file_obj, read_length)
    remaining = captured_length - read_length
    if remaining:
        file_obj.seek(remaining, 1)
    return prefix


def _read_exact(file_obj: BinaryIO, length: int) -> bytes:
    data = file_obj.read(length)
    if len(data) != length:
        raise PcapFormatError("Unexpected end of packet capture")
    return data


def _format_epoch_fraction(value: Fraction) -> str | None:
    total_nanoseconds = value.numerator * 1_000_000_000 // value.denominator
    seconds, nanoseconds = divmod(total_nanoseconds, 1_000_000_000)
    try:
        base = datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return f"{base.strftime('%Y-%m-%dT%H:%M:%S')}.{nanoseconds:09d}Z"


def _align4(value: int) -> int:
    return (value + 3) & ~3


__all__ = [
    "MAX_EVIDENCE",
    "MAX_FILTERS",
    "MAX_OBSERVATIONS_PER_FILTER",
    "MAX_OBSERVATIONS_TOTAL",
    "MAX_PACKET_RECORDS",
    "MAX_PCAPNG_BLOCKS",
    "PCAP_SOURCE_TYPE",
    "PcapAnalysisError",
    "PcapAnalysisNotFound",
    "PcapFormatError",
    "analyze_pcap_scoped",
    "preview_packet_capture",
]
