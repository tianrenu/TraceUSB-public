from __future__ import annotations

import json
from pathlib import Path
import random
import struct

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.file_sample_analysis import (
    FILE_SAMPLE_ANALYSIS_SCHEMA,
    MAX_PE_EXPORTS_RETURNED,
    MAX_PE_IMPORT_SYMBOLS_PER_LIBRARY,
    _parse_pe,
)
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.log_import import import_evidence_path


PE_OFFSET = 0x80
OPTIONAL_OFFSET = PE_OFFSET + 24
SECTION_TABLE_OFFSET = OPTIONAL_OFFSET + 0xF0
SECTION_RVA = 0x1000
SECTION_RAW_OFFSET = 0x200
SECTION_RAW_SIZE = 0x800


def _file_offset(rva: int) -> int:
    assert SECTION_RVA <= rva < SECTION_RVA + SECTION_RAW_SIZE
    return SECTION_RAW_OFFSET + (rva - SECTION_RVA)


def synthetic_pe_linkage_bytes() -> bytes:
    payload = bytearray(SECTION_RAW_OFFSET + SECTION_RAW_SIZE)
    payload[:2] = b"MZ"
    struct.pack_into("<I", payload, 0x3C, PE_OFFSET)
    struct.pack_into(
        "<4sHHIIIHH",
        payload,
        PE_OFFSET,
        b"PE\x00\x00",
        0x8664,
        1,
        1_700_000_000,
        0,
        0,
        0xF0,
        0x2022,
    )

    struct.pack_into("<H", payload, OPTIONAL_OFFSET, 0x20B)
    struct.pack_into("<I", payload, OPTIONAL_OFFSET + 16, 0x1300)
    struct.pack_into("<Q", payload, OPTIONAL_OFFSET + 24, 0x140000000)
    struct.pack_into("<I", payload, OPTIONAL_OFFSET + 32, 0x1000)
    struct.pack_into("<I", payload, OPTIONAL_OFFSET + 36, 0x200)
    struct.pack_into("<I", payload, OPTIONAL_OFFSET + 56, 0x2000)
    struct.pack_into("<I", payload, OPTIONAL_OFFSET + 60, SECTION_RAW_OFFSET)
    struct.pack_into("<H", payload, OPTIONAL_OFFSET + 68, 3)
    struct.pack_into("<I", payload, OPTIONAL_OFFSET + 108, 16)

    export_rva = 0x1100
    import_rva = 0x1200
    struct.pack_into("<II", payload, OPTIONAL_OFFSET + 112, export_rva, 0x100)
    struct.pack_into("<II", payload, OPTIONAL_OFFSET + 120, import_rva, 0x28)

    struct.pack_into(
        "<8sIIIIIIHHI",
        payload,
        SECTION_TABLE_OFFSET,
        b".text\x00\x00\x00",
        SECTION_RAW_SIZE,
        SECTION_RVA,
        SECTION_RAW_SIZE,
        SECTION_RAW_OFFSET,
        0,
        0,
        0,
        0,
        0xE0000020,
    )

    # Export directory: two named exports plus one ordinal-only export.
    struct.pack_into(
        "<IIHHIIIIIII",
        payload,
        _file_offset(export_rva),
        0,
        1_700_000_000,
        0,
        0,
        0x1180,
        1,
        3,
        2,
        0x1130,
        0x1140,
        0x1150,
    )
    struct.pack_into(
        "<III",
        payload,
        _file_offset(0x1130),
        0x1300,
        0x1160,
        0x1310,
    )
    struct.pack_into("<II", payload, _file_offset(0x1140), 0x11A0, 0x11B0)
    struct.pack_into("<HH", payload, _file_offset(0x1150), 0, 1)
    payload[_file_offset(0x1160) : _file_offset(0x1160) + 20] = (
        b"NTDLL.RtlZeroMemory\x00"
    )
    payload[_file_offset(0x1180) : _file_offset(0x1180) + 21] = (
        b"traceusb-fixture.dll\x00"
    )
    payload[_file_offset(0x11A0) : _file_offset(0x11A0) + 14] = (
        b"ExportedAlpha\x00"
    )
    payload[_file_offset(0x11B0) : _file_offset(0x11B0) + 14] = (
        b"ForwardedBeta\x00"
    )

    # Import directory: one name import and one ordinal import.
    struct.pack_into(
        "<IIIII",
        payload,
        _file_offset(import_rva),
        0x1240,
        0,
        0,
        0x1280,
        0x1260,
    )
    struct.pack_into("<IIIII", payload, _file_offset(import_rva) + 20, 0, 0, 0, 0, 0)
    struct.pack_into(
        "<QQQ",
        payload,
        _file_offset(0x1240),
        0x12A0,
        (1 << 63) | 7,
        0,
    )
    payload[_file_offset(0x1280) : _file_offset(0x1280) + 13] = (
        b"KERNEL32.dll\x00"
    )
    struct.pack_into("<H", payload, _file_offset(0x12A0), 0x33)
    payload[_file_offset(0x12A0) + 2 : _file_offset(0x12A0) + 14] = (
        b"CreateFileW\x00"
    )

    marker = b"https://update.example.test/a 203.0.113.23\x00"
    payload[0x900 : 0x900 + len(marker)] = marker
    return bytes(payload)


