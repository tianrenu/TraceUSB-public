from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from threading import Event
from typing import Any

import pytest

from app.core.paths import RuntimePaths
from app.services.bounded_process import BoundedProcessResult
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.registry_hive_analysis import (
    RegistryHiveAnalysisError,
    RegistryHiveEvidenceInvalid,
    RegistryHiveOutputInvalid,
    analyze_registry_hive_scoped,
    build_registry_hive_environment,
    build_registry_hive_invocation,
    canonical_registry_key_paths,
    parse_registry_hive_engine_output,
    preview_registry_hive,
)
from app.services.registry_hive_profile import (
    REGISTRY_HIVE_HELPER_SHA256,
    REGISTRY_HIVE_TIMEOUT_SECONDS,
)
from app.services.registry_toolpack import RegistryToolPack


CASE_ID = "CASE-20260730-REGISTRY-HIVE"


def _registry_header(
    *,
    sequence1: int = 7,
    sequence2: int = 7,
    valid_checksum: bool = True,
) -> bytes:
    header = bytearray(4096)
    header[0:4] = b"regf"
    struct.pack_into("<I", header, 0x4, sequence1)
    struct.pack_into("<I", header, 0x8, sequence2)
    struct.pack_into("<Q", header, 0xC, 0)
    struct.pack_into("<I", header, 0x14, 1)
    struct.pack_into("<I", header, 0x18, 5)
    struct.pack_into("<I", header, 0x1C, 0)
    struct.pack_into("<I", header, 0x20, 1)
    struct.pack_into("<I", header, 0x28, 4096)
    name = r"\??\C:\Users\Default\NTUSER.DAT".encode("utf-16le")
    header[0x30 : 0x30 + min(len(name), 128)] = name[:128]
    checksum = 0
    for offset in range(0, 0x1FC, 4):
        checksum ^= struct.unpack_from("<I", header, offset)[0]
    if checksum == 0:
        checksum = 1
    elif checksum == 0xFFFFFFFF:
        checksum = 0xFFFFFFFE
    struct.pack_into("<I", header, 0x1FC, checksum if valid_checksum else checksum ^ 1)
    return bytes(header)


def _value(
    name: str,
    *,
    type_code: int,
    type_name: str,
    kind: str,
    data: Any,
    data_length: int,
    data_sha256: str | None = None,
    truncated: bool = False,
) -> dict[str, Any]:
    return {
        "name": name,
        "name_truncated": False,
        "type_code": type_code,
        "type_name": type_name,
        "kind": kind,
        "data": data,
        "data_length": data_length,
        "data_sha256": data_sha256,
        "truncated": truncated,
    }


