from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select

from app.db.init_db import init_db
import app.db.session as db_session_module
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    CaseRecord,
    CommandRecord,
    EvidenceRecord,
    InvestigationRunRecord,
    InvestigationStepRecord,
    SchemaMigrationRecord,
    TaskRecord,
)
from app.db.session import create_session, create_sqlite_engine


def test_case_and_evidence_models_roundtrip():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        case = CaseRecord(case_id="CASE-20260624-001", name="multi-hop", customer_name="Demo")
        evidence = EvidenceRecord(
            evidence_id="EV-20260624-0001",
            case_id=case.case_id,
            source_type="bulletin",
            original_filename="01_bulletin.txt",
            stored_abs_path="E:/TraceUSB/cases/CASE-20260624-001/evidence/raw/EV-20260624-0001.txt",
            stored_rel_path="cases/CASE-20260624-001/evidence/raw/EV-20260624-0001.txt",
            sha256="abc",
            size=10,
        )
        session.add(case)
        session.add(evidence)
        session.commit()
        loaded = session.exec(select(EvidenceRecord)).one()
        assert loaded.evidence_id == "EV-20260624-0001"
        assert loaded.case_id == "CASE-20260624-001"


def test_command_model_keeps_output_paths_and_evidence_link():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        started_at = datetime(2026, 6, 24, 8, 0, tzinfo=timezone.utc)
        finished_at = datetime(2026, 6, 24, 8, 1, tzinfo=timezone.utc)
        command = CommandRecord(
            command_id="CMD-20260624-0001",
            case_id="CASE-20260624-001",
            generated_by="ai_direct_command",
            prompt_context_id="CTX-20260624-0001",
            command_text="Get-NetTCPConnection",
            cwd_abs="E:/TraceUSB",
            cwd_rel=".",
            traceusb_home_abs="E:/TraceUSB",
            case_dir_abs="E:/TraceUSB/cases/CASE-20260624-001",
            stdout_abs_path="E:/TraceUSB/cases/CASE-20260624-001/evidence/commands/CMD-20260624-0001.stdout.txt",
            stderr_abs_path="E:/TraceUSB/cases/CASE-20260624-001/evidence/commands/CMD-20260624-0001.stderr.txt",
            stdout_rel_path="cases/CASE-20260624-001/evidence/commands/CMD-20260624-0001.stdout.txt",
            stderr_rel_path="cases/CASE-20260624-001/evidence/commands/CMD-20260624-0001.stderr.txt",
            evidence_abs_path="E:/TraceUSB/cases/CASE-20260624-001/evidence/commands/CMD-20260624-0001.evidence.txt",
            evidence_rel_path="cases/CASE-20260624-001/evidence/commands/CMD-20260624-0001.evidence.txt",
            output_sha256="def",
            exit_code=0,
            started_at=started_at,
            finished_at=finished_at,
            evidence_id="EV-20260624-0002",
        )
        session.add(command)
        session.commit()

        loaded = session.exec(select(CommandRecord)).one()
        assert loaded.stdout_abs_path.endswith(".stdout.txt")
        assert loaded.stderr_abs_path.endswith(".stderr.txt")
        assert loaded.stdout_rel_path.startswith("cases/")
        assert loaded.stderr_rel_path.startswith("cases/")
        assert loaded.generated_by == "ai_direct_command"
        assert loaded.prompt_context_id == "CTX-20260624-0001"
        assert loaded.traceusb_home_abs == "E:/TraceUSB"
        assert loaded.case_dir_abs.endswith("CASE-20260624-001")
        assert loaded.evidence_abs_path.endswith(".evidence.txt")
        assert loaded.evidence_rel_path.startswith("cases/")
        assert loaded.output_sha256 == "def"
        assert loaded.exit_code == 0
        assert loaded.started_at.tzinfo is not None
        assert loaded.started_at.utcoffset().total_seconds() == 0
        assert loaded.finished_at.tzinfo is not None
        assert loaded.finished_at.utcoffset().total_seconds() == 0
        assert loaded.evidence_id == "EV-20260624-0002"


def test_task_model_keeps_source_and_source_ref_defaults():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        task = TaskRecord(
            task_id="TASK-20260626-0001",
            case_id="CASE-20260624-001",
            title="确认路由器 NAT 日志导出方式",
        )
        session.add(task)
        session.commit()
        session.expire_all()

        loaded = session.exec(select(TaskRecord)).one()
        assert loaded.source == "manual"
        assert loaded.source_ref == ""