def test_pe_linkage_v2_parses_name_ordinal_and_forwarder_deterministically():
    pe, limitations = _parse_pe(
        synthetic_pe_linkage_bytes(),
        len(synthetic_pe_linkage_bytes()),
    )

    assert FILE_SAMPLE_ANALYSIS_SCHEMA == "traceusb.file_sample_analysis.v2"
    assert limitations == []

    imports = pe["imports"]
    assert imports["present"] is True
    assert imports["parsed"] is True
    assert imports["descriptor_table_terminated"] is True
    assert imports["returned_library_count"] == 1
    assert imports["total_returned_symbol_count"] == 2
    assert imports["libraries"] == [
        {
            "descriptor_index": 0,
            "name": "KERNEL32.dll",
            "name_valid": True,
            "original_first_thunk_rva": 0x1240,
            "first_thunk_rva": 0x1260,
            "symbol_table": "ilt",
            "symbol_table_terminated": True,
            "returned_symbol_count": 2,
            "symbols": [
                {
                    "index": 0,
                    "kind": "name",
                    "name": "CreateFileW",
                    "hint": 0x33,
                    "ordinal": None,
                },
                {
                    "index": 1,
                    "kind": "ordinal",
                    "name": None,
                    "hint": None,
                    "ordinal": 7,
                },
            ],
        }
    ]

    exports = pe["exports"]
    assert exports["present"] is True
    assert exports["parsed"] is True
    assert exports["module_name"] == "traceusb-fixture.dll"
    assert exports["ordinal_base"] == 1
    assert exports["declared_function_count"] == 3
    assert exports["declared_name_count"] == 2
    assert exports["returned_export_count"] == 3
    assert exports["entries"] == [
        {
            "ordinal": 1,
            "name": "ExportedAlpha",
            "function_rva": 0x1300,
            "forwarder": None,
        },
        {
            "ordinal": 2,
            "name": "ForwardedBeta",
            "function_rva": 0x1160,
            "forwarder": "NTDLL.RtlZeroMemory",
        },
        {
            "ordinal": 3,
            "name": None,
            "function_rva": 0x1310,
            "forwarder": None,
        },
    ]


def test_pe_linkage_absent_directories_are_valid_and_complete():
    payload = bytearray(synthetic_pe_linkage_bytes())
    struct.pack_into("<IIII", payload, OPTIONAL_OFFSET + 112, 0, 0, 0, 0)

    pe, limitations = _parse_pe(bytes(payload), len(payload))

    assert limitations == []
    assert pe["imports"]["present"] is False
    assert pe["imports"]["parsed"] is True
    assert pe["imports"]["libraries"] == []
    assert pe["exports"]["present"] is False
    assert pe["exports"]["parsed"] is True
    assert pe["exports"]["entries"] == []


def test_pe_linkage_rejects_ambiguous_overlapping_section_mapping():
    payload = bytearray(synthetic_pe_linkage_bytes())
    struct.pack_into("<H", payload, PE_OFFSET + 6, 2)
    struct.pack_into(
        "<8sIIIIIIHHI",
        payload,
        SECTION_TABLE_OFFSET + 40,
        b".dup\x00\x00\x00\x00",
        SECTION_RAW_SIZE,
        SECTION_RVA,
        SECTION_RAW_SIZE,
        SECTION_RAW_OFFSET,
        0,
        0,
        0,
        0,
        0x40000040,
    )

    pe, limitations = _parse_pe(bytes(payload), len(payload))

    assert pe["imports"]["parsed"] is False
    assert pe["exports"]["parsed"] is False
    assert "pe_import_descriptor_rva_ambiguous" in limitations
    assert "pe_export_directory_rva_ambiguous" in limitations


