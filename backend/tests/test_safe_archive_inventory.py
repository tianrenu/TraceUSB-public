from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import random
import struct
import warnings
import zipfile

import pytest

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.safe_archive_inventory import (
    SafeArchiveInventoryError,
    analyze_safe_archive_inventory_scoped,
    inventory_zip_stream,
    preview_archive_file,
)


def _zip_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    payload = BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(
            payload,
            "w",
            compression=zipfile.ZIP_DEFLATED,
        ) as archive:
            for name, data in entries:
                archive.writestr(name, data)
    return payload.getvalue()


def _patch_member_headers(
    payload: bytes,
    name: str,
    *,
    flag_bits_or: int = 0,
    compression_method: int | None = None,
) -> bytes:
    data = bytearray(payload)
    expected = name.encode("utf-8")

    offset = 0
    while True:
        offset = data.find(b"PK\x03\x04", offset)
        if offset < 0:
            break
        name_length = struct.unpack_from("<H", data, offset + 26)[0]
        member_name = bytes(data[offset + 30 : offset + 30 + name_length])
        if member_name == expected:
            flags = struct.unpack_from("<H", data, offset + 6)[0]
            struct.pack_into("<H", data, offset + 6, flags | flag_bits_or)
            if compression_method is not None:
                struct.pack_into("<H", data, offset + 8, compression_method)
        offset += 4

    offset = 0
    while True:
        offset = data.find(b"PK\x01\x02", offset)
        if offset < 0:
            break
        name_length = struct.unpack_from("<H", data, offset + 28)[0]
        member_name = bytes(data[offset + 46 : offset + 46 + name_length])
        if member_name == expected:
            flags = struct.unpack_from("<H", data, offset + 8)[0]
            struct.pack_into("<H", data, offset + 8, flags | flag_bits_or)
            if compression_method is not None:
                struct.pack_into("<H", data, offset + 10, compression_method)
        offset += 4
    return bytes(data)


def _patch_member_name(payload: bytes, old: bytes, new: bytes) -> bytes:
    assert len(old) == len(new)
    data = bytearray(payload)
    replacements = 0
    offset = 0
    while True:
        offset = data.find(old, offset)
        if offset < 0:
            break
        data[offset : offset + len(old)] = new
        replacements += 1
        offset += len(new)
    assert replacements == 2
    return bytes(data)


def _local_header_offset(payload: bytes, name: bytes) -> int:
    offset = 0
    while True:
        offset = payload.find(b"PK\x03\x04", offset)
        assert offset >= 0
        name_length = struct.unpack_from("<H", payload, offset + 26)[0]
        member_name = payload[offset + 30 : offset + 30 + name_length]
        if member_name == name:
            return offset
        offset += 4


def _central_header_offset(payload: bytes, name: bytes) -> int:
    offset = 0
    while True:
        offset = payload.find(b"PK\x01\x02", offset)
        assert offset >= 0
        name_length = struct.unpack_from("<H", payload, offset + 28)[0]
        member_name = payload[offset + 46 : offset + 46 + name_length]
        if member_name == name:
            return offset
        offset += 4


def _patch_local_only(
    payload: bytes,
    name: bytes,
    *,
    signature: bytes | None = None,
    flag_bits_xor: int = 0,
    compression_method: int | None = None,
    crc32: int | None = None,
    compressed_size: int | None = None,
    uncompressed_size: int | None = None,
    replacement_name: bytes | None = None,
    filename_length: int | None = None,
) -> bytes:
    data = bytearray(payload)
    offset = _local_header_offset(payload, name)
    if signature is not None:
        assert len(signature) == 4
        data[offset : offset + 4] = signature
    if flag_bits_xor:
        flags = struct.unpack_from("<H", data, offset + 6)[0]
        struct.pack_into("<H", data, offset + 6, flags ^ flag_bits_xor)
    if compression_method is not None:
        struct.pack_into("<H", data, offset + 8, compression_method)
    if crc32 is not None:
        struct.pack_into("<I", data, offset + 14, crc32)
    if compressed_size is not None:
        struct.pack_into("<I", data, offset + 18, compressed_size)
    if uncompressed_size is not None:
        struct.pack_into("<I", data, offset + 22, uncompressed_size)
    if replacement_name is not None:
        assert len(replacement_name) == len(name)
        data[offset + 30 : offset + 30 + len(name)] = replacement_name
    if filename_length is not None:
        struct.pack_into("<H", data, offset + 26, filename_length)
    return bytes(data)


