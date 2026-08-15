import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.main import app
from app.core.paths import RuntimePaths
from app.db.models import ActionApprovalRecord, TaskRecord
from app.db.session import create_session
from app.services.action_approvals import (
    ActionApprovalConflict,
    ActionApprovalOutcomeUnknown,
    ActionApprovalService,
)
from app.services.cases import create_case_workspace
from app.services.command_executor import (
    CommandActionApprovalRequired,
    CommandExecutionUncertain,
    CommandPolicyContext,
    CommandPolicyContextInvalid,
    execute_command,
)
from app.services.playbooks.windows_quick_triage import WINDOWS_QUICK_TRIAGE_STEPS


CASE_ID = "CASE-20260726-COMMAND-POLICY"
TASK_ID = "TASK-COMMAND-POLICY"
COMMAND_ID = "CMD-POLICY-001"
DANGEROUS_COMMAND = "Stop-Process -Id 4242"


def _setup(tmp_path: Path, monkeypatch):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Command Policy", "TraceUSB Lab")
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        session.add(
            TaskRecord(
                task_id=TASK_ID,
                case_id=CASE_ID,
                title="Synthetic process termination validation",
            )
        )
        session.commit()
    monkeypatch.setenv("TRACEUSB_ACTION_POLICY_PROFILE", "commercial_5a")
    return runtime


def _context(*, approval_id: str = "") -> CommandPolicyContext:
    return CommandPolicyContext(
        source_type="direct_command",
        source_ref=COMMAND_ID,
        target="Synthetic PID 4242",
        purpose="Verify the commercial 5A command gate without a real process kill.",
        task_ids=(TASK_ID,),
        policy_approval_id=approval_id,
    )


def _stub_process(monkeypatch):
    calls: list[list[str]] = []

    def run(invocation, **_kwargs):
        calls.append(list(invocation))
        return subprocess.CompletedProcess(
            invocation,
            0,
            b"synthetic command output\n",
            b"",
        )

    monkeypatch.setattr(
        "app.services.command_executor.subprocess.run",
        run,
    )
    return calls


def _request(runtime: RuntimePaths):
    with pytest.raises(CommandActionApprovalRequired) as exc_info:
        execute_command(
            runtime=runtime,
            case_id=CASE_ID,
            command_id=COMMAND_ID,
            command_text=DANGEROUS_COMMAND,
            policy_context=_context(),
        )
    return exc_info.value


def _direct_api_body() -> dict:
    return {
        "case_id": CASE_ID,
        "command_id": COMMAND_ID,
        "command_text": DANGEROUS_COMMAND,
        "shell_type": "powershell",
        "timeout_seconds": 60,
        "target": "Synthetic PID 4242",
        "purpose": "Verify HTTP 428 approval flow.",
        "task_ids": [TASK_ID],
    }


def test_commercial_high_risk_request_does_not_create_process(
    tmp_path: Path,
    monkeypatch,
):
    runtime = _setup(tmp_path, monkeypatch)
    calls = _stub_process(monkeypatch)

    required = _request(runtime)

    assert calls == []
    approval = required.approval
    assert approval["status"] == "pending"
    assert approval["risk_tier"] == "critical"
    assert approval["risk_categories"] == ["process_termination"]
    assert approval["target"] == "Synthetic PID 4242"
    assert approval["confirmed_fact"] is False
    assert not (
        runtime.case_dir(CASE_ID)
        / "evidence"
        / "commands"
        / f"{COMMAND_ID}.stdout.txt"
    ).exists()


