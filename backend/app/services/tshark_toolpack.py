from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import stat
from typing import Any, Literal

from app.core.paths import RuntimePaths


TSHARK_TOOLPACK_LOCK_SCHEMA = "traceusb.tshark_toolpack_lock.v1"
TSHARK_TOOLPACK_COMPONENT = "wireshark-tshark"
TSHARK_TOOLPACK_VERSION = "4.6.7"
TSHARK_TOOLPACK_PLATFORM = "windows-x64"
TSHARK_TOOLPACK_DIRECTORY = "wireshark-tshark-4.6.7"
TSHARK_EXECUTABLE_NAME = "tshark.exe"
TSHARK_TOOLPACK_LOCK_REL_PATH = (
    Path("packaging") / "toolpacks" / "wireshark-tshark-4.6.7.lock.json"
)
TSHARK_TOOLPACK_REL_PATH = Path("tools") / TSHARK_TOOLPACK_DIRECTORY
TSHARK_PROTOCOL_FIELDS: tuple[str, ...] = (
    "frame.number",
    "frame.time_epoch",
    "frame.len",
    "frame.cap_len",
    "frame.protocols",
    "eth.src",
    "eth.dst",
    "ip.src",
    "ip.dst",
    "ipv6.src",
    "ipv6.dst",
    "arp.src.proto_ipv4",
    "arp.src.hw_mac",
    "arp.dst.proto_ipv4",
    "arp.dst.hw_mac",
    "tcp.srcport",
    "tcp.dstport",
    "tcp.stream",
    "tcp.len",
    "tcp.flags.syn",
    "tcp.flags.ack",
    "tcp.analysis.retransmission",
    "tcp.analysis.fast_retransmission",
    "tcp.analysis.spurious_retransmission",
    "tcp.analysis.lost_segment",
    "tcp.analysis.out_of_order",
    "udp.srcport",
    "udp.dstport",
    "udp.stream",
    "udp.length",
    "icmp.type",
    "icmp.code",
    "icmpv6.type",
    "icmpv6.code",
    "dns.id",
    "dns.flags.response",
    "dns.qry.name",
    "dns.qry.type",
    "dns.flags.rcode",
    "dns.a",
    "dns.aaaa",
    "dns.cname",
    "tls.record.version",
    "tls.handshake.type",
    "tls.handshake.extensions_server_name",
    "tls.handshake.version",
    "tls.handshake.ciphersuite",
    "http.request.method",
    "http.host",
    "http.request.uri",
    "http.request.version",
    "http.response.code",
    "http.response.phrase",
    "http.content_type",
)

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_EXPECTED_FILE_COUNT = 44
_EXPECTED_TOTAL_BYTES = 115_217_362
_EXPECTED_LICENSE = "GPL-2.0-or-later"
_EXPECTED_LICENSE_FILE = "COPYING.txt"
_EXPECTED_PROFILE = "minimal-core-v1"
_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_SUPPORTED_MACHINE_NAMES = frozenset({"amd64", "x86_64"})


class TsharkToolPackError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class TsharkToolPackUnavailable(TsharkToolPackError):
    pass


class TsharkToolPackIntegrityError(TsharkToolPackError):
    pass


class TsharkToolPackPlatformUnsupported(TsharkToolPackError):
    pass


@dataclass(frozen=True, slots=True)
class TsharkToolPack:
    root: Path
    executable: Path
    engine_version: str
    engine_version_first_line: str
    platform: str
    file_count: int
    total_bytes: int
    files_manifest_sha256: str
    lock_sha256: str


@dataclass(frozen=True, slots=True)
class TsharkToolPackReadiness:
    status: Literal["ready", "missing", "invalid", "unsupported"]
    reason_code: str
    engine_version: str = TSHARK_TOOLPACK_VERSION
    expected_version: str = TSHARK_TOOLPACK_VERSION
    pack_manifest_sha256: str = ""
    file_count: int = 0
    total_bytes: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "component": "tshark_protocol_analysis",
            "status": self.status,
            "reason_code": self.reason_code,
            "engine_version": self.engine_version,
            "expected_version": self.expected_version,
            "pack_manifest_sha256": self.pack_manifest_sha256,
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
            "header_pcap_analysis_available": True,
            "deep_protocol_analysis_available": self.status == "ready",
        }


