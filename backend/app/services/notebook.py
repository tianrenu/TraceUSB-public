from __future__ import annotations

from typing import Any

from app.core.paths import RuntimePaths
from app.services.ai_context import list_agent_loop_contexts, read_agent_loop_context
from app.services.case_read import list_audit_events
from app.services.case_status import build_case_status
from app.services.timeline import build_case_timeline
from app.services.mission_control import build_case_mission


def build_case_notebook(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    status = build_case_status(runtime, case_id)
    context_listing = list_agent_loop_contexts(runtime, case_id)
    recent_context = _recent_ai_context(runtime, case_id, context_listing)
    timeline = build_case_timeline(runtime, case_id)
    audit_events = list_audit_events(runtime, case_id)
    timeline_highlights = timeline.get("events", [])[-12:]
    investigation_state = _investigation_state(status, recent_context)
    workflow_guidance = _workflow_guidance(status, recent_context, investigation_state)
    mission_status = {
        **status,
        "workflow_guidance": workflow_guidance,
    }
    mission = build_case_mission(
        runtime,
        case_id,
        case_status=mission_status,
        audit_events=audit_events,
    )

    return {
        "case_id": case_id,
        "case": status["case"],
        "summary_counts": status["summary_counts"],
        "investigation_state": investigation_state,
        "blockers": status["blockers"],
        "top_recommended_tasks": status["top_recommended_tasks"],
        "task_groups": status["task_groups"],
        "recent_evidence": status["recent_evidence"],
        "recent_commands": status["recent_commands"],
        "recent_ai_context": recent_context,
        "workflow_guidance": workflow_guidance,
        "mission": mission,
        "operator_checklist": _operator_checklist(
            status,
            recent_context,
            audit_events,
            investigation_state,
        ),
        "timeline_highlights": timeline_highlights,
        "progress_note_markdown": status["progress_note_markdown"],
        "advisory_task_drafts": _advisory_task_drafts(recent_context),
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
        "warnings": context_listing.get("warnings", []),
    }


def _recent_ai_context(
    runtime: RuntimePaths,
    case_id: str,
    context_listing: dict[str, Any],
) -> dict[str, Any] | None:
    contexts = context_listing.get("contexts") or []
    if not contexts:
        return None

    summary = contexts[0]
    detail = read_agent_loop_context(runtime, case_id, summary["context_id"])
    return {
        "context_id": summary["context_id"],
        "objective": summary.get("objective", ""),
        "status": summary.get("status", ""),
        "step_count": summary.get("step_count", 0),
        "evidence_ids": summary.get("evidence_ids", []),
        "rel_path": summary.get("rel_path", ""),
        "abs_path": summary.get("abs_path", ""),
        "sha256": summary.get("sha256", ""),
        "created_at": summary.get("created_at", ""),
        "advisory_fields": _context_advisory_fields(detail),
        "stop_summary": _latest_stop_summary(detail),
        "next_steps": _latest_next_steps(detail),
    }


def _context_advisory_fields(detail: dict[str, Any]) -> list[str]:
    fields: list[str] = []
    for step in detail.get("steps", []):
        if not isinstance(step, dict):
            continue
        for field in step.get("advisory_fields", []):
            normalized = str(field)
            if normalized not in fields:
                fields.append(normalized)
    return fields


def _latest_stop_summary(detail: dict[str, Any]) -> str:
    for step in reversed(detail.get("steps", [])):
        if isinstance(step, dict) and step.get("action") == "stop":
            return str(step.get("summary") or "")
    return ""


def _latest_next_steps(detail: dict[str, Any]) -> list[str]:
    for step in reversed(detail.get("steps", [])):
        if isinstance(step, dict) and step.get("action") == "stop":
            values = step.get("next_steps")
            if isinstance(values, list):
                return [str(item) for item in values if str(item).strip()]
    return []


def _advisory_task_drafts(
    recent_context: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not recent_context:
        return []

    drafts: list[dict[str, Any]] = []
    context_id = recent_context["context_id"]
    for index, title in enumerate(recent_context.get("next_steps", [])[:5], start=1):
        draft_id = f"TASKDRAFT-{context_id}-{index:02d}"
        drafts.append(
            {
                "draft_id": draft_id,
                "title": title,
                "source": "ai_context",
                "source_ref": context_id,
                "evidence_ids": recent_context.get("evidence_ids", []),
                "advisory": True,
                "requires_explicit_create": True,
                "create_payload": {
                    "title": title,
                    "status": "ready",
                    "priority": 50,
                    "blocker_reason": "",
                    "related_evidence_id": None,
                    "source": "ai_recommendation",
                    "source_ref": context_id,
                },
            }
        )
    return drafts


def _investigation_state(
    status: dict[str, Any],
    recent_context: dict[str, Any] | None,
) -> dict[str, Any]:
    counts = status["summary_counts"]
    has_blockers = len(status.get("blockers", [])) > 0
    has_ready_work = len(status.get("top_recommended_tasks", [])) > 0
    if has_blockers and not has_ready_work:
        phase = "blocked"
    elif has_ready_work or counts.get("commands", 0) > 0:
        phase = "active_investigation"
    elif counts.get("evidence", 0) > 0:
        phase = "evidence_review"
    else:
        phase = "empty"

    return {
        "current_phase": phase,
        "has_blockers": has_blockers,
        "has_recent_ai_context": recent_context is not None,
        "has_progress_note": bool(str(status.get("progress_note_markdown", "")).strip()),
    }


def _workflow_guidance(
    status: dict[str, Any],
    recent_context: dict[str, Any] | None,
    investigation_state: dict[str, Any],
) -> dict[str, Any]:
    counts = status["summary_counts"]
    blockers = status.get("blockers", [])
    top_tasks = status.get("top_recommended_tasks", [])
    recent_evidence = status.get("recent_evidence", [])
    recent_commands = status.get("recent_commands", [])

    blocking_reasons = [_blocking_reason_item(item) for item in blockers]
    required_inputs = [_required_input_item(item) for item in blockers]
    recommended_actions: list[dict[str, Any]] = []

    if blockers:
        recommended_actions.append(
            _guidance_action(
                action_id="GUIDE-BLOCKER-REQUEST-PACK",
                action_type="blocker_recovery",
                title="生成 Customer Request Pack，并等待客户补充 Evidence",
                reason=(
                    f"当前有 {len(blockers)} 个 blocker，需要先明确客户应补充的日志、"
                    "授权或设备信息。"
                ),
                priority=90,
                task_refs=_ordered_unique(item.get("task_id") for item in blockers),
                evidence_refs=_ordered_unique(
                    evidence_id
                    for item in blockers
                    for evidence_id in item.get("evidence_ids", [])
                ),
            )
        )

    if top_tasks:
        recommended_actions.append(
            _guidance_action(
                action_id="GUIDE-READY-TASKS",
                action_type="task_execution",
                title="继续推进 ready / in_progress Task",
                reason="仍存在可执行 Task，可与 blocker 补资料并行推进。",
                priority=80,
                task_refs=[task["task_id"] for task in top_tasks if task.get("task_id")],
                evidence_refs=_ordered_unique(
                    task.get("related_evidence_id") for task in top_tasks
                ),
            )
        )

    if recent_context:
        recommended_actions.append(
            _guidance_action(
                action_id="GUIDE-RECENT-AI-CONTEXT",
                action_type="ai_context_review",
                title="复核最近 AI Context 的 advisory next_steps",
                reason="最近 Agent Loop 已保存 context，可用于恢复调查思路，但不能直接作为 confirmed fact。",
                priority=70,
                evidence_refs=recent_context.get("evidence_ids", []),
                context_refs=[recent_context["context_id"]],
                artifact_refs=[
                    {
                        "kind": "ai_context",
                        "rel_path": recent_context.get("rel_path", ""),
                        "sha256": recent_context.get("sha256", ""),
                    }
                ],
            )
        )

    if not blockers and not top_tasks and counts.get("evidence", 0) > 0:
        recommended_actions.append(
            _guidance_action(
                action_id="GUIDE-EVIDENCE-REVIEW",
                action_type="evidence_review",
                title="Review Evidence、Timeline 和 Traceability 后决定下一步",
                reason="当前已有 Evidence，但没有 ready Task 或 blocker；应先确认是否需要补建 Task。",
                priority=60,
                evidence_refs=[
                    item["evidence_id"]
                    for item in recent_evidence[-5:]
                    if item.get("evidence_id")
                ],
            )
        )

    if not blockers and counts.get("evidence", 0) == 0:
        recommended_actions.append(
            _guidance_action(
                action_id="GUIDE-IMPORT-EVIDENCE",
                action_type="evidence_import",
                title="导入通报、日志或内置 synthetic scenario",
                reason="当前 Case 尚无 Evidence；需要先建立可追溯输入，再推进分析。",
                priority=100,
            )
        )
        required_inputs.append(
            {
                "input_id": "INPUT-INITIAL-EVIDENCE",
                "source": "case_empty",
                "title": "通报 IOC、客户日志、主机采集结果或 synthetic scenario",
                "task_id": "",
                "evidence_ids": [],
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    if not recommended_actions:
        recommended_actions.append(
            _guidance_action(
                action_id="GUIDE-REVIEW-AND-ARCHIVE",
                action_type="review_or_archive",
                title="生成 Investigation Review 或 Case Archive 前做人工复核",
                reason="当前没有明显 ready Task 或 blocker；可复核 evidence-gated 结论后进入报告或归档。",
                priority=50,
                evidence_refs=[
                    item["evidence_id"]
                    for item in recent_evidence[-5:]
                    if item.get("evidence_id")
                ],
            )
        )

    if recent_commands and not recent_context:
        recommended_actions.append(
            _guidance_action(
                action_id="GUIDE-COMMAND-OUTPUT-REVIEW",
                action_type="command_output_review",
                title="复核最近 Command stdout / stderr artifact",
                reason="已有 Command 记录但没有最近 AI Context；应先回看原始输出和 Evidence ID。",
                priority=55,
                evidence_refs=_ordered_unique(
                    item.get("evidence_id") for item in recent_commands[-5:]
                ),
                artifact_refs=[
                    {
                        "kind": "command_stdout",
                        "rel_path": item.get("stdout_rel_path", ""),
                        "sha256": item.get("stdout_sha256", ""),
                    }
                    for item in recent_commands[-3:]
                    if item.get("stdout_rel_path")
                ],
            )
        )

    return {
        "schema_version": "traceusb.workflow_guidance.v1",
        "current_phase": investigation_state["current_phase"],
        "phase_label": _phase_label(investigation_state["current_phase"]),
        "summary": _guidance_summary(counts, blockers, top_tasks, recent_context),
        "recommended_next_actions": recommended_actions[:6],
        "blocking_reasons": blocking_reasons,
        "required_inputs": required_inputs,
        "advisory": True,
        "confirmed_fact": False,
        "requires_operator_decision": True,
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }


def _guidance_action(
    *,
    action_id: str,
    action_type: str,
    title: str,
    reason: str,
    priority: int,
    task_refs: list[str] | None = None,
    evidence_refs: list[str] | None = None,
    context_refs: list[str] | None = None,
    artifact_refs: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "action_id": action_id,
        "action_type": action_type,
        "title": title,
        "reason": reason,
        "priority": priority,
        "task_refs": task_refs or [],
        "evidence_refs": evidence_refs or [],
        "context_refs": context_refs or [],
        "artifact_refs": artifact_refs or [],
        "advisory": True,
        "confirmed_fact": False,
        "requires_explicit_operator_action": True,
    }


ANALYSIS_ACTIONS = {
    "nat_trace.committed",
    "quick_triage.completed",
    "triage_correlation.completed",
    "persistence_analysis.completed",
    "web_log_analysis.committed",
    "linux_triage_analysis.committed",
    "windows_events.parsed",
    "evtx.events.parsed",
}
REVIEW_ACTIONS = {"report.review.saved"}
FINAL_REPORT_ACTIONS = {
    "report.final_draft.saved",
    "report.final_draft_docx.saved",
    "report.final_draft_pdf.saved",
}
ARCHIVE_ACTIONS = {"case.archive.exported"}
BUNDLE_ACTIONS = {"export.bundle.saved"}
REQUEST_PACK_ACTIONS = {"report.request_pack.saved"}
BLOCKER_RECOVERY_ACTIONS = {"blocker.recovery.linked"}

CHECKLIST_NAVIGATION_HINTS = {
    "first_run_readiness": {
        "target_section": "settings",
        "target_label": "Settings",
        "target_panel": "First-Run Readiness",
    },
    "case_started": {
        "target_section": "dashboard",
        "target_label": "案件首页",
        "target_panel": "Case Status / Task Board",
    },
    "evidence_intake": {
        "target_section": "log-import",
        "target_label": "日志导入",
        "target_panel": "Browser Upload / ZIP Bundle / Field Mapping",
    },
    "analysis_traceability": {
        "target_section": "case-graph",
        "target_label": "Graph",
        "target_panel": "Traceability / Analysis",
    },
    "task_and_blocker_control": {
        "target_section": "dashboard",
        "target_label": "案件首页",
        "target_panel": "Task Board",
    },
    "customer_request_and_blocker_recovery": {
        "target_section": "investigation-notebook",
        "target_label": "Notebook",
        "target_panel": "Customer Request / Blocker Recovery",
    },
    "ai_context_and_command_review": {
        "target_section": "command-center",
        "target_label": "Command",
        "target_panel": "AI Context / Direct Command",
    },
    "investigation_review": {
        "target_section": "investigation-notebook",
        "target_label": "Notebook",
        "target_panel": "Investigation Review",
    },
    "final_report_draft": {
        "target_section": "investigation-notebook",
        "target_label": "Notebook",
        "target_panel": "Final Report Draft",
    },
    "archive_handoff": {
        "target_section": "investigation-notebook",
        "target_label": "Notebook",
        "target_panel": "Case Archive / Handoff",
    },
}


def _operator_checklist(
    status: dict[str, Any],
    recent_context: dict[str, Any] | None,
    audit_events: list[dict[str, Any]],
    investigation_state: dict[str, Any],
) -> dict[str, Any]:
    counts = status["summary_counts"]
    blockers = status.get("blockers", [])
    top_tasks = status.get("top_recommended_tasks", [])
    recent_evidence = status.get("recent_evidence", [])
    recent_commands = status.get("recent_commands", [])

    analysis_done = counts.get("graph_nodes", 0) > 0 or counts.get("graph_edges", 0) > 0
    analysis_done = analysis_done or _has_audit_action(audit_events, ANALYSIS_ACTIONS)
    review_done = _has_audit_action(audit_events, REVIEW_ACTIONS)
    final_report_done = _has_audit_action(audit_events, FINAL_REPORT_ACTIONS)
    archive_done = _has_audit_action(audit_events, ARCHIVE_ACTIONS)
    bundle_done = _has_audit_action(audit_events, BUNDLE_ACTIONS)
    request_pack_done = _has_audit_action(audit_events, REQUEST_PACK_ACTIONS)
    blocker_recovery_done = _has_audit_action(audit_events, BLOCKER_RECOVERY_ACTIONS)

    stages = [
        _checklist_stage(
            stage_id="first_run_readiness",
            label="First-Run Readiness",
            status="manual_check",
            reason=(
                "Readiness 是系统级检查，Notebook 不调用 readiness endpoint；"
                "操作员需在 Settings 手动确认 runtime、manifest、path、MiniMax bool-only 和 admin status。"
            ),
            next_action="打开 Settings / First-Run Readiness，保存真实介质或目标主机验证输出。",
            requires_operator_check=True,
        ),
        _checklist_stage(
            stage_id="case_started",
            label="Case Started",
            status="done",
            reason=f"当前 Notebook 已绑定 Case {status['case']['case_id']}。",
            next_action="继续核对 Active Case、客户名称和案件目录是否符合现场上下文。",
        ),
        _checklist_stage(
            stage_id="evidence_intake",
            label="Evidence Intake",
            status="done" if counts.get("evidence", 0) > 0 else "active",
            reason=(
                f"当前有 {counts.get('evidence', 0)} 条 Evidence。"
                if counts.get("evidence", 0) > 0
                else "当前 Case 还没有 Evidence，调查链路缺少可追溯输入。"
            ),
            next_action=(
                "使用 Log Import / Browser Upload / ZIP Bundle Import 继续导入客户日志或通报资料。"
                if counts.get("evidence", 0) == 0
                else "复核 Evidence ID、SHA256、source_type 和 raw artifact，必要时进行 Field Mapping。"
            ),
            evidence_refs=[
                item["evidence_id"] for item in recent_evidence[-5:] if item.get("evidence_id")
            ],
        ),
        _checklist_stage(
            stage_id="analysis_traceability",
            label="Analysis & Traceability",
            status="done"
            if analysis_done
            else ("active" if counts.get("evidence", 0) > 0 else "pending"),
            reason=(
                "Graph 或 analysis audit 已存在，可通过 Traceability 回看 Evidence ID。"
                if analysis_done
                else (
                    "已有 Evidence，但尚未看到 Graph / analysis audit；可选择 NAT Trace、Web Log、"
                    "Linux Quick Triage 或 Windows triage。"
                    if counts.get("evidence", 0) > 0
                    else "等待 Evidence 导入后再推进 analysis。"
                )
            ),
            next_action=(
                "在 Traceability Drawer 复核 confirmed fact 是否 Evidence-backed。"
                if analysis_done
                else "选择与 Evidence source_type 匹配的 deterministic analysis preview。"
            ),
            evidence_refs=[
                item["evidence_id"] for item in recent_evidence[-5:] if item.get("evidence_id")
            ],
            audit_actions=_audit_actions_present(audit_events, ANALYSIS_ACTIONS),
        ),
        _checklist_stage(
            stage_id="task_and_blocker_control",
            label="Task / Blocker Control",
            status="active"
            if blockers or top_tasks
            else ("done" if counts.get("tasks", 0) > 0 else "pending"),
            reason=_task_blocker_reason(counts, blockers, top_tasks),
            next_action=_task_blocker_next_action(blockers, top_tasks),
            task_refs=_ordered_unique(
                [
                    *(item.get("task_id") for item in blockers),
                    *(item.get("task_id") for item in top_tasks),
                ]
            ),
            evidence_refs=_ordered_unique(
                [
                    *(item.get("related_evidence_id") for item in top_tasks),
                    *(
                        evidence_id
                        for blocker in blockers
                        for evidence_id in blocker.get("evidence_ids", [])
                    ),
                ]
            ),
        ),
        _checklist_stage(
            stage_id="customer_request_and_blocker_recovery",
            label="Customer Request / Blocker Recovery",
            status="active"
            if blockers
            else ("done" if blocker_recovery_done else "pending"),
            reason=_customer_request_reason(
                blockers,
                request_pack_done=request_pack_done,
                blocker_recovery_done=blocker_recovery_done,
            ),
            next_action=(
                "生成或复核 Customer Request Pack；客户回复必须先作为 Evidence 导入，再显式关联 blocker。"
                if blockers
                else "如后续出现 waiting_customer / blocked Task，再按 Request Pack -> Evidence -> Recovery Link 处理。"
            ),
            task_refs=[item["task_id"] for item in blockers if item.get("task_id")],
            evidence_refs=_ordered_unique(
                evidence_id
                for blocker in blockers
                for evidence_id in blocker.get("evidence_ids", [])
            ),
            audit_actions=_audit_actions_present(
                audit_events,
                REQUEST_PACK_ACTIONS | BLOCKER_RECOVERY_ACTIONS,
            ),
        ),
        _checklist_stage(
            stage_id="ai_context_and_command_review",
            label="AI Context / Command Review",
            status="done"
            if recent_context
            else ("active" if recent_commands else "pending"),
            reason=(
                f"最近 AI Context {recent_context['context_id']} 已保存，"
                "next_steps 仍是 advisory / not confirmed。"
                if recent_context
                else (
                    f"已有 {len(recent_commands)} 条 recent Command，需要复核 stdout / stderr artifact。"
                    if recent_commands
                    else "尚未看到 recent AI Context 或 Command。"
                )
            ),
            next_action=(
                "复核 AI rationale、next_steps 和 Evidence refs，必要时显式创建 Task。"
                if recent_context
                else "如需主机活体信息，在 Command Center 执行 AI Direct Command 并保存上下文。"
            ),
            evidence_refs=_ordered_unique(
                [
                    *(recent_context.get("evidence_ids", []) if recent_context else []),
                    *(item.get("evidence_id") for item in recent_commands[-5:]),
                ]
            ),
            context_refs=[recent_context["context_id"]] if recent_context else [],
        ),
        _checklist_stage(
            stage_id="investigation_review",
            label="Investigation Review",
            status="done"
            if review_done
            else (
                "active"
                if counts.get("evidence", 0) > 0 or counts.get("commands", 0) > 0
                else "pending"
            ),
            reason=(
                "Investigation Review artifact 已保存。"
                if review_done
                else "Review Export 尚未保存；它用于内部复盘，不是最终客户正式报告。"
            ),
            next_action=(
                "检查 review trace path、confirmed facts 和 hypotheses 边界。"
                if review_done
                else "在 Notebook 生成 Investigation Review Export，用于人工复核。"
            ),
            audit_actions=_audit_actions_present(audit_events, REVIEW_ACTIONS),
        ),
        _checklist_stage(
            stage_id="final_report_draft",
            label="Final Report Draft",
            status="done" if final_report_done else ("active" if review_done else "pending"),
            reason=(
                "Final Report Draft / DOCX / PDF audit 已存在。"
                if final_report_done
                else "最终报告草稿尚未生成；应在 review 后生成并人工复核。"
            ),
            next_action=(
                "复核 DRAFT 标记、Evidence ID 引用、SHA256 和输出路径。"
                if final_report_done
                else "选择 full / brief deterministic template 生成 Final Report Draft。"
            ),
            audit_actions=_audit_actions_present(audit_events, FINAL_REPORT_ACTIONS),
        ),
        _checklist_stage(
            stage_id="archive_handoff",
            label="Archive / Handoff",
            status="done"
            if archive_done
            else ("active" if final_report_done or bundle_done else "pending"),
            reason=(
                "Case Archive 已导出，可查看 manifest 和 ZIP 下载。"
                if archive_done
                else (
                    "已有 Evidence Bundle 或最终报告，可继续生成 Case Archive。"
                    if final_report_done or bundle_done
                    else "等待 review / report 后再进行归档交接。"
                )
            ),
            next_action=(
                "按 operator handoff 文档在真实 SSD / 目标 Windows 主机保存 verification 输出。"
                if archive_done
                else "生成 Case Archive，并确认 restore 仍只进入当前 TRACEUSB_HOME/cases。"
            ),
            audit_actions=_audit_actions_present(audit_events, ARCHIVE_ACTIONS | BUNDLE_ACTIONS),
        ),
    ]

    return {
        "schema_version": "traceusb.operator_checklist.v1",
        "current_phase": investigation_state["current_phase"],
        "summary": _checklist_summary(stages),
        "stages": stages,
        "advisory": True,
        "confirmed_fact": False,
        "requires_operator_decision": True,
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }


def _checklist_stage(
    *,
    stage_id: str,
    label: str,
    status: str,
    reason: str,
    next_action: str,
    task_refs: list[str] | None = None,
    evidence_refs: list[str] | None = None,
    context_refs: list[str] | None = None,
    audit_actions: list[str] | None = None,
    requires_operator_check: bool = False,
) -> dict[str, Any]:
    navigation = CHECKLIST_NAVIGATION_HINTS.get(
        stage_id,
        {"target_section": "investigation-notebook", "target_label": "Notebook"},
    )
    return {
        "stage_id": stage_id,
        "label": label,
        "status": status,
        "reason": reason,
        "next_action": next_action,
        "target_section": navigation["target_section"],
        "target_label": navigation["target_label"],
        "target_panel": navigation.get("target_panel", ""),
        "task_refs": task_refs or [],
        "evidence_refs": evidence_refs or [],
        "context_refs": context_refs or [],
        "audit_actions": audit_actions or [],
        "requires_operator_check": requires_operator_check or status == "manual_check",
        "advisory": True,
        "confirmed_fact": False,
    }


def _has_audit_action(
    audit_events: list[dict[str, Any]],
    action_types: set[str],
) -> bool:
    return any(event.get("action_type") in action_types for event in audit_events)


def _audit_actions_present(
    audit_events: list[dict[str, Any]],
    action_types: set[str],
) -> list[str]:
    return _ordered_unique(
        event.get("action_type")
        for event in audit_events
        if event.get("action_type") in action_types
    )


def _task_blocker_reason(
    counts: dict[str, Any],
    blockers: list[dict[str, Any]],
    top_tasks: list[dict[str, Any]],
) -> str:
    if blockers and top_tasks:
        return f"当前有 {len(blockers)} 个 blocker，同时还有 {len(top_tasks)} 个 ready / in_progress Task。"
    if blockers:
        return f"当前有 {len(blockers)} 个 blocker，需要客户资料、授权或人工判断。"
    if top_tasks:
        return f"当前有 {len(top_tasks)} 个 ready / in_progress Task 可继续推进。"
    if counts.get("tasks", 0) > 0:
        return "Task 已存在且当前没有 top recommended blocker / ready work。"
    return "尚未看到 Task；可从 Evidence、AI Context 或人工判断显式创建。"


def _task_blocker_next_action(
    blockers: list[dict[str, Any]],
    top_tasks: list[dict[str, Any]],
) -> str:
    if blockers:
        return "并行推进 ready Task，同时对 blocker 生成客户询问清单或补充授权。"
    if top_tasks:
        return "继续执行 ready / in_progress Task，并保持 Evidence ID traceability。"
    return "如发现新线索，显式创建 Task；不要把 advisory 自动升级为 confirmed fact。"


def _customer_request_reason(
    blockers: list[dict[str, Any]],
    *,
    request_pack_done: bool,
    blocker_recovery_done: bool,
) -> str:
    if blockers and request_pack_done:
        return "存在 blocker，且 Customer Request Pack 已保存；等待或导入客户回复 Evidence。"
    if blockers:
        return "存在 blocker，但尚未看到 Customer Request Pack audit。"
    if blocker_recovery_done:
        return "已有 Blocker Recovery Link audit，且当前没有 blocker。"
    return "当前没有 blocker 或客户补充资料流程。"


def _checklist_summary(stages: list[dict[str, Any]]) -> str:
    counts = {
        "done": 0,
        "active": 0,
        "pending": 0,
        "manual_check": 0,
    }
    for stage in stages:
        status = stage.get("status")
        if status in counts:
            counts[status] += 1
    return (
        f"Operator workflow checklist: {counts['done']} done, "
        f"{counts['active']} active, {counts['pending']} pending, "
        f"{counts['manual_check']} manual_check。所有条目均为 advisory / not confirmed。"
    )


def _blocking_reason_item(blocker: dict[str, Any]) -> dict[str, Any]:
    task_id = str(blocker.get("task_id") or "")
    return {
        "reason_id": f"BLOCKER-{task_id}" if task_id else "BLOCKER-UNTRACKED",
        "source": blocker.get("type", "task_blocker"),
        "severity": blocker.get("severity", "blocked"),
        "task_id": task_id,
        "title": blocker.get("title", ""),
        "message": blocker.get("message", ""),
        "evidence_ids": blocker.get("evidence_ids", []),
        "advisory": True,
        "confirmed_fact": False,
    }


def _required_input_item(blocker: dict[str, Any]) -> dict[str, Any]:
    task_id = str(blocker.get("task_id") or "")
    return {
        "input_id": f"INPUT-{task_id}" if task_id else "INPUT-BLOCKER-UNTRACKED",
        "source": "blocker",
        "title": blocker.get("message", "") or blocker.get("title", ""),
        "task_id": task_id,
        "evidence_ids": blocker.get("evidence_ids", []),
        "advisory": True,
        "confirmed_fact": False,
    }


def _guidance_summary(
    counts: dict[str, Any],
    blockers: list[dict[str, Any]],
    top_tasks: list[dict[str, Any]],
    recent_context: dict[str, Any] | None,
) -> str:
    parts = [
        f"{counts.get('evidence', 0)} Evidence",
        f"{counts.get('tasks', 0)} Task",
        f"{counts.get('commands', 0)} Command",
    ]
    if blockers:
        parts.append(f"{len(blockers)} blocker")
    if top_tasks:
        parts.append(f"{len(top_tasks)} ready/in_progress Task")
    if recent_context:
        parts.append("recent AI Context")
    return "当前状态：" + "，".join(parts) + "。"


def _phase_label(phase: str) -> str:
    labels = {
        "empty": "等待 Evidence 输入 / Evidence intake",
        "evidence_review": "Evidence Review",
        "active_investigation": "Active Investigation",
        "blocked": "Blocked / Waiting Customer",
    }
    return labels.get(phase, phase)


def _ordered_unique(values) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        if value:
            normalized = str(value)
            if normalized in seen:
                continue
            unique.append(normalized)
            seen.add(normalized)
    return unique
