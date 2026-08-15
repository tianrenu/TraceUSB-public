from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import struct
from threading import Event
from typing import Any
import zlib

import pytest

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.command_process import CommandProcessResult
from app.services.image_ocr_analysis import (
    ImageOcrAnalysisError,
    ImageOcrEvidenceInvalid,
    ImageOcrOutputInvalid,
    analyze_image_ocr_scoped,
    build_image_ocr_environment,
    build_image_ocr_invocation,
    inspect_supported_image_header,
    parse_image_ocr_engine_output,
    preview_image_file,
)
from app.services.image_ocr_profile import (
    IMAGE_OCR_MAX_OUTPUT_BYTES,
    IMAGE_OCR_SCRIPT_SHA256,
    IMAGE_OCR_TIMEOUT_SECONDS,
)
from app.services.log_import import import_evidence_path


CASE_ID = "CASE-20260730-IMAGE-OCR"
OTHER_CASE_ID = "CASE-20260730-IMAGE-OCR-OTHER"


def _png_bytes(
    *,
    width: int = 1200,
    height: int = 360,
    pixel: bytes = b"\xff\xff\xff",
) -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    row = b"\x00" + pixel * width
    return (
        signature
        + chunk(b"IHDR", ihdr_data)
        + chunk(b"IDAT", zlib.compress(row * height))
        + chunk(b"IEND", b"")
    )


def _png_header(*, width: int, height: int) -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return signature + struct.pack(">I", 13) + b"IHDR" + ihdr_data


def _jpeg_header(*, width: int = 640, height: int = 480) -> bytes:
    # Harmless bounded header fixture; full JPEG decoding is not needed here.
    return (
        b"\xff\xd8"
        + b"\xff\xe0\x00\x04JF"
        + b"\xff\xc0\x00\x11\x08"
        + height.to_bytes(2, "big")
        + width.to_bytes(2, "big")
        + b"\x03\x01\x11\x00\x02\x11\x00\x03\x11\x00"
        + b"\xff\xd9"
    )


def _region(
    x: int = 40,
    y: int = 50,
    width: int = 500,
    height: int = 40,
) -> dict[str, int]:
    return {"x": x, "y": y, "width": width, "height": height}


def _engine_payload(**overrides: Any) -> bytes:
    text = "TraceUSB IOC 203.0.113.23 c2.example.test"
    payload: dict[str, Any] = {
        "schema_version": "traceusb.image_ocr_engine.v1",
        "engine_name": "windows_media_ocr",
        "status": "completed",
        "error_code": None,
        "powershell_version": "5.1.26100.7462",
        "observed_at": "2026-07-30T01:02:03.4567890Z",
        "recognizer_language": "zh-Hans-CN",
        "available_recognizer_languages": ["zh-Hans-CN"],
        "max_image_dimension": 10_000,
        "image": {
            "format": "png",
            "width": 1200,
            "height": 360,
            "pixel_count": 432_000,
        },
        "text": text,
        "text_angle_degrees": 0,
        "total_text_character_count": len(text),
        "total_line_count": 1,
        "returned_line_count": 1,
        "total_word_count": 4,
        "returned_word_count": 4,
        "lines": [
            {
                "line_index": 0,
                "text": text,
                "text_truncated": False,
                "region": _region(),
                "words": [
                    {
                        "word_index": 0,
                        "text": "TraceUSB",
                        "region": _region(40, 50, 120, 40),
                    },
                    {
                        "word_index": 1,
                        "text": "IOC",
                        "region": _region(170, 50, 50, 40),
                    },
                    {
                        "word_index": 2,
                        "text": "203.0.113.23",
                        "region": _region(230, 50, 150, 40),
                    },
                    {
                        "word_index": 3,
                        "text": "c2.example.test",
                        "region": _region(390, 50, 150, 40),
                    },
                ],
            }
        ],
        "truncation": {"text": False, "lines": False, "words": False},
    }
    payload.update(overrides)
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def _failure_payload(
    status: str,
    error_code: str,
    *,
    max_image_dimension: int = 10_000,
    available_languages: list[str] | None = None,
    **overrides: Any,
) -> bytes:
    payload: dict[str, Any] = {
        "schema_version": "traceusb.image_ocr_engine.v1",
        "engine_name": "windows_media_ocr",
        "status": status,
        "error_code": error_code,
        "powershell_version": "5.1.26100.7462",
        "observed_at": "2026-07-30T01:02:03Z",
        "recognizer_language": None,
        "available_recognizer_languages": available_languages or [],
        "max_image_dimension": max_image_dimension,
        "image": None,
        "text": None,
        "text_angle_degrees": None,
        "total_text_character_count": 0,
        "total_line_count": 0,
        "returned_line_count": 0,
        "total_word_count": 0,
        "returned_word_count": 0,
        "lines": [],
        "truncation": {"text": False, "lines": False, "words": False},
    }
    payload.update(overrides)
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def _process_result(
    *,
    stdout: bytes | None = None,
    stderr: bytes = b"",
    return_code: int = 0,
    cancelled: bool = False,
    timed_out: bool = False,
    job_object_used: bool = True,
) -> CommandProcessResult:
    return CommandProcessResult(
        pid=4321,
        return_code=return_code,
        stdout=_engine_payload() if stdout is None else stdout,
        stderr=stderr,
        cancelled=cancelled,
        timed_out=timed_out,
        job_object_used=job_object_used,
    )


