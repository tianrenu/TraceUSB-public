#!/usr/bin/env python3
"""Build a sanitized third-party source-review evidence pack.

The generator is offline and stdlib-only. It consumes a private pip resolver
report plus its TraceUSB capture manifest, but never copies raw URLs, absolute
paths, freeform license text, or environment-variable values into the pack.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Sequence


SCHEMA_VERSION = "traceusb.third_party_review_pack.v1"
CAPTURE_SCHEMA_VERSION = "traceusb.python_resolver_capture.v1"
CAPTURE_PROFILE = {
    "resolver": "pip-install-dry-run",
    "ignore_installed": True,
    "no_input": True,
    "editable_project": "backend[dev]",
    "requirements_files": ["packaging/requirements-build.txt"],
}

REQUIRED_INPUTS = (
    "backend/pyproject.toml",
    "packaging/requirements-runtime.txt",
    "packaging/requirements-build.txt",
    "frontend/package.json",
    "frontend/package-lock.json",
    "LICENSE",
    "NOTICE",
    "THIRD_PARTY_NOTICES.md",
    "runtime/agent/codex-source.lock.json",
    "runtime/agent/config/traceusb-runtime.toml",
    "runtime/agent/patches/codex-b24aa201-traceusb-runtime-call-id.patch",
    "runtime/agent/patches/cargo-xwin-0.23.0-clang-resource-intrinsics.patch",
    "runtime/agent/licenses/cargo-xwin-0.23.0-LICENSE",
)

CAPTURE_INPUTS = (
    "backend/pyproject.toml",
    "packaging/requirements-runtime.txt",
    "packaging/requirements-build.txt",
)

SOURCE_LOCK_HASH_MAPPING = {
    "runtime_config_sha256": "runtime/agent/config/traceusb-runtime.toml",
    "source_patch_sha256": (
        "runtime/agent/patches/"
        "codex-b24aa201-traceusb-runtime-call-id.patch"
    ),
    "driver_patch_sha256": (
        "runtime/agent/patches/"
        "cargo-xwin-0.23.0-clang-resource-intrinsics.patch"
    ),
}
RELEASE_ONLY_HASH_KEYS = (
    "runtime_binary_sha256",
    "driver_binary_sha256",
    "license_sha256",
    "notice_sha256",
)

ASSET_SUFFIXES = {
    ".bmp",
    ".doc",
    ".docx",
    ".gif",
    ".ico",
    ".jpeg",
    ".jpg",
    ".odt",
    ".otf",
    ".pdf",
    ".png",
    ".ppt",
    ".pptx",
    ".svg",
    ".ttf",
    ".webp",
    ".woff",
    ".woff2",
    ".xls",
    ".xlsx",
}

REQUIREMENT_NAME_PATTERN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
SAFE_LICENSE_PATTERN = re.compile(r"^[A-Za-z0-9 .()+,:/_-]{1,128}$")
SAFE_METADATA_TEXT_PATTERN = re.compile(r"^[A-Za-z0-9 .():,+_~<>=!*/-]{1,160}$")
SAFE_HASH_ALGORITHM_PATTERN = re.compile(r"^[A-Za-z0-9]{1,16}$")
SAFE_HEX_DIGEST_PATTERN = re.compile(r"^[0-9A-Fa-f]{32,256}$")
NPM_PACKAGE_NAME_PATTERN = re.compile(
    r"^(?:@[A-Za-z0-9._-]+/)?[A-Za-z0-9._-]+$"
)
RFC3339_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)


@dataclass(frozen=True)
class Finding:
    id: str
    severity: str
    rule_id: str
    path: str
    message: str
    evidence_fingerprint: str


class PackFailure(RuntimeError):
    """Raised when the pack cannot be generated completely."""


class FindingBuilder:
    def __init__(self) -> None:
        self._items: list[Finding] = []
        self._dedupe: set[tuple[str, str, str]] = set()

    def add(
        self,
        severity: str,
        rule_id: str,
        path: str,
        message: str,
        evidence: object,
    ) -> None:
        fingerprint = _sha256(_canonical_json_bytes(evidence))[:12]
        key = (rule_id, path, fingerprint)
        if key in self._dedupe:
            return
        self._dedupe.add(key)
        self._items.append(
            Finding(
                id=f"TPR-{len(self._items) + 1:04d}",
                severity=severity,
                rule_id=rule_id,
                path=path,
                message=message,
                evidence_fingerprint=fingerprint,
            )
        )

    @property
    def items(self) -> list[Finding]:
        order = {"blocker": 0, "manual_review": 1, "warning": 2}
        return sorted(
            self._items,
            key=lambda item: (
                order[item.severity],
                item.rule_id,
                item.path,
                item.evidence_fingerprint,
            ),
        )


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _normalize_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def _requirement_name(value: str) -> str:
    match = REQUIREMENT_NAME_PATTERN.match(value)
    if not match:
        raise PackFailure("invalid Python requirement syntax")
    return _normalize_name(match.group(1))


def _normalize_requirement(value: str) -> str:
    return re.sub(r"\s+", "", value).lower().replace("_", "-")


def _read_requirements(path: Path) -> list[str]:
    result = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            result.append(stripped)
    return result


def _run_git(repo: Path, args: Sequence[str]) -> bytes:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != 0:
        raise PackFailure(f"git {' '.join(args)} failed")
    return completed.stdout


def _tracked_files(repo: Path) -> list[str]:
    payload = _run_git(repo, ["ls-files", "-z"])
    return sorted(
        item.decode("utf-8", errors="surrogateescape")
        for item in payload.split(b"\0")
        if item
    )


def _is_ignored(repo: Path, path: Path) -> bool:
    try:
        relative = path.resolve().relative_to(repo).as_posix()
    except ValueError:
        return True
    completed = subprocess.run(
        ["git", "check-ignore", "--no-index", "--", relative],
        cwd=repo,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return completed.returncode == 0


def _require_private_path(repo: Path, path: Path) -> Path:
    resolved = path.resolve()
    if not _is_ignored(repo, resolved):
        raise PackFailure(
            "third-party review inputs/outputs inside the repository "
            "must use an ignored path"
        )
    return resolved


def _file_record(repo: Path, relative: str) -> dict[str, object]:
    path = repo / relative
    if not path.is_file():
        raise PackFailure(f"required input missing: {relative}")
    payload = path.read_bytes()
    return {
        "path": relative,
        "bytes": len(payload),
        "sha256": _sha256(payload),
    }


def _component_id(ecosystem: str, name: str, version: str) -> str:
    digest = _sha256(
        _canonical_json_bytes(
            {
                "ecosystem": ecosystem,
                "name": _normalize_name(name),
                "version": version,
            }
        )
    )
    prefix = {"python": "TP-PY-", "npm": "TP-NPM-"}[ecosystem]
    return prefix + digest[:12]


def _safe_license_value(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = " ".join(value.split())
    if SAFE_LICENSE_PATTERN.fullmatch(normalized):
        return normalized
    return None


def _safe_metadata_text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = " ".join(value.split())
    if "://" in normalized or "\\" in normalized:
        return None
    if SAFE_METADATA_TEXT_PATTERN.fullmatch(normalized):
        return normalized
    return None


def _safe_archive_hashes(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    result = {}
    for algorithm, digest in value.items():
        algorithm_text = str(algorithm).lower()
        digest_text = str(digest)
        if SAFE_HASH_ALGORITHM_PATTERN.fullmatch(
            algorithm_text
        ) and SAFE_HEX_DIGEST_PATTERN.fullmatch(digest_text):
            result[algorithm_text] = digest_text.lower()
    return dict(sorted(result.items()))


def _validate_captured_at(value: object) -> str:
    if not isinstance(value, str) or not RFC3339_PATTERN.fullmatch(value):
        raise PackFailure("capture manifest captured_at is not RFC3339")
    parsed = datetime.fromisoformat(
        value[:-1] + "+00:00" if value.endswith("Z") else value
    )
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PackFailure("capture manifest captured_at lacks timezone")
    return value


def _capture_input_inventory(repo: Path) -> list[dict[str, object]]:
    return [_file_record(repo, path) for path in CAPTURE_INPUTS]


def _load_capture(
    repo: Path,
    report_path: Path,
    capture_path: Path,
    *,
    head: str,
) -> tuple[dict[str, object], dict[str, object], str]:
    report_path = _require_private_path(repo, report_path)
    capture_path = _require_private_path(repo, capture_path)
    try:
        report_bytes = report_path.read_bytes()
        report = json.loads(report_bytes.decode("utf-8-sig"))
        capture = json.loads(capture_path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise PackFailure("Python resolver report/capture is missing") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PackFailure("Python resolver report/capture is not valid JSON") from exc
    if not isinstance(capture, dict):
        raise PackFailure("capture manifest root must be an object")
    required_capture_keys = {
        "schema_version",
        "head",
        "capture_profile",
        "inputs",
        "python",
        "report_file",
        "report_sha256",
        "capture_id",
        "captured_at",
    }
    if set(capture) != required_capture_keys:
        raise PackFailure("capture manifest fields do not match the schema")
    if capture["schema_version"] != CAPTURE_SCHEMA_VERSION:
        raise PackFailure("capture manifest schema_version mismatch")
    if capture["head"] != head:
        raise PackFailure("capture manifest HEAD is stale")
    if capture["capture_profile"] != CAPTURE_PROFILE:
        raise PackFailure("capture profile mismatch")
    if capture["inputs"] != _capture_input_inventory(repo):
        raise PackFailure("capture input hashes are stale")
    if capture["report_file"] != report_path.name:
        raise PackFailure("capture report_file does not match the supplied report")
    report_sha256 = _sha256(report_bytes)
    if capture["report_sha256"] != report_sha256:
        raise PackFailure("capture report SHA256 mismatch")
    if not isinstance(report, dict) or not isinstance(report.get("install"), list):
        raise PackFailure("pip report schema is incomplete")
    if not report["install"]:
        raise PackFailure("pip report install set is empty")
    _validate_captured_at(capture["captured_at"])
    python_capture = capture["python"]
    if not isinstance(python_capture, dict) or set(python_capture) != {
        "implementation",
        "version",
        "platform",
        "machine",
    }:
        raise PackFailure("capture Python environment fields are invalid")
    if not all(
        _safe_metadata_text(value) is not None
        for value in python_capture.values()
    ):
        raise PackFailure("capture Python environment contains unsafe metadata")
    core = {
        key: capture[key]
        for key in (
            "schema_version",
            "head",
            "capture_profile",
            "inputs",
            "python",
            "report_file",
            "report_sha256",
        )
    }
    if capture["capture_id"] != "TPPY-" + _sha256(
        _canonical_json_bytes(core)
    )[:12]:
        raise PackFailure("capture_id mismatch")
    return report, capture, report_sha256


def _python_surfaces(repo: Path) -> dict[str, object]:
    pyproject = tomllib.loads(
        (repo / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    )
    project = pyproject.get("project", {})
    runtime = list(project.get("dependencies", []))
    dev = list(project.get("optional-dependencies", {}).get("dev", []))
    build_system = list(pyproject.get("build-system", {}).get("requires", []))
    packaging_runtime = _read_requirements(
        repo / "packaging" / "requirements-runtime.txt"
    )
    packaging_build = _read_requirements(
        repo / "packaging" / "requirements-build.txt"
    )
    return {
        "project_name": _normalize_name(str(project.get("name") or "")),
        "runtime": runtime,
        "dev": dev,
        "build_system": build_system,
        "packaging_runtime": packaging_runtime,
        "packaging_build": packaging_build,
    }


def _python_inventory(
    repo: Path,
    report: dict[str, object],
    builder: FindingBuilder,
) -> dict[str, object]:
    surfaces = _python_surfaces(repo)
    runtime_normalized = {
        _normalize_requirement(item) for item in surfaces["runtime"]
    }
    packaging_runtime_normalized = {
        _normalize_requirement(item) for item in surfaces["packaging_runtime"]
    }
    if runtime_normalized != packaging_runtime_normalized:
        builder.add(
            "blocker",
            "python_runtime_surface_mismatch",
            "backend/pyproject.toml",
            "backend runtime dependencies与packaging runtime requirements不一致。",
            {
                "backend": sorted(runtime_normalized),
                "packaging": sorted(packaging_runtime_normalized),
            },
        )

    records_by_name: dict[str, dict[str, object]] = {}
    for raw in report["install"]:
        if not isinstance(raw, dict) or not isinstance(raw.get("metadata"), dict):
            builder.add(
                "blocker",
                "python_resolver_entry_invalid",
                "<private-pip-report>",
                "pip resolver entry缺少metadata。",
                "invalid-entry",
            )
            continue
        metadata = raw["metadata"]
        name_raw = metadata.get("name")
        version_raw = metadata.get("version")
        if not isinstance(name_raw, str) or not isinstance(version_raw, str):
            builder.add(
                "blocker",
                "python_resolver_identity_missing",
                "<private-pip-report>",
                "pip resolver component缺少name/version。",
                metadata,
            )
            continue
        name = _normalize_name(name_raw)
        if name in records_by_name:
            builder.add(
                "blocker",
                "python_resolver_duplicate_name",
                "<private-pip-report>",
                "pip resolver包含重复normalized package name。",
                name,
            )
            continue
        records_by_name[name] = raw

    declared_requirements = [
        *surfaces["runtime"],
        *surfaces["dev"],
        *surfaces["packaging_build"],
    ]
    declared_names = {_requirement_name(item) for item in declared_requirements}
    missing_declared = sorted(declared_names - set(records_by_name))
    if missing_declared:
        builder.add(
            "blocker",
            "python_declared_component_missing",
            "<private-pip-report>",
            "pip resolver未覆盖全部声明的runtime/dev/build component。",
            missing_declared,
        )

    expected_requested = {
        surfaces["project_name"],
        *(_requirement_name(item) for item in surfaces["packaging_build"]),
    }
    actual_requested = {
        name
        for name, raw in records_by_name.items()
        if raw.get("requested") is True
    }
    if expected_requested != actual_requested:
        builder.add(
            "blocker",
            "python_requested_roots_mismatch",
            "<private-pip-report>",
            "pip resolver requested roots与固定capture profile不一致。",
            {
                "expected": sorted(expected_requested),
                "actual": sorted(actual_requested),
            },
        )

    components: list[dict[str, object]] = []
    missing_license_metadata = 0
    for name, raw in sorted(records_by_name.items()):
        if name == surfaces["project_name"]:
            continue
        metadata = raw["metadata"]
        version = str(metadata["version"])
        classifiers = sorted(
            safe
            for value in metadata.get("classifier", [])
            if isinstance(value, str) and value.startswith("License ::")
            if (safe := _safe_metadata_text(value)) is not None
        )
        expression = _safe_license_value(metadata.get("license_expression"))
        freeform_license = metadata.get("license")
        license_payload = {
            "expression": metadata.get("license_expression"),
            "license": freeform_license,
            "classifiers": classifiers,
        }
        license_present = bool(expression or freeform_license or classifiers)
        if not license_present:
            missing_license_metadata += 1
        archive_info = raw.get("download_info", {}).get("archive_info", {})
        archive_hashes = _safe_archive_hashes(archive_info.get("hashes", {}))
        components.append(
            {
                "component_id": _component_id("python", name, version),
                "name": name,
                "version": version,
                "requested": raw.get("requested") is True,
                "archive_hashes": archive_hashes,
                "license_expression": expression,
                "license_classifiers": classifiers,
                "license_metadata_present": license_present,
                "license_metadata_sha256": _sha256(
                    _canonical_json_bytes(license_payload)
                ),
                "requires_python": (
                    _safe_metadata_text(metadata.get("requires_python"))
                ),
            }
        )

    builder.add(
        "manual_review",
        "python_license_review",
        "<python-resolution>",
        "Python resolved component许可证、NOTICE与source-only义务需要人工复核。",
        [(item["name"], item["version"]) for item in components],
    )
    builder.add(
        "manual_review",
        "python_range_resolution_not_locked",
        "backend/pyproject.toml",
        "Python依赖仍为range；本次platform resolver snapshot不是hash-locked set。",
        declared_requirements,
    )
    if missing_license_metadata:
        builder.add(
            "manual_review",
            "python_license_metadata_missing",
            "<python-resolution>",
            f"{missing_license_metadata}个Python component缺少license metadata。",
            [
                item["component_id"]
                for item in components
                if not item["license_metadata_present"]
            ],
        )

    return {
        "surfaces": surfaces,
        "resolved_count": len(components),
        "missing_license_metadata_count": missing_license_metadata,
        "components": components,
    }


def _npm_name_from_lock_path(path: str) -> str:
    normalized = path.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if (
        normalized.startswith("/")
        or ".." in pure.parts
        or "node_modules/" not in normalized
    ):
        raise PackFailure("npm lock path is not a node_modules path")
    name = normalized.rsplit("node_modules/", 1)[1]
    if not NPM_PACKAGE_NAME_PATTERN.fullmatch(name):
        raise PackFailure("npm lock path contains an invalid package name")
    return name


def _parse_integrity(value: object) -> dict[str, str]:
    if not isinstance(value, str):
        return {}
    result: dict[str, str] = {}
    for token in value.split():
        if "-" not in token:
            continue
        algorithm, digest = token.split("-", 1)
        if re.fullmatch(r"[A-Za-z0-9]+", algorithm) and re.fullmatch(
            r"[A-Za-z0-9+/=_-]+", digest
        ):
            result[algorithm.lower()] = digest
    return dict(sorted(result.items()))


def _npm_inventory(
    repo: Path,
    builder: FindingBuilder,
) -> dict[str, object]:
    package_json = json.loads(
        (repo / "frontend" / "package.json").read_text(encoding="utf-8")
    )
    package_lock = json.loads(
        (repo / "frontend" / "package-lock.json").read_text(encoding="utf-8")
    )
    package_direct = dict(package_json.get("dependencies", {}))
    package_dev = dict(package_json.get("devDependencies", {}))
    lock_packages = package_lock.get("packages", {})
    lock_root = lock_packages.get("", {})
    lock_direct = dict(lock_root.get("dependencies", {}))
    lock_dev = dict(lock_root.get("devDependencies", {}))
    if package_direct != lock_direct or package_dev != lock_dev:
        builder.add(
            "blocker",
            "npm_root_surface_mismatch",
            "frontend/package-lock.json",
            "package.json与package-lock root dependency maps不一致。",
            {
                "package_direct": package_direct,
                "package_dev": package_dev,
                "lock_direct": lock_direct,
                "lock_dev": lock_dev,
            },
        )

    grouped: dict[tuple[str, str], list[tuple[str, dict[str, object]]]] = {}
    for path, metadata in sorted(lock_packages.items()):
        if not path:
            continue
        if not isinstance(metadata, dict):
            builder.add(
                "blocker",
                "npm_lock_entry_invalid",
                "frontend/package-lock.json",
                "npm lock entry不是object。",
                path,
            )
            continue
        try:
            name = _normalize_name(_npm_name_from_lock_path(path))
        except PackFailure:
            builder.add(
                "blocker",
                "npm_lock_path_invalid",
                "frontend/package-lock.json",
                "npm lock path无法确定package name。",
                path,
            )
            continue
        version = metadata.get("version")
        license_value = metadata.get("license")
        if not isinstance(version, str) or not version:
            builder.add(
                "blocker",
                "npm_version_missing",
                "frontend/package-lock.json",
                "npm lock component缺少version。",
                path,
            )
            continue
        if not isinstance(license_value, str) or not license_value:
            builder.add(
                "blocker",
                "npm_license_missing",
                "frontend/package-lock.json",
                "npm lock component缺少license metadata。",
                path,
            )
        grouped.setdefault((name, version), []).append((path, metadata))

    components: list[dict[str, object]] = []
    missing_integrity = 0
    license_counts: Counter[str] = Counter()
    for (name, version), instances in sorted(grouped.items()):
        licenses = {
            str(metadata.get("license") or "UNKNOWN")
            for _, metadata in instances
        }
        if len(licenses) != 1:
            builder.add(
                "blocker",
                "npm_component_license_conflict",
                "frontend/package-lock.json",
                "同一npm name/version出现冲突license metadata。",
                {"name": name, "version": version, "licenses": sorted(licenses)},
            )
        license_raw = sorted(licenses)[0]
        license_display = _safe_license_value(license_raw)
        integrity_hashes = [
            _parse_integrity(metadata.get("integrity"))
            for _, metadata in instances
        ]
        if not all(integrity_hashes):
            missing_integrity += 1
        license_counts[license_display or "UNSAFE_OR_UNKNOWN"] += 1
        instance_paths = [path for path, _ in instances]
        dependency_names = sorted(
            {
                _normalize_name(dep)
                for _, metadata in instances
                for dep in metadata.get("dependencies", {})
            }
        )
        direct_scope = (
            "runtime"
            if name in {_normalize_name(item) for item in package_direct}
            else (
                "dev"
                if name in {_normalize_name(item) for item in package_dev}
                else None
            )
        )
        components.append(
            {
                "component_id": _component_id("npm", name, version),
                "name": name,
                "version": version,
                "lock_paths": instance_paths,
                "license": license_display,
                "license_metadata_sha256": _sha256(
                    _canonical_json_bytes(license_raw)
                ),
                "direct_scope": direct_scope,
                "dev_scope": any(
                    bool(metadata.get("dev") or metadata.get("devOptional"))
                    for _, metadata in instances
                ),
                "optional": any(
                    bool(metadata.get("optional")) for _, metadata in instances
                ),
                "integrity_hashes": integrity_hashes,
                "dependency_names": dependency_names,
            }
        )

    builder.add(
        "manual_review",
        "npm_license_review",
        "frontend/package-lock.json",
        "npm locked component许可证、NOTICE与attribution需要人工复核。",
        [(item["name"], item["version"]) for item in components],
    )
    if missing_integrity:
        builder.add(
            "manual_review",
            "npm_integrity_missing",
            "frontend/package-lock.json",
            f"{missing_integrity}个npm component缺少registry integrity metadata。",
            [
                item["component_id"]
                for item in components
                if not all(item["integrity_hashes"])
            ],
        )
    return {
        "lockfile_version": package_lock.get("lockfileVersion"),
        "component_count": len(components),
        "missing_integrity_count": missing_integrity,
        "license_counts": dict(sorted(license_counts.items())),
        "components": components,
    }


def _provenance_inventory(
    repo: Path,
    tracked: Sequence[str],
    input_by_path: dict[str, dict[str, object]],
    builder: FindingBuilder,
) -> dict[str, object]:
    source_lock = json.loads(
        (repo / "runtime" / "agent" / "codex-source.lock.json").read_text(
            encoding="utf-8"
        )
    )
    repository_valid = (
        source_lock.get("repository") == "https://github.com/openai/codex"
    )
    if (
        not repository_valid
        or source_lock.get("license") != "Apache-2.0"
        or not re.fullmatch(
            r"[0-9a-f]{40}", str(source_lock.get("commit") or "")
        )
    ):
        builder.add(
            "blocker",
            "codex_source_lock_identity_invalid",
            "runtime/agent/codex-source.lock.json",
            "Codex source lock commit/license无效。",
            {
                "license": source_lock.get("license"),
                "commit": source_lock.get("commit"),
                "repository_valid": repository_valid,
            },
        )
    release_artifacts = source_lock.get("release_artifacts", {})
    source_mappings: list[dict[str, object]] = []
    for key, relative in SOURCE_LOCK_HASH_MAPPING.items():
        actual = input_by_path[relative]["sha256"]
        expected = release_artifacts.get(key)
        matches = expected == actual
        if not matches:
            builder.add(
                "blocker",
                "codex_source_hash_mismatch",
                relative,
                f"source-only provenance hash与source lock的{key}不一致。",
                {"key": key, "expected": expected, "actual": actual},
            )
        source_mappings.append(
            {
                "lock_key": key,
                "path": relative,
                "expected_sha256": expected,
                "actual_sha256": actual,
                "matches": matches,
            }
        )

    release_only = {
        key: release_artifacts.get(key) for key in RELEASE_ONLY_HASH_KEYS
    }
    if any(
        not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
        for value in release_only.values()
    ):
        builder.add(
            "blocker",
            "codex_release_only_hash_invalid",
            "runtime/agent/codex-source.lock.json",
            "release-only sidecar hash字段无效。",
            release_only,
        )

    vendored_rs = sorted(
        path
        for path in tracked
        if path.startswith("runtime/agent/") and path.endswith(".rs")
    )
    if vendored_rs:
        builder.add(
            "manual_review",
            "codex_vendored_source_modification_mapping",
            "runtime/agent",
            "检测到vendored Codex .rs，需人工复核Apache modification mapping。",
            vendored_rs,
        )
    builder.add(
        "manual_review",
        "codex_patch_only_provenance_review",
        "runtime/agent/codex-source.lock.json",
        "Codex patch-only Apache-2.0 attribution与NOTICE充分性需要人工复核。",
        source_mappings,
    )
    return {
        "boundary": "vendored_source" if vendored_rs else "patch_only",
        "upstream_repository": (
            "https://github.com/openai/codex" if repository_valid else None
        ),
        "upstream_commit": source_lock.get("commit"),
        "upstream_license": source_lock.get("license"),
        "source_only_hash_mappings": source_mappings,
        "release_only_future_binary_gate": release_only,
        "vendored_rs_files": vendored_rs,
    }


def _asset_inventory(
    repo: Path,
    tracked: Sequence[str],
    builder: FindingBuilder,
) -> list[dict[str, object]]:
    assets = []
    for relative in tracked:
        if PurePosixPath(relative).suffix.lower() not in ASSET_SUFFIXES:
            continue
        payload = (repo / relative).read_bytes()
        digest = _sha256(payload)
        assets.append(
            {
                "component_id": "TP-ASSET-" + digest[:12],
                "path": relative,
                "bytes": len(payload),
                "sha256": digest,
            }
        )
    if assets:
        builder.add(
            "manual_review",
            "asset_source_license_review",
            "<tracked-assets>",
            f"{len(assets)}个tracked asset需要人工确认来源与许可证。",
            [item["component_id"] for item in assets],
        )
    return assets


def build_pack(
    repo: Path,
    *,
    python_report: Path,
    python_capture: Path,
) -> dict[str, object]:
    repo = repo.resolve()
    if not (repo / ".git").is_dir():
        raise PackFailure(f"not a Git repository: {repo}")
    head = _run_git(repo, ["rev-parse", "HEAD"]).decode("ascii").strip()
    branch = (
        _run_git(repo, ["branch", "--show-current"])
        .decode("utf-8", errors="replace")
        .strip()
    )
    clean = not bool(_run_git(repo, ["status", "--porcelain=v1"]).strip())
    tracked = _tracked_files(repo)

    inputs = [_file_record(repo, relative) for relative in REQUIRED_INPUTS]
    input_by_path = {item["path"]: item for item in inputs}
    builder = FindingBuilder()
    report, capture, report_sha256 = _load_capture(
        repo,
        python_report,
        python_capture,
        head=head,
    )
    python_inventory = _python_inventory(repo, report, builder)
    npm_inventory = _npm_inventory(repo, builder)
    provenance_inventory = _provenance_inventory(
        repo, tracked, input_by_path, builder
    )
    assets = _asset_inventory(repo, tracked, builder)
    for asset in assets:
        inputs.append(
            {
                "path": asset["path"],
                "bytes": asset["bytes"],
                "sha256": asset["sha256"],
            }
        )
    inputs.sort(key=lambda item: item["path"])

    repository_state_sha256 = _sha256(
        _canonical_json_bytes({"head": head, "inputs": inputs})
    )
    capture_sha256 = _sha256(
        _canonical_json_bytes(
            {
                "capture_id": capture["capture_id"],
                "report_sha256": report_sha256,
                "python": capture["python"],
            }
        )
    )
    inventories = {
        "python": python_inventory,
        "npm": npm_inventory,
        "codex_runtime_provenance": provenance_inventory,
        "assets": {"count": len(assets), "components": assets},
    }
    pack_digest = _sha256(
        _canonical_json_bytes(
            {
                "repository_state_sha256": repository_state_sha256,
                "capture_sha256": capture_sha256,
                "inventories": inventories,
            }
        )
    )
    pack_id = "TPRP-" + pack_digest[:12]

    findings = builder.items
    blockers = sum(item.severity == "blocker" for item in findings)
    manual = sum(item.severity == "manual_review" for item in findings)
    warnings = sum(item.severity == "warning" for item in findings)
    status = "fail" if blockers else "manual_review_required"
    environment_keys = (
        "implementation_name",
        "implementation_version",
        "os_name",
        "platform_machine",
        "platform_python_implementation",
        "python_full_version",
        "python_version",
        "sys_platform",
    )
    report_environment = report.get("environment", {})
    sanitized_environment = {
        key: safe
        for key in environment_keys
        if (safe := _safe_metadata_text(report_environment.get(key))) is not None
    }
    pip_report_version = _safe_metadata_text(report.get("version"))
    pip_version = _safe_metadata_text(report.get("pip_version"))
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "pack_id": pack_id,
        "repository": {
            "head": head,
            "branch": branch,
            "working_tree_clean": clean,
            "repository_state_sha256": repository_state_sha256,
            "inputs": inputs,
        },
        "capture": {
            "capture_id": capture["capture_id"],
            "captured_at": capture["captured_at"],
            "capture_sha256": capture_sha256,
            "report_sha256": report_sha256,
            "pip_report_version": pip_report_version,
            "pip_version": pip_version,
            "python": capture["python"],
            "pip_environment": sanitized_environment,
        },
        "summary": {
            "blockers": blockers,
            "manual_reviews": manual,
            "warnings": warnings,
            "python_components": python_inventory["resolved_count"],
            "python_missing_license_metadata": python_inventory[
                "missing_license_metadata_count"
            ],
            "npm_components": npm_inventory["component_count"],
            "npm_missing_integrity": npm_inventory["missing_integrity_count"],
            "tracked_assets": len(assets),
        },
        "findings": [asdict(item) for item in findings],
        "inventories": inventories,
        "manual_review_ledger_reference": {
            "evidence_ref": pack_id,
            "instruction": (
                "现有aggregate Python/npm manual Finding只引用该pack_id；"
                "不要把per-component IDs逐项写入Ledger。"
            ),
        },
        "limitations": [
            "本pack是source-only engineering evidence，不是法律意见或SBOM。",
            "Python requirements仍为range；capture只代表指定平台和时间的resolver结果。",
            "pip index/mirror配置不进入pack；operator仍需确认capture来源与新鲜度。",
            "npm integrity可能由mirror生成，不等于canonical registry provenance证明。",
            "binary payload、PyInstaller bundle和Codex Runtime binary不在本pack范围。",
            "状态manual_review_required不表示visibility-ready，仍需Ledger与用户最终批准。",
        ],
    }


def render_markdown(report: dict[str, object]) -> str:
    summary = report["summary"]
    headline = (
        "FAIL — NOT VISIBILITY-READY"
        if report["status"] == "fail"
        else "MANUAL REVIEW REQUIRED — NOT VISIBILITY-READY"
    )
    lines = [
        "# TraceUSB Third-Party Review Evidence Pack",
        "",
        f"**{headline}**",
        "",
        f"- Schema: `{report['schema_version']}`",
        f"- Pack ID: `{report['pack_id']}`",
        f"- HEAD: `{report['repository']['head']}`",
        f"- Working tree clean: `{report['repository']['working_tree_clean']}`",
        (
            "- Findings: "
            f"blockers=`{summary['blockers']}`, "
            f"manual_reviews=`{summary['manual_reviews']}`, "
            f"warnings=`{summary['warnings']}`"
        ),
        (
            "- Python: "
            f"components=`{summary['python_components']}`, "
            "missing_license_metadata="
            f"`{summary['python_missing_license_metadata']}`"
        ),
        (
            "- npm: "
            f"components=`{summary['npm_components']}`, "
            f"missing_integrity=`{summary['npm_missing_integrity']}`"
        ),
        f"- Tracked assets: `{summary['tracked_assets']}`",
        "",
        "Python dependencies are ranged, not hash-locked. "
        "Resolver capture is platform/time specific.",
        "",
        "## Resolver capture",
        "",
        f"- Capture ID: `{report['capture']['capture_id']}`",
        f"- Captured at: `{report['capture']['captured_at']}`",
        f"- Capture SHA256: `{report['capture']['capture_sha256']}`",
        f"- Report SHA256: `{report['capture']['report_sha256']}`",
        f"- pip report version: `{report['capture']['pip_report_version'] or 'unknown'}`",
        f"- pip version: `{report['capture']['pip_version'] or 'unknown'}`",
        f"- Environment: `{json.dumps(report['capture']['pip_environment'], sort_keys=True)}`",
        "",
        "## Findings",
        "",
    ]
    for item in report["findings"]:
        lines.extend(
            [
                f"### {item['id']} `{item['severity']}` / `{item['rule_id']}`",
                "",
                f"- Path: `{item['path']}`",
                f"- Evidence fingerprint: `{item['evidence_fingerprint']}`",
                f"- {item['message']}",
                "",
            ]
        )
    lines.extend(
        [
            "## License metadata counts",
            "",
            "| npm license metadata | Components |",
            "|---|---:|",
        ]
    )
    for license_name, count in report["inventories"]["npm"][
        "license_counts"
    ].items():
        lines.append(f"| `{license_name}` | {count} |")
    lines.extend(
        [
            "",
            "## Manual Review Ledger integration",
            "",
            (
                "Aggregate Python/npm Findings should cite only "
                f"`{report['pack_id']}` as one `evidence_ref`."
            ),
            "",
            "## Limitations",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.append("")
    return "\n".join(lines)


def _write_output(repo: Path, path: Path | None, content: str) -> None:
    if path is None:
        return
    resolved = _require_private_path(repo, path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(content, encoding="utf-8", newline="\n")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--python-report", type=Path, required=True)
    parser.add_argument("--python-capture", type=Path, required=True)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    repo = args.repo.resolve()
    try:
        report = build_pack(
            repo,
            python_report=args.python_report,
            python_capture=args.python_capture,
        )
        json_payload = (
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        )
        markdown = render_markdown(report)
        _write_output(repo, args.json_output, json_payload)
        _write_output(repo, args.markdown_output, markdown)
        print(
            "third_party_review_pack_status="
            f"{report['status']} pack_id={report['pack_id']} "
            f"blockers={report['summary']['blockers']} "
            f"manual_reviews={report['summary']['manual_reviews']} "
            f"python_components={report['summary']['python_components']} "
            f"npm_components={report['summary']['npm_components']} "
            f"npm_missing_integrity={report['summary']['npm_missing_integrity']}"
        )
        return 1 if report["status"] == "fail" else 0
    except (PackFailure, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"third_party_review_pack_status=error error={exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
