import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from app.core.paths import RuntimePaths
from app.db.init_db import init_db
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.cases import safe_case_dir, validate_case_id


@dataclass(frozen=True)
class EvidenceArtifact:
    evidence_id: str
    case_id: str
    source_type: str
    original_filename: str
    source_abs_path: str
    source_rel_path: str | None
    stored_abs_path: str
    stored_rel_path: str
    sha256: str
    size: int
    imported_at: str


def sha256_file(path: str | Path) -> str:
    digest = sha256()
    with Path(path).open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def import_file_as_evidence(
    runtime: RuntimePaths,
    case_id: str,
    source_path: str | Path,
    source_type: str,
    sequence: int,
) -> EvidenceArtifact:
    source = Path(source_path)
    case_date = validate_case_id(case_id)
    if not source.exists():
        raise FileNotFoundError(f"Source file does not exist: {source}")
    if not source.is_file():
        raise IsADirectoryError(f"Source path is not a file: {source}")

    case_dir = safe_case_dir(runtime, case_id)
    evidence_id = f"EV-{case_date}-{sequence:04d}"
    raw_dir = case_dir / "evidence" / "raw"
    stored_path = raw_dir / f"{evidence_id}-{source.name}"
    if stored_path.exists():
        raise FileExistsError(f"Evidence file already exists: {stored_path}")

    raw_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, stored_path)
    source_abs_path = source.resolve()
    imported_at = datetime.now(timezone.utc).isoformat()

    artifact = EvidenceArtifact(
        evidence_id=evidence_id,
        case_id=case_id,
        source_type=source_type,
        original_filename=source.name,
        source_abs_path=str(source_abs_path),
        source_rel_path=_source_rel_to_home(runtime, source_abs_path),
        stored_abs_path=str(stored_path.resolve()),
        stored_rel_path=runtime.rel_to_home(stored_path).as_posix(),
        sha256=sha256_file(stored_path),
        size=stored_path.stat().st_size,
        imported_at=imported_at,
    )
    init_db(case_dir / "case.db")
    with create_session(case_dir / "case.db") as session:
        existing = session.get(EvidenceRecord, artifact.evidence_id)
        notes = json.dumps(
            {
                "source_abs_path": artifact.source_abs_path,
                "source_rel_path": artifact.source_rel_path,
                "imported_at": artifact.imported_at,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        if existing is None:
            session.add(
                EvidenceRecord(
                    evidence_id=artifact.evidence_id,
                    case_id=artifact.case_id,
                    source_type=artifact.source_type,
                    original_filename=artifact.original_filename,
                    stored_abs_path=artifact.stored_abs_path,
                    stored_rel_path=artifact.stored_rel_path,
                    sha256=artifact.sha256,
                    size=artifact.size,
                    parser_status="pending",
                    notes=notes,
                )
            )
        else:
            existing.case_id = artifact.case_id
            existing.source_type = artifact.source_type
            existing.original_filename = artifact.original_filename
            existing.stored_abs_path = artifact.stored_abs_path
            existing.stored_rel_path = artifact.stored_rel_path
            existing.sha256 = artifact.sha256
            existing.size = artifact.size
            existing.parser_status = existing.parser_status or "pending"
            existing.notes = notes
            session.add(existing)
        session.commit()
    append_audit_event(
        case_dir,
        "evidence.imported",
        {
            "evidence_id": artifact.evidence_id,
            "case_id": artifact.case_id,
            "source_type": artifact.source_type,
            "original_filename": artifact.original_filename,
            "source_abs_path": artifact.source_abs_path,
            "source_rel_path": artifact.source_rel_path,
            "stored_abs_path": artifact.stored_abs_path,
            "stored_rel_path": artifact.stored_rel_path,
            "sha256": artifact.sha256,
            "size": artifact.size,
            "imported_at": artifact.imported_at,
        },
    )
    return artifact


def _source_rel_to_home(runtime: RuntimePaths, source_abs_path: Path) -> str | None:
    try:
        return runtime.rel_to_home(source_abs_path).as_posix()
    except ValueError:
        return None
