from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from threading import Event
from typing import Any, BinaryIO, Callable, Mapping

from app.core.paths import RuntimePaths
from app.services.command_process import (
    CommandProcessResult,
    run_command_process,
)
from app.services.evidence_gate import open_verified_binary_evidence
from app.services.image_ocr_profile import (
    IMAGE_OCR_ANALYSIS_SCHEMA,
    IMAGE_OCR_ENGINE_SCHEMA,
    IMAGE_OCR_MAX_AVAILABLE_LANGUAGES,
    IMAGE_OCR_MAX_IMAGE_BYTES,
    IMAGE_OCR_MAX_IMAGE_DIMENSION,
    IMAGE_OCR_MAX_IOC_CANDIDATES,
    IMAGE_OCR_MAX_LINES,
    IMAGE_OCR_MAX_LINE_TEXT_CHARS,
    IMAGE_OCR_MAX_OUTPUT_BYTES,
    IMAGE_OCR_MAX_PIXELS,
    IMAGE_OCR_MAX_TEXT_CHARS,
    IMAGE_OCR_MAX_WORDS,
    IMAGE_OCR_MAX_WORDS_PER_LINE,
    IMAGE_OCR_MAX_WORD_TEXT_CHARS,
    IMAGE_OCR_MODEL_MAX_TEXT_CHUNKS,
    IMAGE_OCR_MODEL_TEXT_CHUNK_CHARS,
    IMAGE_OCR_POWERSHELL_SCRIPT,
    IMAGE_OCR_SCRIPT_SHA256,
    IMAGE_OCR_TIMEOUT_SECONDS,
)
from app.services.ioc import extract_iocs


IMAGE_FILE_SOURCE_TYPE = "image_file"
IMAGE_OCR_MAX_HEADER_SCAN_BYTES = 1024 * 1024

_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_POWERSHELL_VERSION_PATTERN = re.compile(r"^[0-9]+(?:\.[0-9]+){1,4}$")
_LANGUAGE_TAG_PATTERN = re.compile(
    r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$"
)
_ENGINE_STATUSES = frozenset(
    {
        "completed",
        "engine_unavailable",
        "language_unavailable",
        "decode_failed",
        "resource_limit",
        "recognize_failed",
    }
)
_STATUS_ERROR_CODES = {
    "completed": None,
    "engine_unavailable": "image_ocr_engine_unavailable",
    "language_unavailable": "image_ocr_language_unavailable",
    "decode_failed": {
        "image_ocr_format_unsupported",
        "image_ocr_decode_failed",
    },
    "resource_limit": "image_ocr_resource_limit",
    "recognize_failed": "image_ocr_recognize_failed",
}
_ENGINE_ROOT_KEYS = frozenset(
    {
        "schema_version",
        "engine_name",
        "status",
        "error_code",
        "powershell_version",
        "observed_at",
        "recognizer_language",
        "available_recognizer_languages",
        "max_image_dimension",
        "image",
        "text",
        "text_angle_degrees",
        "total_text_character_count",
        "total_line_count",
        "returned_line_count",
        "total_word_count",
        "returned_word_count",
        "lines",
        "truncation",
    }
)
_IMAGE_KEYS = frozenset({"format", "width", "height", "pixel_count"})
_TRUNCATION_KEYS = frozenset({"text", "lines", "words"})
_LINE_KEYS = frozenset(
    {"line_index", "text", "text_truncated", "region", "words"}
)
_WORD_KEYS = frozenset({"word_index", "text", "region"})
_REGION_KEYS = frozenset({"x", "y", "width", "height"})
_SYSTEM_ENV_KEYS = (
    "SystemRoot",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
)
_JPEG_SOF_MARKERS = frozenset(
    {
        0xC0,
        0xC1,
        0xC2,
        0xC3,
        0xC5,
        0xC6,
        0xC7,
        0xC9,
        0xCA,
        0xCB,
        0xCD,
        0xCE,
        0xCF,
    }
)
_IOC_KIND_ORDER = ("ipv4", "domain", "url", "hash", "email")


class ImageOcrAnalysisError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        stdout_bytes: int = 0,
        stderr_bytes: int = 0,
        available_languages: list[str] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.stdout_bytes = max(0, int(stdout_bytes))
        self.stderr_bytes = max(0, int(stderr_bytes))
        self.available_languages = list(available_languages or [])[
            :IMAGE_OCR_MAX_AVAILABLE_LANGUAGES
        ]


class ImageOcrEvidenceInvalid(ImageOcrAnalysisError):
    pass


class ImageOcrOutputInvalid(ImageOcrAnalysisError):
    pass


ProcessRunner = Callable[..., CommandProcessResult]
PowerShellResolver = Callable[..., Path]


