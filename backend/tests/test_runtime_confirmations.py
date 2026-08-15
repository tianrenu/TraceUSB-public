import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER, TurnStarted
from app.core.paths import RuntimePaths
from app.db.models import (
    AgentConfirmationRecord,
    AgentToolCallRecord,
    AuditEventRecord,
)
from app.db.session import create_session
from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus
from app.services.agent_mcp_sessions import (
    AgentMcpSessionRegistry,
    AgentMcpSessionState,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_confirmations import (
    CONFIRMATION_REQUEST_ACTION,
    CONFIRMATION_RESOLVED_ACTION,
    RuntimeConfirmationConflict,
    RuntimeConfirmationResolutionUnknown,
    RuntimeConfirmationService,
)
from app.services.runtime_event_projector import RuntimeEventProjector
from app.main import app


CASE_ID = "CASE-20260723-RUNTIME-CONFIRMATION"
RUNTIME_ID = "runtime-confirmation-test"
THREAD_ID = "thread-runtime-confirmation"
TURN_ID = "turn-runtime-confirmation"
REQUEST_ARGUMENTS = {
    "question": "是否继续核查该主机？",
    "context": "现有 Evidence 指向同一时间窗内的异常连接。",
    "requested_action": "继续读取当前 Case Evidence 并规划下一步调查。",
    "evidence_ids": [],
}


def _setup(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Runtime Confirmation", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Exercise Runtime Confirmation")
    )
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Exercise Runtime Confirmation",
    )
    projector.project(
        TurnStarted(thread_id=THREAD_ID, turn_id=TURN_ID, status="inProgress")
    )
    sessions = AgentMcpSessionRegistry()
    grant = _issue_grant(sessions, run.run_id)
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, store, run, sessions, bridge, grant


def _issue_grant(sessions: AgentMcpSessionRegistry, run_id: str):
    return sessions.issue(
        case_id=CASE_ID,
        run_id=run_id,
        runtime_instance_id=RUNTIME_ID,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )


def _call(bridge, grant, tool_name: str, arguments: dict, call_id: str):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_ID,
        tool_name=tool_name,
        arguments=arguments,
        runtime_metadata={
            "threadId": THREAD_ID,
            "x-codex-turn-metadata": {
                "thread_id": THREAD_ID,
                "turn_id": TURN_ID,
                "model": "runtime-confirmation-test",
            },
            "traceusb/runtimeCallId": call_id,
        },
    )


def _db_rows(runtime: RuntimePaths):
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        confirmations = list(session.exec(select(AgentConfirmationRecord)).all())
        audits = list(session.exec(select(AuditEventRecord)).all())
    return confirmations, audits


def _audit_mirror(runtime: RuntimePaths) -> list[dict]:
    return [
        json.loads(line)
        for line in (runtime.case_dir(CASE_ID) / "audit.log")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    ]


def _import_evidence(
    runtime: RuntimePaths,
    tmp_path: Path,
    *,
    case_id: str = CASE_ID,
):
    source = tmp_path / f"{case_id}.log"
    source.write_text("bounded confirmation evidence\n", encoding="utf-8")
    return import_file_as_evidence(
        runtime,
        case_id,
        source,
        "customer_supplement",
        1,
    )


def test_confirmation_request_is_atomic_evidence_gated_and_revokes_session(
    tmp_path: Path,
):
    runtime, store, run, sessions, bridge, grant = _setup(tmp_path)
    evidence = _import_evidence(runtime, tmp_path)
    arguments = {**REQUEST_ARGUMENTS, "evidence_ids": [evidence.evidence_id]}

    outcome = _call(
        bridge,
        grant,
        "confirmation_request",
        arguments,
        "call-confirmation-request",
    )

    confirmation = outcome.details["confirmation"]
    confirmations, audits = _db_rows(runtime)
    assert outcome.status is ToolCallStatus.COMPLETED
    assert confirmation["confirmation_id"].startswith("CONF-")
    assert len(confirmation["confirmation_id"]) == 29
    assert confirmation["status"] == "pending"
    assert confirmation["confirmed_fact"] is False
    assert outcome.evidence_refs == [evidence.evidence_id]
    assert len(confirmations) == 1
    assert confirmations[0].confirmation_id == confirmation["confirmation_id"]
    request_audits = [
        item for item in audits if item.action_type == CONFIRMATION_REQUEST_ACTION
    ]
    assert [item.audit_id for item in request_audits] == outcome.audit_refs
    mirrored_ids = [item.get("audit_id") for item in _audit_mirror(runtime)]
    assert outcome.audit_refs[0] in mirrored_ids
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    durable = store.get_run(CASE_ID, run.run_id).tool_calls[-1]
    assert durable.status is ToolCallStatus.COMPLETED


