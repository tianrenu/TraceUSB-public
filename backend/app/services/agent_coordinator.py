from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.services.agent_tools import run_agent_tool
from app.services.audit import append_audit_event
from app.services.case_read import CaseReadNotFound
from app.services.cases import safe_case_dir


SCHEMA_VERSION = "traceusb.agent_chat.v1"
TURN_ARTIFACT_SCHEMA_VERSION = "traceusb.agent_turn.v1"


def run_agent_chat_turn(
    runtime: RuntimePaths,
    case_id: str,
    user_message: str,
    conversation_context: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    turn_id = _new_turn_id()
    plan = _build_plan(user_message)
    if not _case_db_exists(runtime, case_id) and not _plan_creates_case(plan):
        _require_existing_case_workspace(runtime, case_id)

    tool_calls: list[dict[str, Any]] = []
    evidence_refs: list[str] = []
    artifact_refs: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    side_effects = {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }

    for index, step in enumerate(plan, start=1):
        tool_call_id = f"AGTC-{turn_id.removeprefix('AGTURN-')}-{index:02d}"
        tool_name = step["tool_name"]
        arguments = step.get("arguments", {})
        try:
            result = run_agent_tool(runtime, case_id, tool_name, arguments)
        except Exception as exc:  # noqa: BLE001 - turn must preserve failed tool cards.
            blocker = _tool_failure_blocker(tool_call_id, tool_name, exc)
            tool_calls.append(
                {
                    "tool_call_id": tool_call_id,
                    "tool_name": tool_name,
                    "status": "failed",
                    "arguments_summary": arguments,
                    "result_summary": str(exc),
                    "evidence_refs": [],
                    "artifact_refs": [],
                    "audit_refs": [],
                    "blockers": [blocker],
                }
            )
            blockers.append(blocker)
            step["status"] = "failed"
            continue

        evidence_refs.extend(result.evidence_refs)
        artifact_refs.extend(result.artifact_refs)
        blockers.extend(result.blockers)
        side_effects = _merge_side_effects(side_effects, result.side_effects)
        tool_calls.append(
            {
                "tool_call_id": tool_call_id,
                "tool_name": tool_name,
                "status": result.status,
                "arguments_summary": arguments,
                "result_summary": result.result_summary,
                "evidence_refs": result.evidence_refs,
                "artifact_refs": result.artifact_refs,
                "audit_refs": result.audit_refs,
                "blockers": result.blockers,
            }
        )
        step["status"] = result.status

    _require_existing_case_workspace(runtime, case_id)

    side_effects["writes_files"] = True
    side_effects["writes_audit"] = True

    evidence_refs = _ordered_unique(evidence_refs)
    artifact_refs = _dedupe_artifact_refs(artifact_refs)
    blockers = _dedupe_blockers(blockers)
    assistant_message = _assistant_message(tool_calls, evidence_refs, artifact_refs, blockers)

    response = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "turn_id": turn_id,
        "user_message": user_message,
        "assistant_message": assistant_message,
        "plan": plan,
        "tool_calls": tool_calls,
        "evidence_refs": evidence_refs,
        "artifact_refs": artifact_refs[:20],
        "audit_refs": [],
        "blockers": blockers,
        "next_suggestions": _next_suggestions(blockers, artifact_refs),
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": side_effects,
        "planner": {
            "mode": "deterministic_phase1",
            "calls_llm": False,
            "tool_budget": len(plan),
        },
        "conversation_context_count": len(conversation_context or []),
    }
    sanitized = _sanitize(response)
    artifact_rel_path = _turn_artifact_rel_path(runtime, case_id, turn_id)
    audit_id = append_audit_event(
        safe_case_dir(runtime, case_id),
        "agent.chat.turn",
        {
            "case_id": case_id,
            "turn_id": turn_id,
            "tool_call_count": len(tool_calls),
            "completed_tool_call_count": len(
                [item for item in tool_calls if item.get("status") == "completed"]
            ),
            "failed_tool_call_count": len(
                [item for item in tool_calls if item.get("status") == "failed"]
            ),
            "artifact_rel_path": artifact_rel_path,
            "executes_commands": False,
        },
    )
    sanitized["audit_refs"] = [audit_id] if audit_id else []
    turn_artifact = _save_turn_artifact(runtime, case_id, sanitized)
    sanitized["turn_artifact"] = turn_artifact
    return _sanitize(sanitized)


