from __future__ import annotations

import json
import re
import shutil
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, BinaryIO

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.log_import import (
    SAFE_FILENAME_PATTERN,
    ImportResult,
    _require_case_workspace,
    import_evidence_path,
    validate_source_type,
)
from app.services.upload_import import UPLOAD_CHUNK_BYTES


MAX_BUNDLE_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_BUNDLE_ENTRY_COUNT = 200
MAX_BUNDLE_ENTRY_BYTES = 100 * 1024 * 1024
MAX_BUNDLE_TOTAL_BYTES = 500 * 1024 * 1024
MAX_BUNDLE_COMPRESSION_RATIO = 100
BUNDLE_SCHEMA_VERSION = "zip_bundle_import_v1"


@dataclass(frozen=True)
class BundleSkippedEntry:
    zip_entry: str
    reason: str
    detail: str = ""


@dataclass(frozen=True)
class BundleImportedEntry:
    zip_entry: str
    extracted_abs_path: str
    extracted_rel_path: str
    evidence_id: str
    source_type: str
    stored_abs_path: str
    stored_rel_path: str
    sha256: str
    detected_format: str
    ioc_summary: dict[str, list[str]]
    warnings: list[str]


@dataclass(frozen=True)
class BundleImportResult:
    case_id: str
    bundle_id: str
    status: str
    source_type: str
    original_filename: str
    zip_abs_path: str
    zip_rel_path: str
    zip_sha256: str
    zip_size: int
    manifest_abs_path: str
    manifest_rel_path: str
    manifest_sha256: str
    imported: list[BundleImportedEntry]
    skipped: list[BundleSkippedEntry]
    warnings: list[str]
    audit: dict[str, str | None]


def import_uploaded_bundle(
    runtime: RuntimePaths,
    case_id: str,
    source_type: str,
    upload_filename: str | None,
    file_obj: BinaryIO,
) -> BundleImportResult:
    normalized_source_type = validate_source_type(source_type)
    case_dir = _require_case_workspace(runtime, case_id)
    bundle_id = _next_bundle_id(case_dir, case_id)
    bundle_root = case_dir / "imports" / "bundles" / bundle_id
    source_dir = bundle_root / "source"
    extracted_dir = bundle_root / "extracted"
    manifest_path = bundle_root / "manifest.json"
    source_dir.mkdir(parents=True, exist_ok=True)
    extracted_dir.mkdir(parents=True, exist_ok=True)

    original_filename = _safe_zip_filename(upload_filename)
    staged_zip = source_dir / original_filename
    _assert_path_under(staged_zip, source_dir)

    try:
        total_size = _stream_to_file(file_obj, staged_zip)
        if total_size == 0:
            raise ValueError("uploaded bundle must not be empty.")
        if not zipfile.is_zipfile(staged_zip):
            raise ValueError("uploaded bundle must be a valid ZIP archive.")

        zip_rel_path = runtime.rel_to_home(staged_zip).as_posix()
        manifest_rel_path = runtime.rel_to_home(manifest_path).as_posix()
        imported, skipped, warnings = _extract_and_import_entries(
            runtime=runtime,
            case_id=case_id,
            case_dir=case_dir,
            bundle_id=bundle_id,
            source_zip_rel_path=zip_rel_path,
            manifest_rel_path=manifest_rel_path,
            source_zip=staged_zip,
            extracted_dir=extracted_dir,
            source_type=normalized_source_type,
        )
        status = _bundle_status(imported, skipped, warnings)
        _write_manifest(
            runtime=runtime,
            case_id=case_id,
            bundle_id=bundle_id,
            status=status,
            source_type=normalized_source_type,
            original_filename=original_filename,
            staged_zip=staged_zip,
            manifest_path=manifest_path,
            imported=imported,
            skipped=skipped,
            warnings=warnings,
            audit_id=None,
        )
        audit_id = _write_bundle_audit(
            case_dir=case_dir,
            case_id=case_id,
            bundle_id=bundle_id,
            status=status,
            imported=imported,
            skipped=skipped,
            warnings=warnings,
            manifest_rel_path=manifest_rel_path,
        )
        _write_manifest(
            runtime=runtime,
            case_id=case_id,
            bundle_id=bundle_id,
            status=status,
            source_type=normalized_source_type,
            original_filename=original_filename,
            staged_zip=staged_zip,
            manifest_path=manifest_path,
            imported=imported,
            skipped=skipped,
            warnings=warnings,
            audit_id=audit_id,
        )
        return BundleImportResult(
            case_id=case_id,
            bundle_id=bundle_id,
            status=status,
            source_type=normalized_source_type,
            original_filename=original_filename,
            zip_abs_path=str(staged_zip.resolve()),
            zip_rel_path=zip_rel_path,
            zip_sha256=_sha256_file(staged_zip),
            zip_size=staged_zip.stat().st_size,
            manifest_abs_path=str(manifest_path.resolve()),
            manifest_rel_path=manifest_rel_path,
            manifest_sha256=_sha256_file(manifest_path),
            imported=imported,
            skipped=skipped,
            warnings=warnings,
            audit={"action_type": "import.bundle.completed", "audit_id": audit_id},
        )
    except Exception:
        if bundle_root.exists() and not manifest_path.exists():
            shutil.rmtree(bundle_root, ignore_errors=True)
        raise


