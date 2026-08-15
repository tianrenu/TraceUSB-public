from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import shutil
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "traceusb.release_checkpoint.v1"
RELEASE_PROVENANCE_SCHEMA_VERSION = "traceusb.release_provenance.v1"
HOST = "127.0.0.1"
PORT = 8765
RELOCATION_REQUIRED_MARKERS = [
    "relocation_smoke_status=pass",
    "relocation_runtime_kind=embedded",
    "relocation_runtime_is_embedded=True",
    "relocation_manifest_verified=True",
    "relocation_settings_home_matches=True",
    "relocation_settings_cases_root_matches=True",
    "relocation_command_abs_paths_exist=True",
    "relocation_command_abs_paths_under_relocated_home=True",
    "relocation_command_rel_paths_under_cases=True",
    "relocation_source_path_residue_found=False",
    "relocation_cleanup_completed=True",
]
DISTRIBUTION_REQUIRED_MARKERS = [
    "release_package_status=pass",
    "release_archive_exists=True",
    "release_sha256_file_exists=True",
    "release_manifest_json_exists=True",
    "release_manifest_markdown_exists=True",
    "release_staging_manifest_verified=True",
    "release_archive_contains_traceusb_exe=True",
    "release_archive_contains_embedded_python=True",
    "release_archive_excludes_dist_releases=True",
    "release_extract_smoke_status=pass",
    "release_cleanup_completed=True",
]
MEDIA_VERIFICATION_REQUIRED_MARKERS = [
    "media_verify_status=pass",
    "media_archive_sha256_matches_manifest=True",
    "media_sha256_sidecar_matches=True",
    "media_package_manifest_verified=True",
    "media_runtime_kind=embedded",
    "media_runtime_is_embedded=True",
    "media_health_status=200",
    "media_settings_home_matches=True",
    "media_settings_cases_root_matches=True",
    "media_backend_stopped=True",
    "media_cleanup_completed=True",
]
COMMERCIAL_5A_REQUIRED_KEYS = [
    "commercial_5a_profile_visible",
    "commercial_5a_first_attempt_http_428",
    "commercial_5a_first_attempt_no_process",
    "commercial_5a_approval_pending",
    "commercial_5a_resolve_no_execution",
    "commercial_5a_exact_retry_executed",
    "commercial_5a_process_kill_verified",
    "commercial_5a_approval_consumed",
    "commercial_5a_result_refs_verified",
    "commercial_5a_one_use_replay_rejected",
    "commercial_5a_audit_chain_complete",
    "commercial_5a_synthetic_only",
]


Status = str


def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def load_script_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load script module: {path}")
    spec.loader.exec_module(module)
    return module


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_text_file(path: Path) -> str:
    data = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def read_json_file(path: Path) -> dict[str, Any]:
    return json.loads(read_text_file(path))


