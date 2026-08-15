from __future__ import annotations

from collections import Counter
import contextlib
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from hashlib import sha256
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from threading import Event
from typing import Any, Callable, Mapping, Sequence

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.cases import safe_case_dir
from app.services.tshark_process import (
    TsharkProcessLimits,
    TsharkProcessResult,
    TsharkProcessStartError,
    run_tshark_process,
)
from app.services.tshark_toolpack import (
    TSHARK_PROTOCOL_FIELDS,
    TSHARK_TOOLPACK_VERSION,
    TsharkToolPack,
    resolve_tshark_toolpack,
)


PCAP_PROTOCOL_SCHEMA_VERSION = "traceusb.pcap_protocol_analysis.v1"
PCAP_PROTOCOL_SOURCE_TYPE = "packet_capture"
PCAP_PROTOCOL_PAGE_SIZE = 20_000
PCAP_PROTOCOL_MAX_PACKET_INDEX = 250_000
PCAP_PROTOCOL_SENTINEL_PACKET_INDEX = 250_001
PCAP_PROTOCOL_MAX_PACKET_START = 240_001
PCAP_PROTOCOL_MAX_HINTS = 16
PCAP_PROTOCOL_MAX_ITEMS = 32
PCAP_PROTOCOL_MAX_FIELD_VALUES = 16
PCAP_PROTOCOL_MAX_LIMITATIONS = 32

LOCKED_TSHARK_FIELDS = TSHARK_PROTOCOL_FIELDS
EK_FIELD_BY_TSHARK_FIELD: Mapping[str, str] = {
    field: field.replace(".", "_") for field in LOCKED_TSHARK_FIELDS
}
if len(set(EK_FIELD_BY_TSHARK_FIELD.values())) != len(LOCKED_TSHARK_FIELDS):
    raise RuntimeError("Locked TShark fields collide after EK normalization.")
LOCKED_EK_FIELDS = frozenset(EK_FIELD_BY_TSHARK_FIELD.values())

_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_PROTOCOL_TOKEN = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_MAC_PATTERN = re.compile(r"^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$")
_SYSTEM_ENV_KEYS = (
    "SystemRoot",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
)
_TSHARK_PREFERENCES = (
    "tcp.desegment_tcp_streams:TRUE",
    "tcp.reassemble_out_of_order:FALSE",
    "http.desegment_body:TRUE",
    "http.dechunk_body:TRUE",
    "tls.desegment_ssl_records:TRUE",
    "tls.desegment_ssl_application_data:TRUE",
)


class PcapProtocolAnalysisError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        stdout_bytes: int = 0,
        stderr_bytes: int = 0,
        partial_rows_discarded: int = 0,
        engine_version: str = TSHARK_TOOLPACK_VERSION,
        pack_manifest_sha256: str = "",
    ):
        super().__init__(message)
        self.code = code
        self.stdout_bytes = max(0, int(stdout_bytes))
        self.stderr_bytes = max(0, int(stderr_bytes))
        self.partial_rows_discarded = max(0, int(partial_rows_discarded))
        self.engine_version = engine_version
        self.pack_manifest_sha256 = pack_manifest_sha256


class PcapProtocolEvidenceInvalid(PcapProtocolAnalysisError):
    pass


class PcapProtocolOutputInvalid(PcapProtocolAnalysisError):
    pass


@dataclass(frozen=True, slots=True)
class _EvidenceAuthority:
    evidence_id: str
    path: Path
    size: int
    sha256: str
    identity: tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class EkPacket:
    number: int
    values: Mapping[str, tuple[str, ...]]


@dataclass(slots=True)
class _Aggregate:
    packet_count: int = 0
    captured_bytes: int = 0
    payload_bytes: int = 0
    first_timestamp: str | None = None
    last_timestamp: str | None = None

    def observe(
        self,
        *,
        captured_bytes: int,
        payload_bytes: int,
        timestamp: str | None,
    ) -> None:
        self.packet_count += 1
        self.captured_bytes += max(0, captured_bytes)
        self.payload_bytes += max(0, payload_bytes)
        if timestamp is not None:
            if self.first_timestamp is None or timestamp < self.first_timestamp:
                self.first_timestamp = timestamp
            if self.last_timestamp is None or timestamp > self.last_timestamp:
                self.last_timestamp = timestamp


@dataclass(slots=True)
class _HintAggregate:
    kind: str
    value: str
    source: str
    packet_numbers: list[int]
    packet_count: int = 0
    first_timestamp: str | None = None
    last_timestamp: str | None = None

    def observe(self, packet_number: int, timestamp: str | None) -> None:
        self.packet_count += 1
        if len(self.packet_numbers) < 8:
            self.packet_numbers.append(packet_number)
        if timestamp is not None:
            if self.first_timestamp is None or timestamp < self.first_timestamp:
                self.first_timestamp = timestamp
            if self.last_timestamp is None or timestamp > self.last_timestamp:
                self.last_timestamp = timestamp


ProcessRunner = Callable[..., TsharkProcessResult]
ToolPackResolver = Callable[[RuntimePaths], TsharkToolPack]


def analyze_pcap_protocol_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_id: str,
    packet_start: int = 1,
    ip_hints: Sequence[str] = (),
    domain_hints: Sequence[str] = (),
    port_hints: Sequence[int] = (),
    source_tool_call_id: str | None = None,
    cancellation: Event | None = None,
    process_runner: ProcessRunner = run_tshark_process,
    toolpack_resolver: ToolPackResolver = resolve_tshark_toolpack,
    process_limits: TsharkProcessLimits | None = None,
) -> dict[str, Any]:
    packet_start = validate_packet_start(packet_start)
    canonical_ip_hints = canonical_ip_hints_tuple(ip_hints)
    canonical_domain_hints = canonical_domain_hints_tuple(domain_hints)
    canonical_port_hints = canonical_port_hints_tuple(port_hints)
    authority = _load_and_verify_evidence(runtime, case_id, evidence_id)
    pack = toolpack_resolver(runtime)

    page_end = min(
        packet_start + PCAP_PROTOCOL_PAGE_SIZE - 1,
        PCAP_PROTOCOL_MAX_PACKET_INDEX,
    )
    read_endpoint = min(
        page_end + 1,
        PCAP_PROTOCOL_SENTINEL_PACKET_INDEX,
    )
    scratch = _create_scratch(runtime)
    result: TsharkProcessResult | None = None
    try:
        invocation = build_tshark_invocation(
            pack,
            evidence_path=authority.path,
            packet_start=packet_start,
            read_endpoint=read_endpoint,
        )
        environment = build_tshark_environment(pack, scratch)
        try:
            result = process_runner(
                invocation,
                cwd=scratch,
                environment=environment,
                limits=process_limits or TsharkProcessLimits(),
                cancellation=cancellation,
            )
        except TsharkProcessStartError as exc:
            raise PcapProtocolAnalysisError(
                "tshark_start_failed",
                "TShark could not be started.",
                engine_version=pack.engine_version,
                pack_manifest_sha256=pack.files_manifest_sha256,
            ) from exc
        except (OSError, RuntimeError, ValueError) as exc:
            raise PcapProtocolAnalysisError(
                "tshark_start_failed",
                "TShark process supervision failed.",
                engine_version=pack.engine_version,
                pack_manifest_sha256=pack.files_manifest_sha256,
            ) from exc

        _raise_for_process_result(result, pack)
        try:
            packets = parse_tshark_ek(
                result.stdout,
                packet_start=packet_start,
                read_endpoint=read_endpoint,
            )
        except PcapProtocolOutputInvalid as exc:
            raise PcapProtocolOutputInvalid(
                exc.code,
                str(exc),
                stdout_bytes=result.stdout_bytes_observed,
                stderr_bytes=result.stderr_bytes_observed,
                partial_rows_discarded=_partial_row_count(result.stdout),
                engine_version=pack.engine_version,
                pack_manifest_sha256=pack.files_manifest_sha256,
            ) from exc
        _verify_evidence_unchanged(authority)
        return project_pcap_protocol_packets(
            packets,
            evidence_id=evidence_id,
            packet_start=packet_start,
            page_end=page_end,
            read_endpoint=read_endpoint,
            ip_hints=canonical_ip_hints,
            domain_hints=canonical_domain_hints,
            port_hints=canonical_port_hints,
            source_tool_call_id=source_tool_call_id,
            pack=pack,
            process_result=result,
        )
    finally:
        _remove_owned_scratch(scratch)


