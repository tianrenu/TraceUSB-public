import sqlite3

import pytest

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord, TaskRecord
from app.db.session import create_session
from app.services import tasks as task_service
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace
from app.services.tasks import ensure_task_schema_compatibility


def test_task_schema_compatibility_adds_source_columns_to_existing_tasks_table(tmp_path):
    db_path = tmp_path / "case.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE tasks (
                task_id TEXT NOT NULL PRIMARY KEY,
                case_id TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'ready',
                priority INTEGER NOT NULL DEFAULT 50,
                blocker_reason TEXT NOT NULL DEFAULT '',
                related_evidence_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO tasks (
                task_id,
                case_id,
                title,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "TASK-OLD-0001",
                "CASE-20260624-001",
                "等待客户补充路由器日志",
                "2026-06-26T00:00:00+00:00",
                "2026-06-26T00:00:00+00:00",
            ),
        )

    ensure_task_schema_compatibility(db_path)
    ensure_task_schema_compatibility(db_path)

    with sqlite3.connect(db_path) as connection:
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        row = connection.execute(
            "SELECT source, source_ref FROM tasks WHERE task_id = ?",
            ("TASK-OLD-0001",),
        ).fetchone()

    assert "source" in columns
    assert "source_ref" in columns
    assert row == ("manual", "")


def test_create_manual_task_generates_id_stores_metadata_and_writes_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260626-task", "Task Case", "Trace Lab")
    evidence_id = _insert_evidence(case.case_dir_abs, case.case_id)

    task = task_service.create_task(
        case.case_dir_abs,
        case.case_id,
        "  确认路由器 NAT 日志  ",
        status="ready",
        priority=70,
        related_evidence_id=evidence_id,
        source="manual",
        source_ref="operator-note-001",
    )

    assert task["task_id"].startswith("TASK-")
    assert len(task["task_id"]) == len("TASK-") + 12
    assert task["case_id"] == case.case_id
    assert task["title"] == "确认路由器 NAT 日志"
    assert task["status"] == "ready"
    assert task["priority"] == 70
    assert task["blocker_reason"] == ""
    assert task["related_evidence_id"] == evidence_id
    assert task["source"] == "manual"
    assert task["source_ref"] == "operator-note-001"
    assert task["created_at"]
    assert task["updated_at"]

    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(TaskRecord, task["task_id"])
        assert record is not None
        assert record.related_evidence_id == evidence_id
        assert record.source == "manual"
        assert record.source_ref == "operator-note-001"

    audits = list_audit_events(runtime, case.case_id)
    created = [event for event in audits if event["action_type"] == "task.created"]
    assert len(created) == 1
    assert created[0]["details"]["task_id"] == task["task_id"]
    assert created[0]["details"]["related_evidence_id"] == evidence_id