def test_pe_import_reports_unterminated_name_and_descriptor_table():
    payload = bytearray(synthetic_pe_linkage_bytes())
    # Restrict the directory to one nonzero descriptor and use a >260-byte name.
    struct.pack_into("<I", payload, OPTIONAL_OFFSET + 124, 20)
    struct.pack_into("<I", payload, _file_offset(0x1200) + 12, 0x1400)
    payload[_file_offset(0x1400) : _file_offset(0x1400) + 261] = b"A" * 261

    pe, limitations = _parse_pe(bytes(payload), len(payload))

    assert pe["imports"]["parsed"] is False
    assert pe["imports"]["descriptor_table_terminated"] is False
    assert pe["imports"]["libraries"][0]["name"] is None
    assert pe["imports"]["libraries"][0]["name_valid"] is False
    assert "pe_import_dll_name_unterminated_or_too_long" in limitations
    assert "pe_import_descriptor_terminator_missing" in limitations


def test_pe_import_symbol_limit_is_explicit_and_bounded():
    payload = bytearray(synthetic_pe_linkage_bytes())
    thunk_rva = 0x1400
    struct.pack_into("<I", payload, _file_offset(0x1200), thunk_rva)
    for index in range(MAX_PE_IMPORT_SYMBOLS_PER_LIBRARY + 1):
        struct.pack_into(
            "<Q",
            payload,
            _file_offset(thunk_rva) + (index * 8),
            (1 << 63) | (index + 1),
        )
    struct.pack_into(
        "<Q",
        payload,
        _file_offset(thunk_rva)
        + ((MAX_PE_IMPORT_SYMBOLS_PER_LIBRARY + 1) * 8),
        0,
    )

    pe, limitations = _parse_pe(bytes(payload), len(payload))

    library = pe["imports"]["libraries"][0]
    assert library["returned_symbol_count"] == MAX_PE_IMPORT_SYMBOLS_PER_LIBRARY
    assert library["symbol_table_terminated"] is False
    assert "pe_import_symbol_limit_reached" in limitations
    assert pe["imports"]["parsed"] is False


def test_pe_export_return_limit_is_explicit_and_named_exports_are_prioritized():
    payload = bytearray(synthetic_pe_linkage_bytes())
    export_offset = _file_offset(0x1100)
    function_table_rva = 0x1400
    struct.pack_into("<I", payload, export_offset + 20, MAX_PE_EXPORTS_RETURNED + 1)
    struct.pack_into("<I", payload, export_offset + 24, 0)
    struct.pack_into("<I", payload, export_offset + 28, function_table_rva)
    for index in range(MAX_PE_EXPORTS_RETURNED + 1):
        struct.pack_into(
            "<I",
            payload,
            _file_offset(function_table_rva) + (index * 4),
            0x1800 + (index * 4),
        )

    pe, limitations = _parse_pe(bytes(payload), len(payload))

    exports = pe["exports"]
    assert exports["returned_export_count"] == MAX_PE_EXPORTS_RETURNED
    assert exports["entries"][0]["ordinal"] == 1
    assert exports["entries"][-1]["ordinal"] == MAX_PE_EXPORTS_RETURNED
    assert "pe_export_return_limit_reached" in limitations
    assert exports["parsed"] is False


def test_pe_linkage_scan_limit_is_distinct_from_file_out_of_bounds():
    payload = synthetic_pe_linkage_bytes()

    pe, limitations = _parse_pe(payload[:0x400], len(payload))

    assert pe["imports"]["parsed"] is False
    assert "pe_import_descriptor_rva_out_of_scan" in limitations
    assert "pe_import_descriptor_rva_out_of_file" not in limitations

