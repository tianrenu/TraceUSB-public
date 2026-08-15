from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.bounded_text import read_bounded_utf8_lines
from app.services.case_read import CaseReadNotFound, list_evidence
from app.services.cases import safe_case_dir
from app.services.importers import load_text


SCHEMA_VERSION = "traceusb.web_log_analysis.v1"
WEB_LOG_SOURCE_TYPES = frozenset({"web_log", "auth_log"})
MAX_LINES_PER_EVIDENCE = 5000
MAX_RUNTIME_EVIDENCE = 8
MAX_RUNTIME_BYTES_PER_EVIDENCE = 2 * 1024 * 1024
MAX_WARNINGS = 25
HTTP_ERROR_STATUSES = {400, 401, 403, 404, 500}
HTTP_ERROR_BURST_THRESHOLD = 5
AUTH_FAILURE_BURST_THRESHOLD = 3
BURST_WINDOW = timedelta(minutes=10)
CORRELATION_WINDOW = timedelta(minutes=30)
SUSPICIOUS_URI_PATTERNS = (
    "../",
    "..%2f",
    "%2e%2e",
    "/etc/passwd",
    ".env",
    "wp-login.php",
    "phpmyadmin",
    "admin.php",
    ";",
    "%3b",
    "|",
    "%7c",
)

ACCESS_LOG_RE = re.compile(
    r'^(?P<ip>\S+)\s+\S+\s+\S+\s+\[(?P<time>[^\]]+)\]\s+'
    r'"(?P<method>[A-Za-z]+)\s+(?P<uri>\S+)\s+HTTP/[^\"]+"\s+'
    r'(?P<status>\d{3})\s+(?P<bytes>\S+)'
    r'(?:\s+"(?P<referrer>[^"]*)"\s+"(?P<user_agent>[^"]*)")?'
)
AUTH_LOG_RE = re.compile(
    r"^(?P<month>[A-Z][a-z]{2})\s+(?P<day>\d{1,2})\s+"
    r"(?P<clock>\d{2}:\d{2}:\d{2})\s+(?P<host>\S+)\s+"
    r"(?P<service>sshd)\[(?P<pid>\d+)\]:\s+"
    r"(?P<raw_result>Failed|Accepted)\s+password\s+for\s+"
    r"(?:invalid user\s+)?(?P<username>\S+)\s+from\s+"
    r"(?P<ip>\S+)\s+port\s+(?P<port>\d+)\s+ssh2",
    re.IGNORECASE,
)


class WebLogAnalysisNotFound(FileNotFoundError):
    """Raised when a case or Evidence input for Web Log Analysis cannot be read."""


def analyze_web_logs(
    runtime: RuntimePaths,
    case_id: str,
    *,
    commit: bool = False,
    assume_year: int | None = None,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise WebLogAnalysisNotFound(f"Case not found: {case_id}")

    evidence_items = _analysis_evidence(runtime, case_id)
    return _analyze_web_log_evidence(
        runtime,
        case_dir,
        case_id,
        evidence_items=evidence_items,
        commit=commit,
        assume_year=assume_year,
        runtime_scoped=False,
    )


def analyze_web_logs_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_ids: tuple[str, ...],
    assume_year: int | None = None,
) -> dict[str, Any]:
    if not evidence_ids or len(evidence_ids) > MAX_RUNTIME_EVIDENCE:
        raise ValueError("evidence_ids must contain between 1 and 8 items")
    if len(evidence_ids) != len(set(evidence_ids)):
        raise ValueError("evidence_ids must be unique")
    if assume_year is not None and not 1970 <= assume_year <= 2100:
        raise ValueError("assume_year must be between 1970 and 2100")

    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise WebLogAnalysisNotFound(f"Case not found: {case_id}")
    evidence_items = _scoped_analysis_evidence(runtime, case_id, evidence_ids)
    if any(item.get("source_type") == "auth_log" for item in evidence_items):
        if assume_year is None:
            raise ValueError("assume_year is required for auth_log Evidence")
    return _analyze_web_log_evidence(
        runtime,
        case_dir,
        case_id,
        evidence_items=evidence_items,
        commit=False,
        assume_year=assume_year,
        runtime_scoped=True,
    )