def parse_key_value_output(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key:
            result[key] = value.strip()
    return result


def make_check(
    check_id: str,
    title: str,
    status: Status,
    summary: str,
    *,
    evidence: dict[str, Any] | None = None,
    blocker_reason: str = "",
    unblock_condition: str = "",
) -> dict[str, Any]:
    return {
        "id": check_id,
        "title": title,
        "status": status,
        "summary": summary,
        "evidence": evidence or {},
        "blocker_reason": blocker_reason,
        "unblock_condition": unblock_condition,
    }


def check_command_output(
    *,
    check_id: str,
    title: str,
    output_path: Path | None,
    exit_code: int | None,
    required_markers: list[str],
) -> dict[str, Any]:
    if output_path is None or exit_code is None:
        return make_check(check_id, title, "unknown", "Command output or exit code was not provided.")
    path = Path(output_path)
    if not path.is_file():
        return make_check(
            check_id,
            title,
            "unknown",
            f"Command output file does not exist: {path}",
            evidence={"output_path": str(path), "exit_code": exit_code},
        )
    text = read_text_file(path)
    missing = [marker for marker in required_markers if marker not in text]
    evidence = {
        "output_path": str(path),
        "exit_code": exit_code,
        "missing_markers": missing,
    }
    if exit_code != 0:
        return make_check(
            check_id,
            title,
            "fail",
            f"Command exited with {exit_code}.",
            evidence=evidence,
        )
    if missing:
        return make_check(
            check_id,
            title,
            "unknown",
            "Command succeeded but expected summary markers were not found.",
            evidence=evidence,
        )
    return make_check(
        check_id,
        title,
        "pass",
        "Command output and exit code indicate success.",
        evidence=evidence,
    )


def check_smoke_output(output_path: Path | None, exit_code: int | None) -> dict[str, Any]:
    if output_path is None or exit_code is None:
        return make_check("portable_smoke", "Portable smoke", "unknown", "Smoke output or exit code was not provided.")
    path = Path(output_path)
    if not path.is_file():
        return make_check(
            "portable_smoke",
            "Portable smoke",
            "unknown",
            f"Smoke output file does not exist: {path}",
            evidence={"output_path": str(path), "exit_code": exit_code},
        )

    text = read_text_file(path)
    keys = parse_key_value_output(text)
    required = [
        "health_status",
        "root_status",
        "runtime_kind",
        "runtime_is_embedded",
        "manifest_verified",
        "mapping_template_list_has_saved",
    ]
    missing = [key for key in required if key not in keys]
    evidence = {
        "output_path": str(path),
        "exit_code": exit_code,
        "missing_keys": missing,
        "keys": {key: keys.get(key, "") for key in required if key in keys},
    }
    if exit_code != 0:
        return make_check("portable_smoke", "Portable smoke", "fail", f"Smoke exited with {exit_code}.", evidence=evidence)
    if missing:
        return make_check(
            "portable_smoke",
            "Portable smoke",
            "unknown",
            "Smoke succeeded but required machine-readable keys were missing.",
            evidence=evidence,
        )

    mismatches = []
    expected = {
        "health_status": "200",
        "root_status": "200",
        "manifest_verified": "True",
        "mapping_template_list_has_saved": "True",
    }
    for key, value in expected.items():
        if keys.get(key) != value:
            mismatches.append(f"{key}={keys.get(key)}")
    if mismatches:
        return make_check(
            "portable_smoke",
            "Portable smoke",
            "fail",
            "Smoke output contains failing key values.",
            evidence={**evidence, "mismatches": mismatches},
        )

    return make_check(
        "portable_smoke",
        "Portable smoke",
        "pass",
        "Portable smoke output and exit code indicate success.",
        evidence=evidence,
    )


def check_commercial_5a_probe_output(
    output_path: Path | None,
    exit_code: int | None,
) -> dict[str, Any]:
    if output_path is None or exit_code is None:
        return make_check(
            "commercial_5a_portable_probe",
            "Commercial 5A portable synthetic probe",
            "unknown",
            "Commercial 5A probe output or exit code was not provided.",
        )
    path = Path(output_path)
    if not path.is_file():
        return make_check(
            "commercial_5a_portable_probe",
            "Commercial 5A portable synthetic probe",
            "unknown",
            f"Commercial 5A probe output file does not exist: {path}",
            evidence={"output_path": str(path), "exit_code": exit_code},
        )

    keys = parse_key_value_output(read_text_file(path))
    missing = [key for key in COMMERCIAL_5A_REQUIRED_KEYS if key not in keys]
    mismatches = [
        f"{key}={keys.get(key)}"
        for key in COMMERCIAL_5A_REQUIRED_KEYS
        if key in keys and keys.get(key) != "True"
    ]
    evidence = {
        "output_path": str(path),
        "exit_code": exit_code,
        "missing_keys": missing,
        "mismatches": mismatches,
        "keys": {
            key: keys.get(key, "")
            for key in COMMERCIAL_5A_REQUIRED_KEYS
            if key in keys
        },
        "scope": "probe-owned synthetic process only",
    }
    if exit_code != 0:
        return make_check(
            "commercial_5a_portable_probe",
            "Commercial 5A portable synthetic probe",
            "fail",
            f"Commercial 5A probe exited with {exit_code}.",
            evidence=evidence,
        )
    if missing:
        return make_check(
            "commercial_5a_portable_probe",
            "Commercial 5A portable synthetic probe",
            "unknown",
            "Commercial 5A probe succeeded but required keys were missing.",
            evidence=evidence,
        )
    if mismatches:
        return make_check(
            "commercial_5a_portable_probe",
            "Commercial 5A portable synthetic probe",
            "fail",
            "Commercial 5A probe contains failing key values.",
            evidence=evidence,
        )
    return make_check(
        "commercial_5a_portable_probe",
        "Commercial 5A portable synthetic probe",
        "pass",
        (
            "Packaged commercial_5a request, one-use approval, exact retry, "
            "synthetic process termination, result refs, and Audit chain passed."
        ),
        evidence=evidence,
    )


def check_relocation_output(output_path: Path | None, exit_code: int | None) -> dict[str, Any]:
    if output_path is None or exit_code is None:
        return make_check(
            "relocation_smoke",
            "Relocation smoke",
            "unknown",
            "Relocation smoke output or exit code was not provided.",
        )
    path = Path(output_path)
    if not path.is_file():
        return make_check(
            "relocation_smoke",
            "Relocation smoke",
            "unknown",
            f"Relocation smoke output file does not exist: {path}",
            evidence={"output_path": str(path), "exit_code": exit_code},
        )

    output = read_text_file(path)
    parsed = parse_key_value_output(output)
    evidence = {
        "exit_code": exit_code,
        "output_path": str(path),
        "keys": {key: parsed.get(key, "") for key in sorted(parsed) if key.startswith("relocation_")},
    }
    if exit_code != 0:
        return make_check(
            "relocation_smoke",
            "Relocation smoke",
            "fail",
            f"Relocation smoke command failed with exit code {exit_code}.",
            evidence=evidence,
        )

    missing = [marker for marker in RELOCATION_REQUIRED_MARKERS if marker not in output]
    if missing:
        evidence["missing_markers"] = missing
        return make_check(
            "relocation_smoke",
            "Relocation smoke",
            "unknown",
            "Relocation smoke output is missing relocation markers.",
            evidence=evidence,
        )

    return make_check(
        "relocation_smoke",
        "Relocation smoke",
        "pass",
        "Relocation smoke output and exit code indicate success.",
        evidence=evidence,
    )


def check_distribution_output(
    output_path: Path | None,
    exit_code: int | None,
    manifest_path: Path | None,
) -> dict[str, Any]:
    if output_path is None or exit_code is None:
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "unknown",
            "Distribution package output or exit code was not provided.",
        )
    path = Path(output_path)
    if not path.is_file():
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "unknown",
            f"Distribution package output file does not exist: {path}",
            evidence={"output_path": str(path), "exit_code": exit_code},
        )

    output = read_text_file(path)
    parsed = parse_key_value_output(output)
    evidence: dict[str, Any] = {
        "exit_code": exit_code,
        "output_path": str(path),
        "keys": {key: parsed.get(key, "") for key in sorted(parsed) if key.startswith("release_")},
    }
    if exit_code != 0:
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            f"Distribution package command failed with exit code {exit_code}.",
            evidence=evidence,
        )

    missing = [marker for marker in DISTRIBUTION_REQUIRED_MARKERS if marker not in output]
    if missing:
        evidence["missing_markers"] = missing
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "unknown",
            "Distribution package output is missing distribution markers.",
            evidence=evidence,
        )

    if manifest_path is None or not Path(manifest_path).is_file():
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "unknown",
            "Distribution manifest was not provided or does not exist.",
            evidence=evidence,
        )

    try:
        manifest = read_json_file(Path(manifest_path))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        evidence["manifest_error"] = str(exc)
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest could not be parsed.",
            evidence=evidence,
        )

    evidence["manifest_path"] = str(Path(manifest_path))
    evidence["manifest"] = {
        "schema_version": manifest.get("schema_version", ""),
        "release_name": manifest.get("release_name", ""),
        "archive_sha256": manifest.get("archive_sha256", ""),
        "runtime_kind": manifest.get("runtime_kind", ""),
        "runtime_is_embedded": manifest.get("runtime_is_embedded", ""),
        "extract_smoke_status": manifest.get("extract_smoke", {}).get("status", ""),
    }

    archive_path = Path(str(manifest.get("archive_path", "")))
    expected_sha256 = str(manifest.get("archive_sha256", ""))
    if not archive_path.is_file():
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest archive_path does not exist.",
            evidence=evidence,
        )
    actual_sha256 = sha256_file(archive_path)
    evidence["archive_actual_sha256"] = actual_sha256
    if actual_sha256.lower() != expected_sha256.lower():
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution archive SHA256 does not match manifest.",
            evidence=evidence,
        )
    if manifest.get("schema_version") != "traceusb.release_manifest.v1":
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest schema version is not traceusb.release_manifest.v1.",
            evidence=evidence,
        )
    if manifest.get("runtime_kind") != "embedded" or manifest.get("runtime_is_embedded") is not True:
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest does not prove embedded runtime.",
            evidence=evidence,
        )
    if manifest.get("extract_smoke", {}).get("status") != "pass":
        return make_check(
            "distribution_artifact",
            "Distribution artifact",
            "fail",
            "Distribution manifest does not prove extract smoke passed.",
            evidence=evidence,
        )

    return make_check(
        "distribution_artifact",
        "Distribution artifact",
        "pass",
        "Distribution package output, manifest, archive checksum, and extract smoke indicate success.",
        evidence=evidence,
    )


