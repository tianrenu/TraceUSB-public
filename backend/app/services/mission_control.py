from __future__ import annotations

"""Deterministic, read-only Mission projection for the AI Investigation Console.

Mission is a workflow projection, not a new domain authority.  It is rebuilt from
the current Case, bootstrap Audit, existing Case status/Graph, Runtime Run history,
and existing confirmation/approval authorities.  The projection deliberately keeps
all workflow labels advisory so it cannot turn model narrative or a negative
observation into a confirmed security fact.
"""

from collections import Counter
from datetime import datetime
from typing import Any

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import RunStatus
from app.services.action_approvals import ActionApprovalService
from app.services.case_bootstrap import CaseBootstrapAuthorityError, read_case_bootstrap
from app.services.case_read import read_graph
from app.services.runtime_confirmations import RuntimeConfirmationService


MISSION_SCHEMA_VERSION = "traceusb.mission_control.v1"
_READ_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}

_TERMINAL_RUN_STATUSES = {
    RunStatus.INTERRUPTED.value,
    RunStatus.COMPLETED.value,
    RunStatus.PLANNING_FAILED.value,
    RunStatus.MAX_STEPS_REACHED.value,
    RunStatus.FAILED.value,
    RunStatus.CANCELLED.value,
}
_ACTIVE_RUN_STATUSES = {
    RunStatus.CREATED.value,
    RunStatus.PLANNING.value,
    RunStatus.RUNNING.value,
}