def _require_existing_case_workspace(runtime: RuntimePaths, case_id: str) -> None:
    case_dir = safe_case_dir(runtime, case_id)
    if not io_path(case_dir).is_dir():
        raise CaseReadNotFound(f"Case directory not found: {case_id}")
    if not io_path(case_dir / "case.db").is_file():
        raise CaseReadNotFound(f"Case database not found: {case_id}")


def _case_db_exists(runtime: RuntimePaths, case_id: str) -> bool:
    case_dir = safe_case_dir(runtime, case_id)
    return io_path(case_dir / "case.db").is_file()


def _plan_creates_case(plan: list[dict[str, Any]]) -> bool:
    return any(step.get("tool_name") == "scenario_load" for step in plan)


def _build_plan(user_message: str) -> list[dict[str, Any]]:
    scenario_id = _extract_scenario_id(user_message)
    query = _extract_query(user_message)
    plan = []

    if scenario_id:
        plan.append(
            _plan_step(
                f"导入内置 scenario {scenario_id}",
                "scenario_load",
                {"scenario_id": scenario_id},
            )
        )

    plan.extend(
        [
            _plan_step("读取当前 Case Status", "case_status_read", {}),
            _plan_step(
                f"检索 Evidence 关键词 {query}",
                "evidence_search",
                {"query": query, "limit": 8},
            ),
            _plan_step("读取 Investigation Notebook summary", "notebook_summary", {}),
        ]
    )

    if scenario_id and scenario_id != "missing-scenario":
        plan.extend(
            [
                _plan_step("生成 Investigation Review artifact", "investigation_review_generate", {}),
                _plan_step(
                    "生成 Brief Final Report Draft artifact",
                    "final_report_draft_generate",
                    {"variant": "brief"},
                ),
            ]
        )
    return plan


def _plan_step(title: str, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "step": title,
        "tool_name": tool_name,
        "arguments": arguments,
        "status": "planned",
    }


def _extract_scenario_id(user_message: str) -> str | None:
    normalized = user_message.lower()
    if "missing-scenario" in normalized:
        return "missing-scenario"
    match = re.search(r"multi-hop-trace-\d{3}", normalized)
    if match:
        return match.group(0)
    if "trace-002" in normalized or "trace002" in normalized:
        return "multi-hop-trace-002"
    if "trace-003" in normalized or "trace003" in normalized:
        return "multi-hop-trace-003"
    if "scenario" in normalized or "样例" in user_message or "导入" in user_message:
        return "multi-hop-trace-002"
    return None


def _extract_query(user_message: str) -> str:
    ip_match = re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", user_message)
    if ip_match:
        return ip_match.group(0)
    if "203.0.113.23" in user_message:
        return "203.0.113.23"
    return "203.0.113.23"


def _tool_failure_blocker(tool_call_id: str, tool_name: str, exc: Exception) -> dict[str, Any]:
    return {
        "blocker_id": f"BLOCKER-{tool_call_id}",
        "source": "agent_tool",
        "tool_name": tool_name,
        "title": f"{tool_name} failed",
        "message": str(exc),
        "advisory": True,
        "confirmed_fact": False,
    }


def _merge_side_effects(
    left: dict[str, bool],
    right: dict[str, bool],
) -> dict[str, bool]:
    merged = dict(left)
    for key, value in right.items():
        merged[key] = bool(merged.get(key) or value)
    return merged


