import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Event

import pytest
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord
from app.db.session import create_session
import app.services.audit as audit_service
from app.services.audit import (
    AuditMirrorConflict,
    AuditMirrorRecordNotFound,
    append_audit_event,
    mirror_existing_audit_event,
)
from app.services.cases import create_case_workspace


AUDIT_ID = "AUD-AGTURN-111111111111111111111111"
AUDIT_TIME = datetime(2026, 7, 16, 8, 30, tzinfo=timezone.utc)


def _case_with_durable_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260716-audit-mirror",
        "Audit mirror test",
        "Test customer",
    )
    details = {
        "case_id": case.case_id,
        "run_id": "RUN-11111111111111111111111111111111",
        "status": "completed",
        "summary": "终态审计",
    }
    with create_session(case.case_dir_abs / "case.db") as session:
        session.add(
            AuditEventRecord(
                audit_id=AUDIT_ID,
                case_id=case.case_id,
                action_type="agent.runtime.turn.finalized",
                target=details["run_id"],
                details_json=json.dumps(
                    details,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                created_at=AUDIT_TIME,
            )
        )
        session.commit()
    return case, details


def _audit_rows(case_dir):
    with create_session(case_dir / "case.db") as session:
        return list(session.exec(select(AuditEventRecord)).all())


def _mirrored_events(case_dir):
    return [
        json.loads(line)
        for line in (case_dir / "audit.log").read_text(encoding="utf-8").splitlines()
        if json.loads(line).get("audit_id") == AUDIT_ID
    ]


def test_mirror_existing_audit_appends_canonical_line_without_new_db_audit(tmp_path):
    case, details = _case_with_durable_audit(tmp_path)
    before = _audit_rows(case.case_dir_abs)

    result = mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID)

    assert result == AUDIT_ID
    assert [row.audit_id for row in _audit_rows(case.case_dir_abs)] == [
        row.audit_id for row in before
    ]
    assert _mirrored_events(case.case_dir_abs) == [
        {
            "audit_id": AUDIT_ID,
            "time": AUDIT_TIME.isoformat(),
            "action_type": "agent.runtime.turn.finalized",
            "target": details["run_id"],
            "details": details,
        }
    ]
    target_line = next(
        line
        for line in (case.case_dir_abs / "audit.log")
        .read_text(encoding="utf-8")
        .splitlines()
        if json.loads(line).get("audit_id") == AUDIT_ID
    )
    assert target_line == json.dumps(
        _mirrored_events(case.case_dir_abs)[0],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def test_mirror_existing_audit_exact_replay_is_noop(tmp_path):
    case, _ = _case_with_durable_audit(tmp_path)
    mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID)
    audit_path = case.case_dir_abs / "audit.log"
    first_bytes = audit_path.read_bytes()

    mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID)

    assert audit_path.read_bytes() == first_bytes
    assert len(_mirrored_events(case.case_dir_abs)) == 1


def test_mirror_existing_audit_conflict_fails_closed_without_secret_in_error(tmp_path):
    case, details = _case_with_durable_audit(tmp_path)
    audit_path = case.case_dir_abs / "audit.log"
    secret = "sensitive-value-must-not-enter-error"
    conflicting = {
        "audit_id": AUDIT_ID,
        "time": AUDIT_TIME.isoformat(),
        "action_type": "agent.runtime.turn.finalized",
        "target": details["run_id"],
        "details": {"conflicting_secret": secret},
    }
    with audit_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(conflicting, ensure_ascii=False, sort_keys=True))
        handle.write("\n")
    before = audit_path.read_bytes()

    with pytest.raises(AuditMirrorConflict) as caught:
        mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID)

    assert secret not in str(caught.value)
    assert audit_path.read_bytes() == before
    assert len(_audit_rows(case.case_dir_abs)) == 2


def test_mirror_existing_audit_retry_after_post_append_failure_does_not_duplicate(
    tmp_path,
    monkeypatch,
):
    case, _ = _case_with_durable_audit(tmp_path)
    real_fsync = os.fsync
    calls = 0

    def fsync_then_fail_once(file_descriptor):
        nonlocal calls
        calls += 1
        real_fsync(file_descriptor)
        if calls == 1:
            raise OSError("simulated post-append failure")

    monkeypatch.setattr(audit_service.os, "fsync", fsync_then_fail_once)

    with pytest.raises(OSError, match="simulated post-append failure"):
        mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID)
    assert len(_mirrored_events(case.case_dir_abs)) == 1

    mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID)

    assert len(_mirrored_events(case.case_dir_abs)) == 1
    assert len(_audit_rows(case.case_dir_abs)) == 2


