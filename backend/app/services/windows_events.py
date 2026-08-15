from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
from ipaddress import ip_address
import json
from pathlib import Path
from typing import Any
from unicodedata import category as unicode_category

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.bounded_text import read_bounded_utf8_lines
from app.services.case_read import CaseReadNotFound, list_evidence
from app.services.cases import safe_case_dir
from app.services.importers import detect_format, load_text


WINDOWS_EVENT_PARSER_NAME = "windows_event_export_v1"
DEFAULT_MAX_EVENTS = 500
ABSOLUTE_MAX_EVENTS = 5000
MAX_EVENT_EVIDENCE_BYTES = 10 * 1024 * 1024
EVENT_LIST_KEYS = ("events", "Events", "records", "Records")
WINDOWS_EVENT_SOURCE_TYPE = "windows_event_log"
MAX_RUNTIME_EVIDENCE = 8
MAX_RUNTIME_EVENT_ID_HINTS = 32
MAX_RUNTIME_BYTES_PER_EVIDENCE = 2 * 1024 * 1024
MAX_RUNTIME_LINES_PER_EVIDENCE = 5000
MAX_RUNTIME_RECORDS_PER_EVIDENCE = 5000

_SECURITY_EVENT_CATEGORIES = {
    4624: ("authentication_success", "info"),
    4625: ("authentication_failure", "medium"),
    4688: ("process_creation", "info"),
    4697: ("service_install", "medium"),
    4698: ("scheduled_task_created", "medium"),
    4720: ("account_created", "medium"),
    1102: ("audit_log_cleared", "high"),
    4719: ("audit_policy_changed", "medium"),
}

_AUTHENTICATION_EVENT_CATEGORIES = {
    4624: "authentication_success",
    4625: "authentication_failure",
}
_AUTHENTICATION_FIELD_ORDER = (
    "target_user",
    "target_domain",
    "logon_type",
    "source_ip",
    "source_port",
    "workstation_name",
    "authentication_package",
    "status",
    "sub_status",
)
_AUTHENTICATION_FIELD_ALIASES = {
    "target_user": ("TargetUserName", "target_user_name", "target_username"),
    "target_domain": (
        "TargetDomainName",
        "target_domain_name",
        "target_domain",
    ),
    "logon_type": ("LogonType", "logon_type"),
    "source_ip": (
        "IpAddress",
        "SourceNetworkAddress",
        "source_ip",
        "ip_address",
    ),
    "source_port": ("IpPort", "SourcePort", "source_port", "ip_port"),
    "workstation_name": ("WorkstationName", "workstation_name"),
    "authentication_package": (
        "AuthenticationPackageName",
        "authentication_package_name",
        "authentication_package",
    ),
    "status": ("Status", "status"),
    "sub_status": ("SubStatus", "Substatus", "sub_status", "substatus"),
}
_AUTHENTICATION_TEXT_LIMITS = {
    "target_user": 256,
    "target_domain": 256,
    "workstation_name": 256,
    "authentication_package": 128,
}
_LOGON_TYPE_LABELS = {
    2: "interactive",
    3: "network",
    4: "batch",
    5: "service",
    7: "unlock",
    8: "network_cleartext",
    9: "new_credentials",
    10: "remote_interactive",
    11: "cached_interactive",
    12: "cached_remote_interactive",
    13: "cached_unlock",
}
_AUTHENTICATION_STATUS_SEMANTICS = {
    "0xC000005E": "no_logon_servers_available",
    "0xC0000064": "bad_user_account",
    "0xC000006A": "bad_password",
    "0xC000006D": "bad_username_or_authentication_information",
    "0xC000006F": "outside_authorized_hours",
    "0xC0000070": "unauthorized_workstation",
    "0xC0000072": "account_disabled",
    "0xC000015B": "logon_type_not_granted",
    "0xC0000192": "netlogon_not_started",
    "0xC0000193": "account_expired",
    "0xC0000234": "account_locked_out",
    "0xC0000413": "authentication_firewall_blocked",
}
_AUTHENTICATION_FAILURE_BURST_SCHEMA = (
    "traceusb.windows_authentication_failure_bursts.v1"
)
_AUTHENTICATION_FAILURE_BURST_WINDOW_SECONDS = 300
_AUTHENTICATION_FAILURE_BURST_MINIMUM_EVENT_COUNT = 3
_AUTHENTICATION_FAILURE_BURST_MAX_CANDIDATES = 32
_AUTHENTICATION_FAILURE_BURST_MAX_SUPPORTING_IDS = 16
_AUTHENTICATION_TRANSITION_SCHEMA = (
    "traceusb.windows_authentication_failure_then_success_candidates.v1"
)
_AUTHENTICATION_TRANSITION_LOOKBACK_SECONDS = 300
_AUTHENTICATION_TRANSITION_MINIMUM_FAILURE_COUNT = 3
_AUTHENTICATION_TRANSITION_MAX_CANDIDATES = 32
_AUTHENTICATION_TRANSITION_MAX_SUPPORTING_IDS = 16
_NATIVE_EVENT_DATA_EXTRACTION_STATUSES = {
    "extracted",
    "missing",
    "failed",
}


class WindowsEventParseError(ValueError):
    """Raised when Windows event evidence cannot be parsed."""


class WindowsEventEvidenceNotFound(FileNotFoundError):
    """Raised when case or Evidence records cannot be found."""


def parse_windows_event_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
    *,
    max_events: int = DEFAULT_MAX_EVENTS,
    preview: bool = False,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise WindowsEventEvidenceNotFound(f"Case not found: {case_id}")

    evidence = _find_evidence(runtime, case_id, evidence_id)
    source_path = Path(str(evidence["stored_abs_path"]))
    if not source_path.is_file():
        raise WindowsEventEvidenceNotFound(f"Evidence file not found: {evidence_id}")
    if source_path.stat().st_size > MAX_EVENT_EVIDENCE_BYTES:
        raise WindowsEventParseError(
            "Windows event evidence exceeds parser limit of "
            f"{MAX_EVENT_EVIDENCE_BYTES} bytes."
        )

    rows = _load_event_rows(source_path, load_text(source_path))
    normalized = normalize_windows_event_rows(
        rows,
        case_id=case_id,
        evidence_id=evidence_id,
        max_events=max_events,
    )
    normalized["source_sha256"] = str(evidence["sha256"])
    normalized["source_rel_path"] = str(evidence["stored_rel_path"])
    normalized["source_abs_path"] = str(evidence["stored_abs_path"])
    normalized["status"] = _status_for_counts(
        normalized["event_count"], normalized["skipped_count"]
    )

    if preview:
        normalized["abs_path"] = ""
        normalized["rel_path"] = ""
        normalized["sha256"] = ""
        normalized["audit"] = {"action_type": "", "audit_id": None}
        return normalized

    artifact = _write_derived_artifact(
        runtime=runtime,
        case_dir=case_dir,
        evidence_id=evidence_id,
        payload=normalized,
    )
    normalized.update(artifact)
    audit_id = append_audit_event(
        case_dir,
        "windows_events.parsed",
        {
            "case_id": case_id,
            "evidence_id": evidence_id,
            "event_count": normalized["event_count"],
            "skipped_count": normalized["skipped_count"],
            "truncated": normalized["truncated"],
            "parser_name": WINDOWS_EVENT_PARSER_NAME,
            "source_sha256": normalized["source_sha256"],
            "abs_path": normalized["abs_path"],
            "rel_path": normalized["rel_path"],
            "sha256": normalized["sha256"],
        },
    )
    normalized["audit"] = {
        "action_type": "windows_events.parsed",
        "audit_id": audit_id,
    }
    return normalized


