import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER, TurnStarted
from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord
from app.db.session import create_session
from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus, canonical_json
from app.services.agent_mcp_sessions import AgentMcpSessionRegistry
from app.services.agent_mcp_sessions import AgentMcpSessionState
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.case_read import list_audit_events, list_tasks
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry, ToolInputInvalid
from app.services.request_pack import (
    build_customer_request_pack,
    render_customer_request_pack_markdown,
)
from app.services.runtime_event_projector import RuntimeEventProjector
from app.services.staged_attachments import stage_attachment
from app.services.tasks import create_task


CASE_ID = "CASE-20260722-RUNTIME-TASK"
RUNTIME_ID = "runtime-task-test"
THREAD_ID = "thread-runtime-task"
TURN_ID = "turn-runtime-task"


def _setup(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case = create_case_workspace(runtime, CASE_ID, "Runtime Task", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Exercise Runtime Task tools")
    )
    lease = store.acquire_runtime_owner(
        CASE_ID, run.run_id, str(uuid4()), owner_observed_pid=4242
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
        user_message="Exercise Runtime Task tools",
    )
    projector.project(
        TurnStarted(thread_id=THREAD_ID, turn_id=TURN_ID, status="inProgress")
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_ID,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, case, store, run, bridge, grant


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
                "model": "runtime-task-test",
            },
            "traceusb/runtimeCallId": call_id,
        },
    )


def _import_evidence(runtime: RuntimePaths, tmp_path: Path):
    source = tmp_path / "customer-router.log"
    source.write_text("customer supplied router NAT log\n", encoding="utf-8")
    return import_file_as_evidence(runtime, CASE_ID, source, "customer_supplement", 1)


def _field_action() -> dict:
    return {
        "schema_version": "traceusb.field_action.v1",
        "why_human_required": "需要现场人员登录物理路由器，TraceUSB 无法远程访问该设备。",
        "target": "EDGE-ROUTER-01 / 机房 A / 网络管理员",
        "preservation_warning": "导出日志前不要重启、清空日志或执行恢复出厂设置。",
        "steps": [
            "记录设备时间、型号、管理地址和当前操作员。",
            "导出指定时间窗的 NAT/session 日志并保留原始文件。",
        ],
        "stop_conditions": [
            "发现导出动作会清空或覆盖现有日志时立即停止。",
            "设备时间或目标身份无法确认时立即停止。",
        ],
        "required_returns": [
            "设备身份、操作员和采集时间截图。",
            "原始 NAT/session 日志文件及导出时间窗。",
        ],
        "authorization_requirements": "需要客户网络管理员批准只读日志导出。",
        "failure_recording": "失败时记录错误页面、设备时间、已执行步骤和可能的 Evidence loss。",
    }


def test_field_action_wire_contract_is_complete_bounded_and_blocking_only(
    tmp_path: Path,
):
    registry = InvestigationToolRegistry(RuntimePaths.from_home(tmp_path / "TraceUSB"))
    valid = {
        "title": "现场导出路由器日志",
        "initial_status": "waiting_customer",
        "blocker_reason": "等待现场人员导出 NAT/session 日志。",
        "field_action": _field_action(),
    }
    assert registry.validate("task_create", "1.0.0", valid).field_action is not None

    invalid_values = [
        {**valid, "initial_status": "ready"},
        {
            **valid,
            "field_action": {
                **_field_action(),
                "steps": [],
            },
        },
        {
            **valid,
            "field_action": {
                **_field_action(),
                "required_returns": [],
            },
        },
        {
            **valid,
            "field_action": {
                **_field_action(),
                "target": f"  {_field_action()['target']}  ",
            },
        },
        {
            **valid,
            "field_action": {
                key: value
                for key, value in _field_action().items()
                if key != "preservation_warning"
            },
        },
    ]
    for value in invalid_values:
        with pytest.raises(ToolInputInvalid):
            registry.validate("task_create", "1.0.0", value)


