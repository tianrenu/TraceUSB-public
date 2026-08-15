# Task / Blocker Advancement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement P0 Task creation, controlled status transition, metadata update, stale blocker suppression, and deterministic Progress Note artifact saving.

**Architecture:** Add focused Task and Report services behind FastAPI routers. Preserve current scenario/import internals, make human-facing Task status changes pass through one transition service, and keep AI Recommendations advisory unless a human explicitly creates a Task.

**Tech Stack:** Python 3.11, FastAPI, SQLModel, SQLite, pytest, React, Vite, TypeScript, Ant Design.

---

## Git / Checkpoint Note

Current workspace `D:\Projects\TraceUSB` is not a Git repository. Replace commit steps with checkpoints:

```powershell
git rev-parse --show-toplevel
# Expected in current workspace: fatal: not a git repository
```

At each checkpoint, record changed files and passing verification output in the worker response. Do not run destructive cleanup against `dist/`, `build/`, `cases/`, or `__pycache__`.

## File Structure

Create:

- `backend/app/services/tasks.py`: Task domain service, status matrix, schema compatibility, validation, audit writes.
- `backend/app/api/tasks.py`: Task create / transition / metadata FastAPI endpoints.
- `backend/app/services/reports.py`: Deterministic Progress Note artifact persistence.
- `backend/app/api/reports.py`: Per-case report artifact endpoint.
- `backend/tests/test_task_service.py`: Task service and blocker aggregation tests.
- `backend/tests/test_api_task_advancement.py`: Task API tests.
- `backend/tests/test_reports.py`: Progress Note artifact API/service tests.

Modify:

- `backend/app/db/models.py`: Add `TaskRecord.source` and `TaskRecord.source_ref`.
- `backend/app/services/case_read.py`: Run Task schema compatibility before Task reads and expose source fields.
- `backend/app/services/case_status.py`: Suppress stale audit blockers.
- `backend/app/services/audit.py`: Return the generated `audit_id` while preserving existing callers.
- `backend/app/main.py`: Register new routers.
- `frontend/src/api/client.ts`: Add Task mutation and report artifact types/functions.
- `frontend/src/pages/Dashboard.tsx`: Add human Task create/update/transition actions.
- `frontend/src/pages/AiRecommendations.tsx`: Add explicit `创建 Task` action for Recommended Tasks only.
- `frontend/src/pages/AiProgress.tsx`: Add deterministic Progress Note save action.
- `scripts/smoke_portable.py`: Add Task advancement and Progress Note artifact checks.
- `docs/design/05_TASK_SCHEDULER.md`, `docs/design/10_UI_WORKFLOW.md`, `docs/design/11_REPORT_GENERATOR.md`, `docs/design/18_P0_DATABASE_SCHEMA.md`, `docs/design/20_P0_FASTAPI_ENDPOINTS.md`: Sync implemented behavior.

Do not modify:

- `dist/TraceUSB-portable/**`
- `frontend/node_modules/**`
- generated `__pycache__/**`
- existing Evidence/log contents except tests that create temporary cases under `tmp_path`.

### Task 1: Task Schema Compatibility And Read Model

**Files:**
- Modify: `backend/app/db/models.py`
- Create: `backend/app/services/tasks.py`
- Modify: `backend/app/services/case_read.py`
- Test: `backend/tests/test_task_service.py`
- Test: `backend/tests/test_db_models.py`

- [ ] **Step 1: Write failing model and compatibility tests**

Append these tests to `backend/tests/test_db_models.py`:

```python
from app.db.models import TaskRecord


def test_task_model_keeps_source_and_source_ref_defaults():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        task = TaskRecord(
            task_id="TASK-UNIT-0001",
            case_id="CASE-20260626-task",
            title="人工确认路由器 NAT 日志",
        )
        session.add(task)
        session.commit()
        loaded = session.exec(select(TaskRecord)).one()
        assert loaded.source == "manual"
        assert loaded.source_ref == ""
```

Create `backend/tests/test_task_service.py` with this initial content:

```python
import sqlite3

from app.services.tasks import ensure_task_schema_compatibility


def test_task_schema_compatibility_adds_source_columns_to_existing_tasks_table(tmp_path):
    db_path = tmp_path / "case.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'ready',
                priority INTEGER NOT NULL DEFAULT 50,
                blocker_reason TEXT NOT NULL DEFAULT '',
                related_evidence_id TEXT,
                created_at TEXT,
                updated_at TEXT
            )
            """
        )
        connection.execute(
            """
            INSERT INTO tasks (
                task_id, case_id, title, status, priority, blocker_reason,
                related_evidence_id, created_at, updated_at
            ) VALUES (
                'TASK-OLD-0001', 'CASE-20260626-old', '旧库任务', 'ready',
                50, '', NULL, '2026-06-26T00:00:00+00:00',
                '2026-06-26T00:00:00+00:00'
            )
            """
        )

    ensure_task_schema_compatibility(db_path)
    ensure_task_schema_compatibility(db_path)

    with sqlite3.connect(db_path) as connection:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(tasks)")]
        row = connection.execute(
            "SELECT source, source_ref FROM tasks WHERE task_id = 'TASK-OLD-0001'"
        ).fetchone()

    assert "source" in columns
    assert "source_ref" in columns
    assert row == ("manual", "")
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_db_models.py::test_task_model_keeps_source_and_source_ref_defaults tests/test_task_service.py::test_task_schema_compatibility_adds_source_columns_to_existing_tasks_table -q
Pop-Location
```

Expected: FAIL because `TaskRecord.source` and `app.services.tasks` do not exist.

- [ ] **Step 3: Add model fields**

In `backend/app/db/models.py`, extend `TaskRecord`:

```python
class TaskRecord(SQLModel, table=True):
    __tablename__ = "tasks"

    task_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    title: str
    status: str = "ready"
    priority: int = 50
    blocker_reason: str = ""
    related_evidence_id: str | None = None
    source: str = "manual"
    source_ref: str = ""
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))
    updated_at: datetime = Field(default_factory=utc_now, sa_column=Column(UTCDateTime()))
```

- [ ] **Step 4: Create the initial Task service**

Create `backend/app/services/tasks.py`:

```python
from __future__ import annotations

import sqlite3
from pathlib import Path


def ensure_task_schema_compatibility(db_path: str | Path) -> None:
    path = Path(db_path)
    if not path.exists():
        return

    with sqlite3.connect(path) as connection:
        table_exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tasks'"
        ).fetchone()
        if table_exists is None:
            return

        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "source" not in columns:
            connection.execute(
                "ALTER TABLE tasks ADD COLUMN source TEXT NOT NULL DEFAULT 'manual'"
            )
        if "source_ref" not in columns:
            connection.execute(
                "ALTER TABLE tasks ADD COLUMN source_ref TEXT NOT NULL DEFAULT ''"
            )
        connection.commit()
```

- [ ] **Step 5: Expose source fields in read responses**

In `backend/app/services/case_read.py`, import the helper:

```python
from app.services.tasks import ensure_task_schema_compatibility
```

Update `list_tasks`:

```python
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
```

Update `_task_response`:

```python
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
```

- [ ] **Step 6: Run targeted tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_db_models.py::test_task_model_keeps_source_and_source_ref_defaults tests/test_task_service.py::test_task_schema_compatibility_adds_source_columns_to_existing_tasks_table -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 7: Checkpoint**

Report changed files:

```text
backend/app/db/models.py
backend/app/services/tasks.py
backend/app/services/case_read.py
backend/tests/test_db_models.py
backend/tests/test_task_service.py
```

### Task 2: Task Creation And Metadata Update Service

**Files:**
- Modify: `backend/app/services/tasks.py`
- Test: `backend/tests/test_task_service.py`

- [ ] **Step 1: Add failing service tests**

Append to `backend/tests/test_task_service.py`:

```python
from pathlib import Path

import pytest
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord, TaskRecord
from app.db.session import create_session
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace
from app.services.tasks import (
    TaskValidationError,
    create_task,
    update_task_metadata,
)


def _workspace(tmp_path: Path, case_id: str = "CASE-20260626-task") -> tuple[RuntimePaths, Path, str]:
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id=case_id,
        name="Task Advancement",
        customer_name="Synthetic Lab",
    )
    return runtime, workspace.case_dir_abs, workspace.case_id


def _add_evidence(case_dir: Path, case_id: str, evidence_id: str = "EV-20260626-0001") -> None:
    with create_session(case_dir / "case.db") as session:
        session.add(
            EvidenceRecord(
                evidence_id=evidence_id,
                case_id=case_id,
                source_type="customer_answer",
                original_filename="answer.md",
                stored_abs_path=str(case_dir / "evidence" / "raw" / "answer.md"),
                stored_rel_path=f"cases/{case_id}/evidence/raw/answer.md",
                sha256="a" * 64,
                size=12,
            )
        )
        session.commit()


def test_create_manual_task_generates_id_and_audit(tmp_path):
    runtime, case_dir, case_id = _workspace(tmp_path)
    _add_evidence(case_dir, case_id)

    task = create_task(
        case_dir=case_dir,
        case_id=case_id,
        title="确认路由器 NAT 日志导出方式",
        related_evidence_id="EV-20260626-0001",
    )

    assert task["task_id"].startswith("TASK-")
    assert task["source"] == "manual"
    assert task["source_ref"] == ""
    assert task["status"] == "ready"
    assert task["related_evidence_id"] == "EV-20260626-0001"
    audits = list_audit_events(runtime, case_id)
    assert audits[-1]["action_type"] == "task.created"
    assert audits[-1]["details"]["task_id"] == task["task_id"]


def test_create_ai_recommendation_task_rejects_related_evidence_id(tmp_path):
    _, case_dir, case_id = _workspace(tmp_path, "CASE-20260626-airec")
    _add_evidence(case_dir, case_id)

    with pytest.raises(TaskValidationError, match="AI recommendation"):
        create_task(
            case_dir=case_dir,
            case_id=case_id,
            title="执行 Windows Quick Triage",
            source="ai_recommendation",
            source_ref=f"cases/{case_id}/ai/recommendations/r.md",
            related_evidence_id="EV-20260626-0001",
        )


def test_metadata_update_preserves_omitted_fields_and_rejects_status(tmp_path):
    _, case_dir, case_id = _workspace(tmp_path, "CASE-20260626-meta")
    _add_evidence(case_dir, case_id)
    task = create_task(
        case_dir=case_dir,
        case_id=case_id,
        title="原始标题",
        priority=40,
        related_evidence_id="EV-20260626-0001",
    )

    updated = update_task_metadata(
        case_dir=case_dir,
        case_id=case_id,
        task_id=task["task_id"],
        updates={"title": "更新标题", "priority": 70},
    )

    assert updated["title"] == "更新标题"
    assert updated["priority"] == 70
    assert updated["status"] == "ready"
    assert updated["related_evidence_id"] == "EV-20260626-0001"
    with pytest.raises(TaskValidationError, match="status"):
        update_task_metadata(
            case_dir=case_dir,
            case_id=case_id,
            task_id=task["task_id"],
            updates={"status": "completed"},
        )


def test_metadata_update_can_edit_blocker_reason_only_for_blocked_task(tmp_path):
    _, case_dir, case_id = _workspace(tmp_path, "CASE-20260626-blockmeta")
    task = create_task(
        case_dir=case_dir,
        case_id=case_id,
        title="等待客户补充资料",
        status="waiting_customer",
        blocker_reason="缺少路由器登录方式",
    )

    updated = update_task_metadata(
        case_dir=case_dir,
        case_id=case_id,
        task_id=task["task_id"],
        updates={"blocker_reason": "缺少 NAT 日志导出方式"},
    )

    assert updated["blocker_reason"] == "缺少 NAT 日志导出方式"

    ready_task = create_task(case_dir=case_dir, case_id=case_id, title="ready task")
    with pytest.raises(TaskValidationError, match="blocker_reason"):
        update_task_metadata(
            case_dir=case_dir,
            case_id=case_id,
            task_id=ready_task["task_id"],
            updates={"blocker_reason": "不允许设置"},
        )
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_task_service.py -q
Pop-Location
```

Expected: FAIL because service functions and exceptions are not implemented.

- [ ] **Step 3: Implement creation and metadata service**

Replace `backend/app/services/tasks.py` with a complete service containing the compatibility helper plus:

```python
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any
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
METADATA_FIELDS = {"title", "priority", "blocker_reason", "related_evidence_id", "source_ref"}


class TaskNotFoundError(FileNotFoundError):
    pass


class TaskValidationError(ValueError):
    pass


class InvalidTaskTransitionError(ValueError):
    def __init__(self, from_status: str, to_status: str, allowed_to_status: list[str]):
        super().__init__(f"Invalid task transition: {from_status} -> {to_status}")
        self.from_status = from_status
        self.to_status = to_status
        self.allowed_to_status = allowed_to_status


def _require_task_case_db(case_dir: Path) -> Path:
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_dir.name}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_dir.name}")
    return db_path


def ensure_task_schema_compatibility(db_path: str | Path) -> None:
    path = Path(db_path)
    if not path.exists():
        return
    with sqlite3.connect(path) as connection:
        table_exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tasks'"
        ).fetchone()
        if table_exists is None:
            return
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "source" not in columns:
            connection.execute(
                "ALTER TABLE tasks ADD COLUMN source TEXT NOT NULL DEFAULT 'manual'"
            )
        if "source_ref" not in columns:
            connection.execute(
                "ALTER TABLE tasks ADD COLUMN source_ref TEXT NOT NULL DEFAULT ''"
            )
        connection.commit()


def create_task(
    *,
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
    case_dir_path = Path(case_dir)
    db_path = _require_task_case_db(case_dir_path)
    ensure_task_schema_compatibility(db_path)
    normalized_title = _require_title(title)
    _validate_priority(priority)
    _validate_status(status)
    _validate_source(source)
    normalized_blocker = blocker_reason.strip()
    if status in BLOCKING_STATUSES and not normalized_blocker:
        raise TaskValidationError("blocker_reason is required for blocking task status.")
    if status not in BLOCKING_STATUSES:
        normalized_blocker = ""
    if source == "ai_recommendation" and status != "ready":
        raise TaskValidationError("AI recommendation tasks must be created as ready.")
    if source == "ai_recommendation" and related_evidence_id:
        raise TaskValidationError("AI recommendation tasks must not set related_evidence_id at creation.")

    now = utc_now()
    task_id = _new_task_id()
    with create_session(db_path) as session:
        _require_evidence(session, case_id, related_evidence_id)
        while session.get(TaskRecord, task_id) is not None:
            task_id = _new_task_id()
        record = TaskRecord(
            task_id=task_id,
            case_id=case_id,
            title=normalized_title,
            status=status,
            priority=priority,
            blocker_reason=normalized_blocker,
            related_evidence_id=related_evidence_id,
            source=source,
            source_ref=source_ref.strip(),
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
    *,
    case_dir: str | Path,
    case_id: str,
    task_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    if not updates:
        raise TaskValidationError("metadata update requires at least one field.")
    unsupported = set(updates) - METADATA_FIELDS
    if unsupported:
        raise TaskValidationError(f"Unsupported metadata fields: {', '.join(sorted(unsupported))}")
    case_dir_path = Path(case_dir)
    db_path = _require_task_case_db(case_dir_path)
    ensure_task_schema_compatibility(db_path)
    with create_session(db_path) as session:
        record = session.get(TaskRecord, task_id)
        if record is None or record.case_id != case_id:
            raise TaskNotFoundError(f"Task not found: {task_id}")
        before = task_record_to_dict(record)

        if "title" in updates:
            record.title = _require_title(str(updates["title"]))
        if "priority" in updates:
            if updates["priority"] is None:
                raise TaskValidationError("priority cannot be null.")
            priority = int(updates["priority"])
            _validate_priority(priority)
            record.priority = priority
        if "related_evidence_id" in updates:
            related = updates["related_evidence_id"] or None
            _require_evidence(session, case_id, related)
            record.related_evidence_id = related
        if "source_ref" in updates:
            record.source_ref = str(updates["source_ref"] or "").strip()
        if "blocker_reason" in updates:
            if record.status not in BLOCKING_STATUSES:
                raise TaskValidationError("blocker_reason can only be edited for blocking tasks.")
            record.blocker_reason = str(updates["blocker_reason"] or "").strip()
            if not record.blocker_reason:
                raise TaskValidationError("blocker_reason cannot be empty for blocking tasks.")

        record.updated_at = utc_now()
        session.add(record)
        session.commit()
        session.refresh(record)
        result = task_record_to_dict(record)

    changed = {
        key: {"before": before.get(key), "after": result.get(key)}
        for key in METADATA_FIELDS
        if before.get(key) != result.get(key)
    }
    append_audit_event(
        case_dir_path,
        "task.updated",
        {"case_id": case_id, "task_id": task_id, "changed": changed},
    )
    return result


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


def _new_task_id() -> str:
    return f"TASK-{uuid4().hex[:12].upper()}"


def _require_title(title: str) -> str:
    normalized = title.strip()
    if not normalized:
        raise TaskValidationError("title is required.")
    return normalized


def _validate_priority(priority: int) -> None:
    if priority < 0 or priority > 100:
        raise TaskValidationError("priority must be between 0 and 100.")


def _validate_status(status: str) -> None:
    if status not in KNOWN_TASK_STATUSES:
        raise TaskValidationError(f"Unsupported task status: {status}")


def _validate_source(source: str) -> None:
    if source not in ALLOWED_TASK_SOURCES:
        raise TaskValidationError(f"Unsupported task source: {source}")


def _require_evidence(session, case_id: str, evidence_id: str | None) -> None:
    if not evidence_id:
        return
    record = session.get(EvidenceRecord, evidence_id)
    if record is None or record.case_id != case_id:
        raise TaskValidationError(f"Evidence not found in case: {evidence_id}")
```