def preview_image_file(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    size = source.stat().st_size
    with source.open("rb") as stream:
        leading = stream.read(16)
        stream.seek(0)
        try:
            image = inspect_supported_image_header(stream, size)
            header_valid = True
        except ImageOcrAnalysisError:
            image = {
                "format": _format_from_magic(leading),
                "width": None,
                "height": None,
                "pixel_count": None,
            }
            header_valid = False
    return {
        "format": image["format"],
        "binary": True,
        "size": size,
        "leading_magic_hex": leading.hex(),
        "header_valid": header_valid,
        "width": image["width"],
        "height": image["height"],
        "pixel_count": image["pixel_count"],
        "message": (
            "Raw image Evidence; OCR has not run, image text is not yet an "
            "observation, and no IOC or incident fact has been confirmed."
        ),
    }


def inspect_supported_image_header(
    stream: BinaryIO,
    size: int,
) -> dict[str, Any]:
    if size <= 0 or size > IMAGE_OCR_MAX_IMAGE_BYTES:
        raise ImageOcrEvidenceInvalid(
            "image_ocr_resource_limit",
            "Image Evidence size is outside the OCR limit.",
        )
    stream.seek(0)
    prefix = stream.read(min(size, IMAGE_OCR_MAX_HEADER_SCAN_BYTES))
    stream.seek(0)
    if prefix.startswith(b"\x89PNG\r\n\x1a\n"):
        image_format = "png"
        if (
            len(prefix) < 24
            or prefix[8:12] != b"\x00\x00\x00\r"
            or prefix[12:16] != b"IHDR"
        ):
            raise ImageOcrEvidenceInvalid(
                "image_ocr_image_invalid",
                "PNG Evidence has an invalid or missing IHDR.",
            )
        width = int.from_bytes(prefix[16:20], "big")
        height = int.from_bytes(prefix[20:24], "big")
    elif prefix.startswith(b"\xff\xd8"):
        image_format = "jpeg"
        width, height = _jpeg_dimensions(prefix)
    else:
        raise ImageOcrEvidenceInvalid(
            "image_ocr_format_unsupported",
            "Image OCR v1 only accepts PNG or JPEG Evidence.",
        )
    pixel_count = width * height
    if (
        width <= 0
        or height <= 0
        or width > IMAGE_OCR_MAX_IMAGE_DIMENSION
        or height > IMAGE_OCR_MAX_IMAGE_DIMENSION
        or pixel_count > IMAGE_OCR_MAX_PIXELS
    ):
        raise ImageOcrEvidenceInvalid(
            "image_ocr_resource_limit",
            "Image dimensions are outside the OCR resource limits.",
        )
    return {
        "format": image_format,
        "width": width,
        "height": height,
        "pixel_count": pixel_count,
    }


def analyze_image_ocr_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_id: str,
    source_tool_call_id: str | None = None,
    cancellation: Event | None = None,
    process_runner: ProcessRunner = run_command_process,
    powershell_resolver: PowerShellResolver | None = None,
) -> dict[str, Any]:
    if os.name != "nt" and powershell_resolver is None:
        raise ImageOcrAnalysisError(
            "image_ocr_host_unsupported",
            "Windows Media OCR requires a Windows host.",
        )

    scratch: Path | None = None
    runtime_root: Path | None = None
    runtime_root_created = False
    try:
        with open_verified_binary_evidence(
            runtime,
            case_id,
            evidence_id,
            deny_delete=True,
        ) as (record, evidence_file):
            if record.source_type != IMAGE_FILE_SOURCE_TYPE:
                raise ImageOcrEvidenceInvalid(
                    "image_ocr_source_type_invalid",
                    "Image OCR only accepts image_file Evidence.",
                )
            before_size = os.fstat(evidence_file.fileno()).st_size
            before_sha256 = _sha256_stream(evidence_file)
            if (
                before_size != record.size
                or before_sha256 != str(record.sha256).lower()
            ):
                raise ImageOcrEvidenceInvalid(
                    "image_ocr_evidence_invalid",
                    "Image Evidence failed pre-execution integrity verification.",
                )
            image_header = inspect_supported_image_header(
                evidence_file,
                before_size,
            )
            try:
                evidence_path = runtime.abs_from_rel(record.stored_rel_path)
            except ValueError as exc:
                raise ImageOcrEvidenceInvalid(
                    "image_ocr_evidence_invalid",
                    "Image Evidence path is invalid.",
                ) from exc

            scratch, runtime_root, runtime_root_created = _create_scratch(runtime)
            script_path = scratch / "image_ocr_analyze.ps1"
            script_path.write_text(
                IMAGE_OCR_POWERSHELL_SCRIPT,
                encoding="utf-8",
                newline="\n",
            )
            _verify_script(script_path)
            resolver = powershell_resolver or resolve_windows_powershell
            try:
                powershell_path = resolver()
            except (OSError, RuntimeError, ValueError) as exc:
                raise ImageOcrAnalysisError(
                    "image_ocr_engine_unavailable",
                    "Canonical Windows PowerShell 5.1 is unavailable.",
                ) from exc
            invocation = build_image_ocr_invocation(
                powershell_path,
                script_path=script_path,
                evidence_path=evidence_path,
            )
            environment = build_image_ocr_environment(
                powershell_path,
                scratch,
            )
            try:
                process_result = process_runner(
                    invocation,
                    cwd=scratch,
                    environment=environment,
                    timeout_seconds=IMAGE_OCR_TIMEOUT_SECONDS,
                    cancellation=cancellation,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                raise ImageOcrAnalysisError(
                    "image_ocr_process_start_failed",
                    "The server-owned OCR engine could not start.",
                ) from exc

            _verify_script(script_path)
            _raise_for_process_result(process_result)
            parsed = parse_image_ocr_engine_output(process_result.stdout)

            after_size = os.fstat(evidence_file.fileno()).st_size
            after_sha256 = _sha256_stream(evidence_file)
            if after_size != before_size or after_sha256 != before_sha256:
                raise ImageOcrEvidenceInvalid(
                    "image_ocr_evidence_changed",
                    "Image Evidence changed during OCR analysis.",
                    stdout_bytes=len(process_result.stdout),
                    stderr_bytes=len(process_result.stderr),
                )

            if parsed["status"] != "completed":
                raise ImageOcrAnalysisError(
                    str(parsed["error_code"]),
                    "Windows Media OCR returned a controlled capability failure.",
                    stdout_bytes=len(process_result.stdout),
                    stderr_bytes=len(process_result.stderr),
                    available_languages=parsed[
                        "available_recognizer_languages"
                    ],
                )
            if parsed["image"] != image_header:
                raise ImageOcrOutputInvalid(
                    "image_ocr_output_invalid",
                    "OCR engine image metadata disagrees with the verified header.",
                    stdout_bytes=len(process_result.stdout),
                    stderr_bytes=len(process_result.stderr),
                )
            return _project_analysis(
                parsed,
                evidence_id=evidence_id,
                evidence_size=before_size,
                evidence_sha256=before_sha256,
                source_tool_call_id=source_tool_call_id,
                process_result=process_result,
            )
    except ValueError as exc:
        raise ImageOcrEvidenceInvalid(
            "image_ocr_evidence_invalid",
            "Image Evidence failed the current-Case integrity gate.",
        ) from exc
    finally:
        if scratch is not None and runtime_root is not None:
            _remove_owned_scratch(
                scratch,
                runtime_root,
                remove_runtime_root=runtime_root_created,
            )


def parse_image_ocr_engine_output(value: bytes) -> dict[str, Any]:
    if not value or len(value) > IMAGE_OCR_MAX_OUTPUT_BYTES:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR engine output size is invalid.",
            stdout_bytes=len(value),
        )
    try:
        text = value.decode("utf-8", errors="strict")
        payload = json.loads(text, object_pairs_hook=_unique_json_object)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR engine output is not strict UTF-8 JSON.",
            stdout_bytes=len(value),
        ) from exc
    if type(payload) is not dict or set(payload) != _ENGINE_ROOT_KEYS:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR engine root schema is invalid.",
            stdout_bytes=len(value),
        )
    if (
        payload["schema_version"] != IMAGE_OCR_ENGINE_SCHEMA
        or payload["engine_name"] != "windows_media_ocr"
    ):
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR engine identity is invalid.",
            stdout_bytes=len(value),
        )
    status = _identifier(payload["status"], 64, "status")
    if status not in _ENGINE_STATUSES:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR engine status is invalid.",
            stdout_bytes=len(value),
        )
    error_code = payload["error_code"]
    expected_error = _STATUS_ERROR_CODES[status]
    if isinstance(expected_error, set):
        if error_code not in expected_error:
            _raise_output("OCR engine error code is invalid.", len(value))
    elif error_code != expected_error:
        _raise_output("OCR engine error code is invalid.", len(value))
    powershell_version = _identifier(
        payload["powershell_version"],
        64,
        "powershell_version",
    )
    if _POWERSHELL_VERSION_PATTERN.fullmatch(powershell_version) is None:
        _raise_output("OCR PowerShell version is invalid.", len(value))
    observed_at = _utc_timestamp(payload["observed_at"], "observed_at")
    available_languages = _language_tags(
        payload["available_recognizer_languages"]
    )
    max_dimension = _integer(
        payload["max_image_dimension"],
        minimum=0,
        maximum=IMAGE_OCR_MAX_IMAGE_DIMENSION,
        field="max_image_dimension",
    )
    recognizer_language = payload["recognizer_language"]

    if status != "completed":
        if recognizer_language is not None:
            _raise_output(
                "Failed OCR output must not return a recognizer language.",
                len(value),
            )
        _validate_empty_failure_projection(payload, status, max_dimension)
        return {
            "schema_version": IMAGE_OCR_ENGINE_SCHEMA,
            "engine_name": "windows_media_ocr",
            "status": status,
            "error_code": error_code,
            "powershell_version": powershell_version,
            "observed_at": observed_at,
            "recognizer_language": None,
            "available_recognizer_languages": available_languages,
            "max_image_dimension": max_dimension,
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

    recognizer_language = _language_tag(
        recognizer_language,
        "recognizer_language",
    )
    if recognizer_language not in available_languages:
        _raise_output(
            "OCR recognizer language is not in the available language set.",
            len(value),
        )
    if max_dimension <= 0:
        _raise_output("OCR maximum image dimension is invalid.", len(value))
    image = _strict_image(payload["image"], max_dimension)
    recognized_text = _ocr_text(
        payload["text"],
        IMAGE_OCR_MAX_TEXT_CHARS,
        "text",
    )
    text_angle = _optional_finite_number(
        payload["text_angle_degrees"],
        minimum=-360.0,
        maximum=360.0,
        field="text_angle_degrees",
    )
    total_text_chars = _integer(
        payload["total_text_character_count"],
        minimum=0,
        maximum=2**31 - 1,
        field="total_text_character_count",
    )
    total_lines = _integer(
        payload["total_line_count"],
        minimum=0,
        maximum=2**31 - 1,
        field="total_line_count",
    )
    returned_lines = _integer(
        payload["returned_line_count"],
        minimum=0,
        maximum=IMAGE_OCR_MAX_LINES,
        field="returned_line_count",
    )
    total_words = _integer(
        payload["total_word_count"],
        minimum=0,
        maximum=2**31 - 1,
        field="total_word_count",
    )
    returned_words = _integer(
        payload["returned_word_count"],
        minimum=0,
        maximum=IMAGE_OCR_MAX_WORDS,
        field="returned_word_count",
    )
    truncation = _strict_truncation(payload["truncation"])
    lines = _strict_lines(payload["lines"], image)
    actual_returned_words = sum(len(line["words"]) for line in lines)
    if (
        returned_lines != len(lines)
        or returned_words != actual_returned_words
        or total_text_chars < len(recognized_text)
        or total_lines < returned_lines
        or total_words < returned_words
        or truncation["text"] != (total_text_chars > len(recognized_text))
        or truncation["lines"] != (total_lines > returned_lines)
        or truncation["words"] != (total_words > returned_words)
    ):
        _raise_output("OCR count or truncation metadata is inconsistent.", len(value))
    return {
        "schema_version": IMAGE_OCR_ENGINE_SCHEMA,
        "engine_name": "windows_media_ocr",
        "status": status,
        "error_code": None,
        "powershell_version": powershell_version,
        "observed_at": observed_at,
        "recognizer_language": recognizer_language,
        "available_recognizer_languages": available_languages,
        "max_image_dimension": max_dimension,
        "image": image,
        "text": recognized_text,
        "text_angle_degrees": text_angle,
        "total_text_character_count": total_text_chars,
        "total_line_count": total_lines,
        "returned_line_count": returned_lines,
        "total_word_count": total_words,
        "returned_word_count": returned_words,
        "lines": lines,
        "truncation": truncation,
    }


def resolve_windows_powershell(
    inherited: Mapping[str, str] | None = None,
) -> Path:
    source = os.environ if inherited is None else inherited
    system_root = source.get("SystemRoot") or source.get("WINDIR")
    if type(system_root) is not str or not system_root.strip():
        raise FileNotFoundError("SystemRoot is unavailable.")
    expected = (
        Path(system_root)
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    )
    resolved = expected.resolve(strict=True)
    if os.path.normcase(str(resolved)) != os.path.normcase(
        str(expected.absolute())
    ):
        raise ValueError("Windows PowerShell path uses an alias.")
    metadata = resolved.lstat()
    if (
        not stat.S_ISREG(metadata.st_mode)
        or resolved.is_symlink()
        or getattr(metadata, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE
    ):
        raise ValueError("Windows PowerShell must be a canonical regular file.")
    return resolved


def build_image_ocr_invocation(
    powershell_path: Path,
    *,
    script_path: Path,
    evidence_path: Path,
) -> list[str]:
    if not powershell_path.is_absolute():
        raise ValueError("PowerShell path must be absolute.")
    if not script_path.is_absolute() or not evidence_path.is_absolute():
        raise ValueError("OCR paths must be absolute.")
    return [
        str(powershell_path),
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-TargetPath",
        str(evidence_path),
    ]


def build_image_ocr_environment(
    powershell_path: Path,
    scratch: Path,
    inherited: Mapping[str, str] | None = None,
) -> dict[str, str]:
    source = os.environ if inherited is None else inherited
    environment = {
        key: source[key]
        for key in _SYSTEM_ENV_KEYS
        if type(source.get(key)) is str and source[key]
    }
    system32 = powershell_path.parents[2]
    temp_dir = scratch / "temp"
    environment.update(
        {
            "PATH": os.pathsep.join(
                (str(powershell_path.parent), str(system32))
            ),
            "TEMP": str(temp_dir),
            "TMP": str(temp_dir),
        }
    )
    return environment


def _project_analysis(
    parsed: dict[str, Any],
    *,
    evidence_id: str,
    evidence_size: int,
    evidence_sha256: str,
    source_tool_call_id: str | None,
    process_result: CommandProcessResult,
) -> dict[str, Any]:
    limitations = [
        "ocr_text_may_contain_character_and_line_errors",
        "zero_text_is_not_proof_of_no_visible_text",
        "ioc_candidates_require_original_image_review",
        "no_deskew_denoise_layout_or_table_reconstruction",
        "exif_orientation_and_image_quality_may_affect_results",
        "regions_are_engine_observations_not_forensic_annotations",
        "current_host_language_capability_applies",
    ]
    text_chunks = _text_chunks(parsed["text"])
    lines = parsed["lines"]
    candidates = _ocr_ioc_candidates(lines)
    truncation = parsed["truncation"]
    return {
        "schema_version": IMAGE_OCR_ANALYSIS_SCHEMA,
        "requested_evidence_ids": [evidence_id],
        "consumed_evidence_ids": [evidence_id],
        "source": {
            "evidence_id": evidence_id,
            "byte_size": evidence_size,
            "sha256": evidence_sha256,
        },
        "engine": {
            "name": parsed["engine_name"],
            "powershell_version": parsed["powershell_version"],
            "script_sha256": IMAGE_OCR_SCRIPT_SHA256,
            "recognizer_language": parsed["recognizer_language"],
            "available_recognizer_languages": parsed[
                "available_recognizer_languages"
            ],
            "max_image_dimension": parsed["max_image_dimension"],
            "job_object_used": process_result.job_object_used,
        },
        "observed_at": parsed["observed_at"],
        "image": parsed["image"],
        "text_chunks": text_chunks,
        "text_observed": bool(parsed["text"]),
        "text_character_count": parsed["total_text_character_count"],
        "returned_text_character_count": len(parsed["text"]),
        "text_truncated": truncation["text"],
        "text_angle_degrees": parsed["text_angle_degrees"],
        "line_count": parsed["total_line_count"],
        "returned_line_count": parsed["returned_line_count"],
        "lines_truncated": truncation["lines"],
        "word_count": parsed["total_word_count"],
        "returned_word_count": parsed["returned_word_count"],
        "words_truncated": truncation["words"],
        "lines": lines,
        "ioc_candidate_count": len(candidates),
        "ioc_candidates": candidates,
        "coverage": {
            "source_evidence_verified_before": True,
            "source_evidence_verified_after": True,
            "format_scope": ["png", "jpeg"],
            "image_byte_limit": IMAGE_OCR_MAX_IMAGE_BYTES,
            "image_dimension_limit": IMAGE_OCR_MAX_IMAGE_DIMENSION,
            "image_pixel_limit": IMAGE_OCR_MAX_PIXELS,
            "text_character_limit": IMAGE_OCR_MAX_TEXT_CHARS,
            "line_limit": IMAGE_OCR_MAX_LINES,
            "word_limit": IMAGE_OCR_MAX_WORDS,
            "line_word_limit": IMAGE_OCR_MAX_WORDS_PER_LINE,
            "network_used": False,
            "language_or_model_downloaded": False,
            "raw_image_returned": False,
            "source_tool_call_id": source_tool_call_id,
            "limitations": limitations,
        },
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "external_lookup_performed": False,
        "network_used": False,
        "raw_image_not_returned": True,
        "host_path_not_returned": True,
        "ocr_text_is_not_original_image_fact": True,
        "ioc_candidates_are_ocr_derived": True,
        "zero_text_is_not_absence_proof": True,
    }


def _ocr_ioc_candidates(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int]] = set()
    for line in lines:
        summary = extract_iocs(line["text"])
        for kind in _IOC_KIND_ORDER:
            for value in summary.get(kind, []):
                identity = (kind, value, line["line_index"])
                if identity in seen:
                    continue
                seen.add(identity)
                candidates.append(
                    {
                        "candidate_id": f"OCR-IOC-{len(candidates) + 1:04d}",
                        "kind": kind,
                        "value": value[:IMAGE_OCR_MAX_LINE_TEXT_CHARS],
                        "line_index": line["line_index"],
                        "region": line["region"],
                        "ocr_derived": True,
                        "confirmed_fact": False,
                    }
                )
                if len(candidates) >= IMAGE_OCR_MAX_IOC_CANDIDATES:
                    return candidates
    return candidates


def _text_chunks(value: str) -> list[str]:
    if not value:
        return []
    chunks = [
        value[index : index + IMAGE_OCR_MODEL_TEXT_CHUNK_CHARS]
        for index in range(
            0,
            len(value),
            IMAGE_OCR_MODEL_TEXT_CHUNK_CHARS,
        )
    ]
    return chunks[:IMAGE_OCR_MODEL_MAX_TEXT_CHUNKS]


def _validate_empty_failure_projection(
    payload: dict[str, Any],
    status: str,
    max_dimension: int,
) -> None:
    total_text = _integer(
        payload["total_text_character_count"],
        minimum=0,
        maximum=0,
        field="total_text_character_count",
    )
    total_lines = _integer(
        payload["total_line_count"],
        minimum=0,
        maximum=0,
        field="total_line_count",
    )
    returned_lines = _integer(
        payload["returned_line_count"],
        minimum=0,
        maximum=0,
        field="returned_line_count",
    )
    total_words = _integer(
        payload["total_word_count"],
        minimum=0,
        maximum=0,
        field="total_word_count",
    )
    returned_words = _integer(
        payload["returned_word_count"],
        minimum=0,
        maximum=0,
        field="returned_word_count",
    )
    truncation = _strict_truncation(payload["truncation"])
    if (
        payload["image"] is not None
        or payload["text"] is not None
        or payload["text_angle_degrees"] is not None
        or total_text != 0
        or total_lines != 0
        or returned_lines != 0
        or total_words != 0
        or returned_words != 0
        or type(payload["lines"]) is not list
        or payload["lines"]
        or truncation != {"text": False, "lines": False, "words": False}
    ):
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "Failed OCR output returned partial observations.",
        )
    if status == "engine_unavailable" and max_dimension != 0:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "Unavailable OCR engine must not report a dimension capability.",
        )


