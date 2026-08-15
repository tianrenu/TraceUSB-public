from __future__ import annotations

from hashlib import md5, sha1, sha256
from pathlib import Path
import struct

import pytest

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.file_sample_analysis import (
    FileSampleAnalysisError,
    analyze_file_sample_scoped,
    preview_file_sample,
)
from app.services.log_import import import_evidence_path


def synthetic_pe_bytes() -> bytes:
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
        0xE0000020,
    )
    headers = bytes(dos) + coff + bytes(optional) + section
    headers += b"\x00" * (0x200 - len(headers))
    marker = (
        b"TRACEUSB_SYNTHETIC_SAMPLE "
        b"https://update.example.test/a 203.0.113.23 "
    )
    raw = marker + b"\x90" * (0x200 - len(marker))
    return headers + raw + b"OVERLAY"


def test_preview_and_analysis_return_bounded_pe_metadata(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    case = create_case_workspace(
        runtime,
        "CASE-20260728-FILE-SAMPLE",
        "Synthetic File Sample",
        "Lab",
    )
    source = tmp_path / "synthetic.exe"
    payload = synthetic_pe_bytes()
    source.write_bytes(payload)

    preview = preview_file_sample(source)
    imported = import_evidence_path(
        runtime,
        case.case_id,
        source,
        "file_sample",
    )
    result = analyze_file_sample_scoped(
        runtime,
        case.case_id,
        evidence_id=imported.evidence_id,
    )

    assert preview["format"] == "pe"
    assert preview["binary"] is True
    assert preview["sample_executed"] is False
    assert imported.ioc_summary == {
        "ipv4": [],
        "domain": [],
        "url": [],
        "hash": [],
        "email": [],
    }
    assert result["schema_version"] == "traceusb.file_sample_analysis.v2"
    assert result["file_format"] == "pe"
    assert result["hashes"]["sha256"] == sha256(payload).hexdigest()
    assert result["hashes"]["sha1"] == sha1(payload).hexdigest()
    assert result["hashes"]["md5"] == md5(
        payload,
        usedforsecurity=False,
    ).hexdigest()
    assert result["pe"]["parsed"] is True
    assert result["pe"]["format"] == "pe32_plus"
    assert result["pe"]["machine"]["name"] == "x64"
    assert result["pe"]["entry_point_rva"] == 0x1000
    assert result["pe"]["subsystem"]["name"] == "windows_cui"
    assert result["pe"]["overlay_bytes"] == len(b"OVERLAY")
    assert result["pe"]["certificate_table"]["validity_not_checked"] is True
    assert result["pe"]["sections"][0]["name"] == ".text"
    assert result["pe"]["sections"][0]["executable"] is True
    assert result["pe"]["sections"][0]["writable"] is True
    assert result["pe"]["imports"]["present"] is False
    assert result["pe"]["imports"]["parsed"] is True
    assert result["pe"]["exports"]["present"] is False
    assert result["pe"]["exports"]["parsed"] is True
    assert result["coverage"]["pe_imports_complete"] is True
    assert result["coverage"]["pe_exports_complete"] is True
    assert result["ioc_candidates"]["ipv4"] == ["203.0.113.23"]
    assert result["ioc_candidates"]["url"] == [
        "https://update.example.test/a"
    ]
    assert "update.example.test" in result["ioc_candidates"]["domain"]
    assert result["coverage"]["hash_scan_complete"] is True
    assert result["coverage"]["printable_string_scan_complete"] is True
    assert result["sample_executed"] is False
    assert result["external_lookup_performed"] is False
    assert result["malware_confirmed"] is False
    assert result["incident_attribution"] is False
    assert "TRACEUSB_SYNTHETIC_SAMPLE" not in str(result)
    assert str(source) not in str(result)


def test_non_pe_binary_stays_binary_without_malware_verdict(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    case = create_case_workspace(
        runtime,
        "CASE-20260728-FILE-BINARY",
        "Synthetic Binary",
        "Lab",
    )
    source = tmp_path / "blob.bin"
    source.write_bytes(b"\x00\xffsynthetic-binary\x00" * 32)
    imported = import_evidence_path(
        runtime,
        case.case_id,
        source,
        "file_sample",
    )

    result = analyze_file_sample_scoped(
        runtime,
        case.case_id,
        evidence_id=imported.evidence_id,
    )

    assert result["file_format"] == "binary"
    assert result["pe"]["recognized"] is False
    assert result["pe"]["parsed"] is False
    assert result["pe"]["imports"]["parsed"] is False
    assert result["pe"]["exports"]["parsed"] is False
    assert result["coverage"]["pe_imports_complete"] is False
    assert result["coverage"]["pe_exports_complete"] is False
    assert result["heuristic_observations"] == []
    assert result["malware_confirmed"] is False


def test_size_change_is_rejected_before_file_sample_analysis(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    case = create_case_workspace(
        runtime,
        "CASE-20260728-FILE-SIZE-CHANGE",
        "Synthetic Size Change",
        "Lab",
    )
    source = tmp_path / "size-change.bin"
    source.write_bytes(b"TRACEUSB-SYNTHETIC")
    imported = import_evidence_path(
        runtime,
        case.case_id,
        source,
        "file_sample",
    )
    stored_path = runtime.abs_from_rel(imported.stored_rel_path)
    with stored_path.open("ab") as stream:
        stream.write(b"-APPENDED")

    with pytest.raises(
        FileSampleAnalysisError,
        match="size changed before analysis",
    ):
        analyze_file_sample_scoped(
            runtime,
            case.case_id,
            evidence_id=imported.evidence_id,
        )
