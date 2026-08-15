import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, BrokenBarrierError

import pytest

from app.core.paths import RuntimePaths
from app.db.init_db import init_db
from app.db.migrations import runner
from app.db.migrations.registry import CURRENT_SCHEMA_VERSION, MIGRATIONS
from app.db.migrations.runner import (
    CaseDatabaseBusy,
    CaseMigrationFailed,
    MigrationChecksumMismatch,
    ensure_case_schema,
    get_case_schema_version,
    initialize_current_schema,
)


PHASE0_TABLES = {
    "cases": """CREATE TABLE cases (case_id TEXT PRIMARY KEY, name TEXT NOT NULL, customer_name TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active', case_dir_abs TEXT NOT NULL DEFAULT '', case_dir_rel TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    "evidence": """CREATE TABLE evidence (evidence_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, source_type TEXT NOT NULL, original_filename TEXT NOT NULL, stored_abs_path TEXT NOT NULL, stored_rel_path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, parser_status TEXT NOT NULL DEFAULT 'pending', related_task_id TEXT, related_command_id TEXT, created_at TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '')""",
    "commands": """CREATE TABLE commands (command_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, command_text TEXT NOT NULL, generated_by TEXT NOT NULL DEFAULT 'ai_direct_command', shell_type TEXT NOT NULL DEFAULT 'powershell')""",
    "tasks": """CREATE TABLE tasks (task_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ready', source TEXT NOT NULL DEFAULT 'manual', source_ref TEXT NOT NULL DEFAULT '')""",
    "graph_nodes": """CREATE TABLE graph_nodes (node_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, node_type TEXT NOT NULL, label TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', properties_json TEXT NOT NULL DEFAULT '{}')""",
    "graph_edges": """CREATE TABLE graph_edges (edge_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, source_node_id TEXT NOT NULL, target_node_id TEXT NOT NULL, edge_type TEXT NOT NULL, evidence_id TEXT)""",
    "audit_events": """CREATE TABLE audit_events (audit_id TEXT PRIMARY KEY, case_id TEXT, action_type TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', details_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL)""",
}

DURABLE_TABLES = (
    "schema_migrations",
    "investigation_runs",
    "investigation_steps",
    "agent_tool_calls",
    "staged_attachments",
    "agent_confirmations",
    "action_approvals",
    "cloud_evidence_authorizations",
    "cloud_evidence_transfers",
)
V1_CHECKSUM = "6f50708cb82c21d4b0ab6ada0349d586112047fae9202a10d3c7a4ff63a8f3fd"
V1_COLUMNS = {
    "investigation_runs": (
        "run_id",
        "case_id",
        "goal",
        "status",
        "planner_mode",
        "fallback_reason",
        "bootstrap_refs_json",
        "plan_revision",
        "max_steps",
        "completed_step_count",
        "owner_instance_id",
        "lease_expires_at",
        "created_at",
        "updated_at",
        "started_at",
        "finished_at",
        "error_code",
        "error_detail",
    ),
    "investigation_steps": (
        "step_id",
        "run_id",
        "case_id",
        "plan_revision",
        "sequence",
        "title",
        "tool_name",
        "tool_version",
        "arguments_json",
        "depends_on_json",
        "status",
        "idempotency_key",
        "result_summary",
        "error_code",
        "error_detail",
        "created_at",
        "updated_at",
        "started_at",
        "finished_at",
    ),
    "agent_tool_calls": (
        "tool_call_id",
        "run_id",
        "step_id",
        "case_id",
        "attempt_no",
        "tool_name",
        "tool_version",
        "category",
        "status",
        "idempotency_key",
        "input_json",
        "input_sha256",
        "result_summary_json",
        "evidence_refs_json",
        "artifact_refs_json",
        "audit_refs_json",
        "side_effects_json",
        "evidence_gate_status",
        "started_at",
        "finished_at",
        "error_code",
        "error_detail",
    ),
}


def make_phase0_case(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case_id = "CASE-20260712-MIGRATION"
    case_dir = runtime.case_dir(case_id)
    case_dir.mkdir(parents=True)
    db_path = case_dir / "case.db"
    now = "2026-07-12T00:00:00+00:00"
    with sqlite3.connect(db_path) as connection:
        for statement in PHASE0_TABLES.values():
            connection.execute(statement)
        connection.execute("INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (case_id, "Phase 0", "Demo", "active", str(case_dir), f"cases/{case_id}", now, now))
        connection.execute("INSERT INTO evidence VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", ("EV-1", case_id, "bulletin", "a.txt", "A:/a.txt", "cases/a.txt", "a" * 64, 1, "parsed", None, None, now, "original"))
        connection.execute("INSERT INTO commands VALUES (?, ?, ?, ?, ?)", ("CMD-1", case_id, "hostname", "ai_direct_command", "powershell"))
        connection.execute("INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?)", ("TASK-1", case_id, "Phase 0 task", "ready", "manual", ""))
        connection.execute("INSERT INTO graph_nodes VALUES (?, ?, ?, ?, ?, ?)", ("NODE-1", case_id, "EvidenceNode", "Phase 0 node", "active", "{}"))
        connection.execute("INSERT INTO graph_edges VALUES (?, ?, ?, ?, ?, ?)", ("EDGE-1", case_id, "NODE-1", "NODE-1", "self", "EV-1"))
        connection.execute("INSERT INTO audit_events VALUES (?, ?, ?, ?, ?, ?)", ("AUD-OLD", case_id, "case.created", case_id, "{}", now))
    return runtime, case_id, read_phase0_rows(runtime, case_id)


def make_v1_case(tmp_path: Path):
    runtime, case_id, phase0_rows = make_phase0_case(tmp_path)
    db_path = runtime.case_dir(case_id) / "case.db"
    migration = MIGRATIONS[0]
    assert (migration.version, migration.name, migration.checksum) == (
        1,
        "durable_investigation_run_core",
        V1_CHECKSUM,
    )
    now = "2026-07-12T01:00:00+00:00"
    with sqlite3.connect(db_path) as connection:
        runner.apply_migration(connection, migration)
        connection.execute(
            "INSERT INTO schema_migrations (version, name, checksum, applied_at) VALUES (?, ?, ?, ?)",
            (migration.version, migration.name, migration.checksum, now),
        )
        connection.execute(
            """INSERT INTO investigation_runs (
                run_id, case_id, goal, status, planner_mode, fallback_reason,
                bootstrap_refs_json, plan_revision, max_steps, completed_step_count,
                owner_instance_id, lease_expires_at, created_at, updated_at,
                started_at, finished_at, error_code, error_detail
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "RUN-V1",
                case_id,
                "Preserve V1 run",
                "running",
                "deterministic_fallback",
                "legacy fixture",
                '["EV-1"]',
                1,
                10,
                0,
                "legacy-owner",
                "2026-07-12T01:05:00+00:00",
                now,
                now,
                now,
                None,
                "",
                "",
            ),
        )
        connection.execute(
            """INSERT INTO investigation_steps (
                step_id, run_id, case_id, plan_revision, sequence, title,
                tool_name, tool_version, arguments_json, depends_on_json, status,
                idempotency_key, result_summary, error_code, error_detail,
                created_at, updated_at, started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "STEP-V1",
                "RUN-V1",
                case_id,
                1,
                1,
                "Preserve V1 step",
                "case_status_read",
                "1.0.0",
                "{}",
                "[]",
                "running",
                "legacy-step",
                "",
                "",
                "",
                now,
                now,
                now,
                None,
            ),
        )
        connection.execute(
            """INSERT INTO agent_tool_calls (
                tool_call_id, run_id, step_id, case_id, attempt_no, tool_name,
                tool_version, category, status, idempotency_key, input_json,
                input_sha256, result_summary_json, evidence_refs_json,
                artifact_refs_json, audit_refs_json, side_effects_json,
                evidence_gate_status, started_at, finished_at, error_code, error_detail
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "CALL-V1",
                "RUN-V1",
                "STEP-V1",
                case_id,
                1,
                "case_status_read",
                "1.0.0",
                "read",
                "running",
                "legacy-call",
                "{}",
                "0" * 64,
                "{}",
                "[]",
                "[]",
                "[]",
                "{}",
                "not_applicable",
                now,
                None,
                "",
                "",
            ),
        )
    return runtime, case_id, phase0_rows, read_v1_durable_rows(db_path)


def read_phase0_rows(runtime: RuntimePaths, case_id: str) -> dict[str, list[tuple]]:
    with sqlite3.connect(runtime.case_dir(case_id) / "case.db") as connection:
        rows = {table: connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall() for table in PHASE0_TABLES}
    rows["audit_events"] = [row for row in rows["audit_events"] if row[0] == "AUD-OLD"]
    return rows


def read_v1_durable_rows(db_path: Path) -> dict[str, list[tuple]]:
    with sqlite3.connect(db_path) as connection:
        return {
            table: connection.execute(
                f"SELECT {', '.join(columns)} FROM {table} ORDER BY 1"
            ).fetchall()
            for table, columns in V1_COLUMNS.items()
        }


def table_names(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as connection:
        return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def durable_schema_signature(db_path: Path) -> dict[str, dict[str, tuple]]:
    def affinity(declared_type: str) -> str:
        value = declared_type.upper()
        if "INT" in value:
            return "INTEGER"
        if any(token in value for token in ("CHAR", "CLOB", "TEXT")):
            return "TEXT"
        if any(token in value for token in ("REAL", "FLOA", "DOUB")):
            return "REAL"
        return "BLOB"

    signature = {}
    with sqlite3.connect(db_path) as connection:
        for table in DURABLE_TABLES:
            columns = tuple(
                (name, affinity(declared_type), not_null, primary_key, default)
                for _, name, declared_type, not_null, default, primary_key
                in connection.execute(f"PRAGMA table_info({table})")
            )
            indexes = []
            for _, index_name, unique, _, partial in connection.execute(f"PRAGMA index_list({table})"):
                index_columns = tuple(row[2] for row in connection.execute(f'PRAGMA index_info("{index_name}")'))
                index_sql_row = connection.execute(
                    "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?",
                    (index_name,),
                ).fetchone()
                index_sql = " ".join(index_sql_row[0].split()) if index_sql_row and index_sql_row[0] else ""
                where_clause = index_sql.partition(" WHERE ")[2]
                indexes.append((unique, index_columns, partial, where_clause))
            signature[table] = {"columns": columns, "indexes": tuple(sorted(indexes))}
    return signature


def index_sql(db_path: Path, index_name: str) -> str:
    with sqlite3.connect(db_path) as connection:
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?",
            (index_name,),
        ).fetchone()
    assert row is not None and row[0]
    return " ".join(row[0].split())


def migration_audit_rows(runtime: RuntimePaths, case_id: str) -> list[tuple[str, str]]:
    with sqlite3.connect(runtime.case_dir(case_id) / "case.db") as connection:
        return connection.execute("SELECT audit_id, details_json FROM audit_events WHERE action_type = 'case.schema_migrated' ORDER BY audit_id").fetchall()


def diagnostics(runtime: RuntimePaths, case_id: str) -> list[dict]:
    directory = runtime.case_dir(case_id) / "logs" / "migrations"
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(directory.glob("*.json"))]


def test_v0_case_migrates_to_current_without_changing_phase0_rows(tmp_path):
    runtime, case_id, before = make_phase0_case(tmp_path)
    result = ensure_case_schema(runtime, case_id)
    assert result.source_version == 0
    assert result.target_version == CURRENT_SCHEMA_VERSION
    assert result.applied_versions == [1, 2, 3, 4, 5, 6]
    assert read_phase0_rows(runtime, case_id) == before
    assert get_case_schema_version(runtime.case_dir(case_id) / "case.db") == CURRENT_SCHEMA_VERSION
    assert table_names(runtime.case_dir(case_id) / "case.db") - set(PHASE0_TABLES) == set(DURABLE_TABLES)


def test_real_v1_case_migrates_to_current_and_preserves_existing_rows(tmp_path):
    runtime, case_id, phase0_before, durable_before = make_v1_case(tmp_path)
    db_path = runtime.case_dir(case_id) / "case.db"

    result = ensure_case_schema(runtime, case_id)

    assert result.source_version == 1
    assert result.target_version == CURRENT_SCHEMA_VERSION
    assert result.applied_versions == [2, 3, 4, 5, 6]
    assert get_case_schema_version(db_path) == CURRENT_SCHEMA_VERSION
    assert read_phase0_rows(runtime, case_id) == phase0_before
    assert read_v1_durable_rows(db_path) == durable_before
    with sqlite3.connect(db_path) as connection:
        run_v2 = connection.execute(
            """SELECT runtime_thread_id, runtime_turn_id, owner_generation,
                      owner_observed_pid, terminal_artifact_rel_path,
                      terminal_artifact_sha256, terminal_audit_id
               FROM investigation_runs WHERE run_id = 'RUN-V1'"""
        ).fetchone()
        step_v2 = connection.execute(
            "SELECT runtime_call_id FROM investigation_steps WHERE step_id = 'STEP-V1'"
        ).fetchone()
        call_v2 = connection.execute(
            """SELECT outcome_json, owner_instance_id, owner_generation
               FROM agent_tool_calls WHERE tool_call_id = 'CALL-V1'"""
        ).fetchone()
    assert run_v2 == ("", "", 0, None, "", "", "")
    assert step_v2 == ("",)
    assert call_v2 == ("{}", "", 0)
    backup_path = runtime.abs_from_rel(result.backup_rel_path)
    assert get_case_schema_version(backup_path) == 1
    assert read_v1_durable_rows(backup_path) == durable_before


def test_migration_is_idempotent_and_does_not_duplicate_audit(tmp_path):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    first = ensure_case_schema(runtime, case_id)
    second = ensure_case_schema(runtime, case_id)
    assert first.applied_versions == [1, 2, 3, 4, 5, 6]
    assert second.applied_versions == []
    assert [row[0] for row in migration_audit_rows(runtime, case_id)] == [first.audit_id]
    mirrored = [json.loads(line) for line in (runtime.case_dir(case_id) / "audit.log").read_text(encoding="utf-8").splitlines()]
    assert [event["audit_id"] for event in mirrored] == [first.audit_id]


def test_migration_failure_rolls_back_and_preserves_backup_and_diagnostic(tmp_path, monkeypatch):
    runtime, case_id, before = make_phase0_case(tmp_path)

    def raise_sql_failure(*_args):
        raise sqlite3.OperationalError("MiniMax_API_KEY=must-never-leak; invalid SQL secret")

    monkeypatch.setattr(runner, "apply_migration", raise_sql_failure)
    with pytest.raises(CaseMigrationFailed) as exc_info:
        ensure_case_schema(runtime, case_id)
    error = exc_info.value
    assert error.code == "case_db_migration_failed"
    assert get_case_schema_version(runtime.case_dir(case_id) / "case.db") == 0
    assert read_phase0_rows(runtime, case_id) == before
    assert error.backup_path is not None and error.backup_path.is_file()
    diagnostic_text = json.dumps(diagnostics(runtime, case_id), ensure_ascii=False)
    assert '"error_code": "case_db_migration_failed"' in diagnostic_text
    assert "MiniMax_API_KEY" not in diagnostic_text
    assert "invalid SQL" not in diagnostic_text


def test_v1_to_v2_failure_rolls_back_to_real_v1_and_preserves_backup(tmp_path, monkeypatch):
    runtime, case_id, phase0_before, durable_before = make_v1_case(tmp_path)
    db_path = runtime.case_dir(case_id) / "case.db"

    monkeypatch.setattr(
        runner,
        "apply_migration",
        lambda *_args: (_ for _ in ()).throw(sqlite3.OperationalError("V2 DDL failed")),
    )

    with pytest.raises(CaseMigrationFailed) as exc_info:
        ensure_case_schema(runtime, case_id)

    assert exc_info.value.code == "case_db_migration_failed"
    assert get_case_schema_version(db_path) == 1
    assert read_phase0_rows(runtime, case_id) == phase0_before
    assert read_v1_durable_rows(db_path) == durable_before
    assert exc_info.value.backup_path is not None
    assert get_case_schema_version(exc_info.value.backup_path) == 1
    assert read_v1_durable_rows(exc_info.value.backup_path) == durable_before


def test_backup_failure_aborts_before_schema_changes_and_sanitizes_diagnostic(tmp_path, monkeypatch):
    runtime, case_id, before = make_phase0_case(tmp_path)

    def fail_backup(*_args):
        raise OSError("MiniMax_API_KEY=must-never-leak; disk detail")

    monkeypatch.setattr(runner, "_create_consistent_backup", fail_backup)
    with pytest.raises(CaseMigrationFailed) as exc_info:
        ensure_case_schema(runtime, case_id)

    assert exc_info.value.backup_path is None
    assert get_case_schema_version(runtime.case_dir(case_id) / "case.db") == 0
    assert read_phase0_rows(runtime, case_id) == before
    diagnostic_text = json.dumps(diagnostics(runtime, case_id))
    assert "MiniMax_API_KEY" not in diagnostic_text
    assert "disk detail" not in diagnostic_text


def test_failure_diagnostic_write_failure_preserves_typed_migration_error(tmp_path, monkeypatch):
    runtime, case_id, before = make_phase0_case(tmp_path)

    monkeypatch.setattr(
        runner,
        "apply_migration",
        lambda *_args: (_ for _ in ()).throw(sqlite3.OperationalError("DDL failed")),
    )
    monkeypatch.setattr(
        runner,
        "_write_diagnostic",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("MiniMax_API_KEY=must-never-leak")),
    )

    with pytest.raises(CaseMigrationFailed) as exc_info:
        ensure_case_schema(runtime, case_id)

    assert exc_info.value.code == "case_db_migration_failed"
    assert get_case_schema_version(runtime.case_dir(case_id) / "case.db") == 0
    assert read_phase0_rows(runtime, case_id) == before


@pytest.mark.parametrize("mirror_fails", [False, True])
def test_post_commit_diagnostic_failure_does_not_turn_successful_migration_into_failure(
    tmp_path,
    monkeypatch,
    mirror_fails,
):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    if mirror_fails:
        monkeypatch.setattr(
            runner,
            "_append_audit_mirror",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("mirror unavailable")),
        )
    monkeypatch.setattr(
        runner,
        "_write_diagnostic",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("MiniMax_API_KEY=must-never-leak")),
    )

    result = ensure_case_schema(runtime, case_id)

    assert result.applied_versions == [1, 2, 3, 4, 5, 6]
    assert get_case_schema_version(runtime.case_dir(case_id) / "case.db") == CURRENT_SCHEMA_VERSION
    assert len(migration_audit_rows(runtime, case_id)) == 1


def test_migration_rejects_checksum_mismatch(tmp_path):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    ensure_case_schema(runtime, case_id)
    with sqlite3.connect(runtime.case_dir(case_id) / "case.db") as connection:
        connection.execute("UPDATE schema_migrations SET checksum = ? WHERE version = 1", ("0" * 64,))
    with pytest.raises(MigrationChecksumMismatch) as exc_info:
        ensure_case_schema(runtime, case_id)
    assert exc_info.value.code == "case_db_checksum_mismatch"


def test_new_case_database_starts_at_current_without_backup(tmp_path):
    db_path = tmp_path / "cases" / "CASE-20260712-NEW" / "case.db"
    initialize_current_schema(db_path)
    assert get_case_schema_version(db_path) == CURRENT_SCHEMA_VERSION
    assert not list(db_path.parent.glob("backups/schema/*.db"))
    assert set(PHASE0_TABLES).issubset(table_names(db_path))


def test_fresh_current_and_migrated_cases_have_identical_durable_schema(tmp_path):
    v0_runtime, v0_case_id, _ = make_phase0_case(tmp_path / "v0")
    v0_migrated_path = v0_runtime.case_dir(v0_case_id) / "case.db"
    ensure_case_schema(v0_runtime, v0_case_id)
    v1_runtime, v1_case_id, _, _ = make_v1_case(tmp_path / "v1")
    v1_migrated_path = v1_runtime.case_dir(v1_case_id) / "case.db"
    ensure_case_schema(v1_runtime, v1_case_id)
    new_path = tmp_path / "new" / "case.db"
    initialize_current_schema(new_path)

    assert durable_schema_signature(v0_migrated_path) == durable_schema_signature(new_path)
    assert durable_schema_signature(v1_migrated_path) == durable_schema_signature(new_path)
    signature = durable_schema_signature(new_path)
    assert next(column for column in signature["schema_migrations"]["columns"] if column[0] == "applied_at")[2] == 1
    for table in ("investigation_runs", "investigation_steps"):
        columns = {column[0]: column for column in signature[table]["columns"]}
        assert columns["created_at"][2] == 1
        assert columns["updated_at"][2] == 1


def test_v2_partial_unique_indexes_have_frozen_where_predicates(tmp_path):
    db_path = tmp_path / "new" / "case.db"
    initialize_current_schema(db_path)

    assert index_sql(db_path, "uq_investigation_runs_runtime_turn").endswith(
        "WHERE runtime_thread_id <> '' AND runtime_turn_id <> ''"
    )
    assert index_sql(db_path, "uq_investigation_runs_case_runtime_owner").endswith(
        "WHERE planner_mode = 'codex_runtime' AND owner_instance_id <> ''"
    )
    assert index_sql(db_path, "uq_investigation_steps_run_runtime_call").endswith(
        "WHERE runtime_call_id <> ''"
    )


def test_v2_partial_unique_indexes_allow_legacy_empty_values_and_reject_scoped_duplicates(tmp_path):
    runtime, case_id, _, _ = make_v1_case(tmp_path)
    db_path = runtime.case_dir(case_id) / "case.db"
    ensure_case_schema(runtime, case_id)
    now = "2026-07-12T02:00:00+00:00"

    with sqlite3.connect(db_path) as connection:
        def insert_run(run_id: str, planner_mode: str, owner: str, thread_id: str, turn_id: str):
            connection.execute(
                """INSERT INTO investigation_runs (
                    run_id, case_id, goal, status, planner_mode, fallback_reason,
                    bootstrap_refs_json, plan_revision, max_steps, completed_step_count,
                    owner_instance_id, created_at, updated_at, error_code, error_detail,
                    runtime_thread_id, runtime_turn_id
                ) VALUES (?, ?, '', 'running', ?, '', '[]', 1, 10, 0, ?, ?, ?, '', '', ?, ?)""",
                (run_id, case_id, planner_mode, owner, now, now, thread_id, turn_id),
            )

        insert_run("RUN-EMPTY-1", "deterministic_fallback", "", "", "")
        insert_run("RUN-EMPTY-2", "deterministic_fallback", "", "", "")
        insert_run("RUN-TURN-1", "deterministic_fallback", "", "thread-1", "turn-1")
        with pytest.raises(sqlite3.IntegrityError):
            insert_run("RUN-TURN-2", "deterministic_fallback", "", "thread-1", "turn-1")
        insert_run("RUN-LEGACY-OWNER-2", "deterministic_fallback", "legacy-owner", "", "")
        insert_run("RUN-RUNTIME-OWNER-1", "codex_runtime", "runtime-owner-1", "", "")
        with pytest.raises(sqlite3.IntegrityError):
            insert_run("RUN-RUNTIME-OWNER-2", "codex_runtime", "runtime-owner-2", "", "")

        connection.execute(
            """INSERT INTO investigation_steps (
                step_id, run_id, case_id, plan_revision, sequence, title,
                tool_name, tool_version, arguments_json, depends_on_json, status,
                idempotency_key, result_summary, error_code, error_detail,
                created_at, updated_at, runtime_call_id
            ) VALUES ('STEP-EMPTY-2', 'RUN-V1', ?, 2, 1, '', 'case_status_read',
                      '1.0.0', '{}', '[]', 'ready', 'empty-2', '', '', '', ?, ?, '')""",
            (case_id, now, now),
        )
        connection.execute(
            """INSERT INTO investigation_steps (
                step_id, run_id, case_id, plan_revision, sequence, title,
                tool_name, tool_version, arguments_json, depends_on_json, status,
                idempotency_key, result_summary, error_code, error_detail,
                created_at, updated_at, runtime_call_id
            ) VALUES ('STEP-CALL-1', 'RUN-V1', ?, 3, 1, '', 'case_status_read',
                      '1.0.0', '{}', '[]', 'ready', 'call-1', '', '', '', ?, ?, 'call-1')""",
            (case_id, now, now),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO investigation_steps (
                    step_id, run_id, case_id, plan_revision, sequence, title,
                    tool_name, tool_version, arguments_json, depends_on_json, status,
                    idempotency_key, result_summary, error_code, error_detail,
                    created_at, updated_at, runtime_call_id
                ) VALUES ('STEP-CALL-2', 'RUN-V1', ?, 4, 1, '', 'case_status_read',
                          '1.0.0', '{}', '[]', 'ready', 'call-2', '', '', '', ?, ?, 'call-1')""",
                (case_id, now, now),
            )


def test_begin_immediate_lock_timeout_is_reported_as_case_db_busy(tmp_path, monkeypatch):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    db_path = runtime.case_dir(case_id) / "case.db"
    blocker = sqlite3.connect(db_path, timeout=0)
    blocker.execute("BEGIN IMMEDIATE")
    monkeypatch.setattr(runner, "MIGRATION_LOCK_TIMEOUT_SECONDS", 0.01)
    try:
        with pytest.raises(CaseDatabaseBusy) as exc_info:
            ensure_case_schema(runtime, case_id)
    finally:
        blocker.rollback()
        blocker.close()
    assert exc_info.value.code == "case_db_busy"
    assert get_case_schema_version(db_path) == 0
    assert not list((runtime.case_dir(case_id) / "backups" / "schema").glob("*.db"))


def test_connection_open_failure_is_typed_and_writes_best_effort_diagnostic(tmp_path, monkeypatch):
    runtime, case_id, before = make_phase0_case(tmp_path)
    real_connect = runner.sqlite3.connect

    def fail_open(*_args, **_kwargs):
        raise sqlite3.OperationalError("unable to open database file")

    monkeypatch.setattr(runner.sqlite3, "connect", fail_open)
    with pytest.raises(CaseMigrationFailed) as exc_info:
        ensure_case_schema(runtime, case_id)
    monkeypatch.setattr(runner.sqlite3, "connect", real_connect)

    assert exc_info.value.code == "case_db_migration_failed"
    assert read_phase0_rows(runtime, case_id) == before
    assert any(item["error_code"] == "case_db_migration_failed" for item in diagnostics(runtime, case_id))


def test_begin_immediate_disk_io_error_is_migration_failure_not_busy(tmp_path, monkeypatch):
    runtime, case_id, before = make_phase0_case(tmp_path)
    real_connect = runner.sqlite3.connect

    class BeginFailureConnection:
        def __init__(self, wrapped):
            self._wrapped = wrapped

        def execute(self, statement, *args, **kwargs):
            if statement == "BEGIN IMMEDIATE":
                raise sqlite3.OperationalError("disk I/O error")
            return self._wrapped.execute(statement, *args, **kwargs)

        @property
        def in_transaction(self):
            return self._wrapped.in_transaction

        def rollback(self):
            return self._wrapped.rollback()

        def close(self):
            return self._wrapped.close()

    monkeypatch.setattr(
        runner.sqlite3,
        "connect",
        lambda *args, **kwargs: BeginFailureConnection(real_connect(*args, **kwargs)),
    )
    with pytest.raises(CaseMigrationFailed) as exc_info:
        ensure_case_schema(runtime, case_id)
    monkeypatch.setattr(runner.sqlite3, "connect", real_connect)

    assert exc_info.value.code == "case_db_migration_failed"
    assert not isinstance(exc_info.value, CaseDatabaseBusy)
    assert read_phase0_rows(runtime, case_id) == before
    assert any(item["error_code"] == "case_db_migration_failed" for item in diagnostics(runtime, case_id))


def test_backup_is_integrity_checked_hashed_and_keeps_v0_snapshot(tmp_path):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    result = ensure_case_schema(runtime, case_id)
    backup_path = runtime.abs_from_rel(result.backup_rel_path)
    assert result.backup_sha256 == hashlib.sha256(backup_path.read_bytes()).hexdigest()
    with sqlite3.connect(f"file:{backup_path.as_posix()}?mode=ro", uri=True) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert get_case_schema_version(backup_path) == 0


def test_guard_lock_remains_held_between_backup_and_migration(tmp_path, monkeypatch):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    db_path = runtime.case_dir(case_id) / "case.db"
    real_apply = runner.apply_migration
    writer_was_blocked = False

    def assert_writer_blocked(connection, migration):
        nonlocal writer_was_blocked
        competing = sqlite3.connect(db_path, timeout=0)
        try:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                competing.execute("BEGIN IMMEDIATE")
            writer_was_blocked = True
        finally:
            competing.close()
        real_apply(connection, migration)

    monkeypatch.setattr(runner, "apply_migration", assert_writer_blocked)
    ensure_case_schema(runtime, case_id)
    assert writer_was_blocked is True


def test_failed_migrations_never_overwrite_existing_backup(tmp_path, monkeypatch):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    monkeypatch.setattr(runner, "apply_migration", lambda *_args: (_ for _ in ()).throw(RuntimeError()))
    for _ in range(2):
        with pytest.raises(CaseMigrationFailed):
            ensure_case_schema(runtime, case_id)
    backups = sorted((runtime.case_dir(case_id) / "backups" / "schema").glob("*.db"))
    assert len(backups) == 2
    assert backups[0].read_bytes() == backups[1].read_bytes()


def test_failed_audit_mirror_leaves_pending_sidecar_and_next_access_repairs_once(tmp_path, monkeypatch):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    real_append = runner._append_audit_mirror
    calls = 0

    def fail_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("MiniMax_API_KEY=must-never-leak")
        return real_append(*args, **kwargs)

    monkeypatch.setattr(runner, "_append_audit_mirror", fail_once)
    first = ensure_case_schema(runtime, case_id)
    assert any(item["error_code"] == "migration_audit_mirror_pending" for item in diagnostics(runtime, case_id))
    ensure_case_schema(runtime, case_id)
    ensure_case_schema(runtime, case_id)
    events = [json.loads(line) for line in (runtime.case_dir(case_id) / "audit.log").read_text(encoding="utf-8").splitlines()]
    assert [event["audit_id"] for event in events] == [first.audit_id]
    assert "MiniMax_API_KEY" not in json.dumps(diagnostics(runtime, case_id))


def test_concurrent_mirror_reconciliation_appends_each_audit_id_once(tmp_path, monkeypatch):
    runtime, case_id, _ = make_phase0_case(tmp_path)
    real_append = runner._append_audit_mirror
    monkeypatch.setattr(
        runner,
        "_append_audit_mirror",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("mirror unavailable")),
    )
    first = ensure_case_schema(runtime, case_id)
    monkeypatch.setattr(runner, "_append_audit_mirror", real_append)

    real_audit_ids = runner._audit_ids_in_log
    both_read_before_append = Barrier(2)

    def synchronized_audit_ids(audit_path):
        audit_ids = real_audit_ids(audit_path)
        try:
            both_read_before_append.wait(timeout=0.5)
        except BrokenBarrierError:
            pass
        return audit_ids

    monkeypatch.setattr(runner, "_audit_ids_in_log", synchronized_audit_ids)
    start = Barrier(2)

    def reconcile():
        start.wait(timeout=2)
        return ensure_case_schema(runtime, case_id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [future.result(timeout=5) for future in (executor.submit(reconcile), executor.submit(reconcile))]

    assert all(result.applied_versions == [] for result in results)
    events = [
        json.loads(line)
        for line in (runtime.case_dir(case_id) / "audit.log").read_text(encoding="utf-8").splitlines()
    ]
    assert [event["audit_id"] for event in events] == [first.audit_id]


def test_init_db_does_not_upgrade_existing_phase0_database(tmp_path):
    runtime, case_id, before = make_phase0_case(tmp_path)
    db_path = runtime.case_dir(case_id) / "case.db"
    init_db(db_path)
    assert get_case_schema_version(db_path) == 0
    assert read_phase0_rows(runtime, case_id) == before
    assert not {"schema_migrations", "investigation_runs", "investigation_steps", "agent_tool_calls"} & table_names(db_path)