def _strict_image(value: Any, max_dimension: int) -> dict[str, Any]:
    if type(value) is not dict or set(value) != _IMAGE_KEYS:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR image schema is invalid.",
        )
    image_format = _identifier(value["format"], 16, "image_format")
    if image_format not in {"png", "jpeg"}:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR image format is invalid.",
        )
    width = _integer(
        value["width"],
        minimum=1,
        maximum=min(max_dimension, IMAGE_OCR_MAX_IMAGE_DIMENSION),
        field="image_width",
    )
    height = _integer(
        value["height"],
        minimum=1,
        maximum=min(max_dimension, IMAGE_OCR_MAX_IMAGE_DIMENSION),
        field="image_height",
    )
    pixel_count = _integer(
        value["pixel_count"],
        minimum=1,
        maximum=IMAGE_OCR_MAX_PIXELS,
        field="pixel_count",
    )
    if pixel_count != width * height:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR pixel count is inconsistent.",
        )
    return {
        "format": image_format,
        "width": width,
        "height": height,
        "pixel_count": pixel_count,
    }


def _strict_truncation(value: Any) -> dict[str, bool]:
    if type(value) is not dict or set(value) != _TRUNCATION_KEYS:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR truncation schema is invalid.",
        )
    if any(type(value[key]) is not bool for key in _TRUNCATION_KEYS):
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR truncation flags are invalid.",
        )
    return {key: value[key] for key in ("text", "lines", "words")}