def _extract_and_import_entries(
    runtime: RuntimePaths,
    case_id: str,
    case_dir: Path,
    bundle_id: str,
    source_zip_rel_path: str,
    manifest_rel_path: str,
    source_zip: Path,
    extracted_dir: Path,
    source_type: str,
) -> tuple[list[BundleImportedEntry], list[BundleSkippedEntry], list[str]]:
    imported: list[BundleImportedEntry] = []
    skipped: list[BundleSkippedEntry] = []
    warnings: list[str] = []
    total_extracted = 0
    seen_outputs: set[Path] = set()

    with zipfile.ZipFile(source_zip) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_BUNDLE_ENTRY_COUNT:
            warnings.append(
                f"entry count exceeds limit {MAX_BUNDLE_ENTRY_COUNT}; extra entries skipped"
            )
        for index, info in enumerate(infos):
            if index >= MAX_BUNDLE_ENTRY_COUNT:
                skipped.append(BundleSkippedEntry(info.filename, "entry_count_exceeded"))
                continue
            if info.is_dir():
                continue
            safe_rel = _safe_entry_relative_path(info.filename)
            if safe_rel is None:
                skipped.append(BundleSkippedEntry(info.filename, "unsafe_path"))
                continue
            if safe_rel.suffix.lower() == ".zip":
                skipped.append(
                    BundleSkippedEntry(info.filename, "nested_zip_not_supported")
                )
                continue
            if info.file_size > MAX_BUNDLE_ENTRY_BYTES:
                skipped.append(BundleSkippedEntry(info.filename, "entry_too_large"))
                continue
            if _compression_ratio_exceeded(info):
                skipped.append(
                    BundleSkippedEntry(info.filename, "compression_ratio_exceeded")
                )
                continue

            output_path = _dedupe_output_path(extracted_dir / safe_rel, seen_outputs)
            _assert_path_under(output_path, extracted_dir)
            output_path.parent.mkdir(parents=True, exist_ok=True)

            written, stop_reason = _extract_entry(
                archive=archive,
                info=info,
                output_path=output_path,
                total_extracted=total_extracted,
            )
            total_extracted += written
            if stop_reason:
                skipped.append(BundleSkippedEntry(info.filename, stop_reason))
                output_path.unlink(missing_ok=True)
                if stop_reason == "total_size_exceeded":
                    warnings.append(
                        f"total extracted bytes exceeded limit {MAX_BUNDLE_TOTAL_BYTES}; extraction stopped"
                    )
                    return imported, skipped, warnings
                continue
            if not output_path.exists():
                continue

            try:
                result = import_evidence_path(runtime, case_id, output_path, source_type)
            except (ValueError, FileNotFoundError, IsADirectoryError) as exc:
                skipped.append(
                    BundleSkippedEntry(info.filename, "import_failed", str(exc))
                )
                continue

            _attach_bundle_lineage(
                case_dir=case_dir,
                evidence_id=result.evidence_id,
                bundle_id=bundle_id,
                zip_rel_path=source_zip_rel_path,
                zip_entry=info.filename,
                manifest_rel_path=manifest_rel_path,
            )
            imported.append(_imported_entry(runtime, info.filename, output_path, result))

    return imported, skipped, warnings