def test_structured_field_action_replays_and_projects_to_request_pack(
    tmp_path: Path,
):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    arguments = {
        "title": "现场导出路由器日志",
        "priority": 95,
        "initial_status": "waiting_customer",
        "blocker_reason": "等待现场人员导出 NAT/session 日志。",
        "field_action": _field_action(),
    }

    first = _call(bridge, grant, "task_create", arguments, "call-field-action")
    replay = _call(bridge, grant, "task_create", arguments, "call-field-action")
    assert first == replay
    assert len(list_tasks(runtime, CASE_ID)) == 1
    assert len(
        [
            event
            for event in list_audit_events(runtime, CASE_ID)
            if event["action_type"] == "agent.task.created"
        ]
    ) == 1

    pack = build_customer_request_pack(runtime, CASE_ID)
    assert pack["schema_version"] == "traceusb.customer_request_pack.v2"
    assert pack["warnings"] == []
    assert len(pack["items"]) == 1
    item = pack["items"][0]
    assert item["task_id"] == first.details["task"]["task_id"]
    assert item["field_action"] == _field_action()
    assert item["advisory"] is True
    assert item["confirmed_fact"] is False
    markdown = render_customer_request_pack_markdown(pack)
    for marker in (
        "Why Human Required",
        "Target",
        "Preservation Warning",
        "Steps",
        "Stop Conditions",
        "Required Returns",
        "Authorization Requirements",
        "Failure Recording",
    ):
        assert marker in markdown

    staged = stage_attachment(
        runtime,
        CASE_ID,
        "edge-router-session.log",
        BytesIO(b"synthetic NAT session evidence\n"),
    )
    listed = _call(
        bridge,
        grant,
        "staged_attachment_list",
        {},
        "call-field-action-list",
    )
    assert staged.attachment_id in {
        item["attachment_id"] for item in listed.details["attachments"]
    }
    imported = _call(
        bridge,
        grant,
        "evidence_import_staged",
        {
            "attachment_id": staged.attachment_id,
            "source_type": "customer_supplement",
        },
        "call-field-action-import",
    )
    assert len(imported.evidence_refs) == 1
    resumed = _call(
        bridge,
        grant,
        "task_resume",
        {
            "task_id": item["task_id"],
            "new_evidence_id": imported.evidence_refs[0],
        },
        "call-field-action-resume",
    )
    assert resumed.details["to_status"] == "ready"
    assert resumed.evidence_refs == imported.evidence_refs


def test_request_pack_ignores_mismatched_field_action_audit(
    tmp_path: Path,
):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {
            "title": "现场导出路由器日志",
            "initial_status": "waiting_customer",
            "blocker_reason": "等待现场人员导出日志。",
            "field_action": _field_action(),
        },
        "call-field-action-tamper",
    )
    audit_id = created.audit_refs[0]
    with create_session(case.case_dir_abs / "case.db") as session:
        audit = session.get(AuditEventRecord, audit_id)
        assert audit is not None
        details = json.loads(audit.details_json)
        details["task_after"]["source_ref"] = "AGTC-MISMATCH"
        audit.details_json = canonical_json(details)
        session.add(audit)
        session.commit()

    pack = build_customer_request_pack(runtime, CASE_ID)
    assert pack["schema_version"] == "traceusb.customer_request_pack.v1"
    assert pack["items"][0]["field_action"] is None
    assert any("authority mismatch" in warning for warning in pack["warnings"])


def test_request_pack_ignores_tampered_field_action_audit_arguments(
    tmp_path: Path,
):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {
            "title": "现场导出路由器日志",
            "initial_status": "waiting_customer",
            "blocker_reason": "等待现场人员导出日志。",
            "field_action": _field_action(),
        },
        "call-field-action-arguments-tamper",
    )
    audit_id = created.audit_refs[0]
    with create_session(case.case_dir_abs / "case.db") as session:
        audit = session.get(AuditEventRecord, audit_id)
        assert audit is not None
        details = json.loads(audit.details_json)
        details["arguments"]["field_action"]["target"] = "TAMPERED-TARGET"
        audit.details_json = canonical_json(details)
        session.add(audit)
        session.commit()

    pack = build_customer_request_pack(runtime, CASE_ID)
    assert pack["schema_version"] == "traceusb.customer_request_pack.v1"
    assert pack["items"][0]["field_action"] is None
    assert any("authority mismatch" in warning for warning in pack["warnings"])