def _engine_payload(**overrides: Any) -> bytes:
    payload: dict[str, Any] = {
        "schema_version": "traceusb.registry_hive_engine.v1",
        "engine_name": "python-registry",
        "engine_commit": "e649a288b8c62e341eee4a6b95a1337a41c1c163",
        "status": "completed",
        "error_code": None,
        "observed_at": "2026-07-30T01:02:03Z",
        "transaction_logs_applied": False,
        "hive": {
            "hive_type": "ntuser.dat",
            "format_major": 1,
            "format_minor": 5,
            "primary_file": True,
            "sequence1": 7,
            "sequence2": 7,
            "sequence_numbers_match": True,
            "checksum_valid": True,
            "recovery_required_header": False,
            "recovery_required_data": False,
            "base_hive_may_be_stale_or_inconsistent": False,
            "modification_time_utc": "1601-01-01T00:00:00Z",
        },
        "keys": [
            {
                "requested_path": "@ROOT",
                "found": True,
                "last_write_time_utc": "2026-07-29T12:00:00Z",
                "total_subkey_count": 2,
                "returned_subkey_count": 2,
                "subkeys_truncated": False,
                "direct_subkeys": ["Environment", "Software"],
                "total_value_count": 0,
                "returned_value_count": 0,
                "values_truncated": False,
                "values": [],
            },
            {
                "requested_path": r"Software\Microsoft\Windows\CurrentVersion\Run",
                "found": True,
                "last_write_time_utc": "2026-07-29T12:01:00Z",
                "total_subkey_count": 0,
                "returned_subkey_count": 0,
                "subkeys_truncated": False,
                "direct_subkeys": [],
                "total_value_count": 3,
                "returned_value_count": 3,
                "values_truncated": False,
                "values": [
                    _value(
                        "Blob",
                        type_code=3,
                        type_name="RegBin",
                        kind="binary",
                        data=None,
                        data_length=4,
                        data_sha256=sha256(b"\x00\x01\x02\x03").hexdigest(),
                    ),
                    _value(
                        "Retry",
                        type_code=4,
                        type_name="RegDWord",
                        kind="integer",
                        data=3,
                        data_length=4,
                    ),
                    _value(
                        "Updater",
                        type_code=1,
                        type_name="RegSZ",
                        kind="string",
                        data=r"C:\ProgramData\updater.exe --server c2.example.test",
                        data_length=110,
                    ),
                ],
            },
            {
                "requested_path": r"Software\Missing",
                "found": False,
                "last_write_time_utc": None,
                "total_subkey_count": 0,
                "returned_subkey_count": 0,
                "subkeys_truncated": False,
                "direct_subkeys": [],
                "total_value_count": 0,
                "returned_value_count": 0,
                "values_truncated": False,
                "values": [],
            },
        ],
        "totals": {
            "requested_key_count": 3,
            "found_key_count": 2,
            "returned_value_count": 3,
        },
        "truncation": {"subkeys": False, "values": False},
    }
    payload.update(overrides)
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def _failure_payload(error_code: str = "registry_hive_parse_failed") -> bytes:
    return json.dumps(
        {
            "schema_version": "traceusb.registry_hive_engine.v1",
            "engine_name": "python-registry",
            "engine_commit": "e649a288b8c62e341eee4a6b95a1337a41c1c163",
            "status": "parse_failed",
            "error_code": error_code,
            "observed_at": "2026-07-30T01:02:03Z",
            "transaction_logs_applied": False,
            "hive": None,
            "keys": [],
            "totals": {
                "requested_key_count": 0,
                "found_key_count": 0,
                "returned_value_count": 0,
            },
            "truncation": {"subkeys": False, "values": False},
        },
        separators=(",", ":"),
    ).encode("utf-8")


def _process_result(
    *,
    stdout: bytes | None = None,
    stderr: bytes = b"",
    return_code: int = 0,
    cancelled: bool = False,
    timed_out: bool = False,
    memory_limit_exceeded: bool = False,
    stdout_limit_exceeded: bool = False,
) -> BoundedProcessResult:
    value = _engine_payload() if stdout is None else stdout
    return BoundedProcessResult(
        pid=4321,
        return_code=return_code,
        stdout=value,
        stderr=stderr,
        stdout_bytes_observed=len(value),
        stderr_bytes_observed=len(stderr),
        peak_private_commit_bytes=32 * 1024 * 1024,
        elapsed_seconds=0.25,
        cancelled=cancelled,
        timed_out=timed_out,
        memory_limit_exceeded=memory_limit_exceeded,
        stdout_limit_exceeded=stdout_limit_exceeded,
        stderr_limit_exceeded=False,
        stdout_line_limit_exceeded=False,
        job_object_used=True,
    )


def _runtime_with_evidence(
    tmp_path: Path,
    *,
    source_type: str = "registry_hive",
    payload: bytes | None = None,
) -> tuple[RuntimePaths, Any]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "Registry", "Synthetic lab")
    source = tmp_path / "NTUSER.DAT"
    source.write_bytes(payload if payload is not None else _registry_header())
    imported = import_evidence_path(runtime, CASE_ID, source, source_type)
    return runtime, imported


def _toolpack(tmp_path: Path) -> RegistryToolPack:
    root = (tmp_path / "pack").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return RegistryToolPack(
        root=root,
        commit="e649a288b8c62e341eee4a6b95a1337a41c1c163",
        file_count=5,
        total_bytes=106_122,
        files_manifest_sha256="1" * 64,
        lock_sha256="2" * 64,
    )


def test_registry_key_paths_require_explicit_canonical_exact_scope() -> None:
    assert canonical_registry_key_paths(
        ["@ROOT", r"Software\Microsoft\Windows\CurrentVersion\Run"]
    ) == ("@ROOT", r"Software\Microsoft\Windows\CurrentVersion\Run")

    invalid = [
        [],
        ["ROOT"],
        [r"\Software"],
        ["Software\\"],
        [r"Software\\Run"],
        ["Software/Run"],
        [r"Software\..\Run"],
        ["Software\x00Run"],
        ["Software", "software"],
        ["x" * 513],
        ["a"] * 9,
    ]
    for value in invalid:
        with pytest.raises(ValueError):
            canonical_registry_key_paths(value)