def _extract_entry(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    output_path: Path,
    total_extracted: int,
) -> tuple[int, str]:
    written = 0
    with archive.open(info, "r") as source, output_path.open("wb") as target:
        while True:
            chunk = source.read(UPLOAD_CHUNK_BYTES)
            if not chunk:
                break
            written += len(chunk)
            if written > MAX_BUNDLE_ENTRY_BYTES:
                return written, "entry_too_large"
            if total_extracted + written > MAX_BUNDLE_TOTAL_BYTES:
                return written, "total_size_exceeded"
            target.write(chunk)
    return written, ""


def _stream_to_file(file_obj: BinaryIO, destination: Path) -> int:
    total_size = 0
    with destination.open("wb") as output:
        while True:
            chunk = file_obj.read(UPLOAD_CHUNK_BYTES)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > MAX_BUNDLE_UPLOAD_BYTES:
                raise ValueError(
                    f"uploaded bundle exceeds maximum size: {MAX_BUNDLE_UPLOAD_BYTES} bytes"
                )
            output.write(chunk)
    return total_size


def _next_bundle_id(case_dir: Path, case_id: str) -> str:
    match = re.match(r"^CASE-(\d{8})-", case_id)
    if not match:
        raise ValueError("case_id must include date segment CASE-YYYYMMDD-*.")
    case_date = match.group(1)
    bundle_root = case_dir / "imports" / "bundles"
    max_sequence = 0
    if bundle_root.is_dir():
        pattern = re.compile(rf"^BUNDLE-{case_date}-(\d{{4}})$")
        for child in bundle_root.iterdir():
            current = pattern.fullmatch(child.name)
            if current:
                max_sequence = max(max_sequence, int(current.group(1)))
    return f"BUNDLE-{case_date}-{max_sequence + 1:04d}"


def _safe_zip_filename(filename: str | None) -> str:
    if filename is None or not filename.strip():
        raise ValueError("uploaded bundle filename must not be empty.")
    windows_name = PureWindowsPath(filename.strip()).name
    posix_name = PurePosixPath(windows_name).name
    candidate = Path(posix_name).name
    stem = SAFE_FILENAME_PATTERN.sub("-", Path(candidate).stem).strip(".-") or "bundle"
    return f"{stem}.zip"


def _safe_entry_relative_path(entry_name: str) -> Path | None:
    normalized = entry_name.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or not normalized.strip():
        return None
    if normalized.startswith("//") or PureWindowsPath(normalized).drive:
        return None
    if any(part in {"", ".", ".."} for part in pure.parts):
        return None
    safe_parts = [
        SAFE_FILENAME_PATTERN.sub("-", part).strip(".-") or "entry"
        for part in pure.parts
    ]
    return Path(*safe_parts)


def _compression_ratio_exceeded(info: zipfile.ZipInfo) -> bool:
    if info.file_size <= 0:
        return False
    if info.compress_size <= 0:
        return True
    return (info.file_size / info.compress_size) > MAX_BUNDLE_COMPRESSION_RATIO


def _dedupe_output_path(path: Path, seen_outputs: set[Path]) -> Path:
    candidate = path
    index = 1
    while candidate.resolve() in seen_outputs or candidate.exists():
        candidate = path.with_name(f"{path.stem}-{index}{path.suffix}")
        index += 1
    seen_outputs.add(candidate.resolve())
    return candidate