def check_media_verification_output(output_path: Path | None, exit_code: int | None) -> dict[str, Any]:
    if output_path is None or exit_code is None:
        return make_check(
            "media_verification",
            "Operator handoff media verification",
            "unknown",
            "Media verification output or exit code was not provided.",
        )
    path = Path(output_path)
    if not path.is_file():
        return make_check(
            "media_verification",
            "Operator handoff media verification",
            "unknown",
            f"Media verification output file does not exist: {path}",
            evidence={"output_path": str(path), "exit_code": exit_code},
        )

    output = read_text_file(path)
    parsed = parse_key_value_output(output)
    evidence = {
        "exit_code": exit_code,
        "output_path": str(path),
        "keys": {key: parsed.get(key, "") for key in sorted(parsed) if key.startswith("media_")},
    }
    if exit_code != 0:
        return make_check(
            "media_verification",
            "Operator handoff media verification",
            "fail",
            f"Media verification command failed with exit code {exit_code}.",
            evidence=evidence,
        )

    missing = [marker for marker in MEDIA_VERIFICATION_REQUIRED_MARKERS if marker not in output]
    if missing:
        evidence["missing_markers"] = missing
        return make_check(
            "media_verification",
            "Operator handoff media verification",
            "unknown",
            "Media verification output is missing media verification markers.",
            evidence=evidence,
        )

    return make_check(
        "media_verification",
        "Operator handoff media verification",
        "pass",
        "Media verification output and exit code indicate first-run handoff verification success.",
        evidence=evidence,
    )