def _runtime_with_evidence(
    tmp_path: Path,
    *,
    case_id: str = CASE_ID,
    source_type: str = "image_file",
    payload: bytes | None = None,
) -> tuple[RuntimePaths, Any, Path]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, case_id, "OCR", "Synthetic lab")
    source = tmp_path / f"{case_id}.png"
    source.write_bytes(payload if payload is not None else _png_bytes())
    imported = import_evidence_path(
        runtime,
        case_id,
        source,
        source_type,
    )
    return runtime, imported, source


def _fake_powershell(tmp_path: Path) -> Path:
    return (
        tmp_path
        / "Windows"
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    ).resolve()


def test_preview_and_header_parser_are_binary_safe_for_png_and_jpeg(
    tmp_path: Path,
) -> None:
    png = tmp_path / "screen.bin"
    png.write_bytes(_png_bytes(width=1200, height=360))
    preview = preview_image_file(png)
    assert preview == {
        "format": "png",
        "binary": True,
        "size": png.stat().st_size,
        "leading_magic_hex": png.read_bytes()[:16].hex(),
        "header_valid": True,
        "width": 1200,
        "height": 360,
        "pixel_count": 432_000,
        "message": (
            "Raw image Evidence; OCR has not run, image text is not yet an "
            "observation, and no IOC or incident fact has been confirmed."
        ),
    }

    jpeg = tmp_path / "photo.bin"
    jpeg.write_bytes(_jpeg_header(width=640, height=480))
    with jpeg.open("rb") as stream:
        assert inspect_supported_image_header(
            stream,
            jpeg.stat().st_size,
        ) == {
            "format": "jpeg",
            "width": 640,
            "height": 480,
            "pixel_count": 307_200,
        }


@pytest.mark.parametrize(
    ("payload", "expected_code"),
    [
        (b"not-an-image", "image_ocr_format_unsupported"),
        (b"\x89PNG\r\n\x1a\nbroken", "image_ocr_image_invalid"),
        (_png_header(width=10_001, height=1), "image_ocr_resource_limit"),
        (_png_header(width=10_000, height=5_000), "image_ocr_resource_limit"),
        (_jpeg_header(width=0, height=10), "image_ocr_resource_limit"),
    ],
)
def test_header_parser_rejects_format_malformed_and_resource_drift(
    tmp_path: Path,
    payload: bytes,
    expected_code: str,
) -> None:
    source = tmp_path / "image.bin"
    source.write_bytes(payload)
    with source.open("rb") as stream:
        with pytest.raises(ImageOcrEvidenceInvalid) as captured:
            inspect_supported_image_header(stream, len(payload))
    assert captured.value.code == expected_code


