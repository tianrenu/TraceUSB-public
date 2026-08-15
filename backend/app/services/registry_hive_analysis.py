from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import sys
import tempfile
from threading import Event
from typing import Any, BinaryIO, Callable, Mapping, Sequence
import unicodedata

from app.core.paths import RuntimePaths
from app.services.bounded_process import (
    BoundedProcessLimits,
    BoundedProcessResult,
    BoundedProcessStartError,
    run_bounded_process,
)
from app.services.evidence_gate import open_verified_binary_evidence
from app.services.ioc import extract_iocs
from app.services.registry_hive_profile import (
    REGISTRY_HIVE_ANALYSIS_SCHEMA,
    REGISTRY_HIVE_ENGINE_COMMIT,
    REGISTRY_HIVE_ENGINE_NAME,
    REGISTRY_HIVE_ENGINE_SCHEMA,
    REGISTRY_HIVE_HELPER_SCRIPT,
    REGISTRY_HIVE_HELPER_SHA256,
    REGISTRY_HIVE_MAX_BYTES,
    REGISTRY_HIVE_MAX_DIRECT_SUBKEYS,
    REGISTRY_HIVE_MAX_IOC_CANDIDATES,
    REGISTRY_HIVE_MAX_KEYS,
    REGISTRY_HIVE_MAX_KEY_PATH_CHARS,
    REGISTRY_HIVE_MAX_KEY_SEGMENT_CHARS,
    REGISTRY_HIVE_MAX_KEY_SEGMENTS,
    REGISTRY_HIVE_MAX_MULTI_STRING_ITEM_CHARS,
    REGISTRY_HIVE_MAX_MULTI_STRING_ITEMS,
    REGISTRY_HIVE_MAX_STRING_CHARS,
    REGISTRY_HIVE_MAX_TOTAL_VALUES,
    REGISTRY_HIVE_MAX_VALUE_NAME_CHARS,
    REGISTRY_HIVE_MAX_VALUES_PER_KEY,
    REGISTRY_HIVE_MEMORY_HARD_LIMIT_BYTES,
    REGISTRY_HIVE_MEMORY_SOFT_LIMIT_BYTES,
    REGISTRY_HIVE_REQUEST_SCHEMA,
    REGISTRY_HIVE_ROOT_SENTINEL,
    REGISTRY_HIVE_SOURCE_TYPE,
    REGISTRY_HIVE_STDERR_LIMIT_BYTES,
    REGISTRY_HIVE_STDOUT_LIMIT_BYTES,
    REGISTRY_HIVE_STDOUT_LINE_LIMIT_BYTES,
    REGISTRY_HIVE_TIMEOUT_SECONDS,
)
from app.services.registry_toolpack import (
    RegistryToolPack,
    RegistryToolPackIntegrityError,
    resolve_registry_toolpack,
)


REGISTRY_HIVE_HEADER_BYTES = 4096
REGISTRY_HIVE_MIN_HEADER_BYTES = 512
_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_IOC_KIND_ORDER = ("ipv4", "domain", "url", "hash", "email")
_FILELIKE_DOMAIN_SUFFIXES = frozenset(
    {
        ".bat",
        ".cmd",
        ".com",
        ".dll",
        ".exe",
        ".lnk",
        ".msi",
        ".ps1",
        ".scr",
        ".sys",
    }
)
_HIVE_TYPES = frozenset(
    {
        "unknown",
        "ntuser.dat",
        "sam",
        "security",
        "software",
        "system",
        "usrclass.dat",
        "bcd",
        "components",
        "default",
        "schema.dat",
        "settings.dat",
    }
)
_ENGINE_STATUSES = frozenset({"completed", "parse_failed", "resource_limit"})
_ENGINE_ERROR_BY_STATUS = {
    "completed": None,
    "parse_failed": "registry_hive_parse_failed",
    "resource_limit": "registry_hive_resource_limit",
}
_ENGINE_ROOT_KEYS = frozenset(
    {
        "schema_version",
        "engine_name",
        "engine_commit",
        "status",
        "error_code",
        "observed_at",
        "transaction_logs_applied",
        "hive",
        "keys",
        "totals",
        "truncation",
    }
)
_HIVE_KEYS = frozenset(
    {
        "hive_type",
        "format_major",
        "format_minor",
        "primary_file",
        "sequence1",
        "sequence2",
        "sequence_numbers_match",
        "checksum_valid",
        "recovery_required_header",
        "recovery_required_data",
        "base_hive_may_be_stale_or_inconsistent",
        "modification_time_utc",
    }
)
_KEY_KEYS = frozenset(
    {
        "requested_path",
        "found",
        "last_write_time_utc",
        "total_subkey_count",
        "returned_subkey_count",
        "subkeys_truncated",
        "direct_subkeys",
        "total_value_count",
        "returned_value_count",
        "values_truncated",
        "values",
    }
)
_VALUE_KEYS = frozenset(
    {
        "name",
        "name_truncated",
        "type_code",
        "type_name",
        "kind",
        "data",
        "data_length",
        "data_sha256",
        "truncated",
    }
)
_TOTAL_KEYS = frozenset(
    {
        "requested_key_count",
        "found_key_count",
        "returned_value_count",
    }
)
_TRUNCATION_KEYS = frozenset({"subkeys", "values"})


class RegistryHiveAnalysisError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        stdout_bytes: int = 0,
        stderr_bytes: int = 0,
        peak_private_commit_bytes: int = 0,
    ):
        super().__init__(message)
        self.code = code
        self.stdout_bytes = max(0, int(stdout_bytes))
        self.stderr_bytes = max(0, int(stderr_bytes))
        self.peak_private_commit_bytes = max(
            0,
            int(peak_private_commit_bytes),
        )


class RegistryHiveEvidenceInvalid(RegistryHiveAnalysisError):
    pass


class RegistryHiveOutputInvalid(RegistryHiveAnalysisError):
    pass


ProcessRunner = Callable[..., BoundedProcessResult]
PythonResolver = Callable[[RuntimePaths], Path]
ToolPackResolver = Callable[[RuntimePaths], RegistryToolPack]


