from __future__ import annotations

"""Deterministic, read-only Case Dossier projection.

The dossier is a delivery surface, not a new authority.  It composes the
existing Mission, verified Claim/Findings, Runtime Run history and Handoff
readiness projections while deliberately omitting raw evidence, command
content, secrets and absolute paths.
"""

from datetime import datetime, timezone
from typing import Any

from app.core.paths import RuntimePaths
from app.services.case_findings import build_case_findings
from app.services.case_read import list_audit_events, read_case
from app.services.investigation_handoff import list_investigation_handoffs
from app.services.mission_control import build_case_mission


DOSSIER_SCHEMA_VERSION = "traceusb.case_dossier.v1"
DOSSIER_V2_SCHEMA_VERSION = "traceusb.case_dossier.v2"
MAX_REFS = 20
MAX_WARNINGS = 20
MAX_HANDOFF_ACTIONS = 20

_READ_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}

_REPORT_ACTION_TYPES = {
    "report.review.saved",
    "report.final_draft.saved",
    "report.final_draft_docx.saved",
    "report.final_draft_pdf.saved",
}


def build_case_dossier(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    """Build a bounded current-Case delivery projection.

    Reads are intentionally sequential: Case/Audit, Mission, Findings, Run
    history (through Mission), and Handoff history.  ``observed_at`` documents
    that this is not an atomic multi-source snapshot.
    """

    # Establish the current Case before composing any secondary surface.  This
    # also makes invalid/cross-Case IDs fail through the same read authority as
    # the other case endpoints.
    case = read_case(runtime, case_id)
    audit_events = list_audit_events(runtime, case_id)
    warnings: list[str] = []

    try:
        mission = build_case_mission(
            runtime,
            case_id,
            audit_events=audit_events,
        )
    except (FileNotFoundError, OSError, ValueError, TypeError, RuntimeError):
        mission = _empty_mission(case_id)
        warnings.append("dossier.mission_unavailable")

    try:
        findings = build_case_findings(runtime, case_id)
    except (FileNotFoundError, OSError, ValueError, TypeError, RuntimeError):
        findings = _empty_findings(case_id)
        warnings.append("dossier.findings_unavailable")

    try:
        handoff_history = list_investigation_handoffs(runtime, case_id, limit=8)
    except (FileNotFoundError, OSError, ValueError, TypeError, RuntimeError):
        handoff_history = _empty_handoff_history(case_id)
        warnings.append("dossier.handoff_unavailable")

    findings_summary = findings.get("summary")
    findings_summary = findings_summary if isinstance(findings_summary, dict) else {}
    finding_items = findings.get("findings")
    finding_items = finding_items if isinstance(finding_items, list) else []
    mission_blockers = mission.get("blockers")
    mission_blockers = mission_blockers if isinstance(mission_blockers, list) else []

    runtime_history = _read_runtime_history(runtime, case_id, warnings)
    latest_run = _latest_run(mission, runtime_history)
    if latest_run.get("state") == "authority_degraded":
        warnings.append("dossier.latest_run_authority_degraded")
    latest_handoff = _latest_handoff(handoff_history)
    report_review = _report_review_surface(audit_events)

    confirmed_items = [
        item
        for item in finding_items
        if isinstance(item, dict) and item.get("confirmed_fact") is True
    ]
    advisory_items = [
        item
        for item in finding_items
        if isinstance(item, dict) and item.get("advisory") is True
    ]
    hypothesis_items = [item for item in advisory_items if _is_hypothesis(item)]

    ref_payload = {
        "confirmed_claim_ids": _refs_from_items(confirmed_items, "claim_id"),
        "advisory_claim_ids": _refs_from_items(advisory_items, "claim_id"),
        "hypothesis_claim_ids": _refs_from_items(hypothesis_items, "claim_id"),
        "finding_ids": _refs_from_items(finding_items, "finding_id"),
        "evidence_ids": _refs_from_nested_items(finding_items, "evidence_refs"),
        "task_ids": _refs_from_nested_items(mission_blockers, "task_id"),
        "run_ids": _ordered_unique(
            [
                *(_refs_from_nested_items(mission_blockers, "run_id")),
                str(latest_run.get("run_id") or ""),
            ]
        )[:MAX_REFS],
    }

    warnings.extend(_warnings_from_projection(mission, "mission"))
    warnings.extend(_warnings_from_projection(findings, "findings"))
    warnings.extend(_handoff_warnings(handoff_history))
    warnings.extend(report_review.get("warnings", []))

    return {
        "schema_version": DOSSIER_SCHEMA_VERSION,
        "case_id": case_id,
        "case": {
            "name": str(case.get("name") or ""),
            "customer_name": str(case.get("customer_name") or ""),
            "status": str(case.get("status") or ""),
            "created_at": case.get("created_at"),
            "updated_at": case.get("updated_at"),
        },
        "summary": {
            "confirmed_count": int(findings_summary.get("confirmed_count") or len(confirmed_items)),
            "advisory_count": int(findings_summary.get("advisory_count") or len(advisory_items)),
            "hypothesis_count": len(hypothesis_items),
            "blocker_count": len(mission_blockers),
            "case_blocker_count": sum(
                1 for item in mission_blockers if isinstance(item, dict) and item.get("run_id") in (None, "")
            ),
            "run_blocker_count": sum(
                1 for item in mission_blockers if isinstance(item, dict) and item.get("run_id")
            ),
            "refs": ref_payload,
        },
        "latest_run": latest_run,
        "latest_handoff": latest_handoff,
        "report_review": report_review,
        "authority": {
            "case": "case_read",
            "mission": "traceusb.mission_control.v1",
            "findings": "traceusb.case_findings.v1 / verified_claim_projection",
            "run": "runtime_run_endpoint",
            "handoff": "traceusb.investigation_handoff.list.v2",
            "report_review": "case_audit_event_summary",
            "snapshot": "sequential_read_not_atomic",
        },
        "warnings": _ordered_unique(warnings)[:MAX_WARNINGS],
        "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": dict(_READ_SIDE_EFFECTS),
    }


def build_case_dossier_v2(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    """Return the v2 Dossier with the trusted Delivery Readiness composition."""

    # Keep v1 as a compatibility projection and compose v2 from its already
    # bounded Run/Findings/Handoff summary.  The composer revalidates the
    # Review/Report/Handoff trust roots instead of trusting the v1 Audit summary.
    base = build_case_dossier(runtime, case_id)
    from app.services.case_delivery_readiness import build_case_delivery_readiness

    readiness = build_case_delivery_readiness(
        runtime,
        case_id,
        base_dossier=base,
    )
    result = dict(base)
    result["schema_version"] = DOSSIER_V2_SCHEMA_VERSION
    result["legacy_schema_version"] = DOSSIER_SCHEMA_VERSION
    result["delivery_readiness"] = readiness
    authority = dict(result.get("authority") or {})
    authority["delivery_readiness"] = "traceusb.case_dossier.delivery_readiness.v2"
    result["authority"] = authority
    result["warnings"] = _ordered_unique(
        [
            *(_as_list(result.get("warnings"))),
            *(_as_list(readiness.get("reason_codes"))),
        ]
    )[:MAX_WARNINGS]
    return result


def _read_runtime_history(
    runtime: RuntimePaths,
    case_id: str,
    warnings: list[str],
) -> dict[str, Any]:
    try:
        from app.application.agent_runs import get_agent_run_application_service

        payload = get_agent_run_application_service().list_runs(
            runtime,
            case_id=case_id,
            limit=20,
        )
        if not isinstance(payload, dict):
            warnings.append("dossier.run_history_unavailable")
            return {"runs": []}
        if payload.get("history_integrity_status") == "degraded":
            warnings.append("dossier.run_history_degraded")
        return payload
    except (FileNotFoundError, OSError, ValueError, TypeError, RuntimeError):
        warnings.append("dossier.run_history_unavailable")
        return {"runs": []}


def _latest_run(
    mission: dict[str, Any],
    runtime_history: dict[str, Any] | None = None,
) -> dict[str, Any]:
    summary = mission.get("run_summary")
    summary = summary if isinstance(summary, dict) else {}
    reference = summary.get("latest_run_ref")
    reference = reference if isinstance(reference, dict) else {}
    history_items = (
        runtime_history.get("runs")
        if isinstance(runtime_history, dict)
        else []
    )
    history_items = history_items if isinstance(history_items, list) else []
    latest_item = history_items[0] if history_items and isinstance(history_items[0], dict) else {}
    run_id = str(
        latest_item.get("run_id")
        or reference.get("run_id")
        or summary.get("latest_run_id")
        or ""
    )
    status = str(
        latest_item.get("status")
        or reference.get("status")
        or summary.get("latest_run_status")
        or ""
    )
    cancellation = latest_item.get("cancellation")
    # Mission intentionally exposes only a reference.  When available, the
    # application history projection carries cancellation phase and result
    # status; a compact copy is safe and keeps the Run endpoint authoritative.
    run_state = "none"
    result_status = ""
    terminal = False
    updated_at = str(
        latest_item.get("updated_at")
        or reference.get("updated_at")
        or summary.get("latest_updated_at")
        or ""
    )
    result_status = str(latest_item.get("result_status") or "")
    terminal = bool(latest_item.get("terminal") is True)
    if run_id:
        if result_status == "invalid":
            # A lifecycle status such as ``completed`` is not enough to make
            # the result consumable.  The Runtime Run history authority has
            # already marked this terminal projection invalid; keep the
            # lifecycle status for audit context but fail closed for delivery.
            run_state = "authority_degraded"
            terminal = True
        elif status == "interrupted":
            run_state = "outcome_unknown"
            result_status = result_status or "outcome_unknown"
            terminal = True
        elif status == "cancelled":
            run_state = "cancelled"
            terminal = True
        elif status == "completed":
            run_state = "completed"
            result_status = result_status or "available"
            terminal = True
        elif status in {"created", "planning", "running", "waiting_input"}:
            run_state = "active"
        else:
            run_state = status or "unknown"
    # The mission reference does not normally include cancellation.  The
    # optional value is accepted for deterministic composition tests and future
    # authority enrichment without exposing raw Run details.
    if isinstance(cancellation, dict):
        phase = str(cancellation.get("phase") or "")
        if phase == "completed_race":
            run_state = "completed_race"
            terminal = True
            result_status = "available"
        elif phase == "interrupted":
            run_state = "outcome_unknown"
            result_status = "outcome_unknown"
            terminal = True
        elif phase == "cancelled":
            run_state = "cancelled"
            terminal = True

    # Cancellation metadata cannot turn an invalid terminal result into a
    # deliverable result; authority degradation wins over lifecycle labels.
    if result_status == "invalid":
        run_state = "authority_degraded"
        terminal = True

    return {
        "run_id": run_id,
        "status": status,
        "state": run_state,
        "terminal": terminal,
        "result_status": result_status,
        "updated_at": updated_at,
        "cancellation_phase": str(cancellation.get("phase") or "") if isinstance(cancellation, dict) else "",
        "poll_url": str(reference.get("poll_url") or f"/api/agent/runs/{run_id}" if run_id else ""),
        "authority": "runtime_run_endpoint",
        "advisory": True,
        "confirmed_fact": False,
    }


def _latest_handoff(history: dict[str, Any]) -> dict[str, Any]:
    items = history.get("handoffs") if isinstance(history, dict) else []
    items = items if isinstance(items, list) else []
    if not items:
        return {
            "handoff_id": "",
            "created_at": None,
            "artifact_status": "unavailable",
            "continuation_status": "unavailable",
            "reason_codes": ["no_handoff"],
            "claim_refs": [],
            "evidence_refs": [],
            "task_refs": [],
            "audit_refs": [],
            "next_actions": ["export_investigation_handoff"],
            "authority": "traceusb.investigation_handoff.list.v2",
            "advisory": True,
            "confirmed_fact": False,
        }
    item = items[0] if isinstance(items[0], dict) else {}
    readiness = item.get("continuation_readiness")
    readiness = readiness if isinstance(readiness, dict) else {}
    audit = item.get("audit")
    audit_id = str(audit.get("audit_id") or "") if isinstance(audit, dict) else ""
    return {
        "handoff_id": str(item.get("handoff_id") or ""),
        "created_at": item.get("created_at"),
        "artifact_status": str(item.get("status") or "unavailable"),
        "continuation_status": str(readiness.get("status") or "unavailable"),
        "reason_codes": _bounded_strings(readiness.get("reason_codes")),
        "claim_refs": _bounded_strings(readiness.get("claim_refs")),
        "evidence_refs": _bounded_strings(readiness.get("evidence_refs")),
        "task_refs": _bounded_strings(readiness.get("task_refs")),
        "audit_refs": _bounded_strings([*(_as_list(readiness.get("audit_refs"))), audit_id]),
        "next_actions": _bounded_strings(readiness.get("next_actions"), limit=MAX_HANDOFF_ACTIONS),
        "warnings": _bounded_strings(item.get("warnings")),
        "authority": "traceusb.investigation_handoff.list.v2",
        "advisory": True,
        "confirmed_fact": False,
    }


def _report_review_surface(audits: list[dict[str, Any]]) -> dict[str, Any]:
    selected = [
        item
        for item in audits
        if isinstance(item, dict) and str(item.get("action_type") or "") in _REPORT_ACTION_TYPES
    ]
    selected.sort(key=lambda item: (str(item.get("created_at") or ""), str(item.get("audit_id") or "")))
    review = [item for item in selected if item.get("action_type") == "report.review.saved"]
    drafts = [item for item in selected if str(item.get("action_type") or "").startswith("report.final_draft")]
    variants = _ordered_unique(
        [
            str((item.get("details") or {}).get("variant") or "")
            for item in drafts
            if isinstance(item.get("details"), dict)
        ]
    )
    audit_refs = _ordered_unique(
        [str(item.get("audit_id") or "") for item in selected]
    )[:MAX_REFS]
    latest = selected[-1] if selected else {}
    warnings: list[str] = []
    if selected and any(not str(item.get("audit_id") or "") for item in selected):
        warnings.append("dossier.report_review_audit_ref_missing")
    return {
        "review_saved": bool(review),
        "review_audit_refs": _ordered_unique(
            [str(item.get("audit_id") or "") for item in review]
        )[:MAX_REFS],
        "final_draft_saved": bool(drafts),
        "final_draft_count": len(drafts),
        "final_draft_variants": variants[:MAX_REFS],
        "audit_refs": audit_refs,
        "latest": (
            {
                "action_type": str(latest.get("action_type") or ""),
                "audit_id": str(latest.get("audit_id") or ""),
                "created_at": latest.get("created_at"),
            }
            if selected
            else None
        ),
        "authority": "case_audit_event_summary",
        "warnings": warnings,
        "advisory": True,
        "confirmed_fact": False,
    }


def _is_hypothesis(item: dict[str, Any]) -> bool:
    finding = item.get("finding")
    if not isinstance(finding, dict):
        return True
    return str(finding.get("finding_category") or "") == "hypothesis" or str(
        finding.get("disposition") or ""
    ) == "hypothesis"


def _refs_from_items(items: list[Any], key: str) -> list[str]:
    return _bounded_strings([item.get(key) for item in items if isinstance(item, dict)])


def _refs_from_nested_items(items: list[Any], key: str) -> list[str]:
    values: list[Any] = []
    for item in items:
        if isinstance(item, dict):
            value = item.get(key)
            if isinstance(value, list):
                values.extend(value)
            elif value:
                values.append(value)
    return _bounded_strings(values)


def _warnings_from_projection(payload: dict[str, Any], source: str) -> list[str]:
    values = payload.get("warnings") if isinstance(payload, dict) else []
    return [f"dossier.{source}.{value}" for value in _bounded_strings(values)]


def _handoff_warnings(history: dict[str, Any]) -> list[str]:
    latest = _latest_handoff(history)
    return [f"dossier.handoff.{value}" for value in _bounded_strings(latest.get("warnings"))]


def _empty_mission(case_id: str) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "run_summary": {"latest_run_ref": None},
        "blockers": [],
        "warnings": [],
    }


def _empty_findings(case_id: str) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "findings": [],
        "summary": {"confirmed_count": 0, "advisory_count": 0},
        "warnings": [],
    }


def _empty_handoff_history(case_id: str) -> dict[str, Any]:
    return {"case_id": case_id, "handoffs": [], "warnings": ["history_unavailable"]}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _bounded_strings(value: Any, *, limit: int = MAX_REFS) -> list[str]:
    return _ordered_unique([str(item) for item in _as_list(value) if str(item)])[:limit]


def _ordered_unique(values: list[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value) if value is not None else ""
        if text and text not in seen:
            result.append(text)
            seen.add(text)
    return result


__all__ = [
    "DOSSIER_SCHEMA_VERSION",
    "DOSSIER_V2_SCHEMA_VERSION",
    "build_case_dossier",
    "build_case_dossier_v2",
]