def _strict_lines(
    value: Any,
    image: dict[str, Any],
) -> list[dict[str, Any]]:
    if type(value) is not list or len(value) > IMAGE_OCR_MAX_LINES:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR lines are invalid.",
        )
    lines: list[dict[str, Any]] = []
    total_words = 0
    for expected_index, raw in enumerate(value):
        if type(raw) is not dict or set(raw) != _LINE_KEYS:
            raise ImageOcrOutputInvalid(
                "image_ocr_output_invalid",
                "OCR line schema is invalid.",
            )
        line_index = _integer(
            raw["line_index"],
            minimum=0,
            maximum=2**31 - 1,
            field="line_index",
        )
        if line_index != expected_index:
            raise ImageOcrOutputInvalid(
                "image_ocr_output_invalid",
                "OCR line indexes are not canonical.",
            )
        text = _ocr_text(
            raw["text"],
            IMAGE_OCR_MAX_LINE_TEXT_CHARS,
            "line_text",
        )
        text_truncated = raw["text_truncated"]
        if type(text_truncated) is not bool or (
            text_truncated
            and len(text) < IMAGE_OCR_MAX_LINE_TEXT_CHARS - 1
        ):
            raise ImageOcrOutputInvalid(
                "image_ocr_output_invalid",
                "OCR line text truncation is invalid.",
            )
        region = _strict_region(raw["region"], image, allow_none=True)
        words = _strict_words(raw["words"], image)
        total_words += len(words)
        if total_words > IMAGE_OCR_MAX_WORDS:
            raise ImageOcrOutputInvalid(
                "image_ocr_output_invalid",
                "OCR returned too many words.",
            )
        lines.append(
            {
                "line_index": line_index,
                "text": text,
                "text_truncated": text_truncated,
                "region": region,
                "words": words,
            }
        )
    return lines