def test_parser_accepts_multilingual_text_regions_and_normalizes_numbers() -> None:
    parsed = parse_image_ocr_engine_output(_engine_payload())

    assert parsed["status"] == "completed"
    assert parsed["observed_at"] == "2026-07-30T01:02:03.456789+00:00"
    assert parsed["recognizer_language"] == "zh-Hans-CN"
    assert parsed["image"] == {
        "format": "png",
        "width": 1200,
        "height": 360,
        "pixel_count": 432_000,
    }
    assert parsed["lines"][0]["region"] == {
        "x": 40.0,
        "y": 50.0,
        "width": 500.0,
        "height": 40.0,
    }
    assert parsed["lines"][0]["words"][2]["text"] == "203.0.113.23"


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"[]",
        b'{"schema_version":"traceusb.image_ocr_engine.v1"}',
        _engine_payload(extra="forbidden"),
        _engine_payload(schema_version="traceusb.other"),
        _engine_payload(engine_name="other"),
        _engine_payload(status="unknown"),
        _engine_payload(error_code="unexpected"),
        _engine_payload(powershell_version="5"),
        _engine_payload(observed_at="2026-07-30T01:02:03+08:00"),
        _engine_payload(recognizer_language="not_a_tag"),
        _engine_payload(available_recognizer_languages=["en-US"]),
        _engine_payload(max_image_dimension=True),
        _engine_payload(text_angle_degrees=float("nan")),
        _engine_payload(returned_line_count=2),
        _engine_payload(returned_word_count=3),
        _engine_payload(total_text_character_count=1),
        _engine_payload(truncation={"text": True, "lines": False, "words": False}),
        b"\xff",
    ],
)
def test_parser_rejects_root_identity_type_count_and_encoding_drift(
    payload: bytes,
) -> None:
    with pytest.raises(ImageOcrOutputInvalid):
        parse_image_ocr_engine_output(payload)


def test_parser_rejects_duplicate_json_keys_at_root_and_region() -> None:
    root_duplicate = (
        b'{"schema_version":"traceusb.image_ocr_engine.v1",'
        b'"schema_version":"traceusb.image_ocr_engine.v1"}'
    )
    region_duplicate = _engine_payload().replace(
        b'"x":40,',
        b'"x":40,"x":41,',
        1,
    )

    with pytest.raises(ImageOcrOutputInvalid):
        parse_image_ocr_engine_output(root_duplicate)
    with pytest.raises(ImageOcrOutputInvalid):
        parse_image_ocr_engine_output(region_duplicate)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload["image"].update(width=1201),
        lambda payload: payload["image"].update(pixel_count=1),
        lambda payload: payload["lines"][0].update(line_index=1),
        lambda payload: payload["lines"][0].update(unknown=True),
        lambda payload: payload["lines"][0]["region"].update(x=-1),
        lambda payload: payload["lines"][0]["region"].update(width=2000),
        lambda payload: payload["lines"][0]["words"][0].update(word_index=1),
        lambda payload: payload["lines"][0]["words"][0].update(text="\x00"),
        lambda payload: payload["lines"][0].update(
            text="x" * 1998,
            text_truncated=True,
        ),
    ],
)
def test_parser_rejects_image_line_word_and_region_schema_drift(
    mutate,
) -> None:
    payload = json.loads(_engine_payload())
    mutate(payload)
    encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")

    with pytest.raises(ImageOcrOutputInvalid):
        parse_image_ocr_engine_output(encoded)


