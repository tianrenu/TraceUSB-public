from __future__ import annotations

from collections import defaultdict
from contextlib import suppress
from hashlib import sha256
import os
from pathlib import Path, PureWindowsPath
import stat
import struct
from typing import Any, BinaryIO
import unicodedata
import zipfile

from app.core.paths import RuntimePaths
from app.services.evidence_gate import open_verified_binary_evidence


ARCHIVE_FILE_SOURCE_TYPE = "archive_file"
SAFE_ARCHIVE_SCHEMA_VERSION = "traceusb.safe_archive_inventory.v2"
SAFE_ARCHIVE_TOOL_NAME = "safe_archive_inventory"

MAX_ARCHIVE_FILE_BYTES = 1024 * 1024 * 1024
MAX_CENTRAL_DIRECTORY_BYTES = 16 * 1024 * 1024
MAX_ARCHIVE_MEMBER_COUNT = 10_000
MAX_ARCHIVE_MEMBER_NAME_BYTES = 4_096
MAX_ARCHIVE_TOTAL_NAME_BYTES = 2 * 1024 * 1024
MAX_LOCAL_MEMBER_NAME_BYTES = 4_096
MAX_LOCAL_TOTAL_NAME_BYTES = 2 * 1024 * 1024
MAX_MODEL_MEMBERS = 100
MAX_MODEL_COLLISION_GROUPS = 50
MAX_MODEL_COLLISION_MEMBER_INDICES = 32
MAX_DECLARED_MEMBER_BYTES = 2 * 1024 * 1024 * 1024
MAX_DECLARED_TOTAL_BYTES = 8 * 1024 * 1024 * 1024
MAX_DECLARED_COMPRESSION_RATIO = 200.0
HASH_CHUNK_BYTES = 1024 * 1024

_EOCD_SIGNATURE = b"PK\x05\x06"
_ZIP64_EOCD_SIGNATURE = b"PK\x06\x06"
_ZIP64_LOCATOR_SIGNATURE = b"PK\x06\x07"
_EOCD = struct.Struct("<4sHHHHIIH")
_ZIP64_LOCATOR = struct.Struct("<4sIQI")
_ZIP64_EOCD = struct.Struct("<4sQHHIIQQQQ")
_LOCAL_FILE_HEADER = struct.Struct("<4sHHHHHIIIHH")
_LOCAL_FILE_HEADER_SIGNATURE = b"PK\x03\x04"
_MAX_EOCD_SEARCH_BYTES = (1 << 16) + _EOCD.size
MAX_LOCAL_HEADER_READ_BYTES = (
    _LOCAL_FILE_HEADER.size * MAX_ARCHIVE_MEMBER_COUNT
    + MAX_LOCAL_TOTAL_NAME_BYTES
)

_COMPRESSION_METHODS = {
    zipfile.ZIP_STORED: "stored",
    zipfile.ZIP_DEFLATED: "deflate",
    zipfile.ZIP_BZIP2: "bzip2",
    zipfile.ZIP_LZMA: "lzma",
}
_NESTED_ARCHIVE_SUFFIXES = (
    ".zip",
    ".zipx",
    ".7z",
    ".rar",
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.bz2",
    ".tbz2",
    ".tar.xz",
    ".txz",
    ".gz",
    ".bz2",
    ".xz",
    ".cab",
    ".iso",
    ".vhd",
    ".vhdx",
)