def test_runtime_task_create_block_resume_evidence_gated_chain(tmp_path: Path):
    runtime, _case, store, run, bridge, grant = _setup(tmp_path)

    created = _call(
        bridge,
        grant,
        "task_create",
        {"title": "核查 router NAT 映射", "priority": 80},
        "call-task-create",
    )
    task_id = created.details["task"]["task_id"]
    assert created.status is ToolCallStatus.COMPLETED
    assert created.details["confirmed_fact"] is False
    assert created.audit_refs[0].startswith("AUD-AGTASK-")
    assert task_id.startswith("TASK-AGENT-")

    blocked = _call(
        bridge,
        grant,
        "task_block",
        {
            "task_id": task_id,
            "to_status": "waiting_customer",
            "blocker_reason": "等待客户提供 router NAT 日志",
        },
        "call-task-block",
    )
    assert blocked.status is ToolCallStatus.COMPLETED
    assert blocked.details["from_status"] == "ready"
    assert blocked.details["to_status"] == "waiting_customer"

    evidence = _import_evidence(runtime, tmp_path)
    resumed = _call(
        bridge,
        grant,
        "task_resume",
        {"task_id": task_id, "new_evidence_id": evidence.evidence_id},
        "call-task-resume",
    )
    assert resumed.status is ToolCallStatus.COMPLETED
    assert resumed.details["from_status"] == "waiting_customer"
    assert resumed.details["to_status"] == "ready"
    assert resumed.evidence_refs == [evidence.evidence_id]

    task = next(item for item in list_tasks(runtime, CASE_ID) if item["task_id"] == task_id)
    assert task["status"] == "ready"
    assert task["blocker_reason"] == ""
    assert task["related_evidence_id"] == evidence.evidence_id
    actions = [
        item["action_type"] for item in list_audit_events(runtime, CASE_ID)
        if item["action_type"].startswith("agent.task.")
    ]
    assert actions == [
        "agent.task.created",
        "agent.task.blocked",
        "agent.task.resumed",
    ]
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert [item.tool_name for item in aggregate.tool_calls] == [
        "task_create",
        "task_block",
        "task_resume",
    ]


def test_runtime_task_create_initial_blocker_and_completed_replay(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    arguments = {
        "title": "等待客户补充 VPN 日志",
        "initial_status": "waiting_customer",
        "blocker_reason": "缺少 VPN 登录日志",
    }

    first = _call(bridge, grant, "task_create", arguments, "call-initial-blocker")
    replay = _call(bridge, grant, "task_create", arguments, "call-initial-blocker")

    assert first == replay
    assert first.details["task"]["status"] == "waiting_customer"
    assert len(list_tasks(runtime, CASE_ID)) == 1
    audits = [
        item for item in list_audit_events(runtime, CASE_ID)
        if item["action_type"] == "agent.task.created"
    ]
    assert len(audits) == 1


def test_runtime_task_lifecycle_start_and_complete_with_evidence(tmp_path: Path):
    runtime, _case, store, run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {"title": "分析客户 router 日志"},
        "call-lifecycle-create",
    )
    task_id = created.details["task"]["task_id"]

    started = _call(
        bridge,
        grant,
        "task_transition",
        {"task_id": task_id, "to_status": "in_progress"},
        "call-lifecycle-start",
    )
    evidence = _import_evidence(runtime, tmp_path)
    completed = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": task_id,
            "to_status": "completed",
            "evidence_ids": [evidence.evidence_id],
        },
        "call-lifecycle-complete",
    )

    assert started.status is ToolCallStatus.COMPLETED
    assert started.details["from_status"] == "ready"
    assert started.details["to_status"] == "in_progress"
    assert completed.status is ToolCallStatus.COMPLETED
    assert completed.details["from_status"] == "in_progress"
    assert completed.details["to_status"] == "completed"
    assert completed.details["workflow_state_not_confirmed_fact"] is True
    assert completed.evidence_refs == [evidence.evidence_id]
    assert next(
        item for item in list_tasks(runtime, CASE_ID) if item["task_id"] == task_id
    )["status"] == "completed"
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert [item.tool_name for item in aggregate.tool_calls] == [
        "task_create",
        "task_transition",
        "task_transition",
    ]


def test_runtime_task_lifecycle_failed_restart_requires_reason(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {"title": "执行受控分析"},
        "call-failed-create",
    )
    task_id = created.details["task"]["task_id"]
    _call(
        bridge,
        grant,
        "task_transition",
        {"task_id": task_id, "to_status": "in_progress"},
        "call-failed-start",
    )
    failed = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": task_id,
            "to_status": "failed",
            "reason": "目标日志格式暂不受支持",
        },
        "call-failed-conclude",
    )
    rejected = _call(
        bridge,
        grant,
        "task_transition",
        {"task_id": task_id, "to_status": "in_progress"},
        "call-failed-restart-rejected",
    )
    restarted = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": task_id,
            "to_status": "in_progress",
            "reason": "已切换为 generic_log parser",
        },
        "call-failed-restart",
    )

    assert failed.status is ToolCallStatus.COMPLETED
    assert failed.details["reason"] == "目标日志格式暂不受支持"
    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "task_reason_required"
    assert restarted.status is ToolCallStatus.COMPLETED
    assert restarted.details["from_status"] == "failed"
    assert restarted.details["to_status"] == "in_progress"
    assert next(
        item for item in list_tasks(runtime, CASE_ID) if item["task_id"] == task_id
    )["status"] == "in_progress"


