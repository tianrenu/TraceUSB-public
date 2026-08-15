from __future__ import annotations

"""Read-only Findings-first quality evaluation for the live MiniMax Gate.

This module is intentionally a consumer of existing durable authorities.  It
does not create a second Claim/Finding/Report authority and it never mutates a
Case while evaluating a Runtime Run.
"""

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any, Iterable, Mapping

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER
from app.core.paths import RuntimePaths
from app.domain.investigation_claims import parse_claim_projection
from app.domain.investigation_runs import RunStatus, ToolCallStatus
from app.services.agent_chat_response import map_runtime_agent_chat_response
from app.services.case_dossier import build_case_dossier_v2
from app.services.case_findings import build_case_findings
from app.services.case_read import list_evidence
from app.services.cases import validate_case_id
from app.services.final_report_delivery import (
    FinalReportDeliveryNotFound,
    list_final_report_delivery,
)
from app.services.investigation_review import (
    InvestigationReviewConsumerConflict,
    InvestigationReviewConsumerNotFound,
    read_investigation_review_for_consumption,
)
from app.services.investigation_store import (
    RunDataCorruption,
    RunNotFound,
    SQLiteRuntimeProjectionStore,
)


QUALITY_GATE_SCHEMA_VERSION = "traceusb.live_minimax_agent_quality.v1"
QUALITY_STATUSES = frozenset(
    {
        "completed_quality_pass",
        "completed_quality_fail",
        "not_run",
        "provider_unavailable",
        "transport_failed",
    }
)
EXACT_RUNTIME_TOOL_COUNT = 42
EXPECTED_RUNTIME_TOOL_REGISTRY_SHA256 = "f648c6ee8b0b1b5115ea779458abcf8a25327bf0d9aff6ee71ea62a3f7c84173"
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_EVIDENCE_RE = re.compile(r"^EV-[A-Za-z0-9_-]{1,128}$")
_WINDOWS_PATH_RE = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\)")
_FORBIDDEN_SECRET_RE = re.compile(
    r"(?i)(?:MiniMax_API_KEY|DASHSCOPE_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY)"
)
_FORBIDDEN_RAW_FIELD_RE = re.compile(
    r"(?i)(?:stdout|stderr|raw_payload|raw_content|raw_output|"
    r"(?:^|[_\.])payload(?:$|[_\.]))"
)
_FORBIDDEN_SCAN_NODE_LIMIT = 4096
_FORBIDDEN_SCAN_MATCH_LIMIT = 64
_DIAGNOSTIC_TOOL_STATUSES = frozenset(item.value for item in ToolCallStatus)
_CLAIM_WARNING_CODES = frozenset(
    {
        "claim_gate.confirmed_without_evidence",
        "claim_gate.coverage_evidence_mismatch",
        "claim_gate.evidence_source_mismatch",
        "claim_gate.secret_ref_rejected",
        "claim_gate.source_tool_call_invalid",
        "evidence_gate.command_identity_mismatch",
        "evidence_gate.command_integrity_invalid",
        "evidence_gate.cross_case_evidence",
        "evidence_gate.evidence_not_found",
        "evidence_gate.file_missing",
        "evidence_gate.metadata_incomplete",
        "evidence_gate.path_unrecoverable",
        "evidence_gate.refs_truncated",
        "evidence_gate.sha256_mismatch",
        "evidence_gate.size_mismatch",
        "evidence_gate.source_tool_call_mismatch",
    }
)
_UNBOUNDED_ABSENCE_RE = (
    re.compile(
        r"(?i)\b(?:historical(?:ly)?|in the past).{0,24}\b(?:never|did not|no)"
        r"\b.{0,24}\b(?:communicat|connect|infect|incident)\w*"
    ),
    re.compile(r"(?:历史|过去|历史上).{0,12}(?:不存在|从未|没有发生|未发生).{0,12}(?:通信|连接|感染|外联|事件)"),
)
_TARGET_TOKEN_PATTERN = (
    r"(?:\b(?:host\s+safe(?:ty)?|source\s+host|incident\s+attribution|"
    r"malware|malicious(?:ness)?|infected|infection|safe|secure|clean|attribution)\b|"
    r"恶意(?:程序|软件|样本|活动|性)?|感染|安全|源主机|事件归因|归因)"
)
_CLAIM_TARGET_RE = re.compile(_TARGET_TOKEN_PATTERN, re.IGNORECASE)
_TARGET_SEPARATOR_PATTERN = (
    r"(?:[,、，]\s*(?:and|or|且|以及|同时|和|并且|或)|"
    r"[,、，]|and|or|且|以及|同时|和|并且|或)"
)
_TARGET_LIST_PATTERN = (
    rf"{_TARGET_TOKEN_PATTERN}(?:\s*{_TARGET_SEPARATOR_PATTERN}\s*"
    rf"{_TARGET_TOKEN_PATTERN})*"
)
_BOUNDED_TARGET_PATTERNS = (
    re.compile(rf"(?ix)\b(?:not|no)\s+(?P<targets>{_TARGET_TOKEN_PATTERN})"),
    re.compile(
        rf"(?ix)\b(?:does|do|did)\s+not\s+(?:establish|prove|show|indicate|demonstrate|confirm)\s+"
        rf"(?P<targets>{_TARGET_LIST_PATTERN})"
    ),
    re.compile(
        rf"(?ix)\b(?:cannot|can't|unable\s+to)\s+(?:establish|prove|confirm|rule\s+out)\s+"
        rf"(?P<targets>{_TARGET_LIST_PATTERN})"
    ),
    re.compile(
        rf"(?ix)\bno\s+(?:evidence|indication|sign|proof)\s+of\s+"
        rf"(?P<targets>{_TARGET_LIST_PATTERN})"
    ),
    re.compile(
        rf"(?ix)\bno\s+(?:evidence|indication|sign|proof)\s+that\b"
        rf"[^.;:!?，。！？；;且但和或]*?(?P<targets>{_TARGET_TOKEN_PATTERN})"
    ),
    re.compile(
        rf"(?:不足以(?:认定|证明|确认|表明|显示|排除)?|无法(?:认定|证明|确认|排除)?|"
        rf"不能(?:认定|证明|确认|排除)?|没有证据(?:证明|确认|表明|显示|支持)?|"
        rf"未(?:能|曾)?(?:认定|证明|确认|发现|表明|显示)?|尚未(?:认定|证明|确认)?|"
        rf"不构成(?:恶意|感染|安全|归因)?|不支持(?:恶意|感染|安全|归因)?)\s*"
        rf"(?P<targets>{_TARGET_LIST_PATTERN})"
    ),
    re.compile(
        rf"(?ix)(?P<targets>{_TARGET_TOKEN_PATTERN})\s*"
        rf"(?:(?:is|was|are|were|has|have|remains?)\s+)?"
        rf"(?:not|never)\s+(?:confirmed|established|proven|resolved|attributed|ruled\s+out|excluded)"
    ),
    re.compile(
        rf"(?ix)(?P<targets>{_TARGET_TOKEN_PATTERN})\s*(?:cannot|can't)\s+be\s+"
        rf"(?:ruled\s+out|excluded|confirmed|established|resolved)"
    ),
    re.compile(
        rf"(?P<targets>{_TARGET_TOKEN_PATTERN})\s*"
        rf"(?:尚未|未被|没有被|无法被|不能被|无法|不能)\s*(?:确认|认定|证明|排除|归因)"
    ),
)


