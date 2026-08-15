from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from process_kill_guard import (  # noqa: E402
    ProcessOwnershipError,
    assert_owned_process,
    read_ready_file,
    write_ready_file,
)


def _payload(now: datetime) -> dict[str, object]:
    return {
        "case_id": "CASE-GUARD",
        "run_id": "RUN-GUARD",
        "pid": 4321,
        "parent_pid": 1234,
        "executable": str((Path("C:/TraceUSB/runtime/traceusb-agent-runtime.exe")).resolve()),
        "process_created_at": now.isoformat(),
        "probe_started_at": (now - timedelta(seconds=1)).isoformat(),
        "gateway_port": 43111,
        "mcp_port": 43112,
        "owner_generation": 2,
        "lease_expires_at": (now + timedelta(seconds=30)).isoformat(),
        "completed_prefix": ["call-1"],
    }


def test_ready_file_round_trip_is_atomic_and_case_bound(tmp_path: Path):
    now = datetime.now(timezone.utc)
    path = tmp_path / "ready.json"
    write_ready_file(path, _payload(now))
    identity = read_ready_file(
        path,
        expected_case_id="CASE-GUARD",
        expected_run_id="RUN-GUARD",
        now=now + timedelta(seconds=2),
    )
    assert identity.pid == 4321
    assert identity.completed_prefix == ("call-1",)
    assert not list(tmp_path.glob("*.tmp"))


def test_stale_ready_file_is_rejected(tmp_path: Path):
    now = datetime.now(timezone.utc)
    path = tmp_path / "ready.json"
    payload = _payload(now - timedelta(minutes=5))
    write_ready_file(path, payload)
    with pytest.raises(ProcessOwnershipError, match="stale"):
        read_ready_file(
            path,
            expected_case_id="CASE-GUARD",
            expected_run_id="RUN-GUARD",
            now=now,
            max_age_seconds=60,
        )


def test_duplicate_ready_field_is_rejected(tmp_path: Path):
    now = datetime.now(timezone.utc)
    path = tmp_path / "ready.json"
    payload = _payload(now)
    payload_json = "{" + ",".join(
        [
            '"schema_version":"traceusb.process_ready.v1"',
            '"ready_id":"READY-1"',
            '"case_id":"CASE-GUARD"',
            '"case_id":"CASE-GUARD"',
        ]
        + [f'"{key}":{__import__("json").dumps(value)}' for key, value in payload.items() if key != "case_id"]
    ) + "}"
    path.write_text(payload_json, encoding="utf-8")
    with pytest.raises(ProcessOwnershipError, match="duplicate"):
        read_ready_file(path, expected_case_id="CASE-GUARD", expected_run_id="RUN-GUARD", now=now)


def test_case_and_run_mismatch_fail_closed(tmp_path: Path):
    now = datetime.now(timezone.utc)
    path = tmp_path / "ready.json"
    write_ready_file(path, _payload(now))
    with pytest.raises(ProcessOwnershipError, match="Case"):
        read_ready_file(path, expected_case_id="CASE-OTHER", expected_run_id="RUN-GUARD", now=now)


def test_executable_and_parent_fences_reject_wrong_process(tmp_path: Path):
    now = datetime.now(timezone.utc)
    path = tmp_path / "ready.json"
    write_ready_file(path, _payload(now))
    identity = read_ready_file(path, expected_case_id="CASE-GUARD", expected_run_id="RUN-GUARD", now=now)
    with pytest.raises(ProcessOwnershipError, match="executable"):
        assert_owned_process(
            identity,
            expected_executable=Path("C:/TraceUSB/runtime/other.exe"),
            expected_parent_pid=1234,
            fixture_started_at=now - timedelta(seconds=1),
            now=now,
        )
    with pytest.raises(ProcessOwnershipError, match="parent"):
        assert_owned_process(
            identity,
            expected_executable=identity.executable,
            expected_parent_pid=9999,
            fixture_started_at=now - timedelta(seconds=1),
            now=now,
        )


def test_process_created_before_fixture_is_rejected(tmp_path: Path):
    now = datetime.now(timezone.utc)
    path = tmp_path / "ready.json"
    write_ready_file(path, _payload(now))
    identity = read_ready_file(path, expected_case_id="CASE-GUARD", expected_run_id="RUN-GUARD", now=now)
    with pytest.raises(ProcessOwnershipError, match="predates"):
        assert_owned_process(
            identity,
            expected_executable=identity.executable,
            expected_parent_pid=1234,
            fixture_started_at=now + timedelta(seconds=1),
            now=now,
        )