def canonical_registry_key_paths(values: Sequence[str]) -> tuple[str, ...]:
    if type(values) not in {list, tuple} or not 1 <= len(values) <= REGISTRY_HIVE_MAX_KEYS:
        raise ValueError("Registry key_paths must contain 1 to 8 paths.")
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        if type(raw) is not str or not raw:
            raise ValueError("Registry key path must be a non-empty string.")
        if (
            len(raw) > REGISTRY_HIVE_MAX_KEY_PATH_CHARS
            or unicodedata.normalize("NFC", raw) != raw
            or "/" in raw
            or "\x00" in raw
            or any(_is_unsupported_character(char) for char in raw)
        ):
            raise ValueError("Registry key path is not canonical.")
        if raw == REGISTRY_HIVE_ROOT_SENTINEL:
            normalized = raw
        else:
            if raw.casefold() == "root":
                raise ValueError(
                    "Registry root must use the exact @ROOT sentinel."
                )
            if raw.startswith("\\") or raw.endswith("\\") or "\\\\" in raw:
                raise ValueError("Registry key path separators are invalid.")
            parts = raw.split("\\")
            if (
                not 1 <= len(parts) <= REGISTRY_HIVE_MAX_KEY_SEGMENTS
                or any(
                    not part
                    or part in {".", ".."}
                    or len(part) > REGISTRY_HIVE_MAX_KEY_SEGMENT_CHARS
                    for part in parts
                )
            ):
                raise ValueError("Registry key path segments are invalid.")
            normalized = raw
        folded = normalized.casefold()
        if folded in seen:
            raise ValueError("Registry key_paths contain a duplicate.")
        seen.add(folded)
        result.append(normalized)
    return tuple(result)


