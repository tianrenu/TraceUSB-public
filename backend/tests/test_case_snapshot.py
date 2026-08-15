from hashlib import sha256
import json

import pytest
from sqlmodel import Session

from app.core.paths import RuntimePaths
from app.db.migrations.registry import CURRENT_SCHEMA_VERSION
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    TaskRecord,
)
from app.db.session import create_sqlite_engine
from app.domain.investigation_runs import CreateRun, PlannerMode, RunStatus
from app.services.cases import create_case_workspace
from app.services.case_snapshot import CaseSnapshotBuilder
from app.services.investigation_store import SQLiteRunStore


CASE_ID = "CASE-20260713-SNAPSHOT"


@pytest.fixture
def case_runtime(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Snapshot case", "Customer")
    _seed_snapshot_case(runtime)
    return runtime


def test_snapshot_has_bounded_deterministic_portable_sections(case_runtime):
    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert snapshot.schema_version == "traceusb.case_snapshot.v1"
    assert snapshot.case_db_schema_version == CURRENT_SCHEMA_VERSION
    assert snapshot.case_id == CASE_ID
    assert snapshot.evidence[0]["evidence_id"] == "EV-SNAPSHOT-1"
    assert "stored_abs_path" not in snapshot.evidence[0]
    assert snapshot.evidence[0]["stored_rel_path"].startswith(f"cases/{CASE_ID}/")
    assert snapshot.graph_nodes[0]["node_id"] == "NODE-1"
    assert snapshot.graph_edges[0]["edge_id"] == "EDGE-1"
    assert snapshot.tasks[0]["task_id"] == "TASK-1"
    assert snapshot.blockers[0].code == "blocked"
    assert snapshot.commands[0]["command_id"] == "CMD-1"
    assert "stdout_abs_path" not in snapshot.commands[0]
    assert snapshot.artifacts[0].rel_path.startswith(f"cases/{CASE_ID}/")
    assert snapshot.notebook_summary
    assert snapshot.investigation_status == "blocked"

    assert snapshot.model_dump(mode="json") == CaseSnapshotBuilder(case_runtime).read(CASE_ID).model_dump(mode="json")


def test_snapshot_excludes_key_environment_absolute_paths_and_raw_logs(case_runtime, monkeypatch):
    secret = "snapshot-configured-secret"
    old_secret = "snapshot-rotated-old-secret"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        evidence = session.get(EvidenceRecord, "EV-SNAPSHOT-1")
        evidence.notes = (
            f"MiniMax_API_KEY={secret}; MiniMax_API_KEY={old_secret}; "
            'MiniMax_API_KEY="quoted rotated old"; '
            "ordinary forensic-token-observation password=hunter2"
        )
        session.add(evidence)
        session.commit()

    serialized = CaseSnapshotBuilder(case_runtime).read(CASE_ID).model_dump_json()

    assert secret not in serialized
    assert old_secret not in serialized
    assert "quoted rotated old" not in serialized
    assert "MiniMax_API_KEY" not in serialized
    assert str(case_runtime.traceusb_home) not in serialized
    assert "RAW-STDOUT-CONTENT" not in serialized
    assert "forensic-token-observation" in serialized
    assert "password=hunter2" in serialized
    assert len(serialized.encode("utf-8")) <= 256_000


def test_snapshot_redacts_minimax_assignment_in_json_key_but_preserves_forensic_key(case_runtime):
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        node = session.get(GraphNodeRecord, "NODE-1")
        node.properties_json = json.dumps(
            {
                "MiniMax_API_KEY=stale-key-in-json-key": "credential label",
                "forensic-token-observation": "preserve",
            }
        )
        session.add(node)
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)
    serialized = snapshot.model_dump_json()

    assert "stale-key-in-json-key" not in serialized
    assert "MiniMax_API_KEY" not in serialized
    assert "forensic-token-observation" in snapshot.graph_nodes[0]["properties"]


def test_snapshot_bounds_deep_graph_json_without_recursion_failure(case_runtime):
    deep_json = '{"x":' * 1100 + '"leaf"' + "}" * 1100
    assert len(deep_json) < 10_000
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        node = session.get(GraphNodeRecord, "NODE-1")
        node.properties_json = deep_json
        session.add(node)
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert snapshot.graph_nodes[0]["properties"] == {"truncated": "[truncated]"}
    assert snapshot.truncated_counts["json_depth_limit_hit"] == 1
    assert "snapshot.json_depth_truncated" in snapshot.warnings