def _strict_words(
    value: Any,
    image: dict[str, Any],
) -> list[dict[str, Any]]:
    if type(value) is not list or len(value) > IMAGE_OCR_MAX_WORDS_PER_LINE:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR line words are invalid.",
        )
    words: list[dict[str, Any]] = []
    for expected_index, raw in enumerate(value):
        if type(raw) is not dict or set(raw) != _WORD_KEYS:
            raise ImageOcrOutputInvalid(
                "image_ocr_output_invalid",
                "OCR word schema is invalid.",
            )
        word_index = _integer(
            raw["word_index"],
            minimum=0,
            maximum=IMAGE_OCR_MAX_WORDS_PER_LINE - 1,
            field="word_index",
        )
        if word_index != expected_index:
            raise ImageOcrOutputInvalid(
                "image_ocr_output_invalid",
                "OCR word indexes are not canonical.",
            )
        words.append(
            {
                "word_index": word_index,
                "text": _ocr_text(
                    raw["text"],
                    IMAGE_OCR_MAX_WORD_TEXT_CHARS,
                    "word_text",
                ),
                "region": _strict_region(
                    raw["region"],
                    image,
                    allow_none=False,
                ),
            }
        )
    return words


def _strict_region(
    value: Any,
    image: dict[str, Any],
    *,
    allow_none: bool,
) -> dict[str, float] | None:
    if value is None and allow_none:
        return None
    if type(value) is not dict or set(value) != _REGION_KEYS:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR region schema is invalid.",
        )
    x = _finite_number(value["x"], minimum=0.0, field="region_x")
    y = _finite_number(value["y"], minimum=0.0, field="region_y")
    width = _finite_number(value["width"], minimum=0.0, field="region_width")
    height = _finite_number(
        value["height"],
        minimum=0.0,
        field="region_height",
    )
    if (
        x > image["width"] + 1.0
        or y > image["height"] + 1.0
        or x + width > image["width"] + 1.0
        or y + height > image["height"] + 1.0
    ):
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR region exceeds image bounds.",
        )
    return {"x": x, "y": y, "width": width, "height": height}