def test_approved_exact_retry_consumes_before_one_process_and_records_result(
    tmp_path: Path,
    monkeypatch,
):
    runtime = _setup(tmp_path, monkeypatch)
    calls = _stub_process(monkeypatch)
    required = _request(runtime)
    approval_id = required.approval["approval_id"]
    ActionApprovalService(runtime).resolve(
        case_id=CASE_ID,
        approval_id=approval_id,
        decision="approved",
        operator_label="synthetic-local-operator",
        note="Allow exactly one synthetic command.",
    )

    result = execute_command(
        runtime=runtime,
        case_id=CASE_ID,
        command_id=COMMAND_ID,
        command_text=DANGEROUS_COMMAND,
        policy_context=_context(approval_id=approval_id),
    )

    assert len(calls) == 1
    assert result.exit_code == 0
    assert result.policy_approval_id == approval_id
    assert len(result.policy_audit_ids) == 4
    current = ActionApprovalService(runtime).get(
        case_id=CASE_ID,
        approval_id=approval_id,
    )["approval"]
    assert current["status"] == "consumed"
    assert current["result_status"] == "completed"
    assert current["consuming_source_ref"] == COMMAND_ID
    assert current["result_command_id"] == COMMAND_ID
    assert current["result_evidence_id"] == result.evidence_id
    with pytest.raises(ActionApprovalConflict):
        execute_command(
            runtime=runtime,
            case_id=CASE_ID,
            command_id="CMD-POLICY-REPLAY",
            command_text=DANGEROUS_COMMAND,
            policy_context=CommandPolicyContext(
                source_type="direct_command",
                source_ref="CMD-POLICY-REPLAY",
                target="Synthetic PID 4242",
                purpose=(
                    "Verify the commercial 5A command gate without a real process kill."
                ),
                task_ids=(TASK_ID,),
                policy_approval_id=approval_id,
            ),
        )
    assert len(calls) == 1


@pytest.mark.parametrize("decision", ["rejected", "approved"])
def test_rejected_or_mismatched_approval_never_creates_process(
    tmp_path: Path,
    monkeypatch,
    decision: str,
):
    runtime = _setup(tmp_path, monkeypatch)
    calls = _stub_process(monkeypatch)
    required = _request(runtime)
    approval_id = required.approval["approval_id"]
    ActionApprovalService(runtime).resolve(
        case_id=CASE_ID,
        approval_id=approval_id,
        decision=decision,
        operator_label="synthetic-local-operator",
        note=f"{decision} for negative test.",
    )
    command = (
        DANGEROUS_COMMAND
        if decision == "rejected"
        else "Stop-Process -Id 9999"
    )

    with pytest.raises(ActionApprovalConflict):
        execute_command(
            runtime=runtime,
            case_id=CASE_ID,
            command_id=COMMAND_ID,
            command_text=command,
            policy_context=_context(approval_id=approval_id),
        )

    assert calls == []


def test_auto_collect_and_prototype_paths_preserve_existing_execution(
    tmp_path: Path,
    monkeypatch,
):
    runtime = _setup(tmp_path, monkeypatch)
    calls = _stub_process(monkeypatch)

    auto = execute_command(
        runtime=runtime,
        case_id=CASE_ID,
        command_id="CMD-AUTO-COLLECT",
        command_text="Get-Process | Select-Object Name,Id",
    )
    monkeypatch.setenv(
        "TRACEUSB_ACTION_POLICY_PROFILE",
        "prototype_full_access",
    )
    prototype = execute_command(
        runtime=runtime,
        case_id=CASE_ID,
        command_id="CMD-PROTOTYPE-DANGEROUS",
        command_text=DANGEROUS_COMMAND,
    )

    assert auto.exit_code == 0
    assert prototype.exit_code == 0
    assert len(calls) == 2
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        assert session.exec(
            select(ActionApprovalRecord)
        ).all() == []


def test_commercial_quick_triage_requires_exact_vetted_command_digest(
    tmp_path: Path,
    monkeypatch,
):
    runtime = _setup(tmp_path, monkeypatch)
    calls = _stub_process(monkeypatch)

    for index, step in enumerate(WINDOWS_QUICK_TRIAGE_STEPS, start=1):
        result = execute_command(
            runtime=runtime,
            case_id=CASE_ID,
            command_id=f"CMD-QT-{index:02d}",
            command_text=step.command_text,
            shell_type=step.shell_type,
            generated_by="windows_quick_triage",
        )
        assert result.exit_code == 0

    with pytest.raises(CommandPolicyContextInvalid, match="reviewed collection digest"):
        execute_command(
            runtime=runtime,
            case_id=CASE_ID,
            command_id="CMD-QT-DRIFT",
            command_text="Get-Process | Select-Object Name,Id",
            generated_by="windows_quick_triage",
        )

    assert len(calls) == len(WINDOWS_QUICK_TRIAGE_STEPS)


