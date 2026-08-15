from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO
from uuid import uuid4

from sqlmodel import select

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.db.migrations.runner import ensure_case_schema
from app.db.models import AuditEventRecord, StagedAttachmentRecord, utc_now
from app.db.session import create_session
from app.services.audit import mirror_existing_audit_event
from app.services.case_read import case_read_only_session
from app.services.cases import safe_case_dir, safe_case_managed_path
from app.services.upload_import import (
    MAX_UPLOAD_BYTES,
    UPLOAD_CHUNK_BYTES,
    safe_upload_filename,
)


ATTACHMENT_STAGE_ACTION = "agent.attachment.staged"
ATTACHMENT_STATUSES = {
    "staged",
    "importing",
    "imported",
    "invalid",
    "outcome_unknown",
}
MAX_LIST_ATTACHMENTS = 50
MAX_DISPLAY_FILENAME_CHARS = 32


class StagedAttachmentError(RuntimeError):
    """Base staged attachment service failure."""


class StagedAttachmentAuditMirrorFailed(StagedAttachmentError):
    """The durable stage record committed but audit.log mirroring failed."""


@dataclass(frozen=True, slots=True)
class StagedAttachment:
    attachment_id: str
    case_id: str
    original_filename: str
    stored_filename: str
    staged_rel_path: str
    sha256: str
    size: int
    status: str
    claim_tool_call_id: str
    claimed_source_type: str
    evidence_id: str
    import_audit_id: str
    error_code: str
    error_detail: str
    created_at: str
    updated_at: str
    audit_id: str | None = None


def stage_attachment(
    runtime: RuntimePaths,
    case_id: str,
    upload_filename: str | None,
    file_obj: BinaryIO,
) -> StagedAttachment:
    case_dir = safe_case_dir(runtime, case_id)
    if not io_path(case_dir).is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir}")
    ensure_case_schema(runtime, case_id)

    attachment_id = f"ATT-{uuid4().hex.upper()}"
    original_filename = _bounded_display_filename(upload_filename)
    stored_filename = safe_upload_filename(original_filename)
    relative_path = (
        Path("imports")
        / "staged"
        / attachment_id
        / "source"
        / stored_filename
    )
    staged_path = safe_case_managed_path(runtime, case_id, relative_path)
    # Keep the persisted/returned path canonical, but route the actual mkdir and
    # file open through the Windows extended-length I/O boundary.  A long
    # TRACEUSB_HOME plus a valid Case ID can otherwise make the final staged
    # attachment path cross the legacy MAX_PATH limit even though containment
    # validation succeeds.
    staged_io_path = io_path(staged_path)
    staged_io_path.parent.mkdir(parents=True, exist_ok=False)
    safe_case_managed_path(runtime, case_id, relative_path.parent)
    staged_rel_path = runtime.rel_to_home(staged_path).as_posix()

    digest = sha256()
    total_size = 0
    try:
        with staged_io_path.open("xb") as output:
            while True:
                chunk = file_obj.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total_size += len(chunk)
                if total_size > MAX_UPLOAD_BYTES:
                    raise ValueError(
                        f"uploaded file exceeds maximum size: {MAX_UPLOAD_BYTES} bytes"
                    )
                digest.update(chunk)
                output.write(chunk)
        if total_size == 0:
            raise ValueError("uploaded file must not be empty.")
    except Exception:
        _cleanup_uncommitted_stage(staged_path)
        raise

    now = utc_now()
    audit_id = f"AUD-ATT-STAGE-{attachment_id.removeprefix('ATT-')}"
    details = {
        "schema_version": "traceusb.staged_attachment.v1",
        "attachment_id": attachment_id,
        "case_id": case_id,
        "original_filename": original_filename,
        "stored_filename": stored_filename,
        "staged_abs_path": str(staged_path.resolve()),
        "staged_rel_path": staged_rel_path,
        "sha256": digest.hexdigest(),
        "size": total_size,
        "status": "staged",
    }
    record = StagedAttachmentRecord(
        attachment_id=attachment_id,
        case_id=case_id,
        original_filename=original_filename,
        stored_filename=stored_filename,
        staged_abs_path=str(staged_path.resolve()),
        staged_rel_path=staged_rel_path,
        sha256=digest.hexdigest(),
        size=total_size,
        status="staged",
        created_at=now,
        updated_at=now,
    )
    result: StagedAttachment
    try:
        with create_session(case_dir / "case.db") as session:
            try:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                session.add(record)
                session.add(
                    AuditEventRecord(
                        audit_id=audit_id,
                        case_id=case_id,
                        action_type=ATTACHMENT_STAGE_ACTION,
                        target=attachment_id,
                        details_json=json.dumps(
                            details,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ),
                        created_at=now,
                    )
                )
                session.commit()
                session.refresh(record)
                result = _record_to_attachment(record, audit_id=audit_id)
            except Exception:
                session.rollback()
                raise
    except Exception:
        _cleanup_uncommitted_stage(staged_path)
        raise

    try:
        mirror_existing_audit_event(case_dir, audit_id)
    except Exception as exc:
        raise StagedAttachmentAuditMirrorFailed(
            "Attachment was staged, but durable audit mirroring failed."
        ) from exc
    return result