def resolve_tshark_toolpack(
    runtime: RuntimePaths,
    *,
    enforce_platform: bool = True,
) -> TsharkToolPack:
    if enforce_platform:
        _require_supported_platform()

    lock_path = _canonical_runtime_child(
        runtime,
        TSHARK_TOOLPACK_LOCK_REL_PATH,
        missing_code="tool_pack_lock_unavailable",
        expect_file=True,
    )
    lock_bytes = _read_bounded_file(lock_path, max_bytes=512 * 1024)
    lock_sha256 = hashlib.sha256(lock_bytes).hexdigest()
    try:
        lock = json.loads(lock_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TsharkToolPackIntegrityError(
            "tool_pack_integrity_failed",
            "TShark Tool Pack lock is unreadable.",
        ) from exc
    normalized_files = _validate_lock(lock)

    pack_root = _canonical_runtime_child(
        runtime,
        TSHARK_TOOLPACK_REL_PATH,
        missing_code="tool_pack_unavailable",
        expect_file=False,
    )
    expected_by_path = {item["path"]: item for item in normalized_files}
    actual_by_path = _collect_actual_files(pack_root)
    if set(actual_by_path) != set(expected_by_path):
        raise TsharkToolPackIntegrityError(
            "tool_pack_integrity_failed",
            "TShark Tool Pack file set does not match the pinned manifest.",
        )

    total_bytes = 0
    for relative_path, expected in expected_by_path.items():
        candidate = actual_by_path[relative_path]
        candidate_stat = _canonical_regular_file(candidate)
        size = int(candidate_stat.st_size)
        if size != expected["size"]:
            raise TsharkToolPackIntegrityError(
                "tool_pack_integrity_failed",
                "TShark Tool Pack file size does not match the pinned manifest.",
            )
        actual_sha256 = _sha256_file(candidate)
        if not hmac.compare_digest(actual_sha256, expected["sha256"]):
            raise TsharkToolPackIntegrityError(
                "tool_pack_integrity_failed",
                "TShark Tool Pack file hash does not match the pinned manifest.",
            )
        total_bytes += size

    if total_bytes != _EXPECTED_TOTAL_BYTES:
        raise TsharkToolPackIntegrityError(
            "tool_pack_integrity_failed",
            "TShark Tool Pack aggregate size is invalid.",
        )

    executable = actual_by_path.get(TSHARK_EXECUTABLE_NAME)
    if executable is None:
        raise TsharkToolPackIntegrityError(
            "tool_pack_integrity_failed",
            "TShark Tool Pack executable is missing.",
        )
    _canonical_regular_file(executable)
    return TsharkToolPack(
        root=pack_root,
        executable=executable,
        engine_version=TSHARK_TOOLPACK_VERSION,
        engine_version_first_line=str(lock["engine_version_first_line"]),
        platform=TSHARK_TOOLPACK_PLATFORM,
        file_count=_EXPECTED_FILE_COUNT,
        total_bytes=total_bytes,
        files_manifest_sha256=str(lock["files_manifest_sha256"]),
        lock_sha256=lock_sha256,
    )


def inspect_tshark_toolpack(
    runtime: RuntimePaths,
    *,
    enforce_platform: bool = True,
) -> TsharkToolPackReadiness:
    try:
        pack = resolve_tshark_toolpack(runtime, enforce_platform=enforce_platform)
    except TsharkToolPackPlatformUnsupported as exc:
        return TsharkToolPackReadiness(
            status="unsupported",
            reason_code=exc.code,
        )
    except TsharkToolPackUnavailable as exc:
        return TsharkToolPackReadiness(
            status="missing",
            reason_code=exc.code,
        )
    except TsharkToolPackIntegrityError as exc:
        return TsharkToolPackReadiness(
            status="invalid",
            reason_code=exc.code,
        )
    return TsharkToolPackReadiness(
        status="ready",
        reason_code="",
        engine_version=pack.engine_version,
        expected_version=TSHARK_TOOLPACK_VERSION,
        pack_manifest_sha256=pack.files_manifest_sha256,
        file_count=pack.file_count,
        total_bytes=pack.total_bytes,
    )


def _require_supported_platform() -> None:
    machine = platform.machine().strip().lower()
    if os.name != "nt" or machine not in _SUPPORTED_MACHINE_NAMES:
        raise TsharkToolPackPlatformUnsupported(
            "tool_pack_platform_unsupported",
            "TShark Tool Pack v1 requires Windows x64.",
        )


def _validate_lock(value: Any) -> list[dict[str, Any]]:
    if type(value) is not dict:
        raise _integrity("TShark Tool Pack lock must be an object.")
    exact_scalars = {
        "schema_version": TSHARK_TOOLPACK_LOCK_SCHEMA,
        "component": TSHARK_TOOLPACK_COMPONENT,
        "engine_version": TSHARK_TOOLPACK_VERSION,
        "platform": TSHARK_TOOLPACK_PLATFORM,
        "pack_directory": TSHARK_TOOLPACK_DIRECTORY,
        "source_kind": "official_normal_installer_directory",
        "file_count": _EXPECTED_FILE_COUNT,
        "total_bytes": _EXPECTED_TOTAL_BYTES,
    }
    for key, expected in exact_scalars.items():
        if value.get(key) != expected:
            raise _integrity("TShark Tool Pack lock metadata is invalid.")
    version_line = value.get("engine_version_first_line")
    if (
        not isinstance(version_line, str)
        or not version_line.startswith("TShark (Wireshark) 4.6.7 ")
        or len(version_line) > 256
    ):
        raise _integrity("TShark Tool Pack version identity is invalid.")

    upstream = value.get("upstream")
    if type(upstream) is not dict:
        raise _integrity("TShark Tool Pack upstream provenance is invalid.")
    for key in (
        "project_url",
        "download_url",
        "installer_filename",
        "authenticode_status",
        "authenticode_subject",
        "authenticode_thumbprint",
        "source_tag_url",
        "source_archive_url",
    ):
        if not isinstance(upstream.get(key), str) or not upstream[key]:
            raise _integrity("TShark Tool Pack upstream provenance is incomplete.")
    if upstream.get("installer_size") != 97_612_640:
        raise _integrity("TShark Tool Pack installer size is invalid.")
    _require_sha256(upstream.get("installer_sha256"))
    if upstream.get("authenticode_status") != "Valid":
        raise _integrity("TShark Tool Pack signer status is invalid.")
    if upstream.get("authenticode_subject") != "Wireshark Foundation":
        raise _integrity("TShark Tool Pack signer identity is invalid.")
    if (
        upstream.get("authenticode_thumbprint")
        != "28D232A9F192D40BA16E5BF94EDFDF2FF21B64EA"
    ):
        raise _integrity("TShark Tool Pack signer thumbprint is invalid.")

    license_data = value.get("license")
    if (
        type(license_data) is not dict
        or license_data.get("spdx_expression") != _EXPECTED_LICENSE
        or license_data.get("pack_license_file") != _EXPECTED_LICENSE_FILE
        or not isinstance(license_data.get("upstream_license_url"), str)
        or not isinstance(license_data.get("redistribution_gate"), str)
    ):
        raise _integrity("TShark Tool Pack license metadata is invalid.")
    closure = value.get("closure")
    if (
        type(closure) is not dict
        or closure.get("profile") != _EXPECTED_PROFILE
        or closure.get("name_resolution_disabled") is not True
        or closure.get("plugins_allowed") is not False
        or closure.get("lua_scripts_allowed") is not False
        or closure.get("extcap_allowed") is not False
    ):
        raise _integrity("TShark Tool Pack closure policy is invalid.")
    pe_imports = closure.get("pe_imports")
    if (
        type(pe_imports) is not dict
        or pe_imports.get("root") != TSHARK_EXECUTABLE_NAME
        or pe_imports.get("pe_file_count") != 37
        or pe_imports.get("reachable_pe_file_count") != 37
        or pe_imports.get("missing_local_dependencies") != []
        or not _bounded_unique_sorted_strings(
            pe_imports.get("pe_files"),
            expected_count=37,
        )
        or not _bounded_unique_sorted_strings(
            pe_imports.get("system_dependencies"),
            expected_count=31,
        )
    ):
        raise _integrity("TShark Tool Pack PE import closure is invalid.")
    protocol_analysis = value.get("protocol_analysis")
    fields = (
        protocol_analysis.get("fields")
        if type(protocol_analysis) is dict
        else None
    )
    if (
        type(protocol_analysis) is not dict
        or protocol_analysis.get("output_format") != "ek"
        or protocol_analysis.get("ek_key_transform") != "dot_to_underscore"
        or fields != list(TSHARK_PROTOCOL_FIELDS)
        or protocol_analysis.get("field_count") != len(TSHARK_PROTOCOL_FIELDS)
    ):
        raise _integrity("TShark Tool Pack protocol field contract is invalid.")
    fields_sha256 = _require_sha256(protocol_analysis.get("fields_sha256"))
    canonical_fields = json.dumps(
        list(TSHARK_PROTOCOL_FIELDS),
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if not hmac.compare_digest(
        hashlib.sha256(canonical_fields).hexdigest(),
        fields_sha256,
    ):
        raise _integrity("TShark Tool Pack protocol field digest is invalid.")

    files = value.get("files")
    if type(files) is not list or len(files) != _EXPECTED_FILE_COUNT:
        raise _integrity("TShark Tool Pack file manifest is invalid.")
    normalized: list[dict[str, Any]] = []
    casefold_paths: set[str] = set()
    for item in files:
        if type(item) is not dict or set(item) != {"path", "size", "sha256"}:
            raise _integrity("TShark Tool Pack file entry is invalid.")
        relative_path = _validate_relative_file_path(item.get("path"))
        folded = relative_path.casefold()
        if folded in casefold_paths:
            raise _integrity("TShark Tool Pack file paths collide case-insensitively.")
        casefold_paths.add(folded)
        size = item.get("size")
        if type(size) is not int or size < 0 or size > 128 * 1024 * 1024:
            raise _integrity("TShark Tool Pack file size is invalid.")
        sha256_value = _require_sha256(item.get("sha256"))
        normalized.append(
            {
                "path": relative_path,
                "size": size,
                "sha256": sha256_value,
            }
        )
    if [item["path"] for item in normalized] != sorted(
        (item["path"] for item in normalized),
        key=str.casefold,
    ):
        raise _integrity("TShark Tool Pack file manifest ordering is invalid.")
    if sum(item["size"] for item in normalized) != _EXPECTED_TOTAL_BYTES:
        raise _integrity("TShark Tool Pack locked aggregate size is invalid.")
    if TSHARK_EXECUTABLE_NAME not in {item["path"] for item in normalized}:
        raise _integrity("TShark Tool Pack executable is not pinned.")
    if _EXPECTED_LICENSE_FILE not in {item["path"] for item in normalized}:
        raise _integrity("TShark Tool Pack license file is not pinned.")

    canonical_files = json.dumps(
        normalized,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    manifest_sha256 = _require_sha256(value.get("files_manifest_sha256"))
    if not hmac.compare_digest(
        hashlib.sha256(canonical_files).hexdigest(),
        manifest_sha256,
    ):
        raise _integrity("TShark Tool Pack file manifest digest is invalid.")
    return normalized


def _validate_relative_file_path(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 256:
        raise _integrity("TShark Tool Pack file path is invalid.")
    if "\\" in value or ":" in value or "\x00" in value:
        raise _integrity("TShark Tool Pack file path is unsafe.")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or len(path.parts) != 1
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise _integrity("TShark Tool Pack file path is unsafe.")
    lowered = value.casefold()
    if lowered.endswith(".lua") or "plugin" in lowered or "extcap" in lowered:
        raise _integrity("TShark Tool Pack executable extension surface is forbidden.")
    return value


def _collect_actual_files(root: Path) -> dict[str, Path]:
    actual: dict[str, Path] = {}
    folded: set[str] = set()
    try:
        entries = list(root.iterdir())
    except OSError as exc:
        raise _integrity("TShark Tool Pack directory is unreadable.") from exc
    for entry in entries:
        entry_stat = _lstat_no_reparse(entry)
        if not stat.S_ISREG(entry_stat.st_mode):
            raise _integrity("TShark Tool Pack must contain only regular files.")
        relative = entry.name
        folded_path = relative.casefold()
        if folded_path in folded:
            raise _integrity("TShark Tool Pack files collide case-insensitively.")
        folded.add(folded_path)
        actual[relative] = entry
    return actual


def _canonical_runtime_child(
    runtime: RuntimePaths,
    relative: Path,
    *,
    missing_code: str,
    expect_file: bool,
) -> Path:
    requested = Path(os.path.abspath(runtime.traceusb_home / relative))
    try:
        requested.relative_to(runtime.traceusb_home)
    except ValueError as exc:
        raise _integrity("TShark Tool Pack path escapes TRACEUSB_HOME.") from exc
    if not requested.exists():
        raise TsharkToolPackUnavailable(
            missing_code,
            "TShark Tool Pack is not available.",
        )
    try:
        resolved = requested.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise _integrity("TShark Tool Pack path cannot be resolved safely.") from exc
    if resolved != requested:
        raise _integrity("TShark Tool Pack path must not use an alias.")
    _assert_no_reparse_ancestors(runtime.traceusb_home, requested)
    if expect_file and not resolved.is_file():
        raise _integrity("TShark Tool Pack lock must be a regular file.")
    if not expect_file and not resolved.is_dir():
        raise _integrity("TShark Tool Pack root must be a directory.")
    return resolved


def _assert_no_reparse_ancestors(root: Path, candidate: Path) -> None:
    root_abs = Path(os.path.abspath(root))
    candidate_abs = Path(os.path.abspath(candidate))
    try:
        relative = candidate_abs.relative_to(root_abs)
    except ValueError as exc:
        raise _integrity("TShark Tool Pack path escapes TRACEUSB_HOME.") from exc
    current = root_abs
    if current.exists():
        _lstat_no_reparse(current)
    for part in relative.parts:
        current = current / part
        if current.exists():
            _lstat_no_reparse(current)


def _canonical_regular_file(path: Path) -> os.stat_result:
    requested = Path(os.path.abspath(path))
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise _integrity("TShark Tool Pack file cannot be resolved safely.") from exc
    if resolved != requested:
        raise _integrity("TShark Tool Pack file must not use an alias.")
    file_stat = _lstat_no_reparse(resolved)
    if not stat.S_ISREG(file_stat.st_mode):
        raise _integrity("TShark Tool Pack entry must be a regular file.")
    return file_stat


def _lstat_no_reparse(path: Path) -> os.stat_result:
    try:
        value = path.lstat()
    except OSError as exc:
        raise _integrity("TShark Tool Pack path metadata is unavailable.") from exc
    if path.is_symlink() or getattr(value, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE:
        raise _integrity("TShark Tool Pack paths must not use reparse points.")
    return value


def _read_bounded_file(path: Path, *, max_bytes: int) -> bytes:
    file_stat = _canonical_regular_file(path)
    if file_stat.st_size > max_bytes:
        raise _integrity("TShark Tool Pack lock exceeds the size limit.")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise _integrity("TShark Tool Pack lock is unreadable.") from exc


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise _integrity("TShark Tool Pack file cannot be hashed.") from exc
    return digest.hexdigest()


def _require_sha256(value: Any) -> str:
    if not isinstance(value, str) or _SHA256_PATTERN.fullmatch(value) is None:
        raise _integrity("TShark Tool Pack hash is invalid.")
    return value


def _bounded_unique_sorted_strings(value: Any, *, expected_count: int) -> bool:
    return (
        type(value) is list
        and len(value) == expected_count
        and all(
            isinstance(item, str)
            and item
            and len(item) <= 256
            and item == item.lower()
            for item in value
        )
        and value == sorted(value, key=str.casefold)
        and len(value) == len(set(value))
    )


def _integrity(message: str) -> TsharkToolPackIntegrityError:
    return TsharkToolPackIntegrityError("tool_pack_integrity_failed", message)


__all__ = [
    "TSHARK_EXECUTABLE_NAME",
    "TSHARK_TOOLPACK_DIRECTORY",
    "TSHARK_TOOLPACK_LOCK_REL_PATH",
    "TSHARK_TOOLPACK_REL_PATH",
    "TSHARK_TOOLPACK_VERSION",
    "TSHARK_PROTOCOL_FIELDS",
    "TsharkToolPack",
    "TsharkToolPackError",
    "TsharkToolPackIntegrityError",
    "TsharkToolPackPlatformUnsupported",
    "TsharkToolPackReadiness",
    "TsharkToolPackUnavailable",
    "inspect_tshark_toolpack",
    "resolve_tshark_toolpack",
]