def check_manifest(home: Path, *, smoke_output_path: Path | None = None) -> dict[str, Any]:
    if smoke_output_path is not None and Path(smoke_output_path).is_file():
        keys = parse_key_value_output(read_text_file(Path(smoke_output_path)))
        if "manifest_verified" in keys:
            evidence = {
                "source": "portable_smoke_pre_backend_manifest",
                "output_path": str(Path(smoke_output_path).resolve()),
                "manifest_verified": keys.get("manifest_verified", ""),
                "manifest_file_count": keys.get("manifest_file_count", ""),
                "manifest_missing_count": keys.get("manifest_missing_count", ""),
                "manifest_mismatch_count": keys.get("manifest_mismatch_count", ""),
                "manifest_unexpected_count": keys.get("manifest_unexpected_count", ""),
                "manifest_error": keys.get("manifest_error", ""),
            }
            if keys["manifest_verified"] == "True":
                return make_check(
                    "package_manifest",
                    "Package manifest",
                    "pass",
                    "Package manifest verified before portable smoke mutated runtime files.",
                    evidence=evidence,
                )
            return make_check(
                "package_manifest",
                "Package manifest",
                "fail",
                "Portable smoke reported manifest verification failure.",
                evidence=evidence,
            )

    verifier = load_script_module("verify_package_manifest", project_root() / "scripts" / "verify_package_manifest.py")
    result = verifier.verify_manifest(home)
    evidence = {
        "home": str(Path(home).resolve()),
        "file_count": result.file_count,
        "missing_count": len(result.missing),
        "mismatch_count": len(result.mismatched),
        "unexpected_count": len(result.unexpected),
        "error": result.error,
    }
    if result.verified:
        return make_check("package_manifest", "Package manifest", "pass", "Package manifest verified.", evidence=evidence)
    return make_check("package_manifest", "Package manifest", "fail", "Package manifest verification failed.", evidence=evidence)


def build_runtime_checks(home: Path) -> list[dict[str, Any]]:
    smoke = load_script_module("smoke_portable", project_root() / "scripts" / "smoke_portable.py")
    runtime_python = smoke.detect_runtime_python(Path(home))
    runtime_info = smoke.classify_runtime(Path(home), runtime_python)
    runtime_kind = runtime_info["runtime_kind"]
    runtime_evidence = {
        "runtime_python": runtime_info["runtime_python"],
        "runtime_kind": runtime_kind,
        "runtime_python_under_home": runtime_info["runtime_python_under_home"],
        "runtime_is_embedded": runtime_info["runtime_is_embedded"],
    }
    if runtime_info["runtime_python_under_home"] and runtime_kind in {"venv", "portable_python", "embedded"}:
        portable_runtime = make_check(
            "portable_runtime",
            "Portable Python runtime",
            "pass",
            f"Runtime is packaged under TRACEUSB_HOME as {runtime_kind}.",
            evidence=runtime_evidence,
        )
    else:
        portable_runtime = make_check(
            "portable_runtime",
            "Portable Python runtime",
            "fail",
            "Runtime is not packaged under TRACEUSB_HOME.",
            evidence=runtime_evidence,
        )

    if runtime_info["runtime_is_embedded"]:
        embedded_runtime = make_check(
            "embedded_runtime",
            "Embedded Python runtime smoke readiness",
            "pass",
            "Runtime is classified as embedded.",
            evidence=runtime_evidence,
        )
    else:
        embedded_runtime = make_check(
            "embedded_runtime",
            "Embedded Python runtime smoke readiness",
            "blocked",
            f"Current runtime is {runtime_kind}; true embedded plug-and-play smoke is not verified.",
            evidence=runtime_evidence,
            blocker_reason="External Windows embeddable Python zip is not present in this repository.",
            unblock_condition=(
                "Provide python-*-embed-amd64.zip, run scripts/prepare_embedded_runtime.ps1, "
                "build with scripts/build_portable.ps1 -RequireEmbeddedRuntime, then run "
                "python scripts/smoke_portable.py --home dist/TraceUSB-portable --require-embedded-runtime."
            ),
        )

    return [portable_runtime, embedded_runtime]


def port_is_listening(host: str = HOST, port: int = PORT) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((host, port)) == 0


def check_portable_hygiene(home: Path, *, smoke_case_id: str) -> dict[str, Any]:
    home = Path(home)
    config_dir = home / "config"
    config_files = sorted(item.name for item in config_dir.iterdir() if item.is_file()) if config_dir.is_dir() else []
    allowed_config_files = ["local.env.example"]
    bad_config_files = [name for name in config_files if name not in allowed_config_files]
    smoke_case_dir = home / "cases" / smoke_case_id
    smoke_case_absent = not smoke_case_dir.exists()
    listening = port_is_listening()
    evidence = {
        "config_files": config_files,
        "bad_config_files": bad_config_files,
        "smoke_case_id": smoke_case_id,
        "smoke_case_absent": smoke_case_absent,
        "port_8765_listening": listening,
    }

    problems: list[str] = []
    if bad_config_files:
        problems.append("unexpected config files: " + ", ".join(bad_config_files))
    if not smoke_case_absent:
        problems.append(f"smoke case still exists: {smoke_case_id}")
    if listening:
        problems.append("127.0.0.1:8765 is still listening")
    if problems:
        return make_check(
            "portable_hygiene",
            "Portable package hygiene",
            "fail",
            "; ".join(problems),
            evidence=evidence,
        )
    return make_check(
        "portable_hygiene",
        "Portable package hygiene",
        "pass",
        "Portable package hygiene checks passed.",
        evidence=evidence,
    )