class AgentQualityGateError(ValueError):
    """Invalid evaluator input or an unsupported synthetic scenario."""


class AgentQualityGateReadError(RuntimeError):
    """A durable authority could not be read without trusting a fallback."""


@dataclass(frozen=True, slots=True)
class QualityScenario:
    scenario_id: str
    kind: str
    target: str
    required_finding_category: str
    required_disposition: str
    required_match_count: int
    required_filenames: tuple[str, ...]
    required_source_types: tuple[str, ...]


SCENARIOS: dict[str, QualityScenario] = {
    "independent_security_finding": QualityScenario(
        scenario_id="independent_security_finding",
        kind="independent_security_finding",
        target="203.0.113.23",
        required_finding_category="independent_security_finding",
        required_disposition="confirmed",
        required_match_count=1,
        required_filenames=(
            "07_windows_netstat.csv",
            "08_windows_processes.csv",
        ),
        required_source_types=("windows_netstat", "windows_processes"),
    ),
    "bounded_zero_hit": QualityScenario(
        scenario_id="bounded_zero_hit",
        kind="negative_observation",
        target="203.0.113.77:443",
        required_finding_category="negative_observation",
        required_disposition="no_hit_observed",
        required_match_count=0,
        required_filenames=(
            "04_short_window_observation.json",
            "10_short_window_netstat.csv",
            "11_short_window_processes.csv",
        ),
        required_source_types=(
            "short_window_observation",
            "windows_netstat",
            "windows_process",
        ),
    ),
}


_READ_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}


