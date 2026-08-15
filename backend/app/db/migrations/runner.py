from dataclasses import dataclass
from datetime import datetime, timezone
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlmodel import SQLModel

import app.db.models  # noqa: F401
from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.db.migrations.registry import CURRENT_SCHEMA_VERSION, MIGRATIONS, Migration
from app.db.session import create_sqlite_engine
from app.services.cases import safe_case_dir


MIGRATION_LOCK_TIMEOUT_SECONDS = 1.0
MIGRATION_AUDIT_ACTION = "case.schema_migrated"


@dataclass(frozen=True)
class MigrationResult:
    case_id: str
    source_version: int
    target_version: int
    applied_versions: list[int]
    backup_rel_path: str | None
    backup_sha256: str | None
    audit_id: str | None


class CaseMigrationError(RuntimeError):
    code = "case_db_migration_failed"

    def __init__(self, message: str, *, backup_path: Path | None = None):
        super().__init__(message)
        self.backup_path = backup_path


class CaseDatabaseBusy(CaseMigrationError):
    code = "case_db_busy"


class CaseMigrationFailed(CaseMigrationError):
    code = "case_db_migration_failed"


class MigrationChecksumMismatch(CaseMigrationError):
    code = "case_db_checksum_mismatch"


def get_case_schema_version(db_path: str | Path) -> int:
    path = Path(db_path)
    if not io_path(path).is_file() or io_path(path).stat().st_size == 0:
        return 0
    with closing(sqlite3.connect(str(io_path(path)), check_same_thread=False)) as connection:
        connection.execute("PRAGMA query_only = ON")
        if not _table_exists(connection, "schema_migrations"):
            return 0
        row = connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    return int(row[0] or 0)


def initialize_current_schema(db_path: str | Path) -> None:
    path = Path(db_path)
    io_path(path).parent.mkdir(parents=True, exist_ok=True)
    if _has_user_tables(path):
        version = get_case_schema_version(path)
        if version == CURRENT_SCHEMA_VERSION:
            return
        raise CaseMigrationFailed("Existing case database requires the case migration runner.")

    engine = create_sqlite_engine(path)
    try:
        with engine.begin() as connection:
            SQLModel.metadata.create_all(connection)
            for migration in MIGRATIONS:
                connection.execute(
                    text(
                        "INSERT INTO schema_migrations (version, name, checksum, applied_at) "
                        "VALUES (:version, :name, :checksum, :applied_at)"
                    ),
                    {
                        "version": migration.version,
                        "name": migration.name,
                        "checksum": migration.checksum,
                        "applied_at": _utc_now(),
                    },
                )
    finally:
        engine.dispose()