def preview_registry_hive(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    size = source.stat().st_size
    with source.open("rb") as stream:
        leading = stream.read(16)
        stream.seek(0)
        try:
            header = inspect_registry_hive_header(stream, size)
        except RegistryHiveEvidenceInvalid as exc:
            return {
                "format": (
                    "registry_hive" if leading.startswith(b"regf") else "binary"
                ),
                "binary": True,
                "size": size,
                "leading_magic_hex": leading.hex(),
                "header_valid": False,
                "primary_file": None,
                "sequence_numbers_match": None,
                "checksum_valid": None,
                "recovery_required": None,
                "base_hive_may_be_stale_or_inconsistent": None,
                "transaction_logs_applied": False,
                "message": (
                    "Raw binary Evidence; Registry key/value analysis has not "
                    "run and the REGF header is invalid or unsupported."
                ),
                "warning_code": exc.code,
            }
    return {
        "format": "registry_hive",
        "binary": True,
        "size": size,
        "leading_magic_hex": leading.hex(),
        "header_valid": True,
        "format_major": header["format_major"],
        "format_minor": header["format_minor"],
        "primary_file": header["primary_file"],
        "sequence1": header["sequence1"],
        "sequence2": header["sequence2"],
        "sequence_numbers_match": header["sequence_numbers_match"],
        "checksum_valid": header["checksum_valid"],
        "recovery_required": header[
            "base_hive_may_be_stale_or_inconsistent"
        ],
        "recovery_required_header": header["recovery_required_header"],
        "recovery_required_data": header["recovery_required_data"],
        "base_hive_may_be_stale_or_inconsistent": header[
            "base_hive_may_be_stale_or_inconsistent"
        ],
        "transaction_logs_applied": False,
        "modification_time_utc": header["modification_time_utc"],
        "message": (
            "Raw Registry Hive Evidence; key/value analysis has not run, "
            "transaction logs were not applied, and no IOC or incident fact "
            "has been confirmed."
        ),
    }


def inspect_registry_hive_header(
    stream: BinaryIO,
    size: int,
) -> dict[str, Any]:
    if type(size) is not int or size <= 0 or size > REGISTRY_HIVE_MAX_BYTES:
        raise RegistryHiveEvidenceInvalid(
            "registry_hive_size_invalid",
            "Registry Hive Evidence size is outside the supported limit.",
        )
    stream.seek(0)
    header = stream.read(min(size, REGISTRY_HIVE_HEADER_BYTES))
    stream.seek(0)
    if len(header) < REGISTRY_HIVE_MIN_HEADER_BYTES or header[:4] != b"regf":
        raise RegistryHiveEvidenceInvalid(
            "registry_hive_header_invalid",
            "Registry Hive Evidence does not contain a valid REGF header.",
        )
    try:
        sequence1 = struct.unpack_from("<I", header, 0x04)[0]
        sequence2 = struct.unpack_from("<I", header, 0x08)[0]
        modification_ticks = struct.unpack_from("<Q", header, 0x0C)[0]
        major = struct.unpack_from("<I", header, 0x14)[0]
        minor = struct.unpack_from("<I", header, 0x18)[0]
        file_type = struct.unpack_from("<I", header, 0x1C)[0]
        file_format = struct.unpack_from("<I", header, 0x20)[0]
        stored_checksum = struct.unpack_from("<I", header, 0x1FC)[0]
    except struct.error as exc:
        raise RegistryHiveEvidenceInvalid(
            "registry_hive_header_invalid",
            "Registry Hive Evidence header fields are incomplete.",
        ) from exc
    if file_format != 1:
        raise RegistryHiveEvidenceInvalid(
            "registry_hive_header_invalid",
            "Registry Hive Evidence uses an unsupported header format.",
        )
    calculated_checksum = 0
    for offset in range(0, 0x1FC, 4):
        calculated_checksum ^= struct.unpack_from("<I", header, offset)[0]
    if calculated_checksum == 0:
        calculated_checksum = 1
    elif calculated_checksum == 0xFFFFFFFF:
        calculated_checksum = 0xFFFFFFFE
    checksum_valid = calculated_checksum == stored_checksum
    sequence_numbers_match = sequence1 == sequence2
    recovery_header = not checksum_valid
    recovery_data = recovery_header or not sequence_numbers_match
    try:
        modification_time = _windows_filetime_utc(modification_ticks)
    except (OverflowError, ValueError) as exc:
        raise RegistryHiveEvidenceInvalid(
            "registry_hive_header_invalid",
            "Registry Hive modification timestamp is invalid.",
        ) from exc
    return {
        "format_major": major,
        "format_minor": minor,
        "primary_file": file_type == 0,
        "sequence1": sequence1,
        "sequence2": sequence2,
        "sequence_numbers_match": sequence_numbers_match,
        "checksum_valid": checksum_valid,
        "recovery_required_header": recovery_header,
        "recovery_required_data": recovery_data,
        "base_hive_may_be_stale_or_inconsistent": recovery_data,
        "modification_time_utc": modification_time,
    }


def analyze_registry_hive_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_id: str,
    key_paths: Sequence[str],
    source_tool_call_id: str | None = None,
    cancellation: Event | None = None,
    process_runner: ProcessRunner = run_bounded_process,
    python_resolver: PythonResolver | None = None,
    toolpack_resolver: ToolPackResolver = resolve_registry_toolpack,
) -> dict[str, Any]:
    canonical_paths = canonical_registry_key_paths(key_paths)
    if type(evidence_id) is not str or not 1 <= len(evidence_id) <= 256:
        raise RegistryHiveEvidenceInvalid(
            "registry_hive_evidence_invalid",
            "Registry Hive Evidence ID is invalid.",
        )
    scratch: Path | None = None
    registry_root: Path | None = None
    runtime_root: Path | None = None
    registry_root_created = False
    runtime_root_created = False
    process_result: BoundedProcessResult | None = None
    try:
        pack_before = toolpack_resolver(runtime)
        with open_verified_binary_evidence(
            runtime,
            case_id,
            evidence_id,
            deny_delete=True,
        ) as (record, evidence_file):
            if record.source_type != REGISTRY_HIVE_SOURCE_TYPE:
                raise RegistryHiveEvidenceInvalid(
                    "registry_hive_source_type_invalid",
                    "Registry analysis only accepts registry_hive Evidence.",
                )
            before_size = os.fstat(evidence_file.fileno()).st_size
            before_sha256 = _sha256_stream(evidence_file)
            if (
                before_size != record.size
                or before_sha256 != str(record.sha256).lower()
            ):
                raise RegistryHiveEvidenceInvalid(
                    "registry_hive_evidence_invalid",
                    "Registry Hive Evidence failed pre-execution verification.",
                )
            header = inspect_registry_hive_header(evidence_file, before_size)
            if not header["primary_file"]:
                raise RegistryHiveEvidenceInvalid(
                    "registry_hive_primary_file_required",
                    "Registry Hive v1 only accepts a primary Hive file.",
                )
            try:
                evidence_path = runtime.abs_from_rel(record.stored_rel_path)
            except ValueError as exc:
                raise RegistryHiveEvidenceInvalid(
                    "registry_hive_evidence_invalid",
                    "Registry Hive Evidence path is invalid.",
                ) from exc

            (
                scratch,
                registry_root,
                runtime_root,
                registry_root_created,
                runtime_root_created,
            ) = _create_scratch(runtime)
            helper_path = scratch / "registry_hive_helper.py"
            request_path = scratch / "request.json"
            helper_path.write_bytes(REGISTRY_HIVE_HELPER_SCRIPT.encode("utf-8"))
            request_bytes = json.dumps(
                {
                    "schema_version": REGISTRY_HIVE_REQUEST_SCHEMA,
                    "key_paths": list(canonical_paths),
                },
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
            request_path.write_bytes(request_bytes)
            request_sha256 = sha256(request_bytes).hexdigest()
            _verify_owned_file(helper_path, REGISTRY_HIVE_HELPER_SHA256)
            _verify_owned_file(request_path, request_sha256)

            resolver = python_resolver or resolve_registry_python
            try:
                python_path = resolver(runtime)
                invocation = build_registry_hive_invocation(
                    python_path,
                    helper_path=helper_path,
                    pack_root=pack_before.root,
                    evidence_path=evidence_path,
                    request_path=request_path,
                )
                environment = build_registry_hive_environment(
                    python_path,
                    scratch,
                )
                process_result = process_runner(
                    invocation,
                    cwd=scratch,
                    environment=environment,
                    limits=BoundedProcessLimits(
                        timeout_seconds=REGISTRY_HIVE_TIMEOUT_SECONDS,
                        stdout_limit_bytes=REGISTRY_HIVE_STDOUT_LIMIT_BYTES,
                        stderr_limit_bytes=REGISTRY_HIVE_STDERR_LIMIT_BYTES,
                        stdout_line_limit_bytes=(
                            REGISTRY_HIVE_STDOUT_LINE_LIMIT_BYTES
                        ),
                        memory_soft_limit_bytes=(
                            REGISTRY_HIVE_MEMORY_SOFT_LIMIT_BYTES
                        ),
                        memory_hard_limit_bytes=(
                            REGISTRY_HIVE_MEMORY_HARD_LIMIT_BYTES
                        ),
                    ),
                    cancellation=cancellation,
                )
            except RegistryHiveAnalysisError:
                raise
            except (
                BoundedProcessStartError,
                FileNotFoundError,
                OSError,
                RuntimeError,
                ValueError,
            ) as exc:
                raise RegistryHiveAnalysisError(
                    "registry_hive_engine_unavailable",
                    "The isolated Registry Hive engine could not start.",
                ) from exc

            _verify_owned_file(helper_path, REGISTRY_HIVE_HELPER_SHA256)
            _verify_owned_file(request_path, request_sha256)
            pack_after = toolpack_resolver(runtime)
            _verify_toolpack_unchanged(pack_before, pack_after)
            _raise_for_process_result(process_result)

            after_size = os.fstat(evidence_file.fileno()).st_size
            after_sha256 = _sha256_stream(evidence_file)
            if after_size != before_size or after_sha256 != before_sha256:
                raise RegistryHiveEvidenceInvalid(
                    "registry_hive_evidence_changed",
                    "Registry Hive Evidence changed during analysis.",
                    stdout_bytes=len(process_result.stdout),
                    stderr_bytes=len(process_result.stderr),
                    peak_private_commit_bytes=(
                        process_result.peak_private_commit_bytes
                    ),
                )

            parsed = parse_registry_hive_engine_output(process_result.stdout)
            if parsed["status"] == "parse_failed":
                raise RegistryHiveAnalysisError(
                    "registry_hive_parse_failed",
                    "The fixed Registry parser could not parse this Hive.",
                    stdout_bytes=len(process_result.stdout),
                    stderr_bytes=len(process_result.stderr),
                    peak_private_commit_bytes=(
                        process_result.peak_private_commit_bytes
                    ),
                )
            if parsed["status"] == "resource_limit":
                raise RegistryHiveAnalysisError(
                    "registry_hive_memory_limit_exceeded",
                    "Registry Hive parsing exceeded its memory boundary.",
                    stdout_bytes=len(process_result.stdout),
                    stderr_bytes=len(process_result.stderr),
                    peak_private_commit_bytes=(
                        process_result.peak_private_commit_bytes
                    ),
                )
            parsed_paths = tuple(item["requested_path"] for item in parsed["keys"])
            if parsed_paths != canonical_paths:
                raise RegistryHiveOutputInvalid(
                    "registry_hive_output_invalid",
                    "Registry parser key scope does not match the request.",
                    stdout_bytes=len(process_result.stdout),
                )
            _verify_header_projection(header, parsed["hive"])
            return _project_analysis(
                parsed,
                evidence_id=evidence_id,
                evidence_size=before_size,
                evidence_sha256=before_sha256,
                requested_key_paths=canonical_paths,
                source_tool_call_id=source_tool_call_id,
                pack=pack_before,
                request_sha256=request_sha256,
                process_result=process_result,
            )
    except ValueError as exc:
        raise RegistryHiveEvidenceInvalid(
            "registry_hive_evidence_invalid",
            "Registry Hive Evidence failed the current-Case integrity gate.",
        ) from exc
    finally:
        if (
            scratch is not None
            and registry_root is not None
            and runtime_root is not None
        ):
            _remove_owned_scratch(
                scratch,
                registry_root,
                runtime_root,
                remove_registry_root=registry_root_created,
                remove_runtime_root=runtime_root_created,
            )


def parse_registry_hive_engine_output(value: bytes) -> dict[str, Any]:
    if not value or len(value) > REGISTRY_HIVE_STDOUT_LIMIT_BYTES:
        _raise_output("Registry engine output size is invalid.", len(value))
    try:
        payload = json.loads(
            value.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_non_finite,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise RegistryHiveOutputInvalid(
            "registry_hive_output_invalid",
            "Registry engine output is not strict UTF-8 JSON.",
            stdout_bytes=len(value),
        ) from exc
    if type(payload) is not dict or set(payload) != _ENGINE_ROOT_KEYS:
        _raise_output("Registry engine root schema is invalid.", len(value))
    if (
        payload["schema_version"] != REGISTRY_HIVE_ENGINE_SCHEMA
        or payload["engine_name"] != REGISTRY_HIVE_ENGINE_NAME
        or payload["engine_commit"] != REGISTRY_HIVE_ENGINE_COMMIT
    ):
        _raise_output("Registry engine identity is invalid.", len(value))
    status = _strict_identifier(payload["status"], 64, "status", len(value))
    if status not in _ENGINE_STATUSES:
        _raise_output("Registry engine status is invalid.", len(value))
    if payload["error_code"] != _ENGINE_ERROR_BY_STATUS[status]:
        _raise_output("Registry engine error code is invalid.", len(value))
    if payload["transaction_logs_applied"] is not False:
        _raise_output("Registry transaction-log state is invalid.", len(value))
    observed_at = _utc_timestamp(payload["observed_at"], "observed_at", len(value))
    totals = _strict_totals(payload["totals"], len(value))
    truncation = _strict_truncation(payload["truncation"], len(value))

    if status != "completed":
        if (
            payload["hive"] is not None
            or type(payload["keys"]) is not list
            or payload["keys"]
            or totals
            != {
                "requested_key_count": 0,
                "found_key_count": 0,
                "returned_value_count": 0,
            }
            or truncation != {"subkeys": False, "values": False}
        ):
            _raise_output(
                "Failed Registry output returned partial observations.",
                len(value),
            )
        return {
            "schema_version": REGISTRY_HIVE_ENGINE_SCHEMA,
            "engine_name": REGISTRY_HIVE_ENGINE_NAME,
            "engine_commit": REGISTRY_HIVE_ENGINE_COMMIT,
            "status": status,
            "error_code": payload["error_code"],
            "observed_at": observed_at,
            "transaction_logs_applied": False,
            "hive": None,
            "keys": [],
            "totals": totals,
            "truncation": truncation,
        }

    hive = _strict_hive(payload["hive"], len(value))
    keys = _strict_keys(payload["keys"], len(value))
    returned_values = sum(item["returned_value_count"] for item in keys)
    if (
        totals["requested_key_count"] != len(keys)
        or totals["found_key_count"] != sum(1 for item in keys if item["found"])
        or totals["returned_value_count"] != returned_values
        or returned_values > REGISTRY_HIVE_MAX_TOTAL_VALUES
        or truncation["subkeys"]
        != any(item["subkeys_truncated"] for item in keys)
        or truncation["values"]
        != any(item["values_truncated"] for item in keys)
    ):
        _raise_output(
            "Registry engine count or truncation metadata is inconsistent.",
            len(value),
        )
    return {
        "schema_version": REGISTRY_HIVE_ENGINE_SCHEMA,
        "engine_name": REGISTRY_HIVE_ENGINE_NAME,
        "engine_commit": REGISTRY_HIVE_ENGINE_COMMIT,
        "status": "completed",
        "error_code": None,
        "observed_at": observed_at,
        "transaction_logs_applied": False,
        "hive": hive,
        "keys": keys,
        "totals": totals,
        "truncation": truncation,
    }


def resolve_registry_python(runtime: RuntimePaths) -> Path:
    del runtime
    candidate = Path(sys.executable)
    try:
        resolved = candidate.resolve(strict=True)
        value = resolved.lstat()
    except OSError as exc:
        raise FileNotFoundError("Current TraceUSB Python is unavailable.") from exc
    if (
        not stat.S_ISREG(value.st_mode)
        or resolved.is_symlink()
        or int(getattr(value, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE
    ):
        raise FileNotFoundError("Current TraceUSB Python is not canonical.")
    return resolved


def build_registry_hive_invocation(
    python_path: Path,
    *,
    helper_path: Path,
    pack_root: Path,
    evidence_path: Path,
    request_path: Path,
) -> list[str]:
    values = [
        python_path,
        helper_path,
        pack_root,
        evidence_path,
        request_path,
    ]
    if any(not Path(value).is_absolute() for value in values):
        raise ValueError("Registry engine invocation paths must be absolute.")
    return [
        str(python_path),
        "-I",
        "-S",
        str(helper_path),
        "--pack-root",
        str(pack_root),
        "--hive",
        str(evidence_path),
        "--request",
        str(request_path),
    ]


def build_registry_hive_environment(
    python_path: Path,
    scratch: Path,
    inherited: Mapping[str, str] | None = None,
) -> dict[str, str]:
    source = os.environ if inherited is None else inherited
    temp_dir = scratch / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    allowed = (
        "SystemRoot",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "PROCESSOR_ARCHITECTURE",
        "PROCESSOR_IDENTIFIER",
        "NUMBER_OF_PROCESSORS",
        "OS",
        "SYSTEMDRIVE",
    )
    environment = {
        key: str(source[key])
        for key in allowed
        if type(source.get(key)) is str and str(source[key])
    }
    path_parts = [str(Path(python_path).parent)]
    system_root = environment.get("SystemRoot") or environment.get("WINDIR")
    if system_root:
        path_parts.append(str(Path(system_root) / "System32"))
    environment.update(
        {
            "PATH": os.pathsep.join(path_parts),
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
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
    requested_key_paths: tuple[str, ...],
    source_tool_call_id: str | None,
    pack: RegistryToolPack,
    request_sha256: str,
    process_result: BoundedProcessResult,
) -> dict[str, Any]:
    limitations = [
        "transaction_logs_not_applied",
        "dirty_base_hive_may_be_stale_or_inconsistent",
        "exact_requested_keys_only_no_recursive_full_hive_walk",
        "direct_subkeys_and_values_are_bounded",
        "binary_and_opaque_values_return_length_and_sha256_only",
        "missing_key_is_not_historical_absence_proof",
        "registry_observation_is_not_malware_or_persistence_verdict",
        "no_reputation_lookup_ioc_promotion_or_remediation",
    ]
    candidates = _registry_ioc_candidates(parsed["keys"])
    hive = dict(parsed["hive"])
    hive["transaction_logs_applied"] = False
    return {
        "content_type": "registry_hive_analysis",
        "schema_version": REGISTRY_HIVE_ANALYSIS_SCHEMA,
        "requested_evidence_ids": [evidence_id],
        "consumed_evidence_ids": [evidence_id],
        "requested_key_paths": list(requested_key_paths),
        "source": {
            "evidence_id": evidence_id,
            "byte_size": evidence_size,
            "sha256": evidence_sha256,
        },
        "engine": {
            "name": parsed["engine_name"],
            "commit": parsed["engine_commit"],
            "pack_manifest_sha256": pack.files_manifest_sha256,
            "pack_lock_sha256": pack.lock_sha256,
            "helper_sha256": REGISTRY_HIVE_HELPER_SHA256,
            "request_sha256": request_sha256,
            "job_object_used": process_result.job_object_used,
            "peak_private_commit_bytes": (
                process_result.peak_private_commit_bytes
            ),
            "elapsed_seconds": process_result.elapsed_seconds,
        },
        "observed_at": parsed["observed_at"],
        "hive": hive,
        "keys": parsed["keys"],
        "totals": parsed["totals"],
        "truncation": parsed["truncation"],
        "ioc_candidate_count": len(candidates),
        "ioc_candidates": candidates,
        "captured_stdout_bytes": process_result.stdout_bytes_observed,
        "captured_stderr_bytes": process_result.stderr_bytes_observed,
        "peak_private_commit_bytes": process_result.peak_private_commit_bytes,
        "coverage": {
            "source_evidence_verified_before": True,
            "source_evidence_verified_after": True,
            "tool_pack_verified_before": True,
            "tool_pack_verified_after": True,
            "helper_verified_before": True,
            "helper_verified_after": True,
            "request_verified_before": True,
            "request_verified_after": True,
            "requested_key_count": len(requested_key_paths),
            "found_key_count": parsed["totals"]["found_key_count"],
            "key_limit": REGISTRY_HIVE_MAX_KEYS,
            "direct_subkey_limit_per_key": (
                REGISTRY_HIVE_MAX_DIRECT_SUBKEYS
            ),
            "value_limit_per_key": REGISTRY_HIVE_MAX_VALUES_PER_KEY,
            "total_value_limit": REGISTRY_HIVE_MAX_TOTAL_VALUES,
            "ioc_candidate_limit": REGISTRY_HIVE_MAX_IOC_CANDIDATES,
            "transaction_logs_applied": False,
            "base_hive_may_be_stale_or_inconsistent": hive[
                "base_hive_may_be_stale_or_inconsistent"
            ],
            "network_used": False,
            "raw_hive_returned": False,
            "source_tool_call_id": source_tool_call_id,
            "limitations": limitations,
        },
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "persistence_confirmed": False,
        "incident_attribution": False,
        "external_lookup_performed": False,
        "network_used": False,
        "transaction_logs_applied": False,
        "raw_hive_not_returned": True,
        "raw_binary_values_not_returned": True,
        "host_path_not_returned": True,
        "internal_hive_path_not_returned": True,
        "missing_key_is_not_absence_proof": True,
        "registry_observation_is_not_malware_verdict": True,
    }


def _registry_ioc_candidates(
    keys: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str, int | None]] = set()
    for key in keys:
        if not key["found"]:
            continue
        for value in key["values"]:
            if value["kind"] == "string":
                sources = [(None, value["data"])]
            elif value["kind"] == "multi_string":
                sources = list(enumerate(value["data"]))
            else:
                continue
            for multi_index, text in sources:
                summary = extract_iocs(text)
                for kind in _IOC_KIND_ORDER:
                    for candidate_value in summary.get(kind, []):
                        if kind == "domain" and any(
                            candidate_value.casefold().endswith(suffix)
                            for suffix in _FILELIKE_DOMAIN_SUFFIXES
                        ):
                            continue
                        identity = (
                            kind,
                            candidate_value,
                            key["requested_path"],
                            value["name"],
                            multi_index,
                        )
                        if identity in seen:
                            continue
                        seen.add(identity)
                        candidates.append(
                            {
                                "candidate_id": (
                                    f"REG-IOC-{len(candidates) + 1:04d}"
                                ),
                                "kind": kind,
                                "value": candidate_value,
                                "key_path": key["requested_path"],
                                "value_name": value["name"],
                                "multi_string_index": multi_index,
                                "registry_string_derived": True,
                                "confirmed_fact": False,
                            }
                        )
                        if len(candidates) >= REGISTRY_HIVE_MAX_IOC_CANDIDATES:
                            return candidates
    return candidates


def _strict_hive(value: Any, stdout_bytes: int) -> dict[str, Any]:
    if type(value) is not dict or set(value) != _HIVE_KEYS:
        _raise_output("Registry Hive projection schema is invalid.", stdout_bytes)
    hive_type = _strict_identifier(
        value["hive_type"],
        64,
        "hive_type",
        stdout_bytes,
    )
    if hive_type not in _HIVE_TYPES:
        _raise_output("Registry Hive type is invalid.", stdout_bytes)
    major = _strict_int(
        value["format_major"],
        0,
        0xFFFFFFFF,
        "format_major",
        stdout_bytes,
    )
    minor = _strict_int(
        value["format_minor"],
        0,
        0xFFFFFFFF,
        "format_minor",
        stdout_bytes,
    )
    sequence1 = _strict_int(
        value["sequence1"],
        0,
        0xFFFFFFFF,
        "sequence1",
        stdout_bytes,
    )
    sequence2 = _strict_int(
        value["sequence2"],
        0,
        0xFFFFFFFF,
        "sequence2",
        stdout_bytes,
    )
    boolean_fields = (
        "primary_file",
        "sequence_numbers_match",
        "checksum_valid",
        "recovery_required_header",
        "recovery_required_data",
        "base_hive_may_be_stale_or_inconsistent",
    )
    if any(type(value[field]) is not bool for field in boolean_fields):
        _raise_output("Registry Hive boolean metadata is invalid.", stdout_bytes)
    expected_sequence = sequence1 == sequence2
    expected_recovery_header = not value["checksum_valid"]
    expected_recovery_data = expected_recovery_header or not expected_sequence
    if (
        value["sequence_numbers_match"] != expected_sequence
        or value["recovery_required_header"] != expected_recovery_header
        or value["recovery_required_data"] != expected_recovery_data
        or value["base_hive_may_be_stale_or_inconsistent"]
        != expected_recovery_data
    ):
        _raise_output("Registry Hive recovery metadata is inconsistent.", stdout_bytes)
    return {
        "hive_type": hive_type,
        "format_major": major,
        "format_minor": minor,
        "primary_file": value["primary_file"],
        "sequence1": sequence1,
        "sequence2": sequence2,
        "sequence_numbers_match": value["sequence_numbers_match"],
        "checksum_valid": value["checksum_valid"],
        "recovery_required_header": value["recovery_required_header"],
        "recovery_required_data": value["recovery_required_data"],
        "base_hive_may_be_stale_or_inconsistent": value[
            "base_hive_may_be_stale_or_inconsistent"
        ],
        "modification_time_utc": _utc_timestamp(
            value["modification_time_utc"],
            "modification_time_utc",
            stdout_bytes,
        ),
    }


def _strict_keys(value: Any, stdout_bytes: int) -> list[dict[str, Any]]:
    if type(value) is not list or not 1 <= len(value) <= REGISTRY_HIVE_MAX_KEYS:
        _raise_output("Registry key projection count is invalid.", stdout_bytes)
    result = [_strict_key(item, stdout_bytes) for item in value]
    try:
        canonical = canonical_registry_key_paths(
            [item["requested_path"] for item in result]
        )
    except ValueError as exc:
        raise RegistryHiveOutputInvalid(
            "registry_hive_output_invalid",
            "Registry output key paths are invalid.",
            stdout_bytes=stdout_bytes,
        ) from exc
    if tuple(item["requested_path"] for item in result) != canonical:
        _raise_output("Registry output key paths are not canonical.", stdout_bytes)
    if sum(item["returned_value_count"] for item in result) > (
        REGISTRY_HIVE_MAX_TOTAL_VALUES
    ):
        _raise_output("Registry returned too many values.", stdout_bytes)
    return result


def _strict_key(value: Any, stdout_bytes: int) -> dict[str, Any]:
    if type(value) is not dict or set(value) != _KEY_KEYS:
        _raise_output("Registry key projection schema is invalid.", stdout_bytes)
    try:
        requested_path = canonical_registry_key_paths(
            [value["requested_path"]]
        )[0]
    except (TypeError, ValueError) as exc:
        raise RegistryHiveOutputInvalid(
            "registry_hive_output_invalid",
            "Registry requested path is invalid.",
            stdout_bytes=stdout_bytes,
        ) from exc
    if type(value["found"]) is not bool:
        _raise_output("Registry key found flag is invalid.", stdout_bytes)
    total_subkeys = _strict_int(
        value["total_subkey_count"],
        0,
        0xFFFFFFFF,
        "total_subkey_count",
        stdout_bytes,
    )
    returned_subkeys = _strict_int(
        value["returned_subkey_count"],
        0,
        REGISTRY_HIVE_MAX_DIRECT_SUBKEYS,
        "returned_subkey_count",
        stdout_bytes,
    )
    total_values = _strict_int(
        value["total_value_count"],
        0,
        0xFFFFFFFF,
        "total_value_count",
        stdout_bytes,
    )
    returned_values = _strict_int(
        value["returned_value_count"],
        0,
        REGISTRY_HIVE_MAX_VALUES_PER_KEY,
        "returned_value_count",
        stdout_bytes,
    )
    if (
        type(value["subkeys_truncated"]) is not bool
        or type(value["values_truncated"]) is not bool
    ):
        _raise_output("Registry key truncation flags are invalid.", stdout_bytes)
    if (
        type(value["direct_subkeys"]) is not list
        or len(value["direct_subkeys"]) != returned_subkeys
        or type(value["values"]) is not list
        or len(value["values"]) != returned_values
    ):
        _raise_output("Registry key returned counts are inconsistent.", stdout_bytes)
    direct_subkeys = [
        _strict_registry_text(
            item,
            REGISTRY_HIVE_MAX_KEY_PATH_CHARS,
            "direct_subkey",
            stdout_bytes,
            allow_empty=False,
            allow_line_breaks=False,
        )
        for item in value["direct_subkeys"]
    ]
    if direct_subkeys != sorted(
        direct_subkeys,
        key=lambda item: (item.casefold(), item),
    ) or len({item.casefold() for item in direct_subkeys}) != len(
        direct_subkeys
    ):
        _raise_output("Registry direct subkeys are not canonical.", stdout_bytes)
    values = [_strict_value(item, stdout_bytes) for item in value["values"]]
    if values != sorted(
        values,
        key=lambda item: (item["name"].casefold(), item["name"]),
    ) or len({item["name"].casefold() for item in values}) != len(values):
        _raise_output("Registry values are not canonical.", stdout_bytes)
    if (
        total_subkeys < returned_subkeys
        or total_values < returned_values
        or (
            total_subkeys > returned_subkeys
            and not value["subkeys_truncated"]
        )
        or (
            total_values > returned_values
            and not value["values_truncated"]
        )
        or (
            not value["subkeys_truncated"]
            and total_subkeys != returned_subkeys
        )
        or (
            not value["values_truncated"]
            and total_values != returned_values
        )
    ):
        _raise_output("Registry key truncation metadata is inconsistent.", stdout_bytes)
    if not value["found"]:
        if (
            value["last_write_time_utc"] is not None
            or total_subkeys
            or returned_subkeys
            or value["subkeys_truncated"]
            or direct_subkeys
            or total_values
            or returned_values
            or value["values_truncated"]
            or values
        ):
            _raise_output("Missing Registry key returned observations.", stdout_bytes)
        timestamp = None
    else:
        timestamp = _utc_timestamp(
            value["last_write_time_utc"],
            "last_write_time_utc",
            stdout_bytes,
        )
    return {
        "requested_path": requested_path,
        "found": value["found"],
        "last_write_time_utc": timestamp,
        "total_subkey_count": total_subkeys,
        "returned_subkey_count": returned_subkeys,
        "subkeys_truncated": value["subkeys_truncated"],
        "direct_subkeys": direct_subkeys,
        "total_value_count": total_values,
        "returned_value_count": returned_values,
        "values_truncated": value["values_truncated"],
        "values": values,
    }


def _strict_value(value: Any, stdout_bytes: int) -> dict[str, Any]:
    if type(value) is not dict or set(value) != _VALUE_KEYS:
        _raise_output("Registry value projection schema is invalid.", stdout_bytes)
    name = _strict_registry_text(
        value["name"],
        REGISTRY_HIVE_MAX_VALUE_NAME_CHARS,
        "value_name",
        stdout_bytes,
        allow_empty=True,
        allow_line_breaks=False,
    )
    if type(value["name_truncated"]) is not bool or (
        value["name_truncated"]
        and len(name) != REGISTRY_HIVE_MAX_VALUE_NAME_CHARS
    ):
        _raise_output("Registry value name truncation is invalid.", stdout_bytes)
    type_code = _strict_int(
        value["type_code"],
        0,
        0xFFFFFFFF,
        "value_type_code",
        stdout_bytes,
    )
    type_name = _strict_registry_text(
        value["type_name"],
        64,
        "value_type_name",
        stdout_bytes,
        allow_empty=False,
        allow_line_breaks=False,
    )
    kind = _strict_identifier(value["kind"], 32, "value_kind", stdout_bytes)
    if kind not in {"string", "multi_string", "integer", "boolean", "binary", "opaque"}:
        _raise_output("Registry value kind is invalid.", stdout_bytes)
    data_length = _strict_int(
        value["data_length"],
        0,
        REGISTRY_HIVE_MAX_BYTES,
        "value_data_length",
        stdout_bytes,
    )
    if type(value["truncated"]) is not bool:
        _raise_output("Registry value truncation flag is invalid.", stdout_bytes)
    data_sha256 = value["data_sha256"]
    data = value["data"]
    if kind == "string":
        data = _strict_registry_text(
            data,
            REGISTRY_HIVE_MAX_STRING_CHARS,
            "string_data",
            stdout_bytes,
            allow_empty=True,
            allow_line_breaks=True,
        )
        if data_sha256 is not None or (
            value["truncated"] and len(data) != REGISTRY_HIVE_MAX_STRING_CHARS
        ):
            _raise_output("Registry string projection is invalid.", stdout_bytes)
    elif kind == "multi_string":
        if (
            type(data) is not list
            or len(data) > REGISTRY_HIVE_MAX_MULTI_STRING_ITEMS
            or data_sha256 is not None
        ):
            _raise_output("Registry multi-string projection is invalid.", stdout_bytes)
        data = [
            _strict_registry_text(
                item,
                REGISTRY_HIVE_MAX_MULTI_STRING_ITEM_CHARS,
                "multi_string_data",
                stdout_bytes,
                allow_empty=True,
                allow_line_breaks=True,
            )
            for item in data
        ]
    elif kind == "integer":
        if (
            type(data) is not int
            or not -(2**63) <= data <= 2**64 - 1
            or data_sha256 is not None
            or value["truncated"]
        ):
            _raise_output("Registry integer projection is invalid.", stdout_bytes)
    elif kind == "boolean":
        if (
            type(data) is not bool
            or data_sha256 is not None
            or value["truncated"]
        ):
            _raise_output("Registry boolean projection is invalid.", stdout_bytes)
    else:
        if (
            data is not None
            or type(data_sha256) is not str
            or _SHA256_PATTERN.fullmatch(data_sha256) is None
            or value["truncated"]
        ):
            _raise_output("Registry binary projection is invalid.", stdout_bytes)
    return {
        "name": name,
        "name_truncated": value["name_truncated"],
        "type_code": type_code,
        "type_name": type_name,
        "kind": kind,
        "data": data,
        "data_length": data_length,
        "data_sha256": data_sha256,
        "truncated": value["truncated"],
    }


def _strict_totals(value: Any, stdout_bytes: int) -> dict[str, int]:
    if type(value) is not dict or set(value) != _TOTAL_KEYS:
        _raise_output("Registry totals schema is invalid.", stdout_bytes)
    return {
        "requested_key_count": _strict_int(
            value["requested_key_count"],
            0,
            REGISTRY_HIVE_MAX_KEYS,
            "requested_key_count",
            stdout_bytes,
        ),
        "found_key_count": _strict_int(
            value["found_key_count"],
            0,
            REGISTRY_HIVE_MAX_KEYS,
            "found_key_count",
            stdout_bytes,
        ),
        "returned_value_count": _strict_int(
            value["returned_value_count"],
            0,
            REGISTRY_HIVE_MAX_TOTAL_VALUES,
            "returned_value_count",
            stdout_bytes,
        ),
    }


def _strict_truncation(value: Any, stdout_bytes: int) -> dict[str, bool]:
    if (
        type(value) is not dict
        or set(value) != _TRUNCATION_KEYS
        or any(type(value[key]) is not bool for key in _TRUNCATION_KEYS)
    ):
        _raise_output("Registry truncation schema is invalid.", stdout_bytes)
    return {"subkeys": value["subkeys"], "values": value["values"]}


def _strict_identifier(
    value: Any,
    limit: int,
    field: str,
    stdout_bytes: int,
) -> str:
    return _strict_registry_text(
        value,
        limit,
        field,
        stdout_bytes,
        allow_empty=False,
        allow_line_breaks=False,
    )


def _strict_registry_text(
    value: Any,
    limit: int,
    field: str,
    stdout_bytes: int,
    *,
    allow_empty: bool,
    allow_line_breaks: bool,
) -> str:
    if (
        type(value) is not str
        or (not allow_empty and not value)
        or len(value) > limit
        or unicodedata.normalize("NFC", value) != value
        or any(
            _is_unsupported_character(
                char,
                allow_line_breaks=allow_line_breaks,
            )
            for char in value
        )
    ):
        _raise_output(f"Registry {field} is invalid.", stdout_bytes)
    return value


def _strict_int(
    value: Any,
    minimum: int,
    maximum: int,
    field: str,
    stdout_bytes: int,
) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        _raise_output(f"Registry {field} is invalid.", stdout_bytes)
    return value


def _utc_timestamp(value: Any, field: str, stdout_bytes: int) -> str:
    text = _strict_registry_text(
        value,
        64,
        field,
        stdout_bytes,
        allow_empty=False,
        allow_line_breaks=False,
    )
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RegistryHiveOutputInvalid(
            "registry_hive_output_invalid",
            f"Registry {field} is invalid.",
            stdout_bytes=stdout_bytes,
        ) from exc
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        _raise_output(f"Registry {field} must be UTC.", stdout_bytes)
    return parsed.astimezone(timezone.utc).isoformat()


def _raise_for_process_result(result: BoundedProcessResult) -> None:
    common = {
        "stdout_bytes": result.stdout_bytes_observed,
        "stderr_bytes": result.stderr_bytes_observed,
        "peak_private_commit_bytes": result.peak_private_commit_bytes,
    }
    if result.cancelled:
        raise RegistryHiveAnalysisError(
            "registry_hive_cancelled",
            "Registry Hive analysis was cancelled.",
            **common,
        )
    if result.timed_out:
        raise RegistryHiveAnalysisError(
            "registry_hive_timed_out",
            "Registry Hive analysis timed out.",
            **common,
        )
    if result.memory_limit_exceeded:
        raise RegistryHiveAnalysisError(
            "registry_hive_memory_limit_exceeded",
            "Registry Hive analysis exceeded its memory boundary.",
            **common,
        )
    if result.output_limit_exceeded:
        raise RegistryHiveAnalysisError(
            "registry_hive_output_limit_exceeded",
            "Registry Hive engine output exceeded its boundary.",
            **common,
        )
    if result.return_code != 0 or result.stderr:
        raise RegistryHiveAnalysisError(
            "registry_hive_process_failed",
            "Registry Hive engine returned a controlled failure.",
            **common,
        )


def _verify_header_projection(
    parent: dict[str, Any],
    engine: dict[str, Any],
) -> None:
    for field in (
        "format_major",
        "format_minor",
        "primary_file",
        "sequence1",
        "sequence2",
        "sequence_numbers_match",
        "checksum_valid",
        "recovery_required_header",
        "recovery_required_data",
        "base_hive_may_be_stale_or_inconsistent",
        "modification_time_utc",
    ):
        if parent[field] != engine[field]:
            raise RegistryHiveOutputInvalid(
                "registry_hive_output_invalid",
                "Registry engine header projection disagrees with Evidence.",
            )


def _verify_toolpack_unchanged(
    before: RegistryToolPack,
    after: RegistryToolPack,
) -> None:
    if (
        os.path.normcase(str(before.root))
        != os.path.normcase(str(after.root))
        or before.commit != after.commit
        or before.file_count != after.file_count
        or before.total_bytes != after.total_bytes
        or not hmac.compare_digest(
            before.files_manifest_sha256,
            after.files_manifest_sha256,
        )
        or not hmac.compare_digest(before.lock_sha256, after.lock_sha256)
    ):
        raise RegistryToolPackIntegrityError(
            "registry_tool_pack_integrity_failed",
            "Registry Tool Pack changed during analysis.",
        )


def _verify_owned_file(path: Path, expected_sha256: str) -> None:
    try:
        value = path.lstat()
        actual = sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise RegistryHiveAnalysisError(
            "registry_hive_helper_integrity_failed",
            "Server-owned Registry helper material is unavailable.",
        ) from exc
    if (
        not stat.S_ISREG(value.st_mode)
        or value.st_nlink != 1
        or path.is_symlink()
        or int(getattr(value, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE
        or not hmac.compare_digest(actual, expected_sha256)
    ):
        raise RegistryHiveAnalysisError(
            "registry_hive_helper_integrity_failed",
            "Server-owned Registry helper material failed integrity verification.",
        )


def _sha256_stream(stream: BinaryIO) -> str:
    digest = sha256()
    stream.seek(0)
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    stream.seek(0)
    return digest.hexdigest()


def _windows_filetime_utc(value: int) -> str:
    timestamp = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(
        microseconds=value // 10
    )
    return timestamp.isoformat()


def _create_scratch(
    runtime: RuntimePaths,
) -> tuple[Path, Path, Path, bool, bool]:
    runtime_root = runtime.traceusb_home / "_rt"
    registry_root = runtime_root / "registry-hive"
    runtime_root_created = False
    registry_root_created = False
    scratch: Path | None = None
    try:
        home = runtime.traceusb_home.resolve(strict=True)
        _assert_directory_no_reparse(home)
        runtime_root = home / "_rt"
        if runtime_root.exists():
            _assert_directory_no_reparse(runtime_root)
        else:
            runtime_root.mkdir()
            runtime_root_created = True
        registry_root = runtime_root / "registry-hive"
        if registry_root.exists():
            _assert_directory_no_reparse(registry_root)
        else:
            registry_root.mkdir()
            registry_root_created = True
        scratch = Path(
            tempfile.mkdtemp(
                prefix="run-",
                dir=registry_root,
            )
        )
        (scratch / "temp").mkdir()
        _assert_directory_no_reparse(scratch)
        _assert_directory_no_reparse(scratch / "temp")
        return (
            scratch,
            registry_root,
            runtime_root,
            registry_root_created,
            runtime_root_created,
        )
    except (OSError, ValueError) as exc:
        if scratch is not None:
            _remove_owned_scratch(
                scratch,
                registry_root,
                runtime_root,
                remove_registry_root=registry_root_created,
                remove_runtime_root=runtime_root_created,
            )
        else:
            if registry_root_created:
                with contextlib.suppress(OSError):
                    registry_root.rmdir()
            if runtime_root_created:
                with contextlib.suppress(OSError):
                    runtime_root.rmdir()
        raise RegistryHiveAnalysisError(
            "registry_hive_scratch_failed",
            "Registry Hive scratch workspace could not be created.",
        ) from exc


def _assert_directory_no_reparse(path: Path) -> None:
    value = path.lstat()
    if (
        not stat.S_ISDIR(value.st_mode)
        or path.is_symlink()
        or int(getattr(value, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE
    ):
        raise ValueError("Registry scratch path must be canonical.")


def _remove_owned_scratch(
    scratch: Path,
    registry_root: Path,
    runtime_root: Path,
    *,
    remove_registry_root: bool,
    remove_runtime_root: bool,
) -> None:
    if (
        scratch.parent != registry_root
        or registry_root.parent != runtime_root
        or not scratch.name.startswith("run-")
    ):
        return
    with contextlib.suppress(OSError, ValueError):
        if scratch.exists():
            _assert_directory_no_reparse(scratch)
            shutil.rmtree(scratch)
    if remove_registry_root:
        with contextlib.suppress(OSError):
            registry_root.rmdir()
    if remove_runtime_root:
        with contextlib.suppress(OSError):
            runtime_root.rmdir()


def _is_unsupported_character(
    value: str,
    *,
    allow_line_breaks: bool = False,
) -> bool:
    code = ord(value)
    if allow_line_breaks and value in "\t\r\n":
        return False
    return code < 32 or code == 127 or 0xD800 <= code <= 0xDFFF


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate Registry engine JSON key.")
        result[key] = value
    return result


def _reject_non_finite(value: str) -> Any:
    raise ValueError(f"Non-finite Registry JSON value: {value}")


def _raise_output(message: str, stdout_bytes: int) -> None:
    raise RegistryHiveOutputInvalid(
        "registry_hive_output_invalid",
        message,
        stdout_bytes=stdout_bytes,
    )


__all__ = [
    "RegistryHiveAnalysisError",
    "RegistryHiveEvidenceInvalid",
    "RegistryHiveOutputInvalid",
    "analyze_registry_hive_scoped",
    "build_registry_hive_environment",
    "build_registry_hive_invocation",
    "canonical_registry_key_paths",
    "inspect_registry_hive_header",
    "parse_registry_hive_engine_output",
    "preview_registry_hive",
    "resolve_registry_python",
]