def _patch_central_header_offset(
    payload: bytes,
    name: bytes,
    local_offset: int,
) -> bytes:
    data = bytearray(payload)
    offset = _central_header_offset(payload, name)
    struct.pack_into("<I", data, offset + 42, local_offset)
    return bytes(data)


def _patch_central_compressed_size(
    payload: bytes,
    name: bytes,
    compressed_size: int,
) -> bytes:
    data = bytearray(payload)
    offset = _central_header_offset(payload, name)
    struct.pack_into("<I", data, offset + 20, compressed_size)
    return bytes(data)


def _inventory(payload: bytes) -> dict:
    return inventory_zip_stream(
        BytesIO(payload),
        evidence_id="EV-SYNTHETIC-ARCHIVE",
        archive_size=len(payload),
        verified_sha256=sha256(payload).hexdigest(),
    )


def test_inventory_reads_only_bounded_central_directory_metadata():
    payload = _zip_bytes(
        [
            ("logs/firewall.csv", b"src,dst\n192.0.2.1,198.51.100.2\n"),
            ("nested/sample.zip", b"PK-not-opened"),
            ("empty/", b""),
        ]
    )

    result = _inventory(payload)

    assert result["schema_version"] == "traceusb.safe_archive_inventory.v2"
    assert result["consumed_evidence_ids"] == ["EV-SYNTHETIC-ARCHIVE"]
    assert result["archive"]["member_count"] == 3
    assert result["archive"]["file_count"] == 2
    assert result["archive"]["directory_count"] == 1
    assert result["archive"]["nested_archive_candidate_count"] == 1
    assert result["coverage"]["central_directory_complete"] is True
    assert result["coverage"]["members_total"] == 3
    assert result["coverage"]["members_returned"] == 3
    assert result["coverage"]["members_truncated"] is False
    assert result["coverage"]["local_headers_scanned"] == 3
    assert result["coverage"]["local_headers_complete"] is True
    assert result["coverage"]["local_headers_consistent"] is True
    assert result["coverage"]["local_header_bytes_read"] <= 2_397_152
    assert result["archive"]["local_header_consistent_member_count"] == 3
    assert result["archive"]["local_header_inconsistent_member_count"] == 0
    assert result["archive"]["member_extent_overlap_count"] == 0
    assert all(
        item["local_header"]["status"] == "consistent"
        for item in result["members"]
    )
    assert "local_headers_not_validated" not in result["limitations"]
    assert result["members"][0]["normalized_path"] == "logs/firewall.csv"
    assert result["members"][1]["nested_archive_candidate"] is True
    assert result["members"][2]["entry_kind"] == "directory"
    assert result["member_content_read"] is False
    assert result["members_extracted"] is False
    assert result["external_lookup_performed"] is False
    assert result["malware_confirmed"] is False
    assert result["incident_attribution"] is False
    serialized = str(result)
    assert "src,dst" not in serialized
    assert "PK-not-opened" not in serialized


def test_inventory_accepts_prefixed_zip_and_reports_actual_layout():
    archive = _zip_bytes([("one.txt", b"one"), ("two.txt", b"two")])
    prefix = b"TRACEUSB-SYNTHETIC-PREFIX\x00" * 3

    result = _inventory(prefix + archive)

    assert result["archive"]["prefix_bytes"] == len(prefix)
    assert result["coverage"]["local_headers_consistent"] is True
    assert [
        item["local_header"]["header_offset"] for item in result["members"]
    ] == sorted(
        item["local_header"]["header_offset"] for item in result["members"]
    )


