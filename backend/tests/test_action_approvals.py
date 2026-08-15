import json
from hashlib import sha256
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.main import app
from app.core.config import ActionPolicyProfile
from app.core.paths import RuntimePaths
from app.db.models import (
    ActionApprovalRecord,
    AgentToolCallRecord,
    AuditEventRecord,
    InvestigationRunRecord,
    TaskRecord,
)
from app.db.session import create_session
from app.services.action_approvals import (
    ACTION_APPROVAL_CONSUMED,
    ACTION_APPROVAL_REQUESTED,
    ACTION_APPROVAL_RESOLVED,
    ACTION_APPROVAL_RESULT_RECORDED,
    ActionApprovalBusy,
    ActionApprovalConflict,
    ActionApprovalOrphaned,
    ActionApprovalOutcomeUnknown,
    ActionApprovalService,
    ActionApprovalValidationError,
    build_windows_action,
)
from app.services.action_policy import assess_windows_command
from app.services.cases import create_case_workspace


CASE_ID = "CASE-20260726-ACTION-APPROVAL"
TASK_ID = "TASK-5A-001"
COMMAND = "Stop-Process -Id 4242"


def _setup(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "5A Authority", "TraceUSB Lab")
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        session.add(
            TaskRecord(
                task_id=TASK_ID,
                case_id=CASE_ID,
                title="Validate process termination",
            )
        )
        session.commit()
    return runtime, ActionApprovalService(runtime)


def _action(
    *,
    source_type: str = "direct_command",
    command: str = COMMAND,
    target: str = "PID 4242",
    task_ids: tuple[str, ...] = (TASK_ID,),
):
    return build_windows_action(
        policy_profile=ActionPolicyProfile.COMMERCIAL_5A,
        tool_name="windows_command_execute",
        origin=source_type,
        command_text=command,
        shell_type="powershell",
        timeout_seconds=60,
        cwd_rel="cases/CASE-20260726-ACTION-APPROVAL",
        target=target,
        purpose="Terminate a synthetic lab process after operator approval.",
        task_ids=task_ids,
    )


def _request(
    service: ActionApprovalService,
    *,
    source_ref: str = "DIRECT-REQUEST-001",
    action=None,
):
    action = action or _action()
    return service.request(
        case_id=CASE_ID,
        source_type="direct_command",
        source_ref=source_ref,
        source_run_id="",
        source_tool_call_id="",
        tool_name="windows_command_execute",
        action=action,
        assessment=assess_windows_command(action["command_text"]),
    )


def _approve(
    service: ActionApprovalService,
    approval_id: str,
    *,
    label: str = "local-operator",
):
    return service.resolve(
        case_id=CASE_ID,
        approval_id=approval_id,
        decision="approved",
        operator_label=label,
        note="Synthetic lab approval.",
    )


def _rows(runtime: RuntimePaths):
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        approvals = list(session.exec(select(ActionApprovalRecord)).all())
        audits = list(session.exec(select(AuditEventRecord)).all())
    return approvals, audits


def _mirrored(runtime: RuntimePaths):
    return [
        json.loads(line)
        for line in (runtime.case_dir(CASE_ID) / "audit.log")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    ]


def test_request_is_deterministic_audited_and_exact_replay_is_idempotent(
    tmp_path: Path,
):
    runtime, service = _setup(tmp_path)

    first = _request(service)
    replay = _request(service)

    approval = first["approval"]
    assert first["created"] is True
    assert replay["created"] is False
    assert replay["approval"]["approval_id"] == approval["approval_id"]
    assert approval["status"] == "pending"
    assert approval["risk_tier"] == "critical"
    assert approval["risk_categories"] == ["process_termination"]
    assert approval["confirmed_fact"] is False
    assert approval["one_action"] is True
    assert approval["one_use"] is True
    approvals, audits = _rows(runtime)
    assert len(approvals) == 1
    request_audits = [
        item for item in audits if item.action_type == ACTION_APPROVAL_REQUESTED
    ]
    assert len(request_audits) == 1
    assert request_audits[0].details_json.find(COMMAND) >= 0
    assert [
        item["audit_id"]
        for item in _mirrored(runtime)
        if item["action_type"] == ACTION_APPROVAL_REQUESTED
    ] == [request_audits[0].audit_id]