def validate_packet_start(value: int) -> int:
    if (
        type(value) is not int
        or value < 1
        or value > PCAP_PROTOCOL_MAX_PACKET_START
        or (value - 1) % PCAP_PROTOCOL_PAGE_SIZE != 0
    ):
        raise ValueError(
            "packet_start must be 1+n*20000 within the bounded capture range"
        )
    return value


def canonical_ip_hints_tuple(values: Sequence[str]) -> tuple[str, ...]:
    if len(values) > PCAP_PROTOCOL_MAX_HINTS:
        raise ValueError("ip_hints exceeds the bounded hint limit")
    normalized: list[str] = []
    for value in values:
        if not isinstance(value, str) or not value or value != value.strip():
            raise ValueError("ip_hints must contain canonical IP strings")
        try:
            canonical = str(ip_address(value))
        except ValueError as exc:
            raise ValueError("ip_hints must contain canonical IP strings") from exc
        if canonical != value:
            raise ValueError("ip_hints must contain canonical IP strings")
        normalized.append(canonical)
    if len(normalized) != len(set(normalized)):
        raise ValueError("ip_hints must be unique")
    return tuple(normalized)


def canonical_domain_hints_tuple(values: Sequence[str]) -> tuple[str, ...]:
    if len(values) > PCAP_PROTOCOL_MAX_HINTS:
        raise ValueError("domain_hints exceeds the bounded hint limit")
    normalized: list[str] = []
    for value in values:
        canonical = canonical_domain(value)
        if canonical != value:
            raise ValueError("domain_hints must contain canonical ASCII/IDNA domains")
        normalized.append(canonical)
    if len(normalized) != len(set(normalized)):
        raise ValueError("domain_hints must be unique")
    return tuple(normalized)


def canonical_port_hints_tuple(values: Sequence[int]) -> tuple[int, ...]:
    if len(values) > PCAP_PROTOCOL_MAX_HINTS:
        raise ValueError("port_hints exceeds the bounded hint limit")
    normalized: list[int] = []
    for value in values:
        if type(value) is not int or value < 0 or value > 65_535:
            raise ValueError("port_hints must contain integers from 0 through 65535")
        normalized.append(value)
    if len(normalized) != len(set(normalized)):
        raise ValueError("port_hints must be unique")
    return tuple(normalized)


