import json
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from app.core.io_paths import io_iterdir, io_path
from app.core.paths import RuntimePaths
from app.db.models import (
    AuditEventRecord,
    CaseRecord,
    CommandRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    TaskRecord,
)
from app.db.session import create_session, create_sqlite_read_only_engine
from app.services.cases import safe_case_dir, validate_case_id
from app.services.tasks import ensure_task_schema_compatibility


class CaseReadNotFound(FileNotFoundError):
    """Raised when a persisted case workspace or database cannot be read."""


@contextmanager
def case_read_only_session(
    runtime: RuntimePaths,
    case_id: str,
) -> Iterator[Session]:
    """Open one existing, complete Case database without creating or migrating it."""

    _, db_path = _require_case_db(runtime, case_id)
    try:
        engine = create_sqlite_read_only_engine(db_path)
    except (OSError, SQLAlchemyError) as exc:
        raise CaseReadNotFound("Case database is not readable.") from exc

    try:
        with Session(engine) as session:
            try:
                record = session.get(CaseRecord, case_id)
                if record is None:
                    raise CaseReadNotFound(f"Case record not found: {case_id}")
                yield session
            except SQLAlchemyError as exc:
                raise CaseReadNotFound(
                    "Case database is incomplete or unreadable."
                ) from exc
    finally:
        engine.dispose()


def list_cases(runtime: RuntimePaths) -> list[dict[str, Any]]:
    cases_root = runtime.cases_root
    if not io_path(cases_root).is_dir():
        return []

    cases: list[dict[str, Any]] = []
    for case_dir in sorted(path for path in io_iterdir(cases_root) if io_path(path).is_dir()):
        try:
            validate_case_id(case_dir.name)
        except ValueError:
            continue

        db_path = case_dir / "case.db"
        if not io_path(db_path).is_file():
            continue

        try:
            engine = create_sqlite_read_only_engine(db_path)
            try:
                with Session(engine) as session:
                    record = session.get(CaseRecord, case_dir.name)
            finally:
                engine.dispose()
        except (OSError, SQLAlchemyError):
            # Global Settings must remain usable when a failed or interrupted
            # read path left an incomplete Case database behind.  Listing is
            # read-only and never repairs, initializes, or deletes that Case.
            continue
        if record is not None:
            cases.append(_case_response(runtime, record))

    return cases