def test_inventory_scans_zip64_local_header_without_parsing_extra_fields(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 1)
    payload = _zip_bytes([("zip64.txt", b"zip64")])

    result = _inventory(payload)

    assert result["archive"]["zip64"] is True
    assert result["coverage"]["local_headers_complete"] is True
    assert result["coverage"]["local_headers_consistent"] is True
    assert result["members"][0]["local_header"]["status"] == "consistent"
    assert "local_extra_fields_not_parsed" in result["limitations"]
    assert "local_zip64_size_fields_not_parsed" in result["limitations"]

    prefix = b"TRACEUSB-ZIP64-PREFIX" * 2
    prefixed = _inventory(prefix + payload)
    assert prefixed["archive"]["zip64"] is True
    assert prefixed["archive"]["prefix_bytes"] == len(prefix)
    assert prefixed["coverage"]["local_headers_consistent"] is True


def test_data_descriptor_flag_is_explicitly_not_validated():
    payload = _zip_bytes([("descriptor.txt", b"descriptor")])
    payload = _patch_member_headers(
        payload,
        "descriptor.txt",
        flag_bits_or=0x8,
    )

    result = _inventory(payload)

    assert result["coverage"]["local_headers_consistent"] is True
    assert result["archive"]["data_descriptor_member_count"] == 1
    assert result["members"][0]["local_header"]["uses_data_descriptor"] is True
    assert "data_descriptors_not_validated" in result["limitations"]


@pytest.mark.parametrize(
    ("mutation", "expected_issue"),
    [
        ({"flag_bits_xor": 0x1}, "local_flag_bits_mismatch"),
        ({"compression_method": 99}, "local_compression_method_mismatch"),
        ({"replacement_name": b"evil.txt"}, "local_filename_mismatch"),
        ({"crc32": 0}, "local_crc32_mismatch"),
        ({"compressed_size": 0}, "local_compressed_size_mismatch"),
        ({"uncompressed_size": 0}, "local_uncompressed_size_mismatch"),
    ],
)
def test_local_header_mismatch_is_bounded_and_blocks_extraction(
    mutation: dict,
    expected_issue: str,
):
    payload = _zip_bytes([("good.txt", b"bounded-content")])
    payload = _patch_local_only(payload, b"good.txt", **mutation)

    result = _inventory(payload)
    member = result["members"][0]

    assert member["local_header"]["status"] == "inconsistent"
    assert expected_issue in member["local_header"]["issues"]
    assert result["coverage"]["local_headers_complete"] is True
    assert result["coverage"]["local_headers_consistent"] is False
    assert result["archive"]["local_header_inconsistent_member_count"] == 1
    assert result["extraction_policy"]["blocked"] is True
    assert (
        "local_header_inconsistency"
        in result["extraction_policy"]["reason_codes"]
    )
    assert "bounded-content" not in str(result)


def test_invalid_signature_is_reported_without_reading_member_payload():
    payload = _zip_bytes([("one.txt", b"PAYLOAD-MUST-NOT-BE-READ")])
    payload = _patch_local_only(
        payload,
        b"one.txt",
        signature=b"BAD!",
    )

    result = _inventory(payload)

    assert result["members"][0]["local_header"] == {
        "status": "inconsistent",
        "issues": ["local_header_signature_invalid"],
        "uses_data_descriptor": False,
        "header_offset": 0,
        "data_offset": None,
        "compressed_data_end_offset": None,
    }
    assert "PAYLOAD-MUST-NOT-BE-READ" not in str(result)


def test_invalid_local_offset_and_declared_header_overflow_are_reported():
    payload = _zip_bytes([("one.txt", b"one")])
    central_offset = payload.find(b"PK\x01\x02")
    invalid_offset = _patch_central_header_offset(
        payload,
        b"one.txt",
        central_offset,
    )
    offset_result = _inventory(invalid_offset)
    assert offset_result["members"][0]["local_header"]["issues"] == [
        "local_header_offset_invalid"
    ]

    overflow = _patch_local_only(
        payload,
        b"one.txt",
        filename_length=1_000,
    )
    overflow_result = _inventory(overflow)
    assert overflow_result["members"][0]["local_header"]["issues"] == [
        "local_header_truncated"
    ]


