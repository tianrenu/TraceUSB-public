from __future__ import annotations

import hashlib
import json
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, BinaryIO
from uuid import uuid4

from sqlmodel import select

from app.core.io_paths import canonical_path, io_glob, io_iterdir, io_path as _io_path, io_rglob
from app.core.paths import RuntimePaths
from app.db.models import CaseRecord, CommandRecord, EvidenceRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.case_read import list_commands, list_evidence, read_case
from app.services.cases import safe_case_dir


SCHEMA_VERSION = "traceusb.case_archive.v1"
ARCHIVE_ZIP_NAME = "case-archive.zip"
MAX_ARCHIVE_ENTRY_COUNT = 20000
MAX_ARCHIVE_ENTRY_BYTES = 2 * 1024 * 1024 * 1024
MAX_ARCHIVE_TOTAL_BYTES = 5 * 1024 * 1024 * 1024
MAX_ARCHIVE_COMPRESSION_RATIO = 200

SIDE_EFFECTS_EXPORT = {
    "writes_files": True,
    "writes_audit": True,
    "writes_case_db": False,
    "writes_graph": False,
    "writes_tasks": False,
    "writes_evidence_record": False,
    "writes_command": False,
    "calls_llm": False,
    "executes_commands": False,
    "creates_confirmed_fact": False,
}

SIDE_EFFECTS_RESTORE = {
    "writes_files": True,
    "writes_audit": True,
    "writes_case_db": True,
    "writes_graph": False,
    "writes_tasks": False,
    "writes_evidence_record": False,
    "writes_command": False,
    "calls_llm": False,
    "executes_commands": False,
    "creates_confirmed_fact": False,
}

ARCHIVE_LIST_SCHEMA_VERSION = "traceusb.case_archive.list.v1"