def read_case(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir, db_path = _require_case_db(runtime, case_id)
    with create_session(db_path) as session:
        record = session.get(CaseRecord, case_id)
        if record is None:
            raise CaseReadNotFound(f"Case record not found: {case_id}")
        return _case_response(runtime, record, case_dir)


def read_graph(runtime: RuntimePaths, case_id: str) -> dict[str, list[dict[str, Any]]]:
    _, db_path = _require_case_db(runtime, case_id)
    with create_session(db_path) as session:
        nodes = session.exec(
            select(GraphNodeRecord)
            .where(GraphNodeRecord.case_id == case_id)
            .order_by(GraphNodeRecord.node_id)
        ).all()
        edges = session.exec(
            select(GraphEdgeRecord)
            .where(GraphEdgeRecord.case_id == case_id)
            .order_by(GraphEdgeRecord.edge_id)
        ).all()

    return {
        "nodes": [_graph_node_response(node) for node in nodes],
        "edges": [_graph_edge_response(edge) for edge in edges],
    }


def list_evidence(runtime: RuntimePaths, case_id: str) -> list[dict[str, Any]]:
    _, db_path = _require_case_db(runtime, case_id)
    with create_session(db_path) as session:
        records = session.exec(
            select(EvidenceRecord)
            .where(EvidenceRecord.case_id == case_id)
            .order_by(EvidenceRecord.created_at, EvidenceRecord.evidence_id)
        ).all()
    return [_evidence_response(runtime, record) for record in records]


def list_tasks(runtime: RuntimePaths, case_id: str) -> list[dict[str, Any]]:
    _, db_path = _require_case_db(runtime, case_id)
    ensure_task_schema_compatibility(db_path)
    with create_session(db_path) as session:
        records = session.exec(
            select(TaskRecord)
            .where(TaskRecord.case_id == case_id)
            .order_by(TaskRecord.priority, TaskRecord.task_id)
        ).all()
    return [_task_response(record) for record in records]


def list_commands(runtime: RuntimePaths, case_id: str) -> list[dict[str, Any]]:
    _, db_path = _require_case_db(runtime, case_id)
    with create_session(db_path) as session:
        records = session.exec(
            select(CommandRecord)
            .where(CommandRecord.case_id == case_id)
            .order_by(CommandRecord.started_at, CommandRecord.command_id)
        ).all()
    return [_command_response(runtime, record) for record in records]


def list_audit_events(runtime: RuntimePaths, case_id: str) -> list[dict[str, Any]]:
    _, db_path = _require_case_db(runtime, case_id)
    with create_session(db_path) as session:
        records = session.exec(
            select(AuditEventRecord)
            .where(AuditEventRecord.case_id == case_id)
            .order_by(AuditEventRecord.created_at, AuditEventRecord.audit_id)
        ).all()
    return [_audit_response(record) for record in records]


def _require_case_db(runtime: RuntimePaths, case_id: str) -> tuple[Path, Path]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not io_path(case_dir).is_dir():
        raise CaseReadNotFound(f"Case directory not found: {case_id}")
    if not io_path(db_path).is_file():
        raise CaseReadNotFound(f"Case database not found: {case_id}")
    return case_dir, db_path


def _case_response(
    runtime: RuntimePaths, record: CaseRecord, case_dir: Path | None = None
) -> dict[str, Any]:
    resolved_case_dir = case_dir or safe_case_dir(runtime, record.case_id)
    return {
        "case_id": record.case_id,
        "name": record.name,
        "customer_name": record.customer_name,
        "status": record.status,
        "case_dir_abs": str(resolved_case_dir),
        "case_dir_rel": runtime.rel_to_home(resolved_case_dir).as_posix(),
        "created_at": _iso(record.created_at),
        "updated_at": _iso(record.updated_at),
    }


def _evidence_response(runtime: RuntimePaths, record: EvidenceRecord) -> dict[str, Any]:
    return {
        "evidence_id": record.evidence_id,
        "case_id": record.case_id,
        "source_type": record.source_type,
        "original_filename": record.original_filename,
        "stored_abs_path": _abs_from_rel(runtime, record.stored_rel_path, record.stored_abs_path),
        "stored_rel_path": record.stored_rel_path,
        "sha256": record.sha256,
        "size": record.size,
        "parser_status": record.parser_status,
        "related_task_id": record.related_task_id,
        "related_command_id": record.related_command_id,
        "created_at": _iso(record.created_at),
        "notes": _json_or_empty(record.notes),
    }


def _command_response(runtime: RuntimePaths, record: CommandRecord) -> dict[str, Any]:
    return {
        "command_id": record.command_id,
        "case_id": record.case_id,
        "task_id": record.task_id,
        "generated_by": record.generated_by,
        "prompt_context_id": record.prompt_context_id,
        "command_text": record.command_text,
        "shell_type": record.shell_type,
        "traceusb_home_abs": str(runtime.traceusb_home),
        "case_dir_abs": str(safe_case_dir(runtime, record.case_id)),
        "cwd_abs": _abs_from_rel(runtime, record.cwd_rel, record.cwd_abs)
        if record.cwd_rel
        else record.cwd_abs,
        "cwd_rel": record.cwd_rel,
        "stdout_abs_path": _abs_from_rel(runtime, record.stdout_rel_path, record.stdout_abs_path),
        "stderr_abs_path": _abs_from_rel(runtime, record.stderr_rel_path, record.stderr_abs_path),
        "stdout_rel_path": record.stdout_rel_path,
        "stderr_rel_path": record.stderr_rel_path,
        "evidence_abs_path": _abs_from_rel(
            runtime, record.evidence_rel_path, record.evidence_abs_path
        ),
        "evidence_rel_path": record.evidence_rel_path,
        "output_sha256": record.output_sha256,
        "exit_code": record.exit_code,
        "started_at": _iso(record.started_at),
        "finished_at": _iso(record.finished_at),
        "evidence_id": record.evidence_id,
    }


def _task_response(record: TaskRecord) -> dict[str, Any]:
    return {
        "task_id": record.task_id,
        "case_id": record.case_id,
        "title": record.title,
        "status": record.status,
        "priority": record.priority,
        "blocker_reason": record.blocker_reason,
        "related_evidence_id": record.related_evidence_id,
        "source": record.source,
        "source_ref": record.source_ref,
        "created_at": _iso(record.created_at),
        "updated_at": _iso(record.updated_at),
    }


def _graph_node_response(record: GraphNodeRecord) -> dict[str, Any]:
    return {
        "node_id": record.node_id,
        "case_id": record.case_id,
        "node_type": record.node_type,
        "label": record.label,
        "status": record.status,
        "properties": _json_or_empty(record.properties_json),
    }


def _graph_edge_response(record: GraphEdgeRecord) -> dict[str, Any]:
    return {
        "edge_id": record.edge_id,
        "case_id": record.case_id,
        "source_node_id": record.source_node_id,
        "target_node_id": record.target_node_id,
        "edge_type": record.edge_type,
        "evidence_id": record.evidence_id or "",
    }


def _audit_response(record: AuditEventRecord) -> dict[str, Any]:
    return {
        "audit_id": record.audit_id,
        "case_id": record.case_id,
        "action_type": record.action_type,
        "target": record.target,
        "details": _json_or_empty(record.details_json),
        "created_at": _iso(record.created_at),
    }


def _abs_from_rel(runtime: RuntimePaths, rel_path: str, stored_abs_path: str) -> str:
    if rel_path:
        try:
            return str(runtime.abs_from_rel(rel_path))
        except ValueError:
            return stored_abs_path
    return stored_abs_path


def _json_or_empty(value: str) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None