def test_duplicate_local_offset_and_extent_overlap_are_detected():
    payload = _zip_bytes([("one.txt", b"A" * 64), ("two.txt", b"B" * 64)])
    first_offset = _local_header_offset(payload, b"one.txt")
    payload = _patch_central_header_offset(payload, b"two.txt", first_offset)

    result = _inventory(payload)
    by_path = {item["normalized_path"]: item for item in result["members"]}

    assert "duplicate_local_header_offset" in by_path["one.txt"]["local_header"][
        "issues"
    ]
    assert "duplicate_local_header_offset" in by_path["two.txt"]["local_header"][
        "issues"
    ]
    assert "member_extent_overlap" in by_path["one.txt"]["local_header"]["issues"]
    assert "member_extent_overlap" in by_path["two.txt"]["local_header"]["issues"]
    assert result["archive"]["member_extent_overlap_count"] == 2
    assert result["coverage"]["local_headers_consistent"] is False


def test_declared_compressed_range_crossing_next_header_and_central_is_detected():
    payload = _zip_bytes([("one.txt", b"A"), ("two.txt", b"B")])
    first_offset = _local_header_offset(payload, b"one.txt")
    second_offset = _local_header_offset(payload, b"two.txt")
    first_name_size = len(b"one.txt")
    first_data_offset = first_offset + 30 + first_name_size
    payload = _patch_central_compressed_size(
        payload,
        b"one.txt",
        (second_offset - first_data_offset) + 4,
    )

    overlap = _inventory(payload)
    assert "member_extent_overlap" in overlap["members"][0]["local_header"][
        "issues"
    ]
    assert overlap["archive"]["member_extent_overlap_count"] == 2

    central_offset = payload.find(b"PK\x01\x02")
    payload = _patch_central_compressed_size(
        payload,
        b"one.txt",
        (central_offset - first_data_offset) + 1,
    )
    crossing = _inventory(payload)
    assert "compressed_data_range_invalid" in crossing["members"][0][
        "local_header"
    ]["issues"]


def test_local_header_name_bounds_fail_closed_without_payload_scan(
    monkeypatch: pytest.MonkeyPatch,
):
    import app.services.safe_archive_inventory as inventory_module

    payload = _zip_bytes([("long-name.txt", b"not-read")])
    monkeypatch.setattr(inventory_module, "MAX_LOCAL_MEMBER_NAME_BYTES", 4)
    with pytest.raises(SafeArchiveInventoryError) as raised:
        _inventory(payload)
    assert raised.value.code == "archive_local_member_name_limit"

    monkeypatch.setattr(inventory_module, "MAX_LOCAL_MEMBER_NAME_BYTES", 4_096)
    monkeypatch.setattr(inventory_module, "MAX_LOCAL_TOTAL_NAME_BYTES", 4)
    with pytest.raises(SafeArchiveInventoryError) as raised:
        _inventory(payload)
    assert raised.value.code == "archive_local_total_name_limit"


def test_deterministic_local_header_mutations_remain_bounded_and_no_payload():
    marker = b"TRACEUSB-ARCHIVE-PAYLOAD-MUST-STAY-OPAQUE"
    original = _zip_bytes([("mutation.txt", marker)])
    header_offset = _local_header_offset(original, b"mutation.txt")
    rng = random.Random(20260815)

    for _ in range(512):
        mutated = bytearray(original)
        byte_offset = header_offset + rng.randrange(0, 30 + len(b"mutation.txt"))
        mutated[byte_offset] ^= 1 << rng.randrange(0, 8)
        try:
            result = _inventory(bytes(mutated))
        except SafeArchiveInventoryError as exc:
            assert exc.code.startswith("archive_")
            continue
        assert result["schema_version"] == "traceusb.safe_archive_inventory.v2"
        assert result["member_content_read"] is False
        assert result["members_extracted"] is False
        assert marker.decode("ascii") not in str(result)


