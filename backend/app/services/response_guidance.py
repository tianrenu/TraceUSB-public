from __future__ import annotations

"""Deterministic, Evidence-linked response guidance projection.

This surface is deliberately advisory.  It consumes the existing current-Case
Findings projection and maps only supported semantic Finding dispositions to a
closed action catalog.  It never creates Tasks, Commands, Audit records or
confirmed facts.
"""

from datetime import datetime, timezone
import re
from typing import Any, Mapping

from app.application.agent_runtime import (
    contains_runtime_secret_value,
    redact_runtime_secrets,
)
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.services.case_findings import build_case_findings


RESPONSE_GUIDANCE_SCHEMA_VERSION = "traceusb.response_guidance.v1"
_MAX_ITEMS = 32
_MAX_MANUAL_REVIEW_ITEMS = 32
_READ_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}
_UNSAFE_DISPLAY_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:raw_(?:stdout|stderr|payload|data)|stdout|stderr|abs_path|stored_abs_path)\b"
    r"|\b(?:api[_ -]?key|password|authorization|bearer)\s*[:=]"
    r"|-----BEGIN"
    r"|(?:^|[\s])(?:[A-Za-z]:[\\/]|\\\\|/(?:etc|var|home|Users|root)(?:/|$))"
    r")"
)


# The catalog is intentionally closed.  Every action is a recommendation for
# an operator to review, never an executable command or an automatic state
# change.
_ACTION_CATALOG: dict[tuple[str, str], dict[str, Any]] = {
    ("incident_attribution", "attributed"): {
        "action_code": "preserve_and_contain_review",
        "priority": "high",
        "title": "Review preservation and containment",
        "summary": "Preserve the supporting evidence and have an operator review containment options.",
        "preconditions": ["Human authorization and host-impact review are required."],
    },
    ("incident_attribution", "unresolved_due_evidence_gap"): {
        "action_code": "close_attribution_evidence_gap",
        "priority": "high",
        "title": "Close the attribution evidence gap",
        "summary": "Collect or verify the missing evidence before treating attribution as settled.",
        "preconditions": ["Do not treat the attribution as confirmed until the listed limitations are addressed."],
    },
    ("incident_attribution", "excluded"): {
        "action_code": "document_exclusion_and_monitor",
        "priority": "normal",
        "title": "Document exclusion and monitor",
        "summary": "Record why this candidate was excluded and keep the bounded observation available for review.",
        "preconditions": ["Retain the Evidence references and the exclusion rationale."],
    },
    ("independent_security_finding", "confirmed"): {
        "action_code": "remediation_review",
        "priority": "high",
        "title": "Review remediation options",
        "summary": "Review host or control remediation options for this independent security finding.",
        "preconditions": ["Any isolation, blocking, termination or cleanup requires a separate human decision."],
    },
    ("independent_security_finding", "suspected"): {
        "action_code": "collect_confirmatory_evidence",
        "priority": "normal",
        "title": "Collect confirmatory evidence",
        "summary": "Plan a bounded follow-up collection to confirm or reject the suspected finding.",
        "preconditions": ["Use the existing Evidence and operator workflow; do not infer a command from this item."],
    },
    ("negative_observation", "no_hit_observed"): {
        "action_code": "retain_negative_observation_scope",
        "priority": "low",
        "title": "Retain the negative observation scope",
        "summary": "Keep the bounded no-hit observation and its time window visible in the case record.",
        "preconditions": ["A no-hit observation does not prove historical absence or host safety."],
    },
    ("control_validation", "effective_in_test_window"): {
        "action_code": "retain_control_validation",
        "priority": "low",
        "title": "Retain the control validation",
        "summary": "Preserve the tested control result and its exact validation window for delivery review.",
        "preconditions": ["Effectiveness is limited to the stated test window and coverage."],
    },
    ("control_validation", "ineffective_in_test_window"): {
        "action_code": "remediate_control_gap",
        "priority": "high",
        "title": "Review the control gap",
        "summary": "Review corrective options for the control gap observed in the bounded test window.",
        "preconditions": ["Any configuration change requires operator authorization and a rollback plan."],
    },
    ("control_validation", "inconclusive"): {
        "action_code": "repeat_control_validation",
        "priority": "normal",
        "title": "Repeat control validation",
        "summary": "Repeat or extend the validation with the missing coverage made explicit.",
        "preconditions": ["Do not label the control effective or ineffective without a bounded result."],
    },
}