def default_known_gaps() -> list[dict[str, str]]:
    return [
        {
            "id": "embedded_python_runtime_smoke",
            "status": "blocked",
            "summary": "True embedded runtime smoke is pending external python-*-embed-amd64.zip input.",
            "unblock_condition": (
                "Provide python-*-embed-amd64.zip, prepare embedded runtime, build with -RequireEmbeddedRuntime, "
                "and run smoke_portable.py --require-embedded-runtime."
            ),
        },
        {
            "id": "code_signing",
            "status": "future",
            "summary": "Code signing and release signing are outside current P0.",
            "unblock_condition": "Define release signing process and certificate handling.",
        },
        {
            "id": "built_in_vendor_template_library",
            "status": "future",
            "summary": (
                "P1 sample-backed generic templates, header assist, and deterministic mapping transforms are implemented; "
                "true vendor-certified template governance remains future."
            ),
            "unblock_condition": "Collect representative vendor logs, define certification criteria, and design template governance.",
        },
        {
            "id": "advanced_report_branding",
            "status": "future",
            "summary": "Publication-grade report branding, cover pages, graph images, bookmarks, and TOC are future work.",
            "unblock_condition": "Define customer-facing report template requirements.",
        },
        {
            "id": "linux_quick_triage",
            "status": "future",
            "summary": (
                "P1 offline Linux Quick Triage Analysis for imported Evidence is implemented; "
                "Linux live collector, SSH remote triage, and Linux command execution remain future."
            ),
            "unblock_condition": "Confirm remote collection scope, authorization model, target distributions, and execution boundary.",
        },
        {
            "id": "external_cases_root_migration",
            "status": "future",
            "summary": "External cases_root mounting and migration are deferred.",
            "unblock_condition": "Design path migration and evidence-chain recovery semantics.",
        },
    ]


def known_gaps_for_checks(checks: list[dict[str, Any]]) -> list[dict[str, str]]:
    embedded_status = next(
        (check.get("status") for check in checks if check.get("id") == "embedded_runtime"),
        None,
    )
    gaps = default_known_gaps()
    if embedded_status == "pass":
        return [gap for gap in gaps if gap["id"] != "embedded_python_runtime_smoke"]
    return gaps


def determine_conclusion(checks: list[dict[str, Any]]) -> str:
    statuses = {check["status"] for check in checks}
    if "fail" in statuses:
        return "failed"
    if "unknown" in statuses:
        return "incomplete_evidence"
    if "blocked" in statuses:
        return "feature_complete_candidate"
    return "release_candidate"


def copy_evidence_file(*, label: str, source_path: Path, evidence_dir: Path) -> dict[str, Any]:
    source = Path(source_path)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    safe_label = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in label)
    destination = evidence_dir / f"{safe_label}-{source.name}"
    shutil.copy2(source, destination)
    return {
        "label": label,
        "source_path": str(source.resolve()),
        "copied_path": str(destination.resolve()),
        "sha256": sha256_file(destination),
        "size": destination.stat().st_size,
    }


def build_checkpoint_payload(
    *,
    project_root: Path,
    portable_home: Path,
    checks: list[dict[str, Any]],
    known_gaps: list[dict[str, Any]],
    evidence_files: list[dict[str, Any]],
    generated_at_utc: str,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at_utc,
        "project_root_abs": str(Path(project_root).resolve()),
        "portable_home_abs": str(Path(portable_home).resolve()),
        "conclusion": determine_conclusion(checks),
        "checks": checks,
        "known_gaps": known_gaps,
        "evidence_files": evidence_files,
        "artifact_hashes": {},
        "reproduction_commands": reproduction_commands(),
    }


def reproduction_commands() -> list[str]:
    return [
        "Push-Location backend; python -m pytest -q; Pop-Location",
        "Push-Location frontend; npm run test:ui-state; npm run build; Pop-Location",
        "scripts\\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath build\\downloads\\python-3.12.10-embed-amd64.zip -OutputDir build\\embedded-python-runtime\\python",
        "scripts\\build_portable.ps1 -Clean -RuntimePythonSource build\\embedded-python-runtime\\python -RequireEmbeddedRuntime",
        "python scripts\\smoke_portable.py --home dist\\TraceUSB-portable --require-embedded-runtime --case-id CASE-<date>-RCHK-SMOKE",
        "scripts\\smoke_relocation.ps1 -SourceHome dist\\TraceUSB-portable -CaseId CASE-<date>-RELOCATION-SMOKE *> logs\\relocation-smoke-<date>.txt",
        "scripts\\package_release.ps1 -SourceHome dist\\TraceUSB-portable -CheckpointPath logs\\release_checkpoints\\20260629T040614Z\\checkpoint.json *> logs\\release-package-20260629.txt",
        "powershell -NoProfile -ExecutionPolicy Bypass -File scripts\\verify_release_on_media.ps1 -ReleaseDir dist\\releases\\<release_name> -Extract -ExtractRoot build\\media-verification -OutputPath logs\\media-verification-<date>.txt",
        "python scripts\\release_checkpoint.py --home dist\\TraceUSB-portable --backend-pytest-output <file> --backend-pytest-exit-code <code> --frontend-ui-output <file> --frontend-ui-exit-code <code> --frontend-build-output <file> --frontend-build-exit-code <code> --build-portable-output <file> --build-portable-exit-code <code> --smoke-output <file> --smoke-exit-code <code> --relocation-smoke-output <file> --relocation-smoke-exit-code <code> --distribution-output logs\\release-package-20260629.txt --distribution-exit-code 0 --distribution-manifest dist\\releases\\<release_name>\\release_manifest.json --media-verification-output logs\\media-verification-<date>.txt --media-verification-exit-code 0 --smoke-case-id CASE-<date>-RCHK-SMOKE",
    ]


