from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.case_status import build_case_status
from app.services.case_read import list_evidence
from app.services.cases import safe_case_dir
from app.services.evidence_pack import retrieve_evidence_pack
from app.services.minimax_client import create_message


LlmCreateMessage = Callable[..., Awaitable[str]]


async def generate_case_recommendations(
    runtime: RuntimePaths,
    case_id: str,
    focus: str = "",
    *,
    use_evidence_pack: bool = False,
    evidence_pack_query: str | None = None,
    llm_create_message: LlmCreateMessage = create_message,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")

    status = build_case_status(runtime, case_id)
    known_evidence_ids = _known_evidence_ids(runtime, case_id)
    confirmed_facts = _backend_confirmed_facts(status)
    evidence_pack = (
        retrieve_evidence_pack(
            runtime,
            case_id,
            _evidence_pack_query(focus, evidence_pack_query),
        )
        if use_evidence_pack
        else None
    )
    prompt = _build_prompt(status, focus, evidence_pack=evidence_pack)
    warnings: list[str] = []

    raw_text = await llm_create_message(prompt, max_tokens=1800, config_dir=runtime.config_dir)
    parsed = _parse_json_object(raw_text, warnings)
    filtered_refs, ref_warnings = _filter_evidence_refs(
        parsed.get("evidence_refs", []),
        known_evidence_ids,
    )
    warnings.extend(ref_warnings)

    result = {
        "case_id": case_id,
        "status": "generated",
        "focus": focus,
        "confirmed_facts": confirmed_facts,
        "high_confidence_judgments": _string_list(
            parsed.get("high_confidence_judgments")
        ),
        "hypotheses": _string_list(parsed.get("hypotheses")),
        "missing_info": _string_list(parsed.get("missing_info")),
        "recommended_tasks": _string_list(parsed.get("recommended_tasks")),
        "recommended_commands": _string_list(parsed.get("recommended_commands")),
        "evidence_refs": filtered_refs,
        "warnings": warnings,
    }
    if evidence_pack is not None:
        result["evidence_pack"] = _compact_evidence_pack(evidence_pack)
    paths = _persist_recommendation(runtime, case_dir, result)
    result.update(paths)
    append_audit_event(
        case_dir,
        "ai.recommendation.generated",
        {
            "case_id": case_id,
            "json_abs_path": result["json_abs_path"],
            "json_rel_path": result["json_rel_path"],
            "markdown_abs_path": result["markdown_abs_path"],
            "markdown_rel_path": result["markdown_rel_path"],
            "evidence_refs": result["evidence_refs"],
            "warnings": result["warnings"],
        },
    )
    return result


def _known_evidence_ids(runtime: RuntimePaths, case_id: str) -> set[str]:
    return {
        item["evidence_id"]
        for item in list_evidence(runtime, case_id)
        if item.get("evidence_id")
    }


def _backend_confirmed_facts(status: dict[str, Any]) -> list[str]:
    facts: list[str] = []
    in_facts = False
    for line in status["progress_note_markdown"].splitlines():
        if line.startswith("## 已证实事实"):
            in_facts = True
            continue
        if in_facts and line.startswith("## "):
            break
        if in_facts and line.startswith("- ") and line != "- 暂无":
            facts.append(line[2:])
    return facts


def _build_prompt(
    status: dict[str, Any],
    focus: str,
    *,
    evidence_pack: dict[str, Any] | None = None,
) -> str:
    payload = {
        "focus": focus,
        "case": status["case"],
        "summary_counts": status["summary_counts"],
        "blockers": status["blockers"],
        "top_recommended_tasks": status["top_recommended_tasks"],
        "recent_evidence": status["recent_evidence"],
        "recent_commands": status["recent_commands"],
        "recent_audits": status["recent_audits"],
        "progress_note_markdown": status["progress_note_markdown"],
    }
    if evidence_pack is not None:
        payload["evidence_pack"] = _compact_evidence_pack(evidence_pack)
    return (
        "你是 TraceUSB 的 Case-aware AI Recommendations advisor。"
        "只返回 JSON object，不要返回 Markdown。"
        "不要输出 confirmed_facts；该字段即使输出也会被后端丢弃。"
        "字段必须包含 high_confidence_judgments, hypotheses, missing_info, "
        "recommended_tasks, recommended_commands, evidence_refs。"
        "所有 evidence_refs 必须来自给定 case context。\n\n"
        + json.dumps(payload, ensure_ascii=False, default=str)
    )


def _evidence_pack_query(focus: str, evidence_pack_query: str | None) -> str:
    query = str(evidence_pack_query or "").strip()
    if query:
        return query
    focus_query = str(focus or "").strip()
    return focus_query or "case context"


def _compact_evidence_pack(evidence_pack: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": evidence_pack.get("schema_version"),
        "case_id": evidence_pack.get("case_id"),
        "query": evidence_pack.get("query"),
        "limit": evidence_pack.get("limit"),
        "snippet_chars": evidence_pack.get("snippet_chars"),
        "results": [
            {
                "rank": item.get("rank"),
                "score": item.get("score"),
                "source_type": item.get("source_type"),
                "source_ref": item.get("source_ref"),
                "title": item.get("title"),
                "rel_path": item.get("rel_path"),
                "sha256": item.get("sha256"),
                "evidence_ids": item.get("evidence_ids", []),
                "matched_terms": item.get("matched_terms", []),
                "snippet": item.get("snippet"),
                "advisory": item.get("advisory", True),
                "confirmed_fact": item.get("confirmed_fact", False),
            }
            for item in evidence_pack.get("results", [])
        ],
        "side_effects": evidence_pack.get("side_effects", {}),
        "warnings": evidence_pack.get("warnings", []),
    }


def _parse_json_object(raw_text: str, warnings: list[str]) -> dict[str, Any]:
    for candidate in _json_candidates(raw_text):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed

    text = raw_text.strip()
    start = text.find("{")
    if start != -1:
        try:
            parsed, _ = json.JSONDecoder().raw_decode(text[start:])
        except json.JSONDecodeError:
            pass
        else:
            if isinstance(parsed, dict):
                return parsed

    warnings.append("LLM returned invalid JSON; advisory fields were left empty.")
    return {}


def _json_candidates(raw_text: str) -> list[str]:
    text = raw_text.strip()
    candidates = [text]
    fenced_json = re.compile(
        r"```[ \t]*json[ \t]*\r?\n(?P<body>.*?)```",
        re.IGNORECASE | re.DOTALL,
    )
    generic_fence = re.compile(
        r"```[ \t]*\r?\n(?P<body>.*?)```",
        re.DOTALL,
    )
    candidates.extend(match.group("body").strip() for match in fenced_json.finditer(text))
    candidates.extend(match.group("body").strip() for match in generic_fence.finditer(text))
    return candidates


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _filter_evidence_refs(
    values: Any,
    known_evidence_ids: set[str],
) -> tuple[list[str], list[str]]:
    valid: list[str] = []
    invalid: list[str] = []
    for item in _string_list(values):
        if item in known_evidence_ids:
            valid.append(item)
        else:
            invalid.append(item)
    warnings = [
        f"LLM evidence_ref ignored because it is not in this case: {item}"
        for item in invalid
    ]
    return _ordered_unique(valid), warnings


def _persist_recommendation(
    runtime: RuntimePaths,
    case_dir: Path,
    result: dict[str, Any],
) -> dict[str, str]:
    output_dir = case_dir / "ai" / "recommendations"
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = uuid4().hex[:8]
    json_path = output_dir / f"{timestamp}-{suffix}-recommendations.json"
    markdown_path = output_dir / f"{timestamp}-{suffix}-recommendations.md"
    json_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    markdown_path.write_text(_render_markdown(result), encoding="utf-8")
    return {
        "json_abs_path": str(json_path.resolve()),
        "json_rel_path": runtime.rel_to_home(json_path).as_posix(),
        "markdown_abs_path": str(markdown_path.resolve()),
        "markdown_rel_path": runtime.rel_to_home(markdown_path).as_posix(),
    }


def _render_markdown(result: dict[str, Any]) -> str:
    return "\n\n".join(
        [
            "# AI 建议 / Case-aware Recommendations",
            f"- case_id: {result['case_id']}",
            f"- focus: {result.get('focus') or '未指定'}",
            _section("已证实事实", result["confirmed_facts"]),
            _section(
                "High Confidence Judgments",
                result["high_confidence_judgments"],
            ),
            _section("待验证假设", result["hypotheses"]),
            _section("待补充资料", result["missing_info"]),
            _section("Recommended Tasks", result["recommended_tasks"]),
            _section("Recommended Commands", result["recommended_commands"]),
            _section("Evidence Refs", result["evidence_refs"]),
            _section("Warnings", result["warnings"]),
        ]
    ) + "\n"


def _section(title: str, items: list[str]) -> str:
    body = "\n".join(f"- {item}" for item in items) if items else "- 暂无"
    return f"## {title}\n\n{body}"


def _ordered_unique(values) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        if value and value not in seen:
            unique.append(str(value))
            seen.add(str(value))
    return unique