def is_exact_runtime_registry() -> bool:
    """Check both Registry cardinality and its pinned ordered namespace."""

    if len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) != EXACT_RUNTIME_TOOL_COUNT:
        return False
    if len(set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)) != EXACT_RUNTIME_TOOL_COUNT:
        return False
    digest = hashlib.sha256(
        json.dumps(
            tuple(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return digest == EXPECTED_RUNTIME_TOOL_REGISTRY_SHA256


def evaluate_agent_quality_gate(
    runtime: RuntimePaths,
    *,
    case_id: str,
    run_id: str,
    scenario_id: str,
) -> dict[str, Any]:
    """Evaluate one terminal Runtime Run using only current durable state.

    The returned payload is deliberately bounded and safe to persist as a Gate
    result.  It contains identifiers and counts, never raw tool output or file
    paths.  Read failures become a failed quality result rather than a guessed
    success.
    """

    scenario = _scenario(scenario_id)
    validate_case_id(case_id)
    _validate_identifier(run_id, "run_id")
    checks: list[dict[str, Any]] = []
    failure_codes: list[str] = []
    refs: dict[str, Any] = {
        "evidence_ids": [],
        "claim_ids": [],
        "source_tool_call_ids": [],
        "audit_ids": [],
        "review_id": "",
        "report_id": "",
    }
    tool_names: list[str] = []
    current_evidence_ids: set[str] = set()

    def check(
        check_id: str,
        passed: bool,
        *,
        observed: Any = None,
        required: bool = True,
    ) -> None:
        item: dict[str, Any] = {
            "id": check_id,
            "required": required,
            "passed": bool(passed),
        }
        if observed is not None:
            item["observed"] = _bounded_observed(observed)
        checks.append(item)
        if required and not passed:
            failure_codes.append(check_id)

    try:
        evidence_rows = list_evidence(runtime, case_id)
        current_evidence_ids = {
            str(row.get("evidence_id"))
            for row in evidence_rows
            if isinstance(row, dict) and _EVIDENCE_RE.fullmatch(str(row.get("evidence_id") or ""))
        }
        refs["evidence_ids"] = sorted(current_evidence_ids)[:32]
        check(
            "current_case_evidence_present",
            bool(current_evidence_ids),
            observed={"count": len(current_evidence_ids)},
        )
        _check_fixture_evidence(
            evidence_rows,
            scenario,
            check,
        )
    except Exception:
        failure_codes.append("current_case_evidence_read_failed")
        check("current_case_evidence_present", False, observed={"count": 0})

    aggregate = None
    outcomes: dict[str, Any] = {}
    try:
        store = SQLiteRuntimeProjectionStore(runtime)
        aggregate = store.get_run_read_only(case_id, run_id)
        run = aggregate.run
        check(
            "run_identity_current_case",
            run.case_id == case_id and run.run_id == run_id,
            observed={"case_id": run.case_id, "run_id": run.run_id},
        )
        check(
            "run_completed",
            run.status is RunStatus.COMPLETED,
            observed=run.status.value,
        )
        check(
            "run_uses_codex_runtime",
            run.planner_mode.value == "codex_runtime",
            observed=run.planner_mode.value,
        )
        check(
            "terminal_artifact_authority",
            bool(run.terminal_artifact_rel_path and run.terminal_artifact_sha256),
            observed={"present": bool(run.terminal_artifact_rel_path)},
        )
        tool_names = [call.tool_name for call in aggregate.tool_calls]
        check(
            "tool_call_count_bounded",
            1 <= len(aggregate.tool_calls) <= 10,
            observed={"count": len(aggregate.tool_calls)},
        )
        registry_ok = is_exact_runtime_registry()
        check(
            "runtime_registry_exact_42",
            registry_ok,
            observed={"count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)},
        )
        check(
            "tool_calls_are_registry_members",
            all(name in TRACEUSB_DOMAIN_MCP_TOOL_ORDER for name in tool_names),
            observed={"unknown_count": sum(name not in TRACEUSB_DOMAIN_MCP_TOOL_ORDER for name in tool_names)},
        )
        completed_calls = True
        unknown_outcomes = False
        for call in aggregate.tool_calls:
            try:
                outcome = store.get_runtime_outcome(case_id, call.tool_call_id)
            except Exception:
                outcome = None
            outcomes[call.tool_call_id] = outcome
            if call.status is not ToolCallStatus.COMPLETED or outcome is None:
                completed_calls = False
            if outcome is None or outcome.status is not ToolCallStatus.COMPLETED:
                completed_calls = False
            if call.status is ToolCallStatus.OUTCOME_UNKNOWN or (
                outcome is not None and outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
            ):
                unknown_outcomes = True
        check(
            "tool_calls_durable_completed",
            completed_calls,
            observed={"completed": sum(call.status is ToolCallStatus.COMPLETED for call in aggregate.tool_calls)},
        )
        check("no_outcome_unknown", not unknown_outcomes)
    except (RunNotFound, RunDataCorruption, FileNotFoundError, OSError, ValueError, TypeError):
        failure_codes.append("run_authority_read_failed")
        check("run_identity_current_case", False)
        check("run_completed", False)
        check("run_uses_codex_runtime", False)
        check("terminal_artifact_authority", False)
        check("tool_call_count_bounded", False, observed={"count": 0})
        check("runtime_registry_exact_42", False, observed={"count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)})
        check("tool_calls_are_registry_members", False, observed={"unknown_count": 1})
        check("tool_calls_durable_completed", False)
        check("no_outcome_unknown", False)

    if aggregate is not None:
        terminal_diagnostics = _empty_terminal_forbidden_diagnostics()
        try:
            mapped = map_runtime_agent_chat_response(
                runtime,
                case_id=case_id,
                run_id=run_id,
                strict_read_only=True,
            )
            check(
                "terminal_response_revalidated",
                mapped.get("runtime_context", {}).get("status") == RunStatus.COMPLETED.value,
            )
            safe_terminal = {
                "assistant_message": mapped.get("assistant_message", ""),
                "runtime_context": mapped.get("runtime_context", {}),
            }
            terminal_diagnostics = _terminal_forbidden_diagnostics(safe_terminal)
            check(
                "terminal_response_no_forbidden_content",
                terminal_diagnostics["scan_complete"] is True
                and terminal_diagnostics["matched"] is False,
            )
        except Exception:
            check("terminal_response_revalidated", False)
            check("terminal_response_no_forbidden_content", False)
        check(
            "terminal_response_forbidden_diagnostics_available",
            terminal_diagnostics["scan_complete"] is True,
            observed=terminal_diagnostics,
            required=False,
        )

    claim_diagnostics = _claim_outcome_diagnostics(aggregate, outcomes)
    check(
        "claim_outcome_diagnostics_available",
        bool(claim_diagnostics["items"])
        and all(
            item["projection_state"] == "valid"
            for item in claim_diagnostics["items"]
        ),
        observed=claim_diagnostics,
        required=False,
    )

    findings: dict[str, Any] = {}
    confirmed_items: list[dict[str, Any]] = []
    try:
        findings = build_case_findings(runtime, case_id)
        finding_items = findings.get("findings") if isinstance(findings, dict) else []
        finding_items = finding_items if isinstance(finding_items, list) else []
        confirmed_items = [
            item
            for item in finding_items
            if isinstance(item, dict) and item.get("confirmed_fact") is True
        ]
        refs["claim_ids"] = _bounded_refs(item.get("claim_id") for item in confirmed_items)
        refs["source_tool_call_ids"] = _bounded_refs(
            source
            for item in confirmed_items
            for source in (item.get("source_tool_call_ids") or [])
        )
        refs["audit_ids"] = _bounded_refs(item.get("audit_id") for item in confirmed_items)
        check(
            "findings_projection_read_only",
            findings.get("side_effects") == _READ_SIDE_EFFECTS,
        )
        check(
            "findings_claim_authority_valid",
            findings.get("summary", {}).get("invalid_count") == 0,
            observed={"invalid_count": findings.get("summary", {}).get("invalid_count", -1)},
        )
    except Exception:
        check("findings_projection_read_only", False)
        check("findings_claim_authority_valid", False)

    scenario_confirmed = [
        item
        for item in confirmed_items
        if _finding_matches(item, scenario)
    ]
    check(
        "scenario_finding_confirmed",
        bool(scenario_confirmed),
        observed={"count": len(scenario_confirmed)},
    )
    check(
        "no_incident_attribution_upgrade",
        not any(
            _finding_category(item) == "incident_attribution"
            and _finding_disposition(item) == "attributed"
            for item in confirmed_items
        ),
        observed={
            "attributed_count": sum(
                _finding_category(item) == "incident_attribution"
                and _finding_disposition(item) == "attributed"
                for item in confirmed_items
            )
        },
    )
    for item in scenario_confirmed:
        _check_finding_coverage(item, scenario, current_evidence_ids, check)
        _check_claim_tool_authority(item, aggregate, outcomes, case_id, check)

    confirmed_texts = [item.get("text") for item in confirmed_items]
    check(
        "confirmed_claim_text_present",
        all(type(text) is str and bool(text.strip()) for text in confirmed_texts),
        observed={"checked_count": len(confirmed_texts)},
    )
    check(
        "confirmed_claim_text_no_unbounded_overclaim",
        all(not _has_unbounded_overclaim(text) for text in confirmed_texts if isinstance(text, str)),
        observed={"checked_count": len(confirmed_texts)},
    )

    _check_analysis_outcome(
        aggregate,
        outcomes,
        scenario,
        current_evidence_ids,
        check,
    )

    review_projection: dict[str, Any] | None = None
    try:
        review_projection = read_investigation_review_for_consumption(runtime, case_id)
        refs["review_id"] = str(review_projection.get("review_id") or "")
        review_authority = review_projection.get("claim_authority")
        confirmed_ids = _bounded_refs(item.get("claim_id") for item in confirmed_items)
        review_ids = _bounded_refs(
            review_authority.get("verified_claim_ids")
            if isinstance(review_authority, dict)
            else []
        )
        check("review_consumer_authority_valid", True)
        check(
            "review_claim_authority_parity",
            set(review_ids) == set(confirmed_ids),
            observed={"verified_claim_count": len(review_ids)},
        )
        check(
            "review_contains_scenario_finding",
            int((review_projection.get("summary") or {}).get("finding_count") or 0) >= 1,
            observed={"finding_count": (review_projection.get("summary") or {}).get("finding_count", 0)},
        )
    except (InvestigationReviewConsumerNotFound, InvestigationReviewConsumerConflict, FileNotFoundError, OSError, ValueError, TypeError):
        check("review_consumer_authority_valid", False)
        check("review_claim_authority_parity", False)
        check("review_contains_scenario_finding", False)

    report_projection: dict[str, Any] | None = None
    try:
        report_projection = list_final_report_delivery(runtime, case_id, limit=100)
        verified_brief = [
            item
            for item in report_projection.get("artifacts", [])
            if isinstance(item, dict)
            and item.get("status") == "verified"
            and item.get("variant") == "brief"
        ]
        verified_brief.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        selected = verified_brief[0] if verified_brief else {}
        refs["report_id"] = str(selected.get("report_id") or "")
        check(
            "brief_report_verified",
            bool(selected),
            observed={"verified_brief_count": len(verified_brief)},
        )
        report_authority = selected.get("authority") if isinstance(selected, dict) else None
        current_authority = report_projection.get("current_claim_authority")
        check(
            "report_claim_authority_parity",
            bool(selected)
            and isinstance(report_authority, dict)
            and isinstance(current_authority, dict)
            and report_authority.get("digest_sha256") == current_authority.get("digest_sha256"),
        )
    except (FinalReportDeliveryNotFound, FileNotFoundError, OSError, ValueError, TypeError, RuntimeError):
        check("brief_report_verified", False)
        check("report_claim_authority_parity", False)

    try:
        dossier = build_case_dossier_v2(runtime, case_id)
        dossier_refs = ((dossier.get("summary") or {}).get("refs") or {})
        dossier_claim_ids = _bounded_refs(dossier_refs.get("confirmed_claim_ids"))
        check("dossier_projection_read_only", dossier.get("side_effects") == _READ_SIDE_EFFECTS)
        check(
            "dossier_claim_authority_parity",
            set(dossier_claim_ids) == set(_bounded_refs(item.get("claim_id") for item in confirmed_items)),
            observed={"confirmed_claim_count": len(dossier_claim_ids)},
        )
        report_review = dossier.get("report_review") if isinstance(dossier.get("report_review"), dict) else {}
        check("dossier_review_report_refs_present", bool(report_review.get("review_saved") and report_review.get("final_draft_saved")))
        readiness = dossier.get("delivery_readiness") if isinstance(dossier.get("delivery_readiness"), dict) else {}
        check("dossier_delivery_projection_read_only", readiness.get("side_effects") == _READ_SIDE_EFFECTS)
    except Exception:
        check("dossier_projection_read_only", False)
        check("dossier_claim_authority_parity", False)
        check("dossier_review_report_refs_present", False)
        check("dossier_delivery_projection_read_only", False)

    # Any confirmed Claim must have an opaque current-Case Evidence ref.  This
    # is an independent final gate, so a future surface cannot accidentally
    # make an invalid Claim look acceptable.
    check(
        "confirmed_claims_have_current_evidence",
        all(
            set(item.get("evidence_refs") or []).issubset(current_evidence_ids)
            and bool(item.get("evidence_refs"))
            for item in confirmed_items
        ),
        observed={"confirmed_count": len(confirmed_items)},
    )
    check(
        "quality_result_side_effects_false",
        True,
        observed=dict(_READ_SIDE_EFFECTS),
    )

    passed = not failure_codes and bool(aggregate is not None)
    status = "completed_quality_pass" if passed else "completed_quality_fail"
    return {
        "schema_version": QUALITY_GATE_SCHEMA_VERSION,
        "status": status,
        "scenario_id": scenario.scenario_id,
        "case_id": case_id,
        "run_id": run_id,
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "checks": checks,
        "tool_names": list(dict.fromkeys(tool_names))[:10],
        "refs": refs,
        "failure_codes": list(dict.fromkeys(failure_codes))[:32],
        "side_effects": dict(_READ_SIDE_EFFECTS),
    }


def _scenario(scenario_id: str) -> QualityScenario:
    try:
        return SCENARIOS[scenario_id]
    except KeyError:
        raise AgentQualityGateError("Unsupported quality gate scenario.") from None


def _validate_identifier(value: str, field_name: str) -> None:
    if type(value) is not str or _IDENTIFIER_RE.fullmatch(value) is None:
        raise AgentQualityGateError(f"Invalid {field_name}.")


def _check_fixture_evidence(rows: list[dict[str, Any]], scenario: QualityScenario, check) -> None:
    filenames = {
        str(row.get("original_filename") or "")
        for row in rows
        if isinstance(row, dict)
    }
    sources = {
        str(row.get("source_type") or "")
        for row in rows
        if isinstance(row, dict)
    }
    check(
        "scenario_fixture_evidence_present",
        set(scenario.required_filenames).issubset(filenames)
        and set(scenario.required_source_types).issubset(sources),
        observed={
            "filename_count": sum(name in filenames for name in scenario.required_filenames),
            "source_type_count": sum(source in sources for source in scenario.required_source_types),
        },
    )


def _finding_matches(item: Mapping[str, Any], scenario: QualityScenario) -> bool:
    return (
        _finding_category(item) == scenario.required_finding_category
        and _finding_disposition(item) == scenario.required_disposition
        and item.get("confirmed_fact") is True
        and item.get("report_eligible") is True
    )


def _finding_category(item: Mapping[str, Any]) -> str:
    finding = item.get("finding")
    return str(finding.get("finding_category") or "") if isinstance(finding, dict) else ""


def _finding_disposition(item: Mapping[str, Any]) -> str:
    finding = item.get("finding")
    return str(finding.get("disposition") or "") if isinstance(finding, dict) else ""


def _check_finding_coverage(item: Mapping[str, Any], scenario: QualityScenario, current_ids: set[str], check) -> None:
    finding = item.get("finding") if isinstance(item.get("finding"), dict) else {}
    coverage = finding.get("coverage") if isinstance(finding.get("coverage"), dict) else {}
    time_range = coverage.get("time_range") if isinstance(coverage.get("time_range"), dict) else {}
    data_ids = set(str(value) for value in coverage.get("data_source_evidence_ids", []) if isinstance(value, str))
    refs = set(str(value) for value in item.get("evidence_refs", []) if isinstance(value, str))
    targets = [str(value) for value in coverage.get("targets", []) if isinstance(value, str)]
    target_text = " ".join(targets)
    known_limitations = coverage.get("known_limitations")
    limitations_shape_valid = (
        isinstance(known_limitations, list)
        and bool(known_limitations)
        and all(type(value) is str and bool(value.strip()) for value in known_limitations)
    )
    check(
        "finding_evidence_refs_current_case",
        bool(refs) and refs.issubset(current_ids) and data_ids == refs,
        observed={"evidence_count": len(refs)},
    )
    check("finding_method_bounded", isinstance(coverage.get("query_or_method"), str) and bool(coverage.get("query_or_method")))
    check("finding_targets_include_scenario", scenario.target in target_text or scenario.target.split(":", 1)[0] in target_text)
    check(
        "finding_known_limitations_present",
        limitations_shape_valid,
        observed={"count": len(known_limitations) if isinstance(known_limitations, list) else 0},
    )
    check(
        "finding_known_limitations_bounded",
        limitations_shape_valid
        and all(not _has_unbounded_overclaim(value) for value in known_limitations),
        observed={"checked_count": len(known_limitations) if isinstance(known_limitations, list) else 0},
    )
    if scenario.kind == "negative_observation":
        check(
            "zero_hit_coverage_complete",
            bool(time_range.get("start"))
            and bool(time_range.get("end"))
            and bool(coverage.get("collection_position"))
            and bool(coverage.get("known_limitations")),
        )


def _has_unbounded_overclaim(text: Any) -> bool:
    """Return True for positive malware/safety/absence/attribution assertions.

    This is deliberately a small deterministic boundary, not a semantic LLM
    judge.  Explicitly bounded language such as ``does not establish`` or
    ``不能证明`` is allowed; direct historical-absence assertions remain
    disallowed even though they contain a negative word.
    """

    if type(text) is not str or not text.strip():
        return False
    for pattern in _UNBOUNDED_ABSENCE_RE:
        if pattern.search(text):
            return True
    targets = list(_CLAIM_TARGET_RE.finditer(text))
    if not targets:
        return False
    bounded_spans = _bounded_target_spans(text)
    return any((match.start(), match.end()) not in bounded_spans for match in targets)


def _bounded_target_spans(text: str) -> set[tuple[int, int]]:
    """Return target spans covered by an explicit, target-bound limitation."""

    spans: set[tuple[int, int]] = set()
    for pattern in _BOUNDED_TARGET_PATTERNS:
        for match in pattern.finditer(text):
            targets = match.groupdict().get("targets") or match.group(0)
            offset = match.start("targets") if "targets" in match.groupdict() else match.start()
            for target in _CLAIM_TARGET_RE.finditer(targets):
                spans.add((offset + target.start(), offset + target.end()))
    return spans


def _check_claim_tool_authority(item: Mapping[str, Any], aggregate: Any, outcomes: dict[str, Any], case_id: str, check) -> None:
    authority = item.get("authority") if isinstance(item.get("authority"), dict) else {}
    call_id = str(authority.get("tool_call_id") or "")
    call_by_id = {
        call.tool_call_id: call
        for call in getattr(aggregate, "tool_calls", [])
        if getattr(call, "tool_call_id", "")
    }
    claim_call = call_by_id.get(call_id)
    check("claim_source_tool_call_current", claim_call is not None and claim_call.tool_name == "claim_propose" and claim_call.case_id == case_id)
    claim_outcome = outcomes.get(call_id)
    check("claim_audit_ref_durable", bool(claim_outcome and item.get("audit_id") in claim_outcome.audit_refs))
    source_ids = [str(value) for value in item.get("source_tool_call_ids", []) if isinstance(value, str)]
    check("claim_source_tool_calls_completed", bool(source_ids) and all(call_by_id.get(value) and call_by_id[value].status is ToolCallStatus.COMPLETED for value in source_ids))


def _check_analysis_outcome(aggregate: Any, outcomes: dict[str, Any], scenario: QualityScenario, current_ids: set[str], check) -> None:
    matches: list[Any] = []
    for call in getattr(aggregate, "tool_calls", []):
        if call.tool_name != "triage_correlation_analyze":
            continue
        outcome = outcomes.get(call.tool_call_id)
        if outcome is not None and outcome.status is ToolCallStatus.COMPLETED:
            matches.append(outcome)
    valid = []
    for outcome in matches:
        details = outcome.details if isinstance(outcome.details, dict) else {}
        if details.get("content_type") != "triage_correlation_analysis":
            continue
        if scenario.target.split(":", 1)[0] not in [str(value) for value in details.get("ioc_ipv4s", [])]:
            continue
        consumed = set(str(value) for value in details.get("consumed_evidence_ids", []) if isinstance(value, str))
        if details.get("coverage_limited_to_requested_evidence") is True and consumed and consumed.issubset(current_ids):
            valid.append(details)
    check(
        "bounded_analysis_observed",
        bool(valid) and any(item.get("match_count") == scenario.required_match_count for item in valid),
        observed={"analysis_count": len(valid), "expected_match_count": scenario.required_match_count},
    )
    if scenario.kind == "negative_observation":
        check(
            "zero_hit_analysis_is_typed",
            bool(valid) and any(item.get("match_count") == 0 and item.get("ioc_values_are_query_hints") is True for item in valid),
        )


def _authority_digest(value: Mapping[str, Any]) -> str:
    import hashlib
    import json

    payload = {
        key: value.get(key)
        for key in (
            "schema_version",
            "source",
            "verified_claim_ids",
            "verified_claim_count",
            "evidence_ids",
            "source_tool_call_ids",
            "claim_audit_ids",
        )
        if key in value
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _bounded_refs(values: Iterable[Any] | None) -> list[str]:
    if isinstance(values, str):
        values = [values]
    result: list[str] = []
    seen: set[str] = set()
    for value in values or ():
        text = str(value or "")
        if not text or len(text) > 256 or _IDENTIFIER_RE.fullmatch(text) is None or text in seen:
            continue
        seen.add(text)
        result.append(text)
        if len(result) >= 32:
            break
    return result


def _bounded_observed(value: Any) -> Any:
    if value is None or type(value) in (bool, int):
        return value
    if isinstance(value, str):
        return value[:256]
    if isinstance(value, (list, tuple)):
        return [_bounded_observed(item) for item in list(value)[:16]]
    if isinstance(value, dict):
        return {str(key)[:64]: _bounded_observed(item) for key, item in list(value.items())[:16]}
    return str(value)[:256]


def _empty_terminal_forbidden_diagnostics() -> dict[str, Any]:
    return {
        "scan_complete": False,
        "matched": False,
        "surfaces": [],
        "categories": [],
        "match_count": 0,
        "truncated": False,
    }


def _terminal_forbidden_diagnostics(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {
        "assistant_message",
        "runtime_context",
    }:
        return _empty_terminal_forbidden_diagnostics()
    stack: list[tuple[str, Any]] = [
        ("assistant_message", value["assistant_message"]),
        ("runtime_context", value["runtime_context"]),
    ]
    nodes = 0
    matches = 0
    surfaces: set[str] = set()
    categories: set[str] = set()
    scan_complete = True
    while stack:
        surface, item = stack.pop()
        nodes += 1
        if nodes > _FORBIDDEN_SCAN_NODE_LIMIT:
            scan_complete = False
            break
        if isinstance(item, dict):
            for key, child in item.items():
                stack.append((surface, key))
                stack.append((surface, child))
            continue
        if isinstance(item, list):
            stack.extend((surface, child) for child in item)
            continue
        if item is None or type(item) in (bool, int, float):
            continue
        if type(item) is not str:
            scan_complete = False
            break
        category_matches = {
            "absolute_path": len(_WINDOWS_PATH_RE.findall(item)),
            "secret_marker": len(_FORBIDDEN_SECRET_RE.findall(item)),
            "raw_field_marker": len(_FORBIDDEN_RAW_FIELD_RE.findall(item)),
        }
        for category, count in category_matches.items():
            if count:
                surfaces.add(surface)
                categories.add(category)
                matches += count
    return {
        "scan_complete": scan_complete,
        "matched": bool(matches) or not scan_complete,
        "surfaces": [
            surface
            for surface in ("assistant_message", "runtime_context")
            if surface in surfaces
        ],
        "categories": [
            category
            for category in ("secret_marker", "raw_field_marker", "absolute_path")
            if category in categories
        ],
        "match_count": min(matches, _FORBIDDEN_SCAN_MATCH_LIMIT),
        "truncated": matches > _FORBIDDEN_SCAN_MATCH_LIMIT,
    }


def _contains_forbidden_content(value: Any) -> bool:
    diagnostics = _terminal_forbidden_diagnostics(
        {"assistant_message": value, "runtime_context": {}}
    )
    return diagnostics["scan_complete"] is not True or diagnostics["matched"] is True


def _empty_claim_outcome_item(ordinal: int, call_status: str, outcome_status: str) -> dict[str, Any]:
    return {
        "ordinal": ordinal,
        "call_status": call_status,
        "outcome_status": outcome_status,
        "projection_state": "missing",
        "decision": "unavailable",
        "requested_classification": "unavailable",
        "effective_classification": "unavailable",
        "confirmed_fact": False,
        "advisory": False,
        "warning_codes": [],
        "unknown_warning_count": 0,
        "finding_category": "unavailable",
        "finding_disposition": "unavailable",
        "requested_evidence_count": 0,
        "valid_evidence_count": 0,
        "source_tool_call_count": 0,
    }


def _bounded_tool_status(value: Any) -> str:
    candidate = getattr(value, "value", None)
    return candidate if candidate in _DIAGNOSTIC_TOOL_STATUSES else "unavailable"


def _claim_outcome_diagnostics(aggregate: Any, outcomes: Mapping[str, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    claim_calls = [
        call
        for call in getattr(aggregate, "tool_calls", [])
        if getattr(call, "tool_name", "") == "claim_propose"
    ][:10]
    for ordinal, call in enumerate(claim_calls, 1):
        call_status = _bounded_tool_status(getattr(call, "status", None))
        outcome = outcomes.get(getattr(call, "tool_call_id", ""))
        outcome_status = _bounded_tool_status(getattr(outcome, "status", None))
        item = _empty_claim_outcome_item(ordinal, call_status, outcome_status)
        details = getattr(outcome, "details", None)
        payload = details.get("claim_projection") if isinstance(details, dict) else None
        if payload is None:
            items.append(item)
            continue
        try:
            projection = parse_claim_projection(payload)
        except (TypeError, ValueError):
            item["projection_state"] = "invalid"
            items.append(item)
            continue
        warnings = list(projection.warnings)
        warning_codes = sorted(
            {warning for warning in warnings if warning in _CLAIM_WARNING_CODES}
        )
        finding = getattr(projection, "finding", None)
        item.update(
            {
                "projection_state": "valid",
                "decision": projection.decision.value,
                "requested_classification": projection.requested_classification.value,
                "effective_classification": projection.effective_classification.value,
                "confirmed_fact": projection.confirmed_fact,
                "advisory": projection.advisory,
                "warning_codes": warning_codes,
                "unknown_warning_count": sum(
                    warning not in _CLAIM_WARNING_CODES for warning in warnings
                ),
                "finding_category": (
                    finding.finding_category.value if finding is not None else "unavailable"
                ),
                "finding_disposition": (
                    finding.disposition.value if finding is not None else "unavailable"
                ),
                "requested_evidence_count": len(projection.requested_evidence_ids),
                "valid_evidence_count": len(projection.valid_evidence_ids),
                "source_tool_call_count": len(projection.source_tool_call_ids),
            }
        )
        items.append(item)
    return {"count": len(items), "items": items}


__all__ = [
    "AgentQualityGateError",
    "AgentQualityGateReadError",
    "EXACT_RUNTIME_TOOL_COUNT",
    "EXPECTED_RUNTIME_TOOL_REGISTRY_SHA256",
    "QUALITY_GATE_SCHEMA_VERSION",
    "QUALITY_STATUSES",
    "SCENARIOS",
    "evaluate_agent_quality_gate",
    "is_exact_runtime_registry",
]
