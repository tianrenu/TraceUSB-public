from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from hashlib import md5, sha1, sha256
from math import log2
from pathlib import Path
import struct
from typing import Any, BinaryIO

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.cases import safe_case_dir
from app.services.ioc import extract_iocs


FILE_SAMPLE_SOURCE_TYPE = "file_sample"
FILE_SAMPLE_ANALYSIS_SCHEMA = "traceusb.file_sample_analysis.v2"
MAX_FILE_SAMPLE_BYTES = 256 * 1024 * 1024
MAX_STRING_SCAN_BYTES = 16 * 1024 * 1024
MAX_PE_HEADER_BYTES = 1024 * 1024
MAX_PE_SECTIONS = 96
MAX_PE_IMPORT_LIBRARIES = 64
MAX_PE_IMPORT_SYMBOLS_PER_LIBRARY = 64
MAX_PE_IMPORT_SYMBOLS_TOTAL = 512
MAX_PE_EXPORT_NAMES_SCANNED = 512
MAX_PE_EXPORT_FUNCTIONS_SCANNED = 4096
MAX_PE_EXPORTS_RETURNED = 96
MAX_PE_DLL_NAME_BYTES = 260
MAX_PE_SYMBOL_NAME_BYTES = 512
MAX_PE_FORWARDER_NAME_BYTES = 512
MAX_STRING_MATCHES = 4096
MAX_STRING_LENGTH = 2048
MAX_IOCS_PER_TYPE = 32
HASH_CHUNK_BYTES = 1024 * 1024
HIGH_ENTROPY_THRESHOLD = 7.2

_PE_SIGNATURE = b"PE\x00\x00"
_IMAGE_SCN_MEM_EXECUTE = 0x20000000
_IMAGE_SCN_MEM_WRITE = 0x80000000

_MACHINE_NAMES = {
    0x014C: "x86",
    0x01C0: "arm",
    0x01C4: "armv7",
    0x8664: "x64",
    0xAA64: "arm64",
}
_SUBSYSTEM_NAMES = {
    0: "unknown",
    1: "native",
    2: "windows_gui",
    3: "windows_cui",
    5: "os2_cui",
    7: "posix_cui",
    9: "windows_ce_gui",
    10: "efi_application",
    11: "efi_boot_service_driver",
    12: "efi_runtime_driver",
    13: "efi_rom",
    14: "xbox",
    16: "windows_boot_application",
}


class FileSampleAnalysisError(ValueError):
    """Base class for deterministic file-sample analysis failures."""


class FileSampleAnalysisNotFound(FileNotFoundError):
    """Raised when the requested Case or Evidence cannot be read."""


def preview_file_sample(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    size = source.stat().st_size
    with source.open("rb") as stream:
        prefix = stream.read(min(MAX_PE_HEADER_BYTES, size))
    file_format = "pe" if _has_pe_signature(prefix) else "binary"
    return {
        "format": file_format,
        "binary": True,
        "size": size,
        "magic_hex": prefix[:16].hex(),
        "message": (
            "Static file-sample Evidence. The file was not executed; use "
            "file_sample_analyze for bounded offline metadata analysis."
        ),
        "sample_executed": False,
        "malware_confirmed": False,
    }


def analyze_file_sample_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_id: str,
) -> dict[str, Any]:
    path, recorded_size, recorded_sha256 = _load_file_sample_evidence(
        runtime,
        case_id,
        evidence_id,
    )
    if recorded_size <= 0:
        raise FileSampleAnalysisError("File sample is empty")
    if recorded_size > MAX_FILE_SAMPLE_BYTES:
        raise FileSampleAnalysisError("File sample exceeds the analysis size limit")
    try:
        current_size = path.stat().st_size
    except OSError as exc:
        raise FileSampleAnalysisNotFound(
            "File-sample bytes are unavailable"
        ) from exc
    if current_size != recorded_size:
        raise FileSampleAnalysisError("File sample size changed before analysis")

    hashes, byte_counts, scanned_data, bytes_hashed = _hash_and_scan(
        path,
        max_bytes=MAX_FILE_SAMPLE_BYTES,
    )
    if bytes_hashed != recorded_size:
        raise FileSampleAnalysisError("File sample size changed during analysis")
    if hashes["sha256"] != recorded_sha256.lower():
        raise FileSampleAnalysisError("File sample SHA256 changed during analysis")

    limitations: list[str] = []
    string_scan_complete = recorded_size <= MAX_STRING_SCAN_BYTES
    if not string_scan_complete:
        limitations.append("printable_string_scan_limited_to_first_16_mib")

    ioc_candidates = _extract_candidate_iocs(scanned_data)
    pe, pe_limitations = _parse_pe(scanned_data, recorded_size)
    limitations.extend(pe_limitations)
    limitations = sorted(set(limitations))

    whole_entropy = _entropy(byte_counts, recorded_size)
    heuristic_observations = _heuristic_observations(
        whole_entropy=whole_entropy,
        pe=pe,
        ioc_candidates=ioc_candidates,
    )
    file_format = "pe" if pe["recognized"] else "binary"
    return {
        "schema_version": FILE_SAMPLE_ANALYSIS_SCHEMA,
        "consumed_evidence_ids": [evidence_id],
        "file_format": file_format,
        "byte_size": recorded_size,
        "hashes": hashes,
        "whole_file_entropy": whole_entropy,
        "pe": pe,
        "ioc_candidates": ioc_candidates,
        "heuristic_observations": heuristic_observations,
        "coverage": {
            "evidence_id": evidence_id,
            "byte_size": recorded_size,
            "bytes_hashed": bytes_hashed,
            "hash_scan_complete": bytes_hashed == recorded_size,
            "printable_string_scan_limit_bytes": MAX_STRING_SCAN_BYTES,
            "printable_string_bytes_scanned": len(scanned_data),
            "printable_string_scan_complete": string_scan_complete,
            "pe_header_bytes_available": min(
                len(scanned_data),
                MAX_PE_HEADER_BYTES,
            ),
            "pe_linkage_scan_limit_bytes": MAX_STRING_SCAN_BYTES,
            "pe_linkage_bytes_available": len(scanned_data),
            "pe_imports_complete": bool(
                isinstance(pe.get("imports"), dict)
                and pe["imports"].get("parsed") is True
            ),
            "pe_exports_complete": bool(
                isinstance(pe.get("exports"), dict)
                and pe["exports"].get("parsed") is True
            ),
            "pe_parser_complete": pe.get("parsed") is True
            and not any(
                item.startswith("pe_") or item.startswith("section_")
                for item in limitations
            ),
            "candidate_iocs_are_not_reputation": True,
            "sample_executed": False,
            "external_lookup_performed": False,
            "limitations": limitations,
        },
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "sample_executed": False,
        "external_lookup_performed": False,
    }