def test_confirmation_completed_replay_reapplies_barrier_without_duplicate_state(
    tmp_path: Path,
):
    runtime, _store, run, sessions, bridge, grant = _setup(tmp_path)
    first = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-replay",
    )
    replay_grant = _issue_grant(sessions, run.run_id)

    replay = _call(
        bridge,
        replay_grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-replay",
    )

    confirmations, audits = _db_rows(runtime)
    assert replay == first
    assert len(confirmations) == 1
    assert (
        len(
            [
                item
                for item in audits
                if item.action_type == CONFIRMATION_REQUEST_ACTION
            ]
        )
        == 1
    )
    assert (
        sessions.snapshot(replay_grant.session_id).state
        is AgentMcpSessionState.REVOKED
    )


def test_confirmation_validation_failures_are_durable_failed_without_barrier(
    tmp_path: Path,
    monkeypatch,
):
    secret = "runtime-confirmation-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime, _store, run, sessions, bridge, grant = _setup(tmp_path)

    missing = _call(
        bridge,
        grant,
        "confirmation_request",
        {**REQUEST_ARGUMENTS, "evidence_ids": ["EV-MISSING"]},
        "call-confirmation-missing-evidence",
    )
    secret_rejected = _call(
        bridge,
        grant,
        "confirmation_request",
        {**REQUEST_ARGUMENTS, "context": f"secret={secret}"},
        "call-confirmation-secret",
    )

    assert missing.status is ToolCallStatus.FAILED
    assert missing.error_code == "confirmation_evidence_invalid"
    assert secret_rejected.status is ToolCallStatus.FAILED
    assert secret_rejected.error_code == "runtime_secret_input"
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.ACTIVE
    assert _db_rows(runtime)[0] == []
    statuses = [
        call.status for call in _store.get_run(CASE_ID, run.run_id).tool_calls
    ]
    assert statuses == [ToolCallStatus.FAILED, ToolCallStatus.FAILED]


def test_confirmation_request_rejects_cross_case_evidence(tmp_path: Path):
    runtime, _store, _run, sessions, bridge, grant = _setup(tmp_path)
    other_case_id = "CASE-20260723-RUNTIME-CONFIRMATION-OTHER"
    create_case_workspace(runtime, other_case_id, "Other", "Other Lab")
    evidence = _import_evidence(runtime, tmp_path, case_id=other_case_id)

    outcome = _call(
        bridge,
        grant,
        "confirmation_request",
        {**REQUEST_ARGUMENTS, "evidence_ids": [evidence.evidence_id]},
        "call-confirmation-cross-case",
    )

    assert outcome.status is ToolCallStatus.FAILED
    assert outcome.error_code == "confirmation_evidence_invalid"
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.ACTIVE
    assert _db_rows(runtime)[0] == []


def test_confirmation_request_mirror_failure_is_unknown_and_revokes(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_confirmations

    runtime, store, run, sessions, bridge, grant = _setup(tmp_path)

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated request Audit mirror failure")

    monkeypatch.setattr(
        runtime_confirmations,
        "mirror_existing_audit_event",
        fail_mirror,
    )
    outcome = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-mirror-failure",
    )

    confirmations, audits = _db_rows(runtime)
    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcome.error_code == "tool_outcome_unknown"
    assert len(confirmations) == 1
    assert any(item.action_type == CONFIRMATION_REQUEST_ACTION for item in audits)
    assert sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    assert (
        store.get_run(CASE_ID, run.run_id).tool_calls[-1].status
        is ToolCallStatus.OUTCOME_UNKNOWN
    )


