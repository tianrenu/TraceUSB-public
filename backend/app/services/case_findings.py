from __future__ import annotations

"""Deterministic, read-only current-Case Findings projection.

This module deliberately consumes the existing opaque Claim adapters.  It is a
presentation projection, not a new Claim/Graph/Report authority and it never
turns Runtime narrative into a fact.
"""

from collections import Counter
from typing import Any, Iterable

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AgentToolCallRecord
from app.db.session import create_session
from app.domain.investigation_claims import FindingCategory, FindingDisposition
from app.domain.investigation_runs import ToolCallStatus
from app.services.cases import safe_case_managed_path
from app.services.investigation_claims import (
    VerifiedClaimProjection,
    verified_claim_projection_from_durable_store,
    verified_hypothesis_projection_from_durable_store,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore


FINDINGS_SCHEMA_VERSION = "traceusb.case_findings.v1"
_READ_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}


def build_case_findings(
    runtime: RuntimePaths,
    case_id: str,
    *,
    verified_claims: Iterable[VerifiedClaimProjection | None] | None = None,
) -> dict[str, Any]:
    """Build a bounded, current-Case-only Findings read projection.

    When ``verified_claims`` is supplied it is only a deterministic test/
    composition injection; every item is still revalidated against the current
    Case and runtime authority before it can enter the projection.
    """

    store = SQLiteRuntimeProjectionStore(runtime)
    records = _claim_records(runtime, case_id)
    invalid_count = 0
    if verified_claims is None:
        candidates: list[tuple[AgentToolCallRecord, VerifiedClaimProjection]] = []
        for record in records:
            wrapper = _load_claim_wrapper(
                runtime,
                store,
                case_id=case_id,
                run_id=record.run_id,
                tool_call_id=record.tool_call_id,
            )
            if wrapper is None:
                invalid_count += 1
                continue
            candidates.append((record, wrapper))
    else:
        candidates = []
        record_by_key = {(item.run_id, item.tool_call_id): item for item in records}
        for wrapper in verified_claims:
            if type(wrapper) is not VerifiedClaimProjection:
                invalid_count += 1
                continue
            try:
                if wrapper.case_id != case_id:
                    invalid_count += 1
                    continue
                record = record_by_key.get((wrapper.run_id, wrapper._tool_call_id))
                if record is None:
                    invalid_count += 1
                    continue
                current = _load_claim_wrapper(
                    runtime,
                    store,
                    case_id=case_id,
                    run_id=record.run_id,
                    tool_call_id=record.tool_call_id,
                )
            except Exception:
                current = None
            if current is None:
                invalid_count += 1
                continue
            candidates.append((record, current))

    findings = [
        _finding_item(case_id=case_id, record=record, wrapper=wrapper)
        for record, wrapper in candidates
    ]
    findings.sort(key=_finding_sort_key)
    warnings = []
    if invalid_count:
        warnings.append("case_findings.invalid_claim_authority")

    by_category = Counter(
        str(item["finding"]["finding_category"])
        for item in findings
        if isinstance(item.get("finding"), dict)
    )
    by_disposition = Counter(
        str(item["finding"]["disposition"])
        for item in findings
        if isinstance(item.get("finding"), dict)
    )
    confirmed_count = sum(1 for item in findings if item["confirmed_fact"] is True)
    advisory_count = sum(1 for item in findings if item["advisory"] is True)
    semantic_count = sum(1 for item in findings if item["finding"] is not None)
    return {
        "schema_version": FINDINGS_SCHEMA_VERSION,
        "case_id": case_id,
        "findings": findings,
        "summary": {
            "total": len(findings),
            "confirmed_count": confirmed_count,
            "advisory_count": advisory_count,
            "semantic_count": semantic_count,
            "legacy_count": len(findings) - semantic_count,
            "invalid_count": invalid_count,
            "by_category": dict(sorted(by_category.items())),
            "by_disposition": dict(sorted(by_disposition.items())),
        },
        "warnings": warnings,
        "authority": "verified_claim_projection",
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": dict(_READ_SIDE_EFFECTS),
    }


def _claim_records(runtime: RuntimePaths, case_id: str) -> list[AgentToolCallRecord]:
    db_path = safe_case_managed_path(runtime, case_id, "case.db")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database does not exist: {case_id}")
    with create_session(db_path) as session:
        return session.exec(
            select(AgentToolCallRecord)
            .where(AgentToolCallRecord.case_id == case_id)
            .where(AgentToolCallRecord.tool_name == "claim_propose")
            .where(AgentToolCallRecord.status == ToolCallStatus.COMPLETED.value)
            .order_by(AgentToolCallRecord.run_id, AgentToolCallRecord.tool_call_id)
        ).all()


def _load_claim_wrapper(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    *,
    case_id: str,
    run_id: str,
    tool_call_id: str,
) -> VerifiedClaimProjection | None:
    confirmed = verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
    )
    if confirmed is not None:
        return confirmed
    return verified_hypothesis_projection_from_durable_store(
        runtime,
        store,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=tool_call_id,
    )


def _finding_item(
    *,
    case_id: str,
    record: AgentToolCallRecord,
    wrapper: VerifiedClaimProjection,
) -> dict[str, Any]:
    projection = wrapper.projection
    finding = getattr(projection, "finding", None)
    finding_payload = finding.model_dump(mode="json") if finding is not None else None
    confirmed = bool(projection.confirmed_fact)
    report_surface = _report_surface(
        finding,
        advisory=bool(projection.advisory),
        confirmed_fact=confirmed,
    )
    return {
        "finding_id": projection.claim_id,
        "claim_id": projection.claim_id,
        "text": projection.text,
        "decision": projection.decision.value,
        "classification": {
            "requested": projection.requested_classification.value,
            "effective": projection.effective_classification.value,
        },
        "finding": finding_payload,
        "evidence_refs": list(projection.valid_evidence_ids),
        "source_tool_call_ids": list(projection.source_tool_call_ids),
        "audit_id": projection.audit_id,
        "authority": {
            "case_id": case_id,
            "run_id": record.run_id,
            "tool_call_id": record.tool_call_id,
            "claim_id": projection.claim_id,
        },
        "report_surface": report_surface,
        "report_eligible": confirmed,
        "advisory": bool(projection.advisory),
        "confirmed_fact": confirmed,
    }


def _report_surface(
    finding,
    *,
    advisory: bool,
    confirmed_fact: bool,
) -> str:
    if finding is None:
        if advisory or not confirmed_fact:
            return "advisory_hypotheses"
        return "legacy_confirmed_facts"
    category = finding.finding_category
    disposition = finding.disposition
    if category is FindingCategory.INCIDENT_ATTRIBUTION:
        if disposition is FindingDisposition.ATTRIBUTED:
            return "confirmed_incident_attribution"
        return "unresolved_attribution"
    if category is FindingCategory.INDEPENDENT_SECURITY_FINDING:
        return "independent_security_findings"
    if category is FindingCategory.NEGATIVE_OBSERVATION:
        return "negative_observations"
    if category is FindingCategory.CONTROL_VALIDATION:
        return "control_validation"
    return "semantic_findings"


def _finding_sort_key(item: dict[str, Any]) -> tuple[int, int, str, str, str]:
    finding = item.get("finding") or {}
    return (
        0 if item.get("confirmed_fact") is True else 1,
        0 if finding else 1,
        str(finding.get("finding_category") or ""),
        str(finding.get("disposition") or ""),
        str(item.get("claim_id") or ""),
    )


__all__ = ["FINDINGS_SCHEMA_VERSION", "build_case_findings"]
