import hashlib
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import select

from app.db.models import AuditEventRecord, CaseRecord, EvidenceRecord
from app.db.session import create_session
from app.core.paths import RuntimePaths
import app.services.audit as audit_service
from app.services.audit import append_audit_event
from app.services.cases import create_case_workspace, safe_case_dir
from app.services.evidence import import_file_as_evidence


def test_create_case_workspace_creates_standard_directories(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)

    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")

    assert case.case_id == "CASE-20260624-001"
    assert case.name == "Demo Case"
    assert case.customer_name == "Demo Customer"
    assert case.case_dir_abs == tmp_path.resolve() / "cases" / "CASE-20260624-001"
    assert case.case_dir_rel == "cases/CASE-20260624-001"

    for rel_path in (
        "evidence/raw",
        "evidence/commands",
        "imports",
        "reports",
        "exports/audit",
        "tasks",
        "graph",
        "ai_notes",
    ):
        assert (case.case_dir_abs / rel_path).is_dir()


def test_create_case_workspace_persists_case_and_audit_event_to_sqlite(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)

    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")

    db_path = case.case_dir_abs / "case.db"
    assert db_path.exists()
    with create_session(db_path) as session:
        case_record = session.get(CaseRecord, case.case_id)
        assert case_record is not None
        assert case_record.name == "Demo Case"
        assert case_record.customer_name == "Demo Customer"
        assert case_record.case_dir_abs == str(case.case_dir_abs)
        assert case_record.case_dir_rel == "cases/CASE-20260624-001"
        assert case_record.status == "active"

        audit = session.exec(select(AuditEventRecord)).one()
        assert audit.case_id == case.case_id
        assert audit.action_type == "case.created"
        assert audit.target == case.case_id
        assert "Demo Customer" in audit.details_json


