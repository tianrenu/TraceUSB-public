from __future__ import annotations

import hashlib
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.domain.investigation_claims import ReportConfirmedClaimInput
from app.domain.investigation_runs import canonical_json
from app.services.audit import append_audit_event
from app.services.case_status import build_case_status
from app.services.case_graph import filter_graph_to_verified_claim_authority
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.cases import safe_case_dir
from app.services.docx_writer import write_docx_report
from app.services.investigation_claims import (
    VerifiedClaimProjection,
    confirmed_claim_authority_summary,
    report_confirmed_inputs,
    verified_claim_projections_for_case,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.pdf_writer import write_pdf_report
from app.services.response_guidance import build_response_guidance
from app.services.timeline import build_case_timeline


ReportBlock = dict[str, Any]
ReportSection = dict[str, Any]
ReportModel = dict[str, Any]

REPORT_SCHEMA_VERSION = "traceusb.final_report.v2"
REPORT_VARIANTS = {"full", "brief"}
REPORT_DELIVERY_AUTHORITY_SCHEMA_VERSION = "traceusb.final_report_delivery_authority.v1"


def _normalize_report_variant(variant: str | None) -> str:
    normalized = (variant or "full").strip().lower()
    if normalized not in REPORT_VARIANTS:
        raise ValueError("variant must be one of: full, brief")
    return normalized


def _new_report_id(generated_at: datetime) -> str:
    timestamp = generated_at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"RPT-{timestamp}-{uuid4().hex[:8]}"


def _report_side_effects() -> dict[str, bool]:
    return {
        "writes_files": True,
        "writes_audit": True,
        "writes_graph": False,
        "writes_tasks": False,
        "writes_evidence_record": False,
        "writes_command": False,
        "calls_llm": False,
        "executes_commands": False,
        "creates_confirmed_fact": False,
        "renders_images": False,
    }


def save_progress_note_artifact(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_status = build_case_status(runtime, case_id)
    markdown = case_status["progress_note_markdown"]
    return _save_markdown_report_artifact(
        runtime=runtime,
        case_id=case_id,
        markdown=markdown,
        subdir="progress-notes",
        filename_prefix="progress-note",
        action_type="report.progress_note.saved",
    )


def save_final_report_draft_artifact(
    runtime: RuntimePaths,
    case_id: str,
    *,
    variant: str = "full",
    verified_claims: Iterable[VerifiedClaimProjection | None] | None = None,
) -> dict[str, Any]:
    report_model = _build_final_report_draft_model(
        runtime,
        case_id,
        variant=variant,
        verified_claims=verified_claims,
    )
    markdown = _render_report_model_markdown(report_model)
    return _save_markdown_report_artifact(
        runtime=runtime,
        case_id=case_id,
        markdown=markdown,
        subdir="final-drafts",
        filename_prefix=f"final-draft-{report_model['variant']}",
        action_type="report.final_draft.saved",
        report_model=report_model,
    )


def save_final_report_draft_docx_artifact(
    runtime: RuntimePaths,
    case_id: str,
    *,
    variant: str = "full",
    verified_claims: Iterable[VerifiedClaimProjection | None] | None = None,
) -> dict[str, Any]:
    report_model = _build_final_report_draft_model(
        runtime,
        case_id,
        variant=variant,
        verified_claims=verified_claims,
    )
    return _save_docx_report_artifact(
        runtime=runtime,
        case_id=case_id,
        report_model=report_model,
        subdir="final-drafts",
        filename_prefix="final-draft",
        action_type="report.final_draft_docx.saved",
    )


def save_final_report_draft_pdf_artifact(
    runtime: RuntimePaths,
    case_id: str,
    *,
    variant: str = "full",
    verified_claims: Iterable[VerifiedClaimProjection | None] | None = None,
) -> dict[str, Any]:
    report_model = _build_final_report_draft_model(
        runtime,
        case_id,
        variant=variant,
        verified_claims=verified_claims,
    )
    return _save_pdf_report_artifact(
        runtime=runtime,
        case_id=case_id,
        report_model=report_model,
        subdir="final-drafts",
        filename_prefix="final-draft",
        action_type="report.final_draft_pdf.saved",
    )


def build_final_report_draft_markdown(
    runtime: RuntimePaths,
    case_id: str,
    *,
    variant: str = "full",
    verified_claims: Iterable[VerifiedClaimProjection | None] | None = None,
) -> str:
    return _render_report_model_markdown(
        _build_final_report_draft_model(
            runtime,
            case_id,
            variant=variant,
            verified_claims=verified_claims,
        )
    )


def _build_final_report_draft_model(
    runtime: RuntimePaths,
    case_id: str,
    *,
    variant: str = "full",
    verified_claims: Iterable[VerifiedClaimProjection | None] | None = None,
) -> ReportModel:
    normalized_variant = _normalize_report_variant(variant)
    case_status = build_case_status(runtime, case_id)
    case = case_status["case"]
    graph = read_graph(runtime, case_id)
    evidence = list_evidence(runtime, case_id)
    commands = list_commands(runtime, case_id)
    tasks = list_tasks(runtime, case_id)
    audit_events = list_audit_events(runtime, case_id)
    timeline = build_case_timeline(runtime, case_id)
    claim_projections = (
        verified_claim_projections_for_case(
            runtime,
            SQLiteRuntimeProjectionStore(runtime),
            case_id=case_id,
        )
        if verified_claims is None
        else verified_claims
    )
    confirmed_claims = report_confirmed_inputs(
        claim_projections,
        expected_case_id=case_id,
        expected_runtime=runtime,
    )
    claim_authority = confirmed_claim_authority_summary(confirmed_claims)
    response_guidance = build_response_guidance(runtime, case_id)
    graph = filter_graph_to_verified_claim_authority(
        graph,
        confirmed_claims,
        expected_case_id=case_id,
        runtime=runtime,
    )
    generated_at_dt = datetime.now(timezone.utc)
    generated_at = generated_at_dt.isoformat()
    report_id = _new_report_id(generated_at_dt)
    side_effects = _report_side_effects()
    sections = _full_report_sections(
        case=case,
        case_status=case_status,
        graph=graph,
        evidence=evidence,
        commands=commands,
        tasks=tasks,
        audit_events=audit_events,
        timeline=timeline,
        confirmed_claims=confirmed_claims,
        response_guidance=response_guidance,
        generated_at=generated_at,
        report_id=report_id,
        variant=normalized_variant,
        side_effects=side_effects,
    )
    if normalized_variant == "brief":
        sections = _brief_report_sections(sections)

    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_id": report_id,
        "variant": normalized_variant,
        "title": "TraceUSB 最终报告草稿",
        "draft_notice": "DRAFT - 待人工复核",
        "generated_at": generated_at,
        "case": {
            "case_id": case["case_id"],
            "name": case.get("name") or "未填写",
            "customer_name": case.get("customer_name") or "未填写",
        },
        "summary_counts": case_status["summary_counts"],
        "source_summary": {
            "evidence": case_status["summary_counts"]["evidence"],
            "commands": case_status["summary_counts"]["commands"],
            "tasks": case_status["summary_counts"]["tasks"],
            "graph_edges": case_status["summary_counts"]["graph_edges"],
            "verified_claims": len(confirmed_claims),
            "verified_claim_ids": list(claim_authority["verified_claim_ids"]),
        },
        "claim_authority": claim_authority,
        "response_guidance": response_guidance,
        "side_effects": side_effects,
        "sections": sections,
    }


def _full_report_sections(
    *,
    case: dict[str, Any],
    case_status: dict[str, Any],
    graph: dict[str, list[dict[str, Any]]],
    evidence: list[dict[str, Any]],
    commands: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    audit_events: list[dict[str, Any]],
    timeline: dict[str, Any],
    confirmed_claims: list[ReportConfirmedClaimInput],
    response_guidance: dict[str, Any],
    generated_at: str,
    report_id: str,
    variant: str,
    side_effects: dict[str, bool],
) -> list[ReportSection]:
    return [
        _metadata_section(
            case=case,
            case_status=case_status,
            generated_at=generated_at,
            report_id=report_id,
            variant=variant,
            side_effects=side_effects,
        ),
        _executive_summary_section(case_status),
        {
            "heading": "Incident Overview",
            "blocks": [
                {"type": "bullet", "text": "DRAFT - 待人工复核"},
                {"type": "bullet", "text": f"Case ID: `{_inline(case['case_id'])}`"},
                {
                    "type": "bullet",
                    "text": f"Case Name: {_inline(case.get('name') or '未填写')}",
                },
                {
                    "type": "bullet",
                    "text": f"Customer: {_inline(case.get('customer_name') or '未填写')}",
                },
                {"type": "bullet", "text": f"Generated At UTC: `{generated_at}`"},
                {
                    "type": "bullet",
                    "text": (
                        f"Current Records: {case_status['summary_counts']['evidence']} Evidence, "
                        f"{case_status['summary_counts']['commands']} Commands, "
                        f"{case_status['summary_counts']['tasks']} Tasks, "
                        f"{case_status['summary_counts']['graph_edges']} Graph Edges"
                    ),
                },
            ],
        },
        {
            "heading": "Confirmed Incident Attribution",
            "blocks": _line_blocks(
                _semantic_finding_lines(
                    confirmed_claims,
                    category="incident_attribution",
                    dispositions={"attributed"},
                )
            ),
        },
        {
            "heading": "Unresolved Attribution",
            "blocks": _line_blocks(
                _semantic_finding_lines(
                    confirmed_claims,
                    category="incident_attribution",
                    dispositions={"unresolved_due_evidence_gap", "excluded"},
                )
            ),
        },
        {
            "heading": "Independent Security Findings",
            "blocks": _line_blocks(
                _semantic_finding_lines(
                    confirmed_claims,
                    category="independent_security_finding",
                )
            ),
        },
        {
            "heading": "Negative Observations",
            "blocks": _line_blocks(
                _semantic_finding_lines(
                    confirmed_claims,
                    category="negative_observation",
                )
            ),
        },
        {
            "heading": "Control Validation",
            "blocks": _line_blocks(
                _semantic_finding_lines(
                    confirmed_claims,
                    category="control_validation",
                )
            ),
        },
        {
            "heading": "Confirmed Facts",
            "blocks": _line_blocks(
                _confirmed_fact_lines(
                    graph,
                    evidence,
                    commands,
                    confirmed_claims,
                )
            ),
        },
        {
            "heading": "Investigation Timeline Summary",
            "blocks": _line_blocks(_timeline_lines(timeline["events"])),
        },
        {
            "heading": "Graph Findings / Attack Path Draft",
            "blocks": _line_blocks(_graph_finding_lines(graph)),
        },
        {
            "heading": "Command & Collection Summary",
            "blocks": _line_blocks(_command_summary_lines(commands)),
        },
        {
            "heading": "Response Guidance / 处置建议",
            "blocks": _line_blocks(_response_guidance_lines(response_guidance)),
        },
        {
            "heading": "Open Blockers / Missing Information",
            "blocks": _line_blocks(_blocker_lines(case_status["blockers"])),
        },
        {
            "heading": "Unconfirmed Risks / Hypotheses",
            "blocks": _line_blocks(_hypothesis_lines(graph, tasks, audit_events)),
        },
        _evidence_appendix_section(evidence),
    ]


def _brief_report_sections(sections: list[ReportSection]) -> list[ReportSection]:
    brief_headings = {
        "Report Metadata",
        "Executive Summary",
        "Confirmed Facts",
        "Confirmed Incident Attribution",
        "Unresolved Attribution",
        "Independent Security Findings",
        "Negative Observations",
        "Control Validation",
        "Investigation Timeline Summary",
        "Open Blockers / Missing Information",
        "Response Guidance / 处置建议",
        "Unconfirmed Risks / Hypotheses",
        "Evidence Appendix",
    }
    return [section for section in sections if section.get("heading") in brief_headings]


def _metadata_section(
    *,
    case: dict[str, Any],
    case_status: dict[str, Any],
    generated_at: str,
    report_id: str,
    variant: str,
    side_effects: dict[str, bool],
) -> ReportSection:
    return {
        "heading": "Report Metadata",
        "blocks": [
            {"type": "bullet", "text": "DRAFT - 待人工复核"},
            {"type": "bullet", "text": f"Report ID: `{_inline(report_id)}`"},
            {"type": "bullet", "text": f"Schema Version: `{REPORT_SCHEMA_VERSION}`"},
            {"type": "bullet", "text": f"Variant: `{_inline(variant)}`"},
            {"type": "bullet", "text": f"Case ID: `{_inline(case['case_id'])}`"},
            {"type": "bullet", "text": f"Case Name: {_inline(case.get('name') or '未填写')}"},
            {
                "type": "bullet",
                "text": f"Customer: {_inline(case.get('customer_name') or '未填写')}",
            },
            {"type": "bullet", "text": f"Generated At UTC: `{generated_at}`"},
            {
                "type": "bullet",
                "text": (
                    f"Source Summary: {case_status['summary_counts']['evidence']} Evidence, "
                    f"{case_status['summary_counts']['commands']} Commands, "
                    f"{case_status['summary_counts']['tasks']} Tasks, "
                    f"{case_status['summary_counts']['graph_edges']} Graph Edges"
                ),
            },
            {
                "type": "bullet",
                "text": (
                    "Side Effects: "
                    f"calls_llm={side_effects['calls_llm']}, "
                    f"executes_commands={side_effects['executes_commands']}, "
                    f"renders_images={side_effects['renders_images']}"
                ),
            },
        ],
    }


def _executive_summary_section(case_status: dict[str, Any]) -> ReportSection:
    counts = case_status["summary_counts"]
    return {
        "heading": "Executive Summary",
        "blocks": [
            {
                "type": "bullet",
                "text": (
                    f"当前案件包含 {counts['evidence']} Evidence、{counts['commands']} Commands、"
                    f"{counts['tasks']} Tasks、{counts['graph_edges']} Graph Edges。"
                ),
            },
            {
                "type": "bullet",
                "text": "Confirmed Facts require Evidence ID；缺少 Evidence ID 的内容只能作为 hypothesis / blocker / advisory item。",
            },
            {
                "type": "bullet",
                "text": "No image rendering；本报告不生成 graph image、browser capture 或 publication-grade layout。",
            },
            {
                "type": "bullet",
                "text": "本报告为 deterministic draft，不调用 MiniMax / LLM，不新增事实判断。",
            },
        ],
    }


def _evidence_appendix_section(evidence: list[dict[str, Any]]) -> ReportSection:
    return {
        "heading": "Evidence Appendix",
        "blocks": [
            {
                "type": "table",
                "headers": [
                    "Evidence ID",
                    "Source Type",
                    "Original Filename",
                    "SHA256",
                    "Stored Rel Path",
                ],
                "rows": _evidence_appendix_rows(evidence),
                "empty_text": "暂无 Evidence。",
            }
        ],
    }


def _save_markdown_report_artifact(
    *,
    runtime: RuntimePaths,
    case_id: str,
    markdown: str,
    subdir: str,
    filename_prefix: str,
    action_type: str,
    report_model: ReportModel | None = None,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")
    output_dir = case_dir / "reports" / subdir
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = output_dir / f"{filename_prefix}-{timestamp}-{uuid4().hex[:8]}.md"
    output_path.write_text(markdown, encoding="utf-8")
    content = output_path.read_bytes()
    sha256 = hashlib.sha256(content).hexdigest()
    abs_path = str(output_path.resolve())
    rel_path = runtime.rel_to_home(output_path).as_posix()
    audit_details = {
        "case_id": case_id,
        "abs_path": abs_path,
        "rel_path": rel_path,
        "sha256": sha256,
        "size": len(content),
        "source": "deterministic_final_report_draft",
        "format": "markdown",
    }
    if report_model is not None:
        audit_details.update(_report_artifact_metadata(report_model))
    audit_id = append_audit_event(case_dir, action_type, audit_details)

    response = {
        "case_id": case_id,
        "markdown": markdown,
        "abs_path": abs_path,
        "rel_path": rel_path,
        "sha256": sha256,
        "audit": {
            "action_type": action_type,
            "audit_id": audit_id,
        },
    }
    if report_model is not None:
        response.update(_report_artifact_metadata(report_model))
    return response


def _save_docx_report_artifact(
    *,
    runtime: RuntimePaths,
    case_id: str,
    report_model: ReportModel,
    subdir: str,
    filename_prefix: str,
    action_type: str,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")
    output_dir = case_dir / "reports" / subdir
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = output_dir / f"{filename_prefix}-{timestamp}-{uuid4().hex[:8]}.docx"
    write_docx_report(output_path, report_model)
    content = output_path.read_bytes()
    sha256 = hashlib.sha256(content).hexdigest()
    abs_path = str(output_path.resolve())
    rel_path = runtime.rel_to_home(output_path).as_posix()
    audit_details = {
        "case_id": case_id,
        "abs_path": abs_path,
        "rel_path": rel_path,
        "sha256": sha256,
        "size": len(content),
        "source": "deterministic_final_report_draft",
        "format": "docx",
    }
    audit_details.update(_report_artifact_metadata(report_model))
    audit_id = append_audit_event(case_dir, action_type, audit_details)

    return {
        "case_id": case_id,
        **_report_artifact_metadata(report_model),
        "abs_path": abs_path,
        "rel_path": rel_path,
        "sha256": sha256,
        "size": len(content),
        "audit": {
            "action_type": action_type,
            "audit_id": audit_id,
        },
    }


def _save_pdf_report_artifact(
    *,
    runtime: RuntimePaths,
    case_id: str,
    report_model: ReportModel,
    subdir: str,
    filename_prefix: str,
    action_type: str,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")
    output_dir = case_dir / "reports" / subdir
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = output_dir / f"{filename_prefix}-{timestamp}-{uuid4().hex[:8]}.pdf"
    write_pdf_report(output_path, report_model)
    content = output_path.read_bytes()
    sha256 = hashlib.sha256(content).hexdigest()
    abs_path = str(output_path.resolve())
    rel_path = runtime.rel_to_home(output_path).as_posix()
    audit_details = {
        "case_id": case_id,
        "abs_path": abs_path,
        "rel_path": rel_path,
        "sha256": sha256,
        "size": len(content),
        "source": "deterministic_final_report_draft",
        "format": "pdf",
    }
    audit_details.update(_report_artifact_metadata(report_model))
    audit_id = append_audit_event(case_dir, action_type, audit_details)

    return {
        "case_id": case_id,
        **_report_artifact_metadata(report_model),
        "abs_path": abs_path,
        "rel_path": rel_path,
        "sha256": sha256,
        "size": len(content),
        "audit": {
            "action_type": action_type,
            "audit_id": audit_id,
        },
    }


def _report_artifact_metadata(report_model: ReportModel) -> dict[str, Any]:
    claim_authority = report_model.get("claim_authority")
    if not isinstance(claim_authority, dict):
        raise ValueError("Report Claim authority is missing.")
    authority_digest = hashlib.sha256(
        canonical_json(claim_authority).encode("utf-8")
    ).hexdigest()
    return {
        "schema_version": report_model["schema_version"],
        "report_id": report_model["report_id"],
        "variant": report_model["variant"],
        "delivery_authority_schema_version": REPORT_DELIVERY_AUTHORITY_SCHEMA_VERSION,
        "claim_authority_digest": authority_digest,
        "verified_claim_count": int(claim_authority.get("verified_claim_count") or 0),
        "evidence_ref_count": len(claim_authority.get("evidence_ids") or []),
        "side_effects": report_model["side_effects"],
    }


def _line_blocks(lines: list[str]) -> list[ReportBlock]:
    blocks: list[ReportBlock] = []
    for line in lines:
        if line.startswith("- "):
            blocks.append({"type": "bullet", "text": line[2:]})
        elif line.startswith("  - "):
            blocks.append({"type": "bullet", "text": line[4:], "indent": 1})
        elif line:
            blocks.append({"type": "paragraph", "text": line})
    return blocks


def _evidence_appendix_rows(evidence: list[dict[str, Any]]) -> list[list[str]]:
    rows: list[list[str]] = []
    for item in evidence:
        rows.append(
            [
                _cell(item.get("evidence_id")),
                _cell(item.get("source_type")),
                _cell(item.get("original_filename")),
                _cell(item.get("sha256")),
                _cell(item.get("stored_rel_path")),
            ]
        )
    return rows


def _render_report_model_markdown(model: ReportModel) -> str:
    lines: list[str] = [f"# {model['title']}", ""]
    for section in model["sections"]:
        lines.extend([f"## {section['heading']}", ""])
        for block in section["blocks"]:
            lines.extend(_render_block_markdown(block))
        lines.append("")
    lines.extend(["<!-- end-of-report -->", ""])
    return "\n".join(lines)


def _render_block_markdown(block: ReportBlock) -> list[str]:
    block_type = block.get("type")
    if block_type == "bullet":
        indent = "  " * int(block.get("indent", 0))
        return [f"{indent}- {block.get('text', '')}"]
    if block_type == "table":
        rows = block.get("rows", [])
        if not rows:
            return [str(block.get("empty_text") or "")]
        headers = [str(value) for value in block["headers"]]
        lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
        ]
        for row in rows:
            lines.append("| " + " | ".join(str(value) for value in row) + " |")
        return lines
    return [str(block.get("text") or "")]


def _confirmed_fact_lines(
    graph: dict[str, list[dict[str, Any]]],
    evidence: list[dict[str, Any]],
    commands: list[dict[str, Any]],
    confirmed_claims: list[ReportConfirmedClaimInput],
) -> list[str]:
    lines: list[str] = []
    verified_claim_ids = {claim.claim_id for claim in confirmed_claims}
    verified_claim_node_ids = {
        str(node.get("node_id") or "")
        for node in graph["nodes"]
        if _is_current_verified_claim_node(node, verified_claim_ids)
    }
    for claim in confirmed_claims:
        if claim.finding is not None:
            continue
        lines.append(
            "- "
            f"Verified Claim `{_inline(claim.claim_id)}`: {_inline(claim.text)} "
            f"[{', '.join(claim.evidence_ids)}] "
            f"(audit=`{_inline(claim.audit_id)}`)"
        )
    for item in evidence:
        evidence_id = str(item.get("evidence_id") or "")
        if evidence_id:
            lines.append(
                "- "
                f"Evidence `{_inline(evidence_id)}` 已作为 `{_inline(item.get('source_type'))}` "
                f"落盘，文件名 `{_inline(item.get('original_filename'))}`。 [{evidence_id}]"
            )
    for node in graph["nodes"]:
        if _is_verified_claim_graph_node(node) and not _is_current_verified_claim_node(
            node, verified_claim_ids
        ):
            continue
        evidence_ids = _node_evidence_ids(node)
        if evidence_ids:
            lines.append(
                "- "
                f"Graph Node `{_inline(node.get('node_id'))}` "
                f"({_inline(node.get('node_type'))}) `{_inline(node.get('label'))}` "
                f"有 Evidence 支撑。 [{', '.join(evidence_ids)}]"
            )
    for edge in graph["edges"]:
        if _is_verified_claim_graph_edge(edge) and str(
            edge.get("target_node_id") or ""
        ) not in verified_claim_node_ids:
            continue
        evidence_id = str(edge.get("evidence_id") or "")
        if evidence_id:
            lines.append(
                "- "
                f"Graph Edge `{_inline(edge.get('edge_id'))}` "
                f"`{_inline(edge.get('edge_type'))}` connects "
                f"`{_inline(edge.get('source_node_id'))}` -> "
                f"`{_inline(edge.get('target_node_id'))}`。 [{evidence_id}]"
            )
    for command in commands:
        evidence_id = str(command.get("evidence_id") or "")
        if evidence_id:
            lines.append(
                "- "
                f"Command `{_inline(command.get('command_id'))}` 已生成 Evidence，"
                f"exit_code={_inline(command.get('exit_code'))}。 [{evidence_id}]"
            )
    gated = [line for line in _ordered_unique(lines) if "EV-" in line]
    return gated or ["- 暂无已确认事实。"]


def _is_verified_claim_graph_node(node: dict[str, Any]) -> bool:
    properties = node.get("properties")
    return (
        isinstance(properties, dict)
        and str(properties.get("schema_version") or "").startswith(
            "traceusb.verified_claim_graph."
        )
        and bool(str(properties.get("claim_id") or ""))
    )


def _is_current_verified_claim_node(
    node: dict[str, Any],
    verified_claim_ids: set[str],
) -> bool:
    properties = node.get("properties")
    return _is_verified_claim_graph_node(node) and isinstance(properties, dict) and str(
        properties.get("claim_id") or ""
    ) in verified_claim_ids


def _is_verified_claim_graph_edge(edge: dict[str, Any]) -> bool:
    return str(edge.get("edge_id") or "").startswith("AGE-CLAIM-") or str(
        edge.get("target_node_id") or ""
    ).startswith("AGN-CLAIM-")


def _semantic_finding_lines(
    confirmed_claims: list[ReportConfirmedClaimInput],
    *,
    category: str,
    dispositions: set[str] | None = None,
) -> list[str]:
    lines: list[str] = []
    for claim in confirmed_claims:
        finding = claim.finding
        if finding is None or finding.finding_category.value != category:
            continue
        if dispositions is not None and finding.disposition.value not in dispositions:
            continue
        coverage = finding.coverage
        time_range = coverage.time_range
        lines.append(
            "- "
            f"Finding `{_inline(claim.claim_id)}` "
            f"disposition=`{finding.disposition.value}`: {_inline(claim.text)} "
            f"[{', '.join(claim.evidence_ids)}]; "
            f"coverage.time_range=`{_inline(time_range.start) or 'unknown'}`.."
            f"`{_inline(time_range.end) or 'unknown'}`; "
            f"targets={', '.join(_inline(item) for item in coverage.targets)}; "
            f"method={_inline(coverage.query_or_method)}; "
            f"collection_position={_inline(coverage.collection_position) or 'not_applicable'}; "
            f"known_limitations="
            f"{'; '.join(_inline(item) for item in coverage.known_limitations) or 'none stated'}."
        )
    return _ordered_unique(lines) or ["- 暂无此类 Evidence-backed Finding。"]


def _timeline_lines(events: list[dict[str, Any]]) -> list[str]:
    if not events:
        return ["- 暂无 Timeline events。"]
    selected = events[:8] if len(events) <= 16 else [*events[:8], *events[-8:]]
    lines: list[str] = []
    for event in selected:
        refs = _evidence_suffix(event.get("evidence_ids", []))
        audit_action = f", audit_action={_inline(event.get('audit_action'))}" if event.get("audit_action") else ""
        lines.append(
            "- "
            f"`{_inline(event.get('ts') or 'no timestamp')}` "
            f"{_inline(event.get('kind'))} `{_inline(event.get('ref_id'))}`: "
            f"{_inline(event.get('title'))}{audit_action}{refs}"
        )
    if len(events) > len(selected):
        lines.append(f"- Timeline 共 {len(events)} 条 record-level events，本节展示前 8 条和最新 8 条。")
    return lines


def _graph_finding_lines(graph: dict[str, list[dict[str, Any]]]) -> list[str]:
    lines = [
        "- "
        f"`{_inline(edge.get('edge_id'))}` `{_inline(edge.get('edge_type'))}`: "
        f"`{_inline(edge.get('source_node_id'))}` -> "
        f"`{_inline(edge.get('target_node_id'))}` [{edge.get('evidence_id')}]"
        for edge in graph["edges"]
        if edge.get("evidence_id")
    ]
    return lines or ["- 暂无 Evidence-backed Graph findings。"]


def _command_summary_lines(commands: list[dict[str, Any]]) -> list[str]:
    if not commands:
        return ["- 暂无 Command / Collection 记录。"]
    lines = [f"- Command 总数: {len(commands)}"]
    for command in commands[-10:]:
        refs = _evidence_suffix([command.get("evidence_id")])
        lines.append(
            "- "
            f"`{_inline(command.get('command_id'))}` "
            f"generated_by=`{_inline(command.get('generated_by'))}`, "
            f"shell=`{_inline(command.get('shell_type'))}`, "
            f"exit_code={_inline(command.get('exit_code'))}{refs}"
        )
        command_text = _inline(command.get("command_text"))
        if command_text:
            lines.append(f"  - Command Text: `{command_text}`")
    return lines


def _blocker_lines(blockers: list[dict[str, Any]]) -> list[str]:
    if not blockers:
        return ["- 暂无 Open Blockers。"]
    return [
        "- "
        f"{_inline(blocker.get('severity'))}: {_inline(blocker.get('message'))}"
        f"{_evidence_suffix(blocker.get('evidence_ids', []))}"
        for blocker in blockers
    ]


def _response_guidance_lines(guidance: dict[str, Any]) -> list[str]:
    """Render only the bounded advisory projection; never render commands."""

    lines: list[str] = []
    items = guidance.get("guidance") if isinstance(guidance, dict) else []
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            evidence_ids = _evidence_suffix(item.get("evidence_ids", []))
            limitations = item.get("coverage", {}).get("known_limitations", [])
            limitation_text = "; ".join(
                _inline(value) for value in limitations if value
            ) or "none stated"
            lines.append(
                "- "
                f"[{_inline(item.get('priority'))}] {_inline(item.get('action_code'))}: "
                f"{_inline(item.get('summary'))}; Claim `{_inline(item.get('claim_id'))}`"
                f"{evidence_ids}; limitations={limitation_text}; "
                "advisory=true, confirmed_fact=false, executed=false, "
                "requires_operator_decision=true."
            )
    manual_items = guidance.get("manual_review") if isinstance(guidance, dict) else []
    if isinstance(manual_items, list):
        for item in manual_items:
            if not isinstance(item, dict):
                continue
            lines.append(
                "- "
                f"Claim `{_inline(item.get('claim_id'))}` 保留人工复核："
                f"reason=`{_inline(item.get('reason_code'))}`"
                f"{_evidence_suffix(item.get('evidence_ids', []))}。"
            )
    if not lines:
        return [
            "- 暂无可由已确认 Semantic Finding 生成的 Evidence-linked 处置建议；"
            "保留人工复核与后续调查。"
        ]
    lines.append(
        "- 所有条目均为 advisory、未执行建议，不代表主机已隔离、封禁、终止、清除或案件结案。"
    )
    return _ordered_unique(lines)


def _hypothesis_lines(
    graph: dict[str, list[dict[str, Any]]],
    tasks: list[dict[str, Any]],
    audit_events: list[dict[str, Any]],
) -> list[str]:
    lines: list[str] = []
    for node in graph["nodes"]:
        if node.get("node_type") in {"HypothesisNode", "QuestionNode"}:
            lines.append(
                "- "
                f"假设 / 待验证: Graph Node `{_inline(node.get('label'))}` "
                "未经证实，需进一步验证。"
            )
    for task in tasks:
        if task.get("status") in {"ready", "in_progress", "waiting_customer", "waiting_authorization", "blocked"}:
            reason = f" Blocker: {_inline(task.get('blocker_reason'))}" if task.get("blocker_reason") else ""
            lines.append(
                "- "
                f"假设 / 待验证: Task `{_inline(task.get('task_id'))}` "
                f"{_inline(task.get('title'))}.{reason} 未经证实，需进一步验证。"
            )
    for event in audit_events:
        details = event.get("details") if isinstance(event.get("details"), dict) else {}
        for text in _strings_from_keys(details, {"hypotheses", "hypothesis", "blockers"}):
            lines.append(f"- 假设 / 待验证: {_inline(text)} 未经证实，需进一步验证。")
    return _ordered_unique(lines) or ["- 暂无待验证假设。"]


def _evidence_appendix_lines(evidence: list[dict[str, Any]]) -> list[str]:
    if not evidence:
        return ["暂无 Evidence。"]
    lines = [
        "| Evidence ID | Source Type | Original Filename | SHA256 | Stored Rel Path |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in evidence:
        lines.append(
            "| "
            f"{_cell(item.get('evidence_id'))} | "
            f"{_cell(item.get('source_type'))} | "
            f"{_cell(item.get('original_filename'))} | "
            f"{_cell(item.get('sha256'))} | "
            f"{_cell(item.get('stored_rel_path'))} |"
        )
    return lines


def _node_evidence_ids(node: dict[str, Any]) -> list[str]:
    properties = node.get("properties") if isinstance(node.get("properties"), dict) else {}
    values = properties.get("evidence_ids", [])
    if not isinstance(values, list):
        return []
    return _ordered_unique(str(value) for value in values if str(value).startswith("EV-"))


def _evidence_suffix(values: list[Any]) -> str:
    refs = _ordered_unique(str(value) for value in values if value and str(value).startswith("EV-"))
    return f" [{', '.join(refs)}]" if refs else ""


def _strings_from_keys(value: Any, keys: set[str]) -> list[str]:
    results: list[str] = []

    def visit(current: Any, key: str = "") -> None:
        if isinstance(current, dict):
            for child_key, child_value in current.items():
                visit(child_value, str(child_key))
            return
        if isinstance(current, list):
            for item in current:
                visit(item, key)
            return
        if key in keys and current:
            results.append(str(current))

    visit(value)
    return results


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
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result