def analyze_windows_events_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_ids: tuple[str, ...],
    event_id_hints: tuple[int, ...] = (),
) -> dict[str, Any]:
    if not evidence_ids or len(evidence_ids) > MAX_RUNTIME_EVIDENCE:
        raise WindowsEventParseError(
            "evidence_ids must contain between 1 and 8 items"
        )
    if len(evidence_ids) != len(set(evidence_ids)):
        raise WindowsEventParseError("evidence_ids must be unique")
    if len(event_id_hints) > MAX_RUNTIME_EVENT_ID_HINTS:
        raise WindowsEventParseError(
            "event_id_hints must contain at most 32 items"
        )
    if len(event_id_hints) != len(set(event_id_hints)):
        raise WindowsEventParseError("event_id_hints must be unique")
    if any(
        type(event_id) is not int or event_id < 0 or event_id > 65535
        for event_id in event_id_hints
    ):
        raise WindowsEventParseError(
            "event_id_hints must contain integers between 0 and 65535"
        )

    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise WindowsEventEvidenceNotFound(f"Case not found: {case_id}")
    selected = _scoped_windows_event_evidence(runtime, case_id, evidence_ids)

    records: list[dict[str, Any]] = []
    coverage: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    for evidence in selected:
        evidence_id = str(evidence.get("evidence_id") or "")
        source_path = Path(str(evidence.get("stored_abs_path") or ""))
        if not source_path.is_file():
            raise WindowsEventEvidenceNotFound(
                f"Evidence file not found: {evidence_id}"
            )
        if source_path.suffix.lower() == ".evtx":
            raise WindowsEventParseError(
                "native EVTX is not accepted by the read-only Runtime analyzer"
            )
        bounded = read_bounded_utf8_lines(
            source_path,
            max_bytes=MAX_RUNTIME_BYTES_PER_EVIDENCE,
            max_lines=MAX_RUNTIME_LINES_PER_EVIDENCE,
        )
        text = "\n".join(bounded.lines)
        limitations = list(bounded.limitations)
        detected_format = detect_format(source_path, text)
        parser_status = "parsed"
        rows: list[Any] = []
        if detected_format not in {"json", "csv"}:
            parser_status = "blocked"
            limitations.append("unsupported_text_format")
            blockers.append(
                _scoped_event_blocker(
                    "unsupported_windows_event_format",
                    [evidence_id],
                )
            )
        else:
            try:
                rows = _load_event_rows(source_path, text)
            except (UnicodeDecodeError, json.JSONDecodeError, WindowsEventParseError):
                parser_status = "blocked"
                limitations.append("parser_failed")
                blockers.append(
                    _scoped_event_blocker(
                        "windows_event_parse_failed",
                        [evidence_id],
                    )
                )

        record_truncated = len(rows) > MAX_RUNTIME_RECORDS_PER_EVIDENCE
        if record_truncated:
            limitations.append("record_limit_reached")
        retained = rows[:MAX_RUNTIME_RECORDS_PER_EVIDENCE]
        parsed_count = 0
        skipped_count = 0
        authentication_event_count = 0
        structured_authentication_event_count = 0
        structured_authentication_missing_count = 0
        structured_authentication_invalid_field_count = 0
        structured_authentication_ambiguous_field_count = 0
        if parser_status == "parsed":
            for record_index, row in enumerate(retained, start=1):
                normalized = _normalize_event_row(
                    row,
                    case_id,
                    evidence_id,
                    record_index,
                )
                if normalized is None:
                    skipped_count += 1
                    continue
                structured_authentication = _scoped_structured_authentication(
                    row,
                    normalized,
                )
                if structured_authentication is not None:
                    authentication_event_count += 1
                    present_fields = structured_authentication["present_fields"]
                    if present_fields:
                        structured_authentication_event_count += 1
                    else:
                        structured_authentication_missing_count += 1
                    structured_authentication_invalid_field_count += len(
                        structured_authentication["invalid_fields"]
                    )
                    structured_authentication_ambiguous_field_count += len(
                        structured_authentication["ambiguous_fields"]
                    )
                records.append(
                    _scoped_event_record(
                        normalized,
                        record_index=record_index,
                        structured_authentication=structured_authentication,
                    )
                )
                parsed_count += 1
            if skipped_count:
                limitations.append("records_skipped")
            if not retained or not parsed_count:
                parser_status = "empty"
                blockers.append(
                    _scoped_event_blocker(
                        "empty_windows_event_evidence",
                        [evidence_id],
                        severity="info",
                    )
                )
        coverage.append(
            {
                "evidence_id": evidence_id,
                "source_type": WINDOWS_EVENT_SOURCE_TYPE,
                "format": detected_format,
                "byte_size": bounded.byte_size,
                "bytes_read": bounded.bytes_read,
                "byte_truncated": bounded.byte_truncated,
                "lines_scanned": len(bounded.lines),
                "line_truncated": bounded.line_truncated,
                "parsed_record_count": parsed_count,
                "skipped_record_count": skipped_count,
                "record_truncated": record_truncated,
                "parser_status": parser_status,
                "authentication_event_count": authentication_event_count,
                "structured_authentication_event_count": (
                    structured_authentication_event_count
                ),
                "structured_authentication_missing_count": (
                    structured_authentication_missing_count
                ),
                "structured_authentication_invalid_field_count": (
                    structured_authentication_invalid_field_count
                ),
                "structured_authentication_ambiguous_field_count": (
                    structured_authentication_ambiguous_field_count
                ),
                "scan_complete": (
                    bounded.scan_complete
                    and not record_truncated
                    and not skipped_count
                    and parser_status != "blocked"
                ),
                "limitations": limitations,
            }
        )

    query_matches = _scoped_event_query_matches(records, event_id_hints)
    security_observations = [
        observation
        for record in records
        if (observation := _scoped_security_event_observation(record)) is not None
    ]
    authentication_observations = [
        observation
        for record in records
        if (
            observation := _scoped_authentication_observation(record)
        )
        is not None
    ]
    source_authentication_observations_complete = bool(coverage) and all(
        item["scan_complete"] for item in coverage
    )
    authentication_failure_burst_analysis = (
        _authentication_failure_burst_analysis(
            authentication_observations,
            source_observations_complete=(
                source_authentication_observations_complete
            ),
        )
    )
    authentication_failure_then_success_analysis = (
        _authentication_failure_then_success_analysis(
            authentication_observations,
            source_observations_complete=(
                source_authentication_observations_complete
            ),
        )
    )
    if records and event_id_hints and not query_matches:
        blockers.append(
            _scoped_event_blocker(
                "no_event_id_match",
                [item["evidence_id"] for item in coverage],
                severity="info",
            )
        )
    return {
        "case_id": case_id,
        "requested_evidence_ids": list(evidence_ids),
        "consumed_evidence_ids": [item["evidence_id"] for item in coverage],
        "event_id_hints": list(event_id_hints),
        "coverage": coverage,
        "query_matches": query_matches,
        "security_observations": security_observations,
        "authentication_observations": authentication_observations,
        "authentication_failure_burst_analysis": (
            authentication_failure_burst_analysis
        ),
        "authentication_failure_then_success_analysis": (
            authentication_failure_then_success_analysis
        ),
        "blockers": blockers,
        "summary": {
            "input_evidence_count": len(selected),
            "parsed_record_count": len(records),
            "query_match_count": len(query_matches),
            "security_observation_count": len(security_observations),
            "authentication_observation_count": len(
                authentication_observations
            ),
            "authentication_failure_burst_candidate_count": (
                authentication_failure_burst_analysis["candidate_count"]
            ),
            "authentication_failure_then_success_candidate_count": (
                authentication_failure_then_success_analysis["candidate_count"]
            ),
            "blocker_count": len(blockers),
        },
    }