def test_confirmation_status_read_and_case_local_list_verify_authority(
    tmp_path: Path,
):
    runtime, _store, run, sessions, bridge, grant = _setup(tmp_path)
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-status-source",
    )
    confirmation_id = requested.details["confirmation"]["confirmation_id"]
    status_grant = _issue_grant(sessions, run.run_id)

    status = _call(
        bridge,
        status_grant,
        "confirmation_status_read",
        {"confirmation_id": confirmation_id},
        "call-confirmation-status-read",
    )
    listed = RuntimeConfirmationService(runtime).list(case_id=CASE_ID)

    assert status.status is ToolCallStatus.COMPLETED
    assert status.details["confirmation"]["status"] == "pending"
    assert status.details["confirmed_fact"] is False
    assert listed["invalid_count"] == 0
    assert [item["confirmation_id"] for item in listed["confirmations"]] == [
        confirmation_id
    ]
    assert sessions.snapshot(status_grant.session_id).state is AgentMcpSessionState.ACTIVE


def test_confirmation_authority_tamper_fails_closed_and_missing_source_is_orphaned(
    tmp_path: Path,
):
    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-authority",
    )
    confirmation = requested.details["confirmation"]
    service = RuntimeConfirmationService(runtime)
    db_path = runtime.case_dir(CASE_ID) / "case.db"

    with create_session(db_path) as session:
        source = session.get(
            AgentToolCallRecord,
            confirmation["source_tool_call_id"],
        )
        source.input_sha256 = "0" * 64
        session.add(source)
        session.commit()
    with pytest.raises(RuntimeConfirmationConflict):
        service.get(
            case_id=CASE_ID,
            confirmation_id=confirmation["confirmation_id"],
        )

    with create_session(db_path) as session:
        source = session.get(
            AgentToolCallRecord,
            confirmation["source_tool_call_id"],
        )
        session.delete(source)
        session.commit()
    orphaned = service.get(
        case_id=CASE_ID,
        confirmation_id=confirmation["confirmation_id"],
    )
    assert orphaned["orphaned"] is True
    assert orphaned["confirmation"]["status"] == "orphaned"
    assert "question" not in orphaned["confirmation"]


def test_confirmation_source_outcome_and_request_audit_tamper_fail_closed(
    tmp_path: Path,
):
    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-source-tamper",
    )
    confirmation = requested.details["confirmation"]
    service = RuntimeConfirmationService(runtime)
    db_path = runtime.case_dir(CASE_ID) / "case.db"

    with create_session(db_path) as session:
        source = session.get(
            AgentToolCallRecord,
            confirmation["source_tool_call_id"],
        )
        original_outcome = source.outcome_json
        source.outcome_json = "{}"
        session.add(source)
        session.commit()
    with pytest.raises(RuntimeConfirmationConflict):
        service.get(
            case_id=CASE_ID,
            confirmation_id=confirmation["confirmation_id"],
        )

    with create_session(db_path) as session:
        source = session.get(
            AgentToolCallRecord,
            confirmation["source_tool_call_id"],
        )
        source.outcome_json = original_outcome
        audit = session.get(AuditEventRecord, confirmation["request_audit_id"])
        audit.details_json = "{}"
        session.add(source)
        session.add(audit)
        session.commit()
    with pytest.raises(RuntimeConfirmationConflict):
        service.get(
            case_id=CASE_ID,
            confirmation_id=confirmation["confirmation_id"],
        )


def test_confirmation_resolve_is_first_write_wins_and_exact_replay_is_idempotent(
    tmp_path: Path,
):
    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-resolve",
    )
    confirmation_id = requested.details["confirmation"]["confirmation_id"]
    service = RuntimeConfirmationService(runtime)

    first = service.resolve(
        case_id=CASE_ID,
        confirmation_id=confirmation_id,
        decision="approved",
        note="按现有 Evidence 继续。",
    )
    replay = service.resolve(
        case_id=CASE_ID,
        confirmation_id=confirmation_id,
        decision="approved",
        note="按现有 Evidence 继续。",
    )

    assert first["already_resolved"] is False
    assert replay["already_resolved"] is True
    assert replay["confirmation"]["status"] == "approved"
    assert "Call confirmation_status_read" in replay["continuation_message"]
    with pytest.raises(RuntimeConfirmationConflict):
        service.resolve(
            case_id=CASE_ID,
            confirmation_id=confirmation_id,
            decision="rejected",
            note="改判必须失败。",
        )
    _confirmations, audits = _db_rows(runtime)
    resolve_audits = [
        item for item in audits if item.action_type == CONFIRMATION_RESOLVED_ACTION
    ]
    assert len(resolve_audits) == 1
    mirrored_ids = [item.get("audit_id") for item in _audit_mirror(runtime)]
    assert mirrored_ids.count(resolve_audits[0].audit_id) == 1