- [ ] **Step 4: Run service tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_task_service.py -q
Pop-Location
```

Expected: PASS for Task 1 and Task 2 tests, except transition tests not yet added.

- [ ] **Step 5: Checkpoint**

Report changed files and the test command output.

### Task 3: Controlled Status Transition And Stale Blocker Suppression

**Files:**
- Modify: `backend/app/services/tasks.py`
- Modify: `backend/app/services/case_status.py`
- Test: `backend/tests/test_task_service.py`
- Test: `backend/tests/test_case_status.py`

- [ ] **Step 1: Add failing transition tests**

Append to `backend/tests/test_task_service.py`:

```python
from app.services.tasks import InvalidTaskTransitionError, transition_task


def test_transition_waiting_customer_to_ready_clears_blocker_and_audits(tmp_path):
    runtime, case_dir, case_id = _workspace(tmp_path, "CASE-20260626-transition")
    _add_evidence(case_dir, case_id)
    task = create_task(
        case_dir=case_dir,
        case_id=case_id,
        title="等待客户补充 NAT 日志",
        status="waiting_customer",
        blocker_reason="缺少 NAT 日志",
    )

    result = transition_task(
        case_dir=case_dir,
        case_id=case_id,
        task_id=task["task_id"],
        to_status="ready",
        note="客户已补充资料",
        new_evidence_id="EV-20260626-0001",
    )

    assert result["task"]["status"] == "ready"
    assert result["task"]["blocker_reason"] == ""
    assert result["task"]["related_evidence_id"] == "EV-20260626-0001"
    audits = list_audit_events(runtime, case_id)
    assert audits[-1]["action_type"] == "task.transitioned"
    assert audits[-1]["details"]["from_status"] == "waiting_customer"
    assert audits[-1]["details"]["to_status"] == "ready"


def test_transition_rejects_completed_to_ready_and_same_status(tmp_path):
    _, case_dir, case_id = _workspace(tmp_path, "CASE-20260626-invalid")
    task = create_task(
        case_dir=case_dir,
        case_id=case_id,
        title="已完成任务",
        status="completed",
    )

    with pytest.raises(InvalidTaskTransitionError) as invalid:
        transition_task(
            case_dir=case_dir,
            case_id=case_id,
            task_id=task["task_id"],
            to_status="ready",
        )
    assert invalid.value.allowed_to_status == []

    ready = create_task(case_dir=case_dir, case_id=case_id, title="ready task")
    with pytest.raises(InvalidTaskTransitionError):
        transition_task(
            case_dir=case_dir,
            case_id=case_id,
            task_id=ready["task_id"],
            to_status="ready",
        )


def test_transition_entering_blocker_requires_reason(tmp_path):
    _, case_dir, case_id = _workspace(tmp_path, "CASE-20260626-reason")
    task = create_task(case_dir=case_dir, case_id=case_id, title="需要客户资料")

    with pytest.raises(TaskValidationError, match="blocker_reason"):
        transition_task(
            case_dir=case_dir,
            case_id=case_id,
            task_id=task["task_id"],
            to_status="waiting_customer",
        )

    result = transition_task(
        case_dir=case_dir,
        case_id=case_id,
        task_id=task["task_id"],
        to_status="waiting_customer",
        blocker_reason="需要客户补充路由器登录方式",
    )
    assert result["task"]["status"] == "waiting_customer"
    assert result["task"]["blocker_reason"] == "需要客户补充路由器登录方式"


def test_transition_new_evidence_preserves_existing_related_evidence(tmp_path):
    _, case_dir, case_id = _workspace(tmp_path, "CASE-20260626-evidence")
    _add_evidence(case_dir, case_id, "EV-20260626-0001")
    _add_evidence(case_dir, case_id, "EV-20260626-0002")
    task = create_task(
        case_dir=case_dir,
        case_id=case_id,
        title="已有 Evidence 的阻塞任务",
        status="waiting_customer",
        blocker_reason="缺少补充日志",
        related_evidence_id="EV-20260626-0001",
    )

    result = transition_task(
        case_dir=case_dir,
        case_id=case_id,
        task_id=task["task_id"],
        to_status="ready",
        new_evidence_id="EV-20260626-0002",
    )

    assert result["task"]["related_evidence_id"] == "EV-20260626-0001"
```

- [ ] **Step 2: Add failing stale blocker tests**

Append to `backend/tests/test_case_status.py`:

```python
from app.services.audit import append_audit_event
from app.services.tasks import create_task, transition_task


def test_case_status_suppresses_stale_task_blocked_audit_after_resume(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260626-stale",
        name="Stale Blocker",
        customer_name="Synthetic Lab",
    )
    task = create_task(
        case_dir=workspace.case_dir_abs,
        case_id=workspace.case_id,
        title="等待客户补充 NAT 日志",
        status="waiting_customer",
        blocker_reason="缺少 NAT 日志",
    )
    append_audit_event(
        workspace.case_dir_abs,
        "nat_trace.blocked",
        {
            "case_id": workspace.case_id,
            "task_id": task["task_id"],
            "blockers": [{"message": "历史 blocker"}],
        },
    )
    append_audit_event(
        workspace.case_dir_abs,
        "nat_trace.blocked",
        {
            "case_id": workspace.case_id,
            "task_id": task["task_id"],
            "blockers": [{"message": "第二条历史 blocker"}],
        },
    )

    before = build_case_status(runtime, workspace.case_id)
    assert before["summary_counts"]["blockers"] == 1

    transition_task(
        case_dir=workspace.case_dir_abs,
        case_id=workspace.case_id,
        task_id=task["task_id"],
        to_status="ready",
    )

    after = build_case_status(runtime, workspace.case_id)
    assert after["summary_counts"]["blockers"] == 0
    audits = [item for item in list_audit_events(runtime, workspace.case_id) if item["action_type"].endswith(".blocked")]
    assert len(audits) == 2