def checkpoint_dir_name(generated_at_utc: str) -> str:
    compact = generated_at_utc.replace("-", "").replace(":", "").replace("+00:00", "Z")
    compact = compact.replace(".", "").replace(" ", "T")
    return compact


def checkpoint_output_dir(output_root: Path, generated_at_utc: str) -> Path:
    return Path(output_root) / checkpoint_dir_name(generated_at_utc)


def assert_project_level_output(output_root: Path) -> None:
    lowered = [part.lower() for part in Path(output_root).parts]
    if "cases" in lowered:
        raise ValueError("Release checkpoint output must not be written under cases/.")


def render_markdown(checkpoint: dict[str, Any]) -> str:
    lines = [
        "# TraceUSB P0 Release Evidence Checkpoint",
        "",
        f"- Schema: `{checkpoint['schema_version']}`",
        f"- Generated UTC: `{checkpoint['generated_at_utc']}`",
        f"- Conclusion: `{checkpoint['conclusion']}`",
        f"- Portable home: `{checkpoint['portable_home_abs']}`",
        "",
        "## Checks",
        "",
        "| ID | Status | Summary |",
        "|---|---|---|",
    ]
    for check in checkpoint["checks"]:
        lines.append(f"| `{check['id']}` | `{check['status']}` | {check['summary']} |")

    lines.extend(["", "## Runtime", ""])
    for check in checkpoint["checks"]:
        if check["id"] in {"portable_runtime", "embedded_runtime"}:
            evidence = check.get("evidence", {})
            lines.append(f"- `{check['id']}`: `{check['status']}` - {check['summary']}")
            if evidence:
                lines.append(f"  - runtime_kind: `{evidence.get('runtime_kind', '')}`")
                lines.append(f"  - runtime_is_embedded: `{evidence.get('runtime_is_embedded', '')}`")
            if check.get("unblock_condition"):
                lines.append(f"  - unblock_condition: {check['unblock_condition']}")

    lines.extend(["", "## Known Gaps", "", "| ID | Status | Summary | Unblock Condition |", "|---|---|---|---|"])
    for gap in checkpoint["known_gaps"]:
        lines.append(
            f"| `{gap['id']}` | `{gap['status']}` | {gap['summary']} | {gap['unblock_condition']} |"
        )

    lines.extend(["", "## Evidence Files", "", "| Label | SHA256 | Copied Path |", "|---|---|---|"])
    for evidence in checkpoint["evidence_files"]:
        lines.append(f"| `{evidence['label']}` | `{evidence['sha256']}` | `{evidence['copied_path']}` |")

    lines.extend(["", "## Reproduction Commands", ""])
    for command in checkpoint["reproduction_commands"]:
        lines.append(f"- `{command}`")

    return "\n".join(lines) + "\n"


def write_checkpoint_artifacts(checkpoint: dict[str, Any], output_root: Path) -> dict[str, Any]:
    output_root = Path(output_root)
    assert_project_level_output(output_root)
    run_dir = checkpoint_output_dir(output_root, checkpoint["generated_at_utc"])
    run_dir.mkdir(parents=True, exist_ok=True)

    markdown_path = run_dir / "checkpoint.md"
    json_path = run_dir / "checkpoint.json"

    markdown_path.write_text(render_markdown(checkpoint), encoding="utf-8")
    checkpoint["artifact_hashes"]["checkpoint_md_sha256"] = sha256_file(markdown_path)
    json_path.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "json_path": json_path,
        "markdown_path": markdown_path,
        "checkpoint_sha256": sha256_file(json_path),
        "checkpoint_md_sha256": checkpoint["artifact_hashes"]["checkpoint_md_sha256"],
    }


def relative_to_project(path: Path, project_root_path: Path) -> str:
    resolved_path = Path(path).resolve()
    resolved_root = Path(project_root_path).resolve()
    try:
        return str(resolved_path.relative_to(resolved_root))
    except ValueError:
        return str(resolved_path)


