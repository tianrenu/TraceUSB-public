import json
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, BinaryIO, Callable, ContextManager
from uuid import uuid4

from app.core.io_paths import io_path
from app.db.models import AuditEventRecord
from app.db.session import create_session


_AUDIT_LOG_LOCK = RLock()


class AuditMirrorError(RuntimeError):
    """Base failure for deterministic DB-to-file audit mirroring."""


class AuditMirrorRecordNotFound(AuditMirrorError):
    """The requested durable AuditEventRecord does not exist."""


class AuditMirrorConflict(AuditMirrorError):
    """The audit mirror cannot be safely reconciled with the DB record."""


def append_audit_event(case_dir: str | Path, action_type: str, details: dict[str, Any]) -> str | None:
    case_dir_path = Path(case_dir)
    if not io_path(case_dir_path).exists():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir_path}")
    audit_path = case_dir_path / "audit.log"
    event = {
        "time": datetime.now(timezone.utc).isoformat(),
        "action_type": action_type,
        "details": details,
    }

    _append_audit_log_line(
        audit_path,
        json.dumps(event, ensure_ascii=False),
        durable=False,
    )

    db_path = case_dir_path / "case.db"
    if not io_path(db_path).exists():
        return None

    audit_id = f"AUD-{uuid4().hex}"
    with create_session(db_path) as session:
        session.add(
            AuditEventRecord(
                audit_id=audit_id,
                case_id=details.get("case_id"),
                action_type=action_type,
                target=_audit_target(details),
                details_json=json.dumps(details, ensure_ascii=False, sort_keys=True, default=str),
            )
        )
        session.commit()
    return audit_id