def ensure_case_schema(runtime: RuntimePaths, case_id: str) -> MigrationResult:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = (case_dir / "case.db").resolve()
    if not io_path(case_dir).is_dir() or not io_path(db_path).is_file():
        raise CaseMigrationFailed("Case database does not exist.")
    try:
        db_path.relative_to(case_dir.resolve())
    except ValueError as exc:
        raise CaseMigrationFailed("Case database path is outside the case workspace.") from exc

    connection: sqlite3.Connection | None = None
    source_version = 0
    pending: list[Migration] = []
    backup_path: Path | None = None
    backup_rel_path: str | None = None
    backup_sha256: str | None = None
    audit_id: str | None = None
    applied_versions: list[int] = []
    try:
        connection = sqlite3.connect(
            str(io_path(db_path)),
            timeout=MIGRATION_LOCK_TIMEOUT_SECONDS,
            isolation_level=None,
        )
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if _is_sqlite_busy(exc):
                raise CaseDatabaseBusy("Case database is busy; migration was not started.") from exc
            raise CaseMigrationFailed("Case database transaction could not be started.") from exc

        source_version = _validate_ledger(connection)
        pending = [migration for migration in MIGRATIONS if migration.version > source_version]
        if not pending:
            try:
                _repair_audit_mirror(case_dir, db_path)
            except Exception:
                _write_diagnostic_best_effort(
                    case_dir,
                    error_code="migration_audit_mirror_pending",
                    source_version=source_version,
                    migration_name=MIGRATIONS[source_version - 1].name if source_version else None,
                    backup_rel_path=None,
                    backup_sha256=None,
                )
            connection.commit()
            return MigrationResult(
                case_id=case_id,
                source_version=source_version,
                target_version=CURRENT_SCHEMA_VERSION,
                applied_versions=[],
                backup_rel_path=None,
                backup_sha256=None,
                audit_id=None,
            )

        backup_path, backup_sha256 = _create_consistent_backup(db_path, case_dir, source_version)
        backup_rel_path = runtime.rel_to_home(backup_path).as_posix()
        for migration in pending:
            apply_migration(connection, migration)
            connection.execute(
                "INSERT INTO schema_migrations (version, name, checksum, applied_at) VALUES (?, ?, ?, ?)",
                (migration.version, migration.name, migration.checksum, _utc_now()),
            )
            applied_versions.append(migration.version)

        audit_id = f"AUD-{uuid4().hex}"
        details = _migration_details(
            case_id=case_id,
            source_version=source_version,
            applied_versions=applied_versions,
            backup_path=backup_path,
            backup_rel_path=backup_rel_path,
            backup_sha256=backup_sha256,
        )
        connection.execute(
            "INSERT INTO audit_events (audit_id, case_id, action_type, target, details_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (audit_id, case_id, MIGRATION_AUDIT_ACTION, case_id, _canonical_json(details), _utc_now()),
        )
        connection.commit()
    except CaseDatabaseBusy:
        if connection is not None and connection.in_transaction:
            connection.rollback()
        raise
    except MigrationChecksumMismatch as exc:
        if connection is not None and connection.in_transaction:
            connection.rollback()
        _write_diagnostic_best_effort(
            case_dir,
            error_code=exc.code,
            source_version=source_version,
            migration_name=None,
            backup_rel_path=backup_rel_path,
            backup_sha256=backup_sha256,
        )
        raise
    except CaseMigrationFailed as exc:
        if connection is not None and connection.in_transaction:
            connection.rollback()
        _write_diagnostic_best_effort(
            case_dir,
            error_code=exc.code,
            source_version=source_version,
            migration_name=pending[0].name if pending else None,
            backup_rel_path=backup_rel_path,
            backup_sha256=backup_sha256,
        )
        raise
    except Exception as exc:
        if connection is not None and connection.in_transaction:
            connection.rollback()
        error = CaseMigrationFailed("Case schema migration failed.", backup_path=backup_path)
        _write_diagnostic_best_effort(
            case_dir,
            error_code=error.code,
            source_version=source_version,
            migration_name=pending[0].name if pending else None,
            backup_rel_path=backup_rel_path,
            backup_sha256=backup_sha256,
        )
        raise error from exc
    finally:
        if connection is not None:
            connection.close()

    try:
        _repair_audit_mirror_with_guard(case_dir, db_path)
    except Exception:
        _write_diagnostic_best_effort(
            case_dir,
            error_code="migration_audit_mirror_pending",
            source_version=source_version,
            migration_name=pending[-1].name,
            backup_rel_path=backup_rel_path,
            backup_sha256=backup_sha256,
            audit_id=audit_id,
        )

    _write_diagnostic_best_effort(
        case_dir,
        error_code="",
        source_version=source_version,
        migration_name=pending[-1].name,
        backup_rel_path=backup_rel_path,
        backup_sha256=backup_sha256,
        audit_id=audit_id,
        status="success",
    )
    return MigrationResult(
        case_id=case_id,
        source_version=source_version,
        target_version=CURRENT_SCHEMA_VERSION,
        applied_versions=applied_versions,
        backup_rel_path=backup_rel_path,
        backup_sha256=backup_sha256,
        audit_id=audit_id,
    )


def apply_migration(connection: sqlite3.Connection, migration: Migration) -> None:
    for statement in migration.statements:
        connection.execute(statement)


def _validate_ledger(connection: sqlite3.Connection) -> int:
    if not _table_exists(connection, "schema_migrations"):
        return 0
    rows = connection.execute(
        "SELECT version, name, checksum FROM schema_migrations ORDER BY version"
    ).fetchall()
    expected_by_version = {migration.version: migration for migration in MIGRATIONS}
    previous = 0
    for version, name, checksum in rows:
        migration = expected_by_version.get(int(version))
        if migration is None or int(version) != previous + 1:
            raise MigrationChecksumMismatch("Case database contains an unsupported migration ledger.")
        if name != migration.name or checksum != migration.checksum:
            raise MigrationChecksumMismatch("Case database migration checksum does not match this build.")
        previous = int(version)
    if previous > CURRENT_SCHEMA_VERSION:
        raise MigrationChecksumMismatch("Case database schema is newer than this build.")
    return previous


def _create_consistent_backup(db_path: Path, case_dir: Path, source_version: int) -> tuple[Path, str]:
    backup_dir = case_dir / "backups" / "schema"
    io_path(backup_dir).mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    final_path = backup_dir / f"v{source_version}-to-v{CURRENT_SCHEMA_VERSION}-{token}.db"
    temp_path = backup_dir / f".{final_path.name}.tmp"
    try:
        with closing(sqlite3.connect(str(io_path(db_path)), check_same_thread=False)) as source:
            source.execute("PRAGMA query_only = ON")
            with closing(sqlite3.connect(str(io_path(temp_path)), check_same_thread=False)) as destination:
                source.backup(destination)
                destination.commit()
        with closing(sqlite3.connect(str(io_path(temp_path)), check_same_thread=False)) as check:
            check.execute("PRAGMA query_only = ON")
            if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("Backup integrity check failed.")
        with io_path(temp_path).open("r+b") as backup_file:
            backup_file.flush()
            os.fsync(backup_file.fileno())
        digest = _sha256_file(temp_path)
        if io_path(final_path).exists():
            raise FileExistsError("Migration backup target already exists.")
        os.rename(io_path(temp_path), io_path(final_path))
        return final_path, digest
    except Exception:
        io_path(temp_path).unlink(missing_ok=True)
        raise


