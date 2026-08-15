from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.services.case_read import CaseReadNotFound, list_commands, list_evidence
from app.services.cases import safe_case_dir


DEFAULT_LIMIT_BYTES = 65536
MAX_LIMIT_BYTES = 262144
VALID_REF_TYPES = {"evidence", "command", "rel_path"}
VALID_ARTIFACTS = {"raw", "stdout", "stderr", "evidence", "file"}


def read_case_artifact(
    runtime: RuntimePaths,
    case_id: str,
    ref_type: str,
    ref: str,
    artifact: str = "raw",
    offset: int = 0,
    limit: int = DEFAULT_LIMIT_BYTES,
) -> dict[str, Any]:
    normalized_ref_type = _normalize_ref_type(ref_type)
    normalized_artifact = _normalize_artifact(artifact)
    normalized_offset = _normalize_offset(offset)
    normalized_limit = _normalize_limit(limit)
    case_dir = safe_case_dir(runtime, case_id)
    if not io_path(case_dir).is_dir():
        raise CaseReadNotFound(f"Case directory not found: {case_id}")

    rel_path, expected_sha256 = _resolve_ref(
        runtime,
        case_id,
        normalized_ref_type,
        ref,
        normalized_artifact,
    )
    path = _resolve_case_local_path(runtime, case_dir, rel_path)
    if not io_path(path).is_file():
        raise FileNotFoundError(f"Artifact not found: {rel_path}")

    size = io_path(path).stat().st_size
    read_result = _read_bounded_text(path, normalized_offset, normalized_limit)
    file_sha256 = expected_sha256 or _sha256_file(path)

    return {
        "case_id": case_id,
        "ref_type": normalized_ref_type,
        "ref": ref,
        "artifact": normalized_artifact,
        "rel_path": rel_path,
        "abs_path": str(path),
        "filename": path.name,
        "size": size,
        "sha256": file_sha256,
        **read_result,
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }


def _resolve_ref(
    runtime: RuntimePaths,
    case_id: str,
    ref_type: str,
    ref: str,
    artifact: str,
) -> tuple[str, str]:
    normalized_ref = ref.strip()
    if not normalized_ref:
        raise ValueError("ref must not be empty.")

    if ref_type == "evidence":
        if artifact != "raw":
            raise ValueError("evidence ref only supports artifact=raw.")
        for item in list_evidence(runtime, case_id):
            if item["evidence_id"] == normalized_ref:
                return str(item["stored_rel_path"]), str(item.get("sha256") or "")
        raise FileNotFoundError(f"Evidence not found in case: {normalized_ref}")

    if ref_type == "command":
        for item in list_commands(runtime, case_id):
            if item["command_id"] != normalized_ref:
                continue
            if artifact == "stdout":
                return str(item["stdout_rel_path"]), ""
            if artifact == "stderr":
                return str(item["stderr_rel_path"]), ""
            if artifact == "evidence":
                return str(item["evidence_rel_path"]), ""
            raise ValueError("command ref supports artifact=stdout, stderr, or evidence.")
        raise FileNotFoundError(f"Command not found in case: {normalized_ref}")

    if ref_type == "rel_path":
        if artifact != "file":
            raise ValueError("rel_path ref only supports artifact=file.")
        return normalized_ref.replace("\\", "/"), ""

    raise ValueError(f"Unsupported ref_type: {ref_type}")


def _resolve_case_local_path(runtime: RuntimePaths, case_dir: Path, rel_path: str) -> Path:
    path = runtime.abs_from_rel(rel_path)
    try:
        path.relative_to(case_dir)
    except ValueError as exc:
        raise ValueError("Artifact path escapes current case workspace.") from exc
    return path


def _read_bounded_text(path: Path, offset: int, limit: int) -> dict[str, Any]:
    size = io_path(path).stat().st_size
    if offset > size:
        raise ValueError("offset must be <= artifact size.")

    with io_path(path).open("rb") as handle:
        probe = handle.read(min(4096, size))
        is_binary = _looks_binary(probe)
        handle.seek(offset)
        chunk = handle.read(limit)

    if is_binary:
        return {
            "offset": offset,
            "limit": limit,
            "returned_bytes": 0,
            "next_offset": None,
            "truncated": False,
            "is_binary": True,
            "encoding": "",
            "content_text": "",
            "warnings": ["binary_artifact_not_decoded"],
        }

    returned = len(chunk)
    next_offset = offset + returned if offset + returned < size else None
    content_text, encoding, decode_warnings = _decode_text(chunk)
    return {
        "offset": offset,
        "limit": limit,
        "returned_bytes": returned,
        "next_offset": next_offset,
        "truncated": next_offset is not None,
        "is_binary": False,
        "encoding": encoding,
        "content_text": content_text,
        "warnings": decode_warnings,
    }


def _normalize_ref_type(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in VALID_REF_TYPES:
        raise ValueError(f"Unsupported ref_type: {value}")
    return normalized


def _normalize_artifact(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in VALID_ARTIFACTS:
        raise ValueError(f"Unsupported artifact: {value}")
    return normalized


def _normalize_offset(value: int) -> int:
    if value < 0:
        raise ValueError("offset must be >= 0.")
    return value


def _normalize_limit(value: int) -> int:
    if value < 1:
        raise ValueError("limit must be >= 1.")
    if value > MAX_LIMIT_BYTES:
        raise ValueError(f"limit must be <= {MAX_LIMIT_BYTES}.")
    return value


def _looks_binary(data: bytes) -> bool:
    if not data:
        return False
    if b"\x00" in data:
        return True
    control_count = sum(1 for item in data if item < 32 and item not in (9, 10, 13))
    return control_count / max(len(data), 1) > 0.10


def _decode_text(data: bytes) -> tuple[str, str, list[str]]:
    if not data:
        return "", "utf-8-sig", []
    try:
        return data.decode("utf-8-sig"), "utf-8-sig", []
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("gb18030"), "gb18030", []
    except UnicodeDecodeError:
        return (
            data.decode("utf-8", errors="replace"),
            "utf-8-replace",
            ["decode_used_replacement_characters"],
        )


def _sha256_file(path: Path) -> str:
    hasher = sha256()
    with io_path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()