def test_request_same_source_with_changed_action_conflicts(tmp_path: Path):
    _runtime, service = _setup(tmp_path)
    _request(service)

    with pytest.raises(ActionApprovalConflict):
        _request(
            service,
            action=_action(
                command="Stop-Process -Id 4243",
                target="PID 4243",
            ),
        )


def test_resolve_is_first_write_wins_exact_replay_and_30_minute_ttl(
    tmp_path: Path,
):
    _runtime, service = _setup(tmp_path)
    approval_id = _request(service)["approval"]["approval_id"]

    first = _approve(service, approval_id)
    replay = _approve(service, approval_id)

    approval = first["approval"]
    assert first["already_resolved"] is False
    assert replay["already_resolved"] is True
    assert approval["status"] == "approved"
    assert approval["operator_label"] == "local-operator"
    assert approval["operator_label_is_authenticated_identity"] is False
    resolved_at = approval["resolved_at"]
    expires_at = approval["approval_expires_at"]
    assert resolved_at is not None and expires_at is not None
    assert (
        __import__("datetime").datetime.fromisoformat(expires_at)
        - __import__("datetime").datetime.fromisoformat(resolved_at)
    ) == timedelta(minutes=30)
    assert first["operator_label_is_self_declared"] is True
    assert first["operator_label_is_authenticated_identity"] is False
    with pytest.raises(ActionApprovalConflict):
        service.resolve(
            case_id=CASE_ID,
            approval_id=approval_id,
            decision="rejected",
            operator_label="different-operator",
            note="Must not overwrite.",
        )


def test_consume_is_exact_source_bound_and_one_time(tmp_path: Path):
    _runtime, service = _setup(tmp_path)
    action = _action()
    approval_id = _request(service, action=action)["approval"]["approval_id"]
    _approve(service, approval_id)

    consumed = service.consume(
        case_id=CASE_ID,
        approval_id=approval_id,
        consuming_source_type="direct_command",
        consuming_source_ref="DIRECT-EXECUTION-002",
        action=action,
    )

    assert consumed["approval"]["status"] == "consumed"
    assert consumed["process_creation_allowed"] is True
    with pytest.raises(ActionApprovalConflict):
        service.consume(
            case_id=CASE_ID,
            approval_id=approval_id,
            consuming_source_type="direct_command",
            consuming_source_ref="DIRECT-EXECUTION-002",
            action=action,
        )


@pytest.mark.parametrize(
    ("source_type", "action"),
    [
        ("runtime", None),
        (
            "direct_command",
            _action(command="Stop-Process -Id 9999", target="PID 9999"),
        ),
    ],
)
def test_consume_rejects_cross_source_and_action_mismatch(
    tmp_path: Path,
    source_type: str,
    action,
):
    _runtime, service = _setup(tmp_path)
    approved_action = _action()
    approval_id = _request(service, action=approved_action)["approval"][
        "approval_id"
    ]
    _approve(service, approval_id)

    with pytest.raises(ActionApprovalConflict):
        service.consume(
            case_id=CASE_ID,
            approval_id=approval_id,
            consuming_source_type=source_type,
            consuming_source_ref="RETRY-MISMATCH",
            action=action or approved_action,
        )


def test_expired_approval_is_derived_and_cannot_be_consumed(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import action_approvals

    _runtime, service = _setup(tmp_path)
    action = _action()
    approval_id = _request(service, action=action)["approval"]["approval_id"]
    approved = _approve(service, approval_id)
    expires_at = __import__("datetime").datetime.fromisoformat(
        approved["approval"]["approval_expires_at"]
    )
    monkeypatch.setattr(
        action_approvals,
        "utc_now",
        lambda: expires_at + timedelta(seconds=1),
    )

    current = service.get(case_id=CASE_ID, approval_id=approval_id)
    assert current["approval"]["status"] == "expired"
    assert current["approval"]["durable_status"] == "approved"
    with pytest.raises(ActionApprovalConflict, match="expired"):
        service.consume(
            case_id=CASE_ID,
            approval_id=approval_id,
            consuming_source_type="direct_command",
            consuming_source_ref="DIRECT-EXPIRED",
            action=action,
        )


def test_concurrent_consume_has_exactly_one_winner(tmp_path: Path):
    _runtime, service = _setup(tmp_path)
    action = _action()
    approval_id = _request(service, action=action)["approval"]["approval_id"]
    _approve(service, approval_id)
    barrier = Barrier(2)

    def consume(source_ref: str):
        barrier.wait(timeout=10)
        try:
            ActionApprovalService(service._runtime).consume(
                case_id=CASE_ID,
                approval_id=approval_id,
                consuming_source_type="direct_command",
                consuming_source_ref=source_ref,
                action=action,
            )
            return "consumed"
        except ActionApprovalConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(consume, ("DIRECT-CONCURRENT-A", "DIRECT-CONCURRENT-B"))
        )

    assert sorted(results) == ["conflict", "consumed"]