def test_case_status_keeps_unknown_task_audit_blocker(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260626-unknownblock",
        name="Unknown Blocker",
        customer_name="Synthetic Lab",
    )
    append_audit_event(
        workspace.case_dir_abs,
        "nat_trace.blocked",
        {
            "case_id": workspace.case_id,
            "task_id": "",
            "blockers": [{"message": "无主 blocker"}],
        },
    )

    payload = build_case_status(runtime, workspace.case_id)
    assert payload["summary_counts"]["blockers"] == 1
    assert payload["blockers"][0]["type"] == "audit_blocker"
```

- [ ] **Step 3: Run tests and verify they fail**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_task_service.py tests/test_case_status.py::test_case_status_suppresses_stale_task_blocked_audit_after_resume tests/test_case_status.py::test_case_status_keeps_unknown_task_audit_blocker -q
Pop-Location
```

Expected: FAIL because `transition_task` and stale blocker suppression are not implemented.

- [ ] **Step 4: Implement transition service**

Add to `backend/app/services/tasks.py`:

```python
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


def allowed_to_status(from_status: str) -> list[str]:
    return sorted(TRANSITIONS.get(from_status, TRANSITIONS["other"]))


def transition_task(
    *,
    case_dir: str | Path,
    case_id: str,
    task_id: str,
    to_status: str,
    blocker_reason: str = "",
    note: str = "",
    new_evidence_id: str | None = None,
) -> dict[str, Any]:
    case_dir_path = Path(case_dir)
    db_path = _require_task_case_db(case_dir_path)
    ensure_task_schema_compatibility(db_path)
    _validate_status(to_status)
    with create_session(db_path) as session:
        record = session.get(TaskRecord, task_id)
        if record is None or record.case_id != case_id:
            raise TaskNotFoundError(f"Task not found: {task_id}")
        from_status = record.status if record.status in TRANSITIONS else "other"
        allowed = allowed_to_status(from_status)
        if to_status == record.status or to_status not in allowed:
            raise InvalidTaskTransitionError(record.status, to_status, allowed)

        _require_evidence(session, case_id, new_evidence_id)
        previous_blocker_reason = record.blocker_reason
        incoming_blocker_reason = blocker_reason.strip()
        if to_status in BLOCKING_STATUSES:
            if not incoming_blocker_reason and not record.blocker_reason:
                raise TaskValidationError("blocker_reason is required for blocking task status.")
            record.blocker_reason = incoming_blocker_reason or record.blocker_reason
        elif record.status in BLOCKING_STATUSES:
            record.blocker_reason = ""

        if new_evidence_id and not record.related_evidence_id:
            record.related_evidence_id = new_evidence_id
        record.status = to_status
        record.updated_at = utc_now()
        session.add(record)
        session.commit()
        session.refresh(record)
        task = task_record_to_dict(record)

    details = {
        "case_id": case_id,
        "task_id": task_id,
        "from_status": from_status,
        "to_status": to_status,
        "previous_blocker_reason": previous_blocker_reason,
        "blocker_reason": task["blocker_reason"],
        "note": note.strip(),
        "new_evidence_id": new_evidence_id,
        "source": task["source"],
    }
    append_audit_event(case_dir_path, "task.transitioned", details)
    return {
        "task": task,
        "from_status": from_status,
        "to_status": to_status,
        "allowed_next_status": allowed_to_status(task["status"] if task["status"] in TRANSITIONS else "other"),
        "audit": {"action_type": "task.transitioned"},
    }
```

- [ ] **Step 5: Implement stale blocker suppression**

In `backend/app/services/case_status.py`, replace `_build_blockers`:

```python
def _build_blockers(
    tasks: list[dict[str, Any]], audit_events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    task_by_id = {task["task_id"]: task for task in tasks if task.get("task_id")}
    represented_task_ids: set[str] = set()

    for task in tasks:
        if task.get("status") not in {"waiting_customer", "waiting_authorization", "blocked"}:
            continue
        represented_task_ids.add(task["task_id"])
        blockers.append(
            {
                "type": "task_blocker",
                "severity": task.get("status") or "blocked",
                "task_id": task["task_id"],
                "title": task["title"],
                "message": task.get("blocker_reason") or task["title"],
                "evidence_ids": _ordered_unique([task.get("related_evidence_id")]),
            }
        )

    for event in audit_events:
        if not str(event.get("action_type", "")).endswith(".blocked"):
            continue
        details = event.get("details") or {}
        task_id = str(details.get("task_id") or "")
        if task_id in represented_task_ids:
            continue
        if task_id and task_id in task_by_id:
            task = task_by_id[task_id]
            if (
                task.get("status") not in {"waiting_customer", "waiting_authorization", "blocked"}
                and not task.get("blocker_reason")
            ):
                continue
        blockers.append(
            {
                "type": "audit_blocker",
                "severity": "blocked",
                "task_id": task_id,
                "title": event.get("action_type", ""),
                "message": _audit_blocker_message(details),
                "evidence_ids": _evidence_refs_from_details(details),
            }
        )
    return blockers
```

- [ ] **Step 6: Run targeted tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_task_service.py tests/test_case_status.py -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 7: Checkpoint**

Report changed files and passing tests.

### Task 4: Task FastAPI Endpoints

**Files:**
- Create: `backend/app/api/tasks.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_api_task_advancement.py`

- [ ] **Step 1: Write failing API tests**

Create `backend/tests/test_api_task_advancement.py`:

```python
from fastapi.testclient import TestClient

from app.main import app


def _load_case(client: TestClient, case_id: str = "CASE-20260626-api-task") -> None:
    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": case_id,
            "case_name": "Task API",
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200


def test_task_create_transition_and_metadata_update_api(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    case_id = "CASE-20260626-api-task"
    _load_case(client, case_id)

    created = client.post(
        f"/api/cases/{case_id}/tasks",
        json={
            "title": "人工确认客户是否可导出 NAT 日志",
            "priority": 80,
            "related_evidence_id": "EV-20260626-0001",
        },
    )
    assert created.status_code == 200
    task = created.json()["task"]
    assert task["task_id"].startswith("TASK-")
    assert task["status"] == "ready"

    blocked = client.post(
        f"/api/cases/{case_id}/tasks/{task['task_id']}/transition",
        json={
            "to_status": "waiting_customer",
            "blocker_reason": "需要客户补充 NAT 日志导出方式",
        },
    )
    assert blocked.status_code == 200
    assert blocked.json()["task"]["status"] == "waiting_customer"

    updated = client.patch(
        f"/api/cases/{case_id}/tasks/{task['task_id']}/metadata",
        json={"priority": 90, "blocker_reason": "需要客户补充路由器管理地址"},
    )
    assert updated.status_code == 200
    assert updated.json()["task"]["priority"] == 90
    assert updated.json()["task"]["blocker_reason"] == "需要客户补充路由器管理地址"

    resumed = client.post(
        f"/api/cases/{case_id}/tasks/{task['task_id']}/transition",
        json={
            "to_status": "ready",
            "note": "客户已补充",
            "new_evidence_id": "EV-20260626-0004",
        },
    )
    assert resumed.status_code == 200
    assert resumed.json()["task"]["status"] == "ready"
    assert resumed.json()["task"]["blocker_reason"] == ""


def test_task_api_rejects_invalid_transition_with_allowed_status(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    case_id = "CASE-20260626-api-invalid"
    _load_case(client, case_id)
    created = client.post(
        f"/api/cases/{case_id}/tasks",
        json={"title": "已完成任务", "status": "completed"},
    )
    assert created.status_code == 200
    task_id = created.json()["task"]["task_id"]

    response = client.post(
        f"/api/cases/{case_id}/tasks/{task_id}/transition",
        json={"to_status": "ready"},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "invalid_task_transition"
    assert response.json()["detail"]["allowed_to_status"] == []


def test_task_api_rejects_task_id_and_ai_evidence_at_creation(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    case_id = "CASE-20260626-api-ai"
    _load_case(client, case_id)

    task_id_response = client.post(
        f"/api/cases/{case_id}/tasks",
        json={"task_id": "TASK-CLIENT-SUPPLIED", "title": "bad request"},
    )
    assert task_id_response.status_code == 422

    ai_response = client.post(
        f"/api/cases/{case_id}/tasks",
        json={
            "title": "执行 Windows Quick Triage",
            "source": "ai_recommendation",
            "source_ref": f"cases/{case_id}/ai/recommendations/a.md",
            "related_evidence_id": "EV-20260626-0001",
        },
    )
    assert ai_response.status_code == 400
    assert "AI recommendation" in ai_response.text


def test_task_api_missing_case_and_task_return_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    missing_case_response = client.post(
        "/api/cases/CASE-20260626-missing/tasks",
        json={"title": "missing case"},
    )
    assert missing_case_response.status_code == 404

    case_id = "CASE-20260626-api-missing-task"
    _load_case(client, case_id)
    missing_task_response = client.post(
        f"/api/cases/{case_id}/tasks/TASK-NOT-FOUND/transition",
        json={"to_status": "ready"},
    )
    assert missing_task_response.status_code == 404
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_task_advancement.py -q
Pop-Location
```

