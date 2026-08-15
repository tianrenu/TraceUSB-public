from __future__ import annotations

from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any
from urllib.parse import quote

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import PlannerMode, RunStatus
from app.services.cases import safe_case_managed_path, validate_case_id


RUNTIME_HEALTH_SCHEMA_VERSION = "traceusb.runtime_health.v1"
_ACTIVE_STATUSES = frozenset(
    {
        RunStatus.CREATED.value,
        RunStatus.PLANNING.value,
        RunStatus.RUNNING.value,
        RunStatus.WAITING_INPUT.value,
    }
)


def collect_runtime_health(
    runtime: RuntimePaths,
    *,
    observed_at: datetime | None = None,
) -> dict[str, Any]:
    """Read durable Runtime health across Case databases without migrations."""

    now = _utc(observed_at or datetime.now(timezone.utc))
    status_counts: Counter[str] = Counter()
    error_counts: Counter[str] = Counter()
    active_runs: list[dict[str, str]] = []
    case_count = 0
    runtime_run_count = 0
    owned_run_count = 0
    expired_owner_count = 0
    recent_runs: list[dict[str, str]] = []

    for case_id, db_path in _case_databases(runtime):
        case_count += 1
        for row in _read_runtime_rows(db_path):
            runtime_run_count += 1
            status = _bounded(row[2], fallback="unknown")
            error_code = _bounded(row[5], fallback="none") or "none"
            created_at = _bounded(row[6])
            updated_at = _bounded(row[7])
            owner_instance_id = _bounded(row[3])
            lease_expires_at = _bounded(row[4])
            status_counts[status] += 1
            error_counts[error_code] += 1
            recent_runs.append(
                {
                    "case_id": case_id,
                    "run_id": _bounded(row[0], fallback="unknown"),
                    "status": status,
                    "error_code": error_code,
                    "created_at": created_at,
                    "updated_at": updated_at,
                }
            )
            if owner_instance_id:
                owned_run_count += 1
                if _is_expired(lease_expires_at, now):
                    expired_owner_count += 1
            if status in _ACTIVE_STATUSES or owner_instance_id:
                active_runs.append(
                    {
                        "case_id": case_id,
                        "run_id": _bounded(row[0], fallback="unknown"),
                        "status": status,
                        "lease_expires_at": lease_expires_at,
                    }
                )

    active_runs.sort(key=lambda item: (item["case_id"], item["run_id"]))
    recent_runs.sort(
        key=lambda item: (item["updated_at"], item["case_id"], item["run_id"]),
        reverse=True,
    )
    switch_safe = not active_runs and owned_run_count == 0
    return {
        "schema_version": RUNTIME_HEALTH_SCHEMA_VERSION,
        "observed_at": now.isoformat(),
        "case_count": case_count,
        "runtime_run_count": runtime_run_count,
        "active_run_count": len(active_runs),
        "owned_run_count": owned_run_count,
        "expired_owner_count": expired_owner_count,
        "switch_safe": switch_safe,
        "active_runs": active_runs,
        "recent_runs": recent_runs[:20],
        "status_counts": [
            {"status": status, "count": count}
            for status, count in sorted(status_counts.items())
        ],
        "error_code_counts": [
            {"error_code": code, "count": count}
            for code, count in sorted(error_counts.items())
        ],
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }


def _case_databases(runtime: RuntimePaths) -> tuple[tuple[str, Path], ...]:
    if not runtime.cases_root.is_dir():
        return ()
    result: list[tuple[str, Path]] = []
    for candidate in sorted(runtime.cases_root.iterdir(), key=lambda item: item.name):
        try:
            validate_case_id(candidate.name)
            db_path = safe_case_managed_path(runtime, candidate.name, "case.db")
        except (FileNotFoundError, OSError, RuntimeError, ValueError):
            continue
        if db_path.is_file():
            result.append((candidate.name, db_path))
    return tuple(result)


def _read_runtime_rows(db_path: Path) -> list[tuple[Any, ...]]:
    uri = f"file:{quote(db_path.resolve(strict=True).as_posix(), safe='/:')}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.execute("PRAGMA query_only = ON")
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='investigation_runs'"
        ).fetchone()
        if table is None:
            return []
        return connection.execute(
            """SELECT run_id, case_id, status, owner_instance_id,
                      lease_expires_at, error_code, created_at, updated_at
                 FROM investigation_runs
                WHERE planner_mode = ?
                ORDER BY case_id, run_id""",
            (PlannerMode.CODEX_RUNTIME.value,),
        ).fetchall()


def _is_expired(value: str, now: datetime) -> bool:
    if not value:
        return False
    try:
        return _utc(datetime.fromisoformat(value)) <= now
    except ValueError:
        return False


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _bounded(value: Any, *, fallback: str = "") -> str:
    if type(value) is not str:
        return fallback
    return value[:512]


__all__ = ["RUNTIME_HEALTH_SCHEMA_VERSION", "collect_runtime_health"]
