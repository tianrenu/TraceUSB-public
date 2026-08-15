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


REGISTRY_TOOLPACK_LOCK_SCHEMA = "traceusb.registry_toolpack_lock.v1"
REGISTRY_TOOLPACK_COMPONENT = "python-registry"
REGISTRY_TOOLPACK_VERSION = "e649a288"
REGISTRY_TOOLPACK_COMMIT = "e649a288b8c62e341eee4a6b95a1337a41c1c163"
REGISTRY_TOOLPACK_DIRECTORY = "python-registry-e649a288"
REGISTRY_TOOLPACK_LOCK_REL_PATH = (
    Path("packaging")
    / "toolpacks"
    / "python-registry-e649a288.lock.json"
)
REGISTRY_TOOLPACK_REL_PATH = Path("tools") / REGISTRY_TOOLPACK_DIRECTORY
REGISTRY_TOOLPACK_PREPARATION_SCRIPT_REL_PATH = (
    "scripts/prepare_registry_toolpack.ps1"
)
REGISTRY_TOOLPACK_EXPECTED_FILES = {
    "LICENSE.TXT": 11_560,
    "Registry/Registry.py": 14_443,
    "Registry/RegistryParse.py": 70_736,
    "Registry/SettingsParse.py": 8_503,
    "Registry/__init__.py": 880,
}
REGISTRY_TOOLPACK_FILE_COUNT = 5
REGISTRY_TOOLPACK_TOTAL_BYTES = 106_122

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_SUPPORTED_MACHINE_NAMES = frozenset({"amd64", "x86_64"})
_LOCK_KEYS = frozenset(
    {
        "schema_version",
        "component",
        "pack_version",
        "pack_directory",
        "source_kind",
        "upstream",
        "closure_policy",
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
        "commit",
        "license",
        "license_file",
    }
)
_CLOSURE_KEYS = frozenset(
    {
        "profile",
        "pure_python",
        "site_packages_allowed",
        "network_allowed",
        "transaction_log_recovery_included",
        "registry_log_file_included",
    }
)
_FILE_KEYS = frozenset({"path", "size", "sha256"})


class RegistryToolPackError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class RegistryToolPackUnavailable(RegistryToolPackError):
    pass


class RegistryToolPackIntegrityError(RegistryToolPackError):
    pass


class RegistryToolPackPlatformUnsupported(RegistryToolPackError):
    pass


@dataclass(frozen=True, slots=True)
class RegistryToolPack:
    root: Path
    commit: str
    file_count: int
    total_bytes: int
    files_manifest_sha256: str
    lock_sha256: str


@dataclass(frozen=True, slots=True)
class RegistryToolPackReadiness:
    status: Literal["ready", "missing", "invalid", "unsupported"]
    reason_code: str
    expected_commit: str = REGISTRY_TOOLPACK_COMMIT
    pack_manifest_sha256: str = ""
    file_count: int = 0
    total_bytes: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "component": "registry_hive_analysis",
            "status": self.status,
            "reason_code": self.reason_code,
            "expected_commit": self.expected_commit,
            "pack_manifest_sha256": self.pack_manifest_sha256,
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
            "transaction_log_recovery_included": False,
            "network_required": False,
            "analysis_available": self.status == "ready",
            "preparation_script_rel_path": (
                REGISTRY_TOOLPACK_PREPARATION_SCRIPT_REL_PATH
            ),
        }