def test_confirmation_resolve_revalidates_authority_after_write_lock(
    tmp_path: Path,
    monkeypatch,
):
    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-resolve-lock",
    )
    confirmation_id = requested.details["confirmation"]["confirmation_id"]
    service = RuntimeConfirmationService(runtime)
    db_path = runtime.case_dir(CASE_ID) / "case.db"
    real_load = service._load_verified_authority
    lock_observed = False

    def assert_write_lock_held(*args, **kwargs):
        nonlocal lock_observed
        connection = sqlite3.connect(db_path, timeout=0)
        try:
            with pytest.raises(sqlite3.OperationalError, match="database is locked"):
                connection.execute("BEGIN IMMEDIATE")
            lock_observed = True
        finally:
            connection.close()
        return real_load(*args, **kwargs)

    monkeypatch.setattr(
        service,
        "_load_verified_authority",
        assert_write_lock_held,
    )

    resolved = service.resolve(
        case_id=CASE_ID,
        confirmation_id=confirmation_id,
        decision="approved",
        note="transactional authority revalidation",
    )

    assert lock_observed is True
    assert resolved["confirmation"]["status"] == "approved"


def test_confirmation_concurrent_approve_reject_has_one_durable_winner(
    tmp_path: Path,
):
    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-concurrent",
    )
    confirmation_id = requested.details["confirmation"]["confirmation_id"]
    barrier = Barrier(2)

    def resolve(decision: str):
        barrier.wait(timeout=10)
        try:
            result = RuntimeConfirmationService(runtime).resolve(
                case_id=CASE_ID,
                confirmation_id=confirmation_id,
                decision=decision,
                note=f"{decision} note",
            )
            return ("resolved", result["confirmation"]["status"])
        except RuntimeConfirmationConflict:
            return ("conflict", decision)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(resolve, ("approved", "rejected")))

    assert sorted(item[0] for item in results) == ["conflict", "resolved"]
    current = RuntimeConfirmationService(runtime).get(
        case_id=CASE_ID,
        confirmation_id=confirmation_id,
    )
    assert current["confirmation"]["status"] in {"approved", "rejected"}
    _confirmations, audits = _db_rows(runtime)
    assert (
        len(
            [
                item
                for item in audits
                if item.action_type == CONFIRMATION_RESOLVED_ACTION
            ]
        )
        == 1
    )


def test_confirmation_resolve_mirror_failure_exact_retry_repairs_mirror(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_confirmations

    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-resolve-repair",
    )
    confirmation_id = requested.details["confirmation"]["confirmation_id"]
    service = RuntimeConfirmationService(runtime)
    real_mirror = runtime_confirmations.mirror_existing_audit_event

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated resolve Audit mirror failure")

    monkeypatch.setattr(
        runtime_confirmations,
        "mirror_existing_audit_event",
        fail_mirror,
    )
    with pytest.raises(RuntimeConfirmationResolutionUnknown) as exc_info:
        service.resolve(
            case_id=CASE_ID,
            confirmation_id=confirmation_id,
            decision="approved",
            note="mirror repair",
        )
    assert exc_info.value.code == "confirmation_resolved_audit_mirror_failed"

    monkeypatch.setattr(
        runtime_confirmations,
        "mirror_existing_audit_event",
        real_mirror,
    )
    repaired = service.resolve(
        case_id=CASE_ID,
        confirmation_id=confirmation_id,
        decision="approved",
        note="mirror repair",
    )

    assert repaired["already_resolved"] is True
    resolve_audit_id = repaired["confirmation"]["resolve_audit_id"]
    mirrored_ids = [item.get("audit_id") for item in _audit_mirror(runtime)]
    assert mirrored_ids.count(resolve_audit_id) == 1