def _load_file_sample_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
) -> tuple[Path, int, str]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir() or not db_path.is_file():
        raise FileSampleAnalysisNotFound("Case workspace is unavailable")
    with create_session(db_path) as session:
        record = session.exec(
            select(EvidenceRecord).where(
                EvidenceRecord.case_id == case_id,
                EvidenceRecord.evidence_id == evidence_id,
            )
        ).first()
    if record is None:
        raise FileSampleAnalysisNotFound("Requested file-sample Evidence is unavailable")
    if record.source_type != FILE_SAMPLE_SOURCE_TYPE:
        raise FileSampleAnalysisError("Requested Evidence is not file_sample")
    try:
        path = runtime.abs_from_rel(record.stored_rel_path)
    except ValueError as exc:
        raise FileSampleAnalysisNotFound("File-sample path is invalid") from exc
    if not path.is_file():
        raise FileSampleAnalysisNotFound("File-sample bytes are unavailable")
    return path, int(record.size), str(record.sha256).lower()


def _hash_and_scan(
    path: Path,
    *,
    max_bytes: int,
) -> tuple[dict[str, str], list[int], bytes, int]:
    sha256_digest = sha256()
    sha1_digest = sha1()
    try:
        md5_digest = md5(usedforsecurity=False)
    except TypeError:  # pragma: no cover - compatibility with older Python
        md5_digest = md5()
    byte_counter: Counter[int] = Counter()
    scanned = bytearray()
    bytes_hashed = 0
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(HASH_CHUNK_BYTES)
            if not chunk:
                break
            bytes_hashed += len(chunk)
            if bytes_hashed > max_bytes:
                raise FileSampleAnalysisError(
                    "File sample exceeded the analysis size limit while reading"
                )
            sha256_digest.update(chunk)
            sha1_digest.update(chunk)
            md5_digest.update(chunk)
            byte_counter.update(chunk)
            if len(scanned) < MAX_STRING_SCAN_BYTES:
                remaining = MAX_STRING_SCAN_BYTES - len(scanned)
                scanned.extend(chunk[:remaining])
    return (
        {
            "sha256": sha256_digest.hexdigest(),
            "sha1": sha1_digest.hexdigest(),
            "md5": md5_digest.hexdigest(),
            "compatibility_note": (
                "MD5 and SHA1 are compatibility identifiers, not security verdicts."
            ),
        },
        [byte_counter.get(value, 0) for value in range(256)],
        bytes(scanned),
        bytes_hashed,
    )


def _extract_candidate_iocs(data: bytes) -> dict[str, list[str]]:
    strings: list[str] = []
    for candidate in _iter_ascii_strings(data):
        strings.append(candidate)
        if len(strings) >= MAX_STRING_MATCHES:
            break
    if len(strings) < MAX_STRING_MATCHES:
        for candidate in _iter_utf16le_strings(data):
            strings.append(candidate)
            if len(strings) >= MAX_STRING_MATCHES:
                break
    extracted = extract_iocs("\n".join(strings))
    return {
        key: sorted(set(extracted[key]))[:MAX_IOCS_PER_TYPE]
        for key in ("ipv4", "domain", "url")
    }