def build_release_provenance_payload(
    *,
    distribution_manifest_path: Path,
    checkpoint: dict[str, Any],
    checkpoint_artifacts: dict[str, Any],
    project_root_path: Path,
) -> dict[str, Any]:
    manifest_path = Path(distribution_manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    archive_path = Path(manifest.get("archive_path", ""))
    archive_sha256 = manifest.get("archive_sha256", "")
    archive_actual_sha256 = sha256_file(archive_path) if archive_path.is_file() else ""

    final_checkpoint_json = Path(checkpoint_artifacts["json_path"])
    final_checkpoint_md = Path(checkpoint_artifacts["markdown_path"])
    manifest_checkpoint_path = manifest.get("checkpoint_path", "")
    manifest_checkpoint_conclusion = manifest.get("checkpoint_conclusion", "")

    return {
        "schema_version": RELEASE_PROVENANCE_SCHEMA_VERSION,
        "generated_at_utc": checkpoint["generated_at_utc"],
        "release_name": manifest.get("release_name", ""),
        "release_manifest_path": relative_to_project(manifest_path, project_root_path),
        "release_manifest_sha256": sha256_file(manifest_path),
        "release_manifest_checkpoint_path": manifest_checkpoint_path,
        "release_manifest_checkpoint_conclusion": manifest_checkpoint_conclusion,
        "final_checkpoint_path": relative_to_project(final_checkpoint_json, project_root_path),
        "final_checkpoint_sha256": checkpoint_artifacts["checkpoint_sha256"],
        "final_checkpoint_markdown_path": relative_to_project(final_checkpoint_md, project_root_path),
        "final_checkpoint_markdown_sha256": checkpoint_artifacts["checkpoint_md_sha256"],
        "final_checkpoint_conclusion": checkpoint["conclusion"],
        "archive_path": relative_to_project(archive_path, project_root_path) if archive_path else "",
        "archive_sha256": archive_sha256,
        "archive_actual_sha256": archive_actual_sha256,
        "archive_sha256_matches_manifest": bool(archive_sha256 and archive_sha256 == archive_actual_sha256),
        "final_checkpoint_supersedes_manifest_checkpoint": (
            bool(manifest_checkpoint_path)
            and Path(manifest_checkpoint_path).as_posix() != Path(
                relative_to_project(final_checkpoint_json, project_root_path)
            ).as_posix()
        ),
        "notes": (
            "This sidecar is written after final release checkpoint generation. "
            "It does not modify the release zip or its SHA256."
        ),
    }


def render_release_provenance_markdown(provenance: dict[str, Any]) -> str:
    lines = [
        "# TraceUSB Release Final Checkpoint Provenance",
        "",
        f"- Schema: `{provenance['schema_version']}`",
        f"- Generated UTC: `{provenance['generated_at_utc']}`",
        f"- Release: `{provenance['release_name']}`",
        f"- Final checkpoint conclusion: `{provenance['final_checkpoint_conclusion']}`",
        f"- Final checkpoint JSON: `{provenance['final_checkpoint_path']}`",
        f"- Final checkpoint SHA256: `{provenance['final_checkpoint_sha256']}`",
        f"- Release manifest: `{provenance['release_manifest_path']}`",
        f"- Release manifest checkpoint: `{provenance['release_manifest_checkpoint_path']}`",
        f"- Release manifest checkpoint conclusion: `{provenance['release_manifest_checkpoint_conclusion']}`",
        f"- Archive path: `{provenance['archive_path']}`",
        f"- Archive SHA256: `{provenance['archive_sha256']}`",
        f"- Archive SHA256 matches manifest: `{provenance['archive_sha256_matches_manifest']}`",
        f"- Final checkpoint supersedes manifest checkpoint: `{provenance['final_checkpoint_supersedes_manifest_checkpoint']}`",
        "",
        provenance["notes"],
        "",
    ]
    return "\n".join(lines)


def write_release_provenance_sidecar(
    *,
    distribution_manifest_path: Path | None,
    checkpoint: dict[str, Any],
    checkpoint_artifacts: dict[str, Any],
    project_root_path: Path,
) -> dict[str, Any] | None:
    if distribution_manifest_path is None or not distribution_manifest_path.is_file():
        return None

    release_dir = distribution_manifest_path.parent
    provenance = build_release_provenance_payload(
        distribution_manifest_path=distribution_manifest_path,
        checkpoint=checkpoint,
        checkpoint_artifacts=checkpoint_artifacts,
        project_root_path=project_root_path,
    )
    json_path = release_dir / "release_final_provenance.json"
    markdown_path = release_dir / "release_final_provenance.md"
    json_path.write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_release_provenance_markdown(provenance), encoding="utf-8")

    return {
        "json_path": json_path,
        "markdown_path": markdown_path,
        "json_sha256": sha256_file(json_path),
        "markdown_sha256": sha256_file(markdown_path),
        "release_name": provenance["release_name"],
    }


def current_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def optional_path(value: str | None) -> Path | None:
    return None if value is None else Path(value)


def optional_exit_code(value: int | None) -> int | None:
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate a TraceUSB P0 release evidence checkpoint.")
    parser.add_argument("--home", default="dist/TraceUSB-portable", help="TraceUSB portable root.")
    parser.add_argument("--output-root", default="logs/release_checkpoints", help="Checkpoint output root.")
    parser.add_argument("--backend-pytest-output", default=None)
    parser.add_argument("--backend-pytest-exit-code", type=int, default=None)
    parser.add_argument("--frontend-ui-output", default=None)
    parser.add_argument("--frontend-ui-exit-code", type=int, default=None)
    parser.add_argument("--frontend-build-output", default=None)
    parser.add_argument("--frontend-build-exit-code", type=int, default=None)
    parser.add_argument("--build-portable-output", default=None)
    parser.add_argument("--build-portable-exit-code", type=int, default=None)
    parser.add_argument("--smoke-output", default=None)
    parser.add_argument("--smoke-exit-code", type=int, default=None)
    parser.add_argument("--commercial-5a-probe-output", default=None)
    parser.add_argument("--commercial-5a-probe-exit-code", type=int, default=None)
    parser.add_argument("--relocation-smoke-output", default=None)
    parser.add_argument("--relocation-smoke-exit-code", type=int, default=None)
    parser.add_argument("--distribution-output", default=None)
    parser.add_argument("--distribution-exit-code", type=int, default=None)
    parser.add_argument("--distribution-manifest", default=None)
    parser.add_argument("--media-verification-output", default=None)
    parser.add_argument("--media-verification-exit-code", type=int, default=None)
    parser.add_argument("--smoke-case-id", default="CASE-20260628-RCHK-SMOKE")
    parser.add_argument("--generated-at-utc", default=None)
    return parser