def test_runtime_task_lifecycle_excludes_only_current_run_runtime_task(tmp_path: Path):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {"title": "当前 Run 重复线索"},
        "call-exclude-create",
    )
    excluded = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": created.details["task"]["task_id"],
            "to_status": "excluded",
            "reason": "与当前 Run 已有 Task 重复",
        },
        "call-exclude-current-run",
    )
    manual = create_task(
        case.case_dir_abs,
        CASE_ID,
        "人工保留 Task",
        source="manual",
    )
    rejected = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": manual["task_id"],
            "to_status": "excluded",
            "reason": "模型不得排除人工 Task",
        },
        "call-exclude-manual-rejected",
    )

    assert excluded.status is ToolCallStatus.COMPLETED
    assert excluded.details["to_status"] == "excluded"
    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "task_exclusion_not_authorized"
    manual_after = next(
        item for item in list_tasks(runtime, CASE_ID)
        if item["task_id"] == manual["task_id"]
    )
    assert manual_after["status"] == "ready"


def test_runtime_task_lifecycle_exclusion_rejects_mismatched_create_outcome(
    tmp_path: Path,
    monkeypatch,
):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {"title": "Outcome authority mismatch"},
        "call-exclude-outcome-create",
    )
    task_id = created.details["task"]["task_id"]
    task_service = bridge._tools._task_service
    source_call_id = created.details["source_tool_call_id"]
    source_outcome = task_service._store.get_runtime_outcome(
        CASE_ID,
        source_call_id,
    )
    assert source_outcome is not None
    mismatched_details = dict(source_outcome.details)
    mismatched_details["task"] = {
        **mismatched_details["task"],
        "task_id": "TASK-AGENT-MISMATCH",
    }
    mismatched_outcome = source_outcome.model_copy(
        update={"details": mismatched_details}
    )
    monkeypatch.setattr(
        task_service._store,
        "get_runtime_outcome",
        lambda *_args, **_kwargs: mismatched_outcome,
    )

    rejected = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": task_id,
            "to_status": "excluded",
            "reason": "必须拒绝损坏的 create authority",
        },
        "call-exclude-outcome-rejected",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "task_exclusion_not_authorized"
    assert next(
        item for item in list_tasks(runtime, CASE_ID) if item["task_id"] == task_id
    )["status"] == "ready"


def test_runtime_task_lifecycle_rejects_terminal_and_tampered_evidence(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {"title": "Evidence-gated completion"},
        "call-terminal-create",
    )
    task_id = created.details["task"]["task_id"]
    _call(
        bridge,
        grant,
        "task_transition",
        {"task_id": task_id, "to_status": "in_progress"},
        "call-terminal-start",
    )
    evidence = _import_evidence(runtime, tmp_path)
    (runtime.traceusb_home / evidence.stored_rel_path).write_text(
        "tampered\n", encoding="utf-8"
    )
    rejected = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": task_id,
            "to_status": "completed",
            "evidence_ids": [evidence.evidence_id],
        },
        "call-terminal-tamper",
    )
    failed = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": task_id,
            "to_status": "failed",
            "reason": "Evidence integrity check failed",
        },
        "call-terminal-failed",
    )
    terminal_rejected = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": task_id,
            "to_status": "completed",
            "evidence_ids": [evidence.evidence_id],
        },
        "call-terminal-after-failed",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "task_evidence_invalid"
    assert failed.status is ToolCallStatus.COMPLETED
    assert terminal_rejected.status is ToolCallStatus.FAILED
    assert terminal_rejected.error_code == "task_evidence_invalid"

    excluded_source = _call(
        bridge,
        grant,
        "task_create",
        {"title": "Terminal excluded Task"},
        "call-excluded-terminal-create",
    )
    excluded_id = excluded_source.details["task"]["task_id"]
    _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": excluded_id,
            "to_status": "excluded",
            "reason": "当前 Run 内重复 Task",
        },
        "call-excluded-terminal",
    )
    excluded_rejected = _call(
        bridge,
        grant,
        "task_transition",
        {"task_id": excluded_id, "to_status": "in_progress"},
        "call-excluded-restart-rejected",
    )
    assert excluded_rejected.status is ToolCallStatus.FAILED
    assert excluded_rejected.error_code == "task_already_terminal"