@pytest.mark.parametrize(
    ("status", "error_code", "max_dimension"),
    [
        ("engine_unavailable", "image_ocr_engine_unavailable", 0),
        ("language_unavailable", "image_ocr_language_unavailable", 10_000),
        ("decode_failed", "image_ocr_decode_failed", 10_000),
        ("decode_failed", "image_ocr_format_unsupported", 10_000),
        ("resource_limit", "image_ocr_resource_limit", 10_000),
        ("recognize_failed", "image_ocr_recognize_failed", 10_000),
    ],
)
def test_parser_accepts_strict_empty_capability_failures(
    status: str,
    error_code: str,
    max_dimension: int,
) -> None:
    parsed = parse_image_ocr_engine_output(
        _failure_payload(
            status,
            error_code,
            max_image_dimension=max_dimension,
        )
    )
    assert parsed["status"] == status
    assert parsed["error_code"] == error_code
    assert parsed["lines"] == []


@pytest.mark.parametrize(
    "override",
    [
        {"text": "partial"},
        {"lines": [{"line_index": 0}]},
        {"total_line_count": True},
        {"truncation": {"text": 0, "lines": False, "words": False}},
    ],
)
def test_parser_rejects_partial_or_loosely_typed_failure_output(
    override: dict[str, Any],
) -> None:
    with pytest.raises(ImageOcrOutputInvalid):
        parse_image_ocr_engine_output(
            _failure_payload(
                "language_unavailable",
                "image_ocr_language_unavailable",
                **override,
            )
        )


def test_invocation_and_environment_are_fixed_and_secret_minimal(
    tmp_path: Path,
) -> None:
    powershell = _fake_powershell(tmp_path)
    script = (tmp_path / "scratch" / "ocr.ps1").resolve()
    evidence = (tmp_path / "case" / "screen.png").resolve()
    environment = build_image_ocr_environment(
        powershell,
        tmp_path / "scratch",
        {
            "SystemRoot": str(tmp_path / "Windows"),
            "WINDIR": str(tmp_path / "Windows"),
            "COMSPEC": "cmd.exe",
            "PATHEXT": ".EXE",
            "PROCESSOR_ARCHITECTURE": "AMD64",
            "NUMBER_OF_PROCESSORS": "8",
            "MiniMax_API_KEY": "never-copy-me",
            "OPENAI_API_KEY": "never-copy-me-either",
            "USERPROFILE": "C:\\Sensitive\\Profile",
            "PSModulePath": "C:\\Sensitive\\Modules",
        },
    )
    assert build_image_ocr_invocation(
        powershell,
        script_path=script,
        evidence_path=evidence,
    ) == [
        str(powershell),
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-TargetPath",
        str(evidence),
    ]
    assert environment["TEMP"] == str(tmp_path / "scratch" / "temp")
    assert environment["TMP"] == environment["TEMP"]
    assert "MiniMax_API_KEY" not in environment
    assert "OPENAI_API_KEY" not in environment
    assert "USERPROFILE" not in environment
    assert "PSModulePath" not in environment
    assert "never-copy-me" not in str(environment)