def _repair_audit_mirror(case_dir: Path, db_path: Path) -> None:
    existing_ids = _audit_ids_in_log(case_dir / "audit.log")
    with closing(sqlite3.connect(str(io_path(db_path)), check_same_thread=False)) as connection:
        connection.execute("PRAGMA query_only = ON")
        rows = connection.execute(
            "SELECT audit_id, case_id, action_type, target, details_json, created_at "
            "FROM audit_events WHERE action_type = ? ORDER BY created_at, audit_id",
            (MIGRATION_AUDIT_ACTION,),
        ).fetchall()
    for audit_id, case_id, action_type, target, details_json, created_at in rows:
        if audit_id in existing_ids:
            continue
        event = {
            "audit_id": audit_id,
            "time": created_at,
            "action_type": action_type,
            "target": target,
            "details": json.loads(details_json),
        }
        _append_audit_mirror(case_dir / "audit.log", event)
        existing_ids.add(audit_id)


def _repair_audit_mirror_with_guard(case_dir: Path, db_path: Path) -> None:
    with closing(
        sqlite3.connect(
            str(io_path(db_path)),
            timeout=MIGRATION_LOCK_TIMEOUT_SECONDS,
            isolation_level=None,
        )
    ) as guard:
        try:
            guard.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if _is_sqlite_busy(exc):
                raise CaseDatabaseBusy("Case database is busy; audit mirror repair is pending.") from exc
            raise CaseMigrationFailed("Case database transaction could not be started for audit repair.") from exc
        try:
            _repair_audit_mirror(case_dir, db_path)
            guard.commit()
        except Exception:
            if guard.in_transaction:
                guard.rollback()
            raise


def _append_audit_mirror(audit_path: Path, event: dict[str, Any]) -> None:
    with io_path(audit_path).open("a", encoding="utf-8", newline="\n") as audit_file:
        audit_file.write(_canonical_json(event))
        audit_file.write("\n")


def _audit_ids_in_log(audit_path: Path) -> set[str]:
    if not io_path(audit_path).is_file():
        return set()
    audit_ids: set[str] = set()
    with io_path(audit_path).open("r", encoding="utf-8") as audit_file:
        for line in audit_file:
            try:
                audit_id = json.loads(line).get("audit_id")
            except (json.JSONDecodeError, AttributeError):
                continue
            if isinstance(audit_id, str):
                audit_ids.add(audit_id)
    return audit_ids


def _migration_details(
    *,
    case_id: str,
    source_version: int,
    applied_versions: list[int],
    backup_path: Path,
    backup_rel_path: str,
    backup_sha256: str,
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "source_version": source_version,
        "target_version": CURRENT_SCHEMA_VERSION,
        "applied_versions": applied_versions,
        "backup_abs_path": str(backup_path),
        "backup_rel_path": backup_rel_path,
        "backup_sha256": backup_sha256,
    }


def _write_diagnostic(
    case_dir: Path,
    *,
    error_code: str,
    source_version: int,
    migration_name: str | None,
    backup_rel_path: str | None,
    backup_sha256: str | None,
    audit_id: str | None = None,
    status: str = "failed",
) -> Path:
    directory = case_dir / "logs" / "migrations"
    io_path(directory).mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc)
    path = directory / f"{timestamp.strftime('%Y%m%dT%H%M%S%fZ')}-{uuid4().hex}.json"
    payload = {
        "status": status,
        "error_code": error_code,
        "source_version": source_version,
        "target_version": CURRENT_SCHEMA_VERSION,
        "migration_name": migration_name,
        "backup_rel_path": backup_rel_path,
        "backup_sha256": backup_sha256,
        "audit_id": audit_id,
        "timestamp": timestamp.isoformat(),
    }
    io_path(path).write_text(_canonical_json(payload) + "\n", encoding="utf-8")
    return path


def _write_diagnostic_best_effort(*args: Any, **kwargs: Any) -> Path | None:
    """Write operational diagnostics without changing the authoritative migration outcome."""
    try:
        return _write_diagnostic(*args, **kwargs)
    except Exception:
        # The primary typed migration result remains authoritative. Do not surface,
        # log, or persist the secondary exception because it may contain secrets.
        return None


def _table_exists(connection: sqlite3.Connection, table_name: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1",
        (table_name,),
    ).fetchone() is not None


def _is_sqlite_busy(error: sqlite3.OperationalError) -> bool:
    error_code = getattr(error, "sqlite_errorcode", None)
    if isinstance(error_code, int):
        primary_code = error_code & 0xFF
        if primary_code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return True
    message = str(error).strip().lower()
    return "database is locked" in message or "database is busy" in message


def _has_user_tables(db_path: Path) -> bool:
    if not io_path(db_path).is_file() or io_path(db_path).stat().st_size == 0:
        return False
    with closing(sqlite3.connect(str(io_path(db_path)), check_same_thread=False)) as connection:
        connection.execute("PRAGMA query_only = ON")
        return connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' LIMIT 1"
        ).fetchone() is not None


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with io_path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