def analyze_windows_event_authentication_rows(
    rows: list[Any],
    *,
    case_id: str,
    evidence_id: str,
    max_events: int = DEFAULT_MAX_EVENTS,
) -> dict[str, Any]:
    """Project closed authentication fields from fixed native EVTX rows."""

    safe_max_events = _normalize_max_events(max_events)
    retained = rows[:safe_max_events]
    truncated = len(rows) > safe_max_events
    skipped_count = 0
    observations: list[dict[str, Any]] = []
    structured_event_count = 0
    structured_missing_count = 0
    invalid_field_count = 0
    ambiguous_field_count = 0
    extraction_status_counts = {
        "extracted": 0,
        "missing": 0,
        "failed": 0,
        "unreported": 0,
    }
    limitations: list[str] = []

    for record_index, row in enumerate(retained, start=1):
        normalized = _normalize_event_row(
            row,
            case_id,
            evidence_id,
            record_index,
        )
        if normalized is None:
            skipped_count += 1
            continue
        structured = _scoped_structured_authentication(row, normalized)
        if structured is None:
            continue

        raw_status = (
            row.get("EventDataExtractionStatus")
            if isinstance(row, dict)
            else None
        )
        extraction_status = (
            raw_status
            if isinstance(raw_status, str)
            and raw_status in _NATIVE_EVENT_DATA_EXTRACTION_STATUSES
            else "unreported"
        )
        extraction_status_counts[extraction_status] += 1
        if extraction_status != "extracted":
            structured = {
                "details": {},
                "present_fields": [],
                "invalid_fields": [],
                "ambiguous_fields": [],
            }

        if structured["present_fields"]:
            structured_event_count += 1
        else:
            structured_missing_count += 1
        invalid_field_count += len(structured["invalid_fields"])
        ambiguous_field_count += len(structured["ambiguous_fields"])
        record = _scoped_event_record(
            normalized,
            record_index=record_index,
            structured_authentication=structured,
        )
        observation = _scoped_authentication_observation(record)
        if observation is not None:
            observations.append(observation)

    if truncated:
        limitations.append("event_parse_truncated_by_limit")
    if skipped_count:
        limitations.append("event_rows_skipped")
    if extraction_status_counts["failed"]:
        limitations.append("event_data_extraction_failed")
    if extraction_status_counts["unreported"]:
        limitations.append("event_data_extraction_status_unreported")
    scan_complete = (
        not truncated
        and skipped_count == 0
        and extraction_status_counts["failed"] == 0
        and extraction_status_counts["unreported"] == 0
    )
    authentication_failure_burst_analysis = (
        _authentication_failure_burst_analysis(
            observations,
            source_observations_complete=scan_complete,
        )
    )
    authentication_failure_then_success_analysis = (
        _authentication_failure_then_success_analysis(
            observations,
            source_observations_complete=scan_complete,
        )
    )
    return {
        "schema_version": "traceusb.windows_evtx_authentication_projection.v4",
        "candidate_event_count": len(observations),
        "structured_event_count": structured_event_count,
        "structured_missing_count": structured_missing_count,
        "invalid_field_count": invalid_field_count,
        "ambiguous_field_count": ambiguous_field_count,
        "skipped_record_count": skipped_count,
        "truncated": truncated,
        "extraction_status_counts": extraction_status_counts,
        "authentication_observations": observations,
        "authentication_failure_burst_analysis": (
            authentication_failure_burst_analysis
        ),
        "authentication_failure_then_success_analysis": (
            authentication_failure_then_success_analysis
        ),
        "scan_complete": scan_complete,
        "limitations": limitations,
        "message_not_parsed_for_authentication": True,
        "raw_xml_not_returned": True,
        "confirmed_fact": False,
    }


def normalize_windows_event_rows(
    rows: list[Any],
    *,
    case_id: str,
    evidence_id: str,
    max_events: int = DEFAULT_MAX_EVENTS,
) -> dict[str, Any]:
    safe_max_events = _normalize_max_events(max_events)
    events: list[dict[str, Any]] = []
    warnings: list[str] = []
    skipped_count = 0
    truncated = len(rows) > safe_max_events

    for source_index, row in enumerate(rows[:safe_max_events], start=1):
        event = _normalize_event_row(row, case_id, evidence_id, source_index)
        if event is None:
            skipped_count += 1
            warnings.append(f"event_row_skipped:{source_index}")
            continue
        events.append(event)

    if truncated:
        warnings.append("event_parse_truncated_by_limit")

    return {
        "case_id": case_id,
        "evidence_id": evidence_id,
        "parser_name": WINDOWS_EVENT_PARSER_NAME,
        "parsed_at": datetime.now(timezone.utc).isoformat(),
        "event_count": len(events),
        "skipped_count": skipped_count,
        "truncated": truncated,
        "warnings": warnings,
        "events": events,
    }