def _analyze_web_log_evidence(
    runtime: RuntimePaths,
    case_dir: Path,
    case_id: str,
    *,
    evidence_items: list[dict[str, Any]],
    commit: bool,
    assume_year: int | None,
    runtime_scoped: bool,
) -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat()
    web_events: list[dict[str, Any]] = []
    auth_events: list[dict[str, Any]] = []
    coverage: list[dict[str, Any]] = []
    warnings: list[str] = []
    skipped_count = 0

    for evidence in evidence_items:
        source_path = Path(str(evidence.get("stored_abs_path") or ""))
        evidence_id = str(evidence.get("evidence_id") or "")
        source_type = str(evidence.get("source_type") or "")
        if not source_path.is_file():
            if runtime_scoped:
                raise WebLogAnalysisNotFound(
                    f"Evidence file is unavailable: {evidence_id}"
                )
            skipped_count += 1
            _append_warning(
                warnings,
                f"evidence_file_missing:{evidence_id}",
            )
            continue
        if runtime_scoped:
            bounded_text = read_bounded_utf8_lines(
                source_path,
                max_bytes=MAX_RUNTIME_BYTES_PER_EVIDENCE,
                max_lines=MAX_LINES_PER_EVIDENCE,
            )
            lines = list(bounded_text.lines)
            byte_coverage = {
                "byte_size": bounded_text.byte_size,
                "bytes_read": bounded_text.bytes_read,
                "byte_truncated": bounded_text.byte_truncated,
                "limitations": list(bounded_text.limitations),
            }
            line_truncated = bounded_text.line_truncated
        else:
            text = load_text(source_path)
            byte_size = source_path.stat().st_size
            byte_coverage = {
                "byte_size": byte_size,
                "bytes_read": byte_size,
                "byte_truncated": False,
                "limitations": [],
            }
            all_lines = text.splitlines()
            line_truncated = len(all_lines) > MAX_LINES_PER_EVIDENCE
            lines = all_lines[:MAX_LINES_PER_EVIDENCE]
        limitations = list(byte_coverage["limitations"])
        if line_truncated:
            if "line_limit_reached" not in limitations:
                limitations.append("line_limit_reached")
            _append_warning(
                warnings,
                f"evidence_truncated:{evidence_id}:{MAX_LINES_PER_EVIDENCE}",
            )
        if byte_coverage["byte_truncated"]:
            _append_warning(
                warnings,
                (
                    f"evidence_byte_truncated:{evidence_id}:"
                    f"{MAX_RUNTIME_BYTES_PER_EVIDENCE}"
                ),
            )
        web_before = len(web_events)
        auth_before = len(auth_events)
        skipped_before = skipped_count
        for line_number, line in enumerate(lines, start=1):
            if source_type == "web_log":
                event = _parse_web_access_line(
                    line,
                    case_id=case_id,
                    evidence_id=evidence_id,
                    line_number=line_number,
                    source_index=len(web_events) + 1,
                )
                if event is None:
                    skipped_count += 1
                    _append_warning(
                        warnings,
                        f"web_line_skipped:{evidence_id}:{line_number}",
                    )
                    continue
                web_events.append(event)
            elif source_type == "auth_log":
                event = _parse_auth_log_line(
                    line,
                    case_id=case_id,
                    evidence_id=evidence_id,
                    line_number=line_number,
                    source_index=len(auth_events) + 1,
                    assume_year=assume_year,
                )
                if event is None:
                    skipped_count += 1
                    _append_warning(
                        warnings,
                        f"auth_line_skipped:{evidence_id}:{line_number}",
                    )
                    continue
                auth_events.append(event)
        coverage.append(
            {
                "evidence_id": evidence_id,
                "source_type": source_type,
                "byte_size": byte_coverage["byte_size"],
                "bytes_read": byte_coverage["bytes_read"],
                "byte_truncated": byte_coverage["byte_truncated"],
                "lines_scanned": len(lines),
                "line_truncated": line_truncated,
                "parsed_event_count": (
                    len(web_events)
                    - web_before
                    + len(auth_events)
                    - auth_before
                ),
                "skipped_line_count": skipped_count - skipped_before,
                "scan_complete": not (
                    byte_coverage["byte_truncated"] or line_truncated
                ),
                "limitations": limitations,
            }
        )

    findings = _build_findings(web_events, auth_events)
    correlations = _build_correlations(web_events, auth_events, findings)
    payload = _analysis_payload(
        case_id=case_id,
        commit=commit,
        generated_at=generated_at,
        evidence_items=evidence_items,
        web_events=web_events,
        auth_events=auth_events,
        findings=findings,
        correlations=correlations,
        coverage=coverage,
        skipped_count=skipped_count,
        warnings=warnings,
        side_effects=_side_effects(commit=False),
    )

    if not commit:
        return payload

    payload["side_effects"] = _side_effects(commit=True)
    artifact = _write_analysis_artifact(runtime, case_dir, payload)
    payload["artifact"] = artifact
    audit_id = append_audit_event(
        case_dir,
        "web_log_analysis.committed",
        {
            "case_id": case_id,
            "artifact_abs_path": artifact["abs_path"],
            "artifact_rel_path": artifact["rel_path"],
            "artifact_sha256": artifact["sha256"],
            "web_event_count": len(web_events),
            "auth_event_count": len(auth_events),
            "finding_count": len(findings),
            "correlation_count": len(correlations),
            "evidence_ids": _ordered_unique(
                [str(item.get("evidence_id") or "") for item in evidence_items]
            ),
        },
    )
    payload["audit"] = {
        "action_type": "web_log_analysis.committed",
        "audit_id": audit_id,
    }
    return payload