def test_import_file_as_evidence_copies_file_and_records_paths(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    source = tmp_path / "source.log"
    source.write_text("hello evidence", encoding="utf-8")

    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")
    evidence = import_file_as_evidence(runtime, case.case_id, source, "bulletin", sequence=1)

    assert evidence.evidence_id == "EV-20260624-0001"
    assert Path(evidence.stored_abs_path).exists()
    assert (
        evidence.stored_rel_path
        == "cases/CASE-20260624-001/evidence/raw/EV-20260624-0001-source.log"
    )
    assert evidence.sha256


def test_import_file_as_evidence_persists_evidence_and_audit_event_to_sqlite(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    source = tmp_path / "source.log"
    source.write_text("account=alice; password=secret-token", encoding="utf-8")
    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")

    evidence = import_file_as_evidence(runtime, case.case_id, source, "bulletin", sequence=1)

    with create_session(case.case_dir_abs / "case.db") as session:
        evidence_record = session.get(EvidenceRecord, evidence.evidence_id)
        assert evidence_record is not None
        assert evidence_record.case_id == case.case_id
        assert evidence_record.source_type == "bulletin"
        assert evidence_record.original_filename == "source.log"
        assert evidence_record.stored_abs_path == evidence.stored_abs_path
        assert evidence_record.stored_rel_path == evidence.stored_rel_path
        assert evidence_record.sha256 == evidence.sha256
        assert evidence_record.size == evidence.size
        assert evidence_record.parser_status == "pending"
        notes = json.loads(evidence_record.notes)
        assert notes["source_abs_path"] == str(source.resolve())
        assert notes["imported_at"] == evidence.imported_at

        audits = session.exec(select(AuditEventRecord).where(AuditEventRecord.action_type == "evidence.imported")).all()
        assert len(audits) == 1
        assert audits[0].case_id == case.case_id
        assert audits[0].target == evidence.evidence_id
        audit_details = json.loads(audits[0].details_json)
        assert audit_details["source_abs_path"] == evidence.source_abs_path
        assert audit_details["stored_abs_path"] == evidence.stored_abs_path


def test_import_file_as_evidence_refuses_to_overwrite_existing_evidence(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    source = tmp_path / "source.log"
    source.write_text("original evidence", encoding="utf-8")
    create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")
    first = import_file_as_evidence(runtime, "CASE-20260624-001", source, "bulletin", sequence=1)
    stored_path = Path(first.stored_abs_path)

    source.write_text("changed evidence", encoding="utf-8")

    with pytest.raises(FileExistsError):
        import_file_as_evidence(runtime, "CASE-20260624-001", source, "bulletin", sequence=1)

    assert stored_path.read_text(encoding="utf-8") == "original evidence"


def test_import_file_as_evidence_records_hash_and_size(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    source = tmp_path / "firewall.log"
    source.write_bytes(b"line 1\nline 2\n")
    create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")

    evidence = import_file_as_evidence(runtime, "CASE-20260624-001", source, "firewall_log", sequence=2)

    stored_path = Path(evidence.stored_abs_path)
    assert stored_path.read_bytes() == b"line 1\nline 2\n"
    assert evidence.original_filename == "firewall.log"
    assert evidence.source_type == "firewall_log"
    assert evidence.case_id == "CASE-20260624-001"
    assert evidence.size == len(b"line 1\nline 2\n")
    assert evidence.sha256 == hashlib.sha256(stored_path.read_bytes()).hexdigest()


def test_import_file_as_evidence_records_source_paths_and_import_time(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    source = tmp_path / "imports" / "bulletin.txt"
    source.parent.mkdir()
    source.write_text("account=alice; password=secret-token", encoding="utf-8")
    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")

    evidence = import_file_as_evidence(runtime, case.case_id, source, "bulletin", sequence=3)

    assert evidence.source_abs_path == str(source.resolve())
    assert evidence.source_rel_path == "imports/bulletin.txt"
    assert datetime.fromisoformat(evidence.imported_at).tzinfo is not None

    audit_event = json.loads((case.case_dir_abs / "audit.log").read_text(encoding="utf-8").splitlines()[-1])
    assert audit_event["details"]["source_abs_path"] == evidence.source_abs_path
    assert audit_event["details"]["source_rel_path"] == evidence.source_rel_path
    assert audit_event["details"]["imported_at"] == evidence.imported_at


def test_import_file_as_evidence_sets_external_source_rel_path_to_none(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path / "traceusb")
    source = tmp_path / "external.log"
    source.write_text("external evidence", encoding="utf-8")
    create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")

    evidence = import_file_as_evidence(runtime, "CASE-20260624-001", source, "external", sequence=4)

    assert evidence.source_abs_path == str(source.resolve())
    assert evidence.source_rel_path is None


def test_create_case_workspace_rejects_unsafe_case_id_before_writing(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)

    with pytest.raises(ValueError):
        create_case_workspace(runtime, "../BAD", "Bad Case", "Demo Customer")

    assert not (tmp_path / "BAD").exists()
    assert not (tmp_path / "cases").exists()


def test_create_case_workspace_rejects_invalid_case_date_before_writing(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)

    with pytest.raises(ValueError):
        create_case_workspace(runtime, "CASE-20261340-001", "Bad Date", "Demo Customer")

    assert not (tmp_path / "cases").exists()


def test_create_case_workspace_rejects_case_dir_outside_home_before_writing(tmp_path, monkeypatch):
    runtime = RuntimePaths.from_home(tmp_path / "traceusb")
    outside_case_dir = tmp_path / "outside-home" / "CASE-20260624-001"

    def fake_case_dir(self, case_id):
        return outside_case_dir

    monkeypatch.setattr(RuntimePaths, "case_dir", fake_case_dir)

    with pytest.raises(ValueError):
        create_case_workspace(runtime, "CASE-20260624-001", "Escaped Case", "Demo Customer")

    assert not outside_case_dir.exists()
    assert not runtime.cases_root.exists()


def test_safe_case_dir_rejects_alias_to_another_case_and_allows_canonical_target(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    canonical = create_case_workspace(
        runtime,
        "CASE-20260624-canonical",
        "Canonical Case",
        "Demo Customer",
    )
    alias_case_id = "CASE-20260624-alias"
    alias_path = runtime.case_dir(alias_case_id)

    _create_directory_alias(alias_path, canonical.case_dir_abs)

    assert safe_case_dir(runtime, canonical.case_id) == canonical.case_dir_abs
    with pytest.raises(ValueError, match="alias"):
        safe_case_dir(runtime, alias_case_id)


def _create_directory_alias(alias_path: Path, target_path: Path) -> None:
    if os.name == "nt":
        result = subprocess.run(
            [
                "cmd.exe",
                "/d",
                "/c",
                "mklink",
                "/J",
                str(alias_path),
                str(target_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            return

    try:
        alias_path.symlink_to(target_path, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Directory alias creation is unavailable: {exc}")


def test_import_file_as_evidence_rejects_unsafe_case_id_before_writing(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    source = tmp_path / "source.log"
    source.write_text("hello evidence", encoding="utf-8")

    with pytest.raises(ValueError):
        import_file_as_evidence(runtime, "../BAD", source, "bulletin", sequence=1)

    assert not (tmp_path / "BAD").exists()
    assert not (tmp_path / "cases").exists()


def test_import_file_as_evidence_rejects_case_dir_outside_home_before_writing(tmp_path, monkeypatch):
    runtime = RuntimePaths.from_home(tmp_path / "traceusb")
    source = tmp_path / "source.log"
    source.write_text("hello evidence", encoding="utf-8")
    outside_case_dir = tmp_path / "outside-home" / "CASE-20260624-001"

    def fake_case_dir(self, case_id):
        return outside_case_dir

    monkeypatch.setattr(RuntimePaths, "case_dir", fake_case_dir)

    with pytest.raises(ValueError):
        import_file_as_evidence(runtime, "CASE-20260624-001", source, "bulletin", sequence=1)

    assert not outside_case_dir.exists()
    assert not runtime.cases_root.exists()


@pytest.mark.parametrize("case_id", ["CASE-NODATE-001", "CASE-20261340-001"])
def test_import_file_as_evidence_rejects_missing_or_invalid_case_date(tmp_path, case_id):
    runtime = RuntimePaths.from_home(tmp_path)
    source = tmp_path / "source.log"
    source.write_text("hello evidence", encoding="utf-8")

    with pytest.raises(ValueError):
        import_file_as_evidence(runtime, case_id, source, "bulletin", sequence=1)

    assert not (tmp_path / "cases").exists()


def test_import_file_as_evidence_missing_source_raises_before_creating_case_dirs(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)

    with pytest.raises(FileNotFoundError):
        import_file_as_evidence(runtime, "CASE-20260624-001", tmp_path / "missing.log", "bulletin", sequence=1)

    assert not (tmp_path / "cases").exists()


def test_import_file_as_evidence_directory_source_raises_before_creating_raw_dir(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    source_dir = tmp_path / "source-dir"
    source_dir.mkdir()

    with pytest.raises(IsADirectoryError):
        import_file_as_evidence(runtime, "CASE-20260624-001", source_dir, "bulletin", sequence=1)

    assert not (tmp_path / "cases").exists()


def test_append_audit_event_appends_json_line_without_redacting_details(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")
    details = {
        "evidence_id": "EV-20260624-0001",
        "raw_output": "account=alice; password=secret-token",
        "备注": "包含中文和 secret-token",
        "nested": {
            "headers": {
                "Authorization": "Bearer secret-token",
            },
        },
    }

    append_audit_event(case.case_dir_abs, "evidence.imported", details)

    audit_path = case.case_dir_abs / "audit.log"
    lines = audit_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 1

    event = json.loads(lines[-1])
    assert datetime.fromisoformat(event["time"]).tzinfo is not None
    assert event["action_type"] == "evidence.imported"
    assert event["details"] == details
    assert "secret-token" in lines[-1]
    assert "包含中文" in lines[-1]
    assert "\\u5305\\u542b\\u4e2d\\u6587" not in lines[-1]
    assert "\\u5907\\u6ce8" not in lines[-1]


def test_append_audit_event_raises_db_failure_after_writing_audit_log(tmp_path, monkeypatch):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")
    details = {
        "case_id": case.case_id,
        "evidence_id": "EV-20260624-0001",
        "raw_output": "account=alice; password=secret-token",
    }

    class BrokenSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def add(self, record):
            self.record = record

        def commit(self):
            raise SQLAlchemyError("simulated audit db failure")

    monkeypatch.setattr(audit_service, "create_session", lambda db_path: BrokenSession())

    with pytest.raises(SQLAlchemyError, match="simulated audit db failure"):
        append_audit_event(case.case_dir_abs, "evidence.imported", details)

    lines = (case.case_dir_abs / "audit.log").read_text(encoding="utf-8").splitlines()
    event = json.loads(lines[-1])
    assert event["action_type"] == "evidence.imported"
    assert event["details"] == details
    assert "secret-token" in lines[-1]


def test_append_audit_event_requires_existing_case_dir(tmp_path):
    with pytest.raises(FileNotFoundError):
        append_audit_event(tmp_path / "missing-case", "evidence.imported", {"raw": "secret-token"})

    assert not (tmp_path / "missing-case").exists()