def _scoped_windows_event_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_ids: tuple[str, ...],
) -> list[dict[str, Any]]:
    try:
        evidence_items = list_evidence(runtime, case_id)
    except CaseReadNotFound as exc:
        raise WindowsEventEvidenceNotFound(str(exc)) from exc
    by_id = {
        str(item.get("evidence_id") or ""): item
        for item in evidence_items
    }
    selected: list[dict[str, Any]] = []
    for evidence_id in evidence_ids:
        item = by_id.get(evidence_id)
        if item is None:
            raise WindowsEventEvidenceNotFound(
                f"Evidence not found in case: {evidence_id}"
            )
        if item.get("source_type") != WINDOWS_EVENT_SOURCE_TYPE:
            raise WindowsEventParseError(
                "Runtime Windows event analysis requires windows_event_log Evidence"
            )
        selected.append(item)
    return selected


def _scoped_event_record(
    event: dict[str, Any],
    *,
    record_index: int,
    structured_authentication: dict[str, Any] | None = None,
) -> dict[str, Any]:
    evidence_id = str(event.get("evidence_id") or "")
    event_id = event.get("event_id")
    event_time = event.get("event_time")
    channel = str(event.get("channel") or "")
    provider = str(event.get("provider") or "")
    computer = str(event.get("computer") or "")
    level = str(event.get("level") or "")
    return {
        "evidence_id": evidence_id,
        "record_index": record_index,
        "record_uid": _scoped_event_stable_id(
            "WEREC",
            evidence_id,
            str(record_index),
            str(event_id if event_id is not None else ""),
            str(event_time or ""),
            channel,
            provider,
            computer,
        ),
        "event_time": event_time,
        "time_uncertain": event.get("time_uncertain") is True,
        "event_id": event_id if type(event_id) is int else None,
        "channel": channel,
        "provider": provider,
        "computer": computer,
        "level": level,
        "structured_authentication": structured_authentication,
    }


def _scoped_event_query_matches(
    records: list[dict[str, Any]],
    event_id_hints: tuple[int, ...],
) -> list[dict[str, Any]]:
    hints = set(event_id_hints)
    return [
        {
            "match_id": _scoped_event_stable_id(
                "WEMATCH",
                str(record["record_uid"]),
                str(record["event_id"]),
            ),
            "event_id": record["event_id"],
            "observed_exact": True,
            "event_id_is_query_hint": True,
            "evidence_refs": [record["evidence_id"]],
            "record_anchor": _scoped_event_anchor(record),
            "advisory": True,
            "confirmed_fact": False,
        }
        for record in records
        if record["event_id"] in hints
    ]


def _scoped_security_event_observation(
    record: dict[str, Any],
) -> dict[str, Any] | None:
    event_id = record.get("event_id")
    context = _scoped_event_context(record)
    category: str | None = None
    severity = "info"
    if event_id in _SECURITY_EVENT_CATEGORIES and context == "security_auditing":
        category, severity = _SECURITY_EVENT_CATEGORIES[event_id]
    elif event_id == 7045 and context == "service_control_manager":
        category, severity = "service_install", "medium"
    elif event_id == 4104 and context == "powershell":
        category, severity = "powershell_script_block", "medium"
    if category is None:
        return None
    return {
        "observation_id": _scoped_event_stable_id(
            "WEOBS",
            str(record["record_uid"]),
            category,
        ),
        "category": category,
        "severity": severity,
        "classification_basis": [
            f"event_id:{event_id}",
            f"context:{context}",
        ],
        "evidence_refs": [record["evidence_id"]],
        "record_anchor": _scoped_event_anchor(record),
        "advisory": True,
        "confirmed_fact": False,
    }


def _scoped_authentication_observation(
    record: dict[str, Any],
) -> dict[str, Any] | None:
    event_id = record.get("event_id")
    category = _AUTHENTICATION_EVENT_CATEGORIES.get(event_id)
    structured = record.get("structured_authentication")
    if (
        category is None
        or _scoped_event_context(record) != "security_auditing"
        or not isinstance(structured, dict)
    ):
        return None
    details = structured.get("details")
    if not isinstance(details, dict):
        details = {}
    return {
        "observation_id": _scoped_event_stable_id(
            "WEAUTH",
            str(record["record_uid"]),
            category,
        ),
        "category": category,
        "evidence_refs": [record["evidence_id"]],
        "record_anchor": _scoped_event_anchor(record),
        "details": details,
        "present_fields": list(structured.get("present_fields") or []),
        "invalid_fields": list(structured.get("invalid_fields") or []),
        "ambiguous_fields": list(structured.get("ambiguous_fields") or []),
        "advisory": True,
        "confirmed_fact": False,
    }


def _scoped_structured_authentication(
    row: Any,
    normalized_event: dict[str, Any],
) -> dict[str, Any] | None:
    event_id = normalized_event.get("event_id")
    if (
        not isinstance(row, dict)
        or event_id not in _AUTHENTICATION_EVENT_CATEGORIES
        or _scoped_event_context(normalized_event) != "security_auditing"
    ):
        return None

    sources: list[dict[str, Any]] = [row]
    for key in ("EventData", "event_data"):
        nested = row.get(key)
        if isinstance(nested, dict):
            sources.append(nested)

    details: dict[str, Any] = {}
    invalid_fields: set[str] = set()
    ambiguous_fields: set[str] = set()
    for field_name in _AUTHENTICATION_FIELD_ORDER:
        if event_id != 4625 and field_name in {"status", "sub_status"}:
            continue
        aliases = set(_AUTHENTICATION_FIELD_ALIASES[field_name])
        raw_values = [
            raw_value
            for source in sources
            for raw_key, raw_value in source.items()
            if isinstance(raw_key, str) and raw_key in aliases
        ]
        normalized_values: list[Any] = []
        field_invalid = False
        for raw_value in raw_values:
            status, normalized_value = _normalize_authentication_field(
                field_name,
                raw_value,
            )
            if status == "invalid":
                field_invalid = True
            elif status == "value":
                normalized_values.append(normalized_value)
        if field_invalid:
            invalid_fields.add(field_name)
            continue
        distinct_values = []
        for normalized_value in normalized_values:
            if normalized_value not in distinct_values:
                distinct_values.append(normalized_value)
        if len(distinct_values) > 1:
            ambiguous_fields.add(field_name)
            continue
        if distinct_values:
            details[field_name] = distinct_values[0]

    logon_type = details.get("logon_type")
    if type(logon_type) is int:
        details["logon_type_label"] = _logon_type_label(logon_type)
    if event_id == 4625:
        for field_name in ("status", "sub_status"):
            status_code = details.get(field_name)
            if isinstance(status_code, str):
                details[f"{field_name}_semantic"] = (
                    _authentication_status_semantic(field_name, status_code)
                )
    present_fields = [
        field_name
        for field_name in _AUTHENTICATION_FIELD_ORDER
        if field_name in details
    ]
    return {
        "details": details,
        "present_fields": present_fields,
        "invalid_fields": [
            field_name
            for field_name in _AUTHENTICATION_FIELD_ORDER
            if field_name in invalid_fields
        ],
        "ambiguous_fields": [
            field_name
            for field_name in _AUTHENTICATION_FIELD_ORDER
            if field_name in ambiguous_fields
        ],
    }