def evidence_sources(args: argparse.Namespace) -> list[tuple[str, Path | None]]:
    return [
        ("backend_pytest", optional_path(args.backend_pytest_output)),
        ("frontend_ui", optional_path(args.frontend_ui_output)),
        ("frontend_build", optional_path(args.frontend_build_output)),
        ("portable_build", optional_path(args.build_portable_output)),
        ("portable_smoke", optional_path(args.smoke_output)),
        (
            "commercial_5a_portable_probe",
            optional_path(args.commercial_5a_probe_output),
        ),
        ("relocation_smoke", optional_path(args.relocation_smoke_output)),
        ("distribution_package", optional_path(args.distribution_output)),
        ("distribution_manifest", optional_path(args.distribution_manifest)),
        ("media_verification", optional_path(args.media_verification_output)),
    ]


def build_checks(args: argparse.Namespace, home: Path) -> list[dict[str, Any]]:
    checks = [
        check_command_output(
            check_id="backend_tests",
            title="Backend full tests",
            output_path=optional_path(args.backend_pytest_output),
            exit_code=optional_exit_code(args.backend_pytest_exit_code),
            required_markers=["passed"],
        ),
        check_command_output(
            check_id="frontend_ui_state",
            title="Frontend UI-state tests",
            output_path=optional_path(args.frontend_ui_output),
            exit_code=optional_exit_code(args.frontend_ui_exit_code),
            required_markers=["# pass", "# fail 0"],
        ),
        check_command_output(
            check_id="frontend_build",
            title="Frontend build",
            output_path=optional_path(args.frontend_build_output),
            exit_code=optional_exit_code(args.frontend_build_exit_code),
            required_markers=["built in"],
        ),
        check_command_output(
            check_id="portable_build",
            title="Portable package build",
            output_path=optional_path(args.build_portable_output),
            exit_code=optional_exit_code(args.build_portable_exit_code),
            required_markers=["TraceUSB portable package prepared at:"],
        ),
        check_smoke_output(optional_path(args.smoke_output), optional_exit_code(args.smoke_exit_code)),
        check_relocation_output(
            optional_path(args.relocation_smoke_output),
            optional_exit_code(args.relocation_smoke_exit_code),
        ),
        check_distribution_output(
            optional_path(args.distribution_output),
            optional_exit_code(args.distribution_exit_code),
            optional_path(args.distribution_manifest),
        ),
        check_media_verification_output(
            optional_path(args.media_verification_output),
            optional_exit_code(args.media_verification_exit_code),
        ),
        check_manifest(home, smoke_output_path=optional_path(args.smoke_output)),
    ]
    if (
        args.commercial_5a_probe_output is not None
        or args.commercial_5a_probe_exit_code is not None
    ):
        checks.append(
            check_commercial_5a_probe_output(
                optional_path(args.commercial_5a_probe_output),
                optional_exit_code(args.commercial_5a_probe_exit_code),
            )
        )
    checks.extend(build_runtime_checks(home))
    checks.append(check_portable_hygiene(home, smoke_case_id=args.smoke_case_id))
    return checks


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    generated_at_utc = args.generated_at_utc or current_utc()
    root = project_root()
    home = Path(args.home)
    output_root = Path(args.output_root)
    run_dir = checkpoint_output_dir(output_root, generated_at_utc)
    evidence_dir = run_dir / "evidence"

    copied_evidence = []
    for label, source in evidence_sources(args):
        if source is not None and source.is_file():
            copied_evidence.append(copy_evidence_file(label=label, source_path=source, evidence_dir=evidence_dir))

    checks = build_checks(args, home)
    checkpoint = build_checkpoint_payload(
        project_root=root,
        portable_home=home,
        checks=checks,
        known_gaps=known_gaps_for_checks(checks),
        evidence_files=copied_evidence,
        generated_at_utc=generated_at_utc,
    )
    artifacts = write_checkpoint_artifacts(checkpoint, output_root)
    release_provenance = write_release_provenance_sidecar(
        distribution_manifest_path=optional_path(args.distribution_manifest),
        checkpoint=checkpoint,
        checkpoint_artifacts=artifacts,
        project_root_path=root,
    )
    embedded_status = next(
        (check["status"] for check in checks if check["id"] == "embedded_runtime"),
        "unknown",
    )

    print(f"checkpoint_json={artifacts['json_path']}")
    print(f"checkpoint_markdown={artifacts['markdown_path']}")
    print(f"checkpoint_conclusion={checkpoint['conclusion']}")
    print(f"embedded_runtime_status={embedded_status}")
    if release_provenance is not None:
        print(f"release_provenance_json={release_provenance['json_path']}")
        print(f"release_provenance_markdown={release_provenance['markdown_path']}")
        print(f"release_provenance_status=written")

    return 1 if checkpoint["conclusion"] in {"failed", "incomplete_evidence"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