def test_inventory_flags_unsafe_paths_and_control_characters():
    payload = _zip_bytes(
        [
            ("../escape.txt", b"x"),
            ("/absolute.txt", b"x"),
            ("C:/drive.txt", b"x"),
            ("//server/share.txt", b"x"),
            ("folder/backslash.txt", b"x"),
            ("folder/./dot.txt", b"x"),
            ("nulname.txt", b"x"),
        ]
    )
    payload = _patch_member_name(
        payload,
        b"nulname.txt",
        b"nul\x00ame.txt",
    )
    payload = _patch_member_name(
        payload,
        b"folder/backslash.txt",
        b"folder\\backslash.txt",
    )

    result = _inventory(payload)
    by_path = {item["normalized_path"]: item for item in result["members"]}

    assert "parent_segment" in by_path["../escape.txt"]["path_issues"]
    assert "absolute_path" in by_path["/absolute.txt"]["path_issues"]
    assert "windows_drive_path" in by_path["C:/drive.txt"]["path_issues"]
    assert "unc_path" in by_path["//server/share.txt"]["path_issues"]
    assert "backslash_separator" in by_path["folder/backslash.txt"]["path_issues"]
    assert "dot_segment" in by_path["folder/./dot.txt"]["path_issues"]
    nul = next(item for item in result["members"] if "\\u0000" in item["normalized_path"])
    assert "nul_character" in nul["path_issues"]
    assert result["archive"]["unsafe_path_member_count"] == 7
    assert result["extraction_policy"]["blocked"] is True
    assert "unsafe_member_path" in result["extraction_policy"]["reason_codes"]


def test_inventory_detects_exact_casefold_and_unicode_normalization_collisions():
    payload = _zip_bytes(
        [
            ("duplicate.txt", b"one"),
            ("duplicate.txt", b"two"),
            ("Readme.txt", b"one"),
            ("README.TXT", b"two"),
            ("caf\u00e9.txt", b"one"),
            ("cafe\u0301.txt", b"two"),
        ]
    )

    result = _inventory(payload)

    counts = result["archive"]["collision_group_counts"]
    assert counts["exact_duplicate"] == 1
    assert counts["casefold"] >= 1
    assert counts["unicode_nfc"] == 1
    assert any(item["exact_duplicate"] for item in result["members"][:2])
    assert any(item["casefold_collision"] for item in result["members"][2:4])
    assert any(item["unicode_nfc_collision"] for item in result["members"][4:6])
    assert result["extraction_policy"]["blocked"] is True
    assert "member_path_collision" in result["extraction_policy"]["reason_codes"]


def test_inventory_reports_encryption_unsupported_method_and_nested_candidate():
    payload = _zip_bytes(
        [
            ("encrypted.bin", b"not-actually-decrypted"),
            ("unsupported.bin", b"metadata-only"),
            ("nested.7z", b"not-opened"),
        ]
    )
    payload = _patch_member_headers(
        payload,
        "encrypted.bin",
        flag_bits_or=0x1,
    )
    payload = _patch_member_headers(
        payload,
        "unsupported.bin",
        compression_method=99,
    )

    result = _inventory(payload)
    by_path = {item["normalized_path"]: item for item in result["members"]}

    assert by_path["encrypted.bin"]["encrypted"] is True
    assert by_path["unsupported.bin"]["compression_method"] == {
        "code": 99,
        "name": "unsupported",
        "supported_by_v1": False,
    }
    assert by_path["nested.7z"]["nested_archive_candidate"] is True
    assert result["archive"]["encrypted_member_count"] == 1
    assert result["archive"]["unsupported_compression_member_count"] == 1
    assert result["archive"]["nested_archive_candidate_count"] == 1
    assert result["extraction_policy"]["blocked"] is True
    assert set(result["extraction_policy"]["reason_codes"]) >= {
        "encrypted_member",
        "unsupported_compression",
    }