def _language_tags(value: Any) -> list[str]:
    if type(value) is not list or len(value) > IMAGE_OCR_MAX_AVAILABLE_LANGUAGES:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            "OCR available language list is invalid.",
        )
    result: list[str] = []
    seen: set[str] = set()
    for raw in value:
        tag = _language_tag(raw, "available_language")
        folded = tag.casefold()
        if folded in seen:
            raise ImageOcrOutputInvalid(
                "image_ocr_output_invalid",
                "OCR available languages contain a duplicate.",
            )
        seen.add(folded)
        result.append(tag)
    return result


def _language_tag(value: Any, field: str) -> str:
    tag = _identifier(value, 64, field)
    if _LANGUAGE_TAG_PATTERN.fullmatch(tag) is None:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} is invalid.",
        )
    return tag


def _identifier(value: Any, limit: int, field: str) -> str:
    if type(value) is not str or not value or len(value) > limit:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} is invalid.",
        )
    if any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} contains unsupported characters.",
        )
    return value


def _ocr_text(value: Any, limit: int, field: str) -> str:
    if type(value) is not str or len(value) > limit:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} is invalid.",
        )
    if any(
        (ord(char) < 32 and char not in "\t\r\n")
        or 0xD800 <= ord(char) <= 0xDFFF
        for char in value
    ):
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} contains unsupported characters.",
        )
    return value


