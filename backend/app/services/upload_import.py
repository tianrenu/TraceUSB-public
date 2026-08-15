from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.services.log_import import (
    SAFE_FILENAME_PATTERN,
    ImportResult,
    _require_case_workspace,
    import_evidence_path,
    validate_source_type,
)


MAX_UPLOAD_BYTES = 100 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024


def safe_upload_filename(filename: str | None) -> str:
    if filename is None or not filename.strip():
        raise ValueError("uploaded filename must not be empty.")
    candidate = _basename(filename.strip())
    suffix = Path(candidate).suffix or ".bin"
    stem = Path(candidate).stem or "uploaded-evidence"
    safe_stem = SAFE_FILENAME_PATTERN.sub("-", stem).strip(".-") or "uploaded-evidence"
    safe_suffix = SAFE_FILENAME_PATTERN.sub("", suffix) or ".bin"
    return f"{safe_stem}-{uuid4().hex[:12]}{safe_suffix}"


def import_uploaded_file(
    runtime: RuntimePaths,
    case_id: str,
    source_type: str,
    upload_filename: str | None,
    file_obj: BinaryIO,
) -> ImportResult:
    validate_source_type(source_type)
    case_dir = _require_case_workspace(runtime, case_id)
    upload_dir = case_dir / "imports" / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    staged_path = upload_dir / safe_upload_filename(upload_filename)
    _assert_path_under(staged_path, upload_dir)

    try:
        total_size = _stream_to_file(file_obj, staged_path)
        if total_size == 0:
            raise ValueError("uploaded file must not be empty.")
        return import_evidence_path(
            runtime=runtime,
            case_id=case_id,
            source_path=staged_path,
            source_type=source_type,
        )
    except Exception:
        staged_path.unlink(missing_ok=True)
        raise


def _stream_to_file(file_obj: BinaryIO, destination: Path) -> int:
    total_size = 0
    with destination.open("wb") as output:
        while True:
            chunk = file_obj.read(UPLOAD_CHUNK_BYTES)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > MAX_UPLOAD_BYTES:
                raise ValueError(
                    f"uploaded file exceeds maximum size: {MAX_UPLOAD_BYTES} bytes"
                )
            output.write(chunk)
    return total_size


def _basename(filename: str) -> str:
    windows_name = PureWindowsPath(filename).name
    posix_name = PurePosixPath(windows_name).name
    return Path(posix_name).name


def _assert_path_under(path: Path, root: Path) -> None:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("uploaded file path escapes case upload directory.") from exc