class SafeArchiveInventoryError(ValueError):
    """Controlled deterministic archive inventory failure."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def preview_archive_file(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    size = source.stat().st_size
    recognized = False
    if 0 < size <= MAX_ARCHIVE_FILE_BYTES:
        with suppress(OSError, SafeArchiveInventoryError):
            with source.open("rb") as stream:
                _read_directory_record(stream, size)
                recognized = True
    return {
        "format": "zip" if recognized else "binary",
        "binary": True,
        "size": size,
        "zip_central_directory_recognized": recognized,
        "members_inventory_performed": False,
        "members_extracted": False,
        "malware_confirmed": False,
        "message": (
            "Archive Evidence preserved without extraction. Use "
            "safe_archive_inventory for bounded ZIP structure metadata."
        ),
    }


def analyze_safe_archive_inventory_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_id: str,
) -> dict[str, Any]:
    try:
        with open_verified_binary_evidence(
            runtime,
            case_id,
            evidence_id,
        ) as (evidence, stream):
            if evidence.source_type != ARCHIVE_FILE_SOURCE_TYPE:
                raise SafeArchiveInventoryError(
                    "archive_source_type_invalid",
                    "Requested Evidence is not archive_file.",
                )
            result = inventory_zip_stream(
                stream,
                evidence_id=evidence_id,
                archive_size=int(evidence.size),
                verified_sha256=str(evidence.sha256).lower(),
            )
            if os.fstat(stream.fileno()).st_size != evidence.size:
                raise SafeArchiveInventoryError(
                    "archive_evidence_integrity_invalid",
                    "Archive Evidence size changed during inventory.",
                )
            if _sha256_stream(stream) != str(evidence.sha256).lower():
                raise SafeArchiveInventoryError(
                    "archive_evidence_integrity_invalid",
                    "Archive Evidence SHA256 changed during inventory.",
                )
            return result
    except SafeArchiveInventoryError:
        raise
    except (OSError, ValueError) as exc:
        raise SafeArchiveInventoryError(
            "archive_evidence_integrity_invalid",
            "Archive Evidence failed the current-Case integrity gate.",
        ) from exc


def inventory_zip_stream(
    stream: BinaryIO,
    *,
    evidence_id: str,
    archive_size: int,
    verified_sha256: str,
) -> dict[str, Any]:
    if (
        not evidence_id
        or evidence_id != evidence_id.strip()
        or len(evidence_id) > 256
    ):
        raise SafeArchiveInventoryError(
            "archive_evidence_id_invalid",
            "Archive Evidence ID is invalid.",
        )
    if archive_size <= 0:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "Archive Evidence is empty.",
        )
    if archive_size > MAX_ARCHIVE_FILE_BYTES:
        raise SafeArchiveInventoryError(
            "archive_file_size_limit",
            "Archive Evidence exceeds the inventory file-size limit.",
        )
    if not _is_sha256(verified_sha256):
        raise SafeArchiveInventoryError(
            "archive_evidence_integrity_invalid",
            "Archive Evidence SHA256 is invalid.",
        )

    record = _read_directory_record(stream, archive_size)
    if record["central_directory_bytes"] > MAX_CENTRAL_DIRECTORY_BYTES:
        raise SafeArchiveInventoryError(
            "archive_central_directory_limit",
            "ZIP central directory exceeds the supported byte limit.",
        )
    if record["member_count"] > MAX_ARCHIVE_MEMBER_COUNT:
        raise SafeArchiveInventoryError(
            "archive_member_count_limit",
            "ZIP member count exceeds the supported limit.",
        )

    try:
        stream.seek(0)
        with zipfile.ZipFile(stream, "r") as archive:
            infos = archive.infolist()
    except UnicodeError as exc:
        raise SafeArchiveInventoryError(
            "archive_filename_encoding_invalid",
            "ZIP member names could not be decoded safely.",
        ) from exc
    except NotImplementedError as exc:
        raise SafeArchiveInventoryError(
            "archive_version_unsupported",
            "ZIP requires an unsupported extraction version.",
        ) from exc
    except (OSError, ValueError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP central directory is malformed or truncated.",
        ) from exc

    if len(infos) != record["member_count"]:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP member count does not match end-of-directory metadata.",
        )

    members: list[dict[str, Any]] = []
    collision_names: list[tuple[str, str, str]] = []
    total_name_bytes = 0
    total_compressed = 0
    total_uncompressed = 0
    file_count = 0
    directory_count = 0
    link_count = 0
    encrypted_count = 0
    nested_count = 0
    unsafe_path_count = 0
    unsupported_method_count = 0
    max_ratio: float | None = None
    unbounded_ratio_observed = False
    extraction_reasons: set[str] = set()

    for index, info in enumerate(infos, start=1):
        original_name = str(getattr(info, "orig_filename", info.filename))
        encoded_name = _encode_member_name(original_name, info.flag_bits)
        if len(encoded_name) > MAX_ARCHIVE_MEMBER_NAME_BYTES:
            raise SafeArchiveInventoryError(
                "archive_member_name_limit",
                "ZIP member name exceeds the supported byte limit.",
            )
        total_name_bytes += len(encoded_name)
        if total_name_bytes > MAX_ARCHIVE_TOTAL_NAME_BYTES:
            raise SafeArchiveInventoryError(
                "archive_total_name_limit",
                "ZIP member names exceed the supported total byte limit.",
            )

        normalized_path, path_issues, slash_name = _analyze_member_path(
            original_name
        )
        is_link = _zip_info_is_link(info)
        is_directory = info.is_dir()
        entry_kind = "link" if is_link else "directory" if is_directory else "file"
        if is_link:
            link_count += 1
            extraction_reasons.add("link_member")
        elif is_directory:
            directory_count += 1
        else:
            file_count += 1
        if path_issues:
            unsafe_path_count += 1
            extraction_reasons.add("unsafe_member_path")

        encrypted = bool(info.flag_bits & 0x1 or info.flag_bits & 0x40)
        if encrypted:
            encrypted_count += 1
            extraction_reasons.add("encrypted_member")
        method_name = _COMPRESSION_METHODS.get(info.compress_type)
        method_supported = method_name is not None
        if not method_supported:
            unsupported_method_count += 1
            extraction_reasons.add("unsupported_compression")

        nested_candidate = (
            entry_kind == "file"
            and _is_nested_archive_candidate(normalized_path)
        )
        if nested_candidate:
            nested_count += 1

        total_compressed += max(0, int(info.compress_size))
        total_uncompressed += max(0, int(info.file_size))
        ratio, ratio_unbounded = _declared_compression_ratio(info)
        if ratio_unbounded:
            unbounded_ratio_observed = True
            extraction_reasons.add("compression_ratio_limit")
        elif ratio is not None:
            max_ratio = ratio if max_ratio is None else max(max_ratio, ratio)
            if ratio > MAX_DECLARED_COMPRESSION_RATIO:
                extraction_reasons.add("compression_ratio_limit")
        if info.file_size > MAX_DECLARED_MEMBER_BYTES:
            extraction_reasons.add("member_declared_size_limit")

        members.append(
            {
                "index": index,
                "normalized_path": normalized_path,
                "entry_kind": entry_kind,
                "compressed_size": max(0, int(info.compress_size)),
                "uncompressed_size": max(0, int(info.file_size)),
                "compression_ratio": ratio,
                "compression_ratio_unbounded": ratio_unbounded,
                "compression_method": {
                    "code": int(info.compress_type),
                    "name": method_name or "unsupported",
                    "supported_by_v1": method_supported,
                },
                "crc32": f"{int(info.CRC) & 0xFFFFFFFF:08x}",
                "encrypted": encrypted,
                "nested_archive_candidate": nested_candidate,
                "path_issues": path_issues,
                "exact_duplicate": False,
                "casefold_collision": False,
                "unicode_nfc_collision": False,
            }
        )
        collision_names.append(
            (
                slash_name,
                unicodedata.normalize("NFC", slash_name),
                unicodedata.normalize("NFC", slash_name).casefold(),
            )
        )

    if total_uncompressed > MAX_DECLARED_TOTAL_BYTES:
        extraction_reasons.add("total_declared_size_limit")

    collision_groups, collision_counts = _apply_collision_flags(
        members,
        collision_names,
    )
    if any(collision_counts.values()):
        extraction_reasons.add("member_path_collision")

    local_headers = _inspect_local_headers(
        stream,
        infos=infos,
        members=members,
        directory_record=record,
        archive_size=archive_size,
    )
    if local_headers["inconsistent_member_count"]:
        extraction_reasons.add("local_header_inconsistency")

    returned_members = members[:MAX_MODEL_MEMBERS]
    returned_collision_groups = collision_groups[:MAX_MODEL_COLLISION_GROUPS]
    declared_threshold_exceeded = any(
        code
        in {
            "member_declared_size_limit",
            "total_declared_size_limit",
            "compression_ratio_limit",
        }
        for code in extraction_reasons
    )
    limitations = {
        "archive_structure_metadata_only",
        "member_content_not_read",
        "member_crc_not_verified",
        "archive_signature_not_verified",
        "nested_candidates_extension_only",
    }
    limitations.update(local_headers["limitations"])
    if len(members) > len(returned_members):
        limitations.add("member_projection_truncated")
    if len(collision_groups) > len(returned_collision_groups):
        limitations.add("collision_projection_truncated")
    if encrypted_count:
        limitations.add("encrypted_member_content_unavailable")
    if unsupported_method_count:
        limitations.add("unsupported_compression_metadata_only")

    return {
        "schema_version": SAFE_ARCHIVE_SCHEMA_VERSION,
        "content_type": "safe_archive_inventory",
        "consumed_evidence_ids": [evidence_id],
        "archive": {
            "format": "zip",
            "zip64": record["zip64"],
            "prefix_bytes": record["prefix_bytes"],
            "archive_size": archive_size,
            "verified_sha256": verified_sha256.lower(),
            "central_directory_bytes": record["central_directory_bytes"],
            "archive_comment_present": record["comment_bytes"] > 0,
            "archive_comment_bytes": record["comment_bytes"],
            "member_count": len(members),
            "file_count": file_count,
            "directory_count": directory_count,
            "link_member_count": link_count,
            "encrypted_member_count": encrypted_count,
            "nested_archive_candidate_count": nested_count,
            "unsafe_path_member_count": unsafe_path_count,
            "unsupported_compression_member_count": unsupported_method_count,
            "collision_group_counts": collision_counts,
            "total_compressed_bytes": total_compressed,
            "total_uncompressed_bytes": total_uncompressed,
            "max_compression_ratio": max_ratio,
            "unbounded_compression_ratio_observed": unbounded_ratio_observed,
            "local_header_consistent_member_count": local_headers[
                "consistent_member_count"
            ],
            "local_header_inconsistent_member_count": local_headers[
                "inconsistent_member_count"
            ],
            "member_extent_overlap_count": local_headers[
                "member_extent_overlap_count"
            ],
            "data_descriptor_member_count": local_headers[
                "data_descriptor_member_count"
            ],
        },
        "members": returned_members,
        "collision_groups": returned_collision_groups,
        "coverage": {
            "evidence_id": evidence_id,
            "central_directory_complete": True,
            "members_total": len(members),
            "members_returned": len(returned_members),
            "members_truncated": len(members) > len(returned_members),
            "collision_groups_total": len(collision_groups),
            "collision_groups_returned": len(returned_collision_groups),
            "collision_groups_truncated": (
                len(collision_groups) > len(returned_collision_groups)
            ),
            "encoded_member_name_bytes": total_name_bytes,
            "hard_limits": {
                "archive_file_bytes": MAX_ARCHIVE_FILE_BYTES,
                "central_directory_bytes": MAX_CENTRAL_DIRECTORY_BYTES,
                "member_count": MAX_ARCHIVE_MEMBER_COUNT,
                "member_name_bytes": MAX_ARCHIVE_MEMBER_NAME_BYTES,
                "total_member_name_bytes": MAX_ARCHIVE_TOTAL_NAME_BYTES,
                "model_visible_members": MAX_MODEL_MEMBERS,
                "model_visible_collision_groups": MAX_MODEL_COLLISION_GROUPS,
                "local_member_name_bytes": MAX_LOCAL_MEMBER_NAME_BYTES,
                "local_total_member_name_bytes": MAX_LOCAL_TOTAL_NAME_BYTES,
                "local_header_read_bytes": MAX_LOCAL_HEADER_READ_BYTES,
            },
            "declared_expansion_thresholds": {
                "member_uncompressed_bytes": MAX_DECLARED_MEMBER_BYTES,
                "total_uncompressed_bytes": MAX_DECLARED_TOTAL_BYTES,
                "compression_ratio": MAX_DECLARED_COMPRESSION_RATIO,
            },
            "declared_expansion_threshold_exceeded": (
                declared_threshold_exceeded
            ),
            "local_headers_scanned": local_headers["scanned_count"],
            "local_headers_complete": local_headers["complete"],
            "local_headers_consistent": local_headers["consistent"],
            "local_header_name_bytes_read": local_headers["name_bytes_read"],
            "local_header_bytes_read": local_headers["bytes_read"],
            "local_extra_bytes_skipped": local_headers["extra_bytes_skipped"],
            "local_header_read_limit_bytes": MAX_LOCAL_HEADER_READ_BYTES,
            "member_content_read": False,
            "local_headers_validated": True,
            "crc_verified": False,
            "password_attempted": False,
            "nested_members_opened": False,
            "zero_members_is_not_safety_verdict": True,
            "nested_candidates_are_extension_only": True,
        },
        "extraction_policy": {
            "blocked": bool(extraction_reasons),
            "reason_codes": sorted(extraction_reasons),
            "automatic_extraction_allowed": False,
            "safe_to_extract_confirmed": False,
            "tool_performed_extraction": False,
        },
        "limitations": sorted(limitations),
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "member_content_read": False,
        "members_extracted": False,
        "external_lookup_performed": False,
    }


def _read_directory_record(stream: BinaryIO, archive_size: int) -> dict[str, Any]:
    if archive_size < _EOCD.size:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP end-of-central-directory record is missing.",
        )
    try:
        tail_size = min(archive_size, _MAX_EOCD_SEARCH_BYTES)
        stream.seek(archive_size - tail_size)
        tail = stream.read(tail_size)
    except (OSError, ValueError) as exc:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP end-of-central-directory record could not be read.",
        ) from exc
    relative_offset = tail.rfind(_EOCD_SIGNATURE)
    if relative_offset < 0 or len(tail) - relative_offset < _EOCD.size:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP end-of-central-directory record is missing or truncated.",
        )
    values = _EOCD.unpack_from(tail, relative_offset)
    (
        _signature,
        disk_number,
        directory_disk,
        entries_on_disk,
        entries_total,
        directory_size,
        directory_offset,
        comment_size,
    ) = values
    expected_end = relative_offset + _EOCD.size + comment_size
    if expected_end != len(tail):
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP end-of-central-directory comment length is inconsistent.",
        )
    eocd_offset = archive_size - tail_size + relative_offset
    zip64 = any(
        value == sentinel
        for value, sentinel in (
            (entries_on_disk, 0xFFFF),
            (entries_total, 0xFFFF),
            (directory_size, 0xFFFFFFFF),
            (directory_offset, 0xFFFFFFFF),
        )
    ) or _zip64_locator_present(stream, eocd_offset)
    if zip64:
        (
            disk_number,
            directory_disk,
            entries_on_disk,
            entries_total,
            directory_size,
            directory_offset,
            central_directory_end,
            zip64_record_prefix_bytes,
        ) = _read_zip64_directory_record(stream, eocd_offset)
    else:
        central_directory_end = eocd_offset
        zip64_record_prefix_bytes = None
    if (
        disk_number != 0
        or directory_disk != 0
        or entries_on_disk != entries_total
    ):
        raise SafeArchiveInventoryError(
            "archive_multidisk_unsupported",
            "Multi-disk ZIP archives are not supported.",
        )
    if (
        directory_size < 0
        or directory_offset < 0
        or central_directory_end < directory_size
    ):
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP central-directory metadata is invalid.",
        )
    actual_directory_offset = int(central_directory_end - directory_size)
    if directory_offset > actual_directory_offset:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP central-directory offset is inconsistent with its layout.",
        )
    prefix_bytes = int(actual_directory_offset - directory_offset)
    if (
        zip64_record_prefix_bytes is not None
        and zip64_record_prefix_bytes != prefix_bytes
    ):
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP64 locator and central-directory prefix are inconsistent.",
        )
    return {
        "zip64": zip64,
        "member_count": int(entries_total),
        "central_directory_bytes": int(directory_size),
        "central_directory_offset": actual_directory_offset,
        "stored_central_directory_offset": int(directory_offset),
        "prefix_bytes": prefix_bytes,
        "comment_bytes": int(comment_size),
    }


def _zip64_locator_present(stream: BinaryIO, eocd_offset: int) -> bool:
    locator_offset = eocd_offset - _ZIP64_LOCATOR.size
    if locator_offset < 0:
        return False
    try:
        stream.seek(locator_offset)
        return stream.read(4) == _ZIP64_LOCATOR_SIGNATURE
    except (OSError, ValueError) as exc:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP64 locator could not be inspected.",
        ) from exc


def _read_zip64_directory_record(
    stream: BinaryIO,
    eocd_offset: int,
) -> tuple[int, int, int, int, int, int, int, int]:
    locator_offset = eocd_offset - _ZIP64_LOCATOR.size
    if locator_offset < 0:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP64 locator is missing.",
        )
    try:
        stream.seek(locator_offset)
        locator_bytes = stream.read(_ZIP64_LOCATOR.size)
        if len(locator_bytes) != _ZIP64_LOCATOR.size:
            raise SafeArchiveInventoryError(
                "archive_invalid_zip",
                "ZIP64 locator is truncated.",
            )
        signature, locator_disk, record_offset, total_disks = (
            _ZIP64_LOCATOR.unpack(locator_bytes)
        )
        if signature != _ZIP64_LOCATOR_SIGNATURE:
            raise SafeArchiveInventoryError(
                "archive_invalid_zip",
                "ZIP64 locator is missing.",
            )
        if locator_disk != 0 or total_disks != 1:
            raise SafeArchiveInventoryError(
                "archive_multidisk_unsupported",
                "Multi-disk ZIP64 archives are not supported.",
            )
        candidate_offsets = [int(record_offset)]
        adjacent_offset = locator_offset - _ZIP64_EOCD.size
        if adjacent_offset >= 0 and adjacent_offset not in candidate_offsets:
            candidate_offsets.append(adjacent_offset)
        actual_record_offset: int | None = None
        values: tuple[Any, ...] | None = None
        for candidate_offset in candidate_offsets:
            stream.seek(candidate_offset)
            candidate_bytes = stream.read(_ZIP64_EOCD.size)
            if len(candidate_bytes) != _ZIP64_EOCD.size:
                continue
            candidate_values = _ZIP64_EOCD.unpack(candidate_bytes)
            candidate_signature = candidate_values[0]
            candidate_record_size = int(candidate_values[1])
            if (
                candidate_signature == _ZIP64_EOCD_SIGNATURE
                and candidate_record_size >= 44
                and candidate_offset + 12 + candidate_record_size
                == locator_offset
            ):
                actual_record_offset = candidate_offset
                values = candidate_values
                break
    except SafeArchiveInventoryError:
        raise
    except (OSError, ValueError) as exc:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP64 directory record could not be read.",
        ) from exc
    if actual_record_offset is None or values is None:
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP64 directory record is missing, truncated, or inconsistent.",
        )
    (
        signature,
        record_size,
        _created_version,
        _required_version,
        disk_number,
        directory_disk,
        entries_on_disk,
        entries_total,
        directory_size,
        directory_offset,
    ) = values
    assert signature == _ZIP64_EOCD_SIGNATURE and record_size >= 44
    return (
        int(disk_number),
        int(directory_disk),
        int(entries_on_disk),
        int(entries_total),
        int(directory_size),
        int(directory_offset),
        actual_record_offset,
        actual_record_offset - int(record_offset),
    )


def _inspect_local_headers(
    stream: BinaryIO,
    *,
    infos: list[zipfile.ZipInfo],
    members: list[dict[str, Any]],
    directory_record: dict[str, Any],
    archive_size: int,
) -> dict[str, Any]:
    if len(infos) != len(members):
        raise SafeArchiveInventoryError(
            "archive_invalid_zip",
            "ZIP member projection is inconsistent.",
        )

    central_offset = int(directory_record["central_directory_offset"])
    prefix_bytes = int(directory_record["prefix_bytes"])
    issue_sets: list[set[str]] = [set() for _ in infos]
    projections: list[dict[str, Any]] = []
    offsets: dict[int, list[int]] = defaultdict(list)
    extents: list[tuple[int, int, int]] = []
    bytes_read = 0
    name_bytes_read = 0
    declared_name_bytes = 0
    extra_bytes_skipped = 0
    data_descriptor_count = 0
    limitations: set[str] = set()

    for member_index, info in enumerate(infos):
        issues = issue_sets[member_index]
        header_offset = int(info.header_offset)
        uses_data_descriptor = bool(int(info.flag_bits) & 0x8)
        if uses_data_descriptor:
            data_descriptor_count += 1
            limitations.add("data_descriptors_not_validated")
        projection: dict[str, Any] = {
            "status": "inconsistent",
            "issues": [],
            "uses_data_descriptor": uses_data_descriptor,
            "header_offset": header_offset if header_offset >= 0 else None,
            "data_offset": None,
            "compressed_data_end_offset": None,
        }
        projections.append(projection)

        if (
            header_offset < prefix_bytes
            or header_offset < 0
            or header_offset + _LOCAL_FILE_HEADER.size > central_offset
            or header_offset + _LOCAL_FILE_HEADER.size > archive_size
        ):
            issues.add("local_header_offset_invalid")
            continue
        offsets[header_offset].append(member_index)

        try:
            stream.seek(header_offset)
            fixed_header = stream.read(_LOCAL_FILE_HEADER.size)
        except (OSError, ValueError) as exc:
            raise SafeArchiveInventoryError(
                "archive_local_header_read_failed",
                "ZIP local header could not be read safely.",
            ) from exc
        bytes_read += len(fixed_header)
        if len(fixed_header) != _LOCAL_FILE_HEADER.size:
            issues.add("local_header_truncated")
            continue

        (
            signature,
            _required_version,
            local_flag_bits,
            local_compression_method,
            _modified_time,
            _modified_date,
            local_crc32,
            local_compressed_size,
            local_uncompressed_size,
            local_name_bytes,
            local_extra_bytes,
        ) = _LOCAL_FILE_HEADER.unpack(fixed_header)
        if signature != _LOCAL_FILE_HEADER_SIGNATURE:
            issues.add("local_header_signature_invalid")
            continue
        if local_name_bytes > MAX_LOCAL_MEMBER_NAME_BYTES:
            raise SafeArchiveInventoryError(
                "archive_local_member_name_limit",
                "ZIP local member name exceeds the supported byte limit.",
            )
        declared_name_bytes += int(local_name_bytes)
        if declared_name_bytes > MAX_LOCAL_TOTAL_NAME_BYTES:
            raise SafeArchiveInventoryError(
                "archive_local_total_name_limit",
                "ZIP local member names exceed the supported total byte limit.",
            )
        declared_header_end = (
            header_offset
            + _LOCAL_FILE_HEADER.size
            + int(local_name_bytes)
            + int(local_extra_bytes)
        )
        if declared_header_end > central_offset or declared_header_end > archive_size:
            issues.add("local_header_truncated")
            continue

        try:
            stream.seek(header_offset + _LOCAL_FILE_HEADER.size)
            local_name = stream.read(int(local_name_bytes))
        except (OSError, ValueError) as exc:
            raise SafeArchiveInventoryError(
                "archive_local_header_read_failed",
                "ZIP local member name could not be read safely.",
            ) from exc
        bytes_read += len(local_name)
        name_bytes_read += len(local_name)
        if len(local_name) != int(local_name_bytes):
            issues.add("local_header_truncated")
            continue
        if bytes_read > MAX_LOCAL_HEADER_READ_BYTES:
            raise SafeArchiveInventoryError(
                "archive_local_header_read_limit",
                "ZIP local header scan exceeded its byte limit.",
            )

        expected_name = _encode_member_name(
            str(getattr(info, "orig_filename", info.filename)),
            int(info.flag_bits),
        )
        if int(local_flag_bits) != int(info.flag_bits):
            issues.add("local_flag_bits_mismatch")
        if int(local_compression_method) != int(info.compress_type):
            issues.add("local_compression_method_mismatch")
        if local_name != expected_name:
            issues.add("local_filename_mismatch")

        if int(local_extra_bytes) > 0:
            extra_bytes_skipped += int(local_extra_bytes)
            limitations.add("local_extra_fields_not_parsed")

        if not uses_data_descriptor:
            if int(local_crc32) != (int(info.CRC) & 0xFFFFFFFF):
                issues.add("local_crc32_mismatch")
            if int(local_compressed_size) == 0xFFFFFFFF:
                limitations.add("local_zip64_size_fields_not_parsed")
            elif int(local_compressed_size) != int(info.compress_size):
                issues.add("local_compressed_size_mismatch")
            if int(local_uncompressed_size) == 0xFFFFFFFF:
                limitations.add("local_zip64_size_fields_not_parsed")
            elif int(local_uncompressed_size) != int(info.file_size):
                issues.add("local_uncompressed_size_mismatch")

        data_offset = declared_header_end
        data_end = data_offset + max(0, int(info.compress_size))
        projection["data_offset"] = data_offset
        projection["compressed_data_end_offset"] = data_end
        if (
            data_offset < header_offset + _LOCAL_FILE_HEADER.size
            or data_end < data_offset
            or data_end > central_offset
            or data_end > archive_size
        ):
            issues.add("compressed_data_range_invalid")
        else:
            extents.append((header_offset, data_end, member_index))

    for member_indices in offsets.values():
        if len(member_indices) > 1:
            for member_index in member_indices:
                issue_sets[member_index].add("duplicate_local_header_offset")

    active_end = -1
    active_member_index: int | None = None
    for extent_start, extent_end, member_index in sorted(extents):
        if active_member_index is not None and extent_start < active_end:
            issue_sets[active_member_index].add("member_extent_overlap")
            issue_sets[member_index].add("member_extent_overlap")
        if extent_end > active_end:
            active_end = extent_end
            active_member_index = member_index

    for member_index, (projection, issues) in enumerate(
        zip(projections, issue_sets, strict=True)
    ):
        projection["issues"] = sorted(issues)
        projection["status"] = "inconsistent" if issues else "consistent"
        members[member_index]["local_header"] = projection

    inconsistent_count = sum(bool(issues) for issues in issue_sets)
    overlap_count = sum(
        "member_extent_overlap" in issues for issues in issue_sets
    )
    return {
        "scanned_count": len(infos),
        "complete": True,
        "consistent": inconsistent_count == 0,
        "consistent_member_count": len(infos) - inconsistent_count,
        "inconsistent_member_count": inconsistent_count,
        "member_extent_overlap_count": overlap_count,
        "data_descriptor_member_count": data_descriptor_count,
        "name_bytes_read": name_bytes_read,
        "bytes_read": bytes_read,
        "extra_bytes_skipped": extra_bytes_skipped,
        "limitations": limitations,
    }


def _encode_member_name(value: str, flag_bits: int) -> bytes:
    try:
        return value.encode("utf-8" if flag_bits & 0x800 else "cp437")
    except UnicodeError as exc:
        raise SafeArchiveInventoryError(
            "archive_filename_encoding_invalid",
            "ZIP member name cannot be represented by its declared encoding.",
        ) from exc


def _analyze_member_path(value: str) -> tuple[str, list[str], str]:
    issues: set[str] = set()
    if "\x00" in value:
        issues.add("nul_character")
    if "\\" in value:
        issues.add("backslash_separator")
    slash_name = value.replace("\\", "/")
    if slash_name.startswith("//"):
        issues.add("unc_path")
    elif slash_name.startswith("/"):
        issues.add("absolute_path")
    if PureWindowsPath(slash_name).drive:
        issues.add("windows_drive_path")

    path_for_segments = slash_name[:-1] if slash_name.endswith("/") else slash_name
    segments = path_for_segments.split("/")
    if "" in segments:
        issues.add("empty_segment")
    if "." in segments:
        issues.add("dot_segment")
    if ".." in segments:
        issues.add("parent_segment")
    if any(
        character != "\x00" and (ord(character) < 32 or ord(character) == 127)
        for character in value
    ):
        issues.add("control_character")

    nfc_name = unicodedata.normalize("NFC", slash_name)
    display = "".join(
        f"\\u{ord(character):04x}"
        if ord(character) < 32 or ord(character) == 127
        else character
        for character in nfc_name
    )
    return display, sorted(issues), slash_name


def _apply_collision_flags(
    members: list[dict[str, Any]],
    collision_names: list[tuple[str, str, str]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    exact: dict[str, list[int]] = defaultdict(list)
    nfc: dict[str, list[int]] = defaultdict(list)
    casefold: dict[str, list[int]] = defaultdict(list)
    for index, (exact_name, nfc_name, casefold_name) in enumerate(
        collision_names,
        start=1,
    ):
        exact[exact_name].append(index)
        nfc[nfc_name].append(index)
        casefold[casefold_name].append(index)

    groups: list[tuple[str, list[int]]] = []
    for indices in exact.values():
        if len(indices) > 1:
            groups.append(("exact_duplicate", indices))
    for indices in nfc.values():
        if (
            len(indices) > 1
            and len({collision_names[index - 1][0] for index in indices}) > 1
        ):
            groups.append(("unicode_nfc", indices))
    for indices in casefold.values():
        if (
            len(indices) > 1
            and len({collision_names[index - 1][1] for index in indices}) > 1
        ):
            groups.append(("casefold", indices))
    groups.sort(key=lambda item: (item[0], item[1]))

    counts = {
        "exact_duplicate": 0,
        "casefold": 0,
        "unicode_nfc": 0,
    }
    projected: list[dict[str, Any]] = []
    for sequence, (kind, indices) in enumerate(groups, start=1):
        counts[kind] += 1
        flag = {
            "exact_duplicate": "exact_duplicate",
            "casefold": "casefold_collision",
            "unicode_nfc": "unicode_nfc_collision",
        }[kind]
        for member_index in indices:
            members[member_index - 1][flag] = True
        returned_indices = indices[:MAX_MODEL_COLLISION_MEMBER_INDICES]
        projected.append(
            {
                "group_id": f"COLLISION-{sequence:04d}",
                "kind": kind,
                "member_count": len(indices),
                "member_indices": returned_indices,
                "member_indices_truncated": len(indices) > len(returned_indices),
            }
        )
    return projected, counts


def _zip_info_is_link(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == stat.S_IFLNK


def _declared_compression_ratio(
    info: zipfile.ZipInfo,
) -> tuple[float | None, bool]:
    if info.file_size <= 0:
        return 0.0, False
    if info.compress_size <= 0:
        return None, True
    return round(info.file_size / info.compress_size, 3), False


def _is_nested_archive_candidate(value: str) -> bool:
    lowered = value.casefold()
    return any(lowered.endswith(suffix) for suffix in _NESTED_ARCHIVE_SUFFIXES)


def _sha256_stream(stream: BinaryIO) -> str:
    digest = sha256()
    stream.seek(0)
    for chunk in iter(lambda: stream.read(HASH_CHUNK_BYTES), b""):
        digest.update(chunk)
    stream.seek(0)
    return digest.hexdigest()


def _is_sha256(value: str) -> bool:
    if len(value) != 64:
        return False
    try:
        int(value, 16)
    except ValueError:
        return False
    return True


__all__ = [
    "ARCHIVE_FILE_SOURCE_TYPE",
    "SAFE_ARCHIVE_SCHEMA_VERSION",
    "SAFE_ARCHIVE_TOOL_NAME",
    "SafeArchiveInventoryError",
    "analyze_safe_archive_inventory_scoped",
    "inventory_zip_stream",
    "preview_archive_file",
]