def test_confirmation_evidence_tamper_after_resolve_invalidates_decision_authority(
    tmp_path: Path,
):
    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    evidence = _import_evidence(runtime, tmp_path)
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        {**REQUEST_ARGUMENTS, "evidence_ids": [evidence.evidence_id]},
        "call-confirmation-evidence-tamper",
    )
    confirmation_id = requested.details["confirmation"]["confirmation_id"]
    service = RuntimeConfirmationService(runtime)
    service.resolve(
        case_id=CASE_ID,
        confirmation_id=confirmation_id,
        decision="approved",
    )

    (runtime.traceusb_home / evidence.stored_rel_path).write_text(
        "tampered confirmation evidence\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeConfirmationConflict):
        service.get(case_id=CASE_ID, confirmation_id=confirmation_id)
    with pytest.raises(RuntimeConfirmationConflict):
        service.resolve(
            case_id=CASE_ID,
            confirmation_id=confirmation_id,
            decision="approved",
        )


def test_confirmation_api_lists_reads_resolves_and_rejects_conflicting_retry(
    tmp_path: Path,
    monkeypatch,
):
    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-api",
    )
    confirmation_id = requested.details["confirmation"]["confirmation_id"]
    client = TestClient(app)

    listed = client.get(
        "/api/agent/confirmations",
        params={"case_id": CASE_ID, "limit": 10},
    )
    detail = client.get(
        f"/api/agent/confirmations/{confirmation_id}",
        params={"case_id": CASE_ID},
    )
    resolved = client.post(
        f"/api/agent/confirmations/{confirmation_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "note": "operator approved",
        },
    )
    conflict = client.post(
        f"/api/agent/confirmations/{confirmation_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "rejected",
            "note": "must not overwrite",
        },
    )

    assert listed.status_code == 200
    assert listed.json()["confirmations"][0]["confirmation_id"] == confirmation_id
    assert detail.status_code == 200
    assert detail.json()["confirmation"]["status"] == "pending"
    assert resolved.status_code == 200
    assert resolved.json()["confirmation"]["status"] == "approved"
    assert resolved.json()["already_resolved"] is False
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "confirmation_conflict"


def test_confirmation_api_reports_committed_resolution_mirror_failure_without_secret(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_confirmations

    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-api-mirror",
    )
    confirmation_id = requested.details["confirmation"]["confirmation_id"]

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated API resolve mirror failure")

    monkeypatch.setattr(
        runtime_confirmations,
        "mirror_existing_audit_event",
        fail_mirror,
    )
    response = TestClient(app).post(
        f"/api/agent/confirmations/{confirmation_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "note": "bounded note",
        },
    )

    assert response.status_code == 500
    detail = response.json()["detail"]
    assert detail["code"] == "confirmation_resolved_audit_mirror_failed"
    assert detail["decision_committed"] is True
    assert detail["retry_requires_exact_payload"] is True
    assert "MiniMax_API_KEY" not in response.text


def test_confirmation_api_rejects_missing_invalid_and_secret_input(
    tmp_path: Path,
    monkeypatch,
):
    runtime, _store, _run, _sessions, bridge, grant = _setup(tmp_path)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    requested = _call(
        bridge,
        grant,
        "confirmation_request",
        REQUEST_ARGUMENTS,
        "call-confirmation-api-validation",
    )
    confirmation_id = requested.details["confirmation"]["confirmation_id"]
    secret = "runtime-confirmation-api-secret"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    client = TestClient(app)

    missing = client.get(
        "/api/agent/confirmations/CONF-000000000000000000000000",
        params={"case_id": CASE_ID},
    )
    invalid = client.get(
        "/api/agent/confirmations/not-a-confirmation",
        params={"case_id": CASE_ID},
    )
    secret_rejected = client.post(
        f"/api/agent/confirmations/{confirmation_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "note": secret,
        },
    )

    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "confirmation_not_found"
    assert invalid.status_code == 400
    assert invalid.json()["detail"]["code"] == "confirmation_id_invalid"
    assert secret_rejected.status_code == 400
    assert secret_rejected.json()["detail"]["code"] == "runtime_secret_input"
    assert secret not in secret_rejected.text
    assert "MiniMax_API_KEY" not in secret_rejected.text