def test_consume_db_busy_fails_closed(tmp_path: Path):
    runtime, service = _setup(tmp_path)
    action = _action()
    approval_id = _request(service, action=action)["approval"]["approval_id"]
    _approve(service, approval_id)
    db_path = runtime.case_dir(CASE_ID) / "case.db"

    lock = sqlite3.connect(db_path, isolation_level=None)
    try:
        lock.execute("BEGIN IMMEDIATE")
        with pytest.raises(ActionApprovalBusy):
            service.consume(
                case_id=CASE_ID,
                approval_id=approval_id,
                consuming_source_type="direct_command",
                consuming_source_ref="DIRECT-BUSY",
                action=action,
            )
    finally:
        lock.rollback()
        lock.close()
    assert service.get(case_id=CASE_ID, approval_id=approval_id)["approval"][
        "status"
    ] == "approved"


def test_consume_mirror_failure_burns_approval_and_forbids_process(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import action_approvals

    _runtime, service = _setup(tmp_path)
    action = _action()
    approval_id = _request(service, action=action)["approval"]["approval_id"]
    _approve(service, approval_id)
    monkeypatch.setattr(
        action_approvals,
        "mirror_existing_audit_event",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError("simulated consume mirror failure")
        ),
    )

    with pytest.raises(ActionApprovalOutcomeUnknown) as exc_info:
        service.consume(
            case_id=CASE_ID,
            approval_id=approval_id,
            consuming_source_type="direct_command",
            consuming_source_ref="DIRECT-MIRROR-FAIL",
            action=action,
        )

    assert exc_info.value.code == "action_approval_consume_audit_mirror_failed"
    assert service.get(case_id=CASE_ID, approval_id=approval_id)["approval"][
        "status"
    ] == "consumed"
    with pytest.raises(ActionApprovalConflict):
        service.consume(
            case_id=CASE_ID,
            approval_id=approval_id,
            consuming_source_type="direct_command",
            consuming_source_ref="DIRECT-RETRY-FORBIDDEN",
            action=action,
        )


def test_result_is_audited_exact_replay_and_conflict_safe(tmp_path: Path):
    runtime, service = _setup(tmp_path)
    action = _action()
    approval_id = _request(service, action=action)["approval"]["approval_id"]
    _approve(service, approval_id)
    service.consume(
        case_id=CASE_ID,
        approval_id=approval_id,
        consuming_source_type="direct_command",
        consuming_source_ref="DIRECT-RESULT",
        action=action,
    )

    first = service.record_result(
        case_id=CASE_ID,
        approval_id=approval_id,
        consuming_source_ref="DIRECT-RESULT",
        result_status="completed",
    )
    replay = service.record_result(
        case_id=CASE_ID,
        approval_id=approval_id,
        consuming_source_ref="DIRECT-RESULT",
        result_status="completed",
    )

    assert first["already_recorded"] is False
    assert replay["already_recorded"] is True
    with pytest.raises(ActionApprovalConflict):
        service.record_result(
            case_id=CASE_ID,
            approval_id=approval_id,
            consuming_source_ref="DIRECT-RESULT",
            result_status="failed",
        )
    _approvals, audits = _rows(runtime)
    actions = [item.action_type for item in audits]
    assert actions.count(ACTION_APPROVAL_REQUESTED) == 1
    assert actions.count(ACTION_APPROVAL_RESOLVED) == 1
    assert actions.count(ACTION_APPROVAL_CONSUMED) == 1
    assert actions.count(ACTION_APPROVAL_RESULT_RECORDED) == 1