def load_web_log_analysis_artifacts(
    runtime: RuntimePaths,
    case_id: str,
) -> list[dict[str, Any]]:
    analysis_dir = safe_case_dir(runtime, case_id) / "derived" / "web-log-analysis"
    if not analysis_dir.is_dir():
        return []
    artifacts: list[dict[str, Any]] = []
    for path in sorted(analysis_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and payload.get("schema_version") == SCHEMA_VERSION:
            enriched = dict(payload)
            enriched["artifact"] = {
                "abs_path": str(path.resolve()),
                "rel_path": runtime.rel_to_home(path).as_posix(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            artifacts.append(enriched)
    return artifacts


def _analysis_evidence(runtime: RuntimePaths, case_id: str) -> list[dict[str, Any]]:
    try:
        evidence_items = list_evidence(runtime, case_id)
    except CaseReadNotFound as exc:
        raise WebLogAnalysisNotFound(str(exc)) from exc
    return [
        item
        for item in evidence_items
        if item.get("source_type") in WEB_LOG_SOURCE_TYPES
    ]


def _scoped_analysis_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_ids: tuple[str, ...],
) -> list[dict[str, Any]]:
    try:
        evidence_items = list_evidence(runtime, case_id)
    except CaseReadNotFound as exc:
        raise WebLogAnalysisNotFound(str(exc)) from exc
    by_id = {
        str(item.get("evidence_id") or ""): item
        for item in evidence_items
    }
    selected: list[dict[str, Any]] = []
    for evidence_id in evidence_ids:
        item = by_id.get(evidence_id)
        if item is None:
            raise WebLogAnalysisNotFound(
                f"Requested Web/Auth Evidence is unavailable: {evidence_id}"
            )
        if item.get("source_type") not in WEB_LOG_SOURCE_TYPES:
            raise ValueError("Requested Evidence is not web_log or auth_log")
        selected.append(item)
    return selected


def _parse_web_access_line(
    line: str,
    *,
    case_id: str,
    evidence_id: str,
    line_number: int,
    source_index: int,
) -> dict[str, Any] | None:
    match = ACCESS_LOG_RE.match(line.strip())
    if match is None:
        return None
    event_time = _parse_access_time(match.group("time"))
    if event_time is None:
        return None
    status = int(match.group("status"))
    bytes_sent = _parse_int(match.group("bytes"))
    uri = match.group("uri")
    return {
        "event_uid": f"WEB-{evidence_id}-{source_index:06d}",
        "case_id": case_id,
        "event_time": event_time.isoformat(),
        "source_ip": match.group("ip"),
        "method": match.group("method").upper(),
        "uri": uri,
        "status": status,
        "bytes_sent": bytes_sent,
        "user_agent": match.group("user_agent") or "",
        "raw_line": line,
        "evidence_id": evidence_id,
        "line_number": line_number,
        "severity": "warning" if _is_suspicious_uri(uri) or status in HTTP_ERROR_STATUSES else "info",
    }


def _parse_auth_log_line(
    line: str,
    *,
    case_id: str,
    evidence_id: str,
    line_number: int,
    source_index: int,
    assume_year: int | None,
) -> dict[str, Any] | None:
    match = AUTH_LOG_RE.match(line.strip())
    if match is None:
        return None
    event_time = _parse_auth_time(
        match.group("month"),
        match.group("day"),
        match.group("clock"),
        assume_year=assume_year,
    )
    if event_time is None:
        return None
    result = "failed" if match.group("raw_result").lower() == "failed" else "accepted"
    return {
        "event_uid": f"AUTH-{evidence_id}-{source_index:06d}",
        "case_id": case_id,
        "event_time": event_time.isoformat(),
        "source_ip": match.group("ip"),
        "username": match.group("username"),
        "result": result,
        "service": match.group("service").lower(),
        "hostname": match.group("host"),
        "raw_line": line,
        "evidence_id": evidence_id,
        "line_number": line_number,
        "severity": "warning" if result == "failed" else "info",
    }


def _build_findings(
    web_events: list[dict[str, Any]],
    auth_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    finding_index = 1
    suspicious_by_ip: dict[str, list[dict[str, Any]]] = {}
    for event in web_events:
        if _is_suspicious_uri(str(event.get("uri") or "")):
            suspicious_by_ip.setdefault(str(event["source_ip"]), []).append(event)
    for source_ip, events in sorted(suspicious_by_ip.items()):
        findings.append(
            _finding(
                finding_index,
                "suspicious_uri",
                "Suspicious URI pattern observed.",
                "warning",
                source_ip,
                events,
                "URI contains traversal, sensitive path, or command injection indicator.",
            )
        )
        finding_index += 1

    for source_ip, events in sorted(_events_by_source_ip(web_events).items()):
        burst = _first_burst(
            [event for event in events if event.get("status") in HTTP_ERROR_STATUSES],
            HTTP_ERROR_BURST_THRESHOLD,
            BURST_WINDOW,
        )
        if burst:
            findings.append(
                _finding(
                    finding_index,
                    "http_error_burst",
                    "HTTP error burst observed.",
                    "warning",
                    source_ip,
                    burst,
                    (
                        f"{len(burst)} HTTP error responses from the same source IP "
                        "within 10 minutes."
                    ),
                )
            )
            finding_index += 1

    for source_ip, events in sorted(_events_by_source_ip(auth_events).items()):
        burst = _first_burst(
            [event for event in events if event.get("result") == "failed"],
            AUTH_FAILURE_BURST_THRESHOLD,
            BURST_WINDOW,
        )
        if burst:
            findings.append(
                _finding(
                    finding_index,
                    "auth_failure_burst",
                    "SSH auth failure burst observed.",
                    "warning",
                    source_ip,
                    burst,
                    (
                        f"{len(burst)} failed SSH password events from the same "
                        "source IP within 10 minutes."
                    ),
                )
            )
            finding_index += 1
    return findings


def _build_correlations(
    web_events: list[dict[str, Any]],
    auth_events: list[dict[str, Any]],
    findings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    web_findings = [
        item for item in findings if item["kind"] in {"suspicious_uri", "http_error_burst"}
    ]
    auth_findings = [item for item in findings if item["kind"] == "auth_failure_burst"]
    event_times = {
        item["event_uid"]: _parse_iso(item.get("event_time"))
        for item in [*web_events, *auth_events]
    }
    correlations: list[dict[str, Any]] = []
    for web_finding in web_findings:
        for auth_finding in auth_findings:
            if web_finding["source_ip"] != auth_finding["source_ip"]:
                continue
            if not _findings_overlap_time_window(
                web_finding,
                auth_finding,
                event_times,
                CORRELATION_WINDOW,
            ):
                continue
            evidence_ids = _ordered_unique(
                [
                    *web_finding.get("evidence_ids", []),
                    *auth_finding.get("evidence_ids", []),
                ]
            )
            correlations.append(
                {
                    "correlation_id": f"CORR-WEB-AUTH-{len(correlations) + 1:03d}",
                    "hypothesis_type": "web_auth_candidate_path",
                    "title": "Web/auth activity from same source IP observed.",
                    "severity": "warning",
                    "source_ip": web_finding["source_ip"],
                    "finding_ids": [
                        web_finding["finding_id"],
                        auth_finding["finding_id"],
                    ],
                    "event_uids": _ordered_unique(
                        [
                            *web_finding.get("event_uids", []),
                            *auth_finding.get("event_uids", []),
                        ]
                    ),
                    "evidence_ids": evidence_ids,
                    "reason": (
                        "Same source IP has suspicious Web activity and SSH auth "
                        "failures within 30 minutes."
                    ),
                    "advisory": True,
                    "confirmed_fact": False,
                }
            )
            break
    return correlations


def _finding(
    index: int,
    kind: str,
    title: str,
    severity: str,
    source_ip: str,
    events: list[dict[str, Any]],
    reason: str,
) -> dict[str, Any]:
    return {
        "finding_id": f"FIND-WEBLOG-{index:03d}",
        "kind": kind,
        "title": title,
        "severity": severity,
        "source_ip": source_ip,
        "event_uids": [str(event["event_uid"]) for event in events],
        "evidence_ids": _ordered_unique([str(event["evidence_id"]) for event in events]),
        "reason": reason,
        "advisory": True,
        "confirmed_fact": False,
    }


def _analysis_payload(
    *,
    case_id: str,
    commit: bool,
    generated_at: str,
    evidence_items: list[dict[str, Any]],
    web_events: list[dict[str, Any]],
    auth_events: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    correlations: list[dict[str, Any]],
    coverage: list[dict[str, Any]],
    skipped_count: int,
    warnings: list[str],
    side_effects: dict[str, bool],
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "commit": commit,
        "generated_at": generated_at,
        "summary": {
            "input_evidence_count": len(evidence_items),
            "web_event_count": len(web_events),
            "auth_event_count": len(auth_events),
            "finding_count": len(findings),
            "correlation_count": len(correlations),
            "skipped_count": skipped_count,
        },
        "web_events": web_events,
        "auth_events": auth_events,
        "findings": findings,
        "correlations": correlations,
        "coverage": coverage,
        "blockers": [] if evidence_items else ["no_web_or_auth_log_evidence"],
        "hypotheses": correlations,
        "artifact": None,
        "audit": None,
        "side_effects": side_effects,
        "warnings": warnings,
    }


def _write_analysis_artifact(
    runtime: RuntimePaths,
    case_dir: Path,
    payload: dict[str, Any],
) -> dict[str, str]:
    output_dir = case_dir / "derived" / "web-log-analysis"
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    disk_payload = _disk_artifact_payload(payload)
    for index in range(1, 1000):
        suffix = "" if index == 1 else f"-{index:03d}"
        output_path = output_dir / f"web-log-analysis-{timestamp}{suffix}.json"
        try:
            _write_json_exclusive(output_path, disk_payload)
        except FileExistsError:
            continue
        return {
            "abs_path": str(output_path.resolve()),
            "rel_path": runtime.rel_to_home(output_path).as_posix(),
            "sha256": hashlib.sha256(output_path.read_bytes()).hexdigest(),
        }
    raise RuntimeError("Unable to allocate unique Web Log Analysis artifact path")


def _disk_artifact_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in payload.items()
        if key not in {"artifact", "audit"}
    }


def _write_json_exclusive(path: Path, payload: dict[str, Any]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def _side_effects(*, commit: bool) -> dict[str, bool]:
    return {
        "writes_case_db": commit,
        "writes_files": commit,
        "writes_audit": commit,
        "writes_graph": False,
        "writes_tasks": False,
        "writes_commands": False,
        "writes_evidence": False,
        "calls_llm": False,
        "executes_commands": False,
        "creates_confirmed_fact": False,
    }


def _parse_access_time(value: str) -> datetime | None:
    try:
        parsed = datetime.strptime(value, "%d/%b/%Y:%H:%M:%S %z")
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc)


def _parse_auth_time(
    month: str,
    day: str,
    clock: str,
    *,
    assume_year: int | None,
) -> datetime | None:
    year = assume_year or datetime.now(timezone.utc).year
    try:
        parsed = datetime.strptime(f"{year} {month} {day} {clock}", "%Y %b %d %H:%M:%S")
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc)


def _is_suspicious_uri(uri: str) -> bool:
    normalized = uri.lower()
    return any(pattern in normalized for pattern in SUSPICIOUS_URI_PATTERNS)


def _events_by_source_ip(events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        grouped.setdefault(str(event.get("source_ip") or ""), []).append(event)
    return grouped


def _first_burst(
    events: list[dict[str, Any]],
    threshold: int,
    window: timedelta,
) -> list[dict[str, Any]]:
    sorted_events = sorted(events, key=lambda item: str(item.get("event_time") or ""))
    for start_index, start_event in enumerate(sorted_events):
        start_time = _parse_iso(start_event.get("event_time"))
        if start_time is None:
            continue
        burst: list[dict[str, Any]] = []
        for candidate in sorted_events[start_index:]:
            candidate_time = _parse_iso(candidate.get("event_time"))
            if candidate_time is None:
                continue
            if candidate_time - start_time <= window:
                burst.append(candidate)
            if len(burst) >= threshold:
                return burst
    return []


def _findings_overlap_time_window(
    first: dict[str, Any],
    second: dict[str, Any],
    event_times: dict[str, datetime | None],
    window: timedelta,
) -> bool:
    first_times = [
        event_times.get(uid)
        for uid in first.get("event_uids", [])
        if event_times.get(uid) is not None
    ]
    second_times = [
        event_times.get(uid)
        for uid in second.get("event_uids", [])
        if event_times.get(uid) is not None
    ]
    for left in first_times:
        for right in second_times:
            if left is not None and right is not None and abs(right - left) <= window:
                return True
    return False


def _parse_iso(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_int(value: str) -> int | None:
    if not value or value == "-":
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _append_warning(warnings: list[str], warning: str) -> None:
    if len(warnings) < MAX_WARNINGS:
        warnings.append(warning)


def _ordered_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result