def test_mirror_existing_audit_concurrent_calls_append_once(tmp_path):
    case, _ = _case_with_durable_audit(tmp_path)

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(
            executor.map(
                lambda _: mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID),
                range(16),
            )
        )

    assert results == [AUDIT_ID] * 16
    assert len(_mirrored_events(case.case_dir_abs)) == 1
    assert len(_audit_rows(case.case_dir_abs)) == 2


def test_regular_append_and_terminal_mirror_share_atomic_jsonl_writer(
    tmp_path,
    monkeypatch,
):
    case, _ = _case_with_durable_audit(tmp_path)
    real_path_open = Path.open
    regular_write_started = Event()
    mirror_started = Event()
    mirror_done = Event()
    mirror_finished_while_regular_write_open = Event()
    write_batches: list[list[str]] = []

    class CoordinatedAuditFile:
        def __init__(self, handle, writes):
            self._handle = handle
            self._writes = writes

        def __enter__(self):
            self._handle.__enter__()
            return self

        def __exit__(self, exc_type, exc, traceback):
            return self._handle.__exit__(exc_type, exc, traceback)

        def __getattr__(self, name):
            return getattr(self._handle, name)

        def write(self, value):
            self._writes.append(value)
            written = self._handle.write(value)
            self._handle.flush()
            if '"action_type": "concurrent.regular"' in value:
                regular_write_started.set()
                if not mirror_started.wait(timeout=2):
                    raise AssertionError("terminal mirror did not start")
                if mirror_done.wait(timeout=1):
                    mirror_finished_while_regular_write_open.set()
            return written

    def coordinated_open(path, *args, **kwargs):
        handle = real_path_open(path, *args, **kwargs)
        mode = args[0] if args else kwargs.get("mode", "r")
        if path.name == "audit.log" and "a" in mode:
            writes: list[str] = []
            write_batches.append(writes)
            return CoordinatedAuditFile(handle, writes)
        return handle

    def run_terminal_mirror():
        mirror_started.set()
        try:
            return mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID)
        finally:
            mirror_done.set()

    monkeypatch.setattr(Path, "open", coordinated_open)
    with ThreadPoolExecutor(max_workers=2) as executor:
        regular_future = executor.submit(
            append_audit_event,
            case.case_dir_abs,
            "concurrent.regular",
            {"case_id": case.case_id, "sequence": 1},
        )
        assert regular_write_started.wait(timeout=2)
        mirror_future = executor.submit(run_terminal_mirror)
        regular_audit_id = regular_future.result(timeout=5)
        assert mirror_future.result(timeout=5) == AUDIT_ID

    assert regular_audit_id is not None
    assert not mirror_finished_while_regular_write_open.is_set()
    regular_batches = [
        batch
        for batch in write_batches
        if any('"action_type": "concurrent.regular"' in value for value in batch)
    ]
    terminal_batches = [
        batch for batch in write_batches if any(AUDIT_ID in value for value in batch)
    ]
    assert len(regular_batches) == 1
    assert len(terminal_batches) == 1
    assert len(regular_batches[0]) == 1
    assert len(terminal_batches[0]) == 1
    assert regular_batches[0][0].endswith("\n")
    assert terminal_batches[0][0].endswith("\n")

    events = [
        json.loads(line)
        for line in (case.case_dir_abs / "audit.log")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert sum(event.get("audit_id") == AUDIT_ID for event in events) == 1
    assert sum(event.get("action_type") == "concurrent.regular" for event in events) == 1


def test_mirror_existing_audit_rejects_exact_event_without_final_newline(tmp_path):
    case, _ = _case_with_durable_audit(tmp_path)
    mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID)
    audit_path = case.case_dir_abs / "audit.log"
    complete_bytes = audit_path.read_bytes()
    assert complete_bytes.endswith(b"\n")
    audit_path.write_bytes(complete_bytes[:-1])
    incomplete_bytes = audit_path.read_bytes()

    with pytest.raises(AuditMirrorConflict, match="JSONL"):
        mirror_existing_audit_event(case.case_dir_abs, AUDIT_ID)

    assert audit_path.read_bytes() == incomplete_bytes
    assert len(_audit_rows(case.case_dir_abs)) == 2


def test_mirror_existing_audit_missing_record_does_not_touch_log(tmp_path):
    case, _ = _case_with_durable_audit(tmp_path)
    audit_path = case.case_dir_abs / "audit.log"
    before = audit_path.read_bytes()

    with pytest.raises(AuditMirrorRecordNotFound):
        mirror_existing_audit_event(case.case_dir_abs, "AUD-missing")

    assert audit_path.read_bytes() == before
    assert len(_audit_rows(case.case_dir_abs)) == 2