def _normalize_authentication_field(
    field_name: str,
    raw_value: Any,
) -> tuple[str, Any | None]:
    if raw_value is None:
        return "missing", None
    if isinstance(raw_value, str) and raw_value.strip() in {"", "-"}:
        return "missing", None
    if field_name in _AUTHENTICATION_TEXT_LIMITS:
        if not isinstance(raw_value, str):
            return "invalid", None
        value = raw_value.strip()
        if (
            len(value) > _AUTHENTICATION_TEXT_LIMITS[field_name]
            or any(unicode_category(character) == "Cc" for character in value)
        ):
            return "invalid", None
        return "value", value
    if field_name == "source_ip":
        if not isinstance(raw_value, str):
            return "invalid", None
        value = raw_value.strip()
        if not value or len(value) > 64 or "%" in value:
            return "invalid", None
        try:
            return "value", str(ip_address(value))
        except ValueError:
            return "invalid", None
    if field_name == "logon_type":
        value = _parse_bounded_decimal(raw_value, maximum=255)
        return ("value", value) if value is not None else ("invalid", None)
    if field_name == "source_port":
        value = _parse_bounded_decimal(raw_value, maximum=65535)
        return ("value", value) if value is not None else ("invalid", None)
    if field_name in {"status", "sub_status"}:
        value = _normalize_uint32_status(raw_value)
        return ("value", value) if value is not None else ("invalid", None)
    return "invalid", None


def _authentication_status_semantic(field_name: str, status_code: str) -> str:
    if field_name == "sub_status" and status_code == "0x00000000":
        return "no_additional_status"
    return _AUTHENTICATION_STATUS_SEMANTICS.get(status_code, "unknown")


def _authentication_failure_burst_analysis(
    observations: list[Any],
    *,
    source_observations_complete: bool,
) -> dict[str, Any]:
    failure_observation_count = 0
    eligible_observation_count = 0
    invalid_observation_count = 0
    duplicate_observation_id_count = 0
    time_unusable_observation_count = 0
    group_key_missing_observation_count = 0
    seen_observation_ids: set[str] = set()
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

    for observation in observations:
        if not isinstance(observation, dict):
            invalid_observation_count += 1
            continue
        if observation.get("category") != "authentication_failure":
            continue
        failure_observation_count += 1
        observation_id = observation.get("observation_id")
        anchor = observation.get("record_anchor")
        if (
            not isinstance(observation_id, str)
            or not observation_id
            or not isinstance(anchor, dict)
        ):
            invalid_observation_count += 1
            continue
        if observation_id in seen_observation_ids:
            duplicate_observation_id_count += 1
            continue
        seen_observation_ids.add(observation_id)
        event_time = _authentication_failure_burst_time(anchor)
        if event_time is None:
            time_unusable_observation_count += 1
            continue
        evidence_id = anchor.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            invalid_observation_count += 1
            continue
        details = observation.get("details")
        if not isinstance(details, dict):
            details = {}
        source_ip = _authentication_failure_burst_source_ip(
            details.get("source_ip")
        )
        target_user = _authentication_failure_burst_target_user(
            details.get("target_user")
        )
        if source_ip is None and target_user is None:
            group_key_missing_observation_count += 1
            continue
        eligible_observation_count += 1
        event = {
            "observation_id": observation_id,
            "evidence_id": evidence_id,
            "event_time": event_time,
            "event_time_text": event_time.isoformat(),
            "source_ip": source_ip,
            "target_user": target_user,
        }
        if source_ip is not None:
            groups.setdefault(("source_ip", source_ip, ""), []).append(event)
        if target_user is not None:
            groups.setdefault(("target_user", "", target_user), []).append(
                event
            )
        if source_ip is not None and target_user is not None:
            groups.setdefault(
                ("source_ip_target_user", source_ip, target_user), []
            ).append(event)

    candidates: list[dict[str, Any]] = []
    for (group_type, source_ip, target_user), events in sorted(groups.items()):
        ordered = sorted(
            events,
            key=lambda item: (item["event_time"], item["observation_id"]),
        )
        window: list[dict[str, Any]] = []
        for event in ordered:
            if (
                window
                and (
                    event["event_time"] - window[0]["event_time"]
                ).total_seconds()
                > _AUTHENTICATION_FAILURE_BURST_WINDOW_SECONDS
            ):
                _append_authentication_failure_burst_candidate(
                    candidates,
                    group_type=group_type,
                    source_ip=source_ip or None,
                    target_user=target_user or None,
                    events=window,
                )
                window = []
            window.append(event)
        _append_authentication_failure_burst_candidate(
            candidates,
            group_type=group_type,
            source_ip=source_ip or None,
            target_user=target_user or None,
            events=window,
        )

    candidates.sort(
        key=lambda item: (
            -item["event_count"],
            item["first_event_time"],
            item["group_type"],
            item.get("source_ip") or "",
            item.get("target_user") or "",
            item["candidate_id"],
        )
    )
    candidate_count = len(candidates)
    returned_candidates = candidates[
        :_AUTHENTICATION_FAILURE_BURST_MAX_CANDIDATES
    ]
    limitations: list[str] = []
    if not source_observations_complete:
        limitations.append("source_authentication_observations_incomplete")
    if invalid_observation_count:
        limitations.append("authentication_failure_observation_invalid")
    if duplicate_observation_id_count:
        limitations.append("duplicate_observation_id_ignored")
    if time_unusable_observation_count:
        limitations.append("authentication_failure_time_unusable")
    if group_key_missing_observation_count:
        limitations.append("authentication_failure_group_key_missing")
    if candidate_count > len(returned_candidates):
        limitations.append("authentication_failure_burst_candidates_truncated")
    return {
        "schema_version": _AUTHENTICATION_FAILURE_BURST_SCHEMA,
        "window_seconds": _AUTHENTICATION_FAILURE_BURST_WINDOW_SECONDS,
        "minimum_event_count": (
            _AUTHENTICATION_FAILURE_BURST_MINIMUM_EVENT_COUNT
        ),
        "max_candidates": _AUTHENTICATION_FAILURE_BURST_MAX_CANDIDATES,
        "max_supporting_observation_ids": (
            _AUTHENTICATION_FAILURE_BURST_MAX_SUPPORTING_IDS
        ),
        "input_observation_count": len(observations),
        "failure_observation_count": failure_observation_count,
        "eligible_failure_observation_count": eligible_observation_count,
        "invalid_observation_count": invalid_observation_count,
        "duplicate_observation_id_count": duplicate_observation_id_count,
        "time_unusable_observation_count": time_unusable_observation_count,
        "group_key_missing_observation_count": (
            group_key_missing_observation_count
        ),
        "candidate_count": candidate_count,
        "returned_candidate_count": len(returned_candidates),
        "candidates_truncated": candidate_count > len(returned_candidates),
        "candidates": returned_candidates,
        "scan_complete": (
            source_observations_complete
            and invalid_observation_count == 0
            and duplicate_observation_id_count == 0
            and time_unusable_observation_count == 0
            and candidate_count == len(returned_candidates)
        ),
        "limitations": limitations,
        "same_observation_id_deduplicated": True,
        "duplicate_exports_not_deduplicated": True,
        "group_dimensions_overlap": True,
        "no_candidate_is_not_historical_absence": True,
        "advisory": True,
        "confirmed_fact": False,
    }