def test_create_ai_recommendation_task_rejects_related_evidence_id(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260626-ai", "AI Task Case", "Trace Lab")
    evidence_id = _insert_evidence(case.case_dir_abs, case.case_id)

    with pytest.raises(task_service.TaskValidationError):
        task_service.create_task(
            case.case_dir_abs,
            case.case_id,
            "AI 建议核查异常连接",
            related_evidence_id=evidence_id,
            source="ai_recommendation",
            source_ref="cases/CASE-20260626-ai/ai_notes/recommendations.md",
        )


def test_create_task_rejects_invalid_inputs(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260626-invalid", "Invalid Case", "Trace Lab")
    cross_case_evidence_id = _insert_evidence(
        case.case_dir_abs,
        "CASE-20260626-other",
        "EV-20260626-cross",
    )

    invalid_kwargs = [
        {"title": "  "},
        {"status": "unknown"},
        {"priority": -1},
        {"priority": 101},
        {"priority": "high"},
        {"priority": True},
        {"source": "external_tool"},
        {"status": "blocked", "blocker_reason": ""},
        {"status": "waiting_customer", "blocker_reason": "  "},
        {"related_evidence_id": "EV-20260626-missing"},
        {"related_evidence_id": cross_case_evidence_id},
    ]

    for kwargs in invalid_kwargs:
        with pytest.raises(task_service.TaskValidationError):
            task_service.create_task(
                case.case_dir_abs,
                case.case_id,
                kwargs.pop("title", "调查异常通信"),
                **kwargs,
            )


def test_create_ai_recommendation_task_rejects_non_ready_status(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260626-ai-status",
        "AI Task Status Case",
        "Trace Lab",
    )

    with pytest.raises(task_service.TaskValidationError):
        task_service.create_task(
            case.case_dir_abs,
            case.case_id,
            "AI 建议等待客户补充资料",
            status="waiting_customer",
            blocker_reason="等待客户补充资料",
            source="ai_recommendation",
        )


def test_update_task_metadata_preserves_omitted_fields_and_rejects_status_update(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260626-meta", "Metadata Case", "Trace Lab")
    evidence_id = _insert_evidence(case.case_dir_abs, case.case_id)
    task = task_service.create_task(
        case.case_dir_abs,
        case.case_id,
        "初始 Task",
        priority=30,
        related_evidence_id=evidence_id,
        source_ref="original-ref",
    )

    updated = task_service.update_task_metadata(
        case.case_dir_abs,
        case.case_id,
        task["task_id"],
        {"title": "更新 Task 标题", "priority": 80},
    )

    assert updated["title"] == "更新 Task 标题"
    assert updated["priority"] == 80
    assert updated["status"] == "ready"
    assert updated["related_evidence_id"] == evidence_id
    assert updated["source"] == "manual"
    assert updated["source_ref"] == "original-ref"

    with pytest.raises(task_service.TaskValidationError):
        task_service.update_task_metadata(
            case.case_dir_abs,
            case.case_id,
            task["task_id"],
            {"status": "blocked"},
        )

    audits = list_audit_events(runtime, case.case_id)
    updated_events = [event for event in audits if event["action_type"] == "task.updated"]
    assert len(updated_events) == 1
    assert updated_events[0]["details"]["changes"]["title"] == {
        "before": "初始 Task",
        "after": "更新 Task 标题",
    }
    assert updated_events[0]["details"]["changes"]["priority"] == {
        "before": 30,
        "after": 80,
    }


def test_update_task_metadata_rejects_invalid_update_shapes_and_values(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260626-meta-invalid", "Metadata Case", "Trace Lab")
    task = task_service.create_task(case.case_dir_abs, case.case_id, "待更新 Task")

    invalid_updates = [
        {},
        {"source": "ai_recommendation"},
        {"title": "  "},
        {"priority": None},
        {"priority": -1},
        {"priority": 101},
        {"priority": "high"},
        {"priority": True},
    ]

    for updates in invalid_updates:
        with pytest.raises(task_service.TaskValidationError):
            task_service.update_task_metadata(
                case.case_dir_abs,
                case.case_id,
                task["task_id"],
                updates,
            )


def test_update_task_metadata_validates_updates_and_clears_related_evidence(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260626-rel", "Related Evidence Case", "Trace Lab")
    first_evidence_id = _insert_evidence(case.case_dir_abs, case.case_id, "EV-20260626-rel-1")
    second_evidence_id = _insert_evidence(case.case_dir_abs, case.case_id, "EV-20260626-rel-2")
    cross_case_evidence_id = _insert_evidence(
        case.case_dir_abs,
        "CASE-20260626-other",
        "EV-20260626-rel-cross",
    )
    task = task_service.create_task(
        case.case_dir_abs,
        case.case_id,
        "关联证据 Task",
        related_evidence_id=first_evidence_id,
        source_ref="original-source",
    )

    updated = task_service.update_task_metadata(
        case.case_dir_abs,
        case.case_id,
        task["task_id"],
        {
            "related_evidence_id": second_evidence_id,
            "source_ref": "cases/CASE-20260626-rel/ai_notes/recommendations.md",
        },
    )

    assert updated["related_evidence_id"] == second_evidence_id
    assert updated["source_ref"] == "cases/CASE-20260626-rel/ai_notes/recommendations.md"

    cleared = task_service.update_task_metadata(
        case.case_dir_abs,
        case.case_id,
        task["task_id"],
        {"related_evidence_id": ""},
    )

    assert cleared["related_evidence_id"] is None

    for related_evidence_id in ("EV-20260626-rel-missing", cross_case_evidence_id):
        with pytest.raises(task_service.TaskValidationError):
            task_service.update_task_metadata(
                case.case_dir_abs,
                case.case_id,
                task["task_id"],
                {"related_evidence_id": related_evidence_id},
            )


def test_update_task_metadata_edits_blocker_reason_only_for_blocked_or_waiting_task(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260626-block", "Blocker Case", "Trace Lab")
    blocked_task = task_service.create_task(
        case.case_dir_abs,
        case.case_id,
        "等待客户补充 VPN 登录日志",
        status="waiting_customer",
        blocker_reason="等待客户提供日志",
    )
    ready_task = task_service.create_task(
        case.case_dir_abs,
        case.case_id,
        "检查 Windows 网络连接",
        status="ready",
    )

    updated = task_service.update_task_metadata(
        case.case_dir_abs,
        case.case_id,
        blocked_task["task_id"],
        {"blocker_reason": "等待客户补充 VPN 网关日志"},
    )

    assert updated["blocker_reason"] == "等待客户补充 VPN 网关日志"

    with pytest.raises(task_service.TaskValidationError):
        task_service.update_task_metadata(
            case.case_dir_abs,
            case.case_id,
            blocked_task["task_id"],
            {"blocker_reason": "  "},
        )

    with pytest.raises(task_service.TaskValidationError):
        task_service.update_task_metadata(
            case.case_dir_abs,
            case.case_id,
            ready_task["task_id"],
            {"blocker_reason": "不应允许"},
        )


def test_create_task_requires_existing_case_directory_and_database(tmp_path):
    missing_case_dir = tmp_path / "cases" / "CASE-20260626-missing"
    with pytest.raises(FileNotFoundError):
        task_service.create_task(missing_case_dir, "CASE-20260626-missing", "Missing case")

    case_dir_without_db = tmp_path / "cases" / "CASE-20260626-nodb"
    case_dir_without_db.mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        task_service.create_task(case_dir_without_db, "CASE-20260626-nodb", "Missing DB")


def test_update_task_metadata_requires_existing_case_database_and_task(tmp_path):
    missing_case_dir = tmp_path / "cases" / "CASE-20260626-update-missing"
    with pytest.raises(FileNotFoundError):
        task_service.update_task_metadata(
            missing_case_dir,
            "CASE-20260626-update-missing",
            "TASK-MISSING",
            {"title": "Missing case"},
        )

    case_dir_without_db = tmp_path / "cases" / "CASE-20260626-update-nodb"
    case_dir_without_db.mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        task_service.update_task_metadata(
            case_dir_without_db,
            "CASE-20260626-update-nodb",
            "TASK-MISSING",
            {"title": "Missing DB"},
        )

    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260626-update-task",
        "Missing Task Case",
        "Trace Lab",
    )
    with pytest.raises(task_service.TaskNotFoundError):
        task_service.update_task_metadata(
            case.case_dir_abs,
            case.case_id,
            "TASK-DOES-NOT-EXIST",
            {"title": "Missing task"},
        )


def test_transition_waiting_task_to_ready_clears_blocker_sets_evidence_and_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260626-transition",
        "Transition Case",
        "Trace Lab",
    )
    evidence_id = _insert_evidence(case.case_dir_abs, case.case_id, "EV-20260626-transition")
    task = task_service.create_task(
        case.case_dir_abs,
        case.case_id,
        "等待客户补充 NAT 日志",
        status="waiting_customer",
        blocker_reason="缺少 NAT 日志",
    )

    result = task_service.transition_task(
        case.case_dir_abs,
        case.case_id,
        task["task_id"],
        to_status="ready",
        note="客户已补充 NAT 日志",
        new_evidence_id=evidence_id,
    )

    assert result["from_status"] == "waiting_customer"
    assert result["to_status"] == "ready"
    assert result["task"]["status"] == "ready"
    assert result["task"]["blocker_reason"] == ""
    assert result["task"]["related_evidence_id"] == evidence_id
    assert "in_progress" in result["allowed_next_status"]

    audits = list_audit_events(runtime, case.case_id)
    transitioned = [event for event in audits if event["action_type"] == "task.transitioned"]
    assert len(transitioned) == 1
    assert transitioned[0]["details"]["from_status"] == "waiting_customer"
    assert transitioned[0]["details"]["to_status"] == "ready"
    assert transitioned[0]["details"]["previous_blocker_reason"] == "缺少 NAT 日志"
    assert transitioned[0]["details"]["new_evidence_id"] == evidence_id
    assert transitioned[0]["details"]["note"] == "客户已补充 NAT 日志"


def test_transition_rejects_invalid_and_same_status(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260626-invalid-transition",
        "Invalid Transition Case",
        "Trace Lab",
    )
    completed = task_service.create_task(
        case.case_dir_abs,
        case.case_id,
        "已完成任务",
        status="completed",
    )
    ready = task_service.create_task(case.case_dir_abs, case.case_id, "待执行任务")

    with pytest.raises(task_service.InvalidTaskTransitionError) as invalid:
        task_service.transition_task(
            case.case_dir_abs,
            case.case_id,
            completed["task_id"],
            to_status="ready",
        )
    assert invalid.value.from_status == "completed"
    assert invalid.value.to_status == "ready"
    assert invalid.value.allowed_to_status == []

    with pytest.raises(task_service.InvalidTaskTransitionError) as same_status:
        task_service.transition_task(
            case.case_dir_abs,
            case.case_id,
            ready["task_id"],
            to_status="ready",
        )
    assert same_status.value.from_status == "ready"
    assert "in_progress" in same_status.value.allowed_to_status


def test_transition_to_blocking_status_requires_and_sets_blocker_reason(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260626-block-transition",
        "Block Transition Case",
        "Trace Lab",
    )
    task = task_service.create_task(case.case_dir_abs, case.case_id, "需要客户资料")

    with pytest.raises(task_service.TaskValidationError):
        task_service.transition_task(
            case.case_dir_abs,
            case.case_id,
            task["task_id"],
            to_status="waiting_customer",
        )

    result = task_service.transition_task(
        case.case_dir_abs,
        case.case_id,
        task["task_id"],
        to_status="waiting_customer",
        blocker_reason="需要客户补充路由器登录方式",
    )

    assert result["task"]["status"] == "waiting_customer"
    assert result["task"]["blocker_reason"] == "需要客户补充路由器登录方式"


def test_transition_to_blocking_status_can_reuse_existing_blocker_reason(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260626-reuse-blocker",
        "Reuse Blocker Case",
        "Trace Lab",
    )
    task = task_service.create_task(case.case_dir_abs, case.case_id, "需要客户资料")
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(TaskRecord, task["task_id"])
        record.blocker_reason = "已有阻塞原因"
        session.add(record)
        session.commit()

    result = task_service.transition_task(
        case.case_dir_abs,
        case.case_id,
        task["task_id"],
        to_status="blocked",
    )

    assert result["task"]["status"] == "blocked"
    assert result["task"]["blocker_reason"] == "已有阻塞原因"


def test_transition_new_evidence_preserves_existing_related_evidence(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260626-evidence-transition",
        "Evidence Transition Case",
        "Trace Lab",
    )
    first_evidence_id = _insert_evidence(case.case_dir_abs, case.case_id, "EV-20260626-first")
    second_evidence_id = _insert_evidence(case.case_dir_abs, case.case_id, "EV-20260626-second")
    task = task_service.create_task(
        case.case_dir_abs,
        case.case_id,
        "等待补充日志",
        status="waiting_customer",
        blocker_reason="缺少补充日志",
        related_evidence_id=first_evidence_id,
    )

    result = task_service.transition_task(
        case.case_dir_abs,
        case.case_id,
        task["task_id"],
        to_status="ready",
        new_evidence_id=second_evidence_id,
    )

    assert result["task"]["related_evidence_id"] == first_evidence_id
    audits = list_audit_events(runtime, case.case_id)
    transitioned = [event for event in audits if event["action_type"] == "task.transitioned"]
    assert transitioned[-1]["details"]["new_evidence_id"] == second_evidence_id


def _insert_evidence(case_dir, case_id: str, evidence_id: str = "EV-20260626-0001") -> str:
    with create_session(case_dir / "case.db") as session:
        session.add(
            EvidenceRecord(
                evidence_id=evidence_id,
                case_id=case_id,
                source_type="firewall_log",
                original_filename="firewall.log",
                stored_abs_path=str(case_dir / "evidence" / "raw" / "firewall.log"),
                stored_rel_path=f"cases/{case_id}/evidence/raw/firewall.log",
                sha256="0" * 64,
                size=128,
                parser_status="parsed",
            )
        )
        session.commit()
    return evidence_id