def list_staged_attachments(
    runtime: RuntimePaths,
    case_id: str,
    *,
    limit: int = MAX_LIST_ATTACHMENTS,
) -> list[StagedAttachment]:
    bounded_limit = max(1, min(int(limit), MAX_LIST_ATTACHMENTS))
    with case_read_only_session(runtime, case_id) as session:
        records = session.exec(
            select(StagedAttachmentRecord)
            .where(StagedAttachmentRecord.case_id == case_id)
            .order_by(StagedAttachmentRecord.created_at.desc())
            .limit(bounded_limit)
        ).all()
    return [_record_to_attachment(item) for item in records]


def staged_attachment_to_dict(value: StagedAttachment) -> dict[str, object]:
    return asdict(value)


def _record_to_attachment(
    record: StagedAttachmentRecord,
    *,
    audit_id: str | None = None,
) -> StagedAttachment:
    return StagedAttachment(
        attachment_id=record.attachment_id,
        case_id=record.case_id,
        original_filename=record.original_filename,
        stored_filename=record.stored_filename,
        staged_rel_path=record.staged_rel_path,
        sha256=record.sha256,
        size=record.size,
        status=record.status,
        claim_tool_call_id=record.claim_tool_call_id,
        claimed_source_type=record.claimed_source_type,
        evidence_id=record.evidence_id,
        import_audit_id=record.import_audit_id,
        error_code=record.error_code,
        error_detail=record.error_detail,
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
        audit_id=audit_id,
    )


def _cleanup_uncommitted_stage(staged_path: Path) -> None:
    staged_io_path = io_path(staged_path)
    staged_io_path.unlink(missing_ok=True)
    current = staged_io_path.parent
    for _ in range(3):
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent


def _bounded_display_filename(filename: str | None) -> str:
    if filename is None or not filename.strip():
        raise ValueError("uploaded filename must not be empty.")
    windows_name = PureWindowsPath(filename.strip()).name
    posix_name = PurePosixPath(windows_name).name
    basename = Path(posix_name).name.strip()
    if not basename:
        raise ValueError("uploaded filename must not be empty.")
    return basename[:MAX_DISPLAY_FILENAME_CHARS]


__all__ = [
    "ATTACHMENT_STAGE_ACTION",
    "ATTACHMENT_STATUSES",
    "MAX_DISPLAY_FILENAME_CHARS",
    "MAX_LIST_ATTACHMENTS",
    "StagedAttachment",
    "StagedAttachmentAuditMirrorFailed",
    "StagedAttachmentError",
    "list_staged_attachments",
    "stage_attachment",
    "staged_attachment_to_dict",
]