def resolve_registry_toolpack(
    runtime: RuntimePaths,
    *,
    enforce_platform: bool = True,
) -> RegistryToolPack:
    if enforce_platform:
        _require_supported_platform()

    lock_path = _canonical_runtime_child(
        runtime,
        REGISTRY_TOOLPACK_LOCK_REL_PATH,
        missing_code="registry_tool_pack_lock_unavailable",
        expect_file=True,
    )
    lock_bytes = _read_bounded_file(lock_path, max_bytes=128 * 1024)
    lock_sha256 = hashlib.sha256(lock_bytes).hexdigest()
    try:
        lock = json.loads(
            lock_bytes.decode("utf-8-sig"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_non_finite,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise _integrity("Registry Tool Pack lock is unreadable.") from exc
    normalized_files = validate_registry_toolpack_lock(lock)

    pack_root = _canonical_runtime_child(
        runtime,
        REGISTRY_TOOLPACK_REL_PATH,
        missing_code="registry_tool_pack_unavailable",
        expect_file=False,
    )
    expected_by_path = {item["path"]: item for item in normalized_files}
    actual_by_path = _collect_actual_files(pack_root)
    if set(actual_by_path) != set(expected_by_path):
        raise _integrity(
            "Registry Tool Pack file set does not match the pinned manifest."
        )

    total_bytes = 0
    for relative_path, expected in expected_by_path.items():
        candidate = actual_by_path[relative_path]
        candidate_stat = _canonical_regular_file(candidate)
        size = int(candidate_stat.st_size)
        if size != expected["size"]:
            raise _integrity(
                "Registry Tool Pack file size does not match the pinned manifest."
            )
        actual_sha256 = _sha256_file(candidate)
        if not hmac.compare_digest(actual_sha256, expected["sha256"]):
            raise _integrity(
                "Registry Tool Pack file hash does not match the pinned manifest."
            )
        total_bytes += size
    if total_bytes != REGISTRY_TOOLPACK_TOTAL_BYTES:
        raise _integrity("Registry Tool Pack aggregate size is invalid.")

    return RegistryToolPack(
        root=pack_root,
        commit=REGISTRY_TOOLPACK_COMMIT,
        file_count=REGISTRY_TOOLPACK_FILE_COUNT,
        total_bytes=total_bytes,
        files_manifest_sha256=str(lock["files_manifest_sha256"]),
        lock_sha256=lock_sha256,
    )


def inspect_registry_toolpack(
    runtime: RuntimePaths,
    *,
    enforce_platform: bool = True,
) -> RegistryToolPackReadiness:
    try:
        pack = resolve_registry_toolpack(
            runtime,
            enforce_platform=enforce_platform,
        )
    except RegistryToolPackPlatformUnsupported as exc:
        return RegistryToolPackReadiness(
            status="unsupported",
            reason_code=exc.code,
        )
    except RegistryToolPackUnavailable as exc:
        return RegistryToolPackReadiness(
            status="missing",
            reason_code=exc.code,
        )
    except RegistryToolPackIntegrityError as exc:
        return RegistryToolPackReadiness(
            status="invalid",
            reason_code=exc.code,
        )
    return RegistryToolPackReadiness(
        status="ready",
        reason_code="",
        expected_commit=pack.commit,
        pack_manifest_sha256=pack.files_manifest_sha256,
        file_count=pack.file_count,
        total_bytes=pack.total_bytes,
    )


def validate_registry_toolpack_lock(value: Any) -> list[dict[str, Any]]:
    if type(value) is not dict or set(value) != _LOCK_KEYS:
        raise _integrity("Registry Tool Pack lock root schema is invalid.")
    if value.get("schema_version") != REGISTRY_TOOLPACK_LOCK_SCHEMA:
        raise _integrity("Registry Tool Pack lock schema version is invalid.")
    if value.get("component") != REGISTRY_TOOLPACK_COMPONENT:
        raise _integrity("Registry Tool Pack component identity is invalid.")
    if value.get("pack_version") != REGISTRY_TOOLPACK_VERSION:
        raise _integrity("Registry Tool Pack version identity is invalid.")
    if value.get("pack_directory") != REGISTRY_TOOLPACK_DIRECTORY:
        raise _integrity("Registry Tool Pack directory identity is invalid.")
    if value.get("source_kind") != "git_repository":
        raise _integrity("Registry Tool Pack source kind is invalid.")
    if (
        type(value.get("file_count")) is not int
        or value["file_count"] != REGISTRY_TOOLPACK_FILE_COUNT
        or type(value.get("total_bytes")) is not int
        or value["total_bytes"] != REGISTRY_TOOLPACK_TOTAL_BYTES
    ):
        raise _integrity("Registry Tool Pack aggregate metadata is invalid.")
    if (
        value.get("files_manifest_algorithm")
        != "sha256-lf-path-size-sha256-v1"
    ):
        raise _integrity("Registry Tool Pack manifest algorithm is invalid.")
    manifest_sha256 = value.get("files_manifest_sha256")
    if type(manifest_sha256) is not str or not _SHA256_PATTERN.fullmatch(
        manifest_sha256
    ):
        raise _integrity("Registry Tool Pack manifest digest is invalid.")

    upstream = value.get("upstream")
    if type(upstream) is not dict or set(upstream) != _UPSTREAM_KEYS:
        raise _integrity("Registry Tool Pack upstream provenance is invalid.")
    if (
        upstream.get("project_url")
        != "https://github.com/williballenthin/python-registry"
        or upstream.get("repository_url")
        != "https://github.com/williballenthin/python-registry.git"
        or upstream.get("commit") != REGISTRY_TOOLPACK_COMMIT
        or not _COMMIT_PATTERN.fullmatch(str(upstream.get("commit") or ""))
        or upstream.get("license") != "Apache-2.0"
        or upstream.get("license_file") != "LICENSE.TXT"
    ):
        raise _integrity("Registry Tool Pack upstream provenance is invalid.")

    closure = value.get("closure_policy")
    if type(closure) is not dict or set(closure) != _CLOSURE_KEYS:
        raise _integrity("Registry Tool Pack closure policy is invalid.")
    if closure != {
        "profile": "primary-hive-readonly-v1",
        "pure_python": True,
        "site_packages_allowed": False,
        "network_allowed": False,
        "transaction_log_recovery_included": False,
        "registry_log_file_included": False,
    }:
        raise _integrity("Registry Tool Pack closure policy is invalid.")

    files = value.get("files")
    if type(files) is not list or len(files) != REGISTRY_TOOLPACK_FILE_COUNT:
        raise _integrity("Registry Tool Pack file manifest is invalid.")
    normalized: list[dict[str, Any]] = []
    seen_casefold: set[str] = set()
    for item in files:
        if type(item) is not dict or set(item) != _FILE_KEYS:
            raise _integrity("Registry Tool Pack file entry is invalid.")
        relative_path = _validate_relative_file_path(item.get("path"))
        size = item.get("size")
        digest = item.get("sha256")
        if (
            type(size) is not int
            or size <= 0
            or REGISTRY_TOOLPACK_EXPECTED_FILES.get(relative_path) != size
        ):
            raise _integrity("Registry Tool Pack file size is invalid.")
        if type(digest) is not str or not _SHA256_PATTERN.fullmatch(digest):
            raise _integrity("Registry Tool Pack file hash is invalid.")
        folded = relative_path.casefold()
        if folded in seen_casefold:
            raise _integrity(
                "Registry Tool Pack file paths collide case-insensitively."
            )
        seen_casefold.add(folded)
        normalized.append(
            {"path": relative_path, "size": size, "sha256": digest}
        )
    normalized.sort(key=lambda item: item["path"])
    if [item["path"] for item in normalized] != sorted(
        REGISTRY_TOOLPACK_EXPECTED_FILES
    ):
        raise _integrity("Registry Tool Pack exact file closure is invalid.")
    if sum(item["size"] for item in normalized) != REGISTRY_TOOLPACK_TOTAL_BYTES:
        raise _integrity("Registry Tool Pack aggregate size is invalid.")
    if not hmac.compare_digest(
        _files_manifest_digest(normalized),
        manifest_sha256,
    ):
        raise _integrity("Registry Tool Pack manifest digest is invalid.")
    return normalized


def _require_supported_platform() -> None:
    machine = platform.machine().strip().lower()
    if os.name != "nt" or machine not in _SUPPORTED_MACHINE_NAMES:
        raise RegistryToolPackPlatformUnsupported(
            "registry_tool_pack_platform_unsupported",
            "Registry Hive Tool Pack v1 requires Windows x64.",
        )


def _files_manifest_digest(files: list[dict[str, Any]]) -> str:
    value = "".join(
        f"{item['path']}|{item['size']}|{item['sha256']}\n"
        for item in sorted(files, key=lambda item: item["path"])
    )
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _validate_relative_file_path(value: Any) -> str:
    if type(value) is not str or not value or "\\" in value:
        raise _integrity("Registry Tool Pack file path is invalid.")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or str(path) != value
        or any(part in {"", ".", ".."} for part in path.parts)
        or ":" in value
        or "\x00" in value
    ):
        raise _integrity("Registry Tool Pack file path is unsafe.")
    return value


def _collect_actual_files(root: Path) -> dict[str, Path]:
    try:
        candidates = sorted(root.rglob("*"))
    except OSError as exc:
        raise _integrity("Registry Tool Pack directory is unreadable.") from exc
    result: dict[str, Path] = {}
    seen_casefold: set[str] = set()
    for candidate in candidates:
        relative = candidate.relative_to(root).as_posix()
        folded = relative.casefold()
        if folded in seen_casefold:
            raise _integrity(
                "Registry Tool Pack files collide case-insensitively."
            )
        seen_casefold.add(folded)
        candidate_stat = _lstat_no_reparse(candidate)
        if stat.S_ISDIR(candidate_stat.st_mode):
            continue
        if not stat.S_ISREG(candidate_stat.st_mode):
            raise _integrity("Registry Tool Pack must contain only regular files.")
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
        raise _integrity("Registry Tool Pack path escapes TRACEUSB_HOME.") from exc
    if not candidate.exists():
        raise RegistryToolPackUnavailable(
            missing_code,
            "Registry Tool Pack is not available.",
        )
    _assert_no_reparse_ancestors(home, candidate)
    try:
        resolved_home = home.resolve(strict=True)
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(resolved_home)
    except (OSError, ValueError) as exc:
        raise _integrity(
            "Registry Tool Pack path cannot be resolved safely."
        ) from exc
    if not _paths_equal(resolved, candidate):
        raise _integrity("Registry Tool Pack path must not use an alias.")
    if expect_file and not resolved.is_file():
        raise _integrity("Registry Tool Pack lock must be a regular file.")
    if not expect_file and not resolved.is_dir():
        raise _integrity("Registry Tool Pack root must be a directory.")
    return resolved


def _assert_no_reparse_ancestors(root: Path, candidate: Path) -> None:
    root_abs = Path(os.path.abspath(root))
    candidate_abs = Path(os.path.abspath(candidate))
    try:
        relative = candidate_abs.relative_to(root_abs)
    except ValueError as exc:
        raise _integrity("Registry Tool Pack path escapes TRACEUSB_HOME.") from exc
    cursor = root_abs
    _lstat_no_reparse(cursor)
    for part in relative.parts:
        cursor = cursor / part
        _lstat_no_reparse(cursor)


def _canonical_regular_file(path: Path) -> os.stat_result:
    item_stat = _lstat_no_reparse(path)
    if not stat.S_ISREG(item_stat.st_mode) or item_stat.st_nlink != 1:
        raise _integrity(
            "Registry Tool Pack entry must be a private regular file."
        )
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise _integrity(
            "Registry Tool Pack file cannot be resolved safely."
        ) from exc
    if not _paths_equal(resolved, path):
        raise _integrity("Registry Tool Pack file must not use an alias.")
    return item_stat


def _lstat_no_reparse(path: Path) -> os.stat_result:
    try:
        item_stat = path.lstat()
    except OSError as exc:
        raise _integrity(
            "Registry Tool Pack path metadata is unavailable."
        ) from exc
    if stat.S_ISLNK(item_stat.st_mode) or (
        int(getattr(item_stat, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE
    ):
        raise _integrity("Registry Tool Pack paths must not use reparse points.")
    return item_stat


def _read_bounded_file(path: Path, *, max_bytes: int) -> bytes:
    _canonical_regular_file(path)
    try:
        if path.stat().st_size > max_bytes:
            raise _integrity("Registry Tool Pack lock exceeds the size limit.")
        return path.read_bytes()
    except OSError as exc:
        raise _integrity("Registry Tool Pack lock is unreadable.") from exc


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise _integrity("Registry Tool Pack file cannot be hashed.") from exc
    return digest.hexdigest()


def _paths_equal(left: Path, right: Path) -> bool:
    return os.path.normcase(os.path.normpath(str(left))) == os.path.normcase(
        os.path.normpath(str(right))
    )


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate Registry Tool Pack lock key.")
        result[key] = value
    return result


def _reject_non_finite(value: str) -> Any:
    raise ValueError(f"Non-finite Registry Tool Pack JSON value: {value}")


def _integrity(message: str) -> RegistryToolPackIntegrityError:
    return RegistryToolPackIntegrityError(
        "registry_tool_pack_integrity_failed",
        message,
    )


__all__ = [
    "REGISTRY_TOOLPACK_COMMIT",
    "REGISTRY_TOOLPACK_DIRECTORY",
    "REGISTRY_TOOLPACK_LOCK_REL_PATH",
    "REGISTRY_TOOLPACK_REL_PATH",
    "REGISTRY_TOOLPACK_TOTAL_BYTES",
    "RegistryToolPack",
    "RegistryToolPackIntegrityError",
    "RegistryToolPackPlatformUnsupported",
    "RegistryToolPackReadiness",
    "RegistryToolPackUnavailable",
    "inspect_registry_toolpack",
    "resolve_registry_toolpack",
    "validate_registry_toolpack_lock",
]