def test_registry_preview_is_binary_safe_and_exposes_recovery_warning(
    tmp_path: Path,
) -> None:
    clean = tmp_path / "clean.dat"
    clean.write_bytes(_registry_header())
    preview = preview_registry_hive(clean)
    assert preview["format"] == "registry_hive"
    assert preview["binary"] is True
    assert preview["header_valid"] is True
    assert preview["sequence_numbers_match"] is True
    assert preview["checksum_valid"] is True
    assert preview["recovery_required"] is False
    assert preview["transaction_logs_applied"] is False
    assert "key/value analysis has not run" in preview["message"]

    dirty = tmp_path / "dirty.dat"
    dirty.write_bytes(_registry_header(sequence1=8, sequence2=7))
    dirty_preview = preview_registry_hive(dirty)
    assert dirty_preview["header_valid"] is True
    assert dirty_preview["sequence_numbers_match"] is False
    assert dirty_preview["recovery_required"] is True
    assert dirty_preview["base_hive_may_be_stale_or_inconsistent"] is True


def test_registry_engine_parser_accepts_bounded_values_and_rejects_drift() -> None:
    parsed = parse_registry_hive_engine_output(_engine_payload())
    assert parsed["hive"]["hive_type"] == "ntuser.dat"
    assert parsed["keys"][1]["values"][2]["kind"] == "string"
    assert parsed["keys"][1]["values"][0]["data"] is None

    invalid = [
        b"",
        b"[]",
        b'{"schema_version":"traceusb.registry_hive_engine.v1"}',
        _engine_payload(extra=True),
        _engine_payload(engine_name="other"),
        _engine_payload(status="unknown"),
        _engine_payload(transaction_logs_applied=True),
        _failure_payload("wrong_code"),
        b"\xff",
    ]
    for payload in invalid:
        with pytest.raises(RegistryHiveOutputInvalid):
            parse_registry_hive_engine_output(payload)

    duplicate = _engine_payload().replace(
        b'"engine_name":"python-registry",',
        b'"engine_name":"python-registry","engine_name":"python-registry",',
        1,
    )
    with pytest.raises(RegistryHiveOutputInvalid):
        parse_registry_hive_engine_output(duplicate)


def test_registry_invocation_and_environment_are_isolated(tmp_path: Path) -> None:
    python = Path(sys.executable).resolve()
    helper = (tmp_path / "helper.py").resolve()
    pack = (tmp_path / "pack").resolve()
    hive = (tmp_path / "case" / "NTUSER.DAT").resolve()
    request = (tmp_path / "request.json").resolve()

    assert build_registry_hive_invocation(
        python,
        helper_path=helper,
        pack_root=pack,
        evidence_path=hive,
        request_path=request,
    ) == [
        str(python),
        "-I",
        "-S",
        str(helper),
        "--pack-root",
        str(pack),
        "--hive",
        str(hive),
        "--request",
        str(request),
    ]
    environment = build_registry_hive_environment(
        python,
        tmp_path,
        {
            "SystemRoot": r"C:\Windows",
            "WINDIR": r"C:\Windows",
            "COMSPEC": r"C:\Windows\System32\cmd.exe",
            "PATHEXT": ".EXE",
            "PROCESSOR_ARCHITECTURE": "AMD64",
            "NUMBER_OF_PROCESSORS": "8",
            "MiniMax_API_KEY": "never-copy",
            "PYTHONPATH": r"C:\sensitive",
            "USERPROFILE": r"C:\Users\Sensitive",
        },
    )
    assert environment["TEMP"] == str(tmp_path / "temp")
    assert environment["TMP"] == environment["TEMP"]
    assert "MiniMax_API_KEY" not in environment
    assert "PYTHONPATH" not in environment
    assert "USERPROFILE" not in environment
    assert "never-copy" not in str(environment)