Expected: FAIL because router is missing.

- [ ] **Step 3: Create Task API router**

Create `backend/app/api/tasks.py`:

```python
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.settings import resolve_runtime_paths
from app.services.cases import safe_case_dir
from app.services.tasks import (
    InvalidTaskTransitionError,
    TaskNotFoundError,
    TaskValidationError,
    create_task,
    transition_task,
    update_task_metadata,
)


router = APIRouter(prefix="/api/cases/{case_id}/tasks", tags=["tasks"])


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    status: str = "ready"
    priority: int = Field(default=50, ge=0, le=100)
    blocker_reason: str = ""
    related_evidence_id: str | None = None
    source: str = "manual"
    source_ref: str = ""


class TaskTransitionRequest(BaseModel):
    to_status: str
    blocker_reason: str = ""
    note: str = ""
    new_evidence_id: str | None = None


class TaskMetadataRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    priority: int | None = Field(default=None, ge=0, le=100)
    blocker_reason: str | None = None
    related_evidence_id: str | None = None
    source_ref: str | None = None

    def supplied_updates(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


@router.post("")
def create_case_task(case_id: str, request: TaskCreateRequest):
    runtime = resolve_runtime_paths()
    try:
        task = create_task(
            case_dir=safe_case_dir(runtime, case_id),
            case_id=case_id,
            title=request.title,
            status=request.status,
            priority=request.priority,
            blocker_reason=request.blocker_reason,
            related_evidence_id=request.related_evidence_id,
            source=request.source,
            source_ref=request.source_ref,
        )
        return {"task": task, "audit": {"action_type": "task.created"}}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, TaskValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{task_id}/transition")
def transition_case_task(case_id: str, task_id: str, request: TaskTransitionRequest):
    runtime = resolve_runtime_paths()
    try:
        return transition_task(
            case_dir=safe_case_dir(runtime, case_id),
            case_id=case_id,
            task_id=task_id,
            to_status=request.to_status,
            blocker_reason=request.blocker_reason,
            note=request.note,
            new_evidence_id=request.new_evidence_id,
        )
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidTaskTransitionError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "invalid_task_transition",
                "from_status": exc.from_status,
                "to_status": exc.to_status,
                "allowed_to_status": exc.allowed_to_status,
            },
        ) from exc
    except (ValueError, TaskValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/{task_id}/metadata")
def update_case_task_metadata(case_id: str, task_id: str, request: TaskMetadataRequest):
    runtime = resolve_runtime_paths()
    try:
        task = update_task_metadata(
            case_dir=safe_case_dir(runtime, case_id),
            case_id=case_id,
            task_id=task_id,
            updates=request.supplied_updates(),
        )
        return {"task": task, "audit": {"action_type": "task.updated"}}
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, TaskValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 4: Register router**

In `backend/app/main.py`, add:

```python
from app.api.tasks import router as tasks_router
```

Include it with the other API routers:

```python
    traceusb_app.include_router(tasks_router)
```

- [ ] **Step 5: Run API tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_task_advancement.py -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 6: Checkpoint**

Report changed files and passing tests.

### Task 5: Deterministic Progress Note Artifact Endpoint

**Files:**
- Create: `backend/app/services/reports.py`
- Create: `backend/app/api/reports.py`
- Modify: `backend/app/services/audit.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_reports.py`

- [ ] **Step 1: Write failing report tests**

Create `backend/tests/test_reports.py`:

```python
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace
from app.services.reports import save_progress_note_artifact


def test_save_progress_note_artifact_writes_markdown_and_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260626-report",
        name="Report",
        customer_name="Synthetic Lab",
    )

    result = save_progress_note_artifact(runtime, workspace.case_id)

    assert result["case_id"] == workspace.case_id
    assert result["markdown"].startswith("# AI 阶段推进记录")
    assert result["rel_path"].startswith(f"cases/{workspace.case_id}/reports/progress-notes/")
    assert Path(result["abs_path"]).is_file()
    assert Path(result["abs_path"]).read_text(encoding="utf-8") == result["markdown"]
    audits = list_audit_events(runtime, workspace.case_id)
    assert audits[-1]["action_type"] == "report.progress_note.saved"
    assert audits[-1]["details"]["rel_path"] == result["rel_path"]


def test_progress_note_artifact_api_returns_paths_without_minimax(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    case_id = "CASE-20260626-reportapi"
    response = client.post(
        "/api/cases",
        json={"case_id": case_id, "name": "Report API", "customer_name": "Synthetic Lab"},
    )
    assert response.status_code == 200

    result = client.post(f"/api/cases/{case_id}/reports/progress-note")

    assert result.status_code == 200
    payload = result.json()
    assert payload["case_id"] == case_id
    assert payload["rel_path"].startswith(f"cases/{case_id}/reports/progress-notes/")
    assert Path(payload["abs_path"]).is_file()
    assert "MiniMax_API_KEY" not in result.text
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py -q
Pop-Location
```

Expected: FAIL because report service/router do not exist.

- [ ] **Step 3: Return audit IDs from audit helper**

In `backend/app/services/audit.py`, update `append_audit_event`:

```python
def append_audit_event(case_dir: str | Path, action_type: str, details: dict[str, Any]) -> str | None:
    case_dir_path = Path(case_dir)
    if not case_dir_path.exists():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir_path}")
    audit_path = case_dir_path / "audit.log"
    event = {
        "time": datetime.now(timezone.utc).isoformat(),
        "action_type": action_type,
        "details": details,
    }

    with audit_path.open("a", encoding="utf-8", newline="\n") as audit_file:
        audit_file.write(json.dumps(event, ensure_ascii=False))
        audit_file.write("\n")

    db_path = case_dir_path / "case.db"
    if not db_path.exists():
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
```

- [ ] **Step 4: Create report service**

Create `backend/app/services/reports.py`:

```python
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.case_status import build_case_status
from app.services.cases import safe_case_dir


