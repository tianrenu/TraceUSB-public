from __future__ import annotations

from collections import Counter
from typing import Any

from app.core.paths import RuntimePaths
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_case,
    read_graph,
)
from app.services.progress_notes import render_progress_note


TASK_STATUS_DEFINITIONS = [
    {"status": "ready", "label": "推荐执行"},
    {"status": "in_progress", "label": "执行中"},
    {"status": "waiting_customer", "label": "等待客户"},
    {"status": "waiting_authorization", "label": "等待授权"},
    {"status": "blocked", "label": "阻塞"},
    {"status": "completed", "label": "已完成"},
    {"status": "excluded", "label": "已排除"},
    {"status": "failed", "label": "执行失败"},
    {"status": "other", "label": "其他"},
]

KNOWN_TASK_STATUSES = {item["status"] for item in TASK_STATUS_DEFINITIONS if item["status"] != "other"}


def build_case_status(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case = read_case(runtime, case_id)
    graph = read_graph(runtime, case_id)
    evidence = list_evidence(runtime, case_id)
    tasks = list_tasks(runtime, case_id)
    commands = list_commands(runtime, case_id)
    audit_events = list_audit_events(runtime, case_id)
    blockers = _build_blockers(tasks, audit_events)
    task_groups = _build_task_groups(tasks)
    top_tasks = _top_recommended_tasks(tasks)
    recent_evidence = evidence[-8:]
    recent_commands = commands[-8:]
    recent_audits = audit_events[-8:]
    ioc_nodes = [
        node for node in graph["nodes"] if str(node.get("node_type", "")).lower() == "cluenode"
    ]
    progress_note = _build_progress_note(
        case=case,
        graph=graph,
        evidence=evidence,
        tasks=tasks,
        commands=commands,
        blockers=blockers,
        top_tasks=top_tasks,
    )

    return {
        "case": case,
        "summary_counts": {
            "evidence": len(evidence),
            "tasks": len(tasks),
            "commands": len(commands),
            "ioc": len(ioc_nodes),
            "graph_nodes": len(graph["nodes"]),
            "graph_edges": len(graph["edges"]),
            "blockers": len(blockers),
            "audit_events": len(audit_events),
        },
        "task_groups": task_groups,
        "top_recommended_tasks": top_tasks,
        "blockers": blockers,
        "recent_evidence": recent_evidence,
        "recent_commands": recent_commands,
        "recent_audits": recent_audits,
        "progress_note_markdown": progress_note,
    }


def _build_task_groups(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {item["status"]: [] for item in TASK_STATUS_DEFINITIONS}
    for task in sorted(tasks, key=lambda item: (-int(item.get("priority") or 0), item["task_id"])):
        status = task.get("status") or "other"
        group_key = status if status in KNOWN_TASK_STATUSES else "other"
        grouped[group_key].append(task)

    return [
        {
            "status": item["status"],
            "label": item["label"],
            "count": len(grouped[item["status"]]),
            "tasks": grouped[item["status"]],
        }
        for item in TASK_STATUS_DEFINITIONS
    ]


def _top_recommended_tasks(tasks: list[dict[str, Any]], limit: int = 3) -> list[dict[str, Any]]:
    ready_tasks = [
        task
        for task in tasks
        if task.get("status") in {"ready", "in_progress"}
    ]
    return sorted(
        ready_tasks,
        key=lambda item: (-int(item.get("priority") or 0), item["task_id"]),
    )[:limit]


def _build_blockers(
    tasks: list[dict[str, Any]], audit_events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    task_by_id = {task["task_id"]: task for task in tasks if task.get("task_id")}
    represented_task_ids: set[str] = set()

    for task in tasks:
        if task.get("status") not in {"waiting_customer", "waiting_authorization", "blocked"}:
            continue
        represented_task_ids.add(task["task_id"])
        blockers.append(
            {
                "type": "task_blocker",
                "severity": task.get("status") or "blocked",
                "task_id": task["task_id"],
                "title": task["title"],
                "message": task.get("blocker_reason") or task["title"],
                "evidence_ids": _ordered_unique([task.get("related_evidence_id")]),
            }
        )

    for event in audit_events:
        if not str(event.get("action_type", "")).endswith(".blocked"):
            continue
        details = event.get("details") or {}
        task_id = str(details.get("task_id") or "")
        if task_id in represented_task_ids:
            continue
        if task_id and task_id in task_by_id:
            task = task_by_id[task_id]
            if (
                task.get("status") not in {"waiting_customer", "waiting_authorization", "blocked"}
                and not task.get("blocker_reason")
            ):
                continue
        blockers.append(
            {
                "type": "audit_blocker",
                "severity": "blocked",
                "task_id": task_id,
                "title": event.get("action_type", ""),
                "message": _audit_blocker_message(details),
                "evidence_ids": _evidence_refs_from_details(details),
            }
        )
    return blockers


def _build_progress_note(
    case: dict[str, Any],
    graph: dict[str, list[dict[str, Any]]],
    evidence: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    commands: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    top_tasks: list[dict[str, Any]],
) -> str:
    facts = _fact_lines_from_graph(graph)
    if not facts:
        facts = [
            f"{item['evidence_id']} 已作为 {item['source_type']} Evidence 落盘。"
            for item in evidence[:8]
            if item.get("evidence_id")
        ]
    command_facts = [
        (
            f"{command['evidence_id']} 记录 Command {command['command_id']} "
            f"执行结果，exit_code={command.get('exit_code')}。"
        )
        for command in commands[-5:]
        if command.get("evidence_id")
    ]
    facts = _ordered_unique([*facts, *command_facts])[:12]
    blocker_lines = [
        _with_evidence_suffix(blocker["message"], blocker.get("evidence_ids", []))
        for blocker in blockers
    ]
    next_steps = [
        _with_evidence_suffix(task["title"], [task.get("related_evidence_id")])
        for task in top_tasks
    ]
    if not next_steps and blockers:
        next_steps = ["优先补充当前 blocker 所需资料，再恢复对应 Task。"]
    if not next_steps:
        next_steps = ["Review 最新 Evidence、Command 输出和 Graph，确认是否需要继续采集。"]
    customer_questions = [
        blocker["message"]
        for blocker in blockers
        if blocker.get("severity") in {"waiting_customer", "waiting_authorization", "blocked"}
    ]
    executed_commands = [
        (
            f"{command['command_id']}: {command['command_text']} "
            f"(exit_code={command.get('exit_code')}, evidence_id={command.get('evidence_id') or 'none'})"
        )
        for command in commands[-8:]
    ]
    hypotheses = [
        f"待验证 Task: {task['title']}"
        for task in tasks
        if task.get("status") == "ready"
    ][:8]

    return render_progress_note(
        current_progress=(
            f"Case {case['case_id']} 当前有 {len(evidence)} 条 Evidence、"
            f"{len(tasks)} 个 Task、{len(commands)} 条 Command 记录。"
        ),
        facts=facts,
        judgment=(
            "本记录由已落盘 case.db deterministic 生成；当前判断仅用于推进调查，"
            "不替代人工确认或最终报告结论。"
        ),
        bottlenecks=blocker_lines,
        next_steps=next_steps,
        high_confidence_judgments=[],
        hypotheses=hypotheses,
        customer_questions=customer_questions,
        executed_commands=executed_commands,
        new_evidence_ids=[item["evidence_id"] for item in evidence[-12:]],
    )


def _fact_lines_from_graph(graph: dict[str, list[dict[str, Any]]]) -> list[str]:
    lines: list[str] = []
    for node in graph["nodes"]:
        evidence_ids = _ordered_unique((node.get("properties") or {}).get("evidence_ids", []))
        if not evidence_ids:
            continue
        lines.append(
            f"{node.get('node_type')} `{node.get('label')}` 已进入 Graph。"
            f" [{', '.join(evidence_ids)}]"
        )
    for edge in graph["edges"]:
        evidence_id = edge.get("evidence_id")
        if not evidence_id:
            continue
        lines.append(
            f"Graph 关系 `{edge.get('edge_type')}` 连接 "
            f"{edge.get('source_node_id')} -> {edge.get('target_node_id')}。 [{evidence_id}]"
        )
    return lines


def _with_evidence_suffix(message: str, evidence_ids: list[str] | None) -> str:
    refs = _ordered_unique(evidence_ids or [])
    return f"{message} [{', '.join(refs)}]" if refs else message


def _audit_blocker_message(details: dict[str, Any]) -> str:
    blockers = details.get("blockers")
    if isinstance(blockers, list) and blockers:
        first = blockers[0]
        if isinstance(first, dict):
            return str(first.get("message") or details)
    return str(details.get("message") or details)


def _evidence_refs_from_details(details: dict[str, Any]) -> list[str]:
    refs: list[str] = []
    for key in ("evidence_refs", "evidence_ids"):
        value = details.get(key)
        if isinstance(value, list):
            refs.extend(str(item) for item in value if item)
    blockers = details.get("blockers")
    if isinstance(blockers, list):
        for blocker in blockers:
            if isinstance(blocker, dict) and isinstance(blocker.get("evidence_refs"), list):
                refs.extend(str(item) for item in blocker["evidence_refs"] if item)
    return _ordered_unique(refs)


def _ordered_unique(values) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        if value and value not in seen:
            unique.append(str(value))
            seen.add(str(value))
    return unique