def test_file_sample_linkage_v2_registry_projection_keeps_bounded_symbol_fields(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    case = create_case_workspace(
        runtime,
        "CASE-20260815-PE-LINKAGE",
        "Synthetic PE Linkage",
        "Lab",
    )
    source = tmp_path / "synthetic-linkage.exe"
    payload = synthetic_pe_linkage_bytes()
    source.write_bytes(payload)
    imported = import_evidence_path(
        runtime,
        case.case_id,
        source,
        "file_sample",
    )
    registry = InvestigationToolRegistry(runtime)
    arguments = registry.validate(
        "file_sample_analyze",
        "1.0.0",
        {"evidence_id": imported.evidence_id},
    )

    outcome = registry.execute(
        "file_sample_analyze",
        "1.0.0",
        case.case_id,
        arguments,
        runtime_tool_call_id="AGTC-PE-LINKAGE-V2",
    )

    assert outcome.status.value == "completed"
    assert outcome.details["schema_version"] == FILE_SAMPLE_ANALYSIS_SCHEMA
    assert outcome.details["pe"]["imports"]["libraries"][0]["symbols"] == [
        {
            "index": 0,
            "kind": "name",
            "name": "CreateFileW",
            "hint": 0x33,
            "ordinal": None,
        },
        {
            "index": 1,
            "kind": "ordinal",
            "name": None,
            "hint": None,
            "ordinal": 7,
        },
    ]
    assert outcome.details["pe"]["exports"]["entries"][1]["forwarder"] == (
        "NTDLL.RtlZeroMemory"
    )
    assert outcome.details["coverage"]["pe_imports_complete"] is True
    assert outcome.details["coverage"]["pe_exports_complete"] is True
    assert outcome.details["coverage"]["pe_parser_complete"] is True
    assert outcome.details["host_path_not_returned"] is True
    assert outcome.details["raw_payload_not_returned"] is True
    assert not any(outcome.side_effects.model_dump().values())
    serialized = json.dumps(outcome.details, sort_keys=True)
    assert str(source) not in serialized
    assert '"payload"' not in serialized


def test_pe_linkage_rejects_header_section_ambiguity_and_zero_dll_name():
    payload = bytearray(synthetic_pe_linkage_bytes())
    struct.pack_into("<H", payload, PE_OFFSET + 6, 2)
    struct.pack_into(
        "<8sIIIIIIHHI",
        payload,
        SECTION_TABLE_OFFSET + 40,
        b".hdr\x00\x00\x00\x00",
        0x200,
        0,
        0x200,
        0,
        0,
        0,
        0,
        0,
        0x40000040,
    )
    struct.pack_into("<II", payload, OPTIONAL_OFFSET + 112, 0x100, 0x100)
    struct.pack_into("<I", payload, _file_offset(0x1200) + 12, 0)

    pe, limitations = _parse_pe(bytes(payload), len(payload))

    assert "pe_export_directory_rva_ambiguous" in limitations
    assert "pe_import_dll_name_missing" in limitations
    assert pe["exports"]["parsed"] is False
    assert pe["imports"]["libraries"][0]["name"] is None
    assert pe["imports"]["libraries"][0]["name_valid"] is False


def test_mutated_pe_linkage_headers_remain_bounded_and_do_not_raise():
    base = synthetic_pe_linkage_bytes()
    rng = random.Random(20260815)

    for _case_index in range(512):
        payload = bytearray(base)
        for _mutation_index in range(rng.randint(1, 8)):
            offset = rng.randrange(min(len(payload), 0x600))
            payload[offset] = rng.randrange(256)

        pe, limitations = _parse_pe(bytes(payload), len(payload))

        assert isinstance(pe, dict)
        assert isinstance(limitations, list)
        for library in pe.get("imports", {}).get("libraries", []):
            assert len(library.get("symbols", [])) <= (
                MAX_PE_IMPORT_SYMBOLS_PER_LIBRARY
            )
        assert len(pe.get("exports", {}).get("entries", [])) <= (
            MAX_PE_EXPORTS_RETURNED
        )


def test_pe32_linkage_uses_32_bit_thunks_without_losing_ordinals():
    payload = bytearray(synthetic_pe_linkage_bytes())
    struct.pack_into("<H", payload, OPTIONAL_OFFSET, 0x10B)
    struct.pack_into("<I", payload, OPTIONAL_OFFSET + 28, 0x400000)
    struct.pack_into("<I", payload, OPTIONAL_OFFSET + 92, 16)
    struct.pack_into("<II", payload, OPTIONAL_OFFSET + 96, 0x1100, 0x100)
    struct.pack_into("<II", payload, OPTIONAL_OFFSET + 104, 0x1200, 0x28)
    struct.pack_into(
        "<III",
        payload,
        _file_offset(0x1240),
        0x12A0,
        (1 << 31) | 7,
        0,
    )

    pe, limitations = _parse_pe(bytes(payload), len(payload))

    assert limitations == []
    assert pe["format"] == "pe32"
    assert pe["image_base"] == 0x400000
    assert pe["imports"]["libraries"][0]["symbols"][0]["name"] == "CreateFileW"
    assert pe["imports"]["libraries"][0]["symbols"][1]["ordinal"] == 7
    assert pe["exports"]["entries"][1]["forwarder"] == "NTDLL.RtlZeroMemory"


def test_pe_linkage_virtual_tail_and_export_ordinal_error_fail_closed():
    payload = bytearray(synthetic_pe_linkage_bytes())
    struct.pack_into("<I", payload, SECTION_TABLE_OFFSET + 8, 0x1000)
    struct.pack_into("<II", payload, OPTIONAL_OFFSET + 120, 0x1800, 0x28)
    struct.pack_into("<H", payload, _file_offset(0x1150), 99)

    pe, limitations = _parse_pe(bytes(payload), len(payload))

    assert "pe_import_descriptor_rva_virtual_only" in limitations
    assert "pe_export_name_ordinal_out_of_range" in limitations
    assert pe["imports"]["parsed"] is False
    assert pe["exports"]["parsed"] is False