def save_progress_note_artifact(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    if not (case_dir / "case.db").is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")

    status = build_case_status(runtime, case_id)
    markdown = status["progress_note_markdown"]
    output_dir = case_dir / "reports" / "progress-notes"
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = output_dir / f"progress-note-{timestamp}-{uuid4().hex[:8]}.md"
    output_path.write_text(markdown, encoding="utf-8")
    sha256 = hashlib.sha256(output_path.read_bytes()).hexdigest()
    rel_path = runtime.rel_to_home(output_path).as_posix()
    abs_path = str(output_path.resolve())
    audit_id = append_audit_event(
        case_dir,
        "report.progress_note.saved",
        {
            "case_id": case_id,
            "abs_path": abs_path,
            "rel_path": rel_path,
            "sha256": sha256,
            "size": output_path.stat().st_size,
        },
    )
    return {
        "case_id": case_id,
        "markdown": markdown,
        "abs_path": abs_path,
        "rel_path": rel_path,
        "sha256": sha256,
        "audit": {
            "action_type": "report.progress_note.saved",
            "audit_id": audit_id,
        },
    }
```

- [ ] **Step 5: Create report API router**

Create `backend/app/api/reports.py`:

```python
from fastapi import APIRouter, HTTPException

from app.api.settings import resolve_runtime_paths
from app.services.case_read import CaseReadNotFound
from app.services.reports import save_progress_note_artifact


router = APIRouter(prefix="/api/cases/{case_id}/reports", tags=["reports"])


@router.post("/progress-note")
def save_case_progress_note(case_id: str):
    try:
        return save_progress_note_artifact(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

Register in `backend/app/main.py`:

```python
from app.api.reports import router as reports_router
```

and:

```python
    traceusb_app.include_router(reports_router)
```

- [ ] **Step 6: Run report tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 7: Checkpoint**

Report changed files and passing tests.

### Task 6: Frontend API Client Types

**Files:**
- Modify: `frontend/src/api/client.ts`

- [ ] **Step 1: Add frontend API types and functions**

In `frontend/src/api/client.ts`, extend `LoadedScenarioTask`:

```ts
export interface LoadedScenarioTask {
  task_id: string;
  title: string;
  status: string;
  priority: number;
  blocker_reason: string;
  related_evidence_id: string | null;
  source?: string;
  source_ref?: string;
}
```

Add request/response types:

```ts
export interface CreateTaskRequest {
  title: string;
  status?: string;
  priority?: number;
  blocker_reason?: string;
  related_evidence_id?: string | null;
  source?: string;
  source_ref?: string;
}

export interface TaskMutationResponse {
  task: LoadedScenarioTask;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
  from_status?: string;
  to_status?: string;
  allowed_next_status?: string[];
}

export interface TransitionTaskRequest {
  to_status: string;
  blocker_reason?: string;
  note?: string;
  new_evidence_id?: string | null;
}

export interface UpdateTaskMetadataRequest {
  title?: string;
  priority?: number;
  blocker_reason?: string;
  related_evidence_id?: string | null;
  source_ref?: string;
}

export interface SaveProgressNoteArtifactResponse {
  case_id: string;
  markdown: string;
  abs_path: string;
  rel_path: string;
  sha256: string;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}
```

Add API functions:

```ts
export async function createTask(
  caseId: string,
  request: CreateTaskRequest
): Promise<TaskMutationResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/tasks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<TaskMutationResponse>(response, "task create");
}

export async function transitionTask(
  caseId: string,
  taskId: string,
  request: TransitionTaskRequest
): Promise<TaskMutationResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/tasks/${encodeURIComponent(taskId)}/transition`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<TaskMutationResponse>(response, "task transition");
}

export async function updateTaskMetadata(
  caseId: string,
  taskId: string,
  request: UpdateTaskMetadataRequest
): Promise<TaskMutationResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/tasks/${encodeURIComponent(taskId)}/metadata`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<TaskMutationResponse>(response, "task metadata");
}

export async function saveProgressNoteArtifact(
  caseId: string
): Promise<SaveProgressNoteArtifactResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/progress-note`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveProgressNoteArtifactResponse>(response, "progress note artifact");
}
```

- [ ] **Step 2: Type-check frontend**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected: PASS before UI imports these functions.

- [ ] **Step 3: Checkpoint**

Report changed files and build output.

### Task 7: Dashboard Task Advancement UI

**Files:**
- Modify: `frontend/src/pages/Dashboard.tsx`

- [ ] **Step 1: Add Task mutation UI imports and state**

Update imports:

```ts
import {
  Alert,
  Badge,
  Button,
  Col,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Modal,
  Row,
  Select,
  Skeleton,
  Space,
  Statistic,
  Tag,
  Typography,
  message
} from "antd";
```

Update API imports:

```ts
import {
  createTask,
  getCaseStatus,
  listCases,
  transitionTask,
  updateTaskMetadata,
  type CaseStatusResponse,
  type LoadedScenarioTask
} from "../api/client";
```

Add constants below `statusTagColor`:

```ts
const transitionOptions: Record<string, string[]> = {
  ready: ["in_progress", "blocked", "waiting_customer", "waiting_authorization", "excluded"],
  in_progress: ["completed", "failed", "blocked", "waiting_customer", "waiting_authorization"],
  waiting_customer: ["ready", "in_progress", "excluded"],
  waiting_authorization: ["ready", "in_progress", "excluded"],
  blocked: ["ready", "in_progress", "excluded"],
  failed: ["ready", "in_progress"],
  completed: [],
  excluded: [],
  other: ["ready", "in_progress"]
};

const blockerStatuses = new Set(["waiting_customer", "waiting_authorization", "blocked"]);
```

- [ ] **Step 2: Add mutation callbacks in `Dashboard`**

Add inside `Dashboard`:

```ts
  const handleRefresh = async () => {
    await refreshCaseList();
    await loadStatus(inputCaseId);
  };
```

Pass callbacks:

```tsx
<CaseStatusDashboard
  status={status}
  onChanged={() => void loadStatus(inputCaseId)}