def _authentication_failure_burst_time(anchor: dict[str, Any]) -> datetime | None:
    if anchor.get("time_uncertain") is True:
        return None
    raw = anchor.get("event_time")
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _authentication_failure_burst_source_ip(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return str(ip_address(value))
    except ValueError:
        return None


def _authentication_failure_burst_target_user(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    if not normalized or len(normalized) > 256:
        return None
    if any(unicode_category(character).startswith("C") for character in normalized):
        return None
    return normalized


def _append_authentication_failure_burst_candidate(
    candidates: list[dict[str, Any]],
    *,
    group_type: str,
    source_ip: str | None,
    target_user: str | None,
    events: list[dict[str, Any]],
) -> None:
    if len(events) < _AUTHENTICATION_FAILURE_BURST_MINIMUM_EVENT_COUNT:
        return
    first = events[0]
    last = events[-1]
    observation_ids = [item["observation_id"] for item in events]
    first_event_time = first["event_time_text"]
    last_event_time = last["event_time_text"]
    candidate_id = _scoped_event_stable_id(
        "WEABURST",
        group_type,
        source_ip or "",
        target_user or "",
        first_event_time,
        last_event_time,
        str(len(events)),
        *observation_ids,
    )
    candidates.append(
        {
            "candidate_id": candidate_id,
            "group_type": group_type,
            "source_ip": source_ip,
            "target_user": target_user,
            "event_count": len(events),
            "first_event_time": first_event_time,
            "last_event_time": last_event_time,
            "duration_seconds": int(
                (last["event_time"] - first["event_time"]).total_seconds()
            ),
            "distinct_source_ip_count": len(
                {
                    item["source_ip"]
                    for item in events
                    if item["source_ip"] is not None
                }
            ),
            "distinct_target_user_count": len(
                {
                    item["target_user"]
                    for item in events
                    if item["target_user"] is not None
                }
            ),
            "evidence_refs": sorted(
                {item["evidence_id"] for item in events}
            ),
            "supporting_observation_ids": observation_ids[
                :_AUTHENTICATION_FAILURE_BURST_MAX_SUPPORTING_IDS
            ],
            "supporting_observations_truncated": (
                len(observation_ids)
                > _AUTHENTICATION_FAILURE_BURST_MAX_SUPPORTING_IDS
            ),
            "advisory": True,
            "confirmed_fact": False,
        }
    )


def _authentication_failure_then_success_analysis(
    observations: list[Any],
    *,
    source_observations_complete: bool,
) -> dict[str, Any]:
    failure_observation_count = 0
    success_observation_count = 0
    eligible_observation_count = 0
    invalid_observation_count = 0
    duplicate_observation_id_count = 0
    time_unusable_observation_count = 0
    group_key_missing_observation_count = 0
    seen_observation_ids: set[str] = set()
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

    for observation in observations:
        if not isinstance(observation, dict):
            invalid_observation_count += 1
            continue
        category = observation.get("category")
        if category not in {"authentication_failure", "authentication_success"}:
            continue
        if category == "authentication_failure":
            failure_observation_count += 1
        else:
            success_observation_count += 1
        observation_id = observation.get("observation_id")
        anchor = observation.get("record_anchor")
        if (
            not isinstance(observation_id, str)
            or not observation_id
            or not isinstance(anchor, dict)
        ):
            invalid_observation_count += 1
            continue
        if observation_id in seen_observation_ids:
            duplicate_observation_id_count += 1
            continue
        seen_observation_ids.add(observation_id)
        event_time = _authentication_failure_burst_time(anchor)
        if event_time is None:
            time_unusable_observation_count += 1
            continue
        evidence_id = anchor.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            invalid_observation_count += 1
            continue
        details = observation.get("details")
        if not isinstance(details, dict):
            details = {}
        source_ip = _authentication_failure_burst_source_ip(
            details.get("source_ip")
        )
        target_user = _authentication_failure_burst_target_user(
            details.get("target_user")
        )
        target_computer = _authentication_transition_target_computer(
            anchor.get("computer")
        )
        if (
            source_ip is None
            or target_user is None
            or target_computer is None
        ):
            group_key_missing_observation_count += 1
            continue
        eligible_observation_count += 1
        groups.setdefault(
            (target_computer, source_ip, target_user), []
        ).append(
            {
                "observation_id": observation_id,
                "category": category,
                "evidence_id": evidence_id,
                "event_time": event_time,
                "event_time_text": event_time.isoformat(),
            }
        )

    candidates: list[dict[str, Any]] = []
    for (target_computer, source_ip, target_user), events in sorted(
        groups.items()
    ):
        ordered = sorted(
            events,
            key=lambda item: (
                item["event_time"],
                0 if item["category"] == "authentication_failure" else 1,
                item["observation_id"],
            ),
        )
        failures = [
            item
            for item in ordered
            if item["category"] == "authentication_failure"
        ]
        successes = [
            item
            for item in ordered
            if item["category"] == "authentication_success"
        ]
        for success in successes:
            supporting_failures = [
                failure
                for failure in failures
                if 0
                < (success["event_time"] - failure["event_time"]).total_seconds()
                <= _AUTHENTICATION_TRANSITION_LOOKBACK_SECONDS
            ]
            _append_authentication_failure_then_success_candidate(
                candidates,
                target_computer=target_computer,
                source_ip=source_ip,
                target_user=target_user,
                failures=supporting_failures,
                success=success,
            )

    candidates.sort(
        key=lambda item: (
            -item["failure_count"],
            item["success_event_time"],
            item["target_computer"],
            item["source_ip"],
            item["target_user"],
            item["candidate_id"],
        )
    )
    candidate_count = len(candidates)
    returned_candidates = candidates[
        :_AUTHENTICATION_TRANSITION_MAX_CANDIDATES
    ]
    limitations: list[str] = []
    if not source_observations_complete:
        limitations.append("source_authentication_observations_incomplete")
    if invalid_observation_count:
        limitations.append("authentication_observation_invalid")
    if duplicate_observation_id_count:
        limitations.append("duplicate_observation_id_ignored")
    if time_unusable_observation_count:
        limitations.append("authentication_observation_time_unusable")
    if group_key_missing_observation_count:
        limitations.append("authentication_transition_group_key_missing")
    if candidate_count > len(returned_candidates):
        limitations.append("authentication_transition_candidates_truncated")
    return {
        "schema_version": _AUTHENTICATION_TRANSITION_SCHEMA,
        "lookback_seconds": _AUTHENTICATION_TRANSITION_LOOKBACK_SECONDS,
        "minimum_failure_count": (
            _AUTHENTICATION_TRANSITION_MINIMUM_FAILURE_COUNT
        ),
        "max_candidates": _AUTHENTICATION_TRANSITION_MAX_CANDIDATES,
        "max_supporting_observation_ids": (
            _AUTHENTICATION_TRANSITION_MAX_SUPPORTING_IDS
        ),
        "input_observation_count": len(observations),
        "failure_observation_count": failure_observation_count,
        "success_observation_count": success_observation_count,
        "eligible_observation_count": eligible_observation_count,
        "invalid_observation_count": invalid_observation_count,
        "duplicate_observation_id_count": duplicate_observation_id_count,
        "time_unusable_observation_count": time_unusable_observation_count,
        "group_key_missing_observation_count": (
            group_key_missing_observation_count
        ),
        "candidate_count": candidate_count,
        "returned_candidate_count": len(returned_candidates),
        "candidates_truncated": candidate_count > len(returned_candidates),
        "candidates": returned_candidates,
        "scan_complete": (
            source_observations_complete
            and invalid_observation_count == 0
            and duplicate_observation_id_count == 0
            and time_unusable_observation_count == 0
            and candidate_count == len(returned_candidates)
        ),
        "limitations": limitations,
        "same_observation_id_deduplicated": True,
        "duplicate_exports_not_deduplicated": True,
        "strictly_ordered": True,
        "same_target_context_required": True,
        "overlapping_success_candidates_possible": True,
        "no_candidate_is_not_historical_absence": True,
        "advisory": True,
        "confirmed_fact": False,
    }


def _authentication_transition_target_computer(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    if not normalized or len(normalized) > 256:
        return None
    if any(unicode_category(character).startswith("C") for character in normalized):
        return None
    return normalized


def _append_authentication_failure_then_success_candidate(
    candidates: list[dict[str, Any]],
    *,
    target_computer: str,
    source_ip: str,
    target_user: str,
    failures: list[dict[str, Any]],
    success: dict[str, Any],
) -> None:
    if len(failures) < _AUTHENTICATION_TRANSITION_MINIMUM_FAILURE_COUNT:
        return
    failure_ids = [item["observation_id"] for item in failures]
    first_failure_time = failures[0]["event_time_text"]
    last_failure_time = failures[-1]["event_time_text"]
    success_event_time = success["event_time_text"]
    candidate_id = _scoped_event_stable_id(
        "WEATRANS",
        target_computer,
        source_ip,
        target_user,
        first_failure_time,
        last_failure_time,
        success_event_time,
        str(len(failures)),
        *failure_ids,
        success["observation_id"],
    )
    max_failure_ids = _AUTHENTICATION_TRANSITION_MAX_SUPPORTING_IDS - 1
    supporting_ids = [
        *failure_ids[:max_failure_ids],
        success["observation_id"],
    ]
    candidates.append(
        {
            "candidate_id": candidate_id,
            "target_computer": target_computer,
            "source_ip": source_ip,
            "target_user": target_user,
            "failure_count": len(failures),
            "first_failure_time": first_failure_time,
            "last_failure_time": last_failure_time,
            "success_event_time": success_event_time,
            "lookback_duration_seconds": int(
                (
                    success["event_time"] - failures[0]["event_time"]
                ).total_seconds()
            ),
            "evidence_refs": sorted(
                {
                    success["evidence_id"],
                    *(item["evidence_id"] for item in failures),
                }
            ),
            "supporting_observation_ids": supporting_ids,
            "supporting_observations_truncated": (
                len(failure_ids) > max_failure_ids
            ),
            "advisory": True,
            "confirmed_fact": False,
        }
    )


def _parse_bounded_decimal(raw_value: Any, *, maximum: int) -> int | None:
    if type(raw_value) is int:
        value = raw_value
    elif isinstance(raw_value, str):
        text = raw_value.strip()
        if not text or text == "-":
            return None
        if (
            len(text) > len(str(maximum))
            or not text.isascii()
            or not text.isdecimal()
        ):
            return None
        value = int(text, 10)
    else:
        return None
    return value if 0 <= value <= maximum else None


def _normalize_uint32_status(raw_value: Any) -> str | None:
    if type(raw_value) is int:
        value = raw_value
    elif isinstance(raw_value, str):
        text = raw_value.strip()
        if not text or text == "-":
            return None
        if text.startswith(("0x", "0X")):
            digits = text[2:]
            if (
                not 1 <= len(digits) <= 8
                or not digits.isascii()
                or any(
                    character not in "0123456789abcdefABCDEF"
                    for character in digits
                )
            ):
                return None
            value = int(digits, 16)
        elif (
            len(text) <= 10
            and text.isascii()
            and text.isdecimal()
        ):
            value = int(text, 10)
        else:
            return None
    else:
        return None
    if value < 0 or value > 0xFFFFFFFF:
        return None
    return f"0x{value:08X}"


def _logon_type_label(value: int) -> str:
    return _LOGON_TYPE_LABELS.get(value, "unknown")


def _scoped_event_context(record: dict[str, Any]) -> str:
    channel = str(record.get("channel") or "").strip().casefold()
    provider = str(record.get("provider") or "").strip().casefold()
    if (
        channel == "security"
        and provider == "microsoft-windows-security-auditing"
    ):
        return "security_auditing"
    if channel == "system" and provider in {
        "service control manager",
        "microsoft-windows-servicecontrolmanager",
    }:
        return "service_control_manager"
    if provider in {"microsoft-windows-powershell", "powershell"} and channel in {
        "microsoft-windows-powershell/operational",
        "windowspowershell",
    }:
        return "powershell"
    return "unclassified"


def _scoped_event_anchor(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "evidence_id": str(record.get("evidence_id") or ""),
        "record_index": int(record.get("record_index") or 0),
        "record_uid": str(record.get("record_uid") or ""),
        "event_time": record.get("event_time"),
        "time_uncertain": record.get("time_uncertain") is True,
        "event_id": record.get("event_id"),
        "channel": str(record.get("channel") or ""),
        "provider": str(record.get("provider") or ""),
        "computer": str(record.get("computer") or ""),
        "level": str(record.get("level") or ""),
    }


def _scoped_event_blocker(
    blocker_type: str,
    evidence_refs: list[str],
    *,
    severity: str = "warning",
) -> dict[str, Any]:
    return {
        "type": blocker_type,
        "severity": severity,
        "evidence_refs": sorted(set(evidence_refs)),
    }


def _scoped_event_stable_id(prefix: str, *parts: str) -> str:
    payload = "\x1f".join(parts).encode("utf-8")
    return f"{prefix}-{hashlib.sha256(payload).hexdigest()[:20].upper()}"


def load_derived_windows_event_artifacts(
    runtime: RuntimePaths, case_id: str
) -> list[dict[str, Any]]:
    events_dir = safe_case_dir(runtime, case_id) / "derived" / "events"
    if not events_dir.is_dir():
        return []
    artifacts: list[dict[str, Any]] = []
    for path in sorted(events_dir.glob("*.events.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            artifacts.append(payload)
    return artifacts


def _find_evidence(runtime: RuntimePaths, case_id: str, evidence_id: str) -> dict[str, Any]:
    try:
        evidence_items = list_evidence(runtime, case_id)
    except CaseReadNotFound as exc:
        raise WindowsEventEvidenceNotFound(str(exc)) from exc
    for item in evidence_items:
        if item["evidence_id"] == evidence_id:
            return item
    raise WindowsEventEvidenceNotFound(f"Evidence not found in case: {evidence_id}")


def _load_event_rows(path: Path, text: str) -> list[Any]:
    detected_format = detect_format(path, text)
    if detected_format == "json":
        return _rows_from_json(json.loads(text))
    if detected_format == "csv":
        return list(csv.DictReader(text.splitlines()))
    raise WindowsEventParseError("Windows event parser supports JSON and CSV exports only.")


def _rows_from_json(parsed: Any) -> list[Any]:
    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict):
        for key in EVENT_LIST_KEYS:
            value = parsed.get(key)
            if isinstance(value, list):
                return value
        if _looks_like_event(parsed):
            return [parsed]
    raise WindowsEventParseError("No Windows event list found in JSON evidence.")


def _normalize_event_row(
    row: Any, case_id: str, evidence_id: str, source_index: int
) -> dict[str, Any] | None:
    if not isinstance(row, dict):
        return None
    raw_event_id = _first_value(row, "Id", "EventID", "EventId", "event_id")
    event_id = _parse_int(raw_event_id)
    message = str(_first_value(row, "Message", "message", default="") or "").strip()
    event_time, time_uncertain = _normalize_time(
        _first_value(row, "TimeCreated", "TimeGenerated", "event_time", "EventTime")
    )
    provider = str(
        _first_value(row, "ProviderName", "Provider", "provider", default="") or ""
    ).strip()
    channel = str(_first_value(row, "LogName", "Channel", "channel", default="") or "").strip()
    level = str(
        _first_value(row, "LevelDisplayName", "Level", "level", default="") or ""
    ).strip()
    computer = str(
        _first_value(row, "MachineName", "Computer", "computer", default="") or ""
    ).strip()
    record_id = str(
        _first_value(row, "RecordId", "RecordID", "record_id", default="") or ""
    ).strip()

    if event_id is None and not event_time and not message:
        return None

    summary_event = event_id if event_id is not None else "unknown"
    summary_channel = channel or "Windows Event Log"
    return {
        "event_uid": f"WEV-{evidence_id}-{source_index:06d}",
        "case_id": case_id,
        "evidence_id": evidence_id,
        "source_event_index": source_index,
        "event_time": event_time,
        "time_source": "event_level",
        "time_uncertain": time_uncertain,
        "channel": channel,
        "provider": provider,
        "event_id": event_id,
        "level": level,
        "computer": computer,
        "record_id": record_id,
        "message": message,
        "summary": f"Windows Event {summary_event} observed in {summary_channel}.",
        "parser_name": WINDOWS_EVENT_PARSER_NAME,
        "observation_type": "windows_event",
        "severity": _severity_for_event(event_id, level),
    }


def _normalize_time(value: Any) -> tuple[str | None, bool]:
    if value is None or str(value).strip() == "":
        return None, True
    raw = str(value).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None, True
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc).isoformat(), True
    return parsed.astimezone(timezone.utc).isoformat(), False


def _write_derived_artifact(
    *,
    runtime: RuntimePaths,
    case_dir: Path,
    evidence_id: str,
    payload: dict[str, Any],
) -> dict[str, str]:
    output_dir = case_dir / "derived" / "events"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = (output_dir / f"{evidence_id}.events.json").resolve()
    artifact_payload = {
        **payload,
        "abs_path": str(output_path),
        "rel_path": runtime.rel_to_home(output_path).as_posix(),
    }
    output_path.write_text(
        json.dumps(artifact_payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )
    sha256 = hashlib.sha256(output_path.read_bytes()).hexdigest()
    return {
        "abs_path": str(output_path),
        "rel_path": runtime.rel_to_home(output_path).as_posix(),
        "sha256": sha256,
    }


def _normalize_max_events(value: int) -> int:
    if value < 1:
        raise WindowsEventParseError("max_events must be positive.")
    return min(value, ABSOLUTE_MAX_EVENTS)


def _first_value(row: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in row:
            return row[key]
    return default


def _parse_int(value: Any) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def _looks_like_event(value: dict[str, Any]) -> bool:
    return any(key in value for key in ("TimeCreated", "Id", "EventID", "Message"))


def _severity_for_event(event_id: int | None, level: str) -> str:
    if event_id in {4625, 7045, 4104}:
        return "warning"
    if level.lower() in {"warning", "error", "critical"}:
        return "warning"
    return "info"


def _status_for_counts(event_count: int, skipped_count: int) -> str:
    if event_count == 0:
        return "parsed_empty"
    if skipped_count:
        return "parsed_with_warnings"
    return "parsed"
