from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlmodel import select

from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.db.models import AgentToolCallRecord
from app.db.session import create_session
from app.domain.field_actions import FieldActionMetadata
from app.domain.investigation_runs import canonical_json
from app.services.audit import append_audit_event
from app.services.case_read import list_audit_events, list_tasks, read_graph
from app.services.case_status import build_case_status
from app.services.cases import safe_case_dir
from app.services.command_output_preview import redact_system_secrets


SCHEMA_VERSION = "traceusb.customer_request_pack.v1"
STRUCTURED_SCHEMA_VERSION = "traceusb.customer_request_pack.v2"
BLOCKING_STATUSES = {"waiting_customer", "waiting_authorization", "blocked"}


def build_customer_request_pack(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_status = build_case_status(runtime, case_id)
    tasks = list_tasks(runtime, case_id)
    graph = read_graph(runtime, case_id)
    field_actions, field_action_warnings = _field_actions_by_task(
        runtime,
        case_id,
        tasks,
        list_audit_events(runtime, case_id),
    )
    items = _build_items(case_status, tasks, graph, field_actions)
    warnings = list(field_action_warnings)
    if not items:
        warnings.append("当前没有需要客户补充的 blocker。")
    payload = {
        "schema_version": (
            STRUCTURED_SCHEMA_VERSION
            if any(item.get("field_action") is not None for item in items)
            else SCHEMA_VERSION
        ),
        "case_id": case_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "case": case_status["case"],
        "summary_counts": case_status["summary_counts"],
        "items": items,
        "operator_note": (
            "请将客户回复通过 Log Import / Browser Upload / Paste 导入为 Evidence。"
            if items
            else "当前没有需要客户补充的 blocker。请继续 Review Evidence、Task 和 Command 输出。"
        ),
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
            "writes_graph": False,
            "writes_tasks": False,
            "creates_confirmed_fact": False,
        },
        "warnings": warnings,
    }
    return _redact_runtime_secrets(
        payload,
        get_minimax_api_key_values(runtime.config_dir),
    )


