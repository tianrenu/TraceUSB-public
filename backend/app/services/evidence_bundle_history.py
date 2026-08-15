from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any

from app.core.io_paths import io_iterdir, io_path
from app.core.paths import RuntimePaths
from app.services.case_read import list_audit_events
from app.services.cases import safe_case_dir, safe_case_managed_path


LIST_SCHEMA_VERSION = "traceusb.case_evidence_bundle.list.v1"
BUNDLE_SCHEMA_VERSION = "traceusb.case_evidence_bundle.v1"
DEFAULT_HISTORY_LIMIT = 50
MAX_HISTORY_LIMIT = 200
MAX_HISTORY_MANIFEST_BYTES = 8 * 1024 * 1024
BUNDLE_ZIP_NAME = "case-evidence-bundle.zip"

BUNDLE_DOWNLOAD_ARTIFACTS = {
    "manifest_json": (
        "manifest.json",
        "application/json",
        "manifest_json_rel_path",
        "manifest_json_sha256",
    ),
    "manifest_md": (
        "manifest.md",
        "text/markdown; charset=utf-8",
        "manifest_md_rel_path",
        "manifest_md_sha256",
    ),
    "zip": (
        BUNDLE_ZIP_NAME,
        "application/zip",
        "zip_rel_path",
        "zip_sha256",
    ),
}