def test_scoped_registry_analysis_projects_key_value_ioc_and_cleans_scratch(
    tmp_path: Path,
) -> None:
    runtime, imported = _runtime_with_evidence(tmp_path)
    pack = _toolpack(tmp_path)
    cancellation = Event()
    captured: dict[str, Any] = {}

    def runner(invocation, **kwargs):
        captured["invocation"] = list(invocation)
        captured.update(kwargs)
        helper = Path(invocation[3])
        assert sha256(helper.read_bytes()).hexdigest() == (
            REGISTRY_HIVE_HELPER_SHA256
        )
        request = json.loads(Path(invocation[-1]).read_text(encoding="utf-8"))
        assert request["key_paths"] == [
            "@ROOT",
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            r"Software\Missing",
        ]
        return _process_result()

    result = analyze_registry_hive_scoped(
        runtime,
        CASE_ID,
        evidence_id=imported.evidence_id,
        key_paths=(
            "@ROOT",
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            r"Software\Missing",
        ),
        source_tool_call_id="TC-REG-1",
        cancellation=cancellation,
        process_runner=runner,
        python_resolver=lambda _runtime: Path(sys.executable).resolve(),
        toolpack_resolver=lambda _runtime: pack,
    )

    assert result["schema_version"] == "traceusb.registry_hive_analysis.v1"
    assert result["requested_evidence_ids"] == [imported.evidence_id]
    assert result["consumed_evidence_ids"] == [imported.evidence_id]
    assert result["hive"]["hive_type"] == "ntuser.dat"
    assert result["keys"][2]["found"] is False
    assert result["keys"][1]["values"][0]["data_sha256"] == sha256(
        b"\x00\x01\x02\x03"
    ).hexdigest()
    assert {
        (item["kind"], item["value"], item["key_path"], item["value_name"])
        for item in result["ioc_candidates"]
    } == {
        (
            "domain",
            "c2.example.test",
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            "Updater",
        )
    }
    assert result["coverage"]["source_tool_call_id"] == "TC-REG-1"
    assert result["coverage"]["transaction_logs_applied"] is False
    assert result["captured_stdout_bytes"] == len(_engine_payload())
    assert result["captured_stderr_bytes"] == 0
    assert result["peak_private_commit_bytes"] == 32 * 1024 * 1024
    assert result["confirmed_fact"] is False
    assert result["persistence_confirmed"] is False
    assert result["raw_binary_values_not_returned"] is True
    assert captured["cancellation"] is cancellation
    assert captured["limits"].timeout_seconds == REGISTRY_HIVE_TIMEOUT_SECONDS
    assert not (runtime.traceusb_home / "_rt" / "registry-hive").exists()


def test_scoped_registry_analysis_maps_parse_timeout_memory_and_tamper(
    tmp_path: Path,
) -> None:
    runtime, imported = _runtime_with_evidence(tmp_path)
    pack = _toolpack(tmp_path)
    common = {
        "runtime": runtime,
        "case_id": CASE_ID,
        "evidence_id": imported.evidence_id,
        "key_paths": ("@ROOT",),
        "python_resolver": lambda _runtime: Path(sys.executable).resolve(),
        "toolpack_resolver": lambda _runtime: pack,
    }

    with pytest.raises(RegistryHiveAnalysisError) as parsed:
        analyze_registry_hive_scoped(
            **common,
            process_runner=lambda *_args, **_kwargs: _process_result(
                stdout=_failure_payload()
            ),
        )
    assert parsed.value.code == "registry_hive_parse_failed"

    with pytest.raises(RegistryHiveAnalysisError) as timed:
        analyze_registry_hive_scoped(
            **common,
            process_runner=lambda *_args, **_kwargs: _process_result(
                stdout=b"",
                return_code=1,
                timed_out=True,
            ),
        )
    assert timed.value.code == "registry_hive_timed_out"

    with pytest.raises(RegistryHiveAnalysisError) as memory:
        analyze_registry_hive_scoped(
            **common,
            process_runner=lambda *_args, **_kwargs: _process_result(
                stdout=b"",
                return_code=1,
                memory_limit_exceeded=True,
            ),
        )
    assert memory.value.code == "registry_hive_memory_limit_exceeded"

    evidence_path = runtime.abs_from_rel(imported.stored_rel_path)

    def mutate(*_args, **_kwargs):
        with evidence_path.open("r+b") as stream:
            stream.seek(-1, 2)
            stream.write(b"x")
        return _process_result()

    with pytest.raises(RegistryHiveEvidenceInvalid) as changed:
        analyze_registry_hive_scoped(**common, process_runner=mutate)
    assert changed.value.code == "registry_hive_evidence_changed"