def test_snapshot_truncates_sections_and_total_serialized_size_explicitly(case_runtime):
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        for index in range(205):
            session.add(
                TaskRecord(
                    task_id=f"TASK-BULK-{index:03d}",
                    case_id=CASE_ID,
                    title=(f"Task {index} " + "x" * 3990)[:4000],
                    status="ready",
                )
            )
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)
    serialized = snapshot.model_dump_json()

    assert len(snapshot.tasks) <= 200
    assert snapshot.truncated_counts["tasks"] >= 5
    assert "snapshot.section_truncated.tasks" in snapshot.warnings
    assert len(serialized.encode("utf-8")) <= 256_000


def test_snapshot_keeps_between_domain_and_snapshot_item_limits_without_silent_truncation(case_runtime):
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        for index in range(149):
            session.add(
                TaskRecord(
                    task_id=f"TASK-MID-{index:03d}",
                    case_id=CASE_ID,
                    title=f"Mid task {index}",
                    status="ready",
                )
            )
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert len(snapshot.tasks) == 150
    assert "tasks" not in snapshot.truncated_counts


def test_snapshot_queries_blockers_independently_from_truncated_tasks(case_runtime):
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        existing = session.get(TaskRecord, "TASK-1")
        existing.status = "ready"
        existing.blocker_reason = ""
        session.add(existing)
        for index in range(205):
            session.add(
                TaskRecord(
                    task_id=f"AAA-READY-{index:03d}",
                    case_id=CASE_ID,
                    title="Ready task",
                    status="ready",
                )
            )
        session.add(
            TaskRecord(
                task_id="ZZZ-LATE-BLOCKER",
                case_id=CASE_ID,
                title="Late sorted blocker",
                status="blocked",
                blocker_reason="Need late Evidence",
            )
        )
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert "ZZZ-LATE-BLOCKER" not in [item["task_id"] for item in snapshot.tasks]
    assert snapshot.investigation_status == "blocked"
    assert [item.reason for item in snapshot.blockers] == ["Need late Evidence"]


def test_snapshot_reports_detail_truncation_for_oversized_evidence_notes(case_runtime):
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        evidence = session.get(EvidenceRecord, "EV-SNAPSHOT-1")
        evidence.notes = "n" * 5000
        session.add(evidence)
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert len(snapshot.evidence[0]["notes"]) == 4000
    assert snapshot.truncated_counts["evidence_details"] == 1
    assert "snapshot.details_truncated.evidence" in snapshot.warnings


def test_snapshot_optional_current_run_is_bounded_and_uses_requested_case(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run = store.create_run(
        CreateRun(
            case_id=CASE_ID,
            goal="Inspect current investigation run",
            planner_mode=PlannerMode.DETERMINISTIC_TEST,
        )
    )
    store.transition_run(CASE_ID, run.run_id, RunStatus.PLANNING)

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID, run.run_id)

    assert snapshot.current_run["run_id"] == run.run_id
    assert snapshot.current_run["status"] == "planning"
    assert snapshot.current_run["steps"] == []
    assert "owner_instance_id" not in snapshot.current_run


def test_snapshot_truncates_more_than_200_unique_artifacts_with_exact_count(case_runtime):
    details = {}
    for index in range(205):
        path = case_runtime.case_dir(CASE_ID) / "reports" / f"artifact-{index:03d}.json"
        path.write_text(f"artifact-{index}", encoding="utf-8")
        details[f"artifact_{index:03d}_rel_path"] = case_runtime.rel_to_home(path).as_posix()
        details[f"artifact_{index:03d}_sha256"] = sha256(path.read_bytes()).hexdigest()
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        session.add(
            AuditEventRecord(
                audit_id="AUDIT-MANY-ARTIFACTS",
                case_id=CASE_ID,
                action_type="report.bulk.saved",
                details_json=json.dumps(details),
            )
        )
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert len(snapshot.artifacts) == 200
    assert snapshot.truncated_counts["artifacts"] == 6
    assert "snapshot.section_truncated.artifacts" in snapshot.warnings


