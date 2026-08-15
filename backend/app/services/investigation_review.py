from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable
from uuid import uuid4

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.case_read import (
    CaseReadNotFound,
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.case_graph import filter_graph_to_verified_claim_authority
from app.services.case_status import build_case_status
from app.services.cases import safe_case_dir, safe_case_managed_path, validate_case_id
from app.services.investigation_claims import (
    CLAIM_AUTHORITY_SCHEMA_VERSION,
    confirmed_claim_authority_summary,
    report_confirmed_inputs,
    verified_claim_projections_for_case,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.timeline import build_case_timeline


SCHEMA_VERSION = "traceusb.investigation_review.v1"
CONSUMER_PROJECTION_SCHEMA_VERSION = "traceusb.investigation_review_consumer.v1"
REVIEW_CONSUMER_MAX_JSON_BYTES = 32 * 1024 * 1024
CONSUMER_MAX_EVIDENCE_IDS_PER_ARTIFACT = 256

SIDE_EFFECTS = {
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

ARTIFACT_REF_PATTERNS = (
    "reports/progress-notes/*.md",
    "reports/final-drafts/*.md",
    "reports/final-drafts/*.docx",
    "reports/final-drafts/*.pdf",
    "reports/request-packs/*.md",
    "reports/request-packs/*.json",
    "exports/audit/*.json",
    "exports/audit/*.md",
    "exports/bundles/*/manifest.json",
    "exports/bundles/*/manifest.md",
    "derived/**/*.json",
    "ai/context/*.json",
    "recovery/blocker-links/*.json",
)

_EVIDENCE_ID_RE = re.compile(r"\bEV-[A-Za-z0-9_-]+\b")
_CREDENTIAL_PATH_RE = re.compile(
    r"(?i)(^|[/\\._-])("
    r"\.env|local\.env|secret|token|password|passwd|private[-_]?key|"
    r"apikey|api[-_]?key"
    r")($|[/\\._-])"
)
_CONFIG_PATH_RE = re.compile(r"(?i)(^|[/\\.])config($|[/\\.])")
_CREDENTIAL_CONTENT_RE = re.compile(
    r"(?i)\b("
    r"MiniMax_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|"
    r"api[-_]?key|token|password|passwd|pwd|secret|client[-_]?secret"
    r")\b\s*[:=]\s*\S+"
)
_CONSUMER_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_CONSUMER_EVIDENCE_ID_RE = re.compile(r"^EV-[A-Za-z0-9_-]{1,128}$")
_CONSUMER_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_CONSUMER_ABSOLUTE_PATH_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")
_CONSUMER_FORBIDDEN_KEY_RE = re.compile(
    r"(?i)(?:^|_)(?:raw(?:_|$)|stdout|stderr|payload|content|body)(?:_|$)"
)


class InvestigationReviewConsumerError(ValueError):
    """Raised when an internal Review artifact cannot form a safe projection."""


class InvestigationReviewConsumerNotFound(FileNotFoundError):
    """Raised when the current Case has no usable saved Review artifact."""

    code = "review_consumer_not_found"


class InvestigationReviewConsumerConflict(RuntimeError):
    """Raised when Review Audit, artifact, or Evidence authority conflicts."""

    code = "review_consumer_conflict"


def read_investigation_review_for_consumption(
    runtime: RuntimePaths,
    case_id: str,
) -> dict[str, Any]:
    """Read and revalidate the current Case's latest Review consumer projection.

    The saved ``report.review.saved`` Audit is the only discovery authority.  The
    JSON artifact is then checked as an untrusted input: current-Case containment,
    byte size, SHA256, strict JSON, Case/Review/schema identity, current Evidence,
    projection semantics, and on-disk artifact hashes are all revalidated before
    the bounded projection is returned.  This function never writes Case state.
    """

    # Keep invalid syntax (400) separate from a valid Case path alias/conflict
    # (409).  The latter is an authority problem, not a user-input syntax error.
    validate_case_id(case_id)
    try:
        safe_case_dir(runtime, case_id)
    except ValueError as exc:
        raise InvestigationReviewConsumerConflict from exc
    try:
        audit_events = list_audit_events(runtime, case_id)
    except (CaseReadNotFound, FileNotFoundError, OSError) as exc:
        raise InvestigationReviewConsumerNotFound from exc

    saved_events = [
        event
        for event in audit_events
        if isinstance(event, dict) and event.get("action_type") == "report.review.saved"
    ]
    if not saved_events:
        raise InvestigationReviewConsumerNotFound

    normalized_events: list[dict[str, str]] = []
    seen_review_ids: set[str] = set()
    seen_artifacts: set[str] = set()
    for event in saved_events:
        normalized = _normalize_review_saved_audit(event, expected_case_id=case_id)
        review_id = normalized["review_id"]
        artifact_identity = normalized["json_rel_path"]
        # A Case may have multiple historical Reviews, but the same Review ID or
        # JSON artifact path appearing more than once means the discovery authority
        # is ambiguous and must not be silently selected.
        if review_id in seen_review_ids or artifact_identity in seen_artifacts:
            raise InvestigationReviewConsumerConflict
        seen_review_ids.add(review_id)
        seen_artifacts.add(artifact_identity)
        normalized_events.append(normalized)

    latest = normalized_events[-1]
    artifact_path = _resolve_review_consumer_artifact_path(
        runtime,
        case_id,
        latest["json_rel_path"],
    )
    io_artifact = io_path(artifact_path)
    try:
        if not io_artifact.is_file():
            raise InvestigationReviewConsumerConflict
        # Read at most max+1 bytes from one handle.  The digest and strict JSON
        # parser must consume this exact same byte buffer; separate stat/hash and
        # read_bytes calls would allow a concurrent replacement to pass the Audit
        # hash check while parsing different bytes, and could read an unbounded
        # growing file into memory.
        digest, review = _read_review_json_with_digest(io_artifact)
        if digest.lower() != latest["json_sha256"]:
            raise InvestigationReviewConsumerConflict
    except InvestigationReviewConsumerConflict:
        raise
    except (OSError, UnicodeError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise InvestigationReviewConsumerConflict from exc

    if (
        review.get("schema_version") != SCHEMA_VERSION
        or review.get("case_id") != case_id
        or review.get("review_id") != latest["review_id"]
    ):
        raise InvestigationReviewConsumerConflict

    try:
        current_evidence_ids = {
            item["evidence_id"]
            for item in list_evidence(runtime, case_id)
            if isinstance(item, dict) and item.get("evidence_id")
        }
        projection = project_investigation_review_for_consumption(
            review,
            expected_case_id=case_id,
            current_evidence_ids=current_evidence_ids,
            secret_values=_review_consumer_secret_values(),
        )
        verify_investigation_review_consumer_artifacts(
            runtime,
            projection,
            expected_case_id=case_id,
        )
    except (CaseReadNotFound, FileNotFoundError, OSError, InvestigationReviewConsumerError) as exc:
        raise InvestigationReviewConsumerConflict from exc
    return projection


def _normalize_review_saved_audit(
    event: Any,
    *,
    expected_case_id: str,
) -> dict[str, str]:
    if not isinstance(event, dict) or event.get("case_id") != expected_case_id:
        raise InvestigationReviewConsumerConflict
    details = event.get("details")
    if not isinstance(details, dict):
        raise InvestigationReviewConsumerConflict
    if details.get("case_id") != expected_case_id:
        raise InvestigationReviewConsumerConflict
    review_id = details.get("review_id")
    json_rel_path = details.get("json_rel_path")
    json_sha256 = details.get("json_sha256")
    try:
        review_id = _consumer_required_text(review_id, "review_id")
        json_rel_path = _consumer_required_text(json_rel_path, "json_rel_path")
    except InvestigationReviewConsumerError as exc:
        raise InvestigationReviewConsumerConflict from exc
    if _CONSUMER_SHA256_RE.fullmatch(str(json_sha256 or "")) is None:
        raise InvestigationReviewConsumerConflict
    return {
        "review_id": review_id,
        "json_rel_path": json_rel_path,
        "json_sha256": str(json_sha256).lower(),
    }


def _resolve_review_consumer_artifact_path(
    runtime: RuntimePaths,
    case_id: str,
    rel_path: str,
) -> Path:
    expected_prefix = f"cases/{case_id}/"
    try:
        parsed = PurePosixPath(rel_path)
        local = parsed.relative_to(PurePosixPath(expected_prefix.rstrip("/")))
    except (TypeError, ValueError) as exc:
        raise InvestigationReviewConsumerConflict from exc
    if (
        parsed.as_posix() != rel_path
        or any(part in {"", ".", ".."} for part in parsed.parts)
        or not rel_path.startswith(expected_prefix)
        or not str(local).replace("\\", "/").startswith("reports/reviews/")
        or not rel_path.lower().endswith(".json")
        or "%2e" in rel_path.lower()
        or "%2f" in rel_path.lower()
        or "%5c" in rel_path.lower()
    ):
        raise InvestigationReviewConsumerConflict
    try:
        resolved_from_runtime = runtime.abs_from_rel(rel_path)
        canonical_rel = runtime.rel_to_home(resolved_from_runtime).as_posix()
        managed_path = safe_case_managed_path(runtime, case_id, Path(*local.parts))
    except (OSError, RuntimeError, ValueError) as exc:
        raise InvestigationReviewConsumerConflict from exc
    try:
        managed_resolved = managed_path.resolve()
    except (OSError, RuntimeError) as exc:
        raise InvestigationReviewConsumerConflict from exc
    if canonical_rel != rel_path or managed_resolved != resolved_from_runtime:
        raise InvestigationReviewConsumerConflict
    return managed_path


def _read_review_json_with_digest(io_artifact: Any) -> tuple[str, dict[str, Any]]:
    try:
        with io_artifact.open("rb") as handle:
            payload = handle.read(REVIEW_CONSUMER_MAX_JSON_BYTES + 1)
    except OSError as exc:
        raise InvestigationReviewConsumerConflict from exc
    if len(payload) > REVIEW_CONSUMER_MAX_JSON_BYTES:
        raise InvestigationReviewConsumerConflict
    digest = hashlib.sha256(payload).hexdigest()
    return digest, _parse_strict_review_json(payload)


def _parse_strict_review_json(payload: bytes) -> dict[str, Any]:
    try:
        text = payload.decode("utf-8")
        parsed = json.loads(
            text,
            object_pairs_hook=_strict_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise InvestigationReviewConsumerConflict from exc
    if not isinstance(parsed, dict):
        raise InvestigationReviewConsumerConflict
    return parsed


def _strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"invalid JSON constant: {value}")


def _review_consumer_secret_values() -> tuple[str, ...]:
    return tuple(
        value
        for value in (
            os.environ.get("MiniMax_API_KEY", ""),
            os.environ.get("DASHSCOPE_API_KEY", ""),
        )
        if value
    )


def save_investigation_review_artifact(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")

    generated_at = datetime.now(timezone.utc).isoformat()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    review_id = f"REVIEW-{timestamp}-{uuid4().hex[:8]}"
    review, warnings = build_investigation_review(runtime, case_id, review_id, generated_at)
    review["warnings"] = warnings

    output_dir = case_dir / "reports" / "reviews"
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"investigation-review-{timestamp}-{uuid4().hex[:8]}.json"
    md_path = output_dir / f"investigation-review-{timestamp}-{uuid4().hex[:8]}.md"

    review = _sanitize_response(review)
    markdown = _sanitize_response(_render_review_markdown(review))
    json_path.write_text(
        json.dumps(review, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    md_path.write_text(markdown, encoding="utf-8")

    json_sha256 = _sha256_file(json_path)
    md_sha256 = _sha256_file(md_path)
    json_abs = str(json_path.resolve())
    json_rel = runtime.rel_to_home(json_path).as_posix()
    md_abs = str(md_path.resolve())
    md_rel = runtime.rel_to_home(md_path).as_posix()

    audit_id = append_audit_event(
        case_dir,
        "report.review.saved",
        {
            "case_id": case_id,
            "review_id": review_id,
            "json_abs_path": json_abs,
            "json_rel_path": json_rel,
            "json_sha256": json_sha256,
            "md_abs_path": md_abs,
            "md_rel_path": md_rel,
            "md_sha256": md_sha256,
            "trace_path_count": review["summary"]["trace_path_count"],
            "timeline_highlight_count": review["summary"]["timeline_highlight_count"],
            "confirmed_fact_count": review["summary"]["confirmed_fact_count"],
            "hypothesis_count": review["summary"]["hypothesis_count"],
        },
    )

    return _sanitize_response(
        {
            "schema_version": SCHEMA_VERSION,
            "case_id": case_id,
            "review_id": review_id,
            "generated_at": generated_at,
            "review": review,
            "json_abs_path": json_abs,
            "json_rel_path": json_rel,
            "json_sha256": json_sha256,
            "md_abs_path": md_abs,
            "md_rel_path": md_rel,
            "md_sha256": md_sha256,
            "summary": review["summary"],
            "warnings": warnings,
            "side_effects": SIDE_EFFECTS,
            "audit": {
                "action_type": "report.review.saved",
                "audit_id": audit_id,
            },
        }
    )


def build_investigation_review(
    runtime: RuntimePaths,
    case_id: str,
    review_id: str,
    generated_at: str,
) -> tuple[dict[str, Any], list[str]]:
    case_dir = safe_case_dir(runtime, case_id)
    case_status = build_case_status(runtime, case_id)
    graph = read_graph(runtime, case_id)
    evidence = list_evidence(runtime, case_id)
    commands = list_commands(runtime, case_id)
    tasks = list_tasks(runtime, case_id)
    audit_events = list_audit_events(runtime, case_id)
    timeline = build_case_timeline(runtime, case_id)
    warnings: list[str] = []

    timeline_highlights = _build_timeline_highlights(timeline["events"])
    semantic_claims = report_confirmed_inputs(
        verified_claim_projections_for_case(
            runtime,
            SQLiteRuntimeProjectionStore(runtime),
            case_id=case_id,
        ),
        expected_case_id=case_id,
        expected_runtime=runtime,
    )
    claim_authority = confirmed_claim_authority_summary(semantic_claims)
    graph = filter_graph_to_verified_claim_authority(
        graph,
        semantic_claims,
        expected_case_id=case_id,
        runtime=runtime,
    )
    trace_paths = _build_trace_paths(graph)
    confirmed_facts = _build_confirmed_facts(graph, evidence, commands, timeline_highlights)
    findings = _build_semantic_findings(semantic_claims)
    hypotheses = _build_hypotheses(graph, tasks, audit_events)
    artifact_refs = _collect_artifact_refs(
        runtime,
        case_dir,
        warnings,
        current_evidence_ids={str(item["evidence_id"]) for item in evidence},
    )
    evidence_refs = _build_evidence_refs(evidence)

    summary = {
        "trace_path_count": len(trace_paths),
        "timeline_highlight_count": len(timeline_highlights),
        "total_timeline_event_count": len(timeline["events"]),
        "confirmed_fact_count": len(confirmed_facts),
        "finding_count": len(findings),
        "hypothesis_count": len(hypotheses),
        "blocker_count": len(case_status.get("blockers", [])),
        "artifact_ref_count": len(artifact_refs),
        "evidence_ref_count": len(evidence_refs),
    }

    return (
        {
            "schema_version": SCHEMA_VERSION,
            "case_id": case_id,
            "review_id": review_id,
            "generated_at": generated_at,
            "case": case_status.get("case", {}),
            "summary_counts": case_status.get("summary_counts", {}),
            "summary": summary,
            "trace_paths": trace_paths,
            "timeline_highlights": timeline_highlights,
            "confirmed_facts": confirmed_facts,
            "findings": findings,
            "hypotheses": hypotheses,
            "blockers": case_status.get("blockers", []),
            "artifact_refs": artifact_refs,
            "evidence_refs": evidence_refs,
            "boundary": {
                "deterministic": True,
                "no_llm_call": True,
                "no_command_execution": True,
                "no_image_rendering": True,
                "confirmed_facts_require_evidence_id": True,
                "hypotheses_are_not_confirmed": True,
            },
            "side_effects": SIDE_EFFECTS,
            "claim_authority": claim_authority,
            "warnings": warnings,
        },
        warnings,
    )


def _build_semantic_findings(claims) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for claim in claims:
        if claim.finding is None:
            continue
        finding = claim.finding
        findings.append(
            {
                "claim_id": claim.claim_id,
                "text": claim.text,
                "finding_category": finding.finding_category.value,
                "disposition": finding.disposition.value,
                "coverage": finding.coverage.model_dump(mode="json"),
                "evidence_ids": list(claim.evidence_ids),
                "source_tool_call_ids": list(claim.source_tool_call_ids),
                "audit_id": claim.audit_id,
                "evidence_level": "confirmed",
                "confirmed_finding": True,
                "confirmed_incident_attribution": (
                    finding.finding_category.value == "incident_attribution"
                    and finding.disposition.value == "attributed"
                ),
            }
        )
    return sorted(findings, key=lambda item: item["claim_id"])


def _build_trace_paths(graph: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    nodes_by_id = {node["node_id"]: node for node in graph["nodes"]}
    paths: list[dict[str, Any]] = []
    sorted_edges = sorted(
        graph["edges"],
        key=lambda edge: (
            0 if edge.get("evidence_id") else 1,
            str(edge.get("edge_id") or ""),
        ),
    )
    for index, edge in enumerate(sorted_edges, start=1):
        source = nodes_by_id.get(edge.get("source_node_id"), {})
        target = nodes_by_id.get(edge.get("target_node_id"), {})
        evidence_ids = _ordered_unique(
            [
                str(edge.get("evidence_id") or ""),
                *_node_evidence_ids(source),
                *_node_evidence_ids(target),
            ]
        )
        confirmed = bool(edge.get("evidence_id")) and not (
            _is_hypothesis_node(source) or _is_hypothesis_node(target)
        )
        paths.append(
            {
                "trace_id": f"TRACE-{index:03d}",
                "edge_id": str(edge.get("edge_id") or ""),
                "edge_type": str(edge.get("edge_type") or ""),
                "source_node_id": str(edge.get("source_node_id") or ""),
                "source_label": str(source.get("label") or edge.get("source_node_id") or ""),
                "target_node_id": str(edge.get("target_node_id") or ""),
                "target_label": str(target.get("label") or edge.get("target_node_id") or ""),
                "evidence_ids": evidence_ids,
                "confidence": str(edge.get("confidence") or ("high" if confirmed else "advisory")),
                "confirmed_fact": confirmed,
                "advisory": not confirmed,
            }
        )
    return paths


def _build_timeline_highlights(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(events) <= 16:
        selected = events
    else:
        selected = [*events[:8], *events[-8:]]
    highlights: list[dict[str, Any]] = []
    for event in selected:
        highlights.append(
            {
                "ts": event.get("ts"),
                "kind": event.get("kind"),
                "ref_id": event.get("ref_id"),
                "title": event.get("title"),
                "summary": event.get("summary"),
                "evidence_ids": _ordered_unique(event.get("evidence_ids", [])),
                "time_source": event.get("time_source"),
                "rel_path": event.get("rel_path"),
                "audit_action": event.get("audit_action"),
                "advisory": True,
                "confirmed_fact": False,
            }
        )
    return highlights


def _build_confirmed_facts(
    graph: dict[str, list[dict[str, Any]]],
    evidence: list[dict[str, Any]],
    commands: list[dict[str, Any]],
    timeline_highlights: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    for item in evidence:
        evidence_id = str(item.get("evidence_id") or "")
        if evidence_id:
            facts.append(
                _fact(
                    kind="evidence_record",
                    title=(
                        f"Evidence {evidence_id} exists as "
                        f"{item.get('source_type') or 'unknown source type'}."
                    ),
                    evidence_ids=[evidence_id],
                    source_ref=evidence_id,
                )
            )

    for edge in graph["edges"]:
        evidence_id = str(edge.get("evidence_id") or "")
        if evidence_id:
            facts.append(
                _fact(
                    kind="graph_edge",
                    title=(
                        f"Graph edge {edge.get('edge_id')} connects "
                        f"{edge.get('source_node_id')} to {edge.get('target_node_id')}."
                    ),
                    evidence_ids=[evidence_id],
                    source_ref=str(edge.get("edge_id") or ""),
                )
            )

    for command in commands:
        evidence_id = str(command.get("evidence_id") or "")
        if evidence_id:
            facts.append(
                _fact(
                    kind="command_evidence",
                    title=f"Command {command.get('command_id')} produced Evidence {evidence_id}.",
                    evidence_ids=[evidence_id],
                    source_ref=str(command.get("command_id") or ""),
                )
            )

    for event in timeline_highlights:
        evidence_ids = _ordered_unique(event.get("evidence_ids", []))
        if evidence_ids:
            facts.append(
                _fact(
                    kind="timeline_observation",
                    title=str(event.get("title") or "Timeline observation has Evidence IDs."),
                    evidence_ids=evidence_ids,
                    source_ref=str(event.get("ref_id") or ""),
                )
            )

    return _dedupe_items(facts, "fact_id")


def _build_hypotheses(
    graph: dict[str, list[dict[str, Any]]],
    tasks: list[dict[str, Any]],
    audit_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    hypotheses: list[dict[str, Any]] = []
    nodes_by_id = {node["node_id"]: node for node in graph["nodes"]}

    for node in graph["nodes"]:
        if _is_hypothesis_node(node):
            hypotheses.append(
                _hypothesis(
                    kind="hypothesis_node",
                    title=f"Graph node {node.get('node_id')} remains advisory / not confirmed.",
                    evidence_ids=_node_evidence_ids(node),
                    source_ref=str(node.get("node_id") or ""),
                )
            )

    for edge in graph["edges"]:
        source = nodes_by_id.get(edge.get("source_node_id"), {})
        target = nodes_by_id.get(edge.get("target_node_id"), {})
        if not edge.get("evidence_id") or _is_hypothesis_node(source) or _is_hypothesis_node(target):
            hypotheses.append(
                _hypothesis(
                    kind="graph_edge_not_confirmed",
                    title=f"Graph edge {edge.get('edge_id')} is not promoted to confirmed fact.",
                    evidence_ids=_ordered_unique(
                        [*_node_evidence_ids(source), *_node_evidence_ids(target)]
                    ),
                    source_ref=str(edge.get("edge_id") or ""),
                )
            )

    for task in tasks:
        status = str(task.get("status") or "")
        if status in {"ready", "in_progress", "waiting_customer", "waiting_authorization", "blocked"}:
            reason = str(task.get("blocker_reason") or "")
            suffix = f" Blocker: {reason}" if reason else ""
            evidence_id = str(task.get("related_evidence_id") or "")
            hypotheses.append(
                _hypothesis(
                    kind="task_requires_review",
                    title=f"Task {task.get('task_id')} remains {status}.{suffix}",
                    evidence_ids=[evidence_id] if evidence_id.startswith("EV-") else [],
                    source_ref=str(task.get("task_id") or ""),
                )
            )

    for event in audit_events:
        details = event.get("details") if isinstance(event.get("details"), dict) else {}
        for text in _strings_from_keys(details, {"hypothesis", "hypotheses", "blockers"}):
            hypotheses.append(
                _hypothesis(
                    kind="audit_advisory",
                    title=str(text),
                    evidence_ids=_audit_evidence_ids(event),
                    source_ref=str(event.get("audit_id") or ""),
                )
            )

    if not hypotheses:
        hypotheses.append(
            _hypothesis(
                kind="no_open_hypothesis",
                title="No open hypothesis was identified by deterministic review.",
                evidence_ids=[],
                source_ref="case_status",
            )
        )
    return _dedupe_items(hypotheses, "hypothesis_id")


def _fact(kind: str, title: str, evidence_ids: Iterable[str], source_ref: str) -> dict[str, Any]:
    evidence_refs = _ordered_unique(evidence_ids)
    return {
        "fact_id": "",
        "kind": kind,
        "title": title,
        "evidence_ids": evidence_refs,
        "source_ref": source_ref,
        "confirmed_fact": True,
        "advisory": False,
    }


def _hypothesis(
    kind: str,
    title: str,
    evidence_ids: Iterable[str],
    source_ref: str,
) -> dict[str, Any]:
    return {
        "hypothesis_id": "",
        "kind": kind,
        "title": title,
        "evidence_ids": _ordered_unique(evidence_ids),
        "source_ref": source_ref,
        "confirmed_fact": False,
        "advisory": True,
    }


def _collect_artifact_refs(
    runtime: RuntimePaths,
    case_dir: Path,
    warnings: list[str],
    *,
    current_evidence_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    seen: set[Path] = set()
    for pattern in ARTIFACT_REF_PATTERNS:
        for path in sorted(case_dir.glob(pattern)):
            if not path.is_file():
                continue
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            rel_path = runtime.rel_to_home(resolved).as_posix()
            case_local_rel = resolved.relative_to(case_dir).as_posix()
            if _is_credential_like_path(rel_path):
                warnings.append("Credential-looking artifact path skipped.")
                continue
            if _file_has_credential_assignment(resolved):
                warnings.append("Credential-looking artifact content skipped.")
                continue
            extracted_evidence_ids = _extract_evidence_ids_from_file(resolved)
            if current_evidence_ids is not None:
                extracted_evidence_ids = [
                    evidence_id
                    for evidence_id in extracted_evidence_ids
                    if evidence_id in current_evidence_ids
                ]
            refs.append(
                {
                    "category": _artifact_category(case_local_rel),
                    "rel_path": rel_path,
                    "abs_path": str(resolved),
                    "sha256": _sha256_file(resolved),
                    "size": resolved.stat().st_size,
                    "evidence_ids": extracted_evidence_ids,
                    "advisory": True,
                    "confirmed_fact": False,
                }
            )
    return refs


def project_investigation_review_for_consumption(
    review: dict[str, Any],
    *,
    expected_case_id: str,
    current_evidence_ids: Iterable[str] | None = None,
    secret_values: Iterable[str] = (),
) -> dict[str, Any]:
    """Build a bounded, portable projection for AI/verification consumers.

    ``investigation_review.v1`` remains an internal/local artifact contract.  It
    intentionally contains absolute diagnostic paths in ``artifact_refs`` and
    the save wrapper continues to return them.  Consumers must use this pure
    allowlist projection instead: no absolute paths, raw content, stdout/stderr,
    or arbitrary nested payloads cross the downstream authority boundary.
    """

    if not isinstance(review, dict):
        raise InvestigationReviewConsumerError("Review payload must be an object.")
    if review.get("schema_version") != SCHEMA_VERSION:
        raise InvestigationReviewConsumerError("Unsupported Review schema version.")
    if review.get("case_id") != expected_case_id:
        raise InvestigationReviewConsumerError("Review payload belongs to another Case.")
    if not isinstance(expected_case_id, str) or not expected_case_id:
        raise InvestigationReviewConsumerError("Expected Case ID is invalid.")

    # The producer contract contains diagnostic fields such as case.case_dir_abs.
    # They are intentionally ignored rather than copied.  A forbidden key at the
    # top level is still rejected so an accidental raw field cannot be silently
    # promoted into a future consumer contract.
    for key in review:
        if _CONSUMER_FORBIDDEN_KEY_RE.search(str(key)) or str(key).lower() in {
            "abs_path",
            "raw_path",
        }:
            raise InvestigationReviewConsumerError(
                f"Review payload contains a forbidden top-level field: {key}."
            )

    secret_tuple = tuple(value for value in secret_values if value)
    _reject_review_consumer_fields(
        review.get("review_id"), secret_values=secret_tuple, path=("review_id",)
    )
    _reject_review_consumer_fields(
        review.get("summary"), secret_values=secret_tuple, path=("summary",)
    )
    _reject_review_consumer_fields(
        review.get("claim_authority"),
        secret_values=secret_tuple,
        path=("claim_authority",),
    )

    current_ids = (
        None
        if current_evidence_ids is None
        else _consumer_evidence_id_set(current_evidence_ids)
    )
    raw_artifacts = review.get("artifact_refs")
    if not isinstance(raw_artifacts, list) or len(raw_artifacts) > 30:
        raise InvestigationReviewConsumerError("Review artifact_refs are invalid.")
    artifacts = [
        _normalize_consumer_artifact(
            raw,
            expected_case_id=expected_case_id,
            current_evidence_ids=current_ids,
            secret_values=secret_tuple,
            index=index,
            allow_internal_abs_path=True,
        )
        for index, raw in enumerate(raw_artifacts)
    ]

    claim_authority = _consumer_claim_authority(review.get("claim_authority"))
    if current_ids is not None and not set(claim_authority["evidence_ids"]).issubset(
        current_ids
    ):
        raise InvestigationReviewConsumerError(
            "Review claim authority references Evidence outside the current Case."
        )
    summary = _consumer_summary(review.get("summary"))
    return {
        "schema_version": CONSUMER_PROJECTION_SCHEMA_VERSION,
        "review_schema_version": SCHEMA_VERSION,
        "case_id": expected_case_id,
        "review_id": _consumer_required_text(review.get("review_id"), "review_id"),
        "summary": summary,
        "artifact_refs": artifacts,
        "claim_authority": claim_authority,
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": {
            "writes_files": False,
            "writes_audit": False,
            "writes_case_db": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }


def verify_investigation_review_consumer_artifacts(
    runtime: RuntimePaths,
    projection: dict[str, Any],
    *,
    expected_case_id: str,
) -> dict[str, Any]:
    """Revalidate each projected Review artifact without writing Case state."""

    if not isinstance(projection, dict):
        raise InvestigationReviewConsumerError("Consumer projection must be an object.")
    if projection.get("schema_version") != CONSUMER_PROJECTION_SCHEMA_VERSION:
        raise InvestigationReviewConsumerError("Unsupported consumer projection schema.")
    if projection.get("review_schema_version") != SCHEMA_VERSION:
        raise InvestigationReviewConsumerError("Consumer Review schema version is invalid.")
    if projection.get("case_id") != expected_case_id:
        raise InvestigationReviewConsumerError("Consumer projection belongs to another Case.")
    if projection.get("advisory") is not True or projection.get("confirmed_fact") is not False:
        raise InvestigationReviewConsumerError("Consumer projection authority is invalid.")
    if projection.get("side_effects") != _CONSUMER_SIDE_EFFECTS:
        raise InvestigationReviewConsumerError("Consumer projection side effects are invalid.")
    if set(projection) != {
        "schema_version",
        "review_schema_version",
        "case_id",
        "review_id",
        "summary",
        "artifact_refs",
        "claim_authority",
        "advisory",
        "confirmed_fact",
        "side_effects",
    }:
        raise InvestigationReviewConsumerError("Consumer projection contains unsupported fields.")
    _consumer_required_text(projection.get("review_id"), "review_id")
    _consumer_summary(projection.get("summary"))
    artifacts = projection.get("artifact_refs")
    if not isinstance(artifacts, list) or len(artifacts) > 30:
        raise InvestigationReviewConsumerError("Consumer projection artifacts are invalid.")
    current_evidence_ids = _consumer_evidence_id_set(
        str(item.get("evidence_id") or "")
        for item in list_evidence(runtime, expected_case_id)
    )
    for index, item in enumerate(artifacts):
        if (
            not isinstance(item, dict)
            or item.get("advisory") is not True
            or item.get("confirmed_fact") is not False
        ):
            raise InvestigationReviewConsumerError(
                f"Consumer artifact {index} is not advisory-only."
            )
        normalized = _normalize_consumer_artifact(
            item,
            expected_case_id=expected_case_id,
            current_evidence_ids=current_evidence_ids,
            secret_values=(),
            index=index,
            allow_internal_abs_path=False,
        )
        rel_path = normalized["rel_path"]
        try:
            path = runtime.abs_from_rel(rel_path)
        except (OSError, ValueError) as exc:
            raise InvestigationReviewConsumerError(
                f"Consumer artifact {index} path is outside TRACEUSB_HOME."
            ) from exc
        expected_prefix = f"cases/{expected_case_id}/"
        if not rel_path.startswith(expected_prefix) or runtime.rel_to_home(path).as_posix() != rel_path:
            raise InvestigationReviewConsumerError(
                f"Consumer artifact {index} is not current-Case canonical."
            )
        io_file = io_path(path)
        if not io_file.is_file():
            raise InvestigationReviewConsumerError(
                f"Consumer artifact {index} is missing."
            )
        actual_size = io_file.stat().st_size
        actual_sha = _sha256_io_file(path)
        if actual_size != normalized["size"] or actual_sha != normalized["sha256"]:
            raise InvestigationReviewConsumerError(
                f"Consumer artifact {index} integrity metadata mismatch."
            )
    claim_authority = _consumer_claim_authority(projection.get("claim_authority"))
    if not set(claim_authority["evidence_ids"]).issubset(current_evidence_ids):
        raise InvestigationReviewConsumerError(
            "Consumer claim authority references Evidence outside the current Case."
        )
    return {
        "schema_version": CONSUMER_PROJECTION_SCHEMA_VERSION,
        "case_id": expected_case_id,
        "verified_artifact_count": len(artifacts),
        "status": "pass",
        "side_effects": dict(projection["side_effects"]),
    }


def _reject_review_consumer_fields(
    value: Any,
    *,
    secret_values: tuple[str, ...],
    path: tuple[str, ...] = (),
) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            child_path = (*path, key_text)
            if _CONSUMER_FORBIDDEN_KEY_RE.search(key_text):
                raise InvestigationReviewConsumerError(
                    f"Review payload contains forbidden raw field: {'.'.join(child_path)}"
                )
            _reject_review_consumer_fields(child, secret_values=secret_values, path=child_path)
        return
    if isinstance(value, list):
        for index, child in enumerate(value):
            _reject_review_consumer_fields(
                child,
                secret_values=secret_values,
                path=(*path, str(index)),
            )
        return
    if isinstance(value, str):
        if any(secret and secret in value for secret in secret_values):
            raise InvestigationReviewConsumerError("Review payload contains a protected secret.")
        if "MiniMax_API_KEY" in value or _CREDENTIAL_CONTENT_RE.search(value):
            raise InvestigationReviewConsumerError("Review payload contains credential content.")
        if _CONSUMER_ABSOLUTE_PATH_RE.match(value):
            raise InvestigationReviewConsumerError("Review payload contains a raw absolute path.")
        if any(part == ".." for part in value.replace("\\", "/").split("/")):
            raise InvestigationReviewConsumerError("Review payload contains path traversal.")


def _consumer_required_text(value: Any, field_name: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 256
        or _has_consumer_control_chars(value)
        or _CONSUMER_ABSOLUTE_PATH_RE.match(value)
        or any(part == ".." for part in value.replace("\\", "/").split("/"))
    ):
        raise InvestigationReviewConsumerError(f"Review {field_name} is invalid.")
    return value


def _consumer_summary(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        raise InvestigationReviewConsumerError("Review summary is invalid.")
    keys = (
        "trace_path_count",
        "timeline_highlight_count",
        "total_timeline_event_count",
        "confirmed_fact_count",
        "finding_count",
        "hypothesis_count",
        "blocker_count",
        "artifact_ref_count",
        "evidence_ref_count",
    )
    if set(value) != set(keys):
        raise InvestigationReviewConsumerError("Review summary keys are invalid.")
    result: dict[str, int] = {}
    for key in keys:
        number = value.get(key, 0)
        if type(number) is not int or number < 0 or number > 100000:
            raise InvestigationReviewConsumerError("Review summary count is invalid.")
        result[key] = number
    return result


def _consumer_claim_authority(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvestigationReviewConsumerError("Review claim authority is invalid.")
    if set(value) != {
        "schema_version",
        "source",
        "verified_claim_ids",
        "verified_claim_count",
        "evidence_ids",
        "claim_audit_ids",
        "source_tool_call_ids",
    }:
        raise InvestigationReviewConsumerError("Review claim authority fields are invalid.")
    if value.get("schema_version") != CLAIM_AUTHORITY_SCHEMA_VERSION:
        raise InvestigationReviewConsumerError("Review claim authority schema is invalid.")
    if value.get("source") != "verified_claim_projection":
        raise InvestigationReviewConsumerError("Review claim authority source is invalid.")
    claim_ids = value.get("verified_claim_ids", [])
    evidence_ids = value.get("evidence_ids", [])
    source_ids = value.get("source_tool_call_ids", [])
    audit_ids = value.get("claim_audit_ids", [])
    for name, items in (
        ("verified_claim_ids", claim_ids),
        ("evidence_ids", evidence_ids),
        ("source_tool_call_ids", source_ids),
        ("claim_audit_ids", audit_ids),
    ):
        item_pattern = (
            _CONSUMER_EVIDENCE_ID_RE
            if name == "evidence_ids"
            else _CONSUMER_IDENTIFIER_RE
        )
        if (
            not isinstance(items, list)
            or len(items) > 32
            or any(
                not isinstance(item, str)
                or item_pattern.fullmatch(item) is None
                for item in items
            )
            or len(items) != len(set(items))
        ):
            raise InvestigationReviewConsumerError(
                f"Review claim authority field is invalid: {name}."
            )
    verified_count = value.get("verified_claim_count", len(claim_ids))
    if type(verified_count) is not int or verified_count < 0 or verified_count != len(claim_ids):
        raise InvestigationReviewConsumerError("Review claim authority count is invalid.")
    return {
        "schema_version": CLAIM_AUTHORITY_SCHEMA_VERSION,
        "source": "verified_claim_projection",
        "verified_claim_ids": list(claim_ids),
        "verified_claim_count": verified_count,
        "evidence_ids": list(evidence_ids),
        "source_tool_call_ids": list(source_ids),
        "claim_audit_ids": list(audit_ids),
    }


_CONSUMER_SIDE_EFFECTS = {
    "writes_files": False,
    "writes_audit": False,
    "writes_case_db": False,
    "calls_llm": False,
    "executes_commands": False,
}


def _consumer_evidence_id_set(values: Iterable[str]) -> set[str]:
    result = set()
    for value in values:
        if not isinstance(value, str) or _CONSUMER_EVIDENCE_ID_RE.fullmatch(value) is None:
            raise InvestigationReviewConsumerError("Review Evidence ID is invalid.")
        result.add(value)
    return result


def _normalize_consumer_artifact(
    raw: Any,
    *,
    expected_case_id: str,
    current_evidence_ids: set[str] | None,
    secret_values: tuple[str, ...],
    index: int,
    allow_internal_abs_path: bool,
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise InvestigationReviewConsumerError(
            f"Review artifact ref {index} must be an object."
        )
    allowed_keys = {
        "category",
        "rel_path",
        "abs_path",
        "sha256",
        "size",
        "evidence_ids",
        "advisory",
        "confirmed_fact",
    }
    if set(raw) - allowed_keys:
        raise InvestigationReviewConsumerError(
            f"Review artifact ref {index} contains unsupported fields."
        )
    category = raw.get("category")
    rel_path = raw.get("rel_path")
    digest = raw.get("sha256")
    size = raw.get("size")
    evidence_ids = raw.get("evidence_ids", [])
    if (
        not isinstance(category, str)
        or not category
        or len(category) > 128
        or _has_consumer_control_chars(category)
        or not isinstance(rel_path, str)
        or not rel_path
        or not isinstance(digest, str)
        or _CONSUMER_SHA256_RE.fullmatch(digest) is None
        or type(size) is not int
        or size < 0
        or size > 256 * 1024 * 1024
        or not isinstance(evidence_ids, list)
        or len(evidence_ids) > CONSUMER_MAX_EVIDENCE_IDS_PER_ARTIFACT
        or any(not isinstance(item, str) for item in evidence_ids)
        or len(evidence_ids) != len(set(evidence_ids))
        or type(raw.get("advisory")) is not bool
        or type(raw.get("confirmed_fact")) is not bool
    ):
        raise InvestigationReviewConsumerError(
            f"Review artifact ref {index} has invalid bounded fields."
        )
    if raw.get("advisory") is not True or raw.get("confirmed_fact") is not False:
        raise InvestigationReviewConsumerError(
            f"Review artifact ref {index} is not advisory-only."
        )
    evidence_set = _consumer_evidence_id_set(evidence_ids)
    # Internal producer artifacts may retain an absolute diagnostic path, but
    # their Evidence references are still authority-bound whenever the caller
    # supplied the current Case Evidence set.  Never silently drop stale or
    # cross-Case IDs from a consumer projection.
    if current_evidence_ids is not None:
        if not evidence_set.issubset(current_evidence_ids):
            raise InvestigationReviewConsumerError(
                f"Consumer artifact {index} references Evidence outside the current Case."
            )
    if _has_consumer_control_chars(rel_path) or rel_path != PurePosixPath(rel_path).as_posix():
        raise InvestigationReviewConsumerError(
            f"Review artifact ref {index} has a non-canonical relative path."
        )
    expected_prefix = f"cases/{expected_case_id}/"
    parts = rel_path.split("/")
    if (
        not rel_path.startswith(expected_prefix)
        or any(part in {"", ".", ".."} for part in parts)
        or "%2e" in rel_path.lower()
        or "%2f" in rel_path.lower()
        or "%5c" in rel_path.lower()
    ):
        raise InvestigationReviewConsumerError(
            f"Review artifact ref {index} has an unsafe relative path."
        )
    abs_path = raw.get("abs_path")
    if allow_internal_abs_path:
        if abs_path is not None and (
            not isinstance(abs_path, str)
            or not _CONSUMER_ABSOLUTE_PATH_RE.match(abs_path)
        ):
            raise InvestigationReviewConsumerError(
                f"Review artifact ref {index} has invalid internal abs_path metadata."
            )
    elif "abs_path" in raw:
        raise InvestigationReviewConsumerError(
            f"Consumer artifact {index} contains an absolute path."
        )
    _reject_review_consumer_fields(
        {"category": category, "rel_path": rel_path, "sha256": digest},
        secret_values=secret_values,
        path=("artifact_refs", str(index)),
    )
    if raw.get("confirmed_fact") is True and not evidence_ids:
        raise InvestigationReviewConsumerError(
            f"Review artifact ref {index} confirms a fact without Evidence IDs."
        )
    projected_evidence_ids = [
        evidence_id
        for evidence_id in evidence_ids
        if current_evidence_ids is None or evidence_id in current_evidence_ids
    ]
    if raw.get("confirmed_fact") is True and not projected_evidence_ids:
        raise InvestigationReviewConsumerError(
            f"Review artifact ref {index} has no current-Case Evidence IDs."
        )
    return {
        "category": category,
        "rel_path": rel_path,
        "size": size,
        "sha256": digest.lower(),
        "evidence_ids": projected_evidence_ids,
        "advisory": raw["advisory"],
        "confirmed_fact": raw["confirmed_fact"],
    }


def _has_consumer_control_chars(value: str) -> bool:
    return any(ord(char) < 32 or ord(char) == 127 for char in value)


def _build_evidence_refs(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "evidence_id": str(item.get("evidence_id") or ""),
            "source_type": str(item.get("source_type") or ""),
            "stored_rel_path": str(item.get("stored_rel_path") or ""),
            "sha256": str(item.get("sha256") or ""),
            "advisory": False,
            "confirmed_fact": False,
        }
        for item in evidence
    ]


def _render_review_markdown(review: dict[str, Any]) -> str:
    lines = [
        "# TraceUSB Investigation Review",
        "",
        "## Summary",
        "",
        f"- Case ID: `{_inline(review['case_id'])}`",
        f"- Review ID: `{_inline(review['review_id'])}`",
        f"- Generated At UTC: `{_inline(review['generated_at'])}`",
        f"- Trace Paths: {review['summary']['trace_path_count']}",
        f"- Timeline Highlights: {review['summary']['timeline_highlight_count']}",
        f"- Confirmed Facts: {review['summary']['confirmed_fact_count']}",
        f"- Structured Findings: {review['summary'].get('finding_count', 0)}",
        f"- Hypotheses / Blockers: {review['summary']['hypothesis_count']}",
        "- Boundary: deterministic review data, no image rendering, no LLM call, no command execution.",
        "",
        "## Trace Paths",
        "",
    ]
    if review["trace_paths"]:
        for item in review["trace_paths"][:20]:
            refs = _evidence_suffix(item.get("evidence_ids", []))
            lines.append(
                "- "
                f"`{_inline(item.get('trace_id'))}` `{_inline(item.get('edge_type'))}`: "
                f"{_inline(item.get('source_label'))} -> {_inline(item.get('target_label'))}; "
                f"confirmed={item.get('confirmed_fact')}{refs}"
            )
    else:
        lines.append("- 暂无 Graph trace path。")

    lines.extend(["", "## Timeline Highlights", ""])
    if review["timeline_highlights"]:
        for item in review["timeline_highlights"][:16]:
            refs = _evidence_suffix(item.get("evidence_ids", []))
            lines.append(
                "- "
                f"`{_inline(item.get('ts') or 'no timestamp')}` "
                f"{_inline(item.get('kind'))} `{_inline(item.get('ref_id'))}`: "
                f"{_inline(item.get('title'))}{refs}"
            )
    else:
        lines.append("- 暂无 Timeline highlights。")

    lines.extend(["", "## Confirmed Facts", ""])
    for item in review["confirmed_facts"] or []:
        refs = _evidence_suffix(item.get("evidence_ids", []))
        lines.append(f"- {_inline(item.get('title'))}{refs}")
    if not review["confirmed_facts"]:
        lines.append("- 暂无 Evidence-backed confirmed facts。")

    lines.extend(["", "## Structured Findings", ""])
    for item in review.get("findings", []):
        coverage = item["coverage"]
        time_range = coverage["time_range"]
        refs = _evidence_suffix(item.get("evidence_ids", []))
        lines.append(
            "- "
            f"`{_inline(item['finding_category'])}`/"
            f"`{_inline(item['disposition'])}`: {_inline(item['text'])}; "
            f"time={_inline(time_range.get('start')) or 'unknown'}.."
            f"{_inline(time_range.get('end')) or 'unknown'}; "
            f"method={_inline(coverage.get('query_or_method'))}{refs}"
        )
    if not review.get("findings"):
        lines.append("- 暂无 structured Finding。")

    lines.extend(["", "## Hypotheses / Blockers", ""])
    for item in review["hypotheses"] or []:
        refs = _evidence_suffix(item.get("evidence_ids", []))
        lines.append(f"- {_inline(item.get('title'))} (not confirmed){refs}")

    lines.extend(["", "## Artifact References", ""])
    for item in review["artifact_refs"][:30]:
        lines.append(
            "- "
            f"{_inline(item.get('category'))}: `{_inline(item.get('rel_path'))}` "
            f"sha256=`{_inline(item.get('sha256'))}`"
        )
    if not review["artifact_refs"]:
        lines.append("- 暂无 artifact refs。")

    lines.extend(
        [
            "",
            "## Boundary",
            "",
            "- This is deterministic review data, not a final customer report.",
            "- Confirmed Facts require Evidence ID.",
            "- Hypotheses, blockers, retrieval hits, and advisory findings are not confirmed facts.",
            "- no image rendering / no browser capture / no Playwright.",
            "- no LLM call / no command execution.",
            "",
            "<!-- end-of-investigation-review -->",
            "",
        ]
    )
    return "\n".join(lines)


def _dedupe_items(items: list[dict[str, Any]], id_key: str) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, tuple[str, ...]]] = set()
    result: list[dict[str, Any]] = []
    prefix = "FACT" if id_key == "fact_id" else "HYP"
    for item in items:
        evidence_ids = tuple(item.get("evidence_ids", []))
        marker = (str(item.get("kind") or ""), str(item.get("source_ref") or ""), evidence_ids)
        if marker in seen:
            continue
        seen.add(marker)
        result.append({**item, id_key: f"{prefix}-{len(result) + 1:03d}"})
    return result


def _artifact_category(case_local_rel: str) -> str:
    if case_local_rel.startswith("reports/final-drafts/"):
        return "final_report_draft"
    if case_local_rel.startswith("reports/progress-notes/"):
        return "progress_note"
    if case_local_rel.startswith("reports/request-packs/"):
        return "customer_request_pack"
    if case_local_rel.startswith("exports/audit/"):
        return "audit_export"
    if case_local_rel.startswith("exports/bundles/"):
        return "case_evidence_bundle"
    if case_local_rel.startswith("derived/"):
        return "derived_artifact"
    if case_local_rel.startswith("ai/context/"):
        return "ai_context"
    if case_local_rel.startswith("recovery/blocker-links/"):
        return "blocker_recovery_link"
    return "case_artifact"


def _is_credential_like_path(normalized_rel_path: str) -> bool:
    normalized = normalized_rel_path.replace("\\", "/")
    return bool(_CONFIG_PATH_RE.search(normalized) or _CREDENTIAL_PATH_RE.search(normalized))


def _file_has_credential_assignment(path: Path) -> bool:
    if path.stat().st_size > 2 * 1024 * 1024:
        return False
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return bool(_CREDENTIAL_CONTENT_RE.search(text))


def _extract_evidence_ids_from_file(path: Path) -> list[str]:
    if path.stat().st_size > 2 * 1024 * 1024:
        return []
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    return _ordered_unique(_EVIDENCE_ID_RE.findall(text))


def _node_evidence_ids(node: dict[str, Any] | None) -> list[str]:
    if not node:
        return []
    properties = node.get("properties") if isinstance(node.get("properties"), dict) else {}
    values = properties.get("evidence_ids", [])
    if not isinstance(values, list):
        return []
    return _ordered_unique(str(value) for value in values if str(value).startswith("EV-"))


def _audit_evidence_ids(event: dict[str, Any]) -> list[str]:
    details = event.get("details", {}) if isinstance(event.get("details"), dict) else {}
    values: list[str] = []
    for key in ("evidence_id", "new_evidence_id", "related_evidence_id"):
        value = details.get(key)
        if isinstance(value, str):
            values.append(value)
    for key in ("evidence_ids", "evidence_refs", "supporting_evidence_ids"):
        value = details.get(key)
        if isinstance(value, list):
            values.extend(str(item) for item in value)
    return _ordered_unique(value for value in values if value.startswith("EV-"))


def _is_hypothesis_node(node: dict[str, Any] | None) -> bool:
    if not node:
        return False
    node_type = str(node.get("node_type") or "")
    status = str(node.get("status") or "").lower()
    return node_type in {"HypothesisNode", "QuestionNode"} or any(
        marker in status for marker in ("hypothesis", "unverified", "weak_supported", "blocked")
    )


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


def _evidence_suffix(values: Iterable[Any]) -> str:
    refs = _ordered_unique(str(value) for value in values if str(value).startswith("EV-"))
    return f" [{', '.join(refs)}]" if refs else ""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_io_file(path: Path) -> str:
    digest = hashlib.sha256()
    with io_path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inline(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\r", " ").replace("\n", " ").strip()


def _ordered_unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def _sanitize_response(value: Any) -> Any:
    secret_value = os.environ.get("MiniMax_API_KEY", "")
    blocked = ["MiniMax_API_KEY"]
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
