from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import CreateRuntimeRun
from app.services.cases import create_case_workspace
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.runtime_health import collect_runtime_health


CASE_ID = "CASE-20260722-RUNTIME-HEALTH"


def _runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Runtime health", "TraceUSB Lab")
    return runtime


def test_runtime_health_is_read_only_and_reports_no_runs(tmp_path: Path):
    runtime = _runtime(tmp_path)
    db_path = runtime.case_dir(CASE_ID) / "case.db"
    mtime_before = db_path.stat().st_mtime_ns

    payload = collect_runtime_health(runtime)

    assert payload["schema_version"] == "traceusb.runtime_health.v1"
    assert payload["case_count"] == 1
    assert payload["runtime_run_count"] == 0
    assert payload["active_run_count"] == 0
    assert payload["switch_safe"] is True
    assert payload["recent_runs"] == []
    assert payload["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }
    assert db_path.stat().st_mtime_ns == mtime_before


def test_runtime_health_blocks_switch_for_owned_or_active_run(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Check active Runtime health")
    )
    owner = str(uuid4())
    now = datetime(2026, 7, 22, tzinfo=timezone.utc)
    store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        owner,
        owner_observed_pid=4242,
        now=now - timedelta(minutes=10),
    )

    payload = collect_runtime_health(runtime, observed_at=now)

    assert payload["runtime_run_count"] == 1
    assert payload["active_run_count"] == 1
    assert payload["owned_run_count"] == 1
    assert payload["expired_owner_count"] == 1
    assert payload["switch_safe"] is False
    assert payload["active_runs"] == [
        {
            "case_id": CASE_ID,
            "run_id": run.run_id,
            "status": "planning",
            "lease_expires_at": (now - timedelta(minutes=5)).isoformat(),
        }
    ]
    assert payload["recent_runs"][0]["run_id"] == run.run_id
    assert payload["recent_runs"][0]["error_code"] == "none"


def test_runtime_health_aggregates_terminal_error_code(tmp_path: Path):
    runtime = _runtime(tmp_path)
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Check terminal Runtime health")
    )
    owner = str(uuid4())
    now = datetime(2026, 7, 22, tzinfo=timezone.utc)
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        owner,
        owner_observed_pid=4242,
        now=now,
    )
    store.interrupt_runtime_run(
        CASE_ID,
        run.run_id,
        owner,
        lease.owner_generation,
        error_code="synthetic_health_failure",
        error_detail="Synthetic terminal state.",
        now=now,
    )

    payload = collect_runtime_health(runtime, observed_at=now)

    assert payload["active_run_count"] == 0
    assert payload["owned_run_count"] == 0
    assert payload["switch_safe"] is True
    assert payload["status_counts"] == [{"status": "planning_failed", "count": 1}]
    assert payload["error_code_counts"] == [
        {"error_code": "synthetic_health_failure", "count": 1}
    ]
    assert payload["recent_runs"][0]["status"] == "planning_failed"
