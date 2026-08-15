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
from app.services.yara_x_profile import (
    YARA_X_ENGINE_SOURCE_COMMIT,
    YARA_X_ENGINE_TAG,
    YARA_X_ENGINE_VERSION,
)


YARA_X_TOOLPACK_LOCK_SCHEMA = "traceusb.yara_x_toolpack_lock.v1"
YARA_X_TOOLPACK_COMPONENT = "yara-x"
YARA_X_TOOLPACK_PLATFORM = "windows-x64"
YARA_X_TOOLPACK_DIRECTORY = "yara-x-v1.19.0"
YARA_X_EXECUTABLE_NAME = "yr.exe"
YARA_X_LICENSE_NAME = "LICENSE.YARA-X.txt"
YARA_X_TOOLPACK_LOCK_REL_PATH = (
    Path("packaging") / "toolpacks" / "yara-x-v1.19.0.lock.json"
)
YARA_X_TOOLPACK_REL_PATH = Path("tools") / YARA_X_TOOLPACK_DIRECTORY
YARA_X_TOOLPACK_PREPARATION_SCRIPT_REL_PATH = (
    "scripts/prepare_yara_x_toolpack.ps1"
)
YARA_X_TOOLPACK_FILE_COUNT = 2
YARA_X_TOOLPACK_TOTAL_BYTES = 24_886_245
YARA_X_ASSET_SIZE = 8_562_663
YARA_X_ASSET_SHA256 = (
    "a68d3fcc9cb846a92a1233a6581ee21e777cd5c404d00eebf0628b25900c4f0d"
)
YARA_X_EXECUTABLE_SIZE = 24_884_736
YARA_X_EXECUTABLE_SHA256 = (
    "d6a7b3e120b422c057bc958edcd09f0454ab1d607c613e7c164f9d478eabbf9f"
)
YARA_X_LICENSE_SIZE = 1_509
YARA_X_LICENSE_SHA256 = (
    "fdf05444c9178e662fa28810d94a1fa6ec32d7be798241c98094213317265880"
)

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_SUPPORTED_MACHINE_NAMES = frozenset({"amd64", "x86_64"})
_EXPECTED_FILES = {
    YARA_X_LICENSE_NAME: {
        "size": YARA_X_LICENSE_SIZE,
        "sha256": YARA_X_LICENSE_SHA256,
    },
    YARA_X_EXECUTABLE_NAME: {
        "size": YARA_X_EXECUTABLE_SIZE,
        "sha256": YARA_X_EXECUTABLE_SHA256,
    },
}
_LOCK_KEYS = frozenset(
    {
        "schema_version",
        "component",
        "engine_version",
        "engine_tag",
        "source_commit",
        "platform",
        "pack_directory",
        "source_kind",
        "upstream",
        "license",
        "binary",
        "release_policy",
        "file_count",
        "total_bytes",
        "files_manifest_algorithm",
        "files_manifest_sha256",
        "files",
    }
)
_UPSTREAM_KEYS = frozenset(
    {
        "project_url",
        "repository_url",
        "release_url",
        "asset_name",
        "asset_url",
        "asset_size",
        "asset_sha256",
    }
)
_LICENSE_KEYS = frozenset(
    {"spdx_expression", "pack_license_file", "source_license_url"}
)
_BINARY_KEYS = frozenset(
    {
        "name",
        "size",
        "sha256",
        "version_output",
        "authenticode_status",
        "pe_import_scope",
    }
)
_RELEASE_POLICY_KEYS = frozenset(
    {
        "code_signing_verified",
        "public_binary_ready",
        "transitive_dependency_license_review_complete",
        "network_required",
    }
)
_FILE_KEYS = frozenset({"path", "size", "sha256"})


class YaraXToolPackError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class YaraXToolPackUnavailable(YaraXToolPackError):
    pass


class YaraXToolPackIntegrityError(YaraXToolPackError):
    pass


class YaraXToolPackPlatformUnsupported(YaraXToolPackError):
    pass


@dataclass(frozen=True, slots=True)
class YaraXToolPack:
    root: Path
    executable: Path
    engine_version: str
    engine_tag: str
    source_commit: str
    file_count: int
    total_bytes: int
    files_manifest_sha256: str
    lock_sha256: str