def _iter_ascii_strings(data: bytes):
    start: int | None = None
    for index, value in enumerate(data):
        if 0x20 <= value <= 0x7E:
            if start is None:
                start = index
            continue
        if start is not None and index - start >= 4:
            yield data[start:index][:MAX_STRING_LENGTH].decode("ascii")
        start = None
    if start is not None and len(data) - start >= 4:
        yield data[start:][:MAX_STRING_LENGTH].decode("ascii")


def _iter_utf16le_strings(data: bytes):
    index = 0
    while index + 7 < len(data):
        start = index
        chars = bytearray()
        while (
            index + 1 < len(data)
            and 0x20 <= data[index] <= 0x7E
            and data[index + 1] == 0
            and len(chars) < MAX_STRING_LENGTH
        ):
            chars.append(data[index])
            index += 2
        if len(chars) >= 4:
            yield chars.decode("ascii")
        index = max(index, start + 1)


def _parse_pe(data: bytes, file_size: int) -> tuple[dict[str, Any], list[str]]:
    if not _has_pe_signature(data):
        return (
            {
                "recognized": data[:2] == b"MZ",
                "parsed": False,
                "format": None,
                "error_code": (
                    "mz_without_valid_pe_signature"
                    if data[:2] == b"MZ"
                    else None
                ),
                "sections": [],
                "imports": _empty_pe_imports(parser_available=False),
                "exports": _empty_pe_exports(parser_available=False),
            },
            (
                ["pe_signature_missing_or_out_of_bounds"]
                if data[:2] == b"MZ"
                else []
            ),
        )

    limitations: list[str] = []
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    coff_offset = pe_offset + 4
    try:
        (
            machine,
            declared_sections,
            timestamp,
            _symbol_table,
            _symbol_count,
            optional_size,
            characteristics,
        ) = struct.unpack_from("<HHIIIHH", data, coff_offset)
    except struct.error:
        return _pe_failure("pe_coff_header_truncated")

    optional_offset = coff_offset + 20
    if optional_size < 2 or optional_offset + optional_size > len(data):
        return _pe_failure("pe_optional_header_truncated")
    magic = struct.unpack_from("<H", data, optional_offset)[0]
    if magic == 0x10B:
        pe_format = "pe32"
        image_base_offset = 28
        image_base_size = 4
        directory_offset = 96
        directory_count_offset = 92
        thunk_size = 4
        ordinal_mask = 1 << 31
    elif magic == 0x20B:
        pe_format = "pe32_plus"
        image_base_offset = 24
        image_base_size = 8
        directory_offset = 112
        directory_count_offset = 108
        thunk_size = 8
        ordinal_mask = 1 << 63
    else:
        return _pe_failure("pe_optional_magic_unsupported")

    required_ranges = (
        (16, 4),
        (image_base_offset, image_base_size),
        (56, 4),
        (60, 4),
        (68, 2),
        (directory_count_offset, 4),
    )
    if any(offset + size > optional_size for offset, size in required_ranges):
        return _pe_failure("pe_optional_fields_truncated")
    entry_point_rva = struct.unpack_from("<I", data, optional_offset + 16)[0]
    if image_base_size == 8:
        image_base = struct.unpack_from(
            "<Q",
            data,
            optional_offset + image_base_offset,
        )[0]
    else:
        image_base = struct.unpack_from(
            "<I",
            data,
            optional_offset + image_base_offset,
        )[0]
    image_size = struct.unpack_from("<I", data, optional_offset + 56)[0]
    size_of_headers = struct.unpack_from("<I", data, optional_offset + 60)[0]
    subsystem = struct.unpack_from("<H", data, optional_offset + 68)[0]

    declared_directory_count = struct.unpack_from(
        "<I",
        data,
        optional_offset + directory_count_offset,
    )[0]
    directory_slots_available = max(0, (optional_size - directory_offset) // 8)
    directory_count = min(declared_directory_count, directory_slots_available)
    if declared_directory_count > directory_slots_available:
        limitations.append("pe_data_directory_table_truncated")

    def data_directory(index: int) -> tuple[int, int]:
        if index >= directory_count:
            return 0, 0
        return struct.unpack_from(
            "<II",
            data,
            optional_offset + directory_offset + (index * 8),
        )

    certificate = {
        "present": False,
        "size": 0,
        "range_valid": False,
        "validity_not_checked": True,
    }
    certificate_file_offset, certificate_size = data_directory(4)
    if bool(certificate_file_offset) != bool(certificate_size):
        limitations.append("pe_certificate_table_incomplete")
    if certificate_file_offset and certificate_size:
        certificate = {
            "present": True,
            "size": certificate_size,
            "range_valid": bool(
                certificate_file_offset < file_size
                and certificate_file_offset + certificate_size <= file_size
            ),
            "validity_not_checked": True,
        }
        if not certificate["range_valid"]:
            limitations.append("pe_certificate_table_out_of_bounds")

    section_count = min(declared_sections, MAX_PE_SECTIONS)
    if declared_sections > MAX_PE_SECTIONS:
        limitations.append("pe_section_count_limit_reached")
    section_table = optional_offset + optional_size
    sections: list[dict[str, Any]] = []
    max_raw_end = 0
    for index in range(section_count):
        offset = section_table + (index * 40)
        if offset + 40 > len(data):
            limitations.append("pe_section_table_truncated")
            break
        raw_name = data[offset : offset + 8].split(b"\x00", 1)[0]
        name = "".join(
            chr(value) if 0x20 <= value <= 0x7E else "?"
            for value in raw_name
        )[:8]
        (
            virtual_size,
            virtual_address,
            raw_size,
            raw_offset,
            _relocations,
            _line_numbers,
            _relocation_count,
            _line_count,
            section_characteristics,
        ) = struct.unpack_from("<IIIIIIHHI", data, offset + 8)
        virtual_span = max(virtual_size, raw_size)
        if virtual_span and virtual_address + virtual_span > 0x1_0000_0000:
            limitations.append("pe_section_virtual_range_invalid")
        raw_end = raw_offset + raw_size
        range_valid = raw_size == 0 or (
            raw_offset < file_size and raw_end <= file_size
        )
        if raw_size and not range_valid:
            limitations.append("pe_section_raw_range_out_of_bounds")
        available_end = min(raw_end, len(data), file_size)
        entropy_bytes = (
            data[raw_offset:available_end]
            if raw_size and raw_offset < available_end
            else b""
        )
        entropy_complete = bool(
            raw_size == 0
            or (
                range_valid
                and raw_offset < len(data)
                and raw_end <= len(data)
            )
        )
        if raw_size and not entropy_complete:
            limitations.append("section_entropy_scan_limited")
        entropy = _entropy_bytes(entropy_bytes)
        executable = bool(section_characteristics & _IMAGE_SCN_MEM_EXECUTE)
        writable = bool(section_characteristics & _IMAGE_SCN_MEM_WRITE)
        sections.append(
            {
                "index": index,
                "name": name,
                "virtual_address": virtual_address,
                "virtual_size": virtual_size,
                "raw_offset": raw_offset,
                "raw_size": raw_size,
                "raw_range_valid": range_valid,
                "characteristics": f"0x{section_characteristics:08x}",
                "executable": executable,
                "writable": writable,
                "entropy": entropy,
                "entropy_bytes_scanned": len(entropy_bytes),
                "entropy_complete": entropy_complete,
            }
        )
        if range_valid:
            max_raw_end = max(max_raw_end, raw_end)

    export_rva, export_size = data_directory(0)
    imports_rva, imports_size = data_directory(1)
    imports, import_limitations = _parse_pe_imports(
        data,
        file_size=file_size,
        directory_rva=imports_rva,
        directory_size=imports_size,
        sections=sections,
        size_of_headers=size_of_headers,
        thunk_size=thunk_size,
        ordinal_mask=ordinal_mask,
    )
    exports, export_limitations = _parse_pe_exports(
        data,
        file_size=file_size,
        directory_rva=export_rva,
        directory_size=export_size,
        sections=sections,
        size_of_headers=size_of_headers,
    )
    limitations.extend(import_limitations)
    limitations.extend(export_limitations)
    limitations = sorted(set(limitations))

    overlay_bytes = max(0, file_size - max_raw_end) if max_raw_end else 0
    timestamp_iso = _timestamp_iso(timestamp)
    return (
        {
            "recognized": True,
            "parsed": True,
            "format": pe_format,
            "machine": {
                "value": f"0x{machine:04x}",
                "name": _MACHINE_NAMES.get(machine, "unknown"),
            },
            "declared_section_count": declared_sections,
            "returned_section_count": len(sections),
            "coff_timestamp": timestamp,
            "coff_timestamp_utc": timestamp_iso,
            "characteristics": f"0x{characteristics:04x}",
            "entry_point_rva": entry_point_rva,
            "image_base": image_base,
            "image_size": image_size,
            "size_of_headers": size_of_headers,
            "subsystem": {
                "value": subsystem,
                "name": _SUBSYSTEM_NAMES.get(subsystem, "unknown"),
            },
            "certificate_table": certificate,
            "overlay_bytes": overlay_bytes,
            "sections": sections,
            "imports": imports,
            "exports": exports,
        },
        limitations,
    )


def _empty_pe_imports(
    *,
    directory_rva: int = 0,
    directory_size: int = 0,
    parser_available: bool = True,
) -> dict[str, Any]:
    present = bool(directory_rva or directory_size)
    return {
        "present": present,
        "parsed": parser_available and not present,
        "directory_rva": directory_rva,
        "directory_size": directory_size,
        "descriptor_count_scanned": 0,
        "returned_library_count": 0,
        "total_returned_symbol_count": 0,
        "descriptor_table_terminated": parser_available and not present,
        "libraries": [],
    }


def _empty_pe_exports(
    *,
    directory_rva: int = 0,
    directory_size: int = 0,
    parser_available: bool = True,
) -> dict[str, Any]:
    present = bool(directory_rva or directory_size)
    return {
        "present": present,
        "parsed": parser_available and not present,
        "directory_rva": directory_rva,
        "directory_size": directory_size,
        "module_name": None,
        "ordinal_base": 0,
        "declared_function_count": 0,
        "declared_name_count": 0,
        "function_slots_scanned": 0,
        "names_scanned": 0,
        "returned_export_count": 0,
        "entries": [],
    }


def _parse_pe_imports(
    data: bytes,
    *,
    file_size: int,
    directory_rva: int,
    directory_size: int,
    sections: list[dict[str, Any]],
    size_of_headers: int,
    thunk_size: int,
    ordinal_mask: int,
) -> tuple[dict[str, Any], list[str]]:
    result = _empty_pe_imports(
        directory_rva=directory_rva,
        directory_size=directory_size,
    )
    limitations: list[str] = []
    if not result["present"]:
        return result, limitations
    if not directory_rva or not directory_size:
        limitations.append("pe_import_directory_incomplete")
        return result, limitations
    if directory_size < 20:
        limitations.append("pe_import_directory_too_small")
        return result, limitations
    if directory_size % 20:
        limitations.append("pe_import_directory_size_unaligned")

    descriptor_slots = directory_size // 20
    scan_slots = min(descriptor_slots, MAX_PE_IMPORT_LIBRARIES + 1)
    total_symbols = 0
    terminated = False
    for descriptor_index in range(scan_slots):
        descriptor_offset, error = _map_pe_rva(
            directory_rva + (descriptor_index * 20),
            20,
            data_size=len(data),
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        if error is not None:
            limitations.append(f"pe_import_descriptor_rva_{error}")
            break
        assert descriptor_offset is not None
        descriptor = struct.unpack_from("<IIIII", data, descriptor_offset)
        result["descriptor_count_scanned"] += 1
        if descriptor == (0, 0, 0, 0, 0):
            terminated = True
            break
        if descriptor_index >= MAX_PE_IMPORT_LIBRARIES:
            limitations.append("pe_import_library_limit_reached")
            break

        (
            original_first_thunk,
            _time_date_stamp,
            _forwarder_chain,
            name_rva,
            first_thunk,
        ) = descriptor
        if name_rva:
            dll_name, name_error = _read_pe_ascii_c_string(
                data,
                rva=name_rva,
                max_length=MAX_PE_DLL_NAME_BYTES,
                file_size=file_size,
                sections=sections,
                size_of_headers=size_of_headers,
            )
        else:
            dll_name, name_error = None, "missing"
        if name_error is not None:
            limitations.append(f"pe_import_dll_name_{name_error}")

        thunk_rva = original_first_thunk or first_thunk
        symbol_table = (
            "ilt"
            if original_first_thunk
            else "iat"
            if first_thunk
            else "none"
        )
        symbols, symbol_terminated, symbol_limitations = _parse_pe_import_symbols(
            data,
            file_size=file_size,
            thunk_rva=thunk_rva,
            thunk_size=thunk_size,
            ordinal_mask=ordinal_mask,
            sections=sections,
            size_of_headers=size_of_headers,
            remaining_total=max(0, MAX_PE_IMPORT_SYMBOLS_TOTAL - total_symbols),
        )
        limitations.extend(symbol_limitations)
        total_symbols += len(symbols)
        result["libraries"].append(
            {
                "descriptor_index": descriptor_index,
                "name": dll_name,
                "name_valid": name_error is None,
                "original_first_thunk_rva": original_first_thunk,
                "first_thunk_rva": first_thunk,
                "symbol_table": symbol_table,
                "symbol_table_terminated": symbol_terminated,
                "returned_symbol_count": len(symbols),
                "symbols": symbols,
            }
        )

    if not terminated:
        if descriptor_slots > MAX_PE_IMPORT_LIBRARIES:
            limitations.append("pe_import_library_limit_reached")
        elif not any(
            item.startswith("pe_import_descriptor_rva_")
            for item in limitations
        ):
            limitations.append("pe_import_descriptor_terminator_missing")
    result["descriptor_table_terminated"] = terminated
    result["returned_library_count"] = len(result["libraries"])
    result["total_returned_symbol_count"] = total_symbols
    result["parsed"] = not any(
        item.startswith("pe_import_") for item in limitations
    )
    return result, sorted(set(limitations))


def _parse_pe_import_symbols(
    data: bytes,
    *,
    file_size: int,
    thunk_rva: int,
    thunk_size: int,
    ordinal_mask: int,
    sections: list[dict[str, Any]],
    size_of_headers: int,
    remaining_total: int,
) -> tuple[list[dict[str, Any]], bool, list[str]]:
    limitations: list[str] = []
    symbols: list[dict[str, Any]] = []
    if not thunk_rva:
        limitations.append("pe_import_thunk_missing")
        return symbols, False, limitations
    unpack_format = "<Q" if thunk_size == 8 else "<I"
    if remaining_total <= 0:
        first_offset, first_error = _map_pe_rva(
            thunk_rva,
            thunk_size,
            data_size=len(data),
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        if first_error is not None:
            limitations.append(f"pe_import_thunk_rva_{first_error}")
            return symbols, False, limitations
        assert first_offset is not None
        if struct.unpack_from(unpack_format, data, first_offset)[0] == 0:
            return symbols, True, limitations
        limitations.append("pe_import_total_symbol_limit_reached")
        return symbols, False, limitations

    value_mask = ordinal_mask - 1
    terminated = False
    for symbol_index in range(MAX_PE_IMPORT_SYMBOLS_PER_LIBRARY + 1):
        thunk_offset, error = _map_pe_rva(
            thunk_rva + (symbol_index * thunk_size),
            thunk_size,
            data_size=len(data),
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        if error is not None:
            limitations.append(f"pe_import_thunk_rva_{error}")
            break
        assert thunk_offset is not None
        thunk_value = struct.unpack_from(unpack_format, data, thunk_offset)[0]
        if thunk_value == 0:
            terminated = True
            break
        if symbol_index >= MAX_PE_IMPORT_SYMBOLS_PER_LIBRARY:
            limitations.append("pe_import_symbol_limit_reached")
            break
        if len(symbols) >= remaining_total:
            limitations.append("pe_import_total_symbol_limit_reached")
            break

        if thunk_value & ordinal_mask:
            symbols.append(
                {
                    "index": symbol_index,
                    "kind": "ordinal",
                    "name": None,
                    "hint": None,
                    "ordinal": thunk_value & 0xFFFF,
                }
            )
            continue

        hint_name_rva = thunk_value & value_mask
        hint_offset, hint_error = _map_pe_rva(
            hint_name_rva,
            2,
            data_size=len(data),
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        hint: int | None = None
        name: str | None = None
        if hint_error is not None:
            limitations.append(f"pe_import_hint_name_rva_{hint_error}")
        else:
            assert hint_offset is not None
            hint = struct.unpack_from("<H", data, hint_offset)[0]
            name, name_error = _read_pe_ascii_c_string(
                data,
                rva=hint_name_rva + 2,
                max_length=MAX_PE_SYMBOL_NAME_BYTES,
                file_size=file_size,
                sections=sections,
                size_of_headers=size_of_headers,
            )
            if name_error is not None:
                limitations.append(f"pe_import_symbol_name_{name_error}")
        symbols.append(
            {
                "index": symbol_index,
                "kind": "name",
                "name": name,
                "hint": hint,
                "ordinal": None,
            }
        )
    return symbols, terminated, sorted(set(limitations))


def _parse_pe_exports(
    data: bytes,
    *,
    file_size: int,
    directory_rva: int,
    directory_size: int,
    sections: list[dict[str, Any]],
    size_of_headers: int,
) -> tuple[dict[str, Any], list[str]]:
    result = _empty_pe_exports(
        directory_rva=directory_rva,
        directory_size=directory_size,
    )
    limitations: list[str] = []
    if not result["present"]:
        return result, limitations
    if not directory_rva or not directory_size:
        limitations.append("pe_export_directory_incomplete")
        return result, limitations
    if directory_size < 40:
        limitations.append("pe_export_directory_too_small")
        return result, limitations
    if directory_rva + directory_size > 0x1_0000_0000:
        limitations.append("pe_export_directory_range_invalid")
        return result, limitations

    export_offset, error = _map_pe_rva(
        directory_rva,
        40,
        data_size=len(data),
        file_size=file_size,
        sections=sections,
        size_of_headers=size_of_headers,
    )
    if error is not None:
        limitations.append(f"pe_export_directory_rva_{error}")
        return result, limitations
    assert export_offset is not None
    (
        _characteristics,
        _time_date_stamp,
        _major_version,
        _minor_version,
        module_name_rva,
        ordinal_base,
        function_count,
        name_count,
        functions_rva,
        names_rva,
        ordinals_rva,
    ) = struct.unpack_from("<IIHHIIIIIII", data, export_offset)
    result["ordinal_base"] = ordinal_base
    result["declared_function_count"] = function_count
    result["declared_name_count"] = name_count

    if module_name_rva:
        module_name, module_error = _read_pe_ascii_c_string(
            data,
            rva=module_name_rva,
            max_length=MAX_PE_DLL_NAME_BYTES,
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        result["module_name"] = module_name
        if module_error is not None:
            limitations.append(f"pe_export_module_name_{module_error}")
    else:
        limitations.append("pe_export_module_name_missing")

    names_by_function: dict[int, list[str]] = {}
    names_to_scan = min(name_count, MAX_PE_EXPORT_NAMES_SCANNED)
    for name_index in range(names_to_scan):
        name_pointer_offset, name_pointer_error = _map_pe_rva(
            names_rva + (name_index * 4),
            4,
            data_size=len(data),
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        ordinal_offset, ordinal_error = _map_pe_rva(
            ordinals_rva + (name_index * 2),
            2,
            data_size=len(data),
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        if name_pointer_error is not None:
            limitations.append(
                f"pe_export_name_pointer_rva_{name_pointer_error}"
            )
            break
        if ordinal_error is not None:
            limitations.append(
                f"pe_export_name_ordinal_rva_{ordinal_error}"
            )
            break
        assert name_pointer_offset is not None
        assert ordinal_offset is not None
        export_name_rva = struct.unpack_from("<I", data, name_pointer_offset)[0]
        function_index = struct.unpack_from("<H", data, ordinal_offset)[0]
        result["names_scanned"] += 1
        if function_index >= function_count:
            limitations.append("pe_export_name_ordinal_out_of_range")
            continue
        if not export_name_rva:
            limitations.append("pe_export_symbol_name_missing")
            continue
        export_name, export_name_error = _read_pe_ascii_c_string(
            data,
            rva=export_name_rva,
            max_length=MAX_PE_SYMBOL_NAME_BYTES,
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        if export_name_error is not None:
            limitations.append(f"pe_export_symbol_name_{export_name_error}")
            continue
        assert export_name is not None
        names_by_function.setdefault(function_index, []).append(export_name)
    if name_count > MAX_PE_EXPORT_NAMES_SCANNED:
        limitations.append("pe_export_name_scan_limit_reached")

    sequential_count = min(function_count, MAX_PE_EXPORT_FUNCTIONS_SCANNED)
    function_indices = sorted(
        set(range(sequential_count)).union(names_by_function)
    )
    if function_count > MAX_PE_EXPORT_FUNCTIONS_SCANNED:
        limitations.append("pe_export_function_scan_limit_reached")

    named_entries: list[dict[str, Any]] = []
    ordinal_entries: list[dict[str, Any]] = []
    for function_index in function_indices:
        function_offset, function_error = _map_pe_rva(
            functions_rva + (function_index * 4),
            4,
            data_size=len(data),
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        if function_error is not None:
            limitations.append(f"pe_export_function_rva_{function_error}")
            continue
        assert function_offset is not None
        function_rva = struct.unpack_from("<I", data, function_offset)[0]
        result["function_slots_scanned"] += 1
        if function_rva == 0:
            continue

        forwarder: str | None = None
        if directory_rva <= function_rva < directory_rva + directory_size:
            forwarder, forwarder_error = _read_pe_ascii_c_string(
                data,
                rva=function_rva,
                max_length=MAX_PE_FORWARDER_NAME_BYTES,
                file_size=file_size,
                sections=sections,
                size_of_headers=size_of_headers,
            )
            if forwarder_error is not None:
                limitations.append(f"pe_export_forwarder_{forwarder_error}")

        names = sorted(set(names_by_function.get(function_index, [])))
        if names:
            for name in names:
                named_entries.append(
                    {
                        "ordinal": ordinal_base + function_index,
                        "name": name,
                        "function_rva": function_rva,
                        "forwarder": forwarder,
                    }
                )
        else:
            ordinal_entries.append(
                {
                    "ordinal": ordinal_base + function_index,
                    "name": None,
                    "function_rva": function_rva,
                    "forwarder": forwarder,
                }
            )

    named_entries.sort(key=lambda item: (item["ordinal"], item["name"]))
    ordinal_entries.sort(key=lambda item: item["ordinal"])
    selected = named_entries[:MAX_PE_EXPORTS_RETURNED]
    remaining = MAX_PE_EXPORTS_RETURNED - len(selected)
    if remaining > 0:
        selected.extend(ordinal_entries[:remaining])
    selected.sort(key=lambda item: (item["ordinal"], item["name"] or ""))
    if len(named_entries) + len(ordinal_entries) > len(selected):
        limitations.append("pe_export_return_limit_reached")
    result["entries"] = selected
    result["returned_export_count"] = len(selected)
    result["parsed"] = not any(
        item.startswith("pe_export_") for item in limitations
    )
    return result, sorted(set(limitations))


def _map_pe_rva(
    rva: int,
    size: int,
    *,
    data_size: int,
    file_size: int,
    sections: list[dict[str, Any]],
    size_of_headers: int,
) -> tuple[int | None, str | None]:
    if rva < 0 or size <= 0 or rva + size > 0x1_0000_0000:
        return None, "range_invalid"
    range_end = rva + size

    intersecting: list[dict[str, Any]] = []
    for section in sections:
        virtual_address = int(section.get("virtual_address") or 0)
        virtual_span = max(
            int(section.get("virtual_size") or 0),
            int(section.get("raw_size") or 0),
        )
        if virtual_span <= 0:
            continue
        virtual_end = virtual_address + virtual_span
        if virtual_end > 0x1_0000_0000:
            continue
        if rva < virtual_end and range_end > virtual_address:
            intersecting.append(section)

    header_intersects = rva < size_of_headers and range_end > 0
    if header_intersects and intersecting:
        return None, "ambiguous"
    if header_intersects:
        if range_end > size_of_headers:
            return None, "crosses_mapping"
        if range_end > file_size:
            return None, "out_of_file"
        if range_end > data_size:
            return None, "out_of_scan"
        return rva, None

    if len(intersecting) > 1:
        return None, "ambiguous"
    if not intersecting:
        return None, "unmapped"

    section = intersecting[0]
    virtual_address = int(section.get("virtual_address") or 0)
    virtual_size = int(section.get("virtual_size") or 0)
    raw_size = int(section.get("raw_size") or 0)
    virtual_end = virtual_address + max(virtual_size, raw_size)
    if rva < virtual_address or range_end > virtual_end:
        return None, "crosses_mapping"
    raw_offset = int(section.get("raw_offset") or 0)
    delta = rva - virtual_address
    if delta + size > raw_size:
        return None, "virtual_only"
    if section.get("raw_range_valid") is not True:
        return None, "out_of_file"
    file_offset = raw_offset + delta
    if file_offset + size > file_size:
        return None, "out_of_file"
    if file_offset + size > data_size:
        return None, "out_of_scan"
    return file_offset, None


def _read_pe_ascii_c_string(
    data: bytes,
    *,
    rva: int,
    max_length: int,
    file_size: int,
    sections: list[dict[str, Any]],
    size_of_headers: int,
) -> tuple[str | None, str | None]:
    value = bytearray()
    for index in range(max_length + 1):
        offset, error = _map_pe_rva(
            rva + index,
            1,
            data_size=len(data),
            file_size=file_size,
            sections=sections,
            size_of_headers=size_of_headers,
        )
        if error is not None:
            return None, error
        assert offset is not None
        byte = data[offset]
        if byte == 0:
            if not value:
                return None, "empty"
            return value.decode("ascii"), None
        if not 0x20 <= byte <= 0x7E:
            return None, "non_printable"
        value.append(byte)
    return None, "unterminated_or_too_long"


def _pe_failure(error_code: str) -> tuple[dict[str, Any], list[str]]:
    return (
        {
            "recognized": True,
            "parsed": False,
            "format": None,
            "error_code": error_code,
            "sections": [],
            "imports": _empty_pe_imports(parser_available=False),
            "exports": _empty_pe_exports(parser_available=False),
        },
        [error_code],
    )


def _has_pe_signature(data: bytes) -> bool:
    if len(data) < 64 or data[:2] != b"MZ":
        return False
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    return (
        pe_offset >= 64
        and pe_offset + 24 <= len(data)
        and data[pe_offset : pe_offset + 4] == _PE_SIGNATURE
    )


def _heuristic_observations(
    *,
    whole_entropy: float,
    pe: dict[str, Any],
    ioc_candidates: dict[str, list[str]],
) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    if whole_entropy >= HIGH_ENTROPY_THRESHOLD:
        observations.append(
            {
                "code": "high_whole_file_entropy",
                "severity": "review",
                "value": whole_entropy,
                "malware_verdict": False,
            }
        )
    sections = pe.get("sections")
    if isinstance(sections, list):
        for section in sections:
            if not isinstance(section, dict):
                continue
            if section.get("executable") is True and section.get("writable") is True:
                observations.append(
                    {
                        "code": "writable_executable_section",
                        "severity": "review",
                        "section_index": section.get("index"),
                        "malware_verdict": False,
                    }
                )
            entropy = section.get("entropy")
            if isinstance(entropy, float) and entropy >= HIGH_ENTROPY_THRESHOLD:
                observations.append(
                    {
                        "code": "high_section_entropy",
                        "severity": "review",
                        "section_index": section.get("index"),
                        "value": entropy,
                        "malware_verdict": False,
                    }
                )
    if int(pe.get("overlay_bytes") or 0) > 0:
        observations.append(
            {
                "code": "overlay_present",
                "severity": "informational",
                "byte_count": int(pe["overlay_bytes"]),
                "malware_verdict": False,
            }
        )
    if any(ioc_candidates.values()):
        observations.append(
            {
                "code": "embedded_ioc_candidates_present",
                "severity": "informational",
                "candidate_count": sum(
                    len(values) for values in ioc_candidates.values()
                ),
                "reputation_checked": False,
                "malware_verdict": False,
            }
        )
    return observations[:128]


def _entropy(byte_counts: list[int], total: int) -> float:
    if total <= 0:
        return 0.0
    value = -sum(
        (count / total) * log2(count / total)
        for count in byte_counts
        if count
    )
    return round(value, 6)


def _entropy_bytes(data: bytes) -> float:
    if not data:
        return 0.0
    counter = Counter(data)
    counts = [counter.get(value, 0) for value in range(256)]
    return _entropy(counts, len(data))


def _timestamp_iso(value: int) -> str | None:
    try:
        parsed = datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if parsed.year < 1970 or parsed.year > 2100:
        return None
    return parsed.isoformat()


__all__ = [
    "FILE_SAMPLE_SOURCE_TYPE",
    "FILE_SAMPLE_ANALYSIS_SCHEMA",
    "MAX_PE_EXPORTS_RETURNED",
    "MAX_PE_IMPORT_SYMBOLS_PER_LIBRARY",
    "MAX_FILE_SAMPLE_BYTES",
    "MAX_IOCS_PER_TYPE",
    "MAX_STRING_SCAN_BYTES",
    "FileSampleAnalysisError",
    "FileSampleAnalysisNotFound",
    "analyze_file_sample_scoped",
    "preview_file_sample",
]