def test_snapshot_excludes_non_case_missing_and_sha_mismatched_artifacts(case_runtime):
    config_path = case_runtime.config_dir / "local.env"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("MiniMax_API_KEY=artifact-secret\n", encoding="utf-8")
    valid_path = case_runtime.case_dir(CASE_ID) / "reports" / "valid-artifact.json"
    valid_path.write_text("valid", encoding="utf-8")
    oversized_path = case_runtime.case_dir(CASE_ID) / "reports" / "oversized-artifact.bin"
    with oversized_path.open("wb") as stream:
        stream.truncate(CaseSnapshotBuilder.MAX_ARTIFACT_HASH_BYTES + 1)
    details = {
        "valid_rel_path": case_runtime.rel_to_home(valid_path).as_posix(),
        "valid_sha256": sha256(valid_path.read_bytes()).hexdigest(),
        "config_rel_path": case_runtime.rel_to_home(config_path).as_posix(),
        "config_sha256": sha256(config_path.read_bytes()).hexdigest(),
        "missing_rel_path": f"cases/{CASE_ID}/reports/missing.json",
        "missing_sha256": "a" * 64,
        "mismatch_rel_path": case_runtime.rel_to_home(valid_path).as_posix(),
        "mismatch_sha256": "b" * 64,
        "oversized_rel_path": case_runtime.rel_to_home(oversized_path).as_posix(),
        "oversized_sha256": "c" * 64,
    }
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        session.add(
            AuditEventRecord(
                audit_id="AUDIT-ARTIFACT-BOUNDARY",
                case_id=CASE_ID,
                action_type="artifact.boundary",
                details_json=json.dumps(details),
            )
        )
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)
    rel_paths = [item.rel_path for item in snapshot.artifacts]

    assert case_runtime.rel_to_home(valid_path).as_posix() in rel_paths
    assert case_runtime.rel_to_home(config_path).as_posix() not in rel_paths
    assert f"cases/{CASE_ID}/reports/missing.json" not in rel_paths
    assert case_runtime.rel_to_home(oversized_path).as_posix() not in rel_paths
    assert "snapshot.artifact_invalid" in snapshot.warnings


def test_snapshot_hashes_duplicate_audit_artifact_only_once(case_runtime, monkeypatch):
    import app.services.case_snapshot as snapshot_module

    artifact_path = case_runtime.case_dir(CASE_ID) / "reports" / "snapshot.md"
    artifact_sha = sha256(artifact_path.read_bytes()).hexdigest()
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        session.add(
            AuditEventRecord(
                audit_id="AUDIT-SNAPSHOT-DUPLICATE",
                case_id=CASE_ID,
                action_type="report.duplicate.saved",
                details_json=json.dumps(
                    {
                        "rel_path": case_runtime.rel_to_home(artifact_path).as_posix(),
                        "sha256": artifact_sha,
                    }
                ),
            )
        )
        session.commit()

    calls = []
    original = snapshot_module._sha256_file

    def counting_sha(path):
        calls.append(path.resolve())
        return original(path)

    monkeypatch.setattr(snapshot_module, "_sha256_file", counting_sha)
    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert len([path for path in calls if path == artifact_path.resolve()]) == 1
    assert len([item for item in snapshot.artifacts if item.rel_path.endswith("snapshot.md")]) == 2


def test_snapshot_uses_explicit_artifact_candidate_limit_sentinel(case_runtime):
    artifact_path = case_runtime.case_dir(CASE_ID) / "reports" / "snapshot.md"
    artifact_sha = sha256(artifact_path.read_bytes()).hexdigest()
    details = {}
    for index in range(CaseSnapshotBuilder.MAX_ARTIFACT_CANDIDATES + 1):
        details[f"candidate_{index:04d}_rel_path"] = case_runtime.rel_to_home(
            artifact_path
        ).as_posix()
        details[f"candidate_{index:04d}_sha256"] = artifact_sha
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        session.add(
            AuditEventRecord(
                audit_id="AUDIT-CANDIDATE-LIMIT",
                case_id=CASE_ID,
                action_type="artifact.candidate.limit",
                details_json=json.dumps(details),
            )
        )
        for index in range(2):
            session.add(
                AuditEventRecord(
                    audit_id=f"ZZZ-AUDIT-OVERSIZED-AFTER-LIMIT-{index}",
                    case_id=CASE_ID,
                    action_type="artifact.oversized.after.limit",
                    details_json="x" * (CaseSnapshotBuilder.MAX_AUDIT_DETAILS_CHARS + 1),
                )
            )
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert snapshot.truncated_counts["artifact_candidates_limit_hit"] == 1
    assert "artifact_candidates" not in snapshot.truncated_counts
    assert "snapshot.section_truncated.artifact_candidates_limit_hit" in snapshot.warnings
    assert snapshot.truncated_counts["artifact_audit_details_limit_hit"] == 2
    assert "snapshot.audit_json_too_large" in snapshot.warnings


def test_snapshot_counts_oversized_audit_detail_rows_with_explicit_sentinel(case_runtime):
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        for index in range(2):
            session.add(
                AuditEventRecord(
                    audit_id=f"AUDIT-OVERSIZED-{index}",
                    case_id=CASE_ID,
                    action_type="artifact.oversized",
                    details_json="x" * (CaseSnapshotBuilder.MAX_AUDIT_DETAILS_CHARS + 1),
                )
            )
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert snapshot.truncated_counts["artifact_audit_details_limit_hit"] == 2
    assert "snapshot.audit_json_too_large" in snapshot.warnings


