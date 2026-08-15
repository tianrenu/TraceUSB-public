from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from app.core.paths import RuntimePaths
from app.services.case_status import build_case_status
from app.services.evidence_search import search_evidence
from app.services.investigation_review import save_investigation_review_artifact
from app.services.notebook import build_case_notebook
from app.services.reports import save_final_report_draft_artifact
from app.services.scenarios import (
    DEFAULT_SCENARIO_CASE_NAME,
    DEFAULT_SCENARIO_CUSTOMER_NAME,
    load_builtin_scenario,
)


READ_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}

WRITE_CASE_SIDE_EFFECTS = {
    "writes_case_db": True,
    "writes_files": True,
    "writes_audit": True,
    "calls_llm": False,
    "executes_commands": False,
}

WRITE_ARTIFACT_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": True,
    "writes_audit": True,
    "calls_llm": False,
    "executes_commands": False,
}


@dataclass(frozen=True)
class AgentToolResult:
    tool_name: str
    status: str
    result_summary: str
    result: dict[str, Any]
    evidence_refs: list[str]
    artifact_refs: list[dict[str, Any]]
    audit_refs: list[str]
    blockers: list[dict[str, Any]]
    side_effects: dict[str, bool]


@dataclass(frozen=True)
class AgentTool:
    tool_name: str
    description: str
    json_schema: dict[str, Any]
    category: str
    side_effects: dict[str, bool]
    requires_confirmation: bool
    evidence_policy: str
    audit_policy: str
    handler: Callable[[RuntimePaths, str, dict[str, Any]], AgentToolResult]


AGENT_PHASE1_TOOL_NAMES = [
    "case_status_read",
    "scenario_load",
    "evidence_search",
    "notebook_summary",
    "investigation_review_generate",
    "final_report_draft_generate",
]

# Compatibility-only registry: scenario_load may bootstrap a missing demo Case before a
# durable Run is created. It is intentionally absent from InvestigationToolRegistry.


def get_agent_tool_registry() -> list[AgentTool]:
    return [
        AgentTool(
            tool_name="case_status_read",
            description="读取当前 Case Status deterministic summary。",
            json_schema={"type": "object", "properties": {}, "additionalProperties": False},
            category="read",
            side_effects=dict(READ_SIDE_EFFECTS),
            requires_confirmation=False,
            evidence_policy="read_only",
            audit_policy="none",
            handler=_case_status_read,
        ),
        AgentTool(
            tool_name="scenario_load",
            description="导入内置 synthetic scenario 到当前 case。",
            json_schema={
                "type": "object",
                "properties": {
                    "scenario_id": {"type": "string"},
                    "case_name": {"type": "string"},
                    "customer_name": {"type": "string"},
                },
                "required": ["scenario_id"],
                "additionalProperties": False,
            },
            category="write_case",
            side_effects=dict(WRITE_CASE_SIDE_EFFECTS),
            requires_confirmation=False,
            evidence_policy="creates_evidence",
            audit_policy="scenario.loaded",
            handler=_scenario_load,
        ),
        AgentTool(
            tool_name="evidence_search",
            description="按 IOC / IP / keyword 检索当前 case Evidence。",
            json_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "source_type": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            category="read",
            side_effects=dict(READ_SIDE_EFFECTS),
            requires_confirmation=False,
            evidence_policy="returns_refs",
            audit_policy="none",
            handler=_evidence_search,
        ),
        AgentTool(
            tool_name="notebook_summary",
            description="读取 Investigation Notebook 聚合状态。",
            json_schema={"type": "object", "properties": {}, "additionalProperties": False},
            category="read",
            side_effects=dict(READ_SIDE_EFFECTS),
            requires_confirmation=False,
            evidence_policy="returns_refs",
            audit_policy="none",
            handler=_notebook_summary,
        ),
        AgentTool(
            tool_name="investigation_review_generate",
            description="生成 deterministic Investigation Review artifact。",
            json_schema={"type": "object", "properties": {}, "additionalProperties": False},
            category="write_artifact",
            side_effects=dict(WRITE_ARTIFACT_SIDE_EFFECTS),
            requires_confirmation=False,
            evidence_policy="artifact_refs",
            audit_policy="report.review.saved",
            handler=_investigation_review_generate,
        ),
        AgentTool(
            tool_name="final_report_draft_generate",
            description="生成 deterministic Final Report Draft markdown artifact。",
            json_schema={
                "type": "object",
                "properties": {"variant": {"type": "string", "enum": ["full", "brief"]}},
                "additionalProperties": False,
            },
            category="write_artifact",
            side_effects=dict(WRITE_ARTIFACT_SIDE_EFFECTS),
            requires_confirmation=False,
            evidence_policy="artifact_refs",
            audit_policy="report.final_draft.saved",
            handler=_final_report_draft_generate,
        ),
    ]