def _integer(
    value: Any,
    *,
    minimum: int,
    maximum: int,
    field: str,
) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} is invalid.",
        )
    return value


def _finite_number(
    value: Any,
    *,
    minimum: float,
    field: str,
) -> float:
    if type(value) not in {int, float}:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} is invalid.",
        )
    normalized = float(value)
    if not math.isfinite(normalized) or normalized < minimum:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} is invalid.",
        )
    return normalized


def _optional_finite_number(
    value: Any,
    *,
    minimum: float,
    maximum: float,
    field: str,
) -> float | None:
    if value is None:
        return None
    normalized = _finite_number(value, minimum=minimum, field=field)
    if normalized > maximum:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} is invalid.",
        )
    return normalized


def _utc_timestamp(value: Any, field: str) -> str:
    text = _identifier(value, 64, field)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} is invalid.",
        ) from exc
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ImageOcrOutputInvalid(
            "image_ocr_output_invalid",
            f"OCR {field} must be UTC.",
        )
    return parsed.astimezone(timezone.utc).isoformat()


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


def _raise_output(message: str, stdout_bytes: int) -> None:
    raise ImageOcrOutputInvalid(
        "image_ocr_output_invalid",
        message,
        stdout_bytes=stdout_bytes,
    )


def _raise_for_process_result(result: CommandProcessResult) -> None:
    stdout_bytes = len(result.stdout)
    stderr_bytes = len(result.stderr)
    if result.cancelled:
        raise ImageOcrAnalysisError(
            "image_ocr_cancelled",
            "OCR was cancelled.",
            stdout_bytes=stdout_bytes,
            stderr_bytes=stderr_bytes,
        )
    if result.timed_out:
        raise ImageOcrAnalysisError(
            "image_ocr_timed_out",
            "OCR timed out.",
            stdout_bytes=stdout_bytes,
            stderr_bytes=stderr_bytes,
        )
    if (
        stdout_bytes > IMAGE_OCR_MAX_OUTPUT_BYTES
        or stderr_bytes > IMAGE_OCR_MAX_OUTPUT_BYTES
    ):
        raise ImageOcrOutputInvalid(
            "image_ocr_output_oversized",
            "OCR process output exceeded its bound.",
            stdout_bytes=stdout_bytes,
            stderr_bytes=stderr_bytes,
        )
    if result.return_code != 0 or result.stderr:
        raise ImageOcrAnalysisError(
            "image_ocr_process_failed",
            "OCR process returned a controlled failure.",
            stdout_bytes=stdout_bytes,
            stderr_bytes=stderr_bytes,
        )