def build_response_guidance(
    runtime: RuntimePaths,
    case_id: str,
) -> dict[str, Any]:
    """Return a current-Case, deterministic and read-only guidance projection."""

    findings = build_case_findings(runtime, case_id)
    secret_values = get_minimax_api_key_values(runtime.config_dir)
    guidance: list[dict[str, Any]] = []
    manual_review: list[dict[str, Any]] = []
    warnings = [str(value) for value in findings.get("warnings", [])]

    for item in findings.get("findings", []):
        if not isinstance(item, dict):
            warnings.append("response_guidance.invalid_finding_item")
            continue
        claim_id = _bounded_ref(item.get("claim_id"))
        evidence_ids = _bounded_refs(item.get("evidence_refs"))
        authority = item.get("authority")
        if (
            not isinstance(authority, dict)
            or authority.get("case_id") != case_id
            or authority.get("claim_id") != claim_id
        ):
            if claim_id:
                manual_review.append(
                    _manual_review_item(
                        claim_id=claim_id,
                        evidence_ids=evidence_ids,
                        reason_code="cross_case_or_invalid_authority",
                    )
                )
            warnings.append("response_guidance.invalid_case_authority")
            continue
        finding = item.get("finding")
        if (
            item.get("confirmed_fact") is not True
            or item.get("advisory") is not False
            or not isinstance(finding, dict)
        ):
            if claim_id:
                manual_review.append(
                    _manual_review_item(
                        claim_id=claim_id,
                        evidence_ids=evidence_ids,
                        reason_code="unconfirmed_or_non_semantic",
                    )
                )
            continue

        category = _bounded_ref(finding.get("finding_category"))
        disposition = _bounded_ref(finding.get("disposition"))
        coverage = _coverage_projection(
            finding.get("coverage"),
            evidence_ids,
            secret_values=secret_values,
        )
        if not claim_id or not category or not disposition or coverage is None:
            if claim_id:
                manual_review.append(
                    _manual_review_item(
                        claim_id=claim_id,
                        evidence_ids=evidence_ids,
                        reason_code="invalid_finding_authority",
                    )
                )
            warnings.append("response_guidance.invalid_finding_authority")
            continue

        spec = _ACTION_CATALOG.get((category, disposition))
        if spec is None:
            manual_review.append(
                _manual_review_item(
                    claim_id=claim_id,
                    evidence_ids=evidence_ids,
                    reason_code="unsupported_semantics",
                )
            )
            continue

        guidance.append(
            {
                "guidance_id": f"RG-{claim_id}-{spec['action_code']}",
                "claim_id": claim_id,
                "action_code": spec["action_code"],
                "priority": spec["priority"],
                "title": spec["title"],
                "summary": spec["summary"],
                "finding_category": category,
                "disposition": disposition,
                "evidence_ids": evidence_ids,
                "coverage": coverage,
                "preconditions": list(spec["preconditions"]),
                "advisory": True,
                "confirmed_fact": False,
                "executed": False,
                "requires_operator_decision": True,
            }
        )

    guidance = sorted(guidance, key=_guidance_sort_key)[:_MAX_ITEMS]
    manual_review = sorted(manual_review, key=lambda value: value["claim_id"])[
        :_MAX_MANUAL_REVIEW_ITEMS
    ]
    if len(findings.get("findings", [])) > _MAX_ITEMS:
        warnings.append("response_guidance.items_truncated")
    warnings = sorted(set(warnings))
    return {
        "schema_version": RESPONSE_GUIDANCE_SCHEMA_VERSION,
        "case_id": case_id,
        "status": (
            "degraded"
            if warnings
            else "review_required"
            if manual_review
            else "ready"
        ),
        "guidance": guidance,
        "manual_review": manual_review,
        "summary": {
            "guidance_count": len(guidance),
            "manual_review_count": len(manual_review),
            "source_finding_count": int(findings.get("summary", {}).get("total", 0)),
            "confirmed_finding_count": int(
                findings.get("summary", {}).get("confirmed_count", 0)
            ),
        },
        "authority": "verified_claim_projection",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": dict(_READ_SIDE_EFFECTS),
        "warnings": warnings,
    }