def test_tamper_or_missing_task_authority_fails_closed(tmp_path: Path):
    runtime, service = _setup(tmp_path)
    approval_id = _request(service)["approval"]["approval_id"]
    db_path = runtime.case_dir(CASE_ID) / "case.db"

    with create_session(db_path) as session:
        record = session.get(ActionApprovalRecord, approval_id)
        record.action_digest = "0" * 64
        session.add(record)
        session.commit()
    with pytest.raises(ActionApprovalConflict):
        service.get(case_id=CASE_ID, approval_id=approval_id)

    with create_session(db_path) as session:
        record = session.get(ActionApprovalRecord, approval_id)
        record.action_digest = __import__(
            "app.services.action_approvals",
            fromlist=["action_digest"],
        ).action_digest(json.loads(record.action_json))
        task = session.get(TaskRecord, TASK_ID)
        session.delete(task)
        session.add(record)
        session.commit()
    with pytest.raises(ActionApprovalOrphaned):
        service.get(case_id=CASE_ID, approval_id=approval_id)


def test_cross_case_ref_and_protected_secret_are_rejected(
    tmp_path: Path,
    monkeypatch,
):
    runtime, service = _setup(tmp_path)
    other_case = "CASE-20260726-ACTION-OTHER"
    create_case_workspace(runtime, other_case, "Other", "Other Lab")
    with create_session(runtime.case_dir(other_case) / "case.db") as session:
        session.add(
            TaskRecord(
                task_id="TASK-OTHER",
                case_id=other_case,
                title="Other Case task",
            )
        )
        session.commit()
    with pytest.raises(ActionApprovalValidationError) as cross_case:
        _request(
            service,
            source_ref="DIRECT-CROSS-CASE",
            action=_action(task_ids=("TASK-OTHER",)),
        )
    assert cross_case.value.code == "action_approval_task_invalid"

    secret = "minimax-secret-must-not-persist"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    secret_action = _action(
        command=f"Stop-Process -Id 4242 # {secret}",
    )
    with pytest.raises(ActionApprovalValidationError) as rejected:
        _request(
            service,
            source_ref="DIRECT-SECRET",
            action=secret_action,
        )
    assert rejected.value.code == "runtime_secret_input"
    approvals, _audits = _rows(runtime)
    assert approvals == []


def test_request_recomputes_risk_and_rejects_escaping_cwd(tmp_path: Path):
    _runtime, service = _setup(tmp_path)
    action = _action()

    with pytest.raises(ActionApprovalValidationError) as mismatch:
        service.request(
            case_id=CASE_ID,
            source_type="direct_command",
            source_ref="DIRECT-RISK-MISMATCH",
            source_run_id="",
            source_tool_call_id="",
            tool_name="windows_command_execute",
            action=action,
            assessment=assess_windows_command("Remove-Item C:\\Synthetic"),
        )
    assert mismatch.value.code == "action_approval_risk_invalid"

    with pytest.raises(ActionApprovalValidationError) as escaping:
        build_windows_action(
            policy_profile=ActionPolicyProfile.COMMERCIAL_5A,
            tool_name="windows_command_execute",
            origin="direct_command",
            command_text=COMMAND,
            shell_type="powershell",
            timeout_seconds=60,
            cwd_rel="../outside",
            target="PID 4242",
            purpose="Must fail.",
            task_ids=(TASK_ID,),
        )
    assert escaping.value.code == "action_approval_action_invalid"


