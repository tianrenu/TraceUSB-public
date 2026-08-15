from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.core.paths import RuntimePaths
from app.services.case_read import list_audit_events, list_commands, list_evidence
from app.services.linux_triage_analysis import load_linux_triage_analysis_artifacts
from app.services.web_log_analysis import load_web_log_analysis_artifacts
from app.services.windows_events import load_derived_windows_event_artifacts


ALLOWED_SOURCE_TYPES = (
    "evidence",
    "command",
    "audit",
    "windows_event",
    "web_event",
    "linux_event",
)
KIND_ORDER = {
    "evidence": 0,
    "windows_event": 1,
    "web_event": 2,
    "linux_event": 3,
    "command": 4,
    "audit": 5,
}
EVIDENCE_REF_KEYS = {
    "evidence_id",
    "evidence_ids",
    "evidence_refs",
    "supporting_evidence_ids",
    "manifest_evidence_id",
    "command_evidence_ids",
    "new_evidence_id",
    "related_evidence_id",
}


def build_case_timeline(
    runtime: RuntimePaths,
    case_id: str,
    source_types: list[str] | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    selected_sources = _normalize_source_types(source_types)
    if limit is not None and limit < 1:
        raise ValueError("Timeline limit must be positive")

    events: list[dict[str, Any]] = []
    if "evidence" in selected_sources:
        events.extend(_event_from_evidence(item) for item in list_evidence(runtime, case_id))
    if "windows_event" in selected_sources:
        for artifact in load_derived_windows_event_artifacts(runtime, case_id):
            events.extend(_events_from_windows_event_artifact(artifact))
    if "web_event" in selected_sources:
        for artifact in load_web_log_analysis_artifacts(runtime, case_id):
            events.extend(_events_from_web_log_analysis_artifact(artifact))
    if "linux_event" in selected_sources:
        for artifact in load_linux_triage_analysis_artifacts(runtime, case_id):
            events.extend(_events_from_linux_triage_analysis_artifact(artifact))
    if "command" in selected_sources:
        events.extend(_event_from_command(item) for item in list_commands(runtime, case_id))
    if "audit" in selected_sources:
        events.extend(_event_from_audit(item) for item in list_audit_events(runtime, case_id))

    sorted_events = sorted(events, key=_event_sort_key)
    for index, event in enumerate(sorted_events):
        event["sort_index"] = index
    if limit is not None:
        sorted_events = sorted_events[:limit]

    return {
        "case_id": case_id,
        "events": sorted_events,
        "source_types": selected_sources,
        "total_events": len(sorted_events),
    }


def _normalize_source_types(source_types: list[str] | None) -> list[str]:
    if source_types is None:
        return list(ALLOWED_SOURCE_TYPES)
    normalized: list[str] = []
    for source_type in source_types:
        value = str(source_type).strip().lower()
        if not value:
            continue
        if value not in ALLOWED_SOURCE_TYPES:
            raise ValueError(f"Unsupported timeline source type: {value}")
        if value not in normalized:
            normalized.append(value)
    return normalized or list(ALLOWED_SOURCE_TYPES)


def _event_from_evidence(item: dict[str, Any]) -> dict[str, Any]:
    evidence_id = item.get("evidence_id", "")
    source_type = item.get("source_type", "")
    filename = item.get("original_filename", "")
    return _base_event(
        ts=item.get("created_at"),
        kind="evidence",
        ref_id=evidence_id,
        title=f"Evidence {evidence_id} imported as {source_type}.",
        summary=filename,
        evidence_ids=[evidence_id] if evidence_id else [],
        source_type=source_type,
        rel_path=item.get("stored_rel_path", ""),
        abs_path=item.get("stored_abs_path", ""),
    )


def _event_from_command(item: dict[str, Any]) -> dict[str, Any]:
    command_id = item.get("command_id", "")
    evidence_id = item.get("evidence_id", "")
    exit_code = item.get("exit_code")
    ts = item.get("started_at") or item.get("finished_at")
    return _base_event(
        ts=ts,
        kind="command",
        ref_id=command_id,
        title=(
            f"Command {command_id} executed by {item.get('generated_by', '')} "
            f"with exit_code={exit_code}."
        ),
        summary=str(item.get("command_text", "")),
        evidence_ids=[evidence_id] if evidence_id else [],
        source_type=str(item.get("generated_by", "")),
        command_id=command_id,
        task_id=str(item.get("task_id") or ""),
        rel_path=str(item.get("evidence_rel_path") or item.get("stdout_rel_path") or ""),
        abs_path=str(item.get("evidence_abs_path") or item.get("stdout_abs_path") or ""),
        severity=_command_severity(exit_code),
    )


def _events_from_windows_event_artifact(artifact: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    rel_path = str(artifact.get("rel_path") or "")
    abs_path = str(artifact.get("abs_path") or "")
    for item in artifact.get("events", []):
        if not isinstance(item, dict):
            continue
        evidence_id = str(item.get("evidence_id") or artifact.get("evidence_id") or "")
        event_id = item.get("event_id")
        channel = str(item.get("channel") or "Windows Event Log")
        result.append(
            _base_event(
                ts=item.get("event_time"),
                kind="windows_event",
                ref_id=str(item.get("event_uid") or ""),
                title=f"Windows Event {event_id or 'unknown'} observed in {channel}.",
                summary=str(item.get("message") or item.get("summary") or ""),
                evidence_ids=[evidence_id] if evidence_id else [],
                source_type="windows_event",
                rel_path=rel_path,
                abs_path=abs_path,
                severity=str(item.get("severity") or "info"),
                time_source="event_level",
                event_id=event_id,
                provider=str(item.get("provider") or ""),
                channel=channel,
            )
        )
    return result


def _events_from_web_log_analysis_artifact(artifact: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    artifact_info = artifact.get("artifact") if isinstance(artifact.get("artifact"), dict) else {}
    rel_path = str(artifact_info.get("rel_path") or "")
    abs_path = str(artifact_info.get("abs_path") or "")

    for item in artifact.get("web_events", []):
        if not isinstance(item, dict):
            continue
        evidence_id = str(item.get("evidence_id") or "")
        method = str(item.get("method") or "")
        uri = str(item.get("uri") or "")
        status = item.get("status")
        result.append(
            _base_event(
                ts=item.get("event_time"),
                kind="web_event",
                ref_id=str(item.get("event_uid") or ""),
                title=f"Web access event observed from {item.get('source_ip') or 'unknown source'}.",
                summary=f"{method} {uri} status={status}",
                evidence_ids=[evidence_id] if evidence_id else [],
                source_type="web_event",
                rel_path=rel_path,
                abs_path=abs_path,
                severity=str(item.get("severity") or "info"),
                time_source="event_level",
                provider="web_log_analysis",
                channel="web_log",
            )
        )

    for item in artifact.get("auth_events", []):
        if not isinstance(item, dict):
            continue
        evidence_id = str(item.get("evidence_id") or "")
        result.append(
            _base_event(
                ts=item.get("event_time"),
                kind="web_event",
                ref_id=str(item.get("event_uid") or ""),
                title=f"Auth log event observed from {item.get('source_ip') or 'unknown source'}.",
                summary=(
                    f"{item.get('result') or 'unknown'} SSH password event "
                    f"for {item.get('username') or 'unknown user'}"
                ),
                evidence_ids=[evidence_id] if evidence_id else [],
                source_type="web_event",
                rel_path=rel_path,
                abs_path=abs_path,
                severity=str(item.get("severity") or "info"),
                time_source="event_level",
                provider="web_log_analysis",
                channel="auth_log",
            )
        )

    event_time_by_uid = {
        str(item.get("event_uid")): item.get("event_time")
        for item in [*artifact.get("web_events", []), *artifact.get("auth_events", [])]
        if isinstance(item, dict)
    }
    for item in [*artifact.get("findings", []), *artifact.get("correlations", [])]:
        if not isinstance(item, dict):
            continue
        event_uids = [str(uid) for uid in item.get("event_uids", []) if uid]
        ts = next((event_time_by_uid.get(uid) for uid in event_uids if event_time_by_uid.get(uid)), None)
        ref_id = str(item.get("finding_id") or item.get("correlation_id") or "")
        kind = str(item.get("kind") or item.get("hypothesis_type") or "observation")
        result.append(
            _base_event(
                ts=ts,
                kind="web_event",
                ref_id=ref_id,
                title=f"Web Log Analysis {kind} observation recorded.",
                summary=str(item.get("reason") or item.get("title") or ""),
                evidence_ids=[
                    str(evidence_id)
                    for evidence_id in item.get("evidence_ids", [])
                    if evidence_id
                ],
                source_type="web_event",
                rel_path=rel_path,
                abs_path=abs_path,
                severity=str(item.get("severity") or "warning"),
                time_source="event_level",
                provider="web_log_analysis",
                channel="web_log_analysis",
            )
        )

    return result


def _events_from_linux_triage_analysis_artifact(artifact: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    artifact_info = artifact.get("artifact") if isinstance(artifact.get("artifact"), dict) else {}
    rel_path = str(artifact_info.get("rel_path") or "")
    abs_path = str(artifact_info.get("abs_path") or "")
    generated_at = str(artifact.get("generated_at") or "")

    observation_specs = (
        ("processes", "linux_processes", _linux_process_summary),
        ("network_connections", "linux_network", _linux_network_summary),
        ("cron_entries", "linux_cron", _linux_cron_summary),
        ("systemd_units", "linux_systemd", _linux_systemd_summary),
    )
    for collection_key, channel, summary_builder in observation_specs:
        for item in artifact.get(collection_key, []):
            if not isinstance(item, dict):
                continue
            evidence_id = str(item.get("evidence_id") or "")
            result.append(
                _base_event(
                    ts=generated_at,
                    kind="linux_event",
                    ref_id=str(item.get("event_uid") or ""),
                    title=f"Linux {channel} observation recorded.",
                    summary=summary_builder(item),
                    evidence_ids=[evidence_id] if evidence_id else [],
                    source_type="linux_event",
                    rel_path=rel_path,
                    abs_path=abs_path,
                    severity=str(item.get("severity") or "info"),
                    time_source="artifact_level",
                    provider="linux_triage_analysis",
                    channel=channel,
                )
            )

    for item in artifact.get("auth_events", []):
        if not isinstance(item, dict):
            continue
        evidence_id = str(item.get("evidence_id") or "")
        result.append(
            _base_event(
                ts=item.get("event_time"),
                kind="linux_event",
                ref_id=str(item.get("event_uid") or ""),
                title=f"Linux auth log event observed from {item.get('source_ip') or 'unknown source'}.",
                summary=(
                    f"{item.get('result') or 'unknown'} SSH password event "
                    f"for {item.get('username') or 'unknown user'}"
                ),
                evidence_ids=[evidence_id] if evidence_id else [],
                source_type="linux_event",
                rel_path=rel_path,
                abs_path=abs_path,
                severity=str(item.get("severity") or "info"),
                time_source="event_level",
                provider="linux_triage_analysis",
                channel="auth_log",
            )
        )

    for item in [*artifact.get("findings", []), *artifact.get("hypotheses", [])]:
        if not isinstance(item, dict):
            continue
        ref_id = str(item.get("finding_id") or item.get("hypothesis_id") or "")
        kind = str(item.get("kind") or item.get("hypothesis_type") or "observation")
        result.append(
            _base_event(
                ts=generated_at,
                kind="linux_event",
                ref_id=ref_id,
                title=f"Linux Triage {kind} observation recorded.",
                summary=str(item.get("reason") or item.get("title") or ""),
                evidence_ids=[
                    str(evidence_id)
                    for evidence_id in item.get("evidence_ids", [])
                    if evidence_id
                ],
                source_type="linux_event",
                rel_path=rel_path,
                abs_path=abs_path,
                severity=str(item.get("severity") or "warning"),
                time_source="artifact_level",
                provider="linux_triage_analysis",
                channel="linux_triage_analysis",
            )
        )

    return result


def _linux_process_summary(item: dict[str, Any]) -> str:
    return f"pid={item.get('pid')} user={item.get('user')} command={item.get('command')}"


def _linux_network_summary(item: dict[str, Any]) -> str:
    return (
        f"{item.get('protocol')} {item.get('state')} "
        f"{item.get('local_address')} -> {item.get('remote_address')} "
        f"{item.get('process') or ''}"
    ).strip()


def _linux_cron_summary(item: dict[str, Any]) -> str:
    return f"{item.get('schedule')} {item.get('command')}"


def _linux_systemd_summary(item: dict[str, Any]) -> str:
    return f"{item.get('unit_name')} ExecStart={item.get('exec_start')}"


def _event_from_audit(item: dict[str, Any]) -> dict[str, Any]:
    details = item.get("details") if isinstance(item.get("details"), dict) else {}
    action_type = str(item.get("action_type", ""))
    audit_id = str(item.get("audit_id", ""))
    evidence_ids = _extract_evidence_ids(details)
    return _base_event(
        ts=item.get("created_at"),
        kind="audit",
        ref_id=audit_id,
        title=f"Audit {action_type} recorded.",
        summary=_audit_summary(item, details),
        evidence_ids=evidence_ids,
        source_type="audit",
        audit_action=action_type,
        command_id=str(details.get("command_id") or ""),
        task_id=str(details.get("task_id") or ""),
        rel_path=_first_detail_path(details, "rel_path"),
        abs_path=_first_detail_path(details, "abs_path"),
        severity="warning" if action_type.endswith(".blocked") else "info",
    )


def _base_event(
    *,
    ts: str | None,
    kind: str,
    ref_id: str,
    title: str,
    summary: str,
    evidence_ids: list[str],
    source_type: str = "",
    audit_action: str = "",
    command_id: str = "",
    task_id: str = "",
    rel_path: str = "",
    abs_path: str = "",
    severity: str = "info",
    time_source: str = "record_level",
    event_id: int | None = None,
    provider: str = "",
    channel: str = "",
) -> dict[str, Any]:
    return {
        "ts": ts,
        "kind": kind,
        "ref_id": ref_id,
        "title": title,
        "summary": summary,
        "evidence_ids": _ordered_unique(evidence_ids),
        "source_type": source_type,
        "audit_action": audit_action,
        "command_id": command_id,
        "task_id": task_id,
        "rel_path": rel_path,
        "abs_path": abs_path,
        "severity": severity,
        "time_source": time_source,
        "event_id": event_id,
        "provider": provider,
        "channel": channel,
        "sort_index": 0,
    }


def _event_sort_key(event: dict[str, Any]) -> tuple[int, datetime, int, str]:
    parsed = _parse_timestamp(event.get("ts"))
    null_rank = 1 if parsed is None else 0
    timestamp = parsed or datetime.max.replace(tzinfo=timezone.utc)
    return (
        null_rank,
        timestamp,
        KIND_ORDER.get(str(event.get("kind", "")), 99),
        str(event.get("ref_id", "")),
    )


def _parse_timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _extract_evidence_ids(value: Any) -> list[str]:
    refs: list[str] = []

    def visit(current: Any, key: str = "") -> None:
        if isinstance(current, dict):
            for child_key, child_value in current.items():
                visit(child_value, str(child_key))
            return
        if isinstance(current, list):
            for item in current:
                visit(item, key)
            return
        if key in EVIDENCE_REF_KEYS and isinstance(current, str) and current.startswith("EV-"):
            refs.append(current)

    visit(value)
    return _ordered_unique(refs)


def _first_detail_path(details: dict[str, Any], suffix: str) -> str:
    keys = [
        suffix,
        f"stored_{suffix}",
        f"evidence_{suffix}",
        f"stdout_{suffix}",
        f"stderr_{suffix}",
        f"manifest_{suffix}",
        f"json_{suffix}",
        f"markdown_{suffix}",
    ]
    for key in keys:
        value = details.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def _audit_summary(item: dict[str, Any], details: dict[str, Any]) -> str:
    message = details.get("message")
    if isinstance(message, str) and message:
        return message
    target = item.get("target")
    if isinstance(target, str) and target:
        return target
    for key in ("match_count", "created_edge_ids", "created_node_ids", "status"):
        value = details.get(key)
        if value:
            return f"{key}={value}"
    return str(details) if details else ""


def _command_severity(exit_code: Any) -> str:
    if exit_code is None:
        return "info"
    return "success" if exit_code == 0 else "warning"


def _ordered_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result