def build_case_mission(
    runtime: RuntimePaths,
    case_id: str,
    *,
    case_status: dict[str, Any] | None = None,
    audit_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a bounded current-Case Mission read projection.

    ``case_status`` and ``audit_events`` are optional injection points used by the
    Notebook aggregation and deterministic tests.  No argument is ever trusted as
    a client-supplied authority; callers obtain both from the current Case.
    """

    if case_status is None:
        from app.services.case_status import build_case_status

        case_status = build_case_status(runtime, case_id)
    if audit_events is None:
        from app.services.case_read import list_audit_events

        audit_events = list_audit_events(runtime, case_id)

    warnings: list[str] = []
    bootstrap_state, objective, bootstrap_ref = _read_bootstrap(
        runtime,
        case_id,
        warnings,
    )
    history = _read_run_history(runtime, case_id, warnings)
    confirmation_summary = _read_confirmations(runtime, case_id, warnings)
    approval_summary = _read_approvals(runtime, case_id, warnings)
    coverage = _build_coverage(case_status, audit_events, runtime, case_id, warnings)

    phase, phase_basis = _derive_phase(
        coverage=coverage,
        audit_events=audit_events,
    )
    blockers = [dict(item) for item in case_status.get("blockers", [])]
    blockers.extend(_run_blockers(history))
    blockers.extend(_authority_blockers(warnings))
    mission_status = _derive_status(
        history=history,
        blockers=blockers,
        phase=phase,
        pending_confirmations=confirmation_summary["pending_count"],
        pending_approvals=approval_summary["pending_count"],
        degraded=any(
            warning != "mission.bootstrap_pending" for warning in warnings
        ),
    )

    next_actions = _next_actions(case_status)
    if not next_actions:
        next_actions = [
            {
                "action_id": "MISSION-REVIEW",
                "action_type": "review_or_archive",
                "title": "复核当前 Evidence、Run 和报告交付状态",
                "reason": "Mission 没有可自动执行的下一步；需要操作员决定是否继续。",
                "priority": 50,
                "task_refs": [],
                "evidence_refs": [],
                "advisory": True,
                "confirmed_fact": False,
                "requires_explicit_operator_action": True,
            }
        ]

    updated_at = _latest_timestamp(
        case_status.get("case", {}).get("updated_at"),
        history.get("latest_updated_at"),
    )
    return {
        "schema_version": MISSION_SCHEMA_VERSION,
        "mission_id": f"MISSION-{case_id}",
        "case_id": case_id,
        "objective": objective,
        "objective_source": "case_bootstrap" if objective else "none",
        "objective_authority_ref": bootstrap_ref,
        "phase": phase,
        "phase_basis": phase_basis,
        "status": mission_status,
        "run_summary": history,
        "coverage": coverage,
        "blockers": blockers[:20],
        "pending_confirmations": {
            "count": confirmation_summary["pending_count"],
            "invalid_count": confirmation_summary["invalid_count"],
        },
        "pending_approvals": {
            "count": approval_summary["pending_count"],
            "invalid_count": approval_summary["invalid_count"],
            "orphaned_count": approval_summary["orphaned_count"],
        },
        "next_actions": next_actions[:6],
        "authority": {
            "bootstrap": bootstrap_state,
            "run_history": history["history_integrity_status"],
            "graph_projection": "pass" if "mission.graph_projection_unavailable" not in warnings else "degraded",
        },
        "warnings": _ordered_unique(warnings),
        "updated_at": updated_at,
        "advisory": True,
        "confirmed_fact": False,
        "requires_operator_decision": True,
        "side_effects": dict(_READ_SIDE_EFFECTS),
    }


def _read_bootstrap(
    runtime: RuntimePaths,
    case_id: str,
    warnings: list[str],
) -> tuple[str, str, str]:
    try:
        payload = read_case_bootstrap(runtime, case_id)
    except CaseBootstrapAuthorityError:
        warnings.append("mission.bootstrap_authority_invalid")
        return "degraded", "", ""
    except (FileNotFoundError, OSError, ValueError):
        warnings.append("mission.bootstrap_authority_unavailable")
        return "degraded", "", ""
    bootstrap = payload.get("bootstrap") if isinstance(payload, dict) else None
    if payload.get("completed") is not True or not isinstance(bootstrap, dict):
        warnings.append("mission.bootstrap_pending")
        return "pending", "", ""
    objective = bootstrap.get("investigation_objective")
    bootstrap_id = bootstrap.get("bootstrap_id")
    if type(objective) is not str or not objective or type(bootstrap_id) is not str:
        warnings.append("mission.bootstrap_authority_invalid")
        return "degraded", "", ""
    return "pass", objective, bootstrap_id


def _read_run_history(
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
    except (FileNotFoundError, OSError, ValueError):
        warnings.append("mission.run_history_unavailable")
        return {
            "total": 0,
            "returned": 0,
            "active_count": 0,
            "terminal_count": 0,
            "outcome_unknown_count": 0,
            "status_counts": {},
            "latest_run_id": "",
            "latest_run_status": "",
            "latest_updated_at": "",
            "history_integrity_status": "degraded",
            "invalid_count": 0,
        }

    runs = payload.get("runs") if isinstance(payload, dict) else []
    runs = runs if isinstance(runs, list) else []
    statuses = Counter(
        str(item.get("status"))
        for item in runs
        if isinstance(item, dict) and item.get("status")
    )
    active_count = sum(
        count for status, count in statuses.items() if status in _ACTIVE_RUN_STATUSES
    )
    terminal_count = sum(
        count for status, count in statuses.items() if status in _TERMINAL_RUN_STATUSES
    )
    outcome_unknown_count = statuses.get(RunStatus.INTERRUPTED.value, 0)
    if payload.get("history_integrity_status") == "degraded":
        warnings.append("mission.run_history_degraded")
    latest = runs[0] if runs and isinstance(runs[0], dict) else {}
    latest_run_id = str(latest.get("run_id") or "")
    latest_run_status = str(latest.get("status") or "")
    latest_run_updated_at = str(latest.get("updated_at") or "")
    latest_run_ref = None
    if latest_run_id:
        # Mission is intentionally only a durable reference layer.  The
        # Runtime Run endpoint remains the sole authority for process-local
        # activity, terminal state and terminal result details.
        latest_run_ref = {
            "run_id": latest_run_id,
            "status": latest_run_status,
            "updated_at": latest_run_updated_at,
            "poll_url": f"/api/agent/runs/{latest_run_id}",
            "authority": "runtime_run_endpoint",
        }
    return {
        "total": int(payload.get("total") or 0),
        "returned": len(runs),
        "active_count": active_count,
        "terminal_count": terminal_count,
        "outcome_unknown_count": outcome_unknown_count,
        "status_counts": dict(sorted(statuses.items())),
        "latest_run_id": latest_run_id,
        "latest_run_status": latest_run_status,
        "latest_updated_at": latest_run_updated_at,
        "latest_run_ref": latest_run_ref,
        "history_integrity_status": str(
            payload.get("history_integrity_status") or "pass"
        ),
        "invalid_count": int(payload.get("invalid_count") or 0),
    }


def _read_confirmations(
    runtime: RuntimePaths,
    case_id: str,
    warnings: list[str],
) -> dict[str, int]:
    try:
        payload = RuntimeConfirmationService(runtime).list(case_id=case_id, limit=50)
    except (FileNotFoundError, OSError, ValueError):
        warnings.append("mission.confirmation_authority_unavailable")
        return {"pending_count": 0, "invalid_count": 0}
    items = payload.get("confirmations") if isinstance(payload, dict) else []
    pending = sum(
        1
        for item in (items if isinstance(items, list) else [])
        if isinstance(item, dict) and item.get("status") == "pending"
    )
    invalid_count = int(payload.get("invalid_count") or 0)
    if invalid_count:
        warnings.append("mission.confirmation_authority_degraded")
    return {"pending_count": pending, "invalid_count": invalid_count}


def _read_approvals(
    runtime: RuntimePaths,
    case_id: str,
    warnings: list[str],
) -> dict[str, int]:
    try:
        payload = ActionApprovalService(runtime).list(case_id=case_id, limit=50)
    except (FileNotFoundError, OSError, ValueError):
        warnings.append("mission.approval_authority_unavailable")
        return {"pending_count": 0, "invalid_count": 0, "orphaned_count": 0}
    items = payload.get("approvals") if isinstance(payload, dict) else []
    pending = sum(
        1
        for item in (items if isinstance(items, list) else [])
        if isinstance(item, dict) and item.get("status") == "pending"
    )
    invalid_count = int(payload.get("invalid_count") or 0)
    orphaned_count = int(payload.get("orphaned_count") or 0)
    if invalid_count or orphaned_count:
        warnings.append("mission.approval_authority_degraded")
    return {
        "pending_count": pending,
        "invalid_count": invalid_count,
        "orphaned_count": orphaned_count,
    }


def _build_coverage(
    case_status: dict[str, Any],
    audit_events: list[dict[str, Any]],
    runtime: RuntimePaths,
    case_id: str,
    warnings: list[str],
) -> dict[str, Any]:
    counts = case_status.get("summary_counts") or {}
    verified_claim_count = 0
    graph_nodes = 0
    graph_edges = 0
    try:
        graph = read_graph(runtime, case_id)
        nodes = graph.get("nodes") if isinstance(graph, dict) else []
        edges = graph.get("edges") if isinstance(graph, dict) else []
        graph_nodes = len(nodes) if isinstance(nodes, list) else 0
        graph_edges = len(edges) if isinstance(edges, list) else 0
    except (FileNotFoundError, OSError, ValueError, TypeError, RuntimeError):
        warnings.append("mission.graph_projection_unavailable")
        graph_nodes = int(counts.get("graph_nodes") or 0)
        graph_edges = int(counts.get("graph_edges") or 0)

    try:
        from app.services.investigation_claims import verified_claim_projections_for_case
        from app.services.investigation_store import SQLiteRuntimeProjectionStore

        verified_claim_count = len(
            verified_claim_projections_for_case(
                runtime,
                SQLiteRuntimeProjectionStore(runtime),
                case_id=case_id,
            )
        )
    except (FileNotFoundError, OSError, ValueError, TypeError, RuntimeError):
        warnings.append("mission.claim_projection_unavailable")
        # Graph is a derived projection, not a fallback authority.  If the
        # store-backed Claim adapter cannot be revalidated, fail closed rather
        # than presenting stale Graph nodes as currently verified Claims.
        verified_claim_count = 0

    audit_types = {
        str(item.get("action_type"))
        for item in audit_events
        if isinstance(item, dict) and item.get("action_type")
    }
    final_report = bool(
        audit_types
        & {
            "report.final_draft.saved",
            "report.final_draft_docx.saved",
            "report.final_draft_pdf.saved",
        }
    )
    return {
        "evidence_count": int(counts.get("evidence") or 0),
        "verified_claim_count": verified_claim_count,
        "task_count": int(counts.get("tasks") or 0),
        "command_count": int(counts.get("commands") or 0),
        "blocker_count": int(counts.get("blockers") or 0),
        "graph_node_count": graph_nodes,
        "graph_edge_count": graph_edges,
        "review_saved": "report.review.saved" in audit_types,
        "final_report_saved": final_report,
        "archive_exported": "case.archive.exported" in audit_types,
        "bundle_exported": "export.bundle.saved" in audit_types,
    }


def _derive_phase(
    *,
    coverage: dict[str, Any],
    audit_events: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    if coverage["archive_exported"] or coverage["final_report_saved"]:
        return "delivery", ["final_report_or_archive_audit"]
    if coverage["verified_claim_count"] or coverage["review_saved"]:
        return "conclusion", ["evidence_gated_claim_or_review_audit"]
    # Bootstrap and other workflow audits can exist before the first Evidence;
    # they must not make an empty Case look like correlation has started.
    if coverage["evidence_count"] == 0:
        return "intake", ["no_current_case_evidence"]
    if (
        coverage["command_count"]
        or coverage["graph_node_count"]
        or coverage["graph_edge_count"]
        or any(
            str(item.get("action_type", "")).endswith(
                (".completed", ".committed", ".parsed")
            )
            for item in audit_events
            if isinstance(item, dict)
        )
    ):
        return "correlation", ["command_graph_or_analysis_audit"]
    if coverage["evidence_count"]:
        return "collection", ["current_case_evidence"]
    return "intake", ["no_current_case_evidence"]


def _derive_status(
    *,
    history: dict[str, Any],
    blockers: list[dict[str, Any]],
    phase: str,
    pending_confirmations: int,
    pending_approvals: int,
    degraded: bool,
) -> str:
    if degraded:
        return "degraded"
    if history.get("outcome_unknown_count", 0):
        return "blocked"
    if history.get("status_counts", {}).get(RunStatus.WAITING_INPUT.value, 0):
        return "waiting_input"
    if history.get("active_count", 0):
        return "running"
    if blockers or pending_confirmations or pending_approvals:
        return "blocked"
    if phase == "delivery":
        return "completed"
    return "idle"


def _run_blockers(history: dict[str, Any]) -> list[dict[str, Any]]:
    if not history.get("outcome_unknown_count"):
        return []
    return [
        {
            "type": "runtime_run_outcome_unknown",
            "severity": "blocked",
            "task_id": "",
            "title": "Runtime Run outcome_unknown",
            "message": "至少一个 Runtime Run 在工具边界后中断，需人工复核后才能继续。",
            "evidence_ids": [],
            "run_id": history.get("latest_run_id", ""),
            "advisory": True,
            "confirmed_fact": False,
        }
    ]


def _authority_blockers(warnings: list[str]) -> list[dict[str, Any]]:
    return [
        {
            "type": "mission_authority_warning",
            "severity": "degraded",
            "task_id": "",
            "title": "Mission authority warning",
            "message": warning,
            "evidence_ids": [],
            "advisory": True,
            "confirmed_fact": False,
        }
        for warning in warnings
        if warning not in {"mission.bootstrap_pending"}
    ]


def _next_actions(case_status: dict[str, Any]) -> list[dict[str, Any]]:
    guidance = case_status.get("workflow_guidance")
    actions = (
        guidance.get("recommended_next_actions")
        if isinstance(guidance, dict)
        else None
    )
    if isinstance(actions, list):
        return [dict(item) for item in actions if isinstance(item, dict)]
    blockers = case_status.get("blockers") or []
    counts = case_status.get("summary_counts") or {}
    if blockers:
        return [
            {
                "action_id": "MISSION-BLOCKER-REVIEW",
                "action_type": "blocker_recovery",
                "title": "复核 blocker，并补充所需 Evidence 或授权",
                "reason": f"当前有 {len(blockers)} 个 blocker。",
                "priority": 90,
                "task_refs": [str(item.get("task_id")) for item in blockers if item.get("task_id")],
                "evidence_refs": [],
                "advisory": True,
                "confirmed_fact": False,
                "requires_explicit_operator_action": True,
            }
        ]
    if int(counts.get("evidence") or 0) == 0:
        return [
            {
                "action_id": "MISSION-IMPORT-EVIDENCE",
                "action_type": "evidence_import",
                "title": "导入通报、日志或主机采集 Evidence",
                "reason": "当前 Case 尚无 Evidence。",
                "priority": 100,
                "task_refs": [],
                "evidence_refs": [],
                "advisory": True,
                "confirmed_fact": False,
                "requires_explicit_operator_action": True,
            }
        ]
    return []


def _latest_timestamp(*values: object) -> str:
    candidates: list[tuple[datetime, str]] = []
    for value in values:
        if type(value) is not str or not value:
            continue
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            continue
        candidates.append((parsed, value))
    return max(candidates, key=lambda item: item[0])[1] if candidates else ""


def _ordered_unique(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value and value not in seen:
            result.append(value)
            seen.add(value)
    return result


__all__ = ["MISSION_SCHEMA_VERSION", "build_case_mission"]
