from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any, Iterable


LOCK_SCHEMA = "traceusb.codex_source_lock.v1"
COMPONENT_SCHEMA = "traceusb.agent_runtime_component.v1"
COMPONENT_NAME = "traceusb-agent-runtime"
UPSTREAM_REPOSITORY = "https://github.com/openai/codex"
UPSTREAM_LICENSE = "Apache-2.0"
BUILD_TARGET = "x86_64-pc-windows-msvc"
BUILD_DRIVER = "cargo-xwin-0.23.0-traceusb"
DRIVER_REPOSITORY = "https://github.com/rust-cross/cargo-xwin"
DRIVER_SOURCE_SHA256 = (
    "93e998f8c728d3f67f67321ba446f197296d2e8e24b0971d9ff132482b6ae4a2"
)
DRIVER_LOCK_SHA256 = (
    "d56d4314178e292c6804ab7a800bd0ffbc7cc9ee235928a25ea052b4019355a4"
)
DRIVER_PATCH_FILE = (
    "runtime/agent/patches/cargo-xwin-0.23.0-clang-resource-intrinsics.patch"
)
SOURCE_PATCH_FILE = (
    "runtime/agent/patches/codex-b24aa201-traceusb-runtime-call-id.patch"
)
SOURCE_PATCH_APPLY_MODE = "detached-worktree"
SOURCE_PATCH_FILES = [
    "codex-rs/core/src/mcp_tool_call.rs",
    "codex-rs/core/src/mcp_tool_call_tests.rs",
    "codex-rs/core/src/tools/parallel.rs",
]
RELEASE_ARTIFACT_KEYS = frozenset(
    {
        "runtime_binary_sha256",
        "runtime_config_sha256",
        "source_patch_sha256",
        "driver_patch_sha256",
        "driver_binary_sha256",
        "license_sha256",
        "notice_sha256",
    }
)
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
EXPECTED_COMPONENT_FILES = frozenset(
    {
        "component.json",
        "traceusb-agent-runtime.exe",
        "licenses/LICENSE",
        "licenses/NOTICE",
    }
)
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return value if type(value) is dict else None


