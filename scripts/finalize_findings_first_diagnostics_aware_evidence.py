"""Finalize one Findings-first candidate with exact semantic diagnostics.

This versioned finalizer composes the event-handoff validator without changing
its historical contract.  Completed semantic outcomes additionally require the
bounded Claim and terminal diagnostic checks introduced by design 103.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for candidate in (BACKEND, SCRIPTS):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.core.config import get_minimax_api_key_values  # noqa: E402
from finalize_live_event_handoff_reentry_evidence import (  # noqa: E402
    _EXIT_CODES,
    _contains_additional_raw_marker,
    _validate_live_quality as _validate_event_handoff_live_quality,
)
from finalize_live_provider_quality_evidence import (  # noqa: E402
    LiveEvidenceFinalizeError,
    _component_summary,
    _health_summary,
    _hygiene_summary,
    _index_items,
    _manifest_summary,
    _read_json,
    _scan_json,
    _write_exit_summary,
    _write_json,
)


_SUMMARY_SCHEMA = "traceusb.findings_first_diagnostics_aware_live_summary.v1"
_INDEX_SCHEMA = "traceusb.findings_first_diagnostics_aware_evidence_index.v1"
_SCAN_SCHEMA = "traceusb.findings_first_diagnostics_aware_artifact_scan.v1"
_CLAIM_CHECK_ID = "claim_outcome_diagnostics_available"
_TERMINAL_CHECK_ID = "terminal_response_forbidden_diagnostics_available"
_TERMINAL_REQUIRED_ID = "terminal_response_no_forbidden_content"
_SEMANTIC_STATUSES = frozenset(
    {"completed_quality_pass", "completed_quality_fail"}
)
_TOOL_STATUSES = frozenset(
    {
        "planned",
        "validated",
        "running",
        "completed",
        "blocked",
        "failed",
        "timed_out",
        "cancelled",
        "outcome_unknown",
        "unavailable",
    }
)
_DECISIONS = frozenset({"accepted", "downgraded", "rejected", "unavailable"})
_CLASSIFICATIONS = frozenset(
    {"advisory", "hypothesis", "confirmed", "unavailable"}
)
_FINDING_CATEGORIES = frozenset(
    {
        "incident_attribution",
        "independent_security_finding",
        "negative_observation",
        "control_validation",
        "unavailable",
    }
)
_FINDING_DISPOSITIONS = frozenset(
    {
        "attributed",
        "unresolved_due_evidence_gap",
        "excluded",
        "confirmed",
        "suspected",
        "no_hit_observed",
        "effective_in_test_window",
        "ineffective_in_test_window",
        "inconclusive",
        "unavailable",
    }
)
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
_SURFACE_ORDER = ("assistant_message", "runtime_context")
_CATEGORY_ORDER = ("secret_marker", "raw_field_marker", "absolute_path")
_CLAIM_OBSERVED_KEYS = frozenset({"count", "items"})
_CLAIM_ITEM_KEYS = frozenset(
    {
        "ordinal",
        "call_status",
        "outcome_status",
        "projection_state",
        "decision",
        "requested_classification",
        "effective_classification",
        "confirmed_fact",
        "advisory",
        "warning_codes",
        "unknown_warning_count",
        "finding_category",
        "finding_disposition",
        "requested_evidence_count",
        "valid_evidence_count",
        "source_tool_call_count",
    }
)
_TERMINAL_OBSERVED_KEYS = frozenset(
    {
        "scan_complete",
        "matched",
        "surfaces",
        "categories",
        "match_count",
        "truncated",
    }
)
_UNAVAILABLE_CLAIM_FIELDS = {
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


def _failure(failures: list[str], reason: str) -> None:
    if reason not in failures:
        failures.append(reason)


def _bounded_int(value: Any, *, lower: int, upper: int) -> bool:
    return type(value) is int and lower <= value <= upper


def _allowed_string(value: Any, allowed: frozenset[str]) -> bool:
    return type(value) is str and value in allowed


def _canonical_subset(value: Any, order: tuple[str, ...]) -> bool:
    return (
        type(value) is list
        and all(type(item) is str for item in value)
        and len(value) == len(set(value))
        and value == [item for item in order if item in value]
    )


def _exact_check(
    checks: list[Any],
    check_id: str,
    *,
    failures: list[str],
) -> dict[str, Any]:
    matches = [
        item
        for item in checks
        if isinstance(item, dict) and item.get("id") == check_id
    ]
    if len(matches) != 1:
        _failure(failures, f"diagnostic:{check_id}:cardinality")
        return {}
    return matches[0]


def _validate_claim_item(
    item: Any,
    *,
    ordinal: int,
    failures: list[str],
) -> dict[str, Any]:
    if not isinstance(item, dict) or set(item) != _CLAIM_ITEM_KEYS:
        _failure(failures, "diagnostic:claim:item_schema")
        return {}
    if not _bounded_int(item.get("ordinal"), lower=ordinal, upper=ordinal):
        _failure(failures, "diagnostic:claim:ordinal")
    if not _allowed_string(item.get("call_status"), _TOOL_STATUSES):
        _failure(failures, "diagnostic:claim:call_status")
    if not _allowed_string(item.get("outcome_status"), _TOOL_STATUSES):
        _failure(failures, "diagnostic:claim:outcome_status")
    state = item.get("projection_state")
    if type(state) is not str or state not in ("valid", "missing", "invalid"):
        _failure(failures, "diagnostic:claim:projection_state")
    if not _allowed_string(item.get("decision"), _DECISIONS):
        _failure(failures, "diagnostic:claim:decision")
    if not _allowed_string(
        item.get("requested_classification"), _CLASSIFICATIONS
    ):
        _failure(failures, "diagnostic:claim:requested_classification")
    if not _allowed_string(
        item.get("effective_classification"), _CLASSIFICATIONS
    ):
        _failure(failures, "diagnostic:claim:effective_classification")
    if type(item.get("confirmed_fact")) is not bool:
        _failure(failures, "diagnostic:claim:confirmed_fact")
    if type(item.get("advisory")) is not bool:
        _failure(failures, "diagnostic:claim:advisory")
    warnings = item.get("warning_codes")
    if (
        type(warnings) is not list
        or any(type(value) is not str for value in warnings)
        or warnings != sorted(set(warnings))
        or any(value not in _CLAIM_WARNING_CODES for value in warnings)
    ):
        _failure(failures, "diagnostic:claim:warning_codes")
    for key in (
        "unknown_warning_count",
        "requested_evidence_count",
        "valid_evidence_count",
        "source_tool_call_count",
    ):
        if not _bounded_int(item.get(key), lower=0, upper=100):
            _failure(failures, f"diagnostic:claim:{key}")
    if not _allowed_string(
        item.get("finding_category"), _FINDING_CATEGORIES
    ):
        _failure(failures, "diagnostic:claim:finding_category")
    if not _allowed_string(
        item.get("finding_disposition"), _FINDING_DISPOSITIONS
    ):
        _failure(failures, "diagnostic:claim:finding_disposition")
    finding_unavailable = item.get("finding_category") == "unavailable"
    if finding_unavailable != (item.get("finding_disposition") == "unavailable"):
        _failure(failures, "diagnostic:claim:finding_pair")
    if state in ("missing", "invalid") and any(
        item.get(key) != expected
        for key, expected in _UNAVAILABLE_CLAIM_FIELDS.items()
    ):
        _failure(failures, "diagnostic:claim:unavailable_fallback")
    if state == "valid" and (
        item.get("decision") == "unavailable"
        or item.get("requested_classification") == "unavailable"
        or item.get("effective_classification") == "unavailable"
    ):
        _failure(failures, "diagnostic:claim:valid_projection")
    return item


def _validate_claim_diagnostics(
    check: dict[str, Any],
    *,
    failures: list[str],
) -> dict[str, Any]:
    if set(check) != {"id", "required", "passed", "observed"}:
        _failure(failures, "diagnostic:claim:check_schema")
    if check.get("id") != _CLAIM_CHECK_ID or check.get("required") is not False:
        _failure(failures, "diagnostic:claim:check_identity")
    if type(check.get("passed")) is not bool:
        _failure(failures, "diagnostic:claim:check_passed")
    observed = check.get("observed")
    if not isinstance(observed, dict) or set(observed) != _CLAIM_OBSERVED_KEYS:
        _failure(failures, "diagnostic:claim:observed_schema")
        return {"count": 0, "items": []}
    count = observed.get("count")
    items = observed.get("items")
    if not _bounded_int(count, lower=0, upper=10):
        _failure(failures, "diagnostic:claim:count")
        count = 0
    if type(items) is not list or len(items) > 10:
        _failure(failures, "diagnostic:claim:items")
        items = []
    if count != len(items):
        _failure(failures, "diagnostic:claim:count_parity")
    validated = [
        _validate_claim_item(item, ordinal=ordinal, failures=failures)
        for ordinal, item in enumerate(items, 1)
    ]
    expected_pass = bool(items) and all(
        item.get("projection_state") == "valid" for item in validated
    )
    if check.get("passed") is not expected_pass:
        _failure(failures, "diagnostic:claim:passed_parity")
    return {"count": len(items), "items": validated}


def _validate_terminal_diagnostics(
    check: dict[str, Any],
    *,
    failures: list[str],
) -> dict[str, Any]:
    if set(check) != {"id", "required", "passed", "observed"}:
        _failure(failures, "diagnostic:terminal:check_schema")
    if check.get("id") != _TERMINAL_CHECK_ID or check.get("required") is not False:
        _failure(failures, "diagnostic:terminal:check_identity")
    if type(check.get("passed")) is not bool:
        _failure(failures, "diagnostic:terminal:check_passed")
    observed = check.get("observed")
    if not isinstance(observed, dict) or set(observed) != _TERMINAL_OBSERVED_KEYS:
        _failure(failures, "diagnostic:terminal:observed_schema")
        return {
            "scan_complete": False,
            "matched": True,
            "surfaces": [],
            "categories": [],
            "match_count": 0,
            "truncated": False,
        }
    scan_complete = observed.get("scan_complete")
    matched = observed.get("matched")
    truncated = observed.get("truncated")
    if type(scan_complete) is not bool:
        _failure(failures, "diagnostic:terminal:scan_complete")
    if type(matched) is not bool:
        _failure(failures, "diagnostic:terminal:matched")
    if type(truncated) is not bool:
        _failure(failures, "diagnostic:terminal:truncated")
    if not _canonical_subset(observed.get("surfaces"), _SURFACE_ORDER):
        _failure(failures, "diagnostic:terminal:surfaces")
    if not _canonical_subset(observed.get("categories"), _CATEGORY_ORDER):
        _failure(failures, "diagnostic:terminal:categories")
    match_count = observed.get("match_count")
    if not _bounded_int(match_count, lower=0, upper=64):
        _failure(failures, "diagnostic:terminal:match_count")
        match_count = 0
    if scan_complete is False and matched is not True:
        _failure(failures, "diagnostic:terminal:overflow_parity")
    if matched is False and (
        match_count != 0
        or observed.get("surfaces") != []
        or observed.get("categories") != []
        or truncated is not False
    ):
        _failure(failures, "diagnostic:terminal:clean_parity")
    if matched is True and scan_complete is True and match_count == 0:
        _failure(failures, "diagnostic:terminal:match_parity")
    if truncated is True and match_count != 64:
        _failure(failures, "diagnostic:terminal:truncated_parity")
    if check.get("passed") is not (scan_complete is True):
        _failure(failures, "diagnostic:terminal:passed_parity")
    return {
        "scan_complete": scan_complete is True,
        "matched": matched is True,
        "surfaces": [
            value
            for value in _SURFACE_ORDER
            if type(observed.get("surfaces")) is list
            and value in observed["surfaces"]
        ],
        "categories": [
            value
            for value in _CATEGORY_ORDER
            if type(observed.get("categories")) is list
            and value in observed["categories"]
        ],
        "match_count": match_count,
        "truncated": truncated is True,
    }


def _validate_completed_diagnostics(
    scenario: dict[str, Any],
    *,
    failures: list[str],
) -> dict[str, Any]:
    checks = scenario.get("checks")
    if type(checks) is not list:
        _failure(failures, "diagnostic:checks")
        checks = []
    ids = [item.get("id") for item in checks if isinstance(item, dict)]
    if any(type(item) is not str for item in ids):
        _failure(failures, "diagnostic:check_id_type")
    elif len(ids) != len(set(ids)):
        _failure(failures, "diagnostic:check_id_duplicate")
    claim_check = _exact_check(checks, _CLAIM_CHECK_ID, failures=failures)
    terminal_check = _exact_check(checks, _TERMINAL_CHECK_ID, failures=failures)
    required_check = _exact_check(checks, _TERMINAL_REQUIRED_ID, failures=failures)
    claim = _validate_claim_diagnostics(claim_check, failures=failures)
    terminal = _validate_terminal_diagnostics(terminal_check, failures=failures)
    if set(required_check) != {"id", "required", "passed"}:
        _failure(failures, "diagnostic:terminal_required:schema")
    if (
        required_check.get("id") != _TERMINAL_REQUIRED_ID
        or required_check.get("required") is not True
        or type(required_check.get("passed")) is not bool
    ):
        _failure(failures, "diagnostic:terminal_required:identity")
    expected_required = (
        terminal.get("scan_complete") is True
        and terminal.get("matched") is False
    )
    if required_check.get("passed") is not expected_required:
        _failure(failures, "diagnostic:terminal_required:passed_parity")
    failed_required = [
        item.get("id")
        for item in checks
        if isinstance(item, dict)
        and item.get("required") is True
        and item.get("passed") is False
    ]
    if scenario.get("failure_codes") != failed_required:
        _failure(failures, "diagnostic:failure_code_parity")
    return {"claim": claim, "terminal": terminal}


def _validate_non_semantic_diagnostics(
    scenario: dict[str, Any],
    *,
    failures: list[str],
) -> None:
    checks = scenario.get("checks")
    if checks is None:
        return
    if type(checks) is not list:
        _failure(failures, "diagnostic:non_semantic_checks")
        return
    if any(
        isinstance(item, dict)
        and type(item.get("id")) is str
        and item.get("id") in (_CLAIM_CHECK_ID, _TERMINAL_CHECK_ID)
        for item in checks
    ):
        _failure(failures, "diagnostic:non_semantic_spoof")


def validate_diagnostics_aware_live_quality(
    payload: dict[str, Any],
    *,
    exit_code: int,
) -> dict[str, Any]:
    base = _validate_event_handoff_live_quality(payload, exit_code=exit_code)
    base_failures = list(base.get("failure_reasons", []))
    diagnostic_failures: list[str] = []
    scenarios = payload.get("scenarios")
    scenario = (
        scenarios[0]
        if isinstance(scenarios, list)
        and len(scenarios) == 1
        and isinstance(scenarios[0], dict)
        else {}
    )
    candidate_status = base.get("candidate_status")
    diagnostics = {
        "claim": {"count": 0, "items": []},
        "terminal": {
            "scan_complete": False,
            "matched": False,
            "surfaces": [],
            "categories": [],
            "match_count": 0,
            "truncated": False,
        },
    }
    if candidate_status in _SEMANTIC_STATUSES:
        diagnostics = _validate_completed_diagnostics(
            scenario, failures=diagnostic_failures
        )
        diagnostics_contract_status = (
            "pass" if not diagnostic_failures else "fail"
        )
    else:
        _validate_non_semantic_diagnostics(
            scenario, failures=diagnostic_failures
        )
        diagnostics_contract_status = (
            "not_applicable" if not diagnostic_failures else "fail"
        )
    failures = sorted(set([*base_failures, *diagnostic_failures]))
    claim_items = diagnostics["claim"]["items"]
    terminal = diagnostics["terminal"]
    summary = dict(base)
    summary.update(
        {
            "schema_version": _SUMMARY_SCHEMA,
            "status": "pass" if not failures else "fail",
            "diagnostics_contract_status": diagnostics_contract_status,
            "claim_diagnostic_item_count": len(claim_items),
            "claim_diagnostic_valid_count": sum(
                item.get("projection_state") == "valid" for item in claim_items
            ),
            "claim_diagnostic_rejected_count": sum(
                item.get("decision") == "rejected" for item in claim_items
            ),
            "claim_diagnostic_unknown_warning_count": sum(
                item.get("unknown_warning_count", 0)
                if type(item.get("unknown_warning_count")) is int
                else 0
                for item in claim_items
            ),
            "terminal_diagnostic_scan_complete": terminal.get(
                "scan_complete"
            )
            is True,
            "terminal_diagnostic_matched": terminal.get("matched") is True,
            "terminal_diagnostic_surfaces": list(
                terminal.get("surfaces", [])
                if type(terminal.get("surfaces")) is list
                else []
            ),
            "terminal_diagnostic_categories": list(
                terminal.get("categories", [])
                if type(terminal.get("categories")) is list
                else []
            ),
            "terminal_diagnostic_match_count": (
                terminal.get("match_count")
                if _bounded_int(terminal.get("match_count"), lower=0, upper=64)
                else 0
            ),
            "terminal_diagnostic_truncated": terminal.get("truncated")
            is True,
            "failure_reasons": failures,
        }
    )
    return summary


def finalize(*, evidence_dir: Path, package_dir: Path) -> dict[str, Any]:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    live_path = evidence_dir / "live-quality.json"
    health_path = evidence_dir / "health-post-live.json"
    hygiene_path = evidence_dir / "post-live-hygiene.json"
    manifest_path = evidence_dir / "manifest-post-live.txt"
    component_path = evidence_dir / "component-verifier-post-live.json"
    exit_path = evidence_dir / "live-exit-code.txt"

    live = _read_json(live_path)
    health = _health_summary(_read_json(health_path))
    hygiene = _hygiene_summary(_read_json(hygiene_path), package_dir)
    manifest = _manifest_summary(manifest_path)
    component = _component_summary(_read_json(component_path))
    exit_summary = _write_exit_summary(exit_path)
    secret_values = get_minimax_api_key_values(config_dir=package_dir / "config")
    if not secret_values:
        raise LiveEvidenceFinalizeError("configured_secret_missing")
    live_summary = validate_diagnostics_aware_live_quality(
        live, exit_code=exit_summary["exit_code"]
    )

    summaries = {
        "live-quality-summary.json": live_summary,
        "health-summary.json": health,
        "hygiene-summary.json": hygiene,
        "manifest-summary.json": manifest,
        "component-summary.json": component,
        "exit-summary.json": exit_summary,
    }
    for name, value in summaries.items():
        _write_json(evidence_dir / name, value)

    bounded_names = ["live-quality.json", *summaries]
    scan_failures: list[str] = []
    for name in bounded_names:
        try:
            path = evidence_dir / name
            scan_failures.extend(
                f"{name}:{reason}"
                for reason in _scan_json(path, secret_values=secret_values)
            )
            if _contains_additional_raw_marker(_read_json(path)):
                scan_failures.append(f"{name}:raw_marker")
        except LiveEvidenceFinalizeError as exc:
            scan_failures.append(str(exc))
    scan = {
        "schema_version": _SCAN_SCHEMA,
        "status": "pass" if not scan_failures else "fail",
        "secret_scan_passed": not scan_failures,
        "checked_artifacts": bounded_names,
        "component_raw_not_indexed": True,
        "failure_reasons": sorted(set(scan_failures)),
    }
    _write_json(evidence_dir / "artifact-scan.json", scan)

    all_pass = (
        live_summary["status"] == "pass"
        and live_summary["provider_called"] is True
        and health["status"] == "pass"
        and hygiene["execution_state"] == "clean_package"
        and manifest["status"] == "pass"
        and component["status"] == "pass"
        and exit_summary["exit_code"]
        == _EXIT_CODES[live_summary["candidate_status"]]
        and scan["status"] == "pass"
    )
    index = {
        "schema_version": _INDEX_SCHEMA,
        "execution_scope": (
            "single synthetic MiniMax Findings-first diagnostics-aware candidate"
        ),
        "candidate_status": live_summary["candidate_status"],
        "provider_called": live_summary["provider_called"],
        "semantic_evaluation": live_summary["semantic_evaluation"],
        "transport_status": live_summary["transport_status"],
        "runtime_event_observation_state": live_summary[
            "runtime_event_observation_state"
        ],
        "runtime_closure_reason": live_summary["runtime_closure_reason"],
        "diagnostics_contract_status": live_summary[
            "diagnostics_contract_status"
        ],
        "claim_diagnostic_item_count": live_summary[
            "claim_diagnostic_item_count"
        ],
        "terminal_diagnostic_matched": live_summary[
            "terminal_diagnostic_matched"
        ],
        "terminal_diagnostic_categories": live_summary[
            "terminal_diagnostic_categories"
        ],
        "secret_scan_passed": scan["secret_scan_passed"],
        "component_raw_not_indexed": True,
        "status": "pass" if all_pass else "fail",
        "items": _index_items(
            evidence_dir, bounded_names + ["artifact-scan.json"]
        ),
    }
    _write_json(evidence_dir / "evidence-index.json", index)
    return index


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--package-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        index = finalize(
            evidence_dir=args.evidence_dir,
            package_dir=args.package_dir,
        )
    except LiveEvidenceFinalizeError as exc:
        print(f"diagnostics_aware_evidence_status=fail:{exc}")
        return 2
    print(f"diagnostics_aware_evidence_status={index['status']}")
    print(f"diagnostics_aware_evidence_items={len(index['items'])}")
    return 0 if index["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