/>
```

- [ ] **Step 3: Replace `CaseStatusDashboard` signature and Task Board call**

Change function signature:

```tsx
function CaseStatusDashboard({
  status,
  onChanged
}: {
  status: CaseStatusResponse;
  onChanged: () => void;
}) {
```

In Task Board panel, replace `read-only` tag with:

```tsx
<CreateTaskButton caseId={status.case.case_id} onChanged={onChanged} />
```

Update `TaskList` calls inside Task Board:

```tsx
<TaskList
  tasks={group.tasks}
  emptyText="暂无任务"
  compact
  caseId={status.case.case_id}
  onChanged={onChanged}
/>
```

Leave Top Recommended Tasks read-only or pass the same `caseId/onChanged` if action buttons are desired there.

- [ ] **Step 4: Add CreateTaskButton component**

Append before `export default Dashboard;`:

```tsx
function CreateTaskButton({
  caseId,
  onChanged
}: {
  caseId: string;
  onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm();

  const submit = async () => {
    const values = await form.validateFields();
    setSubmitting(true);
    try {
      await createTask(caseId, {
        title: values.title,
        priority: values.priority ?? 50,
        status: values.status ?? "ready",
        blocker_reason: values.blocker_reason ?? "",
        related_evidence_id: values.related_evidence_id || null,
        source: "manual"
      });
      message.success("Task 已创建");
      setOpen(false);
      form.resetFields();
      onChanged();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Task 创建失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <Button size="small" type="primary" onClick={() => setOpen(true)}>
        新建 Task
      </Button>
      <Modal
        title="新建 Task"
        open={open}
        confirmLoading={submitting}
        onCancel={() => setOpen(false)}
        onOk={() => void submit()}
        okText="创建"
        cancelText="取消"
      >
        <Form form={form} layout="vertical" initialValues={{ status: "ready", priority: 50 }}>
          <Form.Item name="title" label="Task 标题" rules={[{ required: true, message: "请输入 Task 标题" }]}>
            <Input />
          </Form.Item>
          <Form.Item name="status" label="Status">
            <Select
              options={[
                { value: "ready", label: "ready" },
                { value: "waiting_customer", label: "waiting_customer" },
                { value: "waiting_authorization", label: "waiting_authorization" },
                { value: "blocked", label: "blocked" }
              ]}
            />
          </Form.Item>
          <Form.Item name="priority" label="Priority">
            <InputNumber min={0} max={100} className="full-width" />
          </Form.Item>
          <Form.Item
            noStyle
            shouldUpdate={(prev, current) => prev.status !== current.status}
          >
            {({ getFieldValue }) =>
              blockerStatuses.has(getFieldValue("status")) ? (
                <Form.Item
                  name="blocker_reason"
                  label="Blocker Reason"
                  rules={[{ required: true, message: "进入 blocker/waiting 状态必须填写原因" }]}
                >
                  <Input.TextArea rows={3} />
                </Form.Item>
              ) : null
            }
          </Form.Item>
          <Form.Item name="related_evidence_id" label="Evidence ID">
            <Input placeholder="可选，例如 EV-20260626-0001" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
```

- [ ] **Step 5: Add Task action controls**

Change `TaskList` signature:

```tsx
function TaskList({
  tasks,
  emptyText,
  compact = false,
  caseId,
  onChanged
}: {
  tasks: LoadedScenarioTask[];
  emptyText: string;
  compact?: boolean;
  caseId?: string;
  onChanged?: () => void;
}) {
```

Inside each `List.Item`, after Evidence tag, render:

```tsx
            {caseId && onChanged && (
              <TaskActions caseId={caseId} task={task} onChanged={onChanged} />
            )}
```

Append component:

```tsx
function TaskActions({
  caseId,
  task,
  onChanged
}: {
  caseId: string;
  task: LoadedScenarioTask;
  onChanged: () => void;
}) {
  const [transitionOpen, setTransitionOpen] = useState(false);
  const [metadataOpen, setMetadataOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [transitionForm] = Form.useForm();
  const [metadataForm] = Form.useForm();
  const allowed = transitionOptions[task.status] ?? transitionOptions.other;

  const submitTransition = async () => {
    const values = await transitionForm.validateFields();
    setSubmitting(true);
    try {
      await transitionTask(caseId, task.task_id, {
        to_status: values.to_status,
        blocker_reason: values.blocker_reason ?? "",
        note: values.note ?? "",
        new_evidence_id: values.new_evidence_id || null
      });
      message.success("Task status 已更新");
      setTransitionOpen(false);
      transitionForm.resetFields();
      onChanged();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Task transition failed");
    } finally {
      setSubmitting(false);
    }
  };

  const submitMetadata = async () => {
    const values = await metadataForm.validateFields();
    setSubmitting(true);
    try {
      await updateTaskMetadata(caseId, task.task_id, {
        title: values.title,
        priority: values.priority,
        blocker_reason: values.blocker_reason,
        related_evidence_id: values.related_evidence_id || null,
        source_ref: values.source_ref
      });
      message.success("Task metadata 已更新");
      setMetadataOpen(false);
      onChanged();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Task metadata update failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Space wrap>
      <Button size="small" disabled={allowed.length === 0} onClick={() => setTransitionOpen(true)}>
        推进
      </Button>
      <Button size="small" onClick={() => setMetadataOpen(true)}>
        编辑
      </Button>
      <Modal
        title={`推进 Task ${task.task_id}`}
        open={transitionOpen}
        confirmLoading={submitting}
        onCancel={() => setTransitionOpen(false)}
        onOk={() => void submitTransition()}
        okText="提交"
        cancelText="取消"
      >
        <Form form={transitionForm} layout="vertical">
          <Form.Item name="to_status" label="To Status" rules={[{ required: true, message: "请选择目标状态" }]}>
            <Select options={allowed.map((status) => ({ value: status, label: status }))} />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, current) => prev.to_status !== current.to_status}>
            {({ getFieldValue }) =>
              blockerStatuses.has(getFieldValue("to_status")) ? (
                <Form.Item
                  name="blocker_reason"
                  label="Blocker Reason"
                  rules={[{ required: true, message: "进入 blocker/waiting 状态必须填写原因" }]}
                >
                  <Input.TextArea rows={3} />
                </Form.Item>
              ) : null
            }
          </Form.Item>
          <Form.Item name="new_evidence_id" label="New Evidence ID">
            <Input placeholder="可选，例如 EV-20260626-0004" />
          </Form.Item>
          <Form.Item name="note" label="Note">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>
      <Modal
        title={`编辑 Task ${task.task_id}`}
        open={metadataOpen}
        confirmLoading={submitting}
        onCancel={() => setMetadataOpen(false)}
        onOk={() => void submitMetadata()}
        okText="保存"
        cancelText="取消"
      >
        <Form
          form={metadataForm}
          layout="vertical"
          initialValues={{
            title: task.title,
            priority: task.priority,
            blocker_reason: task.blocker_reason,
            related_evidence_id: task.related_evidence_id,
            source_ref: task.source_ref
          }}
        >
          <Form.Item name="title" label="Task 标题" rules={[{ required: true, message: "请输入 Task 标题" }]}>
            <Input />
          </Form.Item>
          <Form.Item name="priority" label="Priority">
            <InputNumber min={0} max={100} className="full-width" />
          </Form.Item>
          {blockerStatuses.has(task.status) && (
            <Form.Item name="blocker_reason" label="Blocker Reason" rules={[{ required: true, message: "请输入 blocker reason" }]}>
              <Input.TextArea rows={3} />
            </Form.Item>
          )}
          <Form.Item name="related_evidence_id" label="Evidence ID">
            <Input />
          </Form.Item>
          <Form.Item name="source_ref" label="Source Ref">
            <Input />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
```

- [ ] **Step 6: Run frontend build**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected: PASS.

- [ ] **Step 7: Checkpoint**

Report changed file and build output.

### Task 8: AI Recommendations Explicit Task Creation

**Files:**
- Modify: `frontend/src/pages/AiRecommendations.tsx`

- [ ] **Step 1: Add imports**

Update imports:

```ts
import { Alert, Button, Col, Empty, Input, List, Row, Space, Tag, Typography, message } from "antd";
```

Update API imports:

```ts
import {
  createTask,
  generateAiRecommendations,
  type AiRecommendationsResponse
} from "../api/client";
```

- [ ] **Step 2: Pass result context into Recommended Tasks list**

Replace the `Recommended Tasks` list call:

```tsx
<RecommendationList
  title="Recommended Tasks"
  subtitle="human action required"
  tone="purple"
  items={result.recommended_tasks}
  caseId={result.case_id}
  sourceRef={result.markdown_rel_path}
/>
```

- [ ] **Step 3: Extend `RecommendationList`**

Change props:

```ts
function RecommendationList({
  title,
  subtitle,
  items,
  tone,
  code = false,
  tags = false,
  caseId,
  sourceRef
}: {
  title: string;
  subtitle: string;
  items: string[];
  tone: string;
  code?: boolean;
  tags?: boolean;
  caseId?: string;
  sourceRef?: string;
}) {
```

Replace `renderItem` in non-tag list:

```tsx
renderItem={(item) => (
  <List.Item
    actions={
      caseId && sourceRef && title === "Recommended Tasks"
        ? [
            <Button
              size="small"
              key="create-task"
              onClick={() => void createRecommendedTask(caseId, item, sourceRef)}
            >
              创建 Task
            </Button>
          ]
        : undefined
    }
  >
    <Typography.Text
      code={code}
      className={
        code
          ? "command-text-block recommendation-list-text"
          : "recommendation-list-text"
      }
    >
      {item}
    </Typography.Text>
  </List.Item>
)}
```

Add helper above `RecommendationList`:

```ts
async function createRecommendedTask(caseId: string, title: string, sourceRef: string) {
  try {
    await createTask(caseId, {
      title,
      status: "ready",
      priority: 70,
      source: "ai_recommendation",
      source_ref: sourceRef
    });
    message.success("已从 AI Recommendation 创建 Task");
  } catch (error) {
    message.error(error instanceof Error ? error.message : "创建 Task 失败");
  }
}
```

- [ ] **Step 4: Run frontend build**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected: PASS. Verify no code path creates Commands or Graph nodes from recommendations.

- [ ] **Step 5: Checkpoint**

Report changed file and build output.

### Task 9: AI Progress Save Artifact UI

**Files:**
- Modify: `frontend/src/pages/AiProgress.tsx`

- [ ] **Step 1: Add API import and state**

Update imports:

```ts
import { Alert, Button, Result, Skeleton, Space, Tag, Typography, message } from "antd";
import { SaveOutlined, ReloadOutlined } from "@ant-design/icons";
import { getCaseStatus, getSampleProgressNote, saveProgressNoteArtifact } from "../api/client";
```

Add state inside `AiProgress`:

```ts
  const [saving, setSaving] = useState(false);
  const [savedRelPath, setSavedRelPath] = useState("");
```

- [ ] **Step 2: Add save handler**

Inside `AiProgress`, add:

```ts
  const saveArtifact = async () => {
    setSaving(true);
    try {
      const result = await saveProgressNoteArtifact(caseId);
      setMarkdown(result.markdown);
      setSourceLabel("已保存 Progress Note Artifact");
      setSavedRelPath(result.rel_path);
      message.success("Progress Note 已保存");
    } catch (currentError) {
      message.error(
        currentError instanceof Error
          ? currentError.message
          : "progress note artifact save failed"
      );
    } finally {
      setSaving(false);
    }
  };
```

- [ ] **Step 3: Add Save button and path display**

In the section heading button area, replace the single Button with:

```tsx
<Space wrap>
  <Button
    icon={<ReloadOutlined />}
    onClick={() => loadProgressNote(false)}
    loading={loading}
  >
    刷新
  </Button>
  <Button
    type="primary"
    icon={<SaveOutlined />}
    onClick={() => void saveArtifact()}
    loading={saving}
  >
    保存 Artifact
  </Button>
</Space>
```

After the info `Alert`, add:

```tsx
{savedRelPath && (
  <Alert
    type="success"
    showIcon
    message="Progress Note 已落盘"
    description={<Tag color="blue">{savedRelPath}</Tag>}
    className="workbench-alert"
  />
)}
```

- [ ] **Step 4: Run frontend build**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Checkpoint**

Report changed file and build output.

### Task 10: Portable Smoke And Documentation Sync

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `docs/design/05_TASK_SCHEDULER.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/11_REPORT_GENERATOR.md`
- Modify: `docs/design/18_P0_DATABASE_SCHEMA.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`

- [ ] **Step 1: Extend portable smoke**

In `scripts/smoke_portable.py`, after recommendations and before Agent Loop, add calls:

```python
        task_create_status, _, task_create_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/tasks",
            {
                "title": "Portable smoke manual blocker task",
                "status": "waiting_customer",
                "priority": 80,
                "blocker_reason": "Portable smoke waiting for customer NAT export details.",
                "source": "manual",
            },
        )
        created_task = json.loads(task_create_body.decode("utf-8"))["task"]
        task_transition_status, _, task_transition_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/tasks/{created_task['task_id']}/transition",
            {
                "to_status": "ready",
                "note": "Portable smoke resumed task.",
                "new_evidence_id": expected_recommendations_evidence_ref,
            },
        )
        progress_artifact_status, _, progress_artifact_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/progress-note",
        )
```

Parse outputs near other parsed JSON:

```python
        task_transition = json.loads(task_transition_body.decode("utf-8"))
        progress_artifact = json.loads(progress_artifact_body.decode("utf-8"))
```

Add checks:

```python
            "task_create_status": task_create_status,
            "task_transition_status": task_transition_status,
            "task_transition_result_status": task_transition["task"]["status"],
            "task_transition_blocker_reason": task_transition["task"]["blocker_reason"],
            "progress_artifact_status": progress_artifact_status,
            "progress_artifact_rel_path": progress_artifact["rel_path"],
            "progress_artifact_exists": Path(progress_artifact["abs_path"]).is_file(),
```

Add failure conditions:

```python
            or task_create_status != 200
            or task_transition_status != 200
            or progress_artifact_status != 200
```

And:

```python
            or task_transition["task"]["status"] != "ready"
            or task_transition["task"]["blocker_reason"] != ""
            or not Path(progress_artifact["abs_path"]).is_file()
            or not progress_artifact["rel_path"].startswith(f"cases/{args.case_id}/reports/progress-notes/")
```

- [ ] **Step 2: Sync design docs**

Add concise implemented-behavior notes:

`docs/design/05_TASK_SCHEDULER.md`:

```markdown
## 7. P0 实现补充：Task Advancement API

P0 通过 `POST /api/cases/{case_id}/tasks` 创建 Task，通过 `POST /api/cases/{case_id}/tasks/{task_id}/transition` 作为唯一人工 status mutation 入口，通过 `PATCH /api/cases/{case_id}/tasks/{task_id}/metadata` 修改非状态元数据。进入 `waiting_customer`、`waiting_authorization`、`blocked` 必须填写 `blocker_reason`；离开这些状态时清空 blocker reason。
```

`docs/design/10_UI_WORKFLOW.md`:

```markdown
P0 Task Board 支持显式人工创建 Task、推进 Task status、编辑非状态 metadata。从 AI Recommendations 创建 Task 必须由用户点击触发，且不会自动创建 Graph 节点或自动执行 Recommended Commands。
```

`docs/design/11_REPORT_GENERATOR.md`:

```markdown
P0 额外提供 `POST /api/cases/{case_id}/reports/progress-note`，将 `GET /api/cases/{case_id}/status` 中 deterministic 生成的 `progress_note_markdown` 保存为 Markdown artifact，不调用云端 LLM。
```

`docs/design/18_P0_DATABASE_SCHEMA.md`:

```markdown
P0 Task 表增加 `source` 和 `source_ref` 字段。`source` 默认 `manual`，可取 `manual`、`ai_recommendation`、`graph_node`、`nat_trace`。旧 SQLite case.db 通过最小 idempotent `ALTER TABLE` 兼容 helper 添加缺失列。
```

`docs/design/20_P0_FASTAPI_ENDPOINTS.md`:

```markdown
## 2.2 Task Advancement

`POST /api/cases/{case_id}/tasks` 创建 Task。
`POST /api/cases/{case_id}/tasks/{task_id}/transition` 执行受控 status transition，非法 transition 返回 409 和 `allowed_to_status`。
`PATCH /api/cases/{case_id}/tasks/{task_id}/metadata` 只修改非 status metadata。

## 5.1 Deterministic Progress Note Artifact

`POST /api/cases/{case_id}/reports/progress-note` 保存当前 case deterministic Progress Note Markdown artifact，返回 `abs_path`、`rel_path`、`sha256` 和 audit metadata。
```

- [ ] **Step 3: Run full backend tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 4: Run frontend build**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Run portable smoke when portable layout is available**

Run:

```powershell
python scripts/smoke_portable.py --home dist/TraceUSB-portable --case-id CASE-20260626-PORTABLE-SMOKE
```

Expected: PASS with printed checks including:

```text
task_transition_result_status=ready
task_transition_blocker_reason=
progress_artifact_exists=True
```

If the existing `dist/TraceUSB-portable` was built before this implementation and does not include new backend/frontend files, rebuild portable package first or report that portable smoke was skipped because the dist layout is stale.

- [ ] **Step 6: Final checkpoint**

Report:

```text
Backend tests: PASS/FAIL with command output
Frontend build: PASS/FAIL with command output
Portable smoke: PASS/FAIL/SKIPPED with reason
Docs synced: yes/no
```

## Plan Self-Review

Spec coverage:

- Task create endpoint: Task 2 service and Task 4 API.
- Controlled transition endpoint and status matrix: Task 3 service and Task 4 API.
- Metadata update endpoint without generic PATCH: Task 2 service and Task 4 API.
- Missing case / missing task 404 behavior: Task 2 service `case.db` guard and Task 4 API tests.
- SQLite compatibility: Task 1.
- `source/source_ref`: Tasks 1, 2, 6, 8, 10.
- AI Recommendation human-only Task creation: Task 8.
- Stale blocker suppression: Task 3.
- Deterministic Progress Note artifact: Task 5 and Task 9.
- Frontend interaction constraints: Tasks 7, 8, 9.
- Smoke and docs: Task 10.

No broad command restriction, redaction, approval gate, Task dependency, multi-Evidence schema, Graph auto-write, or command auto-run is introduced.