def append_deterministic_audit_event(
    case_dir: str | Path,
    *,
    audit_id: str,
    action_type: str,
    target: str,
    details: dict[str, Any],
) -> str:
    """Create or exactly replay one deterministic Audit event.

    The DB row is the authority.  The JSONL mirror is reconciled afterwards by
    ``mirror_existing_audit_event``; a conflicting existing row or mirror raises
    instead of silently appending a second event.
    """

    case_dir_path = Path(case_dir)
    if not io_path(case_dir_path).is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir_path}")
    _validate_deterministic_identity("audit_id", audit_id)
    _validate_deterministic_identity("action_type", action_type)
    _validate_deterministic_identity("target", target)
    _validate_bounded_json_object(details)
    db_path = case_dir_path / "case.db"
    if not io_path(db_path).is_file():
        raise FileNotFoundError(f"Case database does not exist: {db_path}")
    details_json = json.dumps(
        details,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    with create_session(db_path) as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        existing = session.get(AuditEventRecord, audit_id)
        if existing is None:
            session.add(
                AuditEventRecord(
                    audit_id=audit_id,
                    case_id=details.get("case_id"),
                    action_type=action_type,
                    target=target,
                    details_json=details_json,
                )
            )
        else:
            if (
                existing.case_id != details.get("case_id")
                or existing.action_type != action_type
                or existing.target != target
                or existing.details_json != details_json
            ):
                session.rollback()
                raise AuditMirrorConflict(
                    "Deterministic Audit identity conflicts with durable state."
                )
        session.commit()
    # This call is exact-idempotent and rejects duplicate/conflicting JSONL.
    mirror_existing_audit_event(case_dir_path, audit_id)
    return audit_id


def _validate_deterministic_identity(name: str, value: str) -> None:
    if type(value) is not str or not value or len(value) > 256:
        raise ValueError(f"{name} must be a bounded non-empty string.")
    if any(ord(char) < 0x20 for char in value):
        raise ValueError(f"{name} contains a control character.")


def _validate_bounded_json_object(value: dict[str, Any]) -> None:
    if type(value) is not dict or len(value) > 64:
        raise ValueError("Deterministic Audit details must be a bounded JSON object.")

    def visit(item: Any, depth: int) -> None:
        if depth > 8:
            raise ValueError("Deterministic Audit details are nested too deeply.")
        if type(item) is dict:
            if len(item) > 64:
                raise ValueError("Deterministic Audit detail object is too large.")
            for key, nested in item.items():
                if type(key) is not str or not key or len(key) > 256:
                    raise ValueError("Deterministic Audit detail keys are invalid.")
                visit(nested, depth + 1)
        elif type(item) is list:
            if len(item) > 100:
                raise ValueError("Deterministic Audit detail list is too large.")
            for nested in item:
                visit(nested, depth + 1)
        elif item is None or type(item) in {str, int, float, bool}:
            if type(item) is str and len(item) > 4_000:
                raise ValueError("Deterministic Audit detail text is too long.")
        else:
            raise ValueError("Deterministic Audit details contain a non-JSON value.")

    visit(value, 0)
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("Deterministic Audit details are not canonical JSON.") from exc
    if len(encoded.encode("utf-8")) > 64 * 1024:
        raise ValueError("Deterministic Audit details exceed the size limit.")


def mirror_existing_audit_event(
    case_dir: str | Path,
    audit_id: str,
    *,
    audit_stream_factory: Callable[[], ContextManager[BinaryIO]] | None = None,
    audit_stream_appender: Callable[[BinaryIO, str], None] | None = None,
) -> str:
    """Mirror one existing DB AuditEventRecord without creating another DB audit.

    The SQLite write transaction is intentionally held across the audit.log scan
    and append. Every caller of this helper therefore shares the case database as
    a cross-thread and cross-process uniqueness guard for ``audit_id``.
    """

    case_dir_path = Path(case_dir)
    if not io_path(case_dir_path).is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir_path}")
    if not isinstance(audit_id, str) or not audit_id:
        raise ValueError("audit_id must be a non-empty string.")

    db_path = case_dir_path / "case.db"
    if not io_path(db_path).is_file():
        raise FileNotFoundError(f"Case database does not exist: {db_path}")

    audit_path = case_dir_path / "audit.log"
    with create_session(db_path) as session:
        try:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            record = session.get(AuditEventRecord, audit_id)
            if record is None:
                raise AuditMirrorRecordNotFound(
                    "The requested audit event does not exist in the case database."
                )

            event_line = _canonical_audit_mirror_line(record)
            with _AUDIT_LOG_LOCK:
                if audit_stream_factory is None:
                    if not _audit_mirror_contains_exact_event(
                        audit_path,
                        audit_id,
                        event_line,
                    ):
                        _append_audit_mirror_line(audit_path, event_line)
                else:
                    with audit_stream_factory() as audit_stream:
                        if not _audit_mirror_stream_contains_exact_event(
                            audit_stream,
                            audit_id,
                            event_line,
                        ):
                            if audit_stream_appender is None:
                                _append_audit_mirror_stream_line(
                                    audit_stream,
                                    event_line,
                                )
                            else:
                                audit_stream_appender(audit_stream, event_line)
            session.commit()
        except Exception:
            session.rollback()
            raise
    return audit_id


def _audit_target(details: dict[str, Any]) -> str:
    for key in ("command_id", "evidence_id", "case_id", "task_id"):
        value = details.get(key)
        if value:
            return str(value)
    return ""