def canonical_domain(value: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("domain must be a nonempty unpadded string")
    without_dot = value[:-1] if value.endswith(".") else value
    if not without_dot or without_dot.endswith("."):
        raise ValueError("domain must contain at most one trailing dot")
    try:
        canonical = without_dot.encode("idna").decode("ascii").lower()
    except (UnicodeError, ValueError) as exc:
        raise ValueError("domain is not valid IDNA") from exc
    if len(canonical) > 253:
        raise ValueError("domain exceeds 253 characters")
    labels = canonical.split(".")
    if any(
        not label
        or len(label) > 63
        or label.startswith("-")
        or label.endswith("-")
        or re.fullmatch(r"[a-z0-9-]+", label) is None
        for label in labels
    ):
        raise ValueError("domain labels are invalid")
    return canonical


def build_tshark_invocation(
    pack: TsharkToolPack,
    *,
    evidence_path: Path,
    packet_start: int,
    read_endpoint: int,
) -> list[str]:
    validate_packet_start(packet_start)
    if (
        type(read_endpoint) is not int
        or read_endpoint < packet_start
        or read_endpoint > PCAP_PROTOCOL_SENTINEL_PACKET_INDEX
    ):
        raise ValueError("read_endpoint is outside the bounded packet range")
    invocation = [
        str(pack.executable),
        "-2",
        "-n",
        "-r",
        str(evidence_path),
        "-c",
        str(read_endpoint),
        "-Y",
        f"frame.number >= {packet_start}",
    ]
    for preference in _TSHARK_PREFERENCES:
        invocation.extend(("-o", preference))
    invocation.extend(("-T", "ek"))
    for field in LOCKED_TSHARK_FIELDS:
        invocation.extend(("-e", field))
    return invocation


def build_tshark_environment(
    pack: TsharkToolPack,
    scratch: Path,
    inherited: Mapping[str, str] | None = None,
) -> dict[str, str]:
    source = os.environ if inherited is None else inherited
    environment = {
        key: source[key]
        for key in _SYSTEM_ENV_KEYS
        if isinstance(source.get(key), str) and source[key]
    }
    environment.update(
        {
            "PATH": str(pack.root),
            "WIRESHARK_CONFIG_DIR": str(scratch / "config"),
            "WIRESHARK_PLUGIN_DIR": str(scratch / "plugins"),
            "WIRESHARK_EXTCAP_DIR": str(scratch / "extcap"),
            "TEMP": str(scratch / "temp"),
            "TMP": str(scratch / "temp"),
        }
    )
    return environment


def parse_tshark_ek(
    value: bytes,
    *,
    packet_start: int,
    read_endpoint: int,
) -> tuple[EkPacket, ...]:
    if not isinstance(value, bytes):
        raise PcapProtocolOutputInvalid(
            "tshark_output_invalid",
            "TShark EK output must be bytes.",
        )
    try:
        decoded = value.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PcapProtocolOutputInvalid(
            "tshark_output_invalid",
            "TShark EK output is not valid UTF-8.",
        ) from exc
    lines = decoded.splitlines()
    if len(lines) % 2:
        raise PcapProtocolOutputInvalid(
            "tshark_output_invalid",
            "TShark EK output ended with an incomplete document.",
        )
    if len(lines) > (PCAP_PROTOCOL_PAGE_SIZE + 1) * 2:
        raise PcapProtocolOutputInvalid(
            "tshark_output_invalid",
            "TShark EK output exceeded the packet page contract.",
        )
    packets: list[EkPacket] = []
    previous = 0
    for offset in range(0, len(lines), 2):
        if not lines[offset] or not lines[offset + 1]:
            raise PcapProtocolOutputInvalid(
                "tshark_output_invalid",
                "TShark EK output contains an empty line.",
            )
        index = _strict_json_object(lines[offset])
        document = _strict_json_object(lines[offset + 1])
        if set(index) != {"index"} or not isinstance(index["index"], dict):
            raise PcapProtocolOutputInvalid(
                "tshark_output_invalid",
                "TShark EK index shape is invalid.",
            )
        if (
            set(index["index"]) != {"_index"}
            or not isinstance(index["index"]["_index"], str)
            or not index["index"]["_index"]
            or len(index["index"]["_index"]) > 256
        ):
            raise PcapProtocolOutputInvalid(
                "tshark_output_invalid",
                "TShark EK index metadata is invalid.",
            )
        if set(document) != {"timestamp", "layers"}:
            raise PcapProtocolOutputInvalid(
                "tshark_output_invalid",
                "TShark EK document shape is invalid.",
            )
        if (
            not isinstance(document["timestamp"], str)
            or not document["timestamp"].isdigit()
            or len(document["timestamp"]) > 32
        ):
            raise PcapProtocolOutputInvalid(
                "tshark_output_invalid",
                "TShark EK timestamp is invalid.",
            )
        layers = document["layers"]
        if not isinstance(layers, dict) or not set(layers).issubset(LOCKED_EK_FIELDS):
            raise PcapProtocolOutputInvalid(
                "tshark_output_invalid",
                "TShark EK fields drifted from the locked contract.",
            )
        normalized: dict[str, tuple[str, ...]] = {}
        for key, field_values in layers.items():
            if (
                not isinstance(field_values, list)
                or len(field_values) > 64
                or any(
                    not isinstance(item, str)
                    or "\x00" in item
                    or len(item.encode("utf-8")) > 512 * 1024
                    for item in field_values
                )
            ):
                raise PcapProtocolOutputInvalid(
                    "tshark_output_invalid",
                    "TShark EK field cardinality or type is invalid.",
                )
            normalized[key] = tuple(field_values)
        frame_values = normalized.get("frame_number", ())
        if (
            len(frame_values) != 1
            or re.fullmatch(r"[1-9][0-9]*", frame_values[0]) is None
        ):
            raise PcapProtocolOutputInvalid(
                "tshark_output_invalid",
                "TShark EK frame number is missing or noncanonical.",
            )
        number = int(frame_values[0])
        expected_number = packet_start + len(packets)
        if (
            number < packet_start
            or number > read_endpoint
            or number <= previous
            or number != expected_number
        ):
            raise PcapProtocolOutputInvalid(
                "tshark_output_invalid",
                "TShark EK frame ordering is invalid.",
            )
        previous = number
        packets.append(EkPacket(number=number, values=normalized))
    return tuple(packets)


def project_pcap_protocol_packets(
    packets: Sequence[EkPacket],
    *,
    evidence_id: str,
    packet_start: int,
    page_end: int,
    read_endpoint: int,
    ip_hints: Sequence[str],
    domain_hints: Sequence[str],
    port_hints: Sequence[int],
    source_tool_call_id: str | None,
    pack: TsharkToolPack,
    process_result: TsharkProcessResult,
) -> dict[str, Any]:
    formal_packets = tuple(item for item in packets if item.number <= page_end)
    sentinel_packets = tuple(item for item in packets if item.number > page_end)
    if len(sentinel_packets) > 1 or any(
        item.number != read_endpoint for item in sentinel_packets
    ):
        raise PcapProtocolOutputInvalid(
            "tshark_output_invalid",
            "TShark EK sentinel contract is invalid.",
        )
    sentinel_observed = bool(sentinel_packets)
    scan_boundary_reached = (
        sentinel_observed
        and sentinel_packets[0].number == PCAP_PROTOCOL_SENTINEL_PACKET_INDEX
    )
    has_more = sentinel_observed and page_end < PCAP_PROTOCOL_MAX_PACKET_INDEX
    capture_eof_observed = not sentinel_observed

    limitations: set[str] = {
        "page_scope_only",
        "page_boundary_may_limit_reassembly",
        "protocol_observations_are_advisory",
        "zero_observations_do_not_prove_historical_absence",
    }
    truncated_counts: Counter[str] = Counter()
    protocol_counts: Counter[str] = Counter()
    flows: dict[str, dict[str, Any]] = {}
    arp: dict[str, dict[str, Any]] = {}
    icmp: dict[str, dict[str, Any]] = {}
    dns_observations: list[dict[str, Any]] = []
    tls_observations: list[dict[str, Any]] = []
    http_observations: list[dict[str, Any]] = []
    hint_aggregates: dict[tuple[str, str, str], _HintAggregate] = {}
    timestamp_values: list[str] = []
    captured_bytes_total = 0
    payload_bytes_total = 0

    ip_hint_set = set(ip_hints)
    domain_hint_set = set(domain_hints)
    port_hint_set = set(port_hints)

    for packet in formal_packets:
        values = packet.values
        timestamp = _packet_timestamp(values, limitations)
        if timestamp is not None:
            timestamp_values.append(timestamp)
        captured_bytes = _first_nonnegative_int(values, "frame_cap_len") or 0
        original_bytes = _first_nonnegative_int(values, "frame_len") or 0
        captured_bytes_total += captured_bytes
        network = _network_endpoints(values, limitations)
        transport = _transport(values, limitations)
        payload_bytes = transport["payload_bytes"] if transport is not None else 0
        payload_bytes_total += payload_bytes

        _observe_protocols(values, protocol_counts, limitations)
        if network is not None and transport is not None:
            _observe_flow(
                flows,
                network=network,
                transport=transport,
                captured_bytes=captured_bytes,
                payload_bytes=payload_bytes,
                timestamp=timestamp,
                values=values,
            )
        _observe_arp(
            arp,
            packet=packet,
            timestamp=timestamp,
            values=values,
            limitations=limitations,
        )
        _observe_icmp(
            icmp,
            timestamp=timestamp,
            values=values,
            captured_bytes=captured_bytes,
        )

        dns_item, dns_domain_candidates, dns_ip_candidates = _dns_observation(
            packet,
            timestamp=timestamp,
            network=network,
            values=values,
            limitations=limitations,
            truncated_counts=truncated_counts,
        )
        if dns_item is not None:
            dns_observations.append(dns_item)
        tls_item, tls_domain_candidates = _tls_observation(
            packet,
            timestamp=timestamp,
            network=network,
            transport=transport,
            values=values,
            limitations=limitations,
            truncated_counts=truncated_counts,
        )
        if tls_item is not None:
            tls_observations.append(tls_item)
        http_item, http_domain_candidates = _http_observation(
            packet,
            timestamp=timestamp,
            network=network,
            transport=transport,
            values=values,
            limitations=limitations,
            truncated_counts=truncated_counts,
        )
        if http_item is not None:
            http_observations.append(http_item)

        candidates: set[tuple[str, str, str]] = set()
        if network is not None:
            candidates.update(
                {
                    ("ip", network["src_ip"], network["src_field"]),
                    ("ip", network["dst_ip"], network["dst_field"]),
                }
            )
        for source, candidate in _arp_ip_candidates(values):
            candidates.add(("ip", candidate, source))
        candidates.update(("ip", item, source) for source, item in dns_ip_candidates)
        candidates.update(
            ("domain", item, source) for source, item in dns_domain_candidates
        )
        candidates.update(
            ("domain", item, source) for source, item in tls_domain_candidates
        )
        candidates.update(
            ("domain", item, source) for source, item in http_domain_candidates
        )
        if transport is not None:
            candidates.update(
                {
                    ("port", str(transport["src_port"]), f"{transport['protocol']}.srcport"),
                    ("port", str(transport["dst_port"]), f"{transport['protocol']}.dstport"),
                }
            )
        for kind, candidate, source in sorted(candidates):
            matched = (
                candidate in ip_hint_set
                if kind == "ip"
                else candidate in domain_hint_set
                if kind == "domain"
                else int(candidate) in port_hint_set
            )
            if not matched:
                continue
            key = (kind, candidate, source)
            aggregate = hint_aggregates.setdefault(
                key,
                _HintAggregate(
                    kind=kind,
                    value=candidate,
                    source=source,
                    packet_numbers=[],
                ),
            )
            aggregate.observe(packet.number, timestamp)

        if original_bytes and captured_bytes and captured_bytes < original_bytes:
            limitations.add("capture_snaplen_truncation_observed")

    protocol_items = [
        {"protocol": name, "packet_count": count}
        for name, count in sorted(
            protocol_counts.items(),
            key=lambda item: (-item[1], item[0]),
        )
    ]
    flow_items = sorted(
        (_public_flow(key, item) for key, item in flows.items()),
        key=lambda item: (
            -item["packet_count"],
            -item["captured_bytes"],
            item["flow_key"],
        ),
    )
    arp_items = sorted(
        (_public_arp(key, item) for key, item in arp.items()),
        key=lambda item: item["observation_key"],
    )
    icmp_items = sorted(
        (_public_icmp(key, item) for key, item in icmp.items()),
        key=lambda item: (
            -item["packet_count"],
            item["ip_version"],
            item["type"],
            item["code"],
        ),
    )
    hint_items = [
        {
            "kind": item.kind,
            "value": item.value,
            "source": item.source,
            "packet_count": item.packet_count,
            "packet_numbers": list(item.packet_numbers),
            "first_timestamp": item.first_timestamp,
            "last_timestamp": item.last_timestamp,
        }
        for item in sorted(
            hint_aggregates.values(),
            key=lambda item: (item.kind, item.value, item.source),
        )
    ]

    bounded_protocols = _bounded(protocol_items)
    bounded_flows = _bounded(flow_items)
    bounded_arp = _bounded(arp_items)
    bounded_icmp = _bounded(icmp_items)
    bounded_dns = _bounded(dns_observations)
    bounded_tls = _bounded(tls_observations)
    bounded_http = _bounded(http_observations)
    bounded_hints = _bounded(hint_items)
    for name, bounded in (
        ("protocol_counts", bounded_protocols),
        ("flow_summary", bounded_flows),
        ("arp_observations", bounded_arp),
        ("icmp_summary", bounded_icmp),
        ("dns_observations", bounded_dns),
        ("tls_observations", bounded_tls),
        ("http_observations", bounded_http),
        ("hint_matches", bounded_hints),
    ):
        if bounded["truncated"]:
            truncated_counts[name] += bounded["total"] - bounded["returned"]
            limitations.add(f"{name}_truncated")
    if scan_boundary_reached:
        limitations.add("maximum_packet_scan_boundary_reached")
    if not formal_packets:
        limitations.add(
            "page_start_beyond_last_packet"
            if packet_start > 1
            else "capture_contains_no_projected_packets"
        )
    if any(truncated_counts.values()):
        limitations.add("bounded_projection_truncated")

    next_packet_start = page_end + 1 if has_more else None
    page_start_beyond = not formal_packets and packet_start > 1
    coverage = {
        "requested_packet_start": packet_start,
        "page_packet_start": formal_packets[0].number if formal_packets else None,
        "page_packet_end": formal_packets[-1].number if formal_packets else None,
        "page_packet_count": len(formal_packets),
        "page_size": PCAP_PROTOCOL_PAGE_SIZE,
        "page_end_boundary": page_end,
        "read_endpoint": read_endpoint,
        "has_more": has_more,
        "next_packet_start": next_packet_start,
        "sentinel_packet_observed": sentinel_observed,
        "capture_eof_observed": capture_eof_observed,
        "scan_boundary_reached": scan_boundary_reached,
        "coverage_complete_for_capture": (
            capture_eof_observed and not scan_boundary_reached
        ),
        "page_start_beyond_last_packet": page_start_beyond,
        "page_boundary_may_limit_reassembly": True,
        "first_packet_timestamp": min(timestamp_values) if timestamp_values else None,
        "last_packet_timestamp": max(timestamp_values) if timestamp_values else None,
        "captured_bytes": captured_bytes_total,
        "payload_bytes": payload_bytes_total,
    }
    limitation_values = sorted(limitations)
    if len(limitation_values) > PCAP_PROTOCOL_MAX_LIMITATIONS:
        truncated_counts["limitations"] += (
            len(limitation_values) - PCAP_PROTOCOL_MAX_LIMITATIONS
        )
        limitation_values = limitation_values[:PCAP_PROTOCOL_MAX_LIMITATIONS]

    return {
        "content_type": "pcap_protocol_analysis",
        "schema_version": PCAP_PROTOCOL_SCHEMA_VERSION,
        "requested_evidence_id": evidence_id,
        "consumed_evidence_id": evidence_id,
        "source_tool_call_id": source_tool_call_id,
        "engine": {
            "name": "tshark",
            "version": pack.engine_version,
            "external_process": True,
        },
        "tool_pack": {
            "component": "wireshark-tshark",
            "version": pack.engine_version,
            "platform": pack.platform,
            "manifest_sha256": pack.files_manifest_sha256,
            "file_count": pack.file_count,
            "total_bytes": pack.total_bytes,
        },
        "coverage": coverage,
        "protocol_counts": bounded_protocols,
        "flow_summary": bounded_flows,
        "arp_observations": bounded_arp,
        "icmp_summary": bounded_icmp,
        "dns_observations": bounded_dns,
        "tls_observations": bounded_tls,
        "http_observations": bounded_http,
        "hint_matches": bounded_hints,
        "limitations": limitation_values,
        "truncated_counts": dict(sorted(truncated_counts.items())),
        "process_metrics": {
            "elapsed_seconds": round(process_result.elapsed_seconds, 6),
            "stdout_bytes": process_result.stdout_bytes_observed,
            "stderr_bytes": process_result.stderr_bytes_observed,
            "peak_private_commit_bytes": process_result.peak_private_commit_bytes,
        },
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "payload_inspected": True,
        "raw_packet_returned": False,
        "raw_stream_returned": False,
        "file_extraction_performed": False,
        "name_resolution_disabled": True,
    }


def _strict_json_object(value: str) -> dict[str, Any]:
    def object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = item
        return result

    try:
        parsed = json.loads(
            value,
            object_pairs_hook=object_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(
                ValueError("invalid JSON constant")
            ),
        )
    except (json.JSONDecodeError, ValueError) as exc:
        raise PcapProtocolOutputInvalid(
            "tshark_output_invalid",
            "TShark EK output contains invalid JSON.",
        ) from exc
    if not isinstance(parsed, dict):
        raise PcapProtocolOutputInvalid(
            "tshark_output_invalid",
            "TShark EK output must contain JSON objects.",
        )
    return parsed


def _raise_for_process_result(
    result: TsharkProcessResult,
    pack: TsharkToolPack,
) -> None:
    code = ""
    if result.cancelled:
        code = "tshark_cancelled"
    elif result.timed_out:
        code = "tshark_timeout"
    elif result.memory_limit_exceeded:
        code = "tshark_memory_limit_exceeded"
    elif result.output_limit_exceeded:
        code = "tshark_output_limit_exceeded"
    elif result.return_code != 0:
        code = "tshark_capture_parse_failed"
    if not code:
        return
    raise PcapProtocolAnalysisError(
        code,
        "TShark did not complete the bounded protocol analysis.",
        stdout_bytes=result.stdout_bytes_observed,
        stderr_bytes=result.stderr_bytes_observed,
        partial_rows_discarded=_partial_row_count(result.stdout),
        engine_version=pack.engine_version,
        pack_manifest_sha256=pack.files_manifest_sha256,
    )


def _partial_row_count(value: bytes) -> int:
    return min(
        PCAP_PROTOCOL_PAGE_SIZE + 1,
        max(0, len(value.splitlines()) // 2),
    )


def _load_and_verify_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
) -> _EvidenceAuthority:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir() or not db_path.is_file():
        raise PcapProtocolEvidenceInvalid(
            "pcap_protocol_evidence_invalid",
            "Case workspace is unavailable.",
        )
    with create_session(db_path) as session:
        record = session.exec(
            select(EvidenceRecord).where(
                EvidenceRecord.case_id == case_id,
                EvidenceRecord.evidence_id == evidence_id,
            )
        ).first()
    if record is None or record.source_type != PCAP_PROTOCOL_SOURCE_TYPE:
        raise PcapProtocolEvidenceInvalid(
            "pcap_protocol_evidence_invalid",
            "Requested Evidence is not a current-Case packet capture.",
        )
    recorded_hash = str(record.sha256).lower()
    if (
        type(record.size) is not int
        or record.size < 0
        or _SHA256_PATTERN.fullmatch(recorded_hash) is None
    ):
        raise PcapProtocolEvidenceInvalid(
            "pcap_protocol_evidence_invalid",
            "Packet-capture Evidence metadata is invalid.",
        )
    try:
        path = runtime.abs_from_rel(record.stored_rel_path)
        path.relative_to(case_dir)
        _assert_canonical_no_reparse(runtime.traceusb_home, path)
        size, digest, identity = _hash_file_identity(path)
    except (OSError, RuntimeError, ValueError) as exc:
        raise PcapProtocolEvidenceInvalid(
            "pcap_protocol_evidence_invalid",
            "Packet-capture Evidence path is unavailable or unsafe.",
        ) from exc
    if size != record.size or digest != recorded_hash:
        raise PcapProtocolEvidenceInvalid(
            "pcap_protocol_evidence_invalid",
            "Packet-capture Evidence integrity verification failed.",
        )
    return _EvidenceAuthority(
        evidence_id=evidence_id,
        path=path,
        size=size,
        sha256=digest,
        identity=identity,
    )


def _verify_evidence_unchanged(authority: _EvidenceAuthority) -> None:
    try:
        size, digest, identity = _hash_file_identity(authority.path)
    except OSError as exc:
        raise PcapProtocolEvidenceInvalid(
            "pcap_protocol_evidence_invalid",
            "Packet-capture Evidence became unavailable during analysis.",
        ) from exc
    if (
        size != authority.size
        or digest != authority.sha256
        or identity != authority.identity
    ):
        raise PcapProtocolEvidenceInvalid(
            "pcap_protocol_evidence_invalid",
            "Packet-capture Evidence changed during analysis.",
        )


def _hash_file_identity(path: Path) -> tuple[int, str, tuple[int, int, int, int]]:
    digest = sha256()
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise OSError("Evidence is not a regular file")
        total = 0
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            digest.update(chunk)
        after = os.fstat(stream.fileno())
    before_identity = _stat_identity(before)
    if before_identity != _stat_identity(after) or total != int(after.st_size):
        raise OSError("Evidence identity changed while hashing")
    return total, digest.hexdigest(), before_identity


def _stat_identity(value: os.stat_result) -> tuple[int, int, int, int]:
    return (
        int(value.st_dev),
        int(value.st_ino),
        int(value.st_size),
        int(value.st_mtime_ns),
    )


def _assert_canonical_no_reparse(root: Path, path: Path) -> None:
    root_abs = Path(os.path.abspath(root))
    path_abs = Path(os.path.abspath(path))
    try:
        relative = path_abs.relative_to(root_abs)
    except ValueError as exc:
        raise ValueError("Evidence path escapes TRACEUSB_HOME") from exc
    resolved = path_abs.resolve(strict=True)
    if resolved != path_abs:
        raise ValueError("Evidence path uses an alias")
    current = root_abs
    for part in ((), *[(item,) for item in relative.parts]):
        if part:
            current = current / part[0]
        value = current.lstat()
        if current.is_symlink() or (
            getattr(value, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE
        ):
            raise ValueError("Evidence path uses a reparse point")
    if not resolved.is_file():
        raise ValueError("Evidence path is not a regular file")


def _create_scratch(runtime: RuntimePaths) -> Path:
    home = runtime.traceusb_home.resolve(strict=True)
    _assert_directory_no_reparse(home)
    try:
        scratch = Path(tempfile.mkdtemp(prefix=".traceusb-tshark-", dir=home))
        for name in ("config", "plugins", "extcap", "temp"):
            (scratch / name).mkdir()
        _assert_directory_no_reparse(scratch)
        return scratch
    except OSError as exc:
        raise PcapProtocolAnalysisError(
            "tshark_start_failed",
            "TShark scratch workspace could not be created.",
        ) from exc


def _assert_directory_no_reparse(path: Path) -> None:
    value = path.lstat()
    if (
        not stat.S_ISDIR(value.st_mode)
        or path.is_symlink()
        or getattr(value, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE
    ):
        raise ValueError("TShark scratch path must be a canonical directory")


def _remove_owned_scratch(path: Path) -> None:
    if not path.name.startswith(".traceusb-tshark-"):
        return
    with contextlib.suppress(OSError):
        shutil.rmtree(path)


def _values(
    values: Mapping[str, tuple[str, ...]],
    key: str,
    *,
    limit: int = PCAP_PROTOCOL_MAX_FIELD_VALUES,
) -> tuple[str, ...]:
    return tuple(values.get(key, ())[:limit])


def _one(values: Mapping[str, tuple[str, ...]], key: str) -> str | None:
    items = values.get(key, ())
    return items[0] if items else None


def _first_nonnegative_int(
    values: Mapping[str, tuple[str, ...]],
    key: str,
) -> int | None:
    value = _one(values, key)
    if value is None or re.fullmatch(r"[0-9]+", value) is None:
        return None
    parsed = int(value)
    return parsed if parsed >= 0 else None


def _flag(values: Mapping[str, tuple[str, ...]], key: str) -> bool:
    return any(value in {"1", "true", "True"} for value in values.get(key, ()))


def _packet_timestamp(
    values: Mapping[str, tuple[str, ...]],
    limitations: set[str],
) -> str | None:
    raw = _one(values, "frame_time_epoch")
    if raw is None:
        limitations.add("packet_timestamp_missing")
        return None
    try:
        parsed = Decimal(raw)
    except InvalidOperation:
        limitations.add("packet_timestamp_invalid")
        return None
    if not parsed.is_finite() or parsed < 0:
        limitations.add("packet_timestamp_invalid")
        return None
    seconds = int(parsed.to_integral_value(rounding=ROUND_FLOOR))
    if seconds > 253_402_300_799:
        limitations.add("packet_timestamp_invalid")
        return None
    nanos = int((parsed - Decimal(seconds)) * Decimal(1_000_000_000))
    try:
        base = datetime.fromtimestamp(seconds, timezone.utc)
    except (OverflowError, OSError, ValueError):
        limitations.add("packet_timestamp_invalid")
        return None
    return f"{base:%Y-%m-%dT%H:%M:%S}.{nanos:09d}Z"


def _network_endpoints(
    values: Mapping[str, tuple[str, ...]],
    limitations: set[str],
) -> dict[str, str] | None:
    src_field = "ip_src" if values.get("ip_src") else "ipv6_src"
    dst_field = "ip_dst" if values.get("ip_dst") else "ipv6_dst"
    src_values = values.get(src_field, ())
    dst_values = values.get(dst_field, ())
    if not src_values or not dst_values:
        return None
    if len(src_values) > 1 or len(dst_values) > 1:
        limitations.add("multiple_network_layers_first_selected")
    try:
        src_ip = str(ip_address(src_values[0]))
        dst_ip = str(ip_address(dst_values[0]))
    except ValueError:
        limitations.add("network_endpoint_invalid")
        return None
    return {
        "src_ip": src_ip,
        "dst_ip": dst_ip,
        "src_field": "ip.src" if src_field == "ip_src" else "ipv6.src",
        "dst_field": "ip.dst" if dst_field == "ip_dst" else "ipv6.dst",
    }


def _transport(
    values: Mapping[str, tuple[str, ...]],
    limitations: set[str],
) -> dict[str, Any] | None:
    protocol = "tcp" if values.get("tcp_srcport") else "udp" if values.get("udp_srcport") else ""
    if not protocol:
        return None
    src_values = values.get(f"{protocol}_srcport", ())
    dst_values = values.get(f"{protocol}_dstport", ())
    if len(src_values) != 1 or len(dst_values) != 1:
        limitations.add("transport_endpoint_invalid")
        return None
    if any(re.fullmatch(r"[0-9]+", item) is None for item in (*src_values, *dst_values)):
        limitations.add("transport_endpoint_invalid")
        return None
    src_port = int(src_values[0])
    dst_port = int(dst_values[0])
    if src_port > 65_535 or dst_port > 65_535:
        limitations.add("transport_endpoint_invalid")
        return None
    stream_raw = _one(values, f"{protocol}_stream")
    stream_id = (
        int(stream_raw)
        if stream_raw is not None and re.fullmatch(r"[0-9]+", stream_raw)
        else None
    )
    if protocol == "tcp":
        payload = _first_nonnegative_int(values, "tcp_len") or 0
    else:
        udp_length = _first_nonnegative_int(values, "udp_length") or 0
        payload = max(0, udp_length - 8)
    return {
        "protocol": protocol,
        "src_port": src_port,
        "dst_port": dst_port,
        "stream_id": stream_id,
        "payload_bytes": payload,
    }


def _observe_protocols(
    values: Mapping[str, tuple[str, ...]],
    counts: Counter[str],
    limitations: set[str],
) -> None:
    packet_protocols: set[str] = set()
    for raw in values.get("frame_protocols", ()):
        for value in raw.split(":"):
            canonical = value.strip().lower()
            if not canonical:
                continue
            if _PROTOCOL_TOKEN.fullmatch(canonical) is None:
                limitations.add("protocol_name_invalid")
                continue
            packet_protocols.add(canonical)
    counts.update(packet_protocols)


def _canonical_endpoint(
    ip_value: str,
    port: int,
) -> tuple[int, int, int, str, str]:
    parsed = ip_address(ip_value)
    rendered = f"[{parsed}]:{port}" if parsed.version == 6 else f"{parsed}:{port}"
    return (parsed.version, int(parsed), port, rendered, str(parsed))


def _observe_flow(
    flows: dict[str, dict[str, Any]],
    *,
    network: Mapping[str, str],
    transport: Mapping[str, Any],
    captured_bytes: int,
    payload_bytes: int,
    timestamp: str | None,
    values: Mapping[str, tuple[str, ...]],
) -> None:
    endpoints = sorted(
        (
            _canonical_endpoint(network["src_ip"], int(transport["src_port"])),
            _canonical_endpoint(network["dst_ip"], int(transport["dst_port"])),
        )
    )
    endpoint_a = {"ip": endpoints[0][4], "port": endpoints[0][2]}
    endpoint_b = {"ip": endpoints[1][4], "port": endpoints[1][2]}
    protocol = str(transport["protocol"])
    stream_id = transport["stream_id"]
    key = (
        f"{protocol}|stream:{stream_id}|{endpoints[0][3]}|{endpoints[1][3]}"
        if stream_id is not None
        else f"{protocol}|endpoint|{endpoints[0][3]}|{endpoints[1][3]}"
    )
    item = flows.setdefault(
        key,
        {
            "aggregate": _Aggregate(),
            "protocol": protocol,
            "stream_id": stream_id,
            "endpoint_a": endpoint_a,
            "endpoint_b": endpoint_b,
            "analysis_flags": Counter(),
        },
    )
    item["aggregate"].observe(
        captured_bytes=captured_bytes,
        payload_bytes=payload_bytes,
        timestamp=timestamp,
    )
    if protocol == "tcp":
        for field, name in (
            ("tcp_analysis_retransmission", "retransmission"),
            ("tcp_analysis_fast_retransmission", "fast_retransmission"),
            ("tcp_analysis_spurious_retransmission", "spurious_retransmission"),
            ("tcp_analysis_lost_segment", "lost_segment"),
            ("tcp_analysis_out_of_order", "out_of_order"),
        ):
            if _flag(values, field):
                item["analysis_flags"][name] += 1


def _public_flow(key: str, item: Mapping[str, Any]) -> dict[str, Any]:
    aggregate: _Aggregate = item["aggregate"]
    return {
        "flow_key": key,
        "protocol": item["protocol"],
        "stream_id": item["stream_id"],
        "stream_id_available": item["stream_id"] is not None,
        "endpoint_a": item["endpoint_a"],
        "endpoint_b": item["endpoint_b"],
        "packet_count": aggregate.packet_count,
        "captured_bytes": aggregate.captured_bytes,
        "payload_bytes": aggregate.payload_bytes,
        "first_timestamp": aggregate.first_timestamp,
        "last_timestamp": aggregate.last_timestamp,
        "tcp_analysis_flags": dict(sorted(item["analysis_flags"].items())),
    }


def _observe_arp(
    result: dict[str, dict[str, Any]],
    *,
    packet: EkPacket,
    timestamp: str | None,
    values: Mapping[str, tuple[str, ...]],
    limitations: set[str],
) -> None:
    src_ip = _canonical_ip(_one(values, "arp_src_proto_ipv4"))
    dst_ip = _canonical_ip(_one(values, "arp_dst_proto_ipv4"))
    src_mac = _canonical_mac(_one(values, "arp_src_hw_mac"))
    dst_mac = _canonical_mac(_one(values, "arp_dst_hw_mac"))
    if not any((src_ip, dst_ip, src_mac, dst_mac)):
        return
    if src_ip is None or dst_ip is None:
        limitations.add("arp_protocol_address_invalid")
    key = "|".join(item or "" for item in (src_ip, src_mac, dst_ip, dst_mac))
    item = result.setdefault(
        key,
        {
            "sender_ip": src_ip,
            "sender_mac": src_mac,
            "target_ip": dst_ip,
            "target_mac": dst_mac,
            "packet_numbers": [],
            "aggregate": _Aggregate(),
        },
    )
    if len(item["packet_numbers"]) < 8:
        item["packet_numbers"].append(packet.number)
    item["aggregate"].observe(
        captured_bytes=_first_nonnegative_int(values, "frame_cap_len") or 0,
        payload_bytes=0,
        timestamp=timestamp,
    )


def _public_arp(key: str, item: Mapping[str, Any]) -> dict[str, Any]:
    aggregate: _Aggregate = item["aggregate"]
    return {
        "observation_key": key,
        "sender_ip": item["sender_ip"],
        "sender_mac": item["sender_mac"],
        "target_ip": item["target_ip"],
        "target_mac": item["target_mac"],
        "packet_count": aggregate.packet_count,
        "packet_numbers": item["packet_numbers"],
        "first_timestamp": aggregate.first_timestamp,
        "last_timestamp": aggregate.last_timestamp,
    }


def _observe_icmp(
    result: dict[str, dict[str, Any]],
    *,
    timestamp: str | None,
    values: Mapping[str, tuple[str, ...]],
    captured_bytes: int,
) -> None:
    version = 4 if values.get("icmp_type") else 6 if values.get("icmpv6_type") else 0
    if not version:
        return
    prefix = "icmp" if version == 4 else "icmpv6"
    type_value = _first_nonnegative_int(values, f"{prefix}_type")
    code_value = _first_nonnegative_int(values, f"{prefix}_code")
    if type_value is None:
        return
    code_value = 0 if code_value is None else code_value
    key = f"{version}|{type_value}|{code_value}"
    item = result.setdefault(
        key,
        {
            "ip_version": version,
            "type": type_value,
            "code": code_value,
            "aggregate": _Aggregate(),
        },
    )
    item["aggregate"].observe(
        captured_bytes=captured_bytes,
        payload_bytes=0,
        timestamp=timestamp,
    )


def _public_icmp(key: str, item: Mapping[str, Any]) -> dict[str, Any]:
    aggregate: _Aggregate = item["aggregate"]
    return {
        "summary_key": key,
        "ip_version": item["ip_version"],
        "type": item["type"],
        "code": item["code"],
        "packet_count": aggregate.packet_count,
        "captured_bytes": aggregate.captured_bytes,
        "first_timestamp": aggregate.first_timestamp,
        "last_timestamp": aggregate.last_timestamp,
    }


def _dns_observation(
    packet: EkPacket,
    *,
    timestamp: str | None,
    network: Mapping[str, str] | None,
    values: Mapping[str, tuple[str, ...]],
    limitations: set[str],
    truncated_counts: Counter[str],
) -> tuple[
    dict[str, Any] | None,
    set[tuple[str, str]],
    set[tuple[str, str]],
]:
    keys = (
        "dns_id",
        "dns_flags_response",
        "dns_qry_name",
        "dns_qry_type",
        "dns_flags_rcode",
        "dns_a",
        "dns_aaaa",
        "dns_cname",
    )
    if not any(values.get(key) for key in keys):
        return None, set(), set()
    names = _canonical_domains(
        values.get("dns_qry_name", ()),
        "dns.qry.name",
        limitations,
        truncated_counts,
    )
    cnames = _canonical_domains(
        values.get("dns_cname", ()),
        "dns.cname",
        limitations,
        truncated_counts,
    )
    ipv4 = _canonical_ips(
        values.get("dns_a", ()),
        version=4,
        limitations=limitations,
        truncated_counts=truncated_counts,
    )
    ipv6 = _canonical_ips(
        values.get("dns_aaaa", ()),
        version=6,
        limitations=limitations,
        truncated_counts=truncated_counts,
    )
    item = {
        "packet_number": packet.number,
        "timestamp": timestamp,
        "src_ip": network["src_ip"] if network else None,
        "dst_ip": network["dst_ip"] if network else None,
        "dns_id": _first_nonnegative_int(values, "dns_id"),
        "is_response": _flag(values, "dns_flags_response"),
        "query_names": names,
        "query_types": list(_values(values, "dns_qry_type")),
        "rcode": _first_nonnegative_int(values, "dns_flags_rcode"),
        "answers_ipv4": ipv4,
        "answers_ipv6": ipv6,
        "cnames": cnames,
    }
    domain_candidates = {
        ("dns.qry.name", item) for item in names
    } | {("dns.cname", item) for item in cnames}
    ip_candidates = {("dns.a", item) for item in ipv4} | {
        ("dns.aaaa", item) for item in ipv6
    }
    return item, domain_candidates, ip_candidates


def _tls_observation(
    packet: EkPacket,
    *,
    timestamp: str | None,
    network: Mapping[str, str] | None,
    transport: Mapping[str, Any] | None,
    values: Mapping[str, tuple[str, ...]],
    limitations: set[str],
    truncated_counts: Counter[str],
) -> tuple[dict[str, Any] | None, set[tuple[str, str]]]:
    keys = (
        "tls_record_version",
        "tls_handshake_type",
        "tls_handshake_extensions_server_name",
        "tls_handshake_version",
        "tls_handshake_ciphersuite",
    )
    if not any(values.get(key) for key in keys):
        return None, set()
    server_names = _canonical_domains(
        values.get("tls_handshake_extensions_server_name", ()),
        "tls.handshake.extensions_server_name",
        limitations,
        truncated_counts,
    )
    item = {
        "packet_number": packet.number,
        "timestamp": timestamp,
        "src_ip": network["src_ip"] if network else None,
        "dst_ip": network["dst_ip"] if network else None,
        "src_port": transport["src_port"] if transport else None,
        "dst_port": transport["dst_port"] if transport else None,
        "server_names": server_names,
        "record_versions": list(_values(values, "tls_record_version")),
        "handshake_types": list(_values(values, "tls_handshake_type")),
        "handshake_versions": list(_values(values, "tls_handshake_version")),
        "ciphersuites": list(_values(values, "tls_handshake_ciphersuite")),
    }
    return item, {
        ("tls.handshake.extensions_server_name", value) for value in server_names
    }


def _http_observation(
    packet: EkPacket,
    *,
    timestamp: str | None,
    network: Mapping[str, str] | None,
    transport: Mapping[str, Any] | None,
    values: Mapping[str, tuple[str, ...]],
    limitations: set[str],
    truncated_counts: Counter[str],
) -> tuple[dict[str, Any] | None, set[tuple[str, str]]]:
    keys = (
        "http_request_method",
        "http_host",
        "http_request_uri",
        "http_request_version",
        "http_response_code",
        "http_response_phrase",
        "http_content_type",
    )
    if not any(values.get(key) for key in keys):
        return None, set()
    hosts: list[str] = []
    canonical_hosts: set[str] = set()
    for raw in _bounded_field_values(
        values.get("http_host", ()),
        truncated_counts,
    ):
        display, was_truncated = _truncate_text(raw, 253)
        if was_truncated:
            truncated_counts["field_text"] += 1
        hosts.append(display)
        try:
            canonical_hosts.add(canonical_domain(_strip_http_host_port(raw)))
        except ValueError:
            limitations.add("http_host_noncanonical")
    item = {
        "packet_number": packet.number,
        "timestamp": timestamp,
        "src_ip": network["src_ip"] if network else None,
        "dst_ip": network["dst_ip"] if network else None,
        "src_port": transport["src_port"] if transport else None,
        "dst_port": transport["dst_port"] if transport else None,
        "request_methods": _bounded_text_values(
            values.get("http_request_method", ()),
            limit_chars=64,
            truncated_counts=truncated_counts,
        ),
        "hosts": hosts,
        "request_uris": _bounded_text_values(
            values.get("http_request_uri", ()),
            limit_chars=512,
            truncated_counts=truncated_counts,
        ),
        "request_versions": _bounded_text_values(
            values.get("http_request_version", ()),
            limit_chars=64,
            truncated_counts=truncated_counts,
        ),
        "response_codes": list(_values(values, "http_response_code")),
        "response_phrases": _bounded_text_values(
            values.get("http_response_phrase", ()),
            limit_chars=256,
            truncated_counts=truncated_counts,
        ),
        "content_types": _bounded_text_values(
            values.get("http_content_type", ()),
            limit_chars=256,
            truncated_counts=truncated_counts,
        ),
    }
    return item, {("http.host", value) for value in canonical_hosts}


def _bounded(values: Sequence[dict[str, Any]]) -> dict[str, Any]:
    items = list(values[:PCAP_PROTOCOL_MAX_ITEMS])
    return {
        "total": len(values),
        "returned": len(items),
        "truncated": len(values) > len(items),
        "items": items,
    }


def _bounded_field_values(
    values: Sequence[str],
    truncated_counts: Counter[str],
) -> tuple[str, ...]:
    if len(values) > PCAP_PROTOCOL_MAX_FIELD_VALUES:
        truncated_counts["field_values"] += (
            len(values) - PCAP_PROTOCOL_MAX_FIELD_VALUES
        )
    return tuple(values[:PCAP_PROTOCOL_MAX_FIELD_VALUES])


def _bounded_text_values(
    values: Sequence[str],
    *,
    limit_chars: int,
    truncated_counts: Counter[str],
) -> list[str]:
    result: list[str] = []
    for value in _bounded_field_values(values, truncated_counts):
        projected, truncated = _truncate_text(value, limit_chars)
        if truncated:
            truncated_counts["field_text"] += 1
        result.append(projected)
    return result


def _truncate_text(value: str, limit: int) -> tuple[str, bool]:
    if len(value) <= limit:
        return value, False
    return value[:limit], True


def _canonical_domains(
    values: Sequence[str],
    source: str,
    limitations: set[str],
    truncated_counts: Counter[str],
) -> list[str]:
    result: list[str] = []
    for value in _bounded_field_values(values, truncated_counts):
        try:
            canonical = canonical_domain(value)
        except ValueError:
            limitations.add(f"{source.replace('.', '_')}_noncanonical")
            continue
        result.append(canonical)
    return sorted(set(result))


def _canonical_ips(
    values: Sequence[str],
    *,
    version: int,
    limitations: set[str],
    truncated_counts: Counter[str],
) -> list[str]:
    result: list[str] = []
    for value in _bounded_field_values(values, truncated_counts):
        try:
            canonical = ip_address(value)
        except ValueError:
            limitations.add("dns_answer_ip_noncanonical")
            continue
        if canonical.version != version:
            limitations.add("dns_answer_ip_version_mismatch")
            continue
        result.append(str(canonical))
    return sorted(set(result))


def _canonical_ip(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return str(ip_address(value))
    except ValueError:
        return None


def _canonical_mac(value: str | None) -> str | None:
    if value is None:
        return None
    lowered = value.lower()
    return lowered if _MAC_PATTERN.fullmatch(lowered) else None


def _arp_ip_candidates(
    values: Mapping[str, tuple[str, ...]],
) -> set[tuple[str, str]]:
    result: set[tuple[str, str]] = set()
    for key, source in (
        ("arp_src_proto_ipv4", "arp.src.proto_ipv4"),
        ("arp_dst_proto_ipv4", "arp.dst.proto_ipv4"),
    ):
        canonical = _canonical_ip(_one(values, key))
        if canonical is not None:
            result.add((source, canonical))
    return result


def _strip_http_host_port(value: str) -> str:
    if value.startswith("["):
        closing = value.find("]")
        if closing < 0:
            return value
        suffix = value[closing + 1 :]
        if suffix and (
            not suffix.startswith(":")
            or not suffix[1:].isdigit()
            or int(suffix[1:]) > 65_535
        ):
            return value
        return value[1:closing]
    if value.count(":") == 1:
        host, port = value.rsplit(":", 1)
        if port.isdigit() and 0 <= int(port) <= 65_535:
            return host
    return value


__all__ = [
    "EK_FIELD_BY_TSHARK_FIELD",
    "LOCKED_TSHARK_FIELDS",
    "PCAP_PROTOCOL_MAX_PACKET_INDEX",
    "PCAP_PROTOCOL_MAX_PACKET_START",
    "PCAP_PROTOCOL_PAGE_SIZE",
    "PCAP_PROTOCOL_SCHEMA_VERSION",
    "PCAP_PROTOCOL_SENTINEL_PACKET_INDEX",
    "PcapProtocolAnalysisError",
    "PcapProtocolEvidenceInvalid",
    "PcapProtocolOutputInvalid",
    "analyze_pcap_protocol_scoped",
    "build_tshark_environment",
    "build_tshark_invocation",
    "canonical_domain",
    "canonical_domain_hints_tuple",
    "canonical_ip_hints_tuple",
    "canonical_port_hints_tuple",
    "parse_tshark_ek",
    "project_pcap_protocol_packets",
    "validate_packet_start",
]