def test_runtime_source_requires_matching_durable_run_and_tool_call(
    tmp_path: Path,
):
    runtime, service = _setup(tmp_path)
    action = _action(source_type="runtime")
    input_value = {
        "command_text": action["command_text"],
        "shell_type": action["shell_type"],
        "timeout_seconds": action["timeout_seconds"],
        "target": action["target"],
        "purpose": action["purpose"],
        "evidence_ids": action["evidence_ids"],
        "task_ids": action["task_ids"],
    }
    input_json = json.dumps(
        input_value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    db_path = runtime.case_dir(CASE_ID) / "case.db"
    with create_session(db_path) as session:
        session.add(
            InvestigationRunRecord(
                run_id="RUN-5A-RUNTIME",
                case_id=CASE_ID,
                goal="Test runtime approval authority",
                status="running",
                planner_mode="codex_runtime",
            )
        )
        session.add(
            AgentToolCallRecord(
                tool_call_id="CALL-5A-RUNTIME",
                run_id="RUN-5A-RUNTIME",
                step_id="STEP-5A-RUNTIME",
                case_id=CASE_ID,
                attempt_no=1,
                tool_name="windows_command_execute",
                tool_version="1.0.0",
                category="command",
                status="running",
                idempotency_key="5a-runtime-source",
                input_json=input_json,
                input_sha256=sha256(input_json.encode("utf-8")).hexdigest(),
            )
        )
        session.commit()

    requested = service.request(
        case_id=CASE_ID,
        source_type="runtime",
        source_ref="CALL-5A-RUNTIME",
        source_run_id="RUN-5A-RUNTIME",
        source_tool_call_id="CALL-5A-RUNTIME",
        tool_name="windows_command_execute",
        action=action,
        assessment=assess_windows_command(COMMAND),
    )
    approval_id = requested["approval"]["approval_id"]
    assert requested["approval"]["source_type"] == "runtime"

    with create_session(db_path) as session:
        call = session.get(AgentToolCallRecord, "CALL-5A-RUNTIME")
        call.input_sha256 = "0" * 64
        session.add(call)
        session.commit()
    with pytest.raises(ActionApprovalConflict):
        service.get(case_id=CASE_ID, approval_id=approval_id)

    with create_session(db_path) as session:
        call = session.get(AgentToolCallRecord, "CALL-5A-RUNTIME")
        session.delete(call)
        session.commit()
    with pytest.raises(ActionApprovalOrphaned):
        service.get(case_id=CASE_ID, approval_id=approval_id)


def test_list_is_case_local_and_reports_orphan_without_claiming_fact(
    tmp_path: Path,
):
    runtime, service = _setup(tmp_path)
    approval_id = _request(service)["approval"]["approval_id"]
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        task = session.get(TaskRecord, TASK_ID)
        session.delete(task)
        session.commit()

    listed = service.list(case_id=CASE_ID)

    assert listed["orphaned_count"] == 1
    assert listed["invalid_count"] == 0
    assert listed["approvals"][0]["approval_id"] == approval_id
    assert listed["approvals"][0]["status"] == "orphaned"
    assert listed["confirmed_fact"] is False


def test_case_local_api_lists_reads_resolves_and_rejects_conflict(
    tmp_path: Path,
    monkeypatch,
):
    runtime, service = _setup(tmp_path)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    approval_id = _request(service)["approval"]["approval_id"]
    client = TestClient(app)

    listed = client.get(
        "/api/agent/action-approvals",
        params={"case_id": CASE_ID, "limit": 10},
    )
    detail = client.get(
        f"/api/agent/action-approvals/{approval_id}",
        params={"case_id": CASE_ID},
    )
    resolved = client.post(
        f"/api/agent/action-approvals/{approval_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "operator_label": "api-local-operator",
            "note": "API synthetic approval",
        },
    )
    conflict = client.post(
        f"/api/agent/action-approvals/{approval_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "rejected",
            "operator_label": "api-local-operator",
            "note": "Must not overwrite.",
        },
    )

    assert listed.status_code == 200
    assert listed.json()["approvals"][0]["approval_id"] == approval_id
    assert detail.status_code == 200
    assert detail.json()["approval"]["status"] == "pending"
    assert resolved.status_code == 200
    payload = resolved.json()
    assert payload["approval"]["status"] == "approved"
    assert payload["operator_label_is_self_declared"] is True
    assert payload["operator_label_is_authenticated_identity"] is False
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "action_approval_conflict"


def test_action_approval_api_reports_committed_mirror_failure_and_rejects_secret(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import action_approvals

    runtime, service = _setup(tmp_path)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    approval_id = _request(service)["approval"]["approval_id"]
    secret = "api-action-approval-secret"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    client = TestClient(app)

    rejected = client.post(
        f"/api/agent/action-approvals/{approval_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "operator_label": "api-local-operator",
            "note": secret,
        },
    )
    assert rejected.status_code == 400
    assert rejected.json()["detail"]["code"] == "runtime_secret_input"
    assert secret not in rejected.text

    monkeypatch.setattr(
        action_approvals,
        "mirror_existing_audit_event",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError("simulated API resolve mirror failure")
        ),
    )
    response = client.post(
        f"/api/agent/action-approvals/{approval_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "operator_label": "api-local-operator",
            "note": "bounded note",
        },
    )

    assert response.status_code == 500
    detail = response.json()["detail"]
    assert detail["code"] == "action_approval_resolve_audit_mirror_failed"
    assert detail["decision_committed"] is True
    assert detail["retry_requires_exact_payload"] is True
    assert secret not in response.text
    assert "MiniMax_API_KEY" not in response.text
