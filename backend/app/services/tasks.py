import sqlite3
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

from app.db.models import EvidenceRecord, TaskRecord, utc_now
from app.db.session import create_session
from app.services.audit import append_audit_event


BLOCKING_STATUSES = {"waiting_customer", "waiting_authorization", "blocked"}
KNOWN_TASK_STATUSES = {
    "ready",
    "in_progress",
    "waiting_customer",
    "waiting_authorization",
    "blocked",
    "completed",
    "excluded",
    "failed",
}
ALLOWED_TASK_SOURCES = {"manual", "ai_recommendation", "graph_node", "nat_trace"}
METADATA_FIELDS = {
    "title",
    "priority",
    "blocker_reason",
    "related_evidence_id",
    "source_ref",
}


class TaskNotFoundError(FileNotFoundError):
    """Raised when a Task cannot be found in the requested case."""


class TaskValidationError(ValueError):
    """Raised when Task input violates service-level business rules."""


class InvalidTaskTransitionError(ValueError):
    """Raised when a Task status transition is not allowed."""

    def __init__(self, from_status: str, to_status: str, allowed_to_status: list[str]):
        super().__init__(f"Invalid task transition: {from_status} -> {to_status}")
        self.from_status = from_status
        self.to_status = to_status
        self.allowed_to_status = allowed_to_status


TRANSITIONS: dict[str, set[str]] = {
    "ready": {"in_progress", "blocked", "waiting_customer", "waiting_authorization", "excluded"},
    "in_progress": {"completed", "failed", "blocked", "waiting_customer", "waiting_authorization"},
    "waiting_customer": {"ready", "in_progress", "excluded"},
    "waiting_authorization": {"ready", "in_progress", "excluded"},
    "blocked": {"ready", "in_progress", "excluded"},
    "failed": {"ready", "in_progress"},
    "completed": set(),
    "excluded": set(),
    "other": {"ready", "in_progress"},
}