def _canonical_audit_mirror_line(record: AuditEventRecord) -> str:
    try:
        details = json.loads(record.details_json)
        created_at = record.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        event = {
            "audit_id": record.audit_id,
            "time": created_at.astimezone(timezone.utc).isoformat(),
            "action_type": record.action_type,
            "target": record.target,
            "details": details,
        }
        return json.dumps(
            event,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (AttributeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AuditMirrorConflict(
            "The durable audit event cannot be represented as a canonical mirror entry."
        ) from exc


def _audit_mirror_contains_exact_event(
    audit_path: Path,
    audit_id: str,
    expected_line: str,
) -> bool:
    if not io_path(audit_path).exists():
        return False
    if not io_path(audit_path).is_file():
        raise AuditMirrorConflict("The audit mirror path is not a regular file.")

    exact_match_found = False
    try:
        with io_path(audit_path).open("r", encoding="utf-8") as audit_file:
            for line in audit_file:
                if not line.endswith("\n"):
                    raise AuditMirrorConflict(
                        "The audit mirror contains an incomplete JSONL entry."
                    )
                stripped = line.rstrip("\r\n")
                if not stripped:
                    raise AuditMirrorConflict(
                        "The audit mirror contains an invalid JSONL entry."
                    )
                parsed = json.loads(stripped, object_pairs_hook=_unique_json_object)
                if not isinstance(parsed, dict):
                    raise AuditMirrorConflict(
                        "The audit mirror contains an invalid JSONL entry."
                    )
                if parsed.get("audit_id") != audit_id:
                    continue
                canonical_existing = json.dumps(
                    parsed,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                )
                if canonical_existing != expected_line or exact_match_found:
                    raise AuditMirrorConflict(
                        "The audit mirror conflicts with the durable audit event."
                    )
                exact_match_found = True
    except AuditMirrorConflict:
        raise
    except (OSError, UnicodeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AuditMirrorConflict(
            "The audit mirror cannot be safely parsed for reconciliation."
        ) from exc
    return exact_match_found


def _append_audit_mirror_line(audit_path: Path, event_line: str) -> None:
    _append_audit_log_line(audit_path, event_line, durable=True)


def _audit_mirror_stream_contains_exact_event(
    audit_stream: BinaryIO,
    audit_id: str,
    expected_line: str,
) -> bool:
    exact_match_found = False
    try:
        audit_stream.seek(0)
        for raw_line in audit_stream:
            if not raw_line.endswith(b"\n"):
                raise AuditMirrorConflict(
                    "The audit mirror contains an incomplete JSONL entry."
                )
            stripped_bytes = raw_line.rstrip(b"\r\n")
            if not stripped_bytes:
                raise AuditMirrorConflict(
                    "The audit mirror contains an invalid JSONL entry."
                )
            stripped = stripped_bytes.decode("utf-8")
            parsed = json.loads(stripped, object_pairs_hook=_unique_json_object)
            if not isinstance(parsed, dict):
                raise AuditMirrorConflict(
                    "The audit mirror contains an invalid JSONL entry."
                )
            if parsed.get("audit_id") != audit_id:
                continue
            canonical_existing = json.dumps(
                parsed,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            if canonical_existing != expected_line or exact_match_found:
                raise AuditMirrorConflict(
                    "The audit mirror conflicts with the durable audit event."
                )
            exact_match_found = True
    except AuditMirrorConflict:
        raise
    except (OSError, UnicodeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AuditMirrorConflict(
            "The audit mirror cannot be safely parsed for reconciliation."
        ) from exc
    return exact_match_found


def _append_audit_mirror_stream_line(
    audit_stream: BinaryIO,
    event_line: str,
) -> None:
    try:
        audit_stream.seek(0, os.SEEK_END)
        audit_stream.write(f"{event_line}\n".encode("utf-8"))
        audit_stream.flush()
        os.fsync(audit_stream.fileno())
    except (OSError, UnicodeError) as exc:
        raise AuditMirrorConflict(
            "The audit mirror cannot be durably appended."
        ) from exc


def _append_audit_log_line(
    audit_path: Path,
    event_line: str,
    *,
    durable: bool,
) -> None:
    payload = f"{event_line}\n"
    with _AUDIT_LOG_LOCK:
        with io_path(audit_path).open("a", encoding="utf-8", newline="\n") as audit_file:
            audit_file.write(payload)
            if durable:
                audit_file.flush()
                os.fsync(audit_file.fileno())


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise AuditMirrorConflict(
                "The audit mirror contains an invalid JSONL entry."
            )
        value[key] = item
    return value