def save_customer_request_pack_artifact(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    pack = build_customer_request_pack(runtime, case_id)
    markdown = render_customer_request_pack_markdown(pack)
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")

    output_dir = case_dir / "reports" / "request-packs"
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = uuid4().hex[:8]
    md_path = output_dir / f"customer-request-pack-{timestamp}-{suffix}.md"
    json_path = output_dir / f"customer-request-pack-{timestamp}-{suffix}.json"
    md_path.write_text(markdown, encoding="utf-8")
    json_path.write_text(
        json.dumps(pack, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    md_sha = _sha256_file(md_path)
    json_sha = _sha256_file(json_path)
    md_abs = str(md_path.resolve())
    json_abs = str(json_path.resolve())
    md_rel = runtime.rel_to_home(md_path).as_posix()
    json_rel = runtime.rel_to_home(json_path).as_posix()
    audit_id = append_audit_event(
        case_dir,
        "report.request_pack.saved",
        {
            "case_id": case_id,
            "md_abs_path": md_abs,
            "md_rel_path": md_rel,
            "md_sha256": md_sha,
            "json_abs_path": json_abs,
            "json_rel_path": json_rel,
            "json_sha256": json_sha,
            "item_count": len(pack["items"]),
            "source": "deterministic_customer_request_pack",
        },
    )

    saved_pack = {
        **pack,
        "side_effects": {
            **pack["side_effects"],
            "writes_files": True,
            "writes_audit": True,
        },
    }
    return {
        "case_id": case_id,
        "markdown": markdown,
        "pack": saved_pack,
        "md_abs_path": md_abs,
        "md_rel_path": md_rel,
        "md_sha256": md_sha,
        "json_abs_path": json_abs,
        "json_rel_path": json_rel,
        "json_sha256": json_sha,
        "audit": {
            "action_type": "report.request_pack.saved",
            "audit_id": audit_id,
        },
    }


def render_customer_request_pack_markdown(pack: dict[str, Any]) -> str:
    case = pack["case"]
    counts = pack["summary_counts"]
    lines = [
        "# 客户询问清单 / Customer Request Pack",
        "",
        "## Case Summary",
        "",
        f"- Case ID: `{_inline(pack['case_id'])}`",
        f"- Case Name: {_inline(case.get('name') or '未填写')}",
        f"- Customer: {_inline(case.get('customer_name') or '未填写')}",
        f"- Generated At UTC: `{_inline(pack['generated_at'])}`",
        (
            f"- Current Records: {counts.get('evidence', 0)} Evidence, "
            f"{counts.get('tasks', 0)} Tasks, {counts.get('commands', 0)} Commands, "
            f"{counts.get('blockers', 0)} Blockers"
        ),
        "",
        "## Request Items",
        "",
    ]
    if pack["items"]:
        for item in pack["items"]:
            evidence = ", ".join(item["evidence_ids"]) if item["evidence_ids"] else "none"
            lines.extend(
                [
                    f"### {item['item_id']} {item['category']}",
                    "",
                    f"- Priority: {item['priority']}",
                    f"- Question: {_inline(item['question'])}",
                    f"- Why Needed: {_inline(item['why_needed'])}",
                    f"- Source: `{_inline(item['source_type'])}` / `{_inline(item['source_ref'])}`",
                    f"- Task ID: `{_inline(item['task_id'] or 'none')}`",
                    f"- Evidence IDs: `{_inline(evidence)}`",
                    "- Advisory: true; Confirmed Fact: false",
                ]
            )
            field_action = item.get("field_action")
            if isinstance(field_action, dict):
                lines.extend(
                    [
                        f"- Why Human Required: {_inline(field_action['why_human_required'])}",
                        f"- Target: {_inline(field_action['target'])}",
                        f"- Preservation Warning: {_inline(field_action['preservation_warning'])}",
                        "- Steps:",
                        *[
                            f"  {index}. {_inline(value)}"
                            for index, value in enumerate(field_action["steps"], start=1)
                        ],
                        "- Stop Conditions:",
                        *[
                            f"  - {_inline(value)}"
                            for value in field_action["stop_conditions"]
                        ],
                        "- Required Returns:",
                        *[
                            f"  - {_inline(value)}"
                            for value in field_action["required_returns"]
                        ],
                        (
                            "- Authorization Requirements: "
                            f"{_inline(field_action['authorization_requirements'])}"
                        ),
                        f"- Failure Recording: {_inline(field_action['failure_recording'])}",
                    ]
                )
            lines.append("")
    else:
        lines.extend(["- 当前没有需要客户补充的 blocker。", ""])

    lines.extend(
        [
            "## Context for Customer",
            "",
            "以下问题用于补齐当前调查证据缺口，便于 TraceUSB 继续恢复 blocker task 和证据链分析。",
            "",
            "## How to Respond",
            "",
            "- 请提供相关日志、截图、资产信息或授权确认。",
            "- 客户回复后，请通过 Log Import / Browser Upload / Paste 导入为 Evidence。",
            "- 该 Request Pack 是 advisory，不会写 Graph / Task / confirmed fact。",
            "",
            "## Traceability",
            "",
            "| Item ID | Source Type | Source Ref | Task ID | Evidence IDs |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    if pack["items"]:
        for item in pack["items"]:
            lines.append(
                "| "
                f"{_cell(item['item_id'])} | "
                f"{_cell(item['source_type'])} | "
                f"{_cell(item['source_ref'])} | "
                f"{_cell(item['task_id'])} | "
                f"{_cell(', '.join(item['evidence_ids']) or 'none')} |"
            )
    else:
        lines.append("| none | none | none | none | none |")
    lines.extend(["", "<!-- end-of-customer-request-pack -->", ""])
    return "\n".join(lines)


def _build_items(
    case_status: dict[str, Any],
    tasks: list[dict[str, Any]],
    graph: dict[str, list[dict[str, Any]]],
    field_actions: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    task_by_id = {task["task_id"]: task for task in tasks if task.get("task_id")}
    raw_items: list[dict[str, Any]] = []
    for blocker in case_status.get("blockers", []):
        task = task_by_id.get(blocker.get("task_id", ""))
        raw_items.append(
            _item_from_blocker(
                blocker,
                task,
                field_actions.get(str(blocker.get("task_id") or "")),
            )
        )
    for task in tasks:
        if task.get("status") in BLOCKING_STATUSES and not any(
            item.get("task_id") == task.get("task_id") for item in raw_items
        ):
            raw_items.append(
                _item_from_task(
                    task,
                    field_actions.get(str(task.get("task_id") or "")),
                )
            )
    for node in graph.get("nodes", []):
        if node.get("node_type") == "QuestionNode" and node.get("status") == "waiting_customer":
            raw_items.append(_item_from_question_node(node))

    deduped = _dedupe_items(raw_items)
    ordered = sorted(
        deduped,
        key=lambda item: (-int(item["priority"]), item["category"], item["source_ref"]),
    )
    return [
        {**item, "item_id": f"REQ-{index:03d}"}
        for index, item in enumerate(ordered, start=1)
    ]


def _item_from_blocker(
    blocker: dict[str, Any],
    task: dict[str, Any] | None,
    field_action: dict[str, Any] | None,
) -> dict[str, Any]:
    message = str(blocker.get("message") or blocker.get("title") or "需要客户补充资料。")
    category = _classify(message, blocker.get("severity"), task)
    task_id = str(blocker.get("task_id") or "")
    priority = int(task.get("priority") or _default_priority(category)) if task else _default_priority(category)
    return _base_item(
        category=category,
        priority=priority,
        question=_question_for(category, message),
        why_needed=_why_for(category, message),
        source_type=str(blocker.get("type") or "task_blocker"),
        source_ref=task_id or str(blocker.get("title") or category),
        task_id=task_id,
        evidence_ids=blocker.get("evidence_ids") or [],
        field_action=field_action,
    )


def _item_from_task(
    task: dict[str, Any],
    field_action: dict[str, Any] | None,
) -> dict[str, Any]:
    message = str(task.get("blocker_reason") or task.get("title") or "需要客户补充资料。")
    category = _classify(message, task.get("status"), task)
    return _base_item(
        category=category,
        priority=int(task.get("priority") or _default_priority(category)),
        question=_question_for(category, message),
        why_needed=_why_for(category, message),
        source_type="task_blocker",
        source_ref=str(task.get("task_id") or category),
        task_id=str(task.get("task_id") or ""),
        evidence_ids=[task.get("related_evidence_id")] if task.get("related_evidence_id") else [],
        field_action=field_action,
    )


def _item_from_question_node(node: dict[str, Any]) -> dict[str, Any]:
    properties = node.get("properties") if isinstance(node.get("properties"), dict) else {}
    evidence_ids = properties.get("evidence_ids") if isinstance(properties.get("evidence_ids"), list) else []
    label = str(node.get("label") or "需要客户补充资料。")
    category = _classify(label, node.get("status"), None)
    return _base_item(
        category=category,
        priority=_default_priority(category),
        question=_question_for(category, label),
        why_needed=_why_for(category, label),
        source_type="question_node",
        source_ref=str(node.get("node_id") or label),
        task_id="",
        evidence_ids=evidence_ids,
        field_action=None,
    )


def _base_item(
    *,
    category: str,
    priority: int,
    question: str,
    why_needed: str,
    source_type: str,
    source_ref: str,
    task_id: str,
    evidence_ids: list[Any],
    field_action: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "item_id": "",
        "category": category,
        "priority": priority,
        "question": question,
        "why_needed": why_needed,
        "source_type": source_type,
        "source_ref": source_ref,
        "task_id": task_id,
        "evidence_ids": _ordered_unique(str(item) for item in evidence_ids if item),
        "advisory": True,
        "confirmed_fact": False,
        "field_action": field_action,
    }


def _field_actions_by_task(
    runtime: RuntimePaths,
    case_id: str,
    tasks: list[dict[str, Any]],
    audit_events: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    audits_by_task: dict[str, list[dict[str, Any]]] = {}
    for event in audit_events:
        if event.get("action_type") != "agent.task.created":
            continue
        task_id = str(event.get("target") or "")
        if task_id:
            audits_by_task.setdefault(task_id, []).append(event)

    projections: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    case_dir = safe_case_dir(runtime, case_id)
    with create_session(case_dir / "case.db") as session:
        durable_calls = {
            record.tool_call_id: record
            for record in session.exec(
                select(AgentToolCallRecord)
                .where(AgentToolCallRecord.case_id == case_id)
                .where(AgentToolCallRecord.tool_name == "task_create")
            ).all()
        }
    for task in tasks:
        task_id = str(task.get("task_id") or "")
        source_ref = str(task.get("source_ref") or "")
        matches = audits_by_task.get(task_id, [])
        if not matches:
            continue
        if len(matches) != 1:
            warnings.append(
                f"Field Action metadata ignored for {task_id}: task-create Audit is not unique."
            )
            continue
        details = matches[0].get("details")
        if not isinstance(details, dict):
            warnings.append(
                f"Field Action metadata ignored for {task_id}: malformed task-create Audit."
            )
            continue
        arguments = details.get("arguments")
        task_after = details.get("task_after")
        raw = arguments.get("field_action") if isinstance(arguments, dict) else None
        if raw is None:
            continue
        durable_call = durable_calls.get(source_ref)
        try:
            durable_input = json.loads(durable_call.input_json)
            durable_audit_refs = json.loads(durable_call.audit_refs_json)
            normalized_durable_input = {
                "priority": 50,
                "initial_status": "ready",
                "blocker_reason": "",
                "related_evidence_id": None,
                "field_action": None,
                **durable_input,
            }
            if normalized_durable_input["field_action"] is not None:
                normalized_durable_input["field_action"] = (
                    FieldActionMetadata.model_validate(
                        normalized_durable_input["field_action"],
                        strict=True,
                    ).model_dump(mode="json")
                )
        except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
            durable_input = None
            durable_audit_refs = []
            normalized_durable_input = None
        if (
            details.get("schema_version") != "traceusb.runtime_task_mutation.v1"
            or details.get("tool_name") != "task_create"
            or details.get("tool_call_id") != source_ref
            or not isinstance(task_after, dict)
            or task_after.get("task_id") != task_id
            or task_after.get("source_ref") != source_ref
            or durable_call is None
            or durable_call.status != "completed"
            or normalized_durable_input != arguments
            or durable_call.input_sha256
            != hashlib.sha256(canonical_json(durable_input).encode("utf-8")).hexdigest()
            or matches[0].get("audit_id") not in durable_audit_refs
        ):
            warnings.append(
                f"Field Action metadata ignored for {task_id}: task/Audit authority mismatch."
            )
            continue
        try:
            field_action = FieldActionMetadata.model_validate(raw, strict=True)
        except (TypeError, ValueError):
            warnings.append(
                f"Field Action metadata ignored for {task_id}: invalid structured metadata."
            )
            continue
        projections[task_id] = field_action.model_dump(mode="json")
    return projections, warnings


def _classify(message: str, severity: Any, task: dict[str, Any] | None) -> str:
    haystack = " ".join(
        str(value or "")
        for value in (
            message,
            severity,
            task.get("title") if task else "",
            task.get("source") if task else "",
        )
    ).lower()
    if any(
        token in haystack
        for token in (
            "nat trace",
            "downstream",
            "router_nat",
            "dhcp",
            "firewall_log",
            "候选",
            "路由器",
        )
    ):
        return "nat_trace"
    if "authorization" in haystack or "授权" in haystack:
        return "authorization"
    if any(token in haystack for token in ("missing", "缺少", "日志", "evidence")):
        return "missing_evidence"
    if any(token in haystack for token in ("triage", "主机", "host")):
        return "host_triage"
    return "customer_info"


def _question_for(category: str, message: str) -> str:
    text = _inline(message)
    if category == "authorization":
        return f"请客户确认授权事项：{text}"
    if category == "nat_trace":
        return f"请客户补充或确认 NAT Trace 所需资料：{text}"
    if category == "missing_evidence":
        return f"请客户提供缺失证据或日志：{text}"
    if category == "host_triage":
        return f"请客户确认主机取证条件或补充主机资料：{text}"
    return f"请客户确认或补充资料：{text}"


def _why_for(category: str, message: str) -> str:
    if category == "nat_trace":
        return "当前证据不足以确认唯一 downstream host，需要客户补充资料后恢复 NAT Trace。"
    if category == "authorization":
        return "当前任务需要客户授权后才能继续推进。"
    if category == "missing_evidence":
        return "当前调查缺少必要 Evidence，无法继续形成可追溯判断。"
    if category == "host_triage":
        return "当前需要主机侧资料或取证条件来验证后续假设。"
    return f"当前 blocker 需要客户补充信息：{_inline(message)}"


def _default_priority(category: str) -> int:
    return {
        "nat_trace": 90,
        "authorization": 80,
        "missing_evidence": 75,
        "host_triage": 70,
        "customer_info": 60,
    }.get(category, 50)


def _dedupe_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        key = (item["category"], item["source_ref"], item["question"].lower())
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _cell(value: Any) -> str:
    return _inline(value).replace("|", "\\|")


def _inline(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\r", " ").replace("\n", " ").strip()


def _ordered_unique(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def _redact_runtime_secrets(
    value: Any,
    secret_values: tuple[str, ...],
    *,
    depth: int = 0,
) -> Any:
    if depth >= 12:
        return "[truncated]"
    if isinstance(value, str):
        return redact_system_secrets(value, secret_values)
    if isinstance(value, dict):
        return {
            redact_system_secrets(str(key), secret_values): _redact_runtime_secrets(
                item,
                secret_values,
                depth=depth + 1,
            )
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [
            _redact_runtime_secrets(item, secret_values, depth=depth + 1)
            for item in value
        ]
    return value