def test_snapshot_lossily_bounds_large_current_run_but_preserves_identity_and_status(case_runtime):
    store = SQLiteRunStore(case_runtime)
    run = store.create_run(
        CreateRun(
            case_id=CASE_ID,
            goal="Large current Run",
            planner_mode=PlannerMode.DETERMINISTIC_TEST,
        )
    )
    db_path = case_runtime.case_dir(CASE_ID) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        for attempt in range(1, 101):
            session.add(
                AgentToolCallRecord(
                    tool_call_id=f"AGTC-LARGE-{attempt:03d}",
                    run_id=run.run_id,
                    step_id="AGSTEP-LARGE",
                    case_id=CASE_ID,
                    attempt_no=attempt,
                    tool_name="case_status_read",
                    tool_version="1.0.0",
                    category="read",
                    status="completed",
                    idempotency_key="b" * 64,
                    input_json="{}",
                    input_sha256="a" * 64,
                    result_summary_json=json.dumps({"summary": "x" * 4000}),
                )
            )
        session.commit()

    snapshot = CaseSnapshotBuilder(case_runtime).read(CASE_ID, run.run_id)
    serialized = snapshot.model_dump_json()

    assert len(serialized.encode("utf-8")) <= 256_000
    assert snapshot.current_run["run_id"] == run.run_id
    assert snapshot.current_run["status"] == "created"
    assert snapshot.truncated_counts["current_run_tool_call_details"] > 0
    assert "snapshot.details_truncated.current_run_tool_calls" in snapshot.warnings


def test_snapshot_reader_has_no_database_file_or_audit_side_effect(case_runtime):
    before = _case_fingerprint(case_runtime)

    CaseSnapshotBuilder(case_runtime).read(CASE_ID)

    assert _case_fingerprint(case_runtime) == before


def _seed_snapshot_case(runtime):
    case_dir = runtime.case_dir(CASE_ID)
    evidence_path = case_dir / "evidence" / "raw" / "snapshot.log"
    evidence_path.write_text("evidence-content", encoding="utf-8")
    stdout_path = case_dir / "evidence" / "commands" / "CMD-1.stdout.txt"
    stdout_path.write_text("RAW-STDOUT-CONTENT", encoding="utf-8")
    artifact_path = case_dir / "reports" / "snapshot.md"
    artifact_path.write_text("artifact", encoding="utf-8")
    artifact_sha = sha256(artifact_path.read_bytes()).hexdigest()
    db_path = case_dir / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        session.add(
            EvidenceRecord(
                evidence_id="EV-SNAPSHOT-1",
                case_id=CASE_ID,
                source_type="firewall_log",
                original_filename="snapshot.log",
                stored_abs_path=str(evidence_path),
                stored_rel_path=runtime.rel_to_home(evidence_path).as_posix(),
                sha256=sha256(evidence_path.read_bytes()).hexdigest(),
                size=evidence_path.stat().st_size,
                notes="ordinary forensic-token-observation",
            )
        )
        session.add(
            TaskRecord(
                task_id="TASK-1",
                case_id=CASE_ID,
                title="Need customer log",
                status="blocked",
                blocker_reason="Missing NAT log",
                related_evidence_id="EV-SNAPSHOT-1",
            )
        )
        session.add(
            GraphNodeRecord(
                node_id="NODE-1",
                case_id=CASE_ID,
                node_type="evidence",
                label="Snapshot evidence",
                properties_json=json.dumps({"evidence_id": "EV-SNAPSHOT-1"}),
            )
        )
        session.add(
            GraphEdgeRecord(
                edge_id="EDGE-1",
                case_id=CASE_ID,
                source_node_id="NODE-1",
                target_node_id="NODE-1",
                edge_type="evidence_supports_hypothesis",
                evidence_id="EV-SNAPSHOT-1",
            )
        )
        session.add(
            CommandRecord(
                command_id="CMD-1",
                case_id=CASE_ID,
                command_text="Get-Content huge.log",
                cwd_abs=str(case_dir),
                cwd_rel=runtime.rel_to_home(case_dir).as_posix(),
                stdout_abs_path=str(stdout_path),
                stdout_rel_path=runtime.rel_to_home(stdout_path).as_posix(),
                output_sha256=sha256(stdout_path.read_bytes()).hexdigest(),
                evidence_id="EV-SNAPSHOT-1",
            )
        )
        session.add(
            AuditEventRecord(
                audit_id="AUDIT-SNAPSHOT-1",
                case_id=CASE_ID,
                action_type="report.saved",
                details_json=json.dumps(
                    {
                        "rel_path": runtime.rel_to_home(artifact_path).as_posix(),
                        "sha256": artifact_sha,
                    }
                ),
            )
        )
        session.commit()


def _case_fingerprint(runtime):
    case_dir = runtime.case_dir(CASE_ID)
    return {
        path.relative_to(case_dir).as_posix(): sha256(path.read_bytes()).hexdigest()
        for path in sorted(case_dir.rglob("*"))
        if path.is_file()
    }