def test_declared_expansion_thresholds_block_extraction_without_reading_payload(
    monkeypatch: pytest.MonkeyPatch,
):
    import app.services.safe_archive_inventory as inventory_module

    monkeypatch.setattr(inventory_module, "MAX_DECLARED_MEMBER_BYTES", 3)
    monkeypatch.setattr(inventory_module, "MAX_DECLARED_TOTAL_BYTES", 4)
    monkeypatch.setattr(inventory_module, "MAX_DECLARED_COMPRESSION_RATIO", 1.0)
    payload = _zip_bytes([("large.txt", b"A" * 64)])

    result = _inventory(payload)

    assert result["extraction_policy"]["blocked"] is True
    assert set(result["extraction_policy"]["reason_codes"]) >= {
        "member_declared_size_limit",
        "total_declared_size_limit",
        "compression_ratio_limit",
    }
    assert result["coverage"]["declared_expansion_threshold_exceeded"] is True
    assert result["member_content_read"] is False


@pytest.mark.parametrize(
    ("patch_name", "patch_value", "expected_code"),
    [
        ("MAX_ARCHIVE_MEMBER_COUNT", 1, "archive_member_count_limit"),
        ("MAX_ARCHIVE_MEMBER_NAME_BYTES", 3, "archive_member_name_limit"),
        ("MAX_ARCHIVE_TOTAL_NAME_BYTES", 5, "archive_total_name_limit"),
        ("MAX_CENTRAL_DIRECTORY_BYTES", 16, "archive_central_directory_limit"),
        ("MAX_ARCHIVE_FILE_BYTES", 16, "archive_file_size_limit"),
    ],
)
def test_inventory_hard_resource_bounds_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
    patch_name: str,
    patch_value: int,
    expected_code: str,
):
    import app.services.safe_archive_inventory as inventory_module

    monkeypatch.setattr(inventory_module, patch_name, patch_value)
    payload = _zip_bytes([("one.txt", b"1"), ("two.txt", b"2")])

    with pytest.raises(SafeArchiveInventoryError) as raised:
        _inventory(payload)

    assert raised.value.code == expected_code


def test_malformed_truncated_and_multidisk_zip_fail_closed():
    valid = _zip_bytes([("one.txt", b"one")])
    multidisk = bytearray(valid)
    eocd = multidisk.rfind(b"PK\x05\x06")
    assert eocd >= 0
    struct.pack_into("<H", multidisk, eocd + 4, 1)

    cases = [
        (b"not-a-zip", "archive_invalid_zip"),
        (valid[:-10], "archive_invalid_zip"),
        (bytes(multidisk), "archive_multidisk_unsupported"),
    ]
    for payload, expected_code in cases:
        with pytest.raises(SafeArchiveInventoryError) as raised:
            _inventory(payload)
        assert raised.value.code == expected_code


def test_archive_file_import_is_binary_safe_and_scoped_analysis_rechecks_integrity(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    case = create_case_workspace(
        runtime,
        "CASE-20260729-SAFE-ARCHIVE",
        "Synthetic Safe Archive",
        "Lab",
    )
    source = tmp_path / "evidence.zip"
    payload = _zip_bytes([("logs/a.log", b"synthetic-log-line")])
    source.write_bytes(payload)

    preview = preview_archive_file(source)
    imported = import_evidence_path(
        runtime,
        case.case_id,
        source,
        "archive_file",
    )
    result = analyze_safe_archive_inventory_scoped(
        runtime,
        case.case_id,
        evidence_id=imported.evidence_id,
    )

    assert preview["format"] == "zip"
    assert preview["binary"] is True
    assert preview["members_inventory_performed"] is False
    assert imported.detected_format == "zip"
    assert imported.ioc_summary == {
        "ipv4": [],
        "domain": [],
        "url": [],
        "hash": [],
        "email": [],
    }
    assert result["archive"]["verified_sha256"] == sha256(payload).hexdigest()
    assert "synthetic-log-line" not in str(result)

    stored = runtime.abs_from_rel(imported.stored_rel_path)
    stored.write_bytes(payload + b"tamper")
    with pytest.raises(SafeArchiveInventoryError) as raised:
        analyze_safe_archive_inventory_scoped(
            runtime,
            case.case_id,
            evidence_id=imported.evidence_id,
        )
    assert raised.value.code == "archive_evidence_integrity_invalid"