def test_runtime_task_lifecycle_mirror_failure_is_outcome_unknown(tmp_path: Path, monkeypatch):
    from app.services import runtime_tasks

    runtime, _case, store, run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {"title": "Mirror failure lifecycle Task"},
        "call-lifecycle-mirror-create",
    )

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated lifecycle audit mirror failure")

    monkeypatch.setattr(runtime_tasks, "mirror_existing_audit_event", fail_mirror)
    outcome = _call(
        bridge,
        grant,
        "task_transition",
        {
            "task_id": created.details["task"]["task_id"],
            "to_status": "in_progress",
        },
        "call-lifecycle-mirror-start",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcome.error_code == "tool_outcome_unknown"
    task = next(
        item for item in list_tasks(runtime, CASE_ID)
        if item["task_id"] == created.details["task"]["task_id"]
    )
    assert task["status"] == "in_progress"
    assert any(
        item["action_type"] == "agent.task.transitioned"
        for item in list_audit_events(runtime, CASE_ID)
    )
    assert bridge.sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    assert store.get_run(CASE_ID, run.run_id).tool_calls[-1].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_runtime_task_resume_rejects_tampered_evidence_without_mutation(tmp_path: Path):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {
            "title": "等待 Evidence",
            "initial_status": "blocked",
            "blocker_reason": "Evidence 尚未到达",
        },
        "call-create-tamper",
    )
    task_id = created.details["task"]["task_id"]
    evidence = _import_evidence(runtime, tmp_path)
    stored = runtime.traceusb_home / evidence.stored_rel_path
    stored.write_text("tampered\n", encoding="utf-8")

    rejected = _call(
        bridge,
        grant,
        "task_resume",
        {"task_id": task_id, "new_evidence_id": evidence.evidence_id},
        "call-resume-tamper",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "task_evidence_invalid"
    task = next(item for item in list_tasks(runtime, CASE_ID) if item["task_id"] == task_id)
    assert task["status"] == "blocked"
    assert not any(
        item["action_type"] == "agent.task.resumed"
        for item in list_audit_events(runtime, CASE_ID)
    )
    assert case.case_dir_abs.is_dir()


def test_runtime_task_resume_rejects_cross_case_evidence(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    created = _call(
        bridge,
        grant,
        "task_create",
        {
            "title": "等待当前 Case Evidence",
            "initial_status": "waiting_customer",
            "blocker_reason": "缺少当前 Case 客户资料",
        },
        "call-create-cross-case",
    )
    other_case = create_case_workspace(
        runtime, "CASE-20260722-RUNTIME-TASK-OTHER", "Other", "Other Lab"
    )
    source = tmp_path / "other-case.log"
    source.write_text("other case evidence\n", encoding="utf-8")
    evidence = import_file_as_evidence(
        runtime, other_case.case_id, source, "customer_supplement", 1
    )

    rejected = _call(
        bridge,
        grant,
        "task_resume",
        {
            "task_id": created.details["task"]["task_id"],
            "new_evidence_id": evidence.evidence_id,
        },
        "call-resume-cross-case",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "task_evidence_invalid"


def test_runtime_task_secret_input_is_rejected_without_persistence(
    tmp_path: Path, monkeypatch
):
    secret = "runtime-task-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)

    rejected = _call(
        bridge,
        grant,
        "task_create",
        {"title": f"do not persist {secret}"},
        "call-task-secret",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "runtime_secret_input"
    assert list_tasks(runtime, CASE_ID) == []
    assert secret not in str(rejected)


def test_runtime_task_audit_mirror_failure_becomes_outcome_unknown(
    tmp_path: Path, monkeypatch
):
    from app.services import runtime_tasks

    runtime, _case, store, run, bridge, grant = _setup(tmp_path)

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated audit mirror failure")

    monkeypatch.setattr(runtime_tasks, "mirror_existing_audit_event", fail_mirror)
    outcome = _call(
        bridge,
        grant,
        "task_create",
        {"title": "DB commit survives mirror failure"},
        "call-task-mirror-failure",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcome.error_code == "tool_outcome_unknown"
    assert len(list_tasks(runtime, CASE_ID)) == 1
    task_audits = [
        item for item in list_audit_events(runtime, CASE_ID)
        if item["action_type"] == "agent.task.created"
    ]
    assert len(task_audits) == 1
    assert bridge.sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.tool_calls[-1].status is ToolCallStatus.OUTCOME_UNKNOWN