def run_agent_tool(
    runtime: RuntimePaths,
    case_id: str,
    tool_name: str,
    arguments: dict[str, Any] | None,
) -> AgentToolResult:
    tool = _tool_by_name(tool_name)
    normalized_arguments = arguments or {}
    _validate_required_arguments(tool, normalized_arguments)
    return tool.handler(runtime, case_id, normalized_arguments)


def _tool_by_name(tool_name: str) -> AgentTool:
    for tool in get_agent_tool_registry():
        if tool.tool_name == tool_name:
            return tool
    raise ValueError(f"Unknown agent tool: {tool_name}")


def _validate_required_arguments(tool: AgentTool, arguments: dict[str, Any]) -> None:
    required = tool.json_schema.get("required", [])
    missing = [name for name in required if not str(arguments.get(name) or "").strip()]
    if missing:
        raise ValueError(f"{tool.tool_name} missing required arguments: {', '.join(missing)}")


def _case_status_read(
    runtime: RuntimePaths,
    case_id: str,
    _arguments: dict[str, Any],
) -> AgentToolResult:
    status = build_case_status(runtime, case_id)
    counts = status.get("summary_counts", {})
    return AgentToolResult(
        tool_name="case_status_read",
        status="completed",
        result_summary=(
            f"当前 Case 包含 {counts.get('evidence', 0)} Evidence、"
            f"{counts.get('tasks', 0)} Task、{counts.get('blockers', 0)} blocker。"
        ),
        result=status,
        evidence_refs=_collect_evidence_refs(status),
        artifact_refs=[],
        audit_refs=[],
        blockers=status.get("blockers", []),
        side_effects=dict(READ_SIDE_EFFECTS),
    )


def _scenario_load(
    runtime: RuntimePaths,
    case_id: str,
    arguments: dict[str, Any],
) -> AgentToolResult:
    scenario_id = str(arguments.get("scenario_id") or "").strip()
    scenario_dir = _resolve_scenario_dir(runtime, scenario_id)
    if scenario_dir is None:
        raise FileNotFoundError(f"Scenario not found: {scenario_id}")

    result = load_builtin_scenario(
        runtime=runtime,
        scenario_id=scenario_id,
        scenario_dir=scenario_dir,
        case_id=case_id,
        case_name=str(arguments.get("case_name") or DEFAULT_SCENARIO_CASE_NAME),
        customer_name=str(arguments.get("customer_name") or DEFAULT_SCENARIO_CUSTOMER_NAME),
    )
    evidence_refs = [
        str(item.get("evidence_id"))
        for item in result.get("evidence", [])
        if item.get("evidence_id")
    ]
    return AgentToolResult(
        tool_name="scenario_load",
        status="completed",
        result_summary=f"已导入 {scenario_id}，新增或复用 {len(evidence_refs)} 条 Evidence。",
        result=result,
        evidence_refs=evidence_refs,
        artifact_refs=[],
        audit_refs=[],
        blockers=[],
        side_effects=dict(WRITE_CASE_SIDE_EFFECTS),
    )


def _evidence_search(
    runtime: RuntimePaths,
    case_id: str,
    arguments: dict[str, Any],
) -> AgentToolResult:
    result = search_evidence(
        runtime,
        case_id,
        str(arguments.get("query") or ""),
        source_type=arguments.get("source_type"),
        limit=int(arguments.get("limit") or 10),
    )
    evidence_refs = [
        str(item.get("evidence_id"))
        for item in result.get("results", [])
        if item.get("evidence_id")
    ]
    return AgentToolResult(
        tool_name="evidence_search",
        status="completed",
        result_summary=f"Evidence Search 命中 {result.get('total_matched_evidence', 0)} 条 Evidence。",
        result=result,
        evidence_refs=evidence_refs,
        artifact_refs=[],
        audit_refs=[],
        blockers=[],
        side_effects=dict(READ_SIDE_EFFECTS),
    )