@dataclass(frozen=True, slots=True)
class YaraXToolPackReadiness:
    status: Literal["ready", "missing", "invalid", "unsupported"]
    reason_code: str
    engine_version: str = YARA_X_ENGINE_VERSION
    source_commit: str = YARA_X_ENGINE_SOURCE_COMMIT
    pack_manifest_sha256: str = ""
    file_count: int = 0
    total_bytes: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "component": "yara_x_scan",
            "status": self.status,
            "reason_code": self.reason_code,
            "engine_version": self.engine_version,
            "source_commit": self.source_commit,
            "pack_manifest_sha256": self.pack_manifest_sha256,
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
            "binary_authenticode_signed": False,
            "code_signing_verified": False,
            "public_binary_ready": False,
            "transitive_dependency_license_review_complete": False,
            "network_required": False,
            "analysis_available": self.status == "ready",
            "preparation_script_rel_path": (
                YARA_X_TOOLPACK_PREPARATION_SCRIPT_REL_PATH
            ),
        }


def resolve_yara_x_toolpack(
    runtime: RuntimePaths,
    *,
    enforce_platform: bool = True,
) -> YaraXToolPack:
    if enforce_platform:
        _require_supported_platform()

    lock_path = _canonical_runtime_child(
        runtime,
        YARA_X_TOOLPACK_LOCK_REL_PATH,
        missing_code="yara_x_tool_pack_unavailable",
        expect_file=True,
    )
    lock_bytes = _read_bounded_file(lock_path, max_bytes=128 * 1024)
    lock_sha256 = hashlib.sha256(lock_bytes).hexdigest()
    try:
        lock = json.loads(
            lock_bytes.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_non_finite,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise _integrity("YARA-X Tool Pack lock is unreadable.") from exc
    normalized_files = validate_yara_x_toolpack_lock(lock)

    pack_root = _canonical_runtime_child(
        runtime,
        YARA_X_TOOLPACK_REL_PATH,
        missing_code="yara_x_tool_pack_unavailable",
        expect_file=False,
    )
    expected_by_path = {item["path"]: item for item in normalized_files}
    actual_by_path = _collect_actual_files(pack_root)
    if set(actual_by_path) != set(expected_by_path):
        raise _integrity(
            "YARA-X Tool Pack file set does not match the pinned manifest."
        )

    total_bytes = 0
    for relative_path, expected in expected_by_path.items():
        candidate = actual_by_path[relative_path]
        candidate_stat = _canonical_regular_file(candidate)
        size = int(candidate_stat.st_size)
        if size != expected["size"]:
            raise _integrity(
                "YARA-X Tool Pack file size does not match the pinned manifest."
            )
        actual_sha256 = _sha256_file(candidate)
        if not hmac.compare_digest(actual_sha256, expected["sha256"]):
            raise _integrity(
                "YARA-X Tool Pack file hash does not match the pinned manifest."
            )
        total_bytes += size
    if total_bytes != YARA_X_TOOLPACK_TOTAL_BYTES:
        raise _integrity("YARA-X Tool Pack aggregate size is invalid.")

    return YaraXToolPack(
        root=pack_root,
        executable=actual_by_path[YARA_X_EXECUTABLE_NAME],
        engine_version=YARA_X_ENGINE_VERSION,
        engine_tag=YARA_X_ENGINE_TAG,
        source_commit=YARA_X_ENGINE_SOURCE_COMMIT,
        file_count=YARA_X_TOOLPACK_FILE_COUNT,
        total_bytes=total_bytes,
        files_manifest_sha256=str(lock["files_manifest_sha256"]),
        lock_sha256=lock_sha256,
    )


def inspect_yara_x_toolpack(
    runtime: RuntimePaths,
    *,
    enforce_platform: bool = True,
) -> YaraXToolPackReadiness:
    try:
        pack = resolve_yara_x_toolpack(
            runtime,
            enforce_platform=enforce_platform,
        )
    except YaraXToolPackPlatformUnsupported as exc:
        return YaraXToolPackReadiness(
            status="unsupported",
            reason_code=exc.code,
        )
    except YaraXToolPackUnavailable as exc:
        return YaraXToolPackReadiness(
            status="missing",
            reason_code=exc.code,
        )
    except YaraXToolPackIntegrityError as exc:
        return YaraXToolPackReadiness(
            status="invalid",
            reason_code=exc.code,
        )
    return YaraXToolPackReadiness(
        status="ready",
        reason_code="",
        engine_version=pack.engine_version,
        source_commit=pack.source_commit,
        pack_manifest_sha256=pack.files_manifest_sha256,
        file_count=pack.file_count,
        total_bytes=pack.total_bytes,
    )


def validate_yara_x_toolpack_lock(value: Any) -> list[dict[str, Any]]:
    if type(value) is not dict or set(value) != _LOCK_KEYS:
        raise _integrity("YARA-X Tool Pack lock root schema is invalid.")
    if (
        value.get("schema_version") != YARA_X_TOOLPACK_LOCK_SCHEMA
        or value.get("component") != YARA_X_TOOLPACK_COMPONENT
        or value.get("engine_version") != YARA_X_ENGINE_VERSION
        or value.get("engine_tag") != YARA_X_ENGINE_TAG
        or value.get("source_commit") != YARA_X_ENGINE_SOURCE_COMMIT
        or not _COMMIT_PATTERN.fullmatch(str(value.get("source_commit") or ""))
        or value.get("platform") != YARA_X_TOOLPACK_PLATFORM
        or value.get("pack_directory") != YARA_X_TOOLPACK_DIRECTORY
        or value.get("source_kind") != "official_release_archive"
    ):
        raise _integrity("YARA-X Tool Pack identity is invalid.")
    if (
        type(value.get("file_count")) is not int
        or value["file_count"] != YARA_X_TOOLPACK_FILE_COUNT
        or type(value.get("total_bytes")) is not int
        or value["total_bytes"] != YARA_X_TOOLPACK_TOTAL_BYTES
        or value.get("files_manifest_algorithm")
        != "sha256-lf-path-size-sha256-v1"
    ):
        raise _integrity("YARA-X Tool Pack aggregate metadata is invalid.")
    manifest_sha256 = _require_sha256(value.get("files_manifest_sha256"))

    upstream = value.get("upstream")
    if type(upstream) is not dict or set(upstream) != _UPSTREAM_KEYS:
        raise _integrity("YARA-X Tool Pack upstream schema is invalid.")
    if upstream != {
        "project_url": "https://github.com/VirusTotal/yara-x",
        "repository_url": "https://github.com/VirusTotal/yara-x.git",
        "release_url": (
            "https://github.com/VirusTotal/yara-x/releases/tag/v1.19.0"
        ),
        "asset_name": "yara-x-v1.19.0-x86_64-pc-windows-msvc.zip",
        "asset_url": (
            "https://github.com/VirusTotal/yara-x/releases/download/v1.19.0/"
            "yara-x-v1.19.0-x86_64-pc-windows-msvc.zip"
        ),
        "asset_size": YARA_X_ASSET_SIZE,
        "asset_sha256": YARA_X_ASSET_SHA256,
    }:
        raise _integrity("YARA-X Tool Pack upstream provenance is invalid.")

    license_value = value.get("license")
    if type(license_value) is not dict or set(license_value) != _LICENSE_KEYS:
        raise _integrity("YARA-X Tool Pack license schema is invalid.")
    if license_value != {
        "spdx_expression": "BSD-3-Clause",
        "pack_license_file": YARA_X_LICENSE_NAME,
        "source_license_url": (
            "https://raw.githubusercontent.com/VirusTotal/yara-x/"
            f"{YARA_X_ENGINE_SOURCE_COMMIT}/LICENSE"
        ),
    }:
        raise _integrity("YARA-X Tool Pack license provenance is invalid.")

    binary = value.get("binary")
    if type(binary) is not dict or set(binary) != _BINARY_KEYS:
        raise _integrity("YARA-X Tool Pack binary schema is invalid.")
    if binary != {
        "name": YARA_X_EXECUTABLE_NAME,
        "size": YARA_X_EXECUTABLE_SIZE,
        "sha256": _EXPECTED_FILES[YARA_X_EXECUTABLE_NAME]["sha256"],
        "version_output": "yara-x-cli 1.19.0",
        "authenticode_status": "NotSigned",
        "pe_import_scope": "windows_system_dlls_only",
    }:
        raise _integrity("YARA-X Tool Pack binary identity is invalid.")

    policy = value.get("release_policy")
    if type(policy) is not dict or set(policy) != _RELEASE_POLICY_KEYS:
        raise _integrity("YARA-X Tool Pack release policy schema is invalid.")
    if policy != {
        "code_signing_verified": False,
        "public_binary_ready": False,
        "transitive_dependency_license_review_complete": False,
        "network_required": False,
    }:
        raise _integrity("YARA-X Tool Pack release policy is invalid.")

    files = value.get("files")
    if type(files) is not list or len(files) != YARA_X_TOOLPACK_FILE_COUNT:
        raise _integrity("YARA-X Tool Pack file manifest is invalid.")
    normalized: list[dict[str, Any]] = []
    seen_casefold: set[str] = set()
    for item in files:
        if type(item) is not dict or set(item) != _FILE_KEYS:
            raise _integrity("YARA-X Tool Pack file entry is invalid.")
        path = _validate_relative_file_path(item.get("path"))
        expected = _EXPECTED_FILES.get(path)
        size = item.get("size")
        digest = item.get("sha256")
        if (
            expected is None
            or type(size) is not int
            or size != expected["size"]
            or type(digest) is not str
            or digest != expected["sha256"]
        ):
            raise _integrity("YARA-X Tool Pack file identity is invalid.")
        folded = path.casefold()
        if folded in seen_casefold:
            raise _integrity(
                "YARA-X Tool Pack file paths collide case-insensitively."
            )
        seen_casefold.add(folded)
        normalized.append({"path": path, "size": size, "sha256": digest})
    normalized.sort(key=lambda item: item["path"])
    if [item["path"] for item in normalized] != sorted(_EXPECTED_FILES):
        raise _integrity("YARA-X Tool Pack exact file closure is invalid.")
    if not hmac.compare_digest(
        _files_manifest_digest(normalized),
        manifest_sha256,
    ):
        raise _integrity("YARA-X Tool Pack manifest digest is invalid.")
    return normalized


def _require_supported_platform() -> None:
    machine = platform.machine().strip().lower()
    if os.name != "nt" or machine not in _SUPPORTED_MACHINE_NAMES:
        raise YaraXToolPackPlatformUnsupported(
            "yara_x_engine_unavailable",
            "YARA-X scan v1 requires Windows x64.",
        )


def _files_manifest_digest(files: list[dict[str, Any]]) -> str:
    value = "".join(
        f"{item['path']}|{item['size']}|{item['sha256']}\n"
        for item in sorted(files, key=lambda item: item["path"])
    )
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _validate_relative_file_path(value: Any) -> str:
    if type(value) is not str or not value or "\\" in value:
        raise _integrity("YARA-X Tool Pack file path is invalid.")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or str(path) != value
        or len(path.parts) != 1
        or any(part in {"", ".", ".."} for part in path.parts)
        or ":" in value
        or "\x00" in value
    ):
        raise _integrity("YARA-X Tool Pack file path is unsafe.")
    return value