def ensure_task_schema_compatibility(db_path: str | Path) -> None:
    path = Path(db_path)
    if not path.is_file():
        return

    with sqlite3.connect(path) as connection:
        table_exists = connection.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type = 'table' AND name = 'tasks'
            """
        ).fetchone()
        if table_exists is None:
            return

        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "source" not in columns:
            connection.execute(
                "ALTER TABLE tasks ADD COLUMN source TEXT NOT NULL DEFAULT 'manual'"
            )
        if "source_ref" not in columns:
            connection.execute(
                "ALTER TABLE tasks ADD COLUMN source_ref TEXT NOT NULL DEFAULT ''"
            )


def create_task(
    case_dir: str | Path,
    case_id: str,
    title: str,
    status: str = "ready",
    priority: int = 50,
    blocker_reason: str = "",
    related_evidence_id: str | None = None,
    source: str = "manual",
    source_ref: str = "",
) -> dict[str, Any]:
    case_dir_path, db_path = _require_case_db(case_dir)
    ensure_task_schema_compatibility(db_path)

    normalized_title = _validate_title(title)
    normalized_priority = _validate_priority(priority)
    normalized_status = _validate_status(status)
    normalized_source = _validate_source(source)
    normalized_source_ref = _validate_string(source_ref, "source_ref")
    normalized_related_evidence_id = _normalize_optional_string(
        related_evidence_id, "related_evidence_id"
    )

    if normalized_source == "ai_recommendation":
        if normalized_status != "ready":
            raise TaskValidationError("AI recommendation tasks must start as ready.")
        if normalized_related_evidence_id:
            raise TaskValidationError(
                "AI recommendation tasks cannot set related_evidence_id at creation."
            )

    normalized_blocker_reason = _normalize_blocker_reason(
        normalized_status, blocker_reason
    )

    with create_session(db_path) as session:
        if normalized_related_evidence_id:
            _require_evidence(session, case_id, normalized_related_evidence_id)

        now = utc_now()
        record = TaskRecord(
            task_id=f"TASK-{uuid4().hex[:12].upper()}",
            case_id=case_id,
            title=normalized_title,
            status=normalized_status,
            priority=normalized_priority,
            blocker_reason=normalized_blocker_reason,
            related_evidence_id=normalized_related_evidence_id,
            source=normalized_source,
            source_ref=normalized_source_ref,
            created_at=now,
            updated_at=now,
        )
        session.add(record)
        session.commit()
        session.refresh(record)
        result = task_record_to_dict(record)

    append_audit_event(case_dir_path, "task.created", result)
    return result


def update_task_metadata(
    case_dir: str | Path,
    case_id: str,
    task_id: str,
    updates: Mapping[str, Any],
) -> dict[str, Any]:
    case_dir_path, db_path = _require_case_db(case_dir)
    ensure_task_schema_compatibility(db_path)

    if not isinstance(updates, Mapping) or not updates:
        raise TaskValidationError("Metadata updates must include at least one field.")
    if "status" in updates:
        raise TaskValidationError("Task status updates must use the transition service.")

    unsupported_fields = set(updates) - METADATA_FIELDS
    if unsupported_fields:
        fields = ", ".join(sorted(unsupported_fields))
        raise TaskValidationError(f"Unsupported task metadata field(s): {fields}")

    with create_session(db_path) as session:
        record = session.get(TaskRecord, task_id)
        if record is None or record.case_id != case_id:
            raise TaskNotFoundError(f"Task not found: {task_id}")

        changes: dict[str, dict[str, Any]] = {}

        if "title" in updates:
            _apply_change(record, changes, "title", _validate_title(updates["title"]))

        if "priority" in updates:
            _apply_change(
                record, changes, "priority", _validate_priority(updates["priority"])
            )

        if "related_evidence_id" in updates:
            related_evidence_id = _normalize_optional_string(
                updates["related_evidence_id"], "related_evidence_id"
            )
            if related_evidence_id:
                _require_evidence(session, case_id, related_evidence_id)
            _apply_change(record, changes, "related_evidence_id", related_evidence_id)

        if "source_ref" in updates:
            _apply_change(
                record,
                changes,
                "source_ref",
                _validate_string(updates["source_ref"], "source_ref"),
            )

        if "blocker_reason" in updates:
            if record.status not in BLOCKING_STATUSES:
                raise TaskValidationError(
                    "blocker_reason can only be edited for blocked or waiting tasks."
                )
            blocker_reason = _validate_nonempty_string(
                updates["blocker_reason"], "blocker_reason"
            )
            _apply_change(record, changes, "blocker_reason", blocker_reason)

        if changes:
            record.updated_at = utc_now()
            session.add(record)
            session.commit()
            session.refresh(record)

        result = task_record_to_dict(record)

    if changes:
        append_audit_event(
            case_dir_path,
            "task.updated",
            {
                "case_id": case_id,
                "task_id": task_id,
                "changes": changes,
            },
        )
    return result


def allowed_to_status(from_status: str) -> list[str]:
    return sorted(TRANSITIONS.get(from_status, TRANSITIONS["other"]))


def transition_task(
    case_dir: str | Path,
    case_id: str,
    task_id: str,
    to_status: str,
    blocker_reason: str = "",
    note: str = "",
    new_evidence_id: str | None = None,
) -> dict[str, Any]:
    case_dir_path, db_path = _require_case_db(case_dir)
    ensure_task_schema_compatibility(db_path)
    normalized_to_status = _validate_status(to_status)
    normalized_new_evidence_id = _normalize_optional_string(
        new_evidence_id, "new_evidence_id"
    )

    with create_session(db_path) as session:
        record = session.get(TaskRecord, task_id)
        if record is None or record.case_id != case_id:
            raise TaskNotFoundError(f"Task not found: {task_id}")

        from_status = record.status if record.status in TRANSITIONS else "other"
        allowed = allowed_to_status(from_status)
        if normalized_to_status == record.status or normalized_to_status not in allowed:
            raise InvalidTaskTransitionError(record.status, normalized_to_status, allowed)

        if normalized_new_evidence_id:
            _require_evidence(session, case_id, normalized_new_evidence_id)

        previous_blocker_reason = record.blocker_reason
        if normalized_to_status in BLOCKING_STATUSES:
            incoming_reason = _validate_string(blocker_reason, "blocker_reason").strip()
            if incoming_reason:
                record.blocker_reason = incoming_reason
            elif not record.blocker_reason.strip():
                raise TaskValidationError("blocker_reason must be nonempty.")
        elif record.status in BLOCKING_STATUSES:
            record.blocker_reason = ""

        if normalized_new_evidence_id and not record.related_evidence_id:
            record.related_evidence_id = normalized_new_evidence_id

        record.status = normalized_to_status
        record.updated_at = utc_now()
        session.add(record)
        session.commit()
        session.refresh(record)
        result = task_record_to_dict(record)

    details = {
        "case_id": case_id,
        "task_id": task_id,
        "from_status": from_status,
        "to_status": normalized_to_status,
        "previous_blocker_reason": previous_blocker_reason,
        "blocker_reason": result["blocker_reason"],
        "note": note.strip(),
        "new_evidence_id": normalized_new_evidence_id,
        "source": result["source"],
    }
    append_audit_event(case_dir_path, "task.transitioned", details)
    return {
        "task": result,
        "from_status": from_status,
        "to_status": normalized_to_status,
        "allowed_next_status": allowed_to_status(
            result["status"] if result["status"] in TRANSITIONS else "other"
        ),
        "audit": {"action_type": "task.transitioned"},
    }


def task_record_to_dict(record: TaskRecord) -> dict[str, Any]:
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
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


def _require_case_db(case_dir: str | Path) -> tuple[Path, Path]:
    case_dir_path = Path(case_dir)
    db_path = case_dir_path / "case.db"
    if not case_dir_path.is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir_path}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database does not exist: {db_path}")
    return case_dir_path, db_path


def _require_evidence(session, case_id: str, evidence_id: str) -> EvidenceRecord:
    record = session.get(EvidenceRecord, evidence_id)
    if record is None or record.case_id != case_id:
        raise TaskValidationError(f"Evidence not found in case: {evidence_id}")
    return record


def _validate_title(value: Any) -> str:
    return _validate_nonempty_string(value, "title")


def _validate_priority(value: Any) -> int:
    if value is None or isinstance(value, bool) or not isinstance(value, int):
        raise TaskValidationError("priority must be an integer from 0 to 100.")
    if value < 0 or value > 100:
        raise TaskValidationError("priority must be between 0 and 100.")
    return value


def _validate_status(value: Any) -> str:
    status = _validate_nonempty_string(value, "status")
    if status not in KNOWN_TASK_STATUSES:
        raise TaskValidationError(f"Unknown task status: {status}")
    return status


def _validate_source(value: Any) -> str:
    source = _validate_nonempty_string(value, "source")
    if source not in ALLOWED_TASK_SOURCES:
        raise TaskValidationError(f"Unsupported task source: {source}")
    return source


def _normalize_blocker_reason(status: str, value: Any) -> str:
    if status in BLOCKING_STATUSES:
        return _validate_nonempty_string(value, "blocker_reason")
    return ""


def _validate_nonempty_string(value: Any, field_name: str) -> str:
    normalized = _validate_string(value, field_name).strip()
    if not normalized:
        raise TaskValidationError(f"{field_name} must be nonempty.")
    return normalized


def _validate_string(value: Any, field_name: str) -> str:
    if value is None or not isinstance(value, str):
        raise TaskValidationError(f"{field_name} must be a string.")
    return value


def _normalize_optional_string(value: Any, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TaskValidationError(f"{field_name} must be a string.")
    normalized = value.strip()
    return normalized or None


def _apply_change(
    record: TaskRecord,
    changes: dict[str, dict[str, Any]],
    field_name: str,
    new_value: Any,
) -> None:
    old_value = getattr(record, field_name)
    if old_value != new_value:
        changes[field_name] = {"before": old_value, "after": new_value}
        setattr(record, field_name, new_value)