def _notebook_summary(
    runtime: RuntimePaths,
    case_id: str,
    _arguments: dict[str, Any],
) -> AgentToolResult:
    notebook = build_case_notebook(runtime, case_id)
    guidance = notebook.get("workflow_guidance", {})
    return AgentToolResult(
        tool_name="notebook_summary",
        status="completed",
        result_summary=str(guidance.get("summary") or "已读取 Investigation Notebook。"),
        result=notebook,
        evidence_refs=_collect_evidence_refs(notebook),
        artifact_refs=_collect_artifact_refs(notebook),
        audit_refs=[],
        blockers=notebook.get("blockers", []),
        side_effects=dict(READ_SIDE_EFFECTS),
    )


def _investigation_review_generate(
    runtime: RuntimePaths,
    case_id: str,
    _arguments: dict[str, Any],
) -> AgentToolResult:
    result = save_investigation_review_artifact(runtime, case_id)
    return AgentToolResult(
        tool_name="investigation_review_generate",
        status="completed",
        result_summary="已生成 Investigation Review artifact。",
        result=result,
        evidence_refs=_collect_evidence_refs(result),
        artifact_refs=[
            _artifact_ref("investigation_review_json", result.get("json_rel_path"), result.get("json_sha256")),
            _artifact_ref("investigation_review_md", result.get("md_rel_path"), result.get("md_sha256")),
        ],
        audit_refs=_audit_refs(result),
        blockers=[],
        side_effects=dict(WRITE_ARTIFACT_SIDE_EFFECTS),
    )


def _final_report_draft_generate(
    runtime: RuntimePaths,
    case_id: str,
    arguments: dict[str, Any],
) -> AgentToolResult:
    result = save_final_report_draft_artifact(
        runtime,
        case_id,
        variant=str(arguments.get("variant") or "brief"),
    )
    return AgentToolResult(
        tool_name="final_report_draft_generate",
        status="completed",
        result_summary=f"已生成 {result.get('variant', 'brief')} Final Report Draft markdown artifact。",
        result=result,
        evidence_refs=_collect_evidence_refs(result),
        artifact_refs=[
            _artifact_ref("final_report_draft_md", result.get("rel_path"), result.get("sha256"))
        ],
        audit_refs=_audit_refs(result),
        blockers=[],
        side_effects=dict(WRITE_ARTIFACT_SIDE_EFFECTS),
    )


def _resolve_scenario_dir(runtime: RuntimePaths, scenario_id: str) -> Path | None:
    repo_root = Path(__file__).resolve().parents[3]
    for scenarios_root in [
        runtime.traceusb_home / "samples" / "scenarios",
        repo_root / "samples" / "scenarios",
    ]:
        if not scenarios_root.is_dir():
            continue
        candidate = (scenarios_root / scenario_id).resolve()
        try:
            candidate.relative_to(scenarios_root.resolve())
        except ValueError:
            continue
        if candidate.is_dir():
            return candidate
    return None


def _artifact_ref(kind: str, rel_path: Any, sha256: Any) -> dict[str, Any]:
    return {
        "kind": kind,
        "rel_path": str(rel_path or ""),
        "sha256": str(sha256 or ""),
    }


def _audit_refs(value: dict[str, Any]) -> list[str]:
    audit = value.get("audit") if isinstance(value.get("audit"), dict) else {}
    audit_id = str(audit.get("audit_id") or "")
    return [audit_id] if audit_id else []


def _collect_evidence_refs(value: Any) -> list[str]:
    refs: list[str] = []

    def visit(current: Any) -> None:
        if isinstance(current, dict):
            for key, item in current.items():
                if key in {"evidence_id", "related_evidence_id"} and str(item).startswith("EV-"):
                    refs.append(str(item))
                elif key in {"evidence_ids", "evidence_refs"} and isinstance(item, list):
                    refs.extend(str(entry) for entry in item if str(entry).startswith("EV-"))
                else:
                    visit(item)
        elif isinstance(current, list):
            for item in current:
                visit(item)

    visit(value)
    return _ordered_unique(refs)


def _collect_artifact_refs(value: Any) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []

    def visit(current: Any) -> None:
        if isinstance(current, dict):
            if current.get("rel_path") and current.get("sha256"):
                refs.append(
                    _artifact_ref(
                        str(current.get("kind") or current.get("category") or "case_artifact"),
                        current.get("rel_path"),
                        current.get("sha256"),
                    )
                )
            for item in current.values():
                visit(item)
        elif isinstance(current, list):
            for item in current:
                visit(item)

    visit(value)
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for ref in refs:
        marker = (ref["kind"], ref["rel_path"])
        if marker in seen:
            continue
        seen.add(marker)
        deduped.append(ref)
    return deduped


def _ordered_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result