def test_scoped_analysis_verifies_evidence_projects_text_iocs_and_cleans_scratch(
    tmp_path: Path,
) -> None:
    runtime, imported, source = _runtime_with_evidence(tmp_path)
    cancellation = Event()
    captured: dict[str, Any] = {}

    def runner(invocation, **kwargs):
        captured["invocation"] = list(invocation)
        captured.update(kwargs)
        script_path = Path(invocation[-3])
        assert sha256(script_path.read_bytes()).hexdigest() == (
            IMAGE_OCR_SCRIPT_SHA256
        )
        assert Path(invocation[-1]) == runtime.abs_from_rel(
            imported.stored_rel_path
        )
        return _process_result()

    result = analyze_image_ocr_scoped(
        runtime,
        CASE_ID,
        evidence_id=imported.evidence_id,
        source_tool_call_id="TC-OCR-1",
        cancellation=cancellation,
        process_runner=runner,
        powershell_resolver=lambda: _fake_powershell(tmp_path),
    )

    assert result["schema_version"] == "traceusb.image_ocr_analysis.v1"
    assert result["requested_evidence_ids"] == [imported.evidence_id]
    assert result["consumed_evidence_ids"] == [imported.evidence_id]
    assert result["source"]["sha256"] == imported.sha256
    assert result["image"]["format"] == "png"
    assert result["text_chunks"] == [
        "TraceUSB IOC 203.0.113.23 c2.example.test"
    ]
    assert result["text_observed"] is True
    assert result["line_count"] == 1
    assert result["word_count"] == 4
    assert {
        (item["kind"], item["value"], item["line_index"])
        for item in result["ioc_candidates"]
    } == {
        ("ipv4", "203.0.113.23", 0),
        ("domain", "c2.example.test", 0),
    }
    assert all(
        item["region"] == result["lines"][0]["region"]
        for item in result["ioc_candidates"]
    )
    assert result["coverage"]["source_tool_call_id"] == "TC-OCR-1"
    assert result["coverage"]["network_used"] is False
    assert result["advisory_only"] is True
    assert result["confirmed_fact"] is False
    assert result["malware_confirmed"] is False
    assert result["ocr_text_is_not_original_image_fact"] is True
    assert result["raw_image_not_returned"] is True
    assert captured["timeout_seconds"] == IMAGE_OCR_TIMEOUT_SECONDS
    assert captured["cancellation"] is cancellation
    assert captured["cwd"].parent == runtime.traceusb_home / "_rt"
    assert captured["environment"]["TEMP"].startswith(str(captured["cwd"]))
    assert str(source) not in str(result)
    assert str(runtime.traceusb_home) not in str(result)
    assert not (runtime.traceusb_home / "_rt").exists()