SIDE_EFFECTS_LIST = {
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

ARCHIVE_DOWNLOAD_ARTIFACTS = {
    "manifest_json": ("manifest.json", "application/json"),
    "manifest_md": ("manifest.md", "text/markdown; charset=utf-8"),
    "zip": (ARCHIVE_ZIP_NAME, "application/zip"),
}

_UNSAFE_PATH_NAME_RE = re.compile(
    r"(?i)(^|[/\\._-])("
    r"\.env|local\.env|secret|token|api[-_]?key|apikey|private[-_]?key"
    r")($|[/\\._-])"
)
_SYSTEM_CONFIG_PATH_RE = re.compile(r"(?i)^config($|/)")
_PROVIDER_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b("
    r"MiniMax_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|client[-_]?secret"
    r")\b\s*[:=]\s*\S+"
)
_CONTROLLED_TEXT_SUFFIXES = {".json", ".md", ".txt", ".csv", ".log"}
_SKIPPED_SUFFIXES = {".pyc", ".pyo"}


class CaseArchiveError(ValueError):
    pass


class CaseArchiveHygieneError(CaseArchiveError):
    pass


class CaseArchiveConflictError(CaseArchiveError):
    pass


def export_case_archive(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not _io_path(case_dir).is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not _io_path(db_path).is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")

    archive_id = _new_archive_id()
    created_at = datetime.now(timezone.utc).isoformat()
    archive_dir = runtime.traceusb_home / "exports" / "case-archives" / case_id / archive_id
    manifest_json_path = archive_dir / "manifest.json"
    manifest_md_path = archive_dir / "manifest.md"
    zip_path = archive_dir / ARCHIVE_ZIP_NAME

    files = _collect_case_files(runtime, case_dir, case_id)
    _run_export_hygiene(case_dir, files)
    _io_path(archive_dir).mkdir(parents=True, exist_ok=True)

    manifest = _build_manifest(
        archive_id=archive_id,
        case_id=case_id,
        created_at=created_at,
        files=files,
    )
    _io_path(manifest_json_path).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    _io_path(manifest_md_path).write_text(
        _render_manifest_markdown(manifest),
        encoding="utf-8",
        newline="\n",
    )
    _write_archive_zip(zip_path, files, manifest_json_path, manifest_md_path)

    manifest_json_sha256 = _sha256_file(manifest_json_path)
    manifest_md_sha256 = _sha256_file(manifest_md_path)
    zip_sha256 = _sha256_file(zip_path)
    archive_dir_rel = runtime.rel_to_home(archive_dir).as_posix()
    zip_rel = runtime.rel_to_home(zip_path).as_posix()
    total_bytes = sum(item["size"] for item in files)
    audit_id = append_audit_event(
        case_dir,
        "case.archive.exported",
        {
            "case_id": case_id,
            "archive_id": archive_id,
            "archive_dir_rel_path": archive_dir_rel,
            "zip_rel_path": zip_rel,
            "zip_sha256": zip_sha256,
            "file_count": len(files),
            "total_bytes": total_bytes,
        },
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "archive_id": archive_id,
        "created_at": created_at,
        "archive_dir_abs_path": str(archive_dir.resolve()),
        "archive_dir_rel_path": archive_dir_rel,
        "manifest_json_abs_path": str(manifest_json_path.resolve()),
        "manifest_json_rel_path": runtime.rel_to_home(manifest_json_path).as_posix(),
        "manifest_json_sha256": manifest_json_sha256,
        "manifest_md_abs_path": str(manifest_md_path.resolve()),
        "manifest_md_rel_path": runtime.rel_to_home(manifest_md_path).as_posix(),
        "manifest_md_sha256": manifest_md_sha256,
        "zip_abs_path": str(zip_path.resolve()),
        "zip_rel_path": zip_rel,
        "zip_sha256": zip_sha256,
        "file_count": len(files),
        "total_bytes": total_bytes,
        "warnings": [],
        "side_effects": dict(SIDE_EFFECTS_EXPORT),
        "audit": {"action_type": "case.archive.exported", "audit_id": audit_id},
    }


def list_case_archives(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    if not _io_path(case_dir).is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")

    archive_root = _archive_root(runtime, case_id)
    archives: list[dict[str, Any]] = []
    if _io_path(archive_root).is_dir():
        for archive_dir in io_iterdir(archive_root):
            if _io_path(archive_dir).is_dir():
                archives.append(_list_archive_item(runtime, archive_root, archive_dir, case_id))

    archives.sort(
        key=lambda item: (
            str(item.get("created_at") or ""),
            str(item.get("archive_id") or ""),
        ),
        reverse=True,
    )
    return {
        "schema_version": ARCHIVE_LIST_SCHEMA_VERSION,
        "case_id": case_id,
        "archive_root_abs_path": str(archive_root.resolve()),
        "archive_root_rel_path": runtime.rel_to_home(archive_root).as_posix(),
        "archives": archives,
        "side_effects": dict(SIDE_EFFECTS_LIST),
    }


def _archive_root(runtime: RuntimePaths, case_id: str) -> Path:
    return runtime.traceusb_home / "exports" / "case-archives" / case_id


def _list_archive_item(
    runtime: RuntimePaths,
    archive_root: Path,
    archive_dir: Path,
    case_id: str,
) -> dict[str, Any]:
    archive_dir = archive_dir.resolve()
    _assert_archive_child(archive_root, archive_dir)
    manifest_json_path = archive_dir / "manifest.json"
    manifest_md_path = archive_dir / "manifest.md"
    zip_path = archive_dir / ARCHIVE_ZIP_NAME
    warnings: list[str] = []
    status = "ready"
    manifest: dict[str, Any] = {}

    if _io_path(manifest_json_path).is_file():
        try:
            manifest = json.loads(_io_path(manifest_json_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            status = "invalid_manifest"
            warnings.append("manifest_json_invalid")
            manifest = {}
    else:
        status = "incomplete"
        warnings.append("manifest_json_missing")

    if manifest and manifest.get("schema_version") != SCHEMA_VERSION:
        status = "invalid_manifest"
        warnings.append("schema_version_mismatch")
    if manifest and manifest.get("case_id") != case_id:
        status = "invalid_manifest"
        warnings.append("case_id_mismatch")
    if manifest:
        manifest_archive_id = str(manifest.get("archive_id") or "")
        if not manifest_archive_id:
            status = "invalid_manifest"
            warnings.append("archive_id_missing")
        elif manifest_archive_id != archive_dir.name:
            status = "invalid_manifest"
            warnings.append("archive_id_mismatch")

    if not _io_path(manifest_md_path).is_file():
        status = "incomplete" if status == "ready" else status
        warnings.append("manifest_md_missing")
    if not _io_path(zip_path).is_file():
        status = "incomplete" if status == "ready" else status
        warnings.append("zip_missing")

    summary = manifest.get("summary") if isinstance(manifest.get("summary"), dict) else {}
    created_at = str(manifest.get("created_at") or "")
    return {
        "archive_id": archive_dir.name,
        "created_at": created_at,
        "status": status,
        "archive_dir_abs_path": str(archive_dir),
        "archive_dir_rel_path": runtime.rel_to_home(archive_dir).as_posix(),
        "manifest_json_abs_path": str(manifest_json_path.resolve()),
        "manifest_json_rel_path": runtime.rel_to_home(manifest_json_path).as_posix(),
        "manifest_json_sha256": _sha256_file(manifest_json_path)
        if _io_path(manifest_json_path).is_file()
        else "",
        "manifest_md_abs_path": str(manifest_md_path.resolve()),
        "manifest_md_rel_path": runtime.rel_to_home(manifest_md_path).as_posix(),
        "manifest_md_sha256": _sha256_file(manifest_md_path) if _io_path(manifest_md_path).is_file() else "",
        "zip_abs_path": str(zip_path.resolve()),
        "zip_rel_path": runtime.rel_to_home(zip_path).as_posix(),
        "zip_sha256": _sha256_file(zip_path) if _io_path(zip_path).is_file() else "",
        "file_count": int(summary.get("file_count") or 0),
        "total_bytes": int(summary.get("total_bytes") or 0),
        "warnings": warnings,
    }


def _assert_archive_child(archive_root: Path, archive_dir: Path) -> None:
    resolved_root = archive_root.resolve()
    resolved_dir = archive_dir.resolve()
    try:
        rel = resolved_dir.relative_to(resolved_root)
    except ValueError as exc:
        raise CaseArchiveError("Case archive path escapes archive root.") from exc
    if len(rel.parts) != 1 or rel.parts[0] in {"", ".", ".."}:
        raise CaseArchiveError("Case archive path must be a direct archive child.")


def resolve_case_archive_download(
    runtime: RuntimePaths,
    case_id: str,
    archive_id: str,
    artifact: str,
) -> dict[str, str]:
    case_dir = safe_case_dir(runtime, case_id)
    if not _io_path(case_dir).is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    normalized_archive_id = archive_id.strip()
    _assert_archive_id(normalized_archive_id)
    if artifact not in ARCHIVE_DOWNLOAD_ARTIFACTS:
        raise ValueError(f"Unsupported case archive artifact: {artifact}")
    filename, media_type = ARCHIVE_DOWNLOAD_ARTIFACTS[artifact]
    archive_root = _archive_root(runtime, case_id)
    archive_dir = (archive_root / normalized_archive_id).resolve()
    _assert_archive_child(archive_root, archive_dir)
    path = (archive_dir / filename).resolve()
    try:
        path.relative_to(archive_dir)
    except ValueError as exc:
        raise CaseArchiveError("Case archive artifact escapes archive directory.") from exc
    if not _io_path(path).is_file():
        raise FileNotFoundError(f"Case archive artifact not found: {artifact}")
    return {
        "path": str(path),
        "filename": filename,
        "media_type": media_type,
    }


def _assert_archive_id(value: str) -> None:
    if not re.fullmatch(r"CARCH-[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9_-]{8,32}", value):
        raise ValueError("archive_id must be a Case Archive ID.")


def _new_archive_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"CARCH-{timestamp}-{uuid4().hex[:8]}"


def _collect_case_files(runtime: RuntimePaths, case_dir: Path, case_id: str) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for path in sorted(io_rglob(case_dir, "*")):
        if not _io_path(path).is_file():
            continue
        if "__pycache__" in path.parts:
            continue
        if path.suffix.lower() in _SKIPPED_SUFFIXES:
            continue
        resolved = canonical_path(path)
        case_rel = resolved.relative_to(case_dir).as_posix()
        home_rel = runtime.rel_to_home(resolved).as_posix()
        archive_rel = f"case/{case_id}/{case_rel}"
        files.append(
            {
                "archive_rel_path": archive_rel,
                "case_rel_path": case_rel,
                "home_rel_path": home_rel,
                "abs_path": str(resolved),
                "size": _io_path(resolved).stat().st_size,
                "sha256": _sha256_file(resolved),
            }
        )
    if not any(item["case_rel_path"] == "case.db" for item in files):
        raise FileNotFoundError(f"Case database not found: {case_id}")
    return files


def _run_export_hygiene(case_dir: Path, files: list[dict[str, Any]]) -> None:
    resolved_case_dir = case_dir.resolve()
    for item in files:
        path = canonical_path(item["abs_path"])
        try:
            path.relative_to(resolved_case_dir)
        except ValueError as exc:
            raise CaseArchiveHygieneError(
                "Case archive hygiene failed: non-case-local file."
            ) from exc
        for key in ("archive_rel_path", "case_rel_path", "home_rel_path"):
            _assert_safe_posix_rel(str(item[key]))
        normalized_home_rel = str(item["home_rel_path"]).replace("\\", "/")
        if _is_credential_or_config_like_path(normalized_home_rel):
            raise CaseArchiveHygieneError(
                "Case archive hygiene failed: credential-like path."
            )
        if _should_scan_controlled_content(str(item["case_rel_path"])):
            _scan_controlled_content(path)


def _is_credential_or_config_like_path(normalized_rel_path: str) -> bool:
    return bool(
        _UNSAFE_PATH_NAME_RE.search(normalized_rel_path)
        or _SYSTEM_CONFIG_PATH_RE.search(normalized_rel_path)
    )


def _should_scan_controlled_content(case_rel_path: str) -> bool:
    normalized = case_rel_path.replace("\\", "/")
    if normalized.startswith(("evidence/raw/", "imports/", "evidence/commands/")):
        return False
    return Path(normalized).suffix.lower() in _CONTROLLED_TEXT_SUFFIXES


def _scan_controlled_content(path: Path) -> None:
    if _io_path(path).stat().st_size > 2 * 1024 * 1024:
        return
    text = _io_path(path).read_text(encoding="utf-8", errors="ignore")
    if _PROVIDER_SECRET_ASSIGNMENT_RE.search(text):
        raise CaseArchiveHygieneError(
            "Case archive hygiene failed: provider secret assignment."
        )


def _assert_safe_posix_rel(rel_path: str) -> None:
    normalized = rel_path.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or PureWindowsPath(normalized).drive:
        raise CaseArchiveError("Archive path must be relative.")
    if normalized.startswith("//"):
        raise CaseArchiveError("Archive path must not be UNC.")
    if "//" in normalized:
        raise CaseArchiveError("Archive path contains empty segment.")
    if any(part in {"", ".", ".."} for part in pure.parts):
        raise CaseArchiveError("Archive path contains unsafe segment.")


def _build_manifest(
    *,
    archive_id: str,
    case_id: str,
    created_at: str,
    files: list[dict[str, Any]],
) -> dict[str, Any]:
    manifest_files = [
        {key: item[key] for key in ("archive_rel_path", "case_rel_path", "home_rel_path", "size", "sha256")}
        for item in files
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "archive_id": archive_id,
        "case_id": case_id,
        "created_at": created_at,
        "traceusb_version": "0.1.0",
        "archive_kind": "full_case_workspace",
        "restore_policy": {
            "target": "TRACEUSB_HOME/cases",
            "conflict": "reject_existing",
            "schema_migration": "same_version_only",
        },
        "case": {
            "case_dir_rel": f"cases/{case_id}",
            "case_db_rel": f"cases/{case_id}/case.db",
        },
        "summary": {
            "file_count": len(files),
            "total_bytes": sum(item["size"] for item in files),
        },
        "files": manifest_files,
        "hygiene": {
            "passed": True,
            "checked_file_count": len(files),
            "blocked_reasons": [],
        },
        "side_effects": dict(SIDE_EFFECTS_EXPORT),
    }


def _render_manifest_markdown(manifest: dict[str, Any]) -> str:
    lines = [
        "# TraceUSB Case Archive",
        "",
        "## Summary",
        "",
        f"- Case ID: `{manifest['case_id']}`",
        f"- Archive ID: `{manifest['archive_id']}`",
        f"- Created At UTC: `{manifest['created_at']}`",
        f"- File Count: {manifest['summary']['file_count']}",
        f"- Total Bytes: {manifest['summary']['total_bytes']}",
        "",
        "## Files",
        "",
        "| Archive Rel Path | Home Rel Path | Size | SHA256 |",
        "| --- | --- | ---: | --- |",
    ]
    for item in manifest["files"]:
        lines.append(
            f"| {_cell(item['archive_rel_path'])} | {_cell(item['home_rel_path'])} | "
            f"{item['size']} | {_cell(item['sha256'])} |"
        )
    lines.extend(
        [
            "",
            "## Boundary",
            "",
            "- Full case workspace archive.",
            "- Restore target is current TRACEUSB_HOME/cases.",
            "- Conflict policy is reject_existing.",
            "- No LLM call.",
            "- No command execution.",
            "",
        ]
    )
    return "\n".join(lines)


def _write_archive_zip(
    zip_path: Path,
    files: list[dict[str, Any]],
    manifest_json_path: Path,
    manifest_md_path: Path,
) -> None:
    with zipfile.ZipFile(_io_path(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(_io_path(manifest_json_path), "manifest.json")
        archive.write(_io_path(manifest_md_path), "manifest.md")
        for item in files:
            archive.write(_io_path(Path(str(item["abs_path"]))), str(item["archive_rel_path"]))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with _io_path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _cell(value: Any) -> str:
    return str(value).replace("\r", " ").replace("\n", " ").replace("|", "\\|")


def _restore_temp_root(runtime: RuntimePaths, restore_id: str) -> Path:
    return runtime.traceusb_home / "_rt" / restore_id


def restore_case_archive(
    runtime: RuntimePaths,
    archive_file: BinaryIO,
    filename: str,
) -> dict[str, Any]:
    restore_id = f"R-{uuid4().hex[:8]}"
    temp_root = _restore_temp_root(runtime, restore_id)
    _io_path(temp_root).mkdir(parents=True, exist_ok=True)
    staged_zip = temp_root / _safe_archive_filename(filename)
    final_case_dir: Path | None = None
    final_case_moved = False
    audit_written = False

    try:
        _stream_to_file(archive_file, staged_zip)
        archive_sha256 = _sha256_file(staged_zip)
        manifest = _read_manifest_from_zip(staged_zip)
        case_id = _manifest_case_id(runtime, manifest)
        _validate_archive_entries_and_manifest(staged_zip, manifest)

        final_case_dir = safe_case_dir(runtime, case_id)
        if _io_path(final_case_dir).exists():
            raise CaseArchiveConflictError(f"Target case already exists: {case_id}")

        temp_extract = temp_root / "x"
        _extract_archive(staged_zip, temp_extract)
        extracted_case_dir = temp_extract / "case" / case_id
        if not _io_path(extracted_case_dir / "case.db").is_file():
            raise CaseArchiveError("Archive is missing case database.")

        _io_path(final_case_dir).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(_io_path(extracted_case_dir)), str(_io_path(final_case_dir)))
        final_case_moved = True
        verified_file_count = _verify_restored_files(runtime, case_id, manifest)
        rewrite_counts = _rewrite_restored_paths(runtime, case_id)
        _verify_restored_readability(runtime, case_id)
        restored_case_dir_rel = runtime.rel_to_home(final_case_dir).as_posix()
        audit_id = append_audit_event(
            final_case_dir,
            "case.archive.restored",
            {
                "case_id": case_id,
                "archive_id": str(manifest["archive_id"]),
                "archive_sha256": archive_sha256,
                "restored_case_dir_abs": str(final_case_dir),
                "restored_case_dir_rel": restored_case_dir_rel,
                "verified_file_count": verified_file_count,
                "path_rewrite_counts": rewrite_counts,
            },
        )
        audit_written = True
        return {
            "schema_version": SCHEMA_VERSION,
            "case_id": case_id,
            "archive_id": str(manifest["archive_id"]),
            "restored_case_dir_abs": str(final_case_dir),
            "restored_case_dir_rel": restored_case_dir_rel,
            "archive_sha256": archive_sha256,
            "verified_file_count": verified_file_count,
            "path_rewrite_counts": rewrite_counts,
            "warnings": [],
            "side_effects": dict(SIDE_EFFECTS_RESTORE),
            "audit": {"action_type": "case.archive.restored", "audit_id": audit_id},
        }
    except Exception:
        if (
            final_case_moved
            and final_case_dir is not None
            and _io_path(final_case_dir).exists()
            and not audit_written
        ):
            shutil.rmtree(_io_path(final_case_dir), ignore_errors=True)
        raise
    finally:
        shutil.rmtree(_io_path(temp_root), ignore_errors=True)


def _safe_archive_filename(filename: str) -> str:
    name = PurePosixPath(str(PureWindowsPath(filename or ARCHIVE_ZIP_NAME).name)).name
    if not name or name in {".", ".."}:
        return ARCHIVE_ZIP_NAME
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(name).stem).strip(".-")
    return f"{stem or 'case-archive'}.zip"


def _stream_to_file(source: BinaryIO, destination: Path) -> int:
    total = 0
    with _io_path(destination).open("wb") as output:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_ARCHIVE_TOTAL_BYTES:
                raise CaseArchiveError("Case archive exceeds maximum supported size.")
            output.write(chunk)
    return total


def _read_manifest_from_zip(zip_path: Path) -> dict[str, Any]:
    if not zipfile.is_zipfile(_io_path(zip_path)):
        raise CaseArchiveError("Uploaded case archive must be a ZIP file.")
    try:
        with zipfile.ZipFile(_io_path(zip_path)) as archive:
            if "manifest.json" not in archive.namelist():
                raise CaseArchiveError("Case archive is missing manifest.json.")
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise CaseArchiveError("Case archive manifest is not valid JSON.") from exc

    if not isinstance(manifest, dict):
        raise CaseArchiveError("Case archive manifest must be a JSON object.")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise CaseArchiveError("Unsupported case archive schema version.")
    if not manifest.get("archive_id"):
        raise CaseArchiveError("Case archive manifest is missing archive_id.")
    return manifest


def _manifest_case_id(runtime: RuntimePaths, manifest: dict[str, Any]) -> str:
    case_id = str(manifest.get("case_id") or "")
    try:
        safe_case_dir(runtime, case_id)
    except ValueError as exc:
        raise CaseArchiveError("Case archive manifest contains invalid case_id.") from exc
    return case_id


def _validate_archive_entries_and_manifest(zip_path: Path, manifest: dict[str, Any]) -> None:
    case_id = _manifest_case_id(RuntimePaths.from_home(zip_path.parent), manifest)
    files = manifest.get("files")
    if not isinstance(files, list):
        raise CaseArchiveError("Case archive manifest files must be a list.")

    expected_db_archive_rel = f"case/{case_id}/case.db"
    manifest_archive_paths: set[str] = set()
    total_uncompressed = 0

    with zipfile.ZipFile(_io_path(zip_path)) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ARCHIVE_ENTRY_COUNT:
            raise CaseArchiveError("Case archive entry count exceeds limit.")

        info_by_name: dict[str, zipfile.ZipInfo] = {}
        for info in infos:
            _assert_safe_posix_rel(info.filename)
            if info.is_dir():
                continue
            if info.filename in info_by_name:
                raise CaseArchiveError(f"Case archive contains duplicate entry: {info.filename}")
            info_by_name[info.filename] = info
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_ARCHIVE_TOTAL_BYTES:
                raise CaseArchiveError("Case archive uncompressed size exceeds limit.")
            if info.file_size > MAX_ARCHIVE_ENTRY_BYTES:
                raise CaseArchiveError("Case archive entry exceeds size limit.")
            if _compression_ratio_exceeded(info):
                raise CaseArchiveError("Case archive compression ratio exceeds limit.")

        for required in ("manifest.json", "manifest.md"):
            if required not in info_by_name:
                raise CaseArchiveError(f"Case archive missing required entry: {required}")

        for item in files:
            if not isinstance(item, dict):
                raise CaseArchiveError("Case archive manifest file entries must be objects.")
            archive_rel = str(item.get("archive_rel_path") or "")
            case_rel = str(item.get("case_rel_path") or "")
            home_rel = str(item.get("home_rel_path") or "")
            _validate_manifest_file_paths(case_id, archive_rel, case_rel, home_rel)
            if archive_rel in manifest_archive_paths:
                raise CaseArchiveError(f"Case archive manifest duplicates file entry: {archive_rel}")
            manifest_archive_paths.add(archive_rel)
            info = info_by_name.get(archive_rel)
            if info is None:
                raise CaseArchiveError(f"Case archive missing file entry: {archive_rel}")

            expected_size = item.get("size")
            if not isinstance(expected_size, int) or expected_size < 0:
                raise CaseArchiveError("Case archive manifest contains invalid file size.")
            if info.file_size != expected_size:
                raise CaseArchiveError(f"Case archive size mismatch: {archive_rel}")

            expected_sha = str(item.get("sha256") or "").lower()
            if not _is_sha256_hex(expected_sha):
                raise CaseArchiveError("Case archive manifest contains invalid SHA256.")
            actual_sha = hashlib.sha256(archive.read(archive_rel)).hexdigest()
            if actual_sha != expected_sha:
                raise CaseArchiveError(f"Case archive SHA256 mismatch: {archive_rel}")

        _validate_manifest_schema(case_id, manifest)

        allowed_entries = manifest_archive_paths | {"manifest.json", "manifest.md"}
        extra_entries = set(info_by_name) - allowed_entries
        if extra_entries:
            extra = sorted(extra_entries)[0]
            raise CaseArchiveError(f"Case archive contains unmanifested entry: {extra}")

    if expected_db_archive_rel not in manifest_archive_paths:
        raise CaseArchiveError("Case archive manifest is missing case database.")


def _validate_manifest_schema(case_id: str, manifest: dict[str, Any]) -> None:
    if manifest.get("archive_kind") != "full_case_workspace":
        raise CaseArchiveError("Case archive manifest archive_kind is invalid.")

    restore_policy = manifest.get("restore_policy")
    if not isinstance(restore_policy, dict):
        raise CaseArchiveError("Case archive manifest restore_policy must be an object.")
    if restore_policy.get("target") != "TRACEUSB_HOME/cases":
        raise CaseArchiveError("Case archive manifest restore_policy target is invalid.")
    if restore_policy.get("conflict") != "reject_existing":
        raise CaseArchiveError("Case archive manifest restore_policy conflict is invalid.")
    if restore_policy.get("schema_migration") != "same_version_only":
        raise CaseArchiveError("Case archive manifest restore_policy schema_migration is invalid.")

    case_section = manifest.get("case")
    if not isinstance(case_section, dict):
        raise CaseArchiveError("Case archive manifest is missing case section.")
    if case_section.get("case_dir_rel") != f"cases/{case_id}":
        raise CaseArchiveError("Case archive manifest case_dir_rel does not match case_id.")
    if case_section.get("case_db_rel") != f"cases/{case_id}/case.db":
        raise CaseArchiveError("Case archive manifest case_db_rel does not match case_id.")

    summary = manifest.get("summary")
    files = manifest.get("files")
    if not isinstance(summary, dict):
        raise CaseArchiveError("Case archive manifest summary must be an object.")
    if not isinstance(files, list):
        raise CaseArchiveError("Case archive manifest files must be a list.")
    if summary.get("file_count") != len(files):
        raise CaseArchiveError("Case archive manifest file_count does not match files.")
    total_bytes = sum(item["size"] for item in files if isinstance(item, dict))
    if summary.get("total_bytes") != total_bytes:
        raise CaseArchiveError("Case archive manifest total_bytes does not match files.")

    hygiene = manifest.get("hygiene")
    if not isinstance(hygiene, dict):
        raise CaseArchiveError("Case archive manifest hygiene must be an object.")
    if hygiene.get("passed") is not True:
        raise CaseArchiveError("Case archive manifest hygiene did not pass.")
    if hygiene.get("checked_file_count") != len(files):
        raise CaseArchiveError("Case archive manifest hygiene file count does not match files.")

    side_effects = manifest.get("side_effects")
    if not isinstance(side_effects, dict):
        raise CaseArchiveError("Case archive manifest side_effects must be an object.")


def _validate_manifest_file_paths(
    case_id: str,
    archive_rel: str,
    case_rel: str,
    home_rel: str,
) -> None:
    for rel_path in (archive_rel, case_rel, home_rel):
        _assert_safe_posix_rel(rel_path)

    expected_archive_prefix = f"case/{case_id}/"
    expected_home_prefix = f"cases/{case_id}/"
    if not archive_rel.startswith(expected_archive_prefix):
        raise CaseArchiveError("Case archive manifest contains unsafe archive path.")
    if not home_rel.startswith(expected_home_prefix):
        raise CaseArchiveError("Case archive manifest contains unsafe home path.")
    if archive_rel != f"{expected_archive_prefix}{case_rel}":
        raise CaseArchiveError("Case archive manifest archive path does not match case path.")
    if home_rel != f"{expected_home_prefix}{case_rel}":
        raise CaseArchiveError("Case archive manifest home path does not match case path.")


def _is_sha256_hex(value: str) -> bool:
    if len(value) != 64:
        return False
    try:
        int(value, 16)
    except ValueError:
        return False
    return True


def _compression_ratio_exceeded(info: zipfile.ZipInfo) -> bool:
    if info.file_size <= 0:
        return False
    if info.compress_size <= 0:
        return True
    return (info.file_size / info.compress_size) > MAX_ARCHIVE_COMPRESSION_RATIO


def _extract_archive(zip_path: Path, output_dir: Path) -> None:
    resolved_output_dir = output_dir.resolve()
    with zipfile.ZipFile(_io_path(zip_path)) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            _assert_safe_posix_rel(info.filename)
            output_path = (output_dir / Path(info.filename)).resolve()
            try:
                output_path.relative_to(resolved_output_dir)
            except ValueError as exc:
                raise CaseArchiveError("Case archive entry escapes restore directory.") from exc
            io_output_path = _io_path(output_path)
            io_output_path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info, "r") as source, io_output_path.open("wb") as target:
                shutil.copyfileobj(source, target, length=1024 * 1024)


def _rewrite_restored_paths(runtime: RuntimePaths, case_id: str) -> dict[str, int]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    counts = {"cases": 0, "evidence": 0, "commands": 0}

    with create_session(db_path) as session:
        case_record = session.get(CaseRecord, case_id)
        if case_record is None:
            raise CaseArchiveError(f"Restored case record not found: {case_id}")
        case_record.case_dir_abs = str(case_dir)
        case_record.case_dir_rel = runtime.rel_to_home(case_dir).as_posix()
        session.add(case_record)
        counts["cases"] = 1

        for evidence in session.exec(
            select(EvidenceRecord).where(EvidenceRecord.case_id == case_id)
        ).all():
            if evidence.stored_rel_path:
                evidence.stored_abs_path = str(runtime.abs_from_rel(evidence.stored_rel_path))
                session.add(evidence)
                counts["evidence"] += 1

        for command in session.exec(
            select(CommandRecord).where(CommandRecord.case_id == case_id)
        ).all():
            command.traceusb_home_abs = str(runtime.traceusb_home)
            command.case_dir_abs = str(case_dir)
            if command.cwd_rel:
                command.cwd_abs = str(runtime.abs_from_rel(command.cwd_rel))
            if command.stdout_rel_path:
                command.stdout_abs_path = str(runtime.abs_from_rel(command.stdout_rel_path))
            if command.stderr_rel_path:
                command.stderr_abs_path = str(runtime.abs_from_rel(command.stderr_rel_path))
            if command.evidence_rel_path:
                command.evidence_abs_path = str(runtime.abs_from_rel(command.evidence_rel_path))
            session.add(command)
            counts["commands"] += 1

        session.commit()

    return counts


def _verify_restored_files(
    runtime: RuntimePaths,
    case_id: str,
    manifest: dict[str, Any],
) -> int:
    verified = 0
    for item in manifest["files"]:
        home_rel = str(item["home_rel_path"])
        _assert_safe_posix_rel(home_rel)
        path = runtime.abs_from_rel(home_rel)
        if not _io_path(path).is_file():
            raise CaseArchiveError(f"Restored file missing: {home_rel}")
        if _sha256_file(path) != str(item["sha256"]).lower():
            raise CaseArchiveError(f"Restored file SHA256 mismatch: {home_rel}")
        verified += 1

    return verified


def _verify_restored_readability(runtime: RuntimePaths, case_id: str) -> None:
    read_case(runtime, case_id)
    list_evidence(runtime, case_id)
    list_commands(runtime, case_id)