def _collect_actual_files(root: Path) -> dict[str, Path]:
    try:
        candidates = sorted(root.rglob("*"))
    except OSError as exc:
        raise _integrity("YARA-X Tool Pack directory is unreadable.") from exc
    result: dict[str, Path] = {}
    seen_casefold: set[str] = set()
    for candidate in candidates:
        relative = candidate.relative_to(root).as_posix()
        folded = relative.casefold()
        if folded in seen_casefold:
            raise _integrity(
                "YARA-X Tool Pack files collide case-insensitively."
            )
        seen_casefold.add(folded)
        candidate_stat = _lstat_no_reparse(candidate)
        if stat.S_ISDIR(candidate_stat.st_mode):
            continue
        if not stat.S_ISREG(candidate_stat.st_mode):
            raise _integrity(
                "YARA-X Tool Pack must contain only regular files."
            )
        result[relative] = candidate
    return result


def _canonical_runtime_child(
    runtime: RuntimePaths,
    relative_path: Path,
    *,
    missing_code: str,
    expect_file: bool,
) -> Path:
    home = Path(os.path.abspath(runtime.traceusb_home))
    candidate = Path(os.path.abspath(home / relative_path))
    try:
        candidate.relative_to(home)
    except ValueError as exc:
        raise _integrity("YARA-X Tool Pack path escapes TRACEUSB_HOME.") from exc
    if not candidate.exists():
        raise YaraXToolPackUnavailable(
            missing_code,
            "YARA-X Tool Pack is not available.",
        )
    _assert_no_reparse_ancestors(home, candidate)
    try:
        resolved_home = home.resolve(strict=True)
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(resolved_home)
    except (OSError, ValueError) as exc:
        raise _integrity(
            "YARA-X Tool Pack path cannot be resolved safely."
        ) from exc
    if not _paths_equal(resolved, candidate):
        raise _integrity("YARA-X Tool Pack path must not use an alias.")
    if expect_file and not resolved.is_file():
        raise _integrity("YARA-X Tool Pack lock must be a regular file.")
    if not expect_file and not resolved.is_dir():
        raise _integrity("YARA-X Tool Pack root must be a directory.")
    return resolved