def test_audit_event_can_store_details_json():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        audit = AuditEventRecord(
            audit_id="AUD-20260624-0001",
            case_id="CASE-20260624-001",
            action_type="command.finished",
            target="CMD-20260624-0001",
            details_json='{"exit_code":0,"evidence_id":"EV-20260624-0002"}',
        )
        session.add(audit)
        session.commit()

        loaded = session.exec(select(AuditEventRecord)).one()
        assert loaded.details_json == '{"exit_code":0,"evidence_id":"EV-20260624-0002"}'


def test_sqlite_helpers_create_parent_directory_and_tables(tmp_path: Path):
    db_path = tmp_path / "nested" / "case.db"

    init_db(db_path)
    assert db_path.parent.exists()

    with create_session(db_path) as session:
        session.add(CaseRecord(case_id="CASE-20260624-002", name="helper init"))
        session.commit()
        loaded = session.exec(select(CaseRecord)).one()
        assert loaded.case_id == "CASE-20260624-002"


def test_sqlite_engine_is_configured_for_fastapi_thread_use(tmp_path: Path, monkeypatch):
    captured = {}
    sentinel_engine = object()

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return sentinel_engine

    monkeypatch.setattr(db_session_module, "create_engine", fake_create_engine)

    engine = db_session_module.create_sqlite_engine(tmp_path / "case.db")

    assert engine is sentinel_engine
    assert captured["kwargs"]["connect_args"] == {"check_same_thread": False}


def test_created_at_roundtrip_remains_utc_aware():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        audit = AuditEventRecord(audit_id="AUD-20260624-0002", action_type="case.created")
        assert audit.created_at.tzinfo is not None
        assert audit.created_at.utcoffset().total_seconds() == 0

        session.add(audit)
        session.commit()
        session.expire_all()

        loaded = session.exec(select(AuditEventRecord)).one()
        assert loaded.created_at.tzinfo is not None
        assert loaded.created_at.utcoffset().total_seconds() == 0


def test_durable_investigation_models_roundtrip_with_utc_timestamps():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(SchemaMigrationRecord(version=1, name="durable", checksum="a" * 64))
        session.add(
            InvestigationRunRecord(
                run_id="AGRUN-1",
                case_id="CASE-20260712-001",
                goal="triage",
                status="planning",
                planner_mode="deterministic_test",
            )
        )
        session.add(
            InvestigationStepRecord(
                step_id="AGSTEP-1",
                run_id="AGRUN-1",
                case_id="CASE-20260712-001",
                sequence=1,
                title="Read",
                tool_name="case_status_read",
                tool_version="1",
                arguments_json="{}",
                status="planned",
                idempotency_key="step-key",
            )
        )
        session.add(
            AgentToolCallRecord(
                tool_call_id="AGTC-1",
                run_id="AGRUN-1",
                step_id="AGSTEP-1",
                case_id="CASE-20260712-001",
                attempt_no=1,
                tool_name="case_status_read",
                tool_version="1",
                category="read",
                status="running",
                idempotency_key="step-key",
                input_json="{}",
                input_sha256="b" * 64,
            )
        )
        session.commit()
        session.expire_all()

        loaded = session.exec(select(InvestigationRunRecord)).one()
        assert loaded.max_steps == 10
        assert loaded.created_at.tzinfo is not None
        assert loaded.updated_at.tzinfo is not None


def test_durable_step_sequence_constraint_is_unique_per_run_revision():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        for step_id in ("AGSTEP-1", "AGSTEP-2"):
            session.add(
                InvestigationStepRecord(
                    step_id=step_id,
                    run_id="AGRUN-1",
                    case_id="CASE-1",
                    sequence=1,
                    title=step_id,
                    tool_name="case_status_read",
                    tool_version="1",
                    arguments_json="{}",
                    status="planned",
                    idempotency_key=f"key-{step_id}",
                )
            )
        with pytest.raises(IntegrityError):
            session.commit()


def test_durable_model_declares_all_required_unique_constraints_and_run_indexes():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    inspector = inspect(engine)
    step_uniques = {tuple(item["column_names"]) for item in inspector.get_unique_constraints("investigation_steps")}
    call_uniques = {tuple(item["column_names"]) for item in inspector.get_unique_constraints("agent_tool_calls")}
    run_indexes = {tuple(item["column_names"]) for item in inspector.get_indexes("investigation_runs")}

    assert ("run_id", "plan_revision", "sequence") in step_uniques
    assert ("case_id", "idempotency_key") in step_uniques
    assert ("step_id", "attempt_no") in call_uniques
    assert ("case_id", "status") in run_indexes
    assert ("case_id", "updated_at") in run_indexes
