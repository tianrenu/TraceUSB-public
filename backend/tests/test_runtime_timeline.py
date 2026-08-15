from __future__ import annotations

import json
from datetime import datetime

from app.core.paths import RuntimePaths
from app.services import runtime_timeline


def _event(
    ref_id: str,
    ts: str | None,
    *,
    evidence_ids: list[str],
    sort_index: int,
) -> dict[str, object]:
    return {
        "ts": ts,
        "kind": "windows_event",
        "ref_id": ref_id,
        "title": f"Event {ref_id}",
        "summary": f"summary {ref_id}",
        "evidence_ids": evidence_ids,
        "source_type": "windows_event",
        "rel_path": f"cases/CASE-TIMELINE/evidence/derived/{ref_id}.json",
        "abs_path": f"C:/must-not-leak/{ref_id}.json",
        "sort_index": sort_index,
        "raw_message": "must-not-leak",
    }


def test_read_evidence_timeline_orders_bounds_and_projects_safe_fields(
    tmp_path,
    monkeypatch,
):
    events = [
        _event(
            "EVT-OLD",
            "2026-07-10T00:00:00+00:00",
            evidence_ids=["EV-A"],
            sort_index=0,
        ),
        _event(
            "EVT-NEW-A",
            "2026-07-10T02:00:00+00:00",
            evidence_ids=["EV-A", "EV-B"],
            sort_index=1,
        ),
        _event(
            "EVT-NEW-B",
            "2026-07-10T02:00:00+00:00",
            evidence_ids=["EV-B"],
            sort_index=2,
        ),
        _event(
            "EVT-NO-TIME",
            None,
            evidence_ids=["EV-A"],
            sort_index=3,
        ),
        _event(
            "EVT-OUT-OF-SCOPE",
            "2026-07-10T03:00:00+00:00",
            evidence_ids=["EV-C"],
            sort_index=4,
        ),
    ]
    monkeypatch.setattr(
        runtime_timeline,
        "build_case_timeline",
        lambda *_args, **_kwargs: {"events": events},
    )

    result = runtime_timeline.read_evidence_timeline(
        RuntimePaths.from_home(tmp_path),
        "CASE-TIMELINE",
        evidence_ids=["EV-B", "EV-A"],
        source_types=["windows_event"],
        start_time=None,
        end_time=None,
        order="desc",
        limit=3,
    )

    assert [item["ref_id"] for item in result["events"]] == [
        "EVT-NEW-B",
        "EVT-NEW-A",
        "EVT-OLD",
    ]
    assert result["matched_event_count"] == 4
    assert result["returned_event_count"] == 3
    assert result["truncated"] is True
    assert result["covered_evidence_ids"] == ["EV-A", "EV-B"]
    assert result["no_event_evidence_ids"] == []
    serialized = json.dumps(result, ensure_ascii=False)
    assert "C:/must-not-leak" not in serialized
    assert "raw_message" not in serialized
    assert "must-not-leak" not in serialized


def test_read_evidence_timeline_window_is_inclusive_and_counts_unknown_time(
    tmp_path,
    monkeypatch,
):
    events = [
        _event(
            "EVT-START",
            "2026-07-10T08:00:00+08:00",
            evidence_ids=["EV-A"],
            sort_index=0,
        ),
        _event(
            "EVT-END",
            "2026-07-10T09:00:00+08:00",
            evidence_ids=["EV-A"],
            sort_index=1,
        ),
        _event(
            "EVT-LATE",
            "2026-07-10T09:00:00.000001+08:00",
            evidence_ids=["EV-A"],
            sort_index=2,
        ),
        _event(
            "EVT-NO-TIME",
            "not-a-timestamp",
            evidence_ids=["EV-B"],
            sort_index=3,
        ),
    ]
    monkeypatch.setattr(
        runtime_timeline,
        "build_case_timeline",
        lambda *_args, **_kwargs: {"events": events},
    )

    result = runtime_timeline.read_evidence_timeline(
        RuntimePaths.from_home(tmp_path),
        "CASE-TIMELINE",
        evidence_ids=["EV-A", "EV-B"],
        source_types=["windows_event"],
        start_time=datetime.fromisoformat("2026-07-10T08:00:00+08:00"),
        end_time=datetime.fromisoformat("2026-07-10T09:00:00+08:00"),
        order="asc",
        limit=100,
    )

    assert [item["ref_id"] for item in result["events"]] == [
        "EVT-START",
        "EVT-END",
    ]
    assert result["window_excluded_count"] == 1
    assert result["timestamp_unavailable_count"] == 1
    assert result["covered_evidence_ids"] == ["EV-A"]
    assert result["no_event_evidence_ids"] == ["EV-B"]
    assert result["start_time"] == "2026-07-10T00:00:00+00:00"
    assert result["end_time"] == "2026-07-10T01:00:00+00:00"
    assert result["window_inclusive"] is True


def test_read_evidence_timeline_preserves_existing_naive_timestamp_as_utc_semantics(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        runtime_timeline,
        "build_case_timeline",
        lambda *_args, **_kwargs: {
            "events": [
                _event(
                    "EVT-NAIVE",
                    "2026-07-10T00:30:00",
                    evidence_ids=["EV-A"],
                    sort_index=0,
                )
            ]
        },
    )

    result = runtime_timeline.read_evidence_timeline(
        RuntimePaths.from_home(tmp_path),
        "CASE-TIMELINE",
        evidence_ids=["EV-A"],
        source_types=["windows_event"],
        start_time=datetime.fromisoformat("2026-07-10T00:30:00+00:00"),
        end_time=datetime.fromisoformat("2026-07-10T00:30:00+00:00"),
        order="asc",
        limit=10,
    )

    assert result["matched_event_count"] == 1
    assert result["timestamp_unavailable_count"] == 0
    assert result["events"][0]["ref_id"] == "EVT-NAIVE"
    assert result["events"][0]["result_index"] == 0
