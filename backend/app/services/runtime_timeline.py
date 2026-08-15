from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from app.core.paths import RuntimePaths
from app.services.timeline import build_case_timeline


TIMELINE_READ_SCHEMA_VERSION = "traceusb.evidence_timeline.v1"
TIMELINE_READ_MAX_EVIDENCE_IDS = 20
TIMELINE_READ_MAX_EVENTS = 100

_EVENT_FIELDS = (
    "ts",
    "kind",
    "ref_id",
    "title",
    "summary",
    "source_type",
    "audit_action",
    "command_id",
    "task_id",
    "rel_path",
    "severity",
    "time_source",
    "event_id",
    "provider",
    "channel",
)


def read_evidence_timeline(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_ids: Iterable[str],
    source_types: Iterable[str],
    start_time: datetime | None,
    end_time: datetime | None,
    order: str,
    limit: int,
) -> dict[str, Any]:
    requested_evidence_ids = sorted(set(evidence_ids))
    requested_set = set(requested_evidence_ids)
    selected_source_types = list(dict.fromkeys(source_types))
    timeline = build_case_timeline(
        runtime,
        case_id,
        source_types=selected_source_types,
    )

    evidence_scoped: list[tuple[dict[str, Any], list[str]]] = []
    for event in timeline.get("events", []):
        if not isinstance(event, dict):
            continue
        event_refs = sorted(
            {
                str(value)
                for value in event.get("evidence_ids", [])
                if str(value) in requested_set
            }
        )
        if event_refs:
            evidence_scoped.append((event, event_refs))

    window_excluded_count = 0
    timestamp_unavailable_count = 0
    matched: list[tuple[dict[str, Any], list[str], datetime | None]] = []
    for event, event_refs in evidence_scoped:
        timestamp = _parse_timestamp(event.get("ts"))
        if (start_time is not None or end_time is not None) and timestamp is None:
            timestamp_unavailable_count += 1
            continue
        if start_time is not None and timestamp is not None:
            if timestamp < _as_utc(start_time):
                window_excluded_count += 1
                continue
        if end_time is not None and timestamp is not None:
            if timestamp > _as_utc(end_time):
                window_excluded_count += 1
                continue
        matched.append((event, event_refs, timestamp))

    dated = [item for item in matched if item[2] is not None]
    undated = [item for item in matched if item[2] is None]
    dated.sort(
        key=lambda item: (
            item[2],
            int(item[0].get("sort_index") or 0),
            str(item[0].get("kind") or ""),
            str(item[0].get("ref_id") or ""),
        ),
        reverse=order == "desc",
    )
    undated.sort(
        key=lambda item: (
            int(item[0].get("sort_index") or 0),
            str(item[0].get("kind") or ""),
            str(item[0].get("ref_id") or ""),
        ),
        reverse=order == "desc",
    )
    matched = [*dated, *undated]

    returned = matched[:limit]
    events = [
        _project_event(event, event_refs, result_index=index)
        for index, (event, event_refs, _timestamp) in enumerate(returned)
    ]
    covered_evidence_ids = sorted(
        {
            evidence_id
            for _event, refs, _timestamp in matched
            for evidence_id in refs
        }
    )
    covered_set = set(covered_evidence_ids)
    no_event_evidence_ids = [
        evidence_id
        for evidence_id in requested_evidence_ids
        if evidence_id not in covered_set
    ]
    matched_count = len(matched)

    return {
        "content_type": "evidence_timeline",
        "schema_version": TIMELINE_READ_SCHEMA_VERSION,
        "requested_evidence_ids": requested_evidence_ids,
        "covered_evidence_ids": covered_evidence_ids,
        "no_event_evidence_ids": no_event_evidence_ids,
        "source_types": selected_source_types,
        "start_time": _iso_utc(start_time),
        "end_time": _iso_utc(end_time),
        "window_inclusive": True,
        "order": order,
        "limit": limit,
        "evidence_scoped_event_count": len(evidence_scoped),
        "matched_event_count": matched_count,
        "returned_event_count": len(events),
        "window_excluded_count": window_excluded_count,
        "timestamp_unavailable_count": timestamp_unavailable_count,
        "truncated": matched_count > len(events),
        "events": events,
        "coverage": {
            "evidence_scope_explicit": True,
            "source_scope_bounded": True,
            "time_window_explicit": start_time is not None or end_time is not None,
            "negative_observation": matched_count == 0,
            "absence_not_proven": True,
            "zero_event_scope_only": True,
        },
        "advisory_only": True,
        "confirmed_fact": False,
        "raw_evidence_included": False,
        "absolute_paths_included": False,
    }


def _project_event(
    event: dict[str, Any],
    evidence_refs: list[str],
    *,
    result_index: int,
) -> dict[str, Any]:
    return {
        **{field: event.get(field) for field in _EVENT_FIELDS},
        "evidence_refs": evidence_refs,
        "result_index": result_index,
        "advisory_only": True,
        "confirmed_fact": False,
    }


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
    return _as_utc(parsed)


def _as_utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)


def _iso_utc(value: datetime | None) -> str | None:
    return _as_utc(value).isoformat() if value is not None else None


__all__ = [
    "TIMELINE_READ_MAX_EVENTS",
    "TIMELINE_READ_MAX_EVIDENCE_IDS",
    "TIMELINE_READ_SCHEMA_VERSION",
    "read_evidence_timeline",
]