def _guidance_sort_key(item: Mapping[str, Any]) -> tuple[int, str, str]:
    priority = {"high": 0, "normal": 1, "low": 2}.get(str(item.get("priority")), 3)
    return priority, str(item.get("action_code") or ""), str(item.get("claim_id") or "")


def _manual_review_item(
    *, claim_id: str, evidence_ids: list[str], reason_code: str
) -> dict[str, Any]:
    return {
        "claim_id": claim_id,
        "evidence_ids": evidence_ids,
        "reason_code": reason_code,
        "advisory": True,
        "confirmed_fact": False,
        "executed": False,
        "requires_operator_decision": True,
    }


def _coverage_projection(
    value: Any,
    evidence_ids: list[str],
    *,
    secret_values: tuple[str, ...] = (),
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    time_range = value.get("time_range")
    if not isinstance(time_range, dict):
        return None
    raw_start = time_range.get("start")
    raw_end = time_range.get("end")
    start = _safe_display_text(raw_start, secret_values=secret_values)
    end = _safe_display_text(raw_end, secret_values=secret_values)
    if (raw_start is not None and start is None) or (
        raw_end is not None and end is None
    ):
        return None
    targets = _safe_display_texts(
        value.get("targets"), limit=16, secret_values=secret_values
    )
    limitations = _safe_display_texts(
        value.get("known_limitations"), limit=16, secret_values=secret_values
    )
    data_sources = _bounded_refs(value.get("data_source_evidence_ids"))
    if (
        targets is None
        or limitations is None
        or not evidence_ids
        or not data_sources
        or not set(data_sources).issubset(evidence_ids)
    ):
        return None
    if not targets:
        return None
    if not limitations:
        limitations = ["No limitations stated in the verified Finding coverage."]
    raw_position = value.get("collection_position")
    collection_position = _safe_display_text(
        raw_position, secret_values=secret_values
    )
    if raw_position is not None and collection_position is None:
        return None
    return {
        "time_range": {"start": start, "end": end},
        "data_source_evidence_ids": data_sources,
        "targets": targets,
        "collection_position": collection_position,
        "known_limitations": limitations,
    }


def _bounded_ref(value: Any) -> str | None:
    if type(value) is not str:
        return None
    normalized = value.strip()
    if not normalized or len(normalized) > 256 or any(char in normalized for char in "\r\n"):
        return None
    return normalized


def _bounded_refs(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    refs = {_bounded_ref(item) for item in value}
    return sorted(item for item in refs if item)[:32]


def _bounded_text(value: Any) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        return None
    normalized = " ".join(value.split())
    return normalized[:1000] if normalized else None


def _bounded_texts(value: Any, *, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    values = {_bounded_text(item) for item in value}
    return sorted(item for item in values if item)[:limit]


def _safe_display_text(value: Any, *, secret_values: tuple[str, ...]) -> str | None:
    """Keep guidance metadata bounded and non-sensitive.

    Findings remain the authority source, but a projection must not become a
    second channel for raw command output, host paths, or credentials.  Unsafe
    values are omitted and make the Finding manual-review-only via the normal
    coverage validation path.
    """

    normalized = _bounded_text(value)
    if normalized is None:
        return None
    if contains_runtime_secret_value(normalized, secret_values=secret_values):
        return None
    if redact_runtime_secrets(normalized, secret_values=secret_values) != normalized:
        return None
    if _UNSAFE_DISPLAY_RE.search(normalized):
        return None
    return normalized


def _safe_display_texts(
    value: Any,
    *,
    limit: int,
    secret_values: tuple[str, ...],
) -> list[str] | None:
    if not isinstance(value, list):
        return []
    safe_entries = [
        _safe_display_text(entry, secret_values=secret_values) for entry in value
    ]
    if any(item is None for item in safe_entries):
        return None
    safe_values = {item for item in safe_entries if item}
    return sorted(safe_values)[:limit]


__all__ = ["RESPONSE_GUIDANCE_SCHEMA_VERSION", "build_response_guidance"]
