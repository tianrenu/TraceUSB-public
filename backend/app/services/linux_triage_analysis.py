from __future__ import annotations

import hashlib
import ipaddress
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


SCHEMA_VERSION = "traceusb.linux_triage_analysis.v1"
MAX_LINES_PER_EVIDENCE = 5000
MAX_RUNTIME_EVIDENCE = 8
MAX_RUNTIME_BYTES_PER_EVIDENCE = 2 * 1024 * 1024
MAX_WARNINGS = 25
AUTH_FAILURE_BURST_THRESHOLD = 3
BURST_WINDOW = timedelta(minutes=10)
LINUX_TRIAGE_SOURCE_TYPES = frozenset({
    "linux_processes",
    "linux_network",
    "linux_cron",
    "linux_systemd",
    "auth_log",
})
SUSPICIOUS_PATH_MARKERS = (
    "/tmp/",
    "/var/tmp/",
    "/dev/shm/",
    "/run/shm/",
)
SUSPICIOUS_COMMAND_MARKERS = (
    "curl ",
    "curl\t",
    "wget ",
    "wget\t",
    "base64",
    " encodedcommand",
    "python -c",
    "python3 -c",
    "perl -e",
    "| sh",
    "| bash",
    "/bin/sh -c",
    "/bin/bash -c",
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


class LinuxTriageAnalysisNotFound(FileNotFoundError):
    """Raised when a case or Evidence input for Linux triage cannot be read."""


def analyze_linux_triage(
    runtime: RuntimePaths,
    case_id: str,
    *,
    commit: bool = False,
    assume_year: int | None = None,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise LinuxTriageAnalysisNotFound(f"Case not found: {case_id}")

    evidence_items = _analysis_evidence(runtime, case_id)
    return _analyze_linux_triage_evidence(
        runtime,
        case_dir,
        case_id,
        evidence_items=evidence_items,
        commit=commit,
        assume_year=assume_year,
        runtime_scoped=False,
    )


def analyze_linux_triage_scoped(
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
        raise LinuxTriageAnalysisNotFound(f"Case not found: {case_id}")
    evidence_items = _scoped_analysis_evidence(runtime, case_id, evidence_ids)
    if any(item.get("source_type") == "auth_log" for item in evidence_items):
        if assume_year is None:
            raise ValueError("assume_year is required for auth_log Evidence")
    return _analyze_linux_triage_evidence(
        runtime,
        case_dir,
        case_id,
        evidence_items=evidence_items,
        commit=False,
        assume_year=assume_year,
        runtime_scoped=True,
    )


def _analyze_linux_triage_evidence(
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
    processes: list[dict[str, Any]] = []
    network_connections: list[dict[str, Any]] = []
    cron_entries: list[dict[str, Any]] = []
    systemd_units: list[dict[str, Any]] = []
    auth_events: list[dict[str, Any]] = []
    coverage: list[dict[str, Any]] = []
    warnings: list[str] = []
    skipped_count = 0

    for evidence in evidence_items:
        source_path = Path(str(evidence.get("stored_abs_path") or ""))
        evidence_id = str(evidence.get("evidence_id") or "")
        if not source_path.is_file():
            if runtime_scoped:
                raise LinuxTriageAnalysisNotFound(
                    f"Evidence file is unavailable: {evidence_id}"
                )
            skipped_count += 1
            _append_warning(warnings, f"evidence_file_missing:{evidence_id}")
            continue
        if runtime_scoped:
            bounded_text = read_bounded_utf8_lines(
                source_path,
                max_bytes=MAX_RUNTIME_BYTES_PER_EVIDENCE,
                max_lines=MAX_LINES_PER_EVIDENCE,
            )
            limited_lines = list(bounded_text.lines)
            byte_size = bounded_text.byte_size
            bytes_read = bounded_text.bytes_read
            byte_truncated = bounded_text.byte_truncated
            line_truncated = bounded_text.line_truncated
            limitations = list(bounded_text.limitations)
        else:
            text = load_text(source_path)
            byte_size = source_path.stat().st_size
            bytes_read = byte_size
            byte_truncated = False
            lines = text.splitlines()
            line_truncated = len(lines) > MAX_LINES_PER_EVIDENCE
            limitations = ["line_limit_reached"] if line_truncated else []
            limited_lines = lines[:MAX_LINES_PER_EVIDENCE]
        if line_truncated:
            _append_warning(
                warnings,
                f"evidence_truncated:{evidence_id}:{MAX_LINES_PER_EVIDENCE}",
            )
        if byte_truncated:
            _append_warning(
                warnings,
                (
                    f"evidence_byte_truncated:{evidence_id}:"
                    f"{MAX_RUNTIME_BYTES_PER_EVIDENCE}"
                ),
            )
        source_type = str(evidence.get("source_type") or "")
        parsed_before = (
            len(processes)
            + len(network_connections)
            + len(cron_entries)
            + len(systemd_units)
            + len(auth_events)
        )
        skipped_before = skipped_count
        if source_type == "linux_processes":
            parsed, skipped = _parse_process_lines(
                limited_lines,
                case_id=case_id,
                evidence_id=evidence_id,
                source_start=len(processes) + 1,
            )
            processes.extend(parsed)
            skipped_count += skipped
            if skipped:
                _append_warning(warnings, f"linux_process_lines_skipped:{evidence_id}:{skipped}")
        elif source_type == "linux_network":
            parsed, skipped = _parse_network_lines(
                limited_lines,
                case_id=case_id,
                evidence_id=evidence_id,
                source_start=len(network_connections) + 1,
            )
            network_connections.extend(parsed)
            skipped_count += skipped
            if skipped:
                _append_warning(warnings, f"linux_network_lines_skipped:{evidence_id}:{skipped}")
        elif source_type == "linux_cron":
            parsed, skipped = _parse_cron_lines(
                limited_lines,
                case_id=case_id,
                evidence_id=evidence_id,
                source_start=len(cron_entries) + 1,
            )
            cron_entries.extend(parsed)
            skipped_count += skipped
            if skipped:
                _append_warning(warnings, f"linux_cron_lines_skipped:{evidence_id}:{skipped}")
        elif source_type == "linux_systemd":
            parsed, skipped = _parse_systemd_lines(
                limited_lines,
                case_id=case_id,
                evidence_id=evidence_id,
                source_start=len(systemd_units) + 1,
            )
            systemd_units.extend(parsed)
            skipped_count += skipped
            if skipped:
                _append_warning(warnings, f"linux_systemd_lines_skipped:{evidence_id}:{skipped}")
        elif source_type == "auth_log":
            parsed, skipped = _parse_auth_lines(
                limited_lines,
                case_id=case_id,
                evidence_id=evidence_id,
                source_start=len(auth_events) + 1,
                assume_year=assume_year,
            )
            auth_events.extend(parsed)
            skipped_count += skipped
            if skipped:
                _append_warning(warnings, f"auth_lines_skipped:{evidence_id}:{skipped}")
        parsed_after = (
            len(processes)
            + len(network_connections)
            + len(cron_entries)
            + len(systemd_units)
            + len(auth_events)
        )
        coverage.append(
            {
                "evidence_id": evidence_id,
                "source_type": source_type,
                "byte_size": byte_size,
                "bytes_read": bytes_read,
                "byte_truncated": byte_truncated,
                "lines_scanned": len(limited_lines),
                "line_truncated": line_truncated,
                "parsed_event_count": parsed_after - parsed_before,
                "skipped_line_count": skipped_count - skipped_before,
                "scan_complete": not (byte_truncated or line_truncated),
                "limitations": limitations,
            }
        )

    findings = _build_findings(
        processes=processes,
        network_connections=network_connections,
        cron_entries=cron_entries,
        systemd_units=systemd_units,
        auth_events=auth_events,
    )
    hypotheses = [_hypothesis_from_finding(index, finding) for index, finding in enumerate(findings, start=1)]
    payload = _analysis_payload(
        case_id=case_id,
        commit=commit,
        generated_at=generated_at,
        evidence_items=evidence_items,
        processes=processes,
        network_connections=network_connections,
        cron_entries=cron_entries,
        systemd_units=systemd_units,
        auth_events=auth_events,
        findings=findings,
        hypotheses=hypotheses,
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
        "linux_triage_analysis.committed",
        {
            "case_id": case_id,
            "artifact_abs_path": artifact["abs_path"],
            "artifact_rel_path": artifact["rel_path"],
            "artifact_sha256": artifact["sha256"],
            "process_count": len(processes),
            "network_connection_count": len(network_connections),
            "cron_entry_count": len(cron_entries),
            "systemd_unit_count": len(systemd_units),
            "auth_event_count": len(auth_events),
            "finding_count": len(findings),
            "hypothesis_count": len(hypotheses),
            "evidence_ids": _ordered_unique(
                [str(item.get("evidence_id") or "") for item in evidence_items]
            ),
        },
    )
    payload["audit"] = {
        "action_type": "linux_triage_analysis.committed",
        "audit_id": audit_id,
    }
    return payload


def load_linux_triage_analysis_artifacts(
    runtime: RuntimePaths,
    case_id: str,
) -> list[dict[str, Any]]:
    analysis_dir = safe_case_dir(runtime, case_id) / "derived" / "linux-triage"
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
        raise LinuxTriageAnalysisNotFound(str(exc)) from exc
    return [
        item
        for item in evidence_items
        if item.get("source_type") in LINUX_TRIAGE_SOURCE_TYPES
    ]


def _scoped_analysis_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_ids: tuple[str, ...],
) -> list[dict[str, Any]]:
    try:
        evidence_items = list_evidence(runtime, case_id)
    except CaseReadNotFound as exc:
        raise LinuxTriageAnalysisNotFound(str(exc)) from exc
    by_id = {
        str(item.get("evidence_id") or ""): item
        for item in evidence_items
    }
    selected: list[dict[str, Any]] = []
    for evidence_id in evidence_ids:
        item = by_id.get(evidence_id)
        if item is None:
            raise LinuxTriageAnalysisNotFound(
                f"Requested Linux triage Evidence is unavailable: {evidence_id}"
            )
        if item.get("source_type") not in LINUX_TRIAGE_SOURCE_TYPES:
            raise ValueError("Requested Evidence is not a Linux triage source type")
        selected.append(item)
    return selected


def _parse_process_lines(
    lines: list[str],
    *,
    case_id: str,
    evidence_id: str,
    source_start: int,
) -> tuple[list[dict[str, Any]], int]:
    parsed: list[dict[str, Any]] = []
    skipped = 0
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.upper().startswith("USER "):
            continue
        parts = stripped.split(None, 10)
        if len(parts) < 11 or not parts[1].isdigit():
            skipped += 1
            continue
        command = parts[10]
        parsed.append(
            {
                "event_uid": f"LPROC-{evidence_id}-{source_start + len(parsed):06d}",
                "case_id": case_id,
                "source_type": "linux_processes",
                "user": parts[0],
                "pid": int(parts[1]),
                "cpu_percent": parts[2],
                "mem_percent": parts[3],
                "stat": parts[7],
                "start": parts[8],
                "time": parts[9],
                "command": command,
                "process_path": _first_command_token(command),
                "raw_line": line,
                "evidence_id": evidence_id,
                "line_number": line_number,
                "severity": "warning" if _is_suspicious_process_command(command) else "info",
            }
        )
    return parsed, skipped


def _parse_network_lines(
    lines: list[str],
    *,
    case_id: str,
    evidence_id: str,
    source_start: int,
) -> tuple[list[dict[str, Any]], int]:
    parsed: list[dict[str, Any]] = []
    skipped = 0
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.lower().startswith(("netid ", "proto ")):
            continue
        parts = stripped.split(None, 6)
        if len(parts) < 6 or not parts[0].lower().startswith(("tcp", "udp")):
            skipped += 1
            continue
        if len(parts) >= 7 and parts[1].isdigit() and parts[2].isdigit():
            protocol = parts[0].lower()
            state = parts[5].upper()
            local_endpoint = parts[3]
            remote_endpoint = parts[4]
            process = parts[6]
        else:
            protocol = parts[0].lower()
            state = parts[1].upper()
            local_endpoint = parts[4] if len(parts) > 4 else ""
            remote_endpoint = parts[5] if len(parts) > 5 else ""
            process = parts[6] if len(parts) > 6 else ""
        local_ip, local_port = _split_endpoint(local_endpoint)
        remote_ip, remote_port = _split_endpoint(remote_endpoint)
        severity = "warning" if _network_connection_suspicious(state, local_port, remote_ip, process) else "info"
        parsed.append(
            {
                "event_uid": f"LNET-{evidence_id}-{source_start + len(parsed):06d}",
                "case_id": case_id,
                "source_type": "linux_network",
                "protocol": protocol,
                "state": state,
                "local_address": local_endpoint,
                "local_ip": local_ip,
                "local_port": local_port,
                "remote_address": remote_endpoint,
                "remote_ip": remote_ip,
                "remote_port": remote_port,
                "process": process,
                "raw_line": line,
                "evidence_id": evidence_id,
                "line_number": line_number,
                "severity": severity,
            }
        )
    return parsed, skipped


def _parse_cron_lines(
    lines: list[str],
    *,
    case_id: str,
    evidence_id: str,
    source_start: int,
) -> tuple[list[dict[str, Any]], int]:
    parsed: list[dict[str, Any]] = []
    skipped = 0
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("@"):
            parts = stripped.split(None, 1)
            if len(parts) != 2:
                skipped += 1
                continue
            schedule, command = parts
        else:
            parts = stripped.split(None, 5)
            if len(parts) < 6:
                skipped += 1
                continue
            schedule = " ".join(parts[:5])
            command = parts[5]
        parsed.append(
            {
                "event_uid": f"LCRON-{evidence_id}-{source_start + len(parsed):06d}",
                "case_id": case_id,
                "source_type": "linux_cron",
                "schedule": schedule,
                "command": command,
                "raw_line": line,
                "evidence_id": evidence_id,
                "line_number": line_number,
                "severity": "warning" if _is_suspicious_persistence_command(command) else "info",
            }
        )
    return parsed, skipped


def _parse_systemd_lines(
    lines: list[str],
    *,
    case_id: str,
    evidence_id: str,
    source_start: int,
) -> tuple[list[dict[str, Any]], int]:
    units: list[dict[str, Any]] = []
    skipped = 0
    current: dict[str, Any] | None = None
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("["):
            continue
        lower = stripped.lower()
        if ".service" in lower and (" enabled" in lower or "\tenabled" in lower):
            unit_name = stripped.split()[0]
            current = {
                "event_uid": f"LSVC-{evidence_id}-{source_start + len(units):06d}",
                "case_id": case_id,
                "source_type": "linux_systemd",
                "unit_name": unit_name,
                "enabled": True,
                "exec_start": "",
                "raw_lines": [line],
                "evidence_id": evidence_id,
                "line_number": line_number,
                "severity": "info",
            }
            units.append(current)
            continue
        if stripped.startswith("ExecStart="):
            exec_start = stripped.split("=", 1)[1].strip()
            if current is None:
                current = {
                    "event_uid": f"LSVC-{evidence_id}-{source_start + len(units):06d}",
                    "case_id": case_id,
                    "source_type": "linux_systemd",
                    "unit_name": "unknown.service",
                    "enabled": False,
                    "exec_start": "",
                    "raw_lines": [],
                    "evidence_id": evidence_id,
                    "line_number": line_number,
                    "severity": "info",
                }
                units.append(current)
            current["exec_start"] = exec_start
            current["raw_lines"].append(line)
            current["severity"] = "warning" if _is_suspicious_persistence_command(exec_start) else "info"
            continue
        if "=" in stripped:
            continue
        skipped += 1
    return units, skipped


def _parse_auth_lines(
    lines: list[str],
    *,
    case_id: str,
    evidence_id: str,
    source_start: int,
    assume_year: int | None,
) -> tuple[list[dict[str, Any]], int]:
    parsed: list[dict[str, Any]] = []
    skipped = 0
    for line_number, line in enumerate(lines, start=1):
        match = AUTH_LOG_RE.match(line.strip())
        if match is None:
            skipped += 1
            continue
        event_time = _parse_auth_time(
            match.group("month"),
            match.group("day"),
            match.group("clock"),
            assume_year=assume_year,
        )
        if event_time is None:
            skipped += 1
            continue
        result = "failed" if match.group("raw_result").lower() == "failed" else "accepted"
        parsed.append(
            {
                "event_uid": f"LAUTH-{evidence_id}-{source_start + len(parsed):06d}",
                "case_id": case_id,
                "source_type": "auth_log",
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
        )
    return parsed, skipped


def _build_findings(
    *,
    processes: list[dict[str, Any]],
    network_connections: list[dict[str, Any]],
    cron_entries: list[dict[str, Any]],
    systemd_units: list[dict[str, Any]],
    auth_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for process in processes:
        command = str(process.get("command") or "")
        if _is_suspicious_process_command(command):
            findings.append(
                _finding(
                    len(findings) + 1,
                    "linux_suspicious_process_path",
                    "Suspicious Linux process path observed.",
                    "warning",
                    [process],
                    f"Process command uses suspicious runtime path or hidden executable: {command}",
                )
            )

    for connection in network_connections:
        state = str(connection.get("state") or "")
        remote_ip = str(connection.get("remote_ip") or "")
        if state.startswith("ESTAB") and _is_external_ip(remote_ip):
            findings.append(
                _finding(
                    len(findings) + 1,
                    "linux_suspicious_outbound_connection",
                    "Suspicious Linux outbound connection observed.",
                    "warning",
                    [connection],
                    f"Established outbound connection to external IP {remote_ip}.",
                )
            )
        local_port = connection.get("local_port")
        process = str(connection.get("process") or "")
        if state.startswith("LISTEN") and (
            isinstance(local_port, int) and local_port >= 20000
            or _is_suspicious_process_command(process)
        ):
            findings.append(
                _finding(
                    len(findings) + 1,
                    "linux_suspicious_listener",
                    "Suspicious Linux listener observed.",
                    "warning",
                    [connection],
                    f"Listening service on high or suspicious port {local_port}.",
                )
            )

    for cron in cron_entries:
        command = str(cron.get("command") or "")
        if _is_suspicious_persistence_command(command):
            findings.append(
                _finding(
                    len(findings) + 1,
                    "linux_cron_persistence",
                    "Suspicious cron persistence candidate observed.",
                    "warning",
                    [cron],
                    f"Cron entry launches suspicious command: {command}",
                )
            )

    for unit in systemd_units:
        exec_start = str(unit.get("exec_start") or "")
        if _is_suspicious_persistence_command(exec_start):
            findings.append(
                _finding(
                    len(findings) + 1,
                    "linux_systemd_persistence",
                    "Suspicious systemd persistence candidate observed.",
                    "warning",
                    [unit],
                    f"Systemd unit launches suspicious command: {exec_start}",
                )
            )

    for source_ip, events in sorted(_events_by_source_ip(auth_events).items()):
        burst = _first_burst(
            [event for event in events if event.get("result") == "failed"],
            AUTH_FAILURE_BURST_THRESHOLD,
            BURST_WINDOW,
        )
        if burst:
            findings.append(
                _finding(
                    len(findings) + 1,
                    "linux_auth_failure_burst",
                    "Linux SSH auth failure burst observed.",
                    "warning",
                    burst,
                    f"{len(burst)} failed SSH password events from {source_ip} within 10 minutes.",
                )
            )
    return findings


def _finding(
    index: int,
    kind: str,
    title: str,
    severity: str,
    observations: list[dict[str, Any]],
    reason: str,
) -> dict[str, Any]:
    return {
        "finding_id": f"FIND-LINUX-{index:03d}",
        "kind": kind,
        "title": title,
        "severity": severity,
        "event_uids": _ordered_unique([str(item.get("event_uid") or "") for item in observations]),
        "evidence_ids": _ordered_unique([str(item.get("evidence_id") or "") for item in observations]),
        "reason": reason,
        "advisory": True,
        "confirmed_fact": False,
    }


def _hypothesis_from_finding(index: int, finding: dict[str, Any]) -> dict[str, Any]:
    return {
        "hypothesis_id": f"HYP-LINUX-{index:03d}",
        "hypothesis_type": finding["kind"],
        "title": finding["title"],
        "severity": finding["severity"],
        "finding_id": finding["finding_id"],
        "event_uids": list(finding.get("event_uids", [])),
        "evidence_ids": list(finding.get("evidence_ids", [])),
        "reason": finding["reason"],
        "advisory": True,
        "confirmed_fact": False,
    }


def _analysis_payload(
    *,
    case_id: str,
    commit: bool,
    generated_at: str,
    evidence_items: list[dict[str, Any]],
    processes: list[dict[str, Any]],
    network_connections: list[dict[str, Any]],
    cron_entries: list[dict[str, Any]],
    systemd_units: list[dict[str, Any]],
    auth_events: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    hypotheses: list[dict[str, Any]],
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
            "process_count": len(processes),
            "network_connection_count": len(network_connections),
            "cron_entry_count": len(cron_entries),
            "systemd_unit_count": len(systemd_units),
            "auth_event_count": len(auth_events),
            "finding_count": len(findings),
            "hypothesis_count": len(hypotheses),
            "skipped_count": skipped_count,
        },
        "processes": processes,
        "network_connections": network_connections,
        "cron_entries": cron_entries,
        "systemd_units": systemd_units,
        "auth_events": auth_events,
        "findings": findings,
        "hypotheses": hypotheses,
        "coverage": coverage,
        "blockers": [] if evidence_items else ["no_linux_triage_evidence"],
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
    output_dir = case_dir / "derived" / "linux-triage"
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    disk_payload = _disk_artifact_payload(payload)
    for index in range(1, 1000):
        suffix = "" if index == 1 else f"-{index:03d}"
        output_path = output_dir / f"linux-triage-analysis-{timestamp}{suffix}.json"
        try:
            _write_json_exclusive(output_path, disk_payload)
        except FileExistsError:
            continue
        return {
            "abs_path": str(output_path.resolve()),
            "rel_path": runtime.rel_to_home(output_path).as_posix(),
            "sha256": hashlib.sha256(output_path.read_bytes()).hexdigest(),
        }
    raise RuntimeError("Unable to allocate unique Linux Triage Analysis artifact path")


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


def _first_command_token(command: str) -> str:
    stripped = command.strip().strip("'\"")
    if not stripped:
        return ""
    return stripped.split()[0].strip("'\"")


def _is_suspicious_process_command(command: str) -> bool:
    normalized = command.lower()
    if " (deleted)" in normalized or normalized.endswith(" deleted"):
        return True
    if any(marker in normalized for marker in SUSPICIOUS_PATH_MARKERS):
        return True
    return re.search(r"(^|\s)/[^ \t]*/\.[^/ \t]+", normalized) is not None


def _is_suspicious_persistence_command(command: str) -> bool:
    normalized = command.lower()
    return _is_suspicious_process_command(normalized) or any(
        marker in normalized for marker in SUSPICIOUS_COMMAND_MARKERS
    )


def _network_connection_suspicious(
    state: str,
    local_port: int | None,
    remote_ip: str,
    process: str,
) -> bool:
    if state.startswith("ESTAB") and _is_external_ip(remote_ip):
        return True
    if state.startswith("LISTEN") and isinstance(local_port, int) and local_port >= 20000:
        return True
    return _is_suspicious_process_command(process)


def _split_endpoint(value: str) -> tuple[str, int | None]:
    normalized = value.strip().strip("[]")
    if not normalized or normalized in {"*", "*:*"}:
        return "", None
    if normalized.endswith(":*"):
        return normalized[:-2], None
    if ":" not in normalized:
        return normalized, None
    host, port_text = normalized.rsplit(":", 1)
    try:
        port = int(port_text)
    except ValueError:
        port = None
    return host.strip("[]"), port


def _is_external_ip(value: str) -> bool:
    if not value or value in {"*", "0.0.0.0"}:
        return False
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    if ip.version != 4:
        return not (ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified)
    first = int(str(ip).split(".", 1)[0])
    second = int(str(ip).split(".")[1])
    if first == 10 or first == 127 or first == 0 or first >= 224:
        return False
    if first == 172 and 16 <= second <= 31:
        return False
    if first == 192 and second == 168:
        return False
    if first == 169 and second == 254:
        return False
    return True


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