def _assistant_message(
    tool_calls: list[dict[str, Any]],
    evidence_refs: list[str],
    artifact_refs: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
) -> str:
    completed = len([item for item in tool_calls if item.get("status") == "completed"])
    failed = len([item for item in tool_calls if item.get("status") == "failed"])
    parts = [
        f"已完成 {completed} 个 tool call",
        f"引用 {len(evidence_refs)} 个 Evidence ID",
        f"生成或发现 {len(artifact_refs)} 个 artifact",
    ]
    if failed:
        parts.append(f"{failed} 个 tool call 失败")
    if blockers:
        parts.append(f"当前有 {len(blockers)} 个 blocker / required input")
    parts.append("所有输出均为 advisory / not confirmed，未执行 AI Direct Command。")
    return "；".join(parts) + "。"


def _next_suggestions(
    blockers: list[dict[str, Any]],
    artifact_refs: list[dict[str, Any]],
) -> list[str]:
    if blockers:
        return [
            "查看 blocker 详情并补充缺失 Evidence。",
            "生成 Customer Request Pack，向客户索取缺失日志或授权。",
            "补充资料后继续让 AI 重新分析当前 Case。",
        ]
    suggestions = [
        "打开 Investigation Review artifact，复核 trace path 和 hypothesis。",
        "在 Graph / Evidence inspector 中核对 Evidence ID 支撑。",
        "继续要求 AI 针对 blocker 或可疑主机制定下一步调查计划。",
    ]
    if artifact_refs:
        suggestions.insert(0, "复核本轮生成的 artifact path 和 SHA256。")
    return suggestions[:4]


def _save_turn_artifact(
    runtime: RuntimePaths,
    case_id: str,
    response: dict[str, Any],
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    output_dir = case_dir / "ai" / "agent"
    io_path(output_dir).mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{response['turn_id']}.json"
    payload = {
        **response,
        "schema_version": TURN_ARTIFACT_SCHEMA_VERSION,
        "chat_schema_version": response["schema_version"],
        "turn_artifact": {
            "rel_path": runtime.rel_to_home(output_path).as_posix(),
        },
    }
    io_path(output_path).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    sha256 = _sha256_file(output_path)
    return {
        "kind": "agent_turn",
        "abs_path": str(output_path.resolve()),
        "rel_path": runtime.rel_to_home(output_path).as_posix(),
        "sha256": sha256,
    }


def _turn_artifact_rel_path(runtime: RuntimePaths, case_id: str, turn_id: str) -> str:
    output_path = safe_case_dir(runtime, case_id) / "ai" / "agent" / f"{turn_id}.json"
    return runtime.rel_to_home(output_path).as_posix()


def _new_turn_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"AGTURN-{timestamp}-{uuid4().hex[:8]}"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with io_path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sanitize(value: Any) -> Any:
    blocked = ["MiniMax_API_KEY"]
    secret_value = os.environ.get("MiniMax_API_KEY", "")
    if secret_value:
        blocked.append(secret_value)
    return _replace_blocked_strings(value, blocked)


def _replace_blocked_strings(value: Any, blocked: list[str]) -> Any:
    if isinstance(value, dict):
        return {
            _replace_blocked_strings(key, blocked): _replace_blocked_strings(item, blocked)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_replace_blocked_strings(item, blocked) for item in value]
    if isinstance(value, str):
        text = value
        for blocked_value in blocked:
            text = text.replace(blocked_value, "[secret]")
        return text
    return value


def _ordered_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _dedupe_artifact_refs(refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []
    for ref in refs:
        marker = (str(ref.get("kind") or ""), str(ref.get("rel_path") or ""))
        if marker in seen:
            continue
        seen.add(marker)
        result.append(ref)
    return result


def _dedupe_blockers(blockers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []
    for blocker in blockers:
        marker = (str(blocker.get("source") or ""), str(blocker.get("message") or ""))
        if marker in seen:
            continue
        seen.add(marker)
        result.append(blocker)
    return result