_BUNDLE_ID_RE = re.compile(
    r"^BUNDLE-([0-9]{8}T[0-9]{6}Z)-([A-Za-z0-9_-]{8,32})$"
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

SIDE_EFFECTS = {
    "writes_files": False,
    "writes_audit": False,
    "writes_case_db": False,
    "writes_graph": False,
    "writes_tasks": False,
    "writes_evidence_record": False,
    "writes_command": False,
    "calls_llm": False,
    "executes_commands": False,
    "creates_confirmed_fact": False,
}


class EvidenceBundleHistoryError(ValueError):
    """Raised when a bundle history path or identity is unsafe."""


class EvidenceBundleAuthorityError(ValueError):
    """Raised when a bundle download lacks one exact Audit authority."""


class EvidenceBundleIntegrityError(ValueError):
    """Raised when current bundle bytes do not match Audit authority."""


def list_case_evidence_bundles(
    runtime: RuntimePaths,
    case_id: str,
    *,
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> dict[str, Any]:
    normalized_limit = _normalize_limit(limit)
    case_dir = _require_case(runtime, case_id)
    bundle_root = safe_case_managed_path(
        runtime,
        case_id,
        Path("exports") / "bundles",
    )
    audits_by_bundle = _bundle_audit_index(runtime, case_id)
    candidates: list[Path] = []
    skipped_entry_count = 0
    if io_path(bundle_root).is_dir():
        for entry in io_iterdir(bundle_root):
            if _is_bundle_id(entry.name):
                candidates.append(entry)
            else:
                skipped_entry_count += 1

    items = [
        _list_bundle_item(
            runtime,
            case_id,
            case_dir,
            entry.name,
            audits_by_bundle.get(entry.name, []),
        )
        for entry in candidates
    ]
    items.sort(
        key=lambda item: (
            str(item.get("created_at") or ""),
            str(item.get("bundle_id") or ""),
        ),
        reverse=True,
    )
    total_count = len(items)
    returned = items[:normalized_limit]
    return {
        "schema_version": LIST_SCHEMA_VERSION,
        "case_id": case_id,
        "bundle_root_rel_path": runtime.rel_to_home(bundle_root).as_posix(),
        "total_count": total_count,
        "returned_count": len(returned),
        "skipped_entry_count": skipped_entry_count,
        "truncated": total_count > len(returned),
        "bundles": returned,
        "side_effects": dict(SIDE_EFFECTS),
    }


def resolve_case_evidence_bundle_download(
    runtime: RuntimePaths,
    case_id: str,
    bundle_id: str,
    artifact: str,
) -> dict[str, str]:
    _require_case(runtime, case_id)
    normalized_bundle_id = _normalize_bundle_id(bundle_id)
    normalized_artifact = artifact.strip().lower()
    if normalized_artifact not in BUNDLE_DOWNLOAD_ARTIFACTS:
        raise ValueError(f"Unsupported Case Evidence Bundle artifact: {artifact}")

    bundle_dir = safe_case_managed_path(
        runtime,
        case_id,
        Path("exports") / "bundles" / normalized_bundle_id,
    )
    if not io_path(bundle_dir).is_dir():
        raise FileNotFoundError(
            f"Case Evidence Bundle not found: {normalized_bundle_id}"
        )

    audits = _bundle_audit_index(runtime, case_id).get(normalized_bundle_id, [])
    if len(audits) != 1:
        raise EvidenceBundleAuthorityError(
            "Case Evidence Bundle download authority must be one exact Audit."
        )
    audit = audits[0]
    details = audit.get("details")
    if not isinstance(details, dict):
        raise EvidenceBundleAuthorityError(
            "Case Evidence Bundle download authority details are invalid."
        )
    if (
        details.get("case_id") != case_id
        or details.get("bundle_id") != normalized_bundle_id
    ):
        raise EvidenceBundleAuthorityError(
            "Case Evidence Bundle download authority identity does not match."
        )

    filename, media_type, rel_key, sha_key = BUNDLE_DOWNLOAD_ARTIFACTS[
        normalized_artifact
    ]
    path = safe_case_managed_path(
        runtime,
        case_id,
        Path("exports") / "bundles" / normalized_bundle_id / filename,
    )
    expected_rel_path = runtime.rel_to_home(path).as_posix()
    if details.get(rel_key) != expected_rel_path:
        raise EvidenceBundleAuthorityError(
            "Case Evidence Bundle download authority path does not match."
        )
    expected_sha256 = str(details.get(sha_key) or "").lower()
    if not _SHA256_RE.fullmatch(expected_sha256):
        raise EvidenceBundleAuthorityError(
            "Case Evidence Bundle download authority SHA256 is invalid."
        )
    if not io_path(path).is_file():
        raise FileNotFoundError(
            f"Case Evidence Bundle artifact not found: {normalized_artifact}"
        )
    actual_sha256 = _sha256_file(path)
    if actual_sha256 != expected_sha256:
        raise EvidenceBundleIntegrityError(
            "Case Evidence Bundle artifact integrity verification failed."
        )
    download_name = (
        f"{normalized_bundle_id}-case-evidence-bundle.zip"
        if normalized_artifact == "zip"
        else f"{normalized_bundle_id}-{filename}"
    )
    return {
        "path": str(path),
        "filename": download_name,
        "media_type": media_type,
        "sha256": actual_sha256,
        "audit_id": str(audit.get("audit_id") or ""),
    }


def _list_bundle_item(
    runtime: RuntimePaths,
    case_id: str,
    case_dir: Path,
    bundle_id: str,
    audits: list[dict[str, Any]],
) -> dict[str, Any]:
    del case_dir  # canonical Case validation is performed by safe managed paths.
    base = {
        "bundle_id": bundle_id,
        "created_at": "",
        "status": "ready",
        "manifest_json_rel_path": "",
        "manifest_json_sha256": "",
        "manifest_md_rel_path": "",
        "manifest_md_sha256": "",
        "zip_rel_path": "",
        "zip_sha256": "",
        "included_file_count": 0,
        "manifest_only_count": 0,
        "audit_id": "",
        "download_verifies_sha256": True,
        "warnings": [],
    }
    warnings: list[str] = base["warnings"]
    try:
        bundle_dir = safe_case_managed_path(
            runtime,
            case_id,
            Path("exports") / "bundles" / bundle_id,
        )
        artifact_paths = {
            "manifest_json": safe_case_managed_path(
                runtime,
                case_id,
                Path("exports") / "bundles" / bundle_id / "manifest.json",
            ),
            "manifest_md": safe_case_managed_path(
                runtime,
                case_id,
                Path("exports") / "bundles" / bundle_id / "manifest.md",
            ),
            "zip": safe_case_managed_path(
                runtime,
                case_id,
                Path("exports") / "bundles" / bundle_id / BUNDLE_ZIP_NAME,
            ),
        }
    except ValueError:
        base["status"] = "invalid_path"
        warnings.append("bundle_path_invalid")
        return base
    if not io_path(bundle_dir).is_dir():
        base["status"] = "invalid_path"
        warnings.append("bundle_directory_invalid")
        return base

    base["manifest_json_rel_path"] = runtime.rel_to_home(
        artifact_paths["manifest_json"]
    ).as_posix()
    base["manifest_md_rel_path"] = runtime.rel_to_home(
        artifact_paths["manifest_md"]
    ).as_posix()
    base["zip_rel_path"] = runtime.rel_to_home(artifact_paths["zip"]).as_posix()

    missing = []
    if not io_path(artifact_paths["manifest_json"]).is_file():
        missing.append("manifest_json_missing")
    if not io_path(artifact_paths["manifest_md"]).is_file():
        missing.append("manifest_md_missing")
    if not io_path(artifact_paths["zip"]).is_file():
        missing.append("zip_missing")
    warnings.extend(missing)

    manifest_errors: list[str] = []
    manifest: dict[str, Any] = {}
    manifest_path = artifact_paths["manifest_json"]
    if io_path(manifest_path).is_file():
        try:
            if io_path(manifest_path).stat().st_size > MAX_HISTORY_MANIFEST_BYTES:
                manifest_errors.append("manifest_json_too_large")
            else:
                loaded = json.loads(io_path(manifest_path).read_text(encoding="utf-8"))
                if not isinstance(loaded, dict):
                    manifest_errors.append("manifest_json_not_object")
                else:
                    manifest = loaded
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            manifest_errors.append("manifest_json_invalid")
    if manifest:
        if manifest.get("schema_version") != BUNDLE_SCHEMA_VERSION:
            manifest_errors.append("schema_version_mismatch")
        if manifest.get("case_id") != case_id:
            manifest_errors.append("case_id_mismatch")
        if manifest.get("bundle_id") != bundle_id:
            manifest_errors.append("bundle_id_mismatch")
        created_at = manifest.get("created_at")
        if not isinstance(created_at, str) or not created_at:
            manifest_errors.append("created_at_missing")
        else:
            base["created_at"] = created_at
        manifest_items = manifest.get("items")
        if not isinstance(manifest_items, list):
            manifest_errors.append("manifest_items_invalid")
        else:
            base["included_file_count"] = sum(
                isinstance(item, dict) and item.get("inclusion") == "copied"
                for item in manifest_items
            )
            base["manifest_only_count"] = sum(
                isinstance(item, dict)
                and item.get("inclusion") == "manifest_only"
                for item in manifest_items
            )
    warnings.extend(manifest_errors)

    metadata_errors: list[str] = []
    if len(audits) == 1:
        audit = audits[0]
        base["audit_id"] = str(audit.get("audit_id") or "")
        details = audit.get("details")
        if not isinstance(details, dict):
            metadata_errors.append("bundle_audit_details_invalid")
            details = {}
        if details.get("case_id") != case_id:
            metadata_errors.append("audit_case_id_mismatch")
        if details.get("bundle_id") != bundle_id:
            metadata_errors.append("audit_bundle_id_mismatch")
        for artifact_name, (_, _, rel_key, sha_key) in (
            item for item in BUNDLE_DOWNLOAD_ARTIFACTS.items()
        ):
            expected_rel_path = base[f"{artifact_name}_rel_path"]
            if details.get(rel_key) != expected_rel_path:
                metadata_errors.append(f"audit_{artifact_name}_rel_path_mismatch")
            digest = str(details.get(sha_key) or "").lower()
            if not _SHA256_RE.fullmatch(digest):
                metadata_errors.append(f"audit_{artifact_name}_sha256_invalid")
            base[f"{artifact_name}_sha256"] = digest
        if details.get("included_file_count") != base["included_file_count"]:
            metadata_errors.append("audit_included_file_count_mismatch")
        if details.get("manifest_only_count") != base["manifest_only_count"]:
            metadata_errors.append("audit_manifest_only_count_mismatch")
    elif not audits:
        warnings.append("bundle_audit_missing")
    else:
        warnings.append("bundle_audit_ambiguous")
    warnings.extend(metadata_errors)

    if manifest_errors:
        base["status"] = "invalid_manifest"
    elif missing:
        base["status"] = "incomplete"
    elif len(audits) != 1:
        base["status"] = "unverified_audit"
    elif metadata_errors:
        base["status"] = "integrity_metadata_mismatch"
    return base


def _bundle_audit_index(
    runtime: RuntimePaths,
    case_id: str,
) -> dict[str, list[dict[str, Any]]]:
    by_bundle: dict[str, list[dict[str, Any]]] = {}
    for event in list_audit_events(runtime, case_id):
        if event.get("action_type") != "export.bundle.saved":
            continue
        details = event.get("details")
        bundle_id = (
            str(details.get("bundle_id") or "")
            if isinstance(details, dict)
            else ""
        )
        if not _is_bundle_id(bundle_id):
            continue
        by_bundle.setdefault(bundle_id, []).append(event)
    return by_bundle


def _require_case(runtime: RuntimePaths, case_id: str) -> Path:
    case_dir = safe_case_dir(runtime, case_id)
    if not io_path(case_dir).is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not io_path(case_dir / "case.db").is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")
    return case_dir


def _normalize_limit(value: int) -> int:
    if type(value) is not int or value < 1 or value > MAX_HISTORY_LIMIT:
        raise ValueError(
            f"limit must be an integer between 1 and {MAX_HISTORY_LIMIT}."
        )
    return value


def _normalize_bundle_id(value: str) -> str:
    normalized = value.strip()
    match = _BUNDLE_ID_RE.fullmatch(normalized)
    if match is None:
        raise ValueError("bundle_id must be a Case Evidence Bundle ID.")
    try:
        datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ")
    except ValueError as exc:
        raise ValueError("bundle_id timestamp is invalid.") from exc
    return normalized


def _is_bundle_id(value: str) -> bool:
    try:
        _normalize_bundle_id(value)
    except ValueError:
        return False
    return True


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with io_path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


__all__ = [
    "DEFAULT_HISTORY_LIMIT",
    "EvidenceBundleAuthorityError",
    "EvidenceBundleHistoryError",
    "EvidenceBundleIntegrityError",
    "LIST_SCHEMA_VERSION",
    "MAX_HISTORY_LIMIT",
    "MAX_HISTORY_MANIFEST_BYTES",
    "list_case_evidence_bundles",
    "resolve_case_evidence_bundle_download",
]