def _jpeg_dimensions(data: bytes) -> tuple[int, int]:
    position = 2
    length = len(data)
    while position < length:
        while position < length and data[position] != 0xFF:
            position += 1
        while position < length and data[position] == 0xFF:
            position += 1
        if position >= length:
            break
        marker = data[position]
        position += 1
        if marker in {0x01, 0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        if position + 2 > length:
            break
        segment_length = int.from_bytes(data[position : position + 2], "big")
        if segment_length < 2:
            break
        if marker in _JPEG_SOF_MARKERS:
            if segment_length < 7 or position + 7 > length:
                break
            height = int.from_bytes(data[position + 3 : position + 5], "big")
            width = int.from_bytes(data[position + 5 : position + 7], "big")
            return width, height
        if marker == 0xDA:
            break
        position += segment_length
    raise ImageOcrEvidenceInvalid(
        "image_ocr_image_invalid",
        "JPEG Evidence does not expose a bounded valid frame header.",
    )


def _format_from_magic(value: bytes) -> str:
    if value.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if value.startswith(b"\xff\xd8"):
        return "jpeg"
    return "binary"


def _sha256_stream(stream: BinaryIO) -> str:
    digest = sha256()
    stream.seek(0)
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    stream.seek(0)
    return digest.hexdigest()


def _create_scratch(runtime: RuntimePaths) -> tuple[Path, Path, bool]:
    runtime_root = runtime.traceusb_home / "_rt"
    runtime_root_created = False
    scratch: Path | None = None
    try:
        home = runtime.traceusb_home.resolve(strict=True)
        _assert_directory_no_reparse(home)
        runtime_root = home / "_rt"
        if runtime_root.exists():
            _assert_directory_no_reparse(runtime_root)
        else:
            try:
                runtime_root.mkdir()
            except FileExistsError:
                _assert_directory_no_reparse(runtime_root)
            else:
                runtime_root_created = True
        _assert_directory_no_reparse(runtime_root)
        scratch = Path(
            tempfile.mkdtemp(
                prefix="image-ocr-",
                dir=runtime_root,
            )
        )
        (scratch / "temp").mkdir()
        _assert_directory_no_reparse(scratch)
        _assert_directory_no_reparse(scratch / "temp")
        return scratch, runtime_root, runtime_root_created
    except (OSError, ValueError) as exc:
        if scratch is not None:
            _remove_owned_scratch(
                scratch,
                runtime_root,
                remove_runtime_root=runtime_root_created,
            )
        elif runtime_root_created:
            with contextlib.suppress(OSError):
                runtime_root.rmdir()
        raise ImageOcrAnalysisError(
            "image_ocr_scratch_failed",
            "OCR scratch workspace could not be created.",
        ) from exc


def _assert_directory_no_reparse(path: Path) -> None:
    value = path.lstat()
    if (
        not stat.S_ISDIR(value.st_mode)
        or path.is_symlink()
        or getattr(value, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE
    ):
        raise ValueError("OCR scratch path must be a canonical directory.")


def _verify_script(path: Path) -> None:
    value = path.lstat()
    if (
        not stat.S_ISREG(value.st_mode)
        or path.is_symlink()
        or getattr(value, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE
        or sha256(path.read_bytes()).hexdigest() != IMAGE_OCR_SCRIPT_SHA256
    ):
        raise ImageOcrAnalysisError(
            "image_ocr_script_invalid",
            "Server-owned OCR script failed its integrity check.",
        )


def _remove_owned_scratch(
    scratch: Path,
    runtime_root: Path,
    *,
    remove_runtime_root: bool,
) -> None:
    if (
        scratch.parent != runtime_root
        or not scratch.name.startswith("image-ocr-")
    ):
        return
    with contextlib.suppress(OSError, ValueError):
        if scratch.exists():
            _assert_directory_no_reparse(scratch)
            shutil.rmtree(scratch)
    if remove_runtime_root:
        with contextlib.suppress(OSError):
            runtime_root.rmdir()


__all__ = [
    "IMAGE_FILE_SOURCE_TYPE",
    "ImageOcrAnalysisError",
    "ImageOcrEvidenceInvalid",
    "ImageOcrOutputInvalid",
    "analyze_image_ocr_scoped",
    "build_image_ocr_environment",
    "build_image_ocr_invocation",
    "inspect_supported_image_header",
    "parse_image_ocr_engine_output",
    "preview_image_file",
    "resolve_windows_powershell",
]