def _is_reparse_point(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except OSError:
        return True
    attributes = getattr(metadata, "st_file_attributes", 0)
    return stat.S_ISLNK(metadata.st_mode) or bool(
        attributes & _FILE_ATTRIBUTE_REPARSE_POINT
    )


def _regular_file(path: Path, *, nonempty: bool) -> bool:
    try:
        return (
            path.is_file()
            and not _is_reparse_point(path)
            and (not nonempty or path.stat().st_size > 0)
        )
    except OSError:
        return False


def _tree_has_reparse_point(root: Path) -> bool:
    if _is_reparse_point(root):
        return True
    try:
        entries = tuple(root.rglob("*"))
    except OSError:
        return True
    return any(_is_reparse_point(path) for path in entries)


def _component_files(component_root: Path) -> set[str] | None:
    try:
        return {
            path.relative_to(component_root).as_posix()
            for path in component_root.rglob("*")
            if path.is_file()
        }
    except (OSError, ValueError):
        return None


def _version_directories(agent_root: Path) -> list[str] | None:
    try:
        return sorted(
            path.name
            for path in agent_root.iterdir()
            if path.is_dir() and path.name != "config"
        )
    except OSError:
        return None


def _scan_tree_for_values(root: Path, values: Iterable[str]) -> bool:
    needles = tuple(
        sorted(
            {value.encode("utf-8") for value in values if type(value) is str and value},
            key=len,
            reverse=True,
        )
    )
    if not needles:
        return True
    try:
        files = tuple(path for path in root.rglob("*") if path.is_file())
    except OSError:
        return False
    for path in files:
        try:
            with path.open("rb") as handle:
                carry = b""
                overlap = max(len(value) for value in needles) - 1
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    body = carry + chunk
                    if any(value in body for value in needles):
                        return False
                    carry = body[-overlap:] if overlap > 0 else b""
        except OSError:
            return False
    return True


def _package_auth_json_absent(home: Path) -> bool:
    try:
        return not any(
            path.name.lower() == "auth.json" for path in home.rglob("*") if path.is_file()
        )
    except OSError:
        return False


def verify_agent_runtime_component(
    home: Path,
    *,
    secret_values: Iterable[str] = (),
    strict_package_scan: bool = False,
) -> dict[str, Any]:
    home = Path(home).resolve()
    agent_root = home / "runtime" / "agent"
    lock_path = agent_root / "codex-source.lock.json"
    config_path = agent_root / "config" / "traceusb-runtime.toml"
    lock = _load_json(lock_path)
    commit = lock.get("commit") if lock is not None else None
    raw_release_artifacts = (
        lock.get("release_artifacts", {}) if lock is not None else {}
    )
    release_artifacts = (
        raw_release_artifacts if type(raw_release_artifacts) is dict else {}
    )
    release_artifacts_valid = bool(
        set(release_artifacts) == set(RELEASE_ARTIFACT_KEYS)
        and all(
            type(value) is str and SHA256_PATTERN.fullmatch(value) is not None
            for value in release_artifacts.values()
        )
    )
    lock_valid = bool(
        lock is not None
        and lock.get("schema_version") == LOCK_SCHEMA
        and lock.get("repository") == UPSTREAM_REPOSITORY
        and lock.get("license") == UPSTREAM_LICENSE
        and lock.get("build_component") == COMPONENT_NAME
        and type(commit) is str
        and COMMIT_PATTERN.fullmatch(commit) is not None
        and _regular_file(lock_path, nonempty=True)
        and release_artifacts_valid
    )
    component_root = agent_root / commit if lock_valid else agent_root / "invalid"
    component_path = component_root / "component.json"
    runtime_path = component_root / "traceusb-agent-runtime.exe"
    component = _load_json(component_path)
    version_directories = _version_directories(agent_root) if agent_root.is_dir() else None
    exact_version_directory = bool(
        lock_valid and version_directories == [commit]
    )
    expected_component_files_exact = _component_files(component_root) == set(
        EXPECTED_COMPONENT_FILES
    )
    expected_agent_files = {
        "codex-source.lock.json",
        "config/traceusb-runtime.toml",
        *(f"{commit}/{path}" for path in EXPECTED_COMPONENT_FILES),
    }
    expected_agent_files_exact = (
        _component_files(agent_root) == expected_agent_files if lock_valid else False
    )
    config_hash_matches = bool(
        lock_valid
        and _regular_file(config_path, nonempty=True)
        and _sha256(config_path) == release_artifacts["runtime_config_sha256"]
    )
    sidecar_present = bool(
        lock_valid
        and exact_version_directory
        and expected_component_files_exact
        and expected_agent_files_exact
        and config_hash_matches
        and _regular_file(component_path, nonempty=True)
        and _regular_file(runtime_path, nonempty=True)
    )
    upstream = component.get("upstream", {}) if component is not None else {}
    build = component.get("build", {}) if component is not None else {}
    binary = component.get("binary", {}) if component is not None else {}
    source_commit_matches = bool(
        lock_valid
        and exact_version_directory
        and component is not None
        and upstream.get("repository") == lock["repository"]
        and upstream.get("commit") == commit
        and upstream.get("license") == lock["license"]
        and build.get("source_base_commit") == commit
    )
    declared_hash = binary.get("sha256")
    binary_hash_matches = bool(
        _regular_file(runtime_path, nonempty=True)
        and type(declared_hash) is str
        and SHA256_PATTERN.fullmatch(declared_hash) is not None
        and _sha256(runtime_path) == declared_hash
        and declared_hash == release_artifacts.get("runtime_binary_sha256")
    )
    source_provenance_matches = bool(
        lock_valid
        and build.get("source_base_commit") == commit
        and build.get("source_modified") is True
        and build.get("source_patch_file") == SOURCE_PATCH_FILE
        and build.get("source_patch_sha256")
        == release_artifacts["source_patch_sha256"]
        and build.get("source_patch_applied") is True
        and build.get("source_patch_apply_mode") == SOURCE_PATCH_APPLY_MODE
        and build.get("source_patch_files") == SOURCE_PATCH_FILES
    )
    driver_provenance_matches = bool(
        lock_valid
        and build.get("driver") == BUILD_DRIVER
        and build.get("driver_source_repository") == DRIVER_REPOSITORY
        and build.get("driver_source_version") == "0.23.0"
        and build.get("driver_source_license") == "MIT"
        and build.get("driver_source_sha256") == DRIVER_SOURCE_SHA256
        and build.get("driver_lock_sha256") == DRIVER_LOCK_SHA256
        and build.get("driver_patch_file") == DRIVER_PATCH_FILE
        and build.get("driver_patch_sha256")
        == release_artifacts["driver_patch_sha256"]
        and build.get("driver_binary_sha256")
        == release_artifacts["driver_binary_sha256"]
        and type(build.get("llvm_clang_version")) is str
        and build["llvm_clang_version"].startswith("clang version ")
        and type(build.get("llvm_lld_link_version")) is str
        and build["llvm_lld_link_version"].startswith("LLD ")
    )
    component_manifest_valid = bool(
        sidecar_present
        and component is not None
        and component.get("schema_version") == COMPONENT_SCHEMA
        and component.get("component_name") == COMPONENT_NAME
        and build.get("profile") == "release"
        and build.get("target") == BUILD_TARGET
        and binary.get("file") == runtime_path.name
        and binary_hash_matches
        and source_commit_matches
        and source_provenance_matches
        and driver_provenance_matches
    )
    license_files = component.get("license_files") if component is not None else None
    license_bundle_present = bool(
        lock_valid
        and
        license_files == ["licenses/LICENSE", "licenses/NOTICE"]
        and _regular_file(component_root / "licenses" / "LICENSE", nonempty=True)
        and _regular_file(component_root / "licenses" / "NOTICE", nonempty=True)
        and _sha256(component_root / "licenses" / "LICENSE")
        == release_artifacts["license_sha256"]
        and _sha256(component_root / "licenses" / "NOTICE")
        == release_artifacts["notice_sha256"]
    )
    forbidden_runtime_state_absent = bool(
        expected_agent_files_exact
        and not _tree_has_reparse_point(agent_root)
        and not any(
            path.name.lower() == "auth.json"
            for path in agent_root.rglob("*")
            if path.is_file()
        )
    )
    package_secret_values_absent = (
        _scan_tree_for_values(home, secret_values) if strict_package_scan else True
    )
    package_auth_json_absent = (
        _package_auth_json_absent(home) if strict_package_scan else True
    )
    passed = all(
        (
            sidecar_present,
            component_manifest_valid,
            source_commit_matches,
            license_bundle_present,
            forbidden_runtime_state_absent,
            package_secret_values_absent,
            package_auth_json_absent,
        )
    )
    return {
        "schema_version": "traceusb.agent_runtime_release_verification.v1",
        "status": "pass" if passed else "fail",
        "agent_runtime_sidecar_present": sidecar_present,
        "agent_runtime_component_manifest_valid": component_manifest_valid,
        "agent_runtime_source_commit_matches": source_commit_matches,
        "agent_runtime_license_bundle_present": license_bundle_present,
        "forbidden_runtime_state_absent": forbidden_runtime_state_absent,
        "package_secret_values_absent": package_secret_values_absent,
        "package_auth_json_absent": package_auth_json_absent,
        "binary_sha256_matches": binary_hash_matches,
        "component_files_exact": expected_component_files_exact,
        "agent_files_exact": expected_agent_files_exact,
        "version_directories_exact": exact_version_directory,
        "runtime_config_sha256_matches": config_hash_matches,
        "source_provenance_matches": source_provenance_matches,
        "driver_provenance_matches": driver_provenance_matches,
        "release_artifacts_lock_valid": release_artifacts_valid,
        "source_commit": commit if lock_valid else None,
        "component_root": str(component_root.resolve()) if lock_valid else None,
        "runtime_path": str(runtime_path.resolve()) if lock_valid else None,
        "component_manifest_path": (
            str(component_path.resolve()) if lock_valid else None
        ),
        "binary_sha256": declared_hash if binary_hash_matches else None,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify the self-contained TraceUSB agent runtime release sidecar."
    )
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--strict-package-scan", action="store_true")
    parser.add_argument("--secret-env", action="append", default=[])
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    secret_values = tuple(
        value
        for name in args.secret_env
        if (value := os.environ.get(name, ""))
    )
    result = verify_agent_runtime_component(
        args.home,
        secret_values=secret_values,
        strict_package_scan=args.strict_package_scan,
    )
    serialized = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