def _assert_no_reparse_ancestors(root: Path, candidate: Path) -> None:
    root_abs = Path(os.path.abspath(root))
    candidate_abs = Path(os.path.abspath(candidate))
    try:
        relative = candidate_abs.relative_to(root_abs)
    except ValueError as exc:
        raise _integrity("YARA-X Tool Pack path escapes TRACEUSB_HOME.") from exc
    cursor = root_abs
    _lstat_no_reparse(cursor)
    for part in relative.parts:
        cursor = cursor / part
        _lstat_no_reparse(cursor)


def _canonical_regular_file(path: Path) -> os.stat_result:
    item_stat = _lstat_no_reparse(path)
    if not stat.S_ISREG(item_stat.st_mode) or item_stat.st_nlink != 1:
        raise _integrity(
            "YARA-X Tool Pack entry must be a private regular file."
        )
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise _integrity(
            "YARA-X Tool Pack file cannot be resolved safely."
        ) from exc
    if not _paths_equal(resolved, path):
        raise _integrity("YARA-X Tool Pack file must not use an alias.")
    return item_stat


def _lstat_no_reparse(path: Path) -> os.stat_result:
    try:
        item_stat = path.lstat()
    except OSError as exc:
        raise _integrity(
            "YARA-X Tool Pack path metadata is unavailable."
        ) from exc
    if stat.S_ISLNK(item_stat.st_mode) or (
        int(getattr(item_stat, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE
    ):
        raise _integrity(
            "YARA-X Tool Pack paths must not use reparse points."
        )
    return item_stat


def _read_bounded_file(path: Path, *, max_bytes: int) -> bytes:
    _canonical_regular_file(path)
    try:
        if path.stat().st_size > max_bytes:
            raise _integrity("YARA-X Tool Pack lock exceeds the size limit.")
        return path.read_bytes()
    except OSError as exc:
        raise _integrity("YARA-X Tool Pack lock is unreadable.") from exc


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise _integrity("YARA-X Tool Pack file cannot be hashed.") from exc
    return digest.hexdigest()


def _paths_equal(left: Path, right: Path) -> bool:
    return os.path.normcase(os.path.normpath(str(left))) == os.path.normcase(
        os.path.normpath(str(right))
    )


def _require_sha256(value: Any) -> str:
    if type(value) is not str or not _SHA256_PATTERN.fullmatch(value):
        raise _integrity("YARA-X Tool Pack digest is invalid.")
    return value


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate YARA-X Tool Pack lock key.")
        result[key] = value
    return result


def _reject_non_finite(value: str) -> Any:
    raise ValueError(f"Non-finite YARA-X Tool Pack JSON value: {value}")


def _integrity(message: str) -> YaraXToolPackIntegrityError:
    return YaraXToolPackIntegrityError(
        "yara_x_tool_pack_integrity_failed",
        message,
    )


__all__ = [
    "YARA_X_EXECUTABLE_NAME",
    "YARA_X_LICENSE_NAME",
    "YARA_X_TOOLPACK_DIRECTORY",
    "YARA_X_TOOLPACK_LOCK_REL_PATH",
    "YARA_X_TOOLPACK_REL_PATH",
    "YARA_X_TOOLPACK_TOTAL_BYTES",
    "YaraXToolPack",
    "YaraXToolPackIntegrityError",
    "YaraXToolPackPlatformUnsupported",
    "YaraXToolPackReadiness",
    "YaraXToolPackUnavailable",
    "inspect_yara_x_toolpack",
    "resolve_yara_x_toolpack",
    "validate_yara_x_toolpack_lock",
]