def _imported_entry(
    runtime: RuntimePaths,
    zip_entry: str,
    extracted_path: Path,
    result: ImportResult,
) -> BundleImportedEntry:
    return BundleImportedEntry(
        zip_entry=zip_entry,
        extracted_abs_path=str(extracted_path.resolve()),
        extracted_rel_path=runtime.rel_to_home(extracted_path).as_posix(),
        evidence_id=result.evidence_id,
        source_type=result.source_type,
        stored_abs_path=result.stored_abs_path,
        stored_rel_path=result.stored_rel_path,
        sha256=result.sha256,
        detected_format=result.detected_format,
        ioc_summary=result.ioc_summary,
        warnings=result.warnings,
    )


def _attach_bundle_lineage(
    case_dir: Path,
    evidence_id: str,
    bundle_id: str,
    zip_rel_path: str,
    zip_entry: str,
    manifest_rel_path: str,
) -> None:
    with create_session(case_dir / "case.db") as session:
        evidence = session.get(EvidenceRecord, evidence_id)
        if evidence is None:
            raise FileNotFoundError(f"Evidence not found after bundle import: {evidence_id}")
        notes = _json_or_empty(evidence.notes)
        notes.update(
            {
                "bundle_id": bundle_id,
                "bundle_source_zip_rel_path": zip_rel_path,
                "bundle_zip_entry": zip_entry,
                "bundle_manifest_rel_path": manifest_rel_path,
            }
        )
        evidence.notes = json.dumps(notes, ensure_ascii=False, sort_keys=True)
        session.add(evidence)
        session.commit()


def _write_manifest(
    runtime: RuntimePaths,
    case_id: str,
    bundle_id: str,
    status: str,
    source_type: str,
    original_filename: str,
    staged_zip: Path,
    manifest_path: Path,
    imported: list[BundleImportedEntry],
    skipped: list[BundleSkippedEntry],
    warnings: list[str],
    audit_id: str | None,
) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "case_id": case_id,
        "bundle_id": bundle_id,
        "status": status,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_type": source_type,
        "original_filename": original_filename,
        "zip_abs_path": str(staged_zip.resolve()),
        "zip_rel_path": runtime.rel_to_home(staged_zip).as_posix(),
        "zip_sha256": _sha256_file(staged_zip),
        "zip_size": staged_zip.stat().st_size,
        "bounds": {
            "max_entry_count": MAX_BUNDLE_ENTRY_COUNT,
            "max_entry_bytes": MAX_BUNDLE_ENTRY_BYTES,
            "max_total_bytes": MAX_BUNDLE_TOTAL_BYTES,
            "max_compression_ratio": MAX_BUNDLE_COMPRESSION_RATIO,
        },
        "manifest_abs_path": str(manifest_path.resolve()),
        "manifest_rel_path": runtime.rel_to_home(manifest_path).as_posix(),
        "imported": [asdict(item) for item in imported],
        "skipped": [asdict(item) for item in skipped],
        "warnings": warnings,
        "audit": {
            "action_type": "import.bundle.completed",
            "audit_id": audit_id,
        },
    }
    manifest_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )


def _write_bundle_audit(
    case_dir: Path,
    case_id: str,
    bundle_id: str,
    status: str,
    imported: list[BundleImportedEntry],
    skipped: list[BundleSkippedEntry],
    warnings: list[str],
    manifest_rel_path: str,
) -> str | None:
    return append_audit_event(
        case_dir,
        "import.bundle.completed",
        {
            "case_id": case_id,
            "bundle_id": bundle_id,
            "status": status,
            "imported_evidence_ids": [item.evidence_id for item in imported],
            "imported_count": len(imported),
            "skipped_count": len(skipped),
            "skipped": [asdict(item) for item in skipped],
            "warnings": warnings,
            "manifest_rel_path": manifest_rel_path,
        },
    )


def _bundle_status(
    imported: list[BundleImportedEntry],
    skipped: list[BundleSkippedEntry],
    warnings: list[str],
) -> str:
    if not imported:
        return "empty"
    if skipped or warnings:
        return "partial"
    return "completed"


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _assert_path_under(path: Path, root: Path) -> None:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("bundle path escapes expected directory.") from exc


def _json_or_empty(value: str) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