@pytest.mark.parametrize(
    ("source_type", "case_id", "tamper", "expected_code"),
    [
        ("file_sample", CASE_ID, False, "image_ocr_source_type_invalid"),
        ("image_file", OTHER_CASE_ID, False, "image_ocr_evidence_invalid"),
        ("image_file", CASE_ID, True, "image_ocr_evidence_invalid"),
    ],
)
def test_scoped_analysis_rejects_source_case_and_preexisting_tamper(
    tmp_path: Path,
    source_type: str,
    case_id: str,
    tamper: bool,
    expected_code: str,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(
        tmp_path,
        source_type=source_type,
    )
    if case_id == OTHER_CASE_ID:
        create_case_workspace(runtime, case_id, "Other", "Synthetic lab")
    if tamper:
        path = runtime.abs_from_rel(imported.stored_rel_path)
        changed = bytearray(path.read_bytes())
        changed[-1] ^= 0x01
        path.write_bytes(changed)

    with pytest.raises(ImageOcrEvidenceInvalid) as captured:
        analyze_image_ocr_scoped(
            runtime,
            case_id,
            evidence_id=imported.evidence_id,
            process_runner=lambda *args, **kwargs: _process_result(),
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == expected_code
    assert not (runtime.traceusb_home / "_rt").exists()


def test_scoped_analysis_detects_same_size_change_during_process(
    tmp_path: Path,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)

    def runner(invocation, **kwargs):
        evidence_path = Path(invocation[-1])
        changed = bytearray(evidence_path.read_bytes())
        changed[-1] ^= 0x01
        evidence_path.write_bytes(changed)
        return _process_result()

    with pytest.raises(ImageOcrEvidenceInvalid) as captured:
        analyze_image_ocr_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=runner,
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == "image_ocr_evidence_changed"
    assert captured.value.stdout_bytes > 0
    assert not (runtime.traceusb_home / "_rt").exists()


def test_scoped_analysis_maps_language_capability_without_partial_text(
    tmp_path: Path,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)
    output = _failure_payload(
        "language_unavailable",
        "image_ocr_language_unavailable",
        available_languages=[],
    )

    with pytest.raises(ImageOcrAnalysisError) as captured:
        analyze_image_ocr_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=lambda *args, **kwargs: _process_result(
                stdout=output
            ),
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == "image_ocr_language_unavailable"
    assert captured.value.available_languages == []
    assert not hasattr(captured.value, "text")
    assert not (runtime.traceusb_home / "_rt").exists()


@pytest.mark.parametrize(
    ("result", "expected_type", "expected_code"),
    [
        (
            _process_result(cancelled=True),
            ImageOcrAnalysisError,
            "image_ocr_cancelled",
        ),
        (
            _process_result(timed_out=True),
            ImageOcrAnalysisError,
            "image_ocr_timed_out",
        ),
        (
            _process_result(return_code=7),
            ImageOcrAnalysisError,
            "image_ocr_process_failed",
        ),
        (
            _process_result(stderr=b"unexpected warning"),
            ImageOcrAnalysisError,
            "image_ocr_process_failed",
        ),
        (
            _process_result(stdout=b"x" * (IMAGE_OCR_MAX_OUTPUT_BYTES + 1)),
            ImageOcrOutputInvalid,
            "image_ocr_output_oversized",
        ),
        (
            _process_result(stderr=b"x" * (IMAGE_OCR_MAX_OUTPUT_BYTES + 1)),
            ImageOcrOutputInvalid,
            "image_ocr_output_oversized",
        ),
        (
            _process_result(stdout=b"\xff"),
            ImageOcrOutputInvalid,
            "image_ocr_output_invalid",
        ),
    ],
)
def test_scoped_analysis_rejects_process_and_output_failures_without_partial(
    tmp_path: Path,
    result: CommandProcessResult,
    expected_type,
    expected_code: str,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)

    with pytest.raises(expected_type) as captured:
        analyze_image_ocr_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=lambda *args, **kwargs: result,
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == expected_code
    assert not hasattr(captured.value, "lines")
    assert not (runtime.traceusb_home / "_rt").exists()


def test_scoped_analysis_rejects_engine_start_script_tamper_and_header_disagreement(
    tmp_path: Path,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)

    def start_failure(*args, **kwargs):
        raise OSError("synthetic start failure")

    with pytest.raises(ImageOcrAnalysisError) as captured:
        analyze_image_ocr_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=start_failure,
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == "image_ocr_process_start_failed"

    def tamper_script(invocation, **kwargs):
        Path(invocation[-3]).write_text(
            "Write-Output 'tampered'",
            encoding="utf-8",
        )
        return _process_result()

    with pytest.raises(ImageOcrAnalysisError) as captured:
        analyze_image_ocr_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=tamper_script,
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == "image_ocr_script_invalid"

    mismatch = json.loads(_engine_payload())
    mismatch["image"]["width"] = 1199
    mismatch["image"]["pixel_count"] = 1199 * 360
    with pytest.raises(ImageOcrOutputInvalid) as captured:
        analyze_image_ocr_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=lambda *args, **kwargs: _process_result(
                stdout=json.dumps(
                    mismatch,
                    separators=(",", ":"),
                ).encode("utf-8")
            ),
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == "image_ocr_output_invalid"
    assert not (runtime.traceusb_home / "_rt").exists()


def test_scoped_analysis_cleans_partial_scratch_creation_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)
    original_mkdir = Path.mkdir

    def fail_temp_mkdir(path: Path, *args, **kwargs):
        if path.name == "temp" and path.parent.name.startswith("image-ocr-"):
            raise OSError("synthetic scratch failure")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", fail_temp_mkdir)
    with pytest.raises(ImageOcrAnalysisError) as captured:
        analyze_image_ocr_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=lambda *args, **kwargs: _process_result(),
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == "image_ocr_scratch_failed"
    assert not (runtime.traceusb_home / "_rt").exists()