def test_consume_mirror_failure_burns_approval_without_process(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import action_approvals

    runtime = _setup(tmp_path, monkeypatch)
    calls = _stub_process(monkeypatch)
    required = _request(runtime)
    approval_id = required.approval["approval_id"]
    ActionApprovalService(runtime).resolve(
        case_id=CASE_ID,
        approval_id=approval_id,
        decision="approved",
        operator_label="synthetic-local-operator",
    )
    real_mirror = action_approvals.mirror_existing_audit_event

    def fail_consume(case_dir, audit_id, **kwargs):
        if "-CON-" in audit_id:
            raise OSError("simulated consume mirror failure")
        return real_mirror(case_dir, audit_id, **kwargs)

    monkeypatch.setattr(
        action_approvals,
        "mirror_existing_audit_event",
        fail_consume,
    )
    with pytest.raises(ActionApprovalOutcomeUnknown):
        execute_command(
            runtime=runtime,
            case_id=CASE_ID,
            command_id=COMMAND_ID,
            command_text=DANGEROUS_COMMAND,
            policy_context=_context(approval_id=approval_id),
        )

    assert calls == []
    current = ActionApprovalService(runtime).get(
        case_id=CASE_ID,
        approval_id=approval_id,
    )["approval"]
    assert current["status"] == "consumed"
    assert current["result_status"] == ""


def test_result_mirror_failure_is_unknown_after_one_process(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import action_approvals

    runtime = _setup(tmp_path, monkeypatch)
    calls = _stub_process(monkeypatch)
    required = _request(runtime)
    approval_id = required.approval["approval_id"]
    ActionApprovalService(runtime).resolve(
        case_id=CASE_ID,
        approval_id=approval_id,
        decision="approved",
        operator_label="synthetic-local-operator",
    )
    real_mirror = action_approvals.mirror_existing_audit_event

    def fail_result(case_dir, audit_id, **kwargs):
        if "-OUT-" in audit_id:
            raise OSError("simulated result mirror failure")
        return real_mirror(case_dir, audit_id, **kwargs)

    monkeypatch.setattr(
        action_approvals,
        "mirror_existing_audit_event",
        fail_result,
    )
    with pytest.raises(CommandExecutionUncertain) as exc_info:
        execute_command(
            runtime=runtime,
            case_id=CASE_ID,
            command_id=COMMAND_ID,
            command_text=DANGEROUS_COMMAND,
            policy_context=_context(approval_id=approval_id),
        )

    assert len(calls) == 1
    assert exc_info.value.result.policy_approval_id == approval_id
    assert exc_info.value.result.disposition == "outcome_unknown"
    current = ActionApprovalService(runtime).get(
        case_id=CASE_ID,
        approval_id=approval_id,
    )["approval"]
    assert current["status"] == "consumed"
    assert current["result_status"] == "completed"


def test_direct_command_api_returns_428_then_executes_only_after_resolution(
    tmp_path: Path,
    monkeypatch,
):
    runtime = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    calls = _stub_process(monkeypatch)
    client = TestClient(app)
    body = _direct_api_body()

    requested = client.post("/api/commands/run", json=body)
    assert requested.status_code == 428
    detail = requested.json()["detail"]
    assert detail["code"] == "action_approval_required"
    assert detail["command_executed"] is False
    assert DANGEROUS_COMMAND not in requested.text
    assert calls == []
    approval_id = detail["approval"]["approval_id"]

    resolved = client.post(
        f"/api/agent/action-approvals/{approval_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "operator_label": "api-synthetic-operator",
            "note": "Approve one exact API command.",
        },
    )
    assert resolved.status_code == 200

    executed = client.post(
        "/api/commands/run",
        json={**body, "policy_approval_id": approval_id},
    )
    assert executed.status_code == 200
    assert executed.json()["policy_approval_id"] == approval_id
    assert len(calls) == 1


def test_direct_command_api_missing_policy_context_fails_before_process(
    tmp_path: Path,
    monkeypatch,
):
    runtime = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    calls = _stub_process(monkeypatch)
    client = TestClient(app)

    response = client.post(
        "/api/commands/run",
        json={
            "case_id": CASE_ID,
            "command_id": COMMAND_ID,
            "command_text": DANGEROUS_COMMAND,
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "command_policy_context_invalid"
    assert calls == []


@pytest.mark.parametrize("mode", ["rejected", "mismatched"])
def test_direct_command_api_rejected_or_mismatched_approval_never_executes(
    tmp_path: Path,
    monkeypatch,
    mode: str,
):
    runtime = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    calls = _stub_process(monkeypatch)
    client = TestClient(app)
    body = _direct_api_body()
    requested = client.post("/api/commands/run", json=body)
    approval_id = requested.json()["detail"]["approval"]["approval_id"]
    resolved = client.post(
        f"/api/agent/action-approvals/{approval_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "rejected" if mode == "rejected" else "approved",
            "operator_label": "api-synthetic-operator",
        },
    )
    assert resolved.status_code == 200
    retry_body = {**body, "policy_approval_id": approval_id}
    if mode == "mismatched":
        retry_body["command_text"] = "Stop-Process -Id 9999"

    response = client.post("/api/commands/run", json=retry_body)

    assert response.status_code == 409
    assert calls == []


def test_direct_command_api_consume_mirror_failure_burns_approval_without_process(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import action_approvals

    runtime = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    calls = _stub_process(monkeypatch)
    client = TestClient(app)
    body = _direct_api_body()
    requested = client.post("/api/commands/run", json=body)
    approval_id = requested.json()["detail"]["approval"]["approval_id"]
    client.post(
        f"/api/agent/action-approvals/{approval_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "operator_label": "api-synthetic-operator",
        },
    )
    real_mirror = action_approvals.mirror_existing_audit_event

    def fail_consume(case_dir, audit_id, **kwargs):
        if "-CON-" in audit_id:
            raise OSError("simulated API consume mirror failure")
        return real_mirror(case_dir, audit_id, **kwargs)

    monkeypatch.setattr(
        action_approvals,
        "mirror_existing_audit_event",
        fail_consume,
    )
    response = client.post(
        "/api/commands/run",
        json={**body, "policy_approval_id": approval_id},
    )

    assert response.status_code == 500
    detail = response.json()["detail"]
    assert detail["command_executed"] is False
    assert detail["retry_forbidden"] is True
    assert calls == []
    current = ActionApprovalService(runtime).get(
        case_id=CASE_ID,
        approval_id=approval_id,
    )["approval"]
    assert current["status"] == "consumed"


def test_direct_command_api_expired_approval_never_executes(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import action_approvals

    runtime = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    calls = _stub_process(monkeypatch)
    client = TestClient(app)
    body = _direct_api_body()
    requested = client.post("/api/commands/run", json=body)
    approval_id = requested.json()["detail"]["approval"]["approval_id"]
    client.post(
        f"/api/agent/action-approvals/{approval_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "operator_label": "api-synthetic-operator",
        },
    )
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    monkeypatch.setattr(action_approvals, "utc_now", lambda: future)

    response = client.post(
        "/api/commands/run",
        json={**body, "policy_approval_id": approval_id},
    )

    assert response.status_code == 409
    assert "expired" in response.json()["detail"]["message"].lower()
    assert calls == []


def test_direct_command_api_result_mirror_failure_reports_unknown_after_one_process(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import action_approvals

    runtime = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("TRACEUSB_HOME", str(runtime.traceusb_home))
    calls = _stub_process(monkeypatch)
    client = TestClient(app)
    body = _direct_api_body()
    requested = client.post("/api/commands/run", json=body)
    approval_id = requested.json()["detail"]["approval"]["approval_id"]
    client.post(
        f"/api/agent/action-approvals/{approval_id}/resolve",
        json={
            "case_id": CASE_ID,
            "decision": "approved",
            "operator_label": "api-synthetic-operator",
        },
    )
    real_mirror = action_approvals.mirror_existing_audit_event

    def fail_result(case_dir, audit_id, **kwargs):
        if "-OUT-" in audit_id:
            raise OSError("simulated API result mirror failure")
        return real_mirror(case_dir, audit_id, **kwargs)

    monkeypatch.setattr(
        action_approvals,
        "mirror_existing_audit_event",
        fail_result,
    )
    response = client.post(
        "/api/commands/run",
        json={**body, "policy_approval_id": approval_id},
    )

    assert response.status_code == 500
    detail = response.json()["detail"]
    assert detail["code"] == "command_policy_outcome_unknown"
    assert detail["approval_id"] == approval_id
    assert detail["command_id"] == COMMAND_ID
    assert detail["evidence_id"]
    assert detail["retry_forbidden"] is True
    assert len(calls) == 1
