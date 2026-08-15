# Event-Level Timeline Parser v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a bounded Windows Event Log export parser that writes Evidence-backed derived event artifacts and merges event-level timestamps into the existing Timeline.

**Architecture:** Implement `app/services/windows_events.py` as a focused derived-artifact parser for Quick Triage-style JSON and compatible CSV exports. Add `POST /api/cases/{case_id}/events/parse`, extend Timeline to read `cases/<case_id>/derived/events/*.events.json`, and keep parsed rows as `windows_event` observations rather than confirmed facts or Graph mutations.

**Tech Stack:** Python stdlib JSON/CSV/date parsing, FastAPI, existing SQLite case records, pytest, existing portable smoke script.

---

## Current Constraints

- Workspace is not a Git repository; replace commit steps with file checkpoints.
- Do not add command restrictions, approval gates, or default redaction.
- Do not log, display, or write real `MiniMax_API_KEY`, `.env`, token, password, or private key content.
- Do not parse native binary `.evtx` in this slice.
- Do not add binary dependencies such as `python-evtx`.
- Do not add new case.db tables.
- Do not create Graph nodes, Graph edges, Tasks, blockers, or confirmed facts from parsed event rows.
- v1 parser scope is JSON + CSV Windows Event Log exports only.

## Files

- Create: `D:\Projects\TraceUSB\backend\app\services\windows_events.py`
- Create: `D:\Projects\TraceUSB\backend\app\api\events.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_windows_event_parser.py`
- Modify: `D:\Projects\TraceUSB\backend\app\main.py`
- Modify: `D:\Projects\TraceUSB\backend\app\services\timeline.py`
- Modify: `D:\Projects\TraceUSB\backend\app\services\log_import.py`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_timeline.py`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_reports.py`
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`
- Add: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-001\14_windows_security_events.json`
- Modify: `D:\Projects\TraceUSB\docs\design\08_LOG_IMPORT_AND_PARSING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\11_REPORT_GENERATOR.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

## Task 1: Fixture, Source Type, and Parser Test Skeleton

**Files:**
- Add: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-001\14_windows_security_events.json`
- Modify: `D:\Projects\TraceUSB\backend\app\services\log_import.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_windows_event_parser.py`
- Later create: `D:\Projects\TraceUSB\backend\app\services\windows_events.py`

- [ ] **Step 1: Add Windows event export fixture**

Create `samples/scenarios/multi-hop-trace-001/14_windows_security_events.json`:

```json
[
  {
    "TimeCreated": "2026-06-24T02:09:18Z",
    "Id": 4625,
    "ProviderName": "Microsoft-Windows-Security-Auditing",
    "LevelDisplayName": "Information",
    "LogName": "Security",
    "MachineName": "WIN-FIN-023",
    "RecordId": 991201,
    "Message": "An account failed to log on. Account Name: svc-finance Source Network Address: 203.0.113.23"
  },
  {
    "TimeCreated": "2026-06-24T02:12:44Z",
    "Id": 4624,
    "ProviderName": "Microsoft-Windows-Security-Auditing",
    "LevelDisplayName": "Information",
    "LogName": "Security",
    "MachineName": "WIN-FIN-023",
    "RecordId": 991245,
    "Message": "An account was successfully logged on. Account Name: svc-finance Logon Type: 3"
  },
  {
    "TimeCreated": "2026-06-24T02:13:02Z",
    "Id": 4688,
    "ProviderName": "Microsoft-Windows-Security-Auditing",
    "LevelDisplayName": "Information",
    "LogName": "Security",
    "MachineName": "WIN-FIN-023",
    "RecordId": 991300,
    "Message": "A new process has been created. New Process Name: C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"
  },
  {
    "TimeCreated": "",
    "Id": "",
    "ProviderName": "Microsoft-Windows-Security-Auditing",
    "LevelDisplayName": "Warning",
    "LogName": "Security",
    "MachineName": "WIN-FIN-023",
    "Message": ""
  }
]
```

- [ ] **Step 2: Add source type for Windows event exports**

In `backend/app/services/log_import.py`, add `"windows_event_log"` to `ALLOWED_SOURCE_TYPES` near the existing Windows source types:

```python
    "windows_scheduled_tasks",
    "windows_event_log",
    "web_log",
```

- [ ] **Step 3: Write failing parser tests**

Create `backend/tests/test_windows_event_parser.py`:

```python
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import GraphEdgeRecord, GraphNodeRecord, TaskRecord
from app.db.session import create_session
from app.main import app
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.windows_events import (
    WINDOWS_EVENT_PARSER_NAME,
    normalize_windows_event_rows,
    parse_windows_event_evidence,
)


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "samples" / "scenarios" / "multi-hop-trace-001" / "14_windows_security_events.json"


def _workspace_with_event_evidence(tmp_path: Path, case_id: str = "CASE-20260628-events"):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(
        runtime=runtime,
        case_id=case_id,
        name="Windows Event Parser",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime=runtime,
        case_id=case_id,
        source_path=FIXTURE,
        source_type="windows_event_log",
    )
    return runtime, evidence


def test_normalize_windows_event_rows_handles_quick_triage_json_shape():
    rows = [
        {
            "TimeCreated": "2026-06-24T02:09:18Z",
            "Id": 4625,
            "ProviderName": "Microsoft-Windows-Security-Auditing",
            "LevelDisplayName": "Information",
            "LogName": "Security",
            "MachineName": "WIN-FIN-023",
            "RecordId": 991201,
            "Message": "An account failed to log on.",
        }
    ]

    result = normalize_windows_event_rows(
        rows,
        case_id="CASE-20260628-events",
        evidence_id="EV-20260628-0001",
        max_events=500,
    )

    assert result["event_count"] == 1
    event = result["events"][0]
    assert event["event_uid"] == "WEV-EV-20260628-0001-000001"
    assert event["event_time"] == "2026-06-24T02:09:18+00:00"
    assert event["time_source"] == "event_level"
    assert event["time_uncertain"] is False
    assert event["event_id"] == 4625
    assert event["channel"] == "Security"
    assert event["provider"] == "Microsoft-Windows-Security-Auditing"
    assert event["summary"] == "Windows Event 4625 observed in Security."
    assert event["parser_name"] == WINDOWS_EVENT_PARSER_NAME


def test_parse_windows_event_evidence_preview_is_read_only(tmp_path: Path):
    runtime, evidence = _workspace_with_event_evidence(tmp_path, "CASE-20260628-eventprev")

    result = parse_windows_event_evidence(
        runtime,
        "CASE-20260628-eventprev",
        evidence.evidence_id,
        preview=True,
    )

    artifact = tmp_path / "cases" / "CASE-20260628-eventprev" / "derived" / "events" / f"{evidence.evidence_id}.events.json"
    audits = list_audit_events(runtime, "CASE-20260628-eventprev")
    assert result["status"] == "parsed_with_warnings"
    assert result["event_count"] == 3
    assert result["skipped_count"] == 1
    assert result["truncated"] is False
    assert result["events"][0]["evidence_id"] == evidence.evidence_id
    assert artifact.exists() is False
    assert all(event["action_type"] != "windows_events.parsed" for event in audits)


def test_parse_windows_event_evidence_commit_writes_derived_artifact_and_audit(tmp_path: Path):
    runtime, evidence = _workspace_with_event_evidence(tmp_path, "CASE-20260628-eventcommit")

    result = parse_windows_event_evidence(
        runtime,
        "CASE-20260628-eventcommit",
        evidence.evidence_id,
        preview=False,
    )

    artifact = Path(result["abs_path"])
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    audits = list_audit_events(runtime, "CASE-20260628-eventcommit")
    parse_audits = [event for event in audits if event["action_type"] == "windows_events.parsed"]
    assert artifact.is_file()
    assert result["rel_path"] == f"cases/CASE-20260628-eventcommit/derived/events/{evidence.evidence_id}.events.json"
    assert result["sha256"]
    assert payload["source_sha256"] == evidence.sha256
    assert payload["event_count"] == 3
    assert len(parse_audits) == 1
    assert parse_audits[0]["details"]["evidence_id"] == evidence.evidence_id
    assert parse_audits[0]["details"]["event_count"] == 3


def test_windows_event_parser_does_not_create_graph_or_tasks(tmp_path: Path):
    runtime, evidence = _workspace_with_event_evidence(tmp_path, "CASE-20260628-eventnograph")
    db_path = tmp_path / "cases" / "CASE-20260628-eventnograph" / "case.db"
    with create_session(db_path) as session:
        before_nodes = len(session.exec(select(GraphNodeRecord)).all())
        before_edges = len(session.exec(select(GraphEdgeRecord)).all())
        before_tasks = len(session.exec(select(TaskRecord)).all())

    parse_windows_event_evidence(
        runtime,
        "CASE-20260628-eventnograph",
        evidence.evidence_id,
        preview=False,
    )

    with create_session(db_path) as session:
        assert len(session.exec(select(GraphNodeRecord)).all()) == before_nodes
        assert len(session.exec(select(GraphEdgeRecord)).all()) == before_edges
        assert len(session.exec(select(TaskRecord)).all()) == before_tasks


def test_windows_event_parser_api_contract(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    runtime, evidence = _workspace_with_event_evidence(tmp_path, "CASE-20260628-eventapi")

    response = client.post(
        "/api/cases/CASE-20260628-eventapi/events/parse",
        json={"evidence_id": evidence.evidence_id, "max_events": 500, "preview": False},
    )
    missing = client.post(
        "/api/cases/CASE-20260628-eventapi/events/parse",
        json={"evidence_id": "EV-20260628-9999", "preview": False},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["event_count"] == 3
    assert body["skipped_count"] == 1
    assert body["audit"]["action_type"] == "windows_events.parsed"
    assert Path(body["abs_path"]).is_file()
    assert missing.status_code == 404


def test_windows_event_parser_api_does_not_expose_minimax_key(tmp_path: Path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    _, evidence = _workspace_with_event_evidence(tmp_path, "CASE-20260628-eventnokey")

    response = client.post(
        "/api/cases/CASE-20260628-eventnokey/events/parse",
        json={"evidence_id": evidence.evidence_id, "preview": False},
    )

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
```

- [ ] **Step 4: Run tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py -q
Pop-Location
```

Expected: failures because `app.services.windows_events` and `/events/parse` do not exist.

## Task 2: Windows Event Parser Service

**Files:**
- Create: `D:\Projects\TraceUSB\backend\app\services\windows_events.py`

- [ ] **Step 1: Implement parser service**

Create `backend/app/services/windows_events.py`:

```python
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.case_read import CaseReadNotFound, list_evidence
from app.services.cases import safe_case_dir
from app.services.importers import detect_format, load_text


WINDOWS_EVENT_PARSER_NAME = "windows_event_export_v1"
DEFAULT_MAX_EVENTS = 500
ABSOLUTE_MAX_EVENTS = 5000
MAX_EVENT_EVIDENCE_BYTES = 10 * 1024 * 1024
EVENT_LIST_KEYS = ("events", "Events", "records", "Records")


class WindowsEventParseError(ValueError):
    """Raised when Windows event evidence cannot be parsed."""


class WindowsEventEvidenceNotFound(FileNotFoundError):
    """Raised when a case or Evidence record cannot be found for event parsing."""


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
            f"Windows event evidence exceeds parser limit of {MAX_EVENT_EVIDENCE_BYTES} bytes."
        )

    safe_max_events = _normalize_max_events(max_events)
    text = load_text(source_path)
    rows = _load_event_rows(source_path, text)
    normalized = normalize_windows_event_rows(
        rows,
        case_id=case_id,
        evidence_id=evidence_id,
        max_events=safe_max_events,
    )
    normalized["source_sha256"] = str(evidence["sha256"])
    normalized["source_rel_path"] = str(evidence["stored_rel_path"])
    normalized["source_abs_path"] = str(evidence["stored_abs_path"])

    if preview:
        normalized["status"] = _status_for_counts(normalized["event_count"], normalized["skipped_count"])
        normalized["abs_path"] = ""
        normalized["rel_path"] = ""
        normalized["sha256"] = ""
        normalized["audit"] = {"action_type": "", "audit_id": None}
        return normalized

    artifact = _write_derived_artifact(
        runtime=runtime,
        case_dir=case_dir,
        case_id=case_id,
        evidence_id=evidence_id,
        payload=normalized,
    )
    normalized.update(artifact)
    normalized["status"] = _status_for_counts(normalized["event_count"], normalized["skipped_count"])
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


def load_derived_windows_event_artifacts(runtime: RuntimePaths, case_id: str) -> list[dict[str, Any]]:
    case_dir = safe_case_dir(runtime, case_id)
    events_dir = case_dir / "derived" / "events"
    if not events_dir.is_dir():
        return []
    artifacts: list[dict[str, Any]] = []
    for path in sorted(events_dir.glob("*.events.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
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
        parsed = json.loads(text)
        return _rows_from_json(parsed)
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
    provider = str(_first_value(row, "ProviderName", "Provider", "provider", default="") or "").strip()
    channel = str(_first_value(row, "LogName", "Channel", "channel", default="") or "").strip()
    level = str(_first_value(row, "LevelDisplayName", "Level", "level", default="") or "").strip()
    computer = str(_first_value(row, "MachineName", "Computer", "computer", default="") or "").strip()
    record_id = str(_first_value(row, "RecordId", "RecordID", "record_id", default="") or "").strip()

    if event_id is None and not event_time and not message:
        return None

    event_uid = f"WEV-{evidence_id}-{source_index:06d}"
    summary_event = event_id if event_id is not None else "unknown"
    summary_channel = channel or "Windows Event Log"
    return {
        "event_uid": event_uid,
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
        parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.isoformat(), True
    return parsed.astimezone(timezone.utc).isoformat(), False


def _write_derived_artifact(
    *,
    runtime: RuntimePaths,
    case_dir: Path,
    case_id: str,
    evidence_id: str,
    payload: dict[str, Any],
) -> dict[str, str]:
    output_dir = case_dir / "derived" / "events"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = (output_dir / f"{evidence_id}.events.json").resolve()
    content_payload = {
        **payload,
        "abs_path": str(output_path),
        "rel_path": runtime.rel_to_home(output_path).as_posix(),
    }
    output_path.write_text(
        json.dumps(content_payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )
    content = output_path.read_bytes()
    sha256 = hashlib.sha256(content).hexdigest()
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
```

- [ ] **Step 2: Run parser tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py -q
Pop-Location
```

Expected: parser unit tests pass, API tests still fail until Task 3.

## Task 3: Event Parser API Router

**Files:**
- Create: `D:\Projects\TraceUSB\backend\app\api\events.py`
- Modify: `D:\Projects\TraceUSB\backend\app\main.py`

- [ ] **Step 1: Add API router**

Create `backend/app/api/events.py`:

```python
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.settings import resolve_runtime_paths
from app.services.windows_events import (
    WindowsEventEvidenceNotFound,
    WindowsEventParseError,
    parse_windows_event_evidence,
)


router = APIRouter(prefix="/api/cases/{case_id}/events", tags=["events"])


class ParseWindowsEventsRequest(BaseModel):
    evidence_id: str
    max_events: int = 500
    preview: bool = False


@router.post("/parse")
def parse_case_windows_events(case_id: str, request: ParseWindowsEventsRequest):
    try:
        return parse_windows_event_evidence(
            resolve_runtime_paths(),
            case_id,
            request.evidence_id,
            max_events=request.max_events,
            preview=request.preview,
        )
    except WindowsEventEvidenceNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (WindowsEventParseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 2: Include the router**

Modify `backend/app/main.py` imports:

```python
from app.api.events import router as events_router
```

Then include it after imports or timeline:

```python
    traceusb_app.include_router(events_router)
```

- [ ] **Step 3: Run API tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py -q
Pop-Location
```

Expected: all tests in `test_windows_event_parser.py` pass.

## Task 4: Timeline Event-Level Merge

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\tests\test_timeline.py`
- Modify: `D:\Projects\TraceUSB\backend\app\services\timeline.py`

- [ ] **Step 1: Add failing Timeline tests**

Append to `backend/tests/test_timeline.py`:

```python

from app.services.log_import import import_evidence_path
from app.services.windows_events import parse_windows_event_evidence


EVENT_FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "samples"
    / "scenarios"
    / "multi-hop-trace-001"
    / "14_windows_security_events.json"
)


def test_timeline_includes_parsed_windows_event_entries(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-timeline-events",
        name="Timeline Events",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    timeline = build_case_timeline(runtime, workspace.case_id)
    event_entries = [event for event in timeline["events"] if event["kind"] == "windows_event"]
    evidence_entry = next(event for event in timeline["events"] if event["ref_id"] == evidence.evidence_id)

    assert len(event_entries) == 3
    assert event_entries[0]["time_source"] == "event_level"
    assert event_entries[0]["event_id"] == 4625
    assert event_entries[0]["evidence_ids"] == [evidence.evidence_id]
    assert event_entries[0]["ts"] != evidence_entry["ts"]
    assert event_entries[0]["rel_path"].endswith(f"{evidence.evidence_id}.events.json")


def test_timeline_filters_windows_event_source_type(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-timeline-eventfilter",
        name="Timeline Event Filter",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    timeline = build_case_timeline(
        runtime,
        workspace.case_id,
        source_types=["windows_event"],
    )

    assert timeline["source_types"] == ["windows_event"]
    assert len(timeline["events"]) == 3
    assert {event["kind"] for event in timeline["events"]} == {"windows_event"}
```

- [ ] **Step 2: Run Timeline tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_timeline.py::test_timeline_includes_parsed_windows_event_entries tests/test_timeline.py::test_timeline_filters_windows_event_source_type -q
Pop-Location
```

Expected: fails because Timeline rejects `windows_event` and does not load derived artifacts.

- [ ] **Step 3: Extend Timeline implementation**

Modify `backend/app/services/timeline.py`:

```python
from app.services.windows_events import load_derived_windows_event_artifacts
```

Change constants:

```python
ALLOWED_SOURCE_TYPES = ("evidence", "command", "audit", "windows_event")
KIND_ORDER = {"evidence": 0, "windows_event": 1, "command": 2, "audit": 3}
```

In `build_case_timeline`, after evidence and before command:

```python
    if "windows_event" in selected_sources:
        for artifact in load_derived_windows_event_artifacts(runtime, case_id):
            events.extend(_events_from_windows_event_artifact(artifact))
```

Add helper:

```python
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
```

Update `_base_event` signature:

```python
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
```

Add returned fields:

```python
        "time_source": time_source,
        "event_id": event_id,
        "provider": provider,
        "channel": channel,
```

- [ ] **Step 4: Run Timeline tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_timeline.py -q
Pop-Location
```

Expected: all Timeline tests pass.

## Task 5: Final Report Conservative Event-Level Timeline Coverage

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\tests\test_reports.py`

- [ ] **Step 1: Add report test**

Append to `backend/tests/test_reports.py`:

```python

from app.services.log_import import import_evidence_path
from app.services.windows_events import parse_windows_event_evidence


EVENT_FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "samples"
    / "scenarios"
    / "multi-hop-trace-001"
    / "14_windows_security_events.json"
)


def test_final_report_includes_windows_event_observations_without_confirming_attack(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-report-events",
        name="Report Events",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    markdown = build_final_report_draft_markdown(runtime, workspace.case_id)

    assert "Windows Event 4625 observed in Security." in markdown
    assert evidence.evidence_id in markdown
    assert "confirmed brute force" not in markdown.lower()
    assert "确认暴力破解" not in markdown
```

- [ ] **Step 2: Run report test**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py::test_final_report_includes_windows_event_observations_without_confirming_attack -q
Pop-Location
```

Expected: pass if Task 4 Timeline integration makes the event appear in report. If it fails because `_timeline_lines` omits required fields, update only the Timeline summary wording.

- [ ] **Step 3: Inspect report implementation for conclusion safety**

Confirm `backend/app/services/reports.py` still renders Timeline entries through the existing title/evidence suffix path and does not add attack conclusions:

```python
f"{_inline(event.get('title'))}{audit_action}{refs}"
```

No source change is expected for this step. If the assertion above is no longer present, stop and revise the plan before editing report generation.

## Task 6: Portable Smoke Integration

**Files:**
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`

- [ ] **Step 1: Add event evidence import and parse in smoke**

In `scripts/smoke_portable.py`, after generic Evidence import and before Timeline checks, add:

```python
        event_log_source = home / "samples" / "scenarios" / args.scenario_id / "14_windows_security_events.json"
        event_import_status, _, event_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/evidence",
            {
                "case_id": args.case_id,
                "source_path": str(event_log_source),
                "source_type": "windows_event_log",
            },
        )
        event_import = json.loads(event_import_body.decode("utf-8"))
        event_parse_status, _, event_parse_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/events/parse",
            {
                "evidence_id": event_import["evidence_id"],
                "max_events": 500,
                "preview": False,
            },
        )
        event_parse = json.loads(event_parse_body.decode("utf-8"))
```

When computing Timeline checks, add:

```python
        timeline_event_level_entries = [
            event for event in timeline_events if event.get("kind") == "windows_event"
        ]
        timeline_repeat_event_level_entries = [
            event for event in timeline_repeat_events if event.get("kind") == "windows_event"
        ]
        event_entry_has_evidence_id = any(
            event_parse.get("evidence_id") in event.get("evidence_ids", [])
            for event in timeline_event_level_entries
        )
        timeline_event_time_distinct_from_record_time = any(
            event.get("ts") and event.get("ts") != event_import.get("imported_at")
            for event in timeline_event_level_entries
        )
        event_parse_artifact_exists = Path(event_parse.get("abs_path", "")).is_file()
```

Add check output keys:

```python
            "event_import_status": event_import_status,
            "event_parse_status": event_parse_status,
            "event_parse_event_count": event_parse.get("event_count", 0),
            "event_parse_skipped_count": event_parse.get("skipped_count", 0),
            "event_parse_artifact_exists": event_parse_artifact_exists,
            "timeline_has_event_level_entry": bool(timeline_event_level_entries),
            "timeline_event_time_distinct_from_record_time": timeline_event_time_distinct_from_record_time,
            "event_entry_has_evidence_id": event_entry_has_evidence_id,
            "timeline_event_level_count_stable": len(timeline_event_level_entries) == len(timeline_repeat_event_level_entries),
```

Add failure conditions:

```python
            or event_import_status != 200
            or event_parse_status != 200
            or event_parse.get("event_count", 0) < 1
            or not event_parse_artifact_exists
            or not timeline_event_level_entries
            or not timeline_event_time_distinct_from_record_time
            or not event_entry_has_evidence_id
            or len(timeline_event_level_entries) != len(timeline_repeat_event_level_entries)
```

- [ ] **Step 2: Run smoke helper tests if available**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: pass.

## Task 7: Documentation Updates

**Files:**
- Modify: `D:\Projects\TraceUSB\docs\design\08_LOG_IMPORT_AND_PARSING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\11_REPORT_GENERATOR.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update log import design**

In `docs/design/08_LOG_IMPORT_AND_PARSING.md`, update P0 current subset with:

```markdown
* Windows Event Log 导出 JSON / CSV 可作为 `windows_event_log` Evidence 导入，并通过显式 event parser 生成 derived event artifact。
```

Update time handling section:

```markdown
Event-Level Timeline Parser v1 起，P0 可以解析已导出的 Windows Event Log JSON / CSV Evidence 中的 event-level time，并将结果作为 `cases/<case_id>/derived/events/<evidence_id>.events.json` derived artifact 保存。该能力不解析 native `.evtx` 二进制，不自动生成 confirmed fact、Graph edge 或 Task。
```

- [ ] **Step 2: Update report design**

In `docs/design/11_REPORT_GENERATOR.md`, update Investigation Timeline section:

```markdown
Event-Level Timeline Parser v1 起，Timeline 可合并 Windows Event Log derived artifact 中的 `windows_event` observation。Final Report Draft 可以展示这些 event-level Timeline entries，但必须保持 observation wording，不得把单条或多条事件自动写成攻击结论。
```

- [ ] **Step 3: Update endpoint design**

In `docs/design/20_P0_FASTAPI_ENDPOINTS.md`, add:

```markdown
## Event-Level Timeline Parser

* `POST /api/cases/{case_id}/events/parse`
  * 输入：`evidence_id`, `max_events`, `preview`
  * 输出：event_count, skipped_count, truncated, warnings, events, derived artifact path, audit info
  * 约束：只解析导出 JSON / CSV Windows Event Log Evidence；不解析 native `.evtx`；不写 Graph / Task / confirmed fact。
```

- [ ] **Step 4: Update portable packaging smoke docs**

In `docs/design/21_PORTABLE_PACKAGING.md`, add smoke steps for Windows Event parser:

```markdown
* 导入 `14_windows_security_events.json` 为 `windows_event_log` Evidence。
* 调用 `POST /api/cases/{case_id}/events/parse` 生成 derived event artifact。
* 确认 Timeline 返回 `kind=windows_event`, `time_source=event_level`, `event_entry_has_evidence_id=True`。
```

- [ ] **Step 5: Update status matrix after verification**

Do not mark verified until smoke has run. After smoke passes, add row:

```markdown
| Event-Level Timeline Parser v1 | `POST /api/cases/{case_id}/events/parse`, `GET /api/cases/{case_id}/timeline` | `backend/tests/test_windows_event_parser.py`, `backend/tests/test_timeline.py`, portable smoke | `event_parse_status=200`, `timeline_has_event_level_entry=True`, `timeline_event_time_distinct_from_record_time=True`, `event_entry_has_evidence_id=True` | verified |
```

Update known gap wording from `EVTX event-level timeline parser` to native `.evtx` binary parsing remaining future.

## Task 8: Focused Verification

**Files:**
- No new source files unless fixing focused failures.

- [ ] **Step 1: Run focused backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py tests/test_timeline.py tests/test_reports.py tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: all selected tests pass.

- [ ] **Step 2: Run source type list smoke through API**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py tests/test_api_case_read.py -q
Pop-Location
```

Expected: pass, proving source type additions do not break existing import/read contracts.

## Task 9: Portable Build and Smoke

**Files:**
- Generated package: `D:\Projects\TraceUSB\dist\TraceUSB-portable\`

- [ ] **Step 1: Rebuild portable package in development mode**

Run:

```powershell
scripts\build_portable.ps1 -SkipFrontendBuild -SkipPyInstaller
```

Expected: package prepared at `dist\TraceUSB-portable`.

- [ ] **Step 2: Verify manifest before smoke**

Run:

```powershell
python scripts\verify_package_manifest.py --home dist\TraceUSB-portable
```

Expected:

```text
manifest_verified=True
manifest_missing_count=0
manifest_mismatch_count=0
manifest_unexpected_count=0
```

- [ ] **Step 3: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --scenario-id multi-hop-trace-001 --case-id CASE-20260628-event-timeline-smoke
```

Expected new keys:

```text
event_import_status=200
event_parse_status=200
event_parse_event_count=3
event_parse_skipped_count=1
event_parse_artifact_exists=True
timeline_has_event_level_entry=True
timeline_event_time_distinct_from_record_time=True
event_entry_has_evidence_id=True
timeline_event_level_count_stable=True
```

Expected existing keys still pass:

```text
health_status=200
evidence_search_status=200
agent_loop_status=200
timeline_status=200
final_draft_status=200
audit_export_status=200
command_status=200
```

## Task 10: Full Regression, Hygiene, and Secret Scan

**Files:**
- No source changes unless fixing verification failures.

- [ ] **Step 1: Run full backend tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: no failures. Existing Starlette/httpx warning is acceptable.

- [ ] **Step 2: Run frontend UI-state and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes and build passes. Existing Vite chunk-size warning is acceptable.

- [ ] **Step 3: Portable hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name,Length
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-event-timeline-smoke
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

- `config` contains only `local.env.example`.
- Smoke case directory is absent unless `--keep-case` was used.
- No `LISTENING` output for `8765`.

- [ ] **Step 4: Secret scan**

Run:

```powershell
rg -n --hidden --glob '!frontend/node_modules/**' --glob '!frontend/dist/**' --glob '!dist/TraceUSB-portable/runtime/**' --glob '!dist/TraceUSB-portable/frontend/dist/**' --glob '!dist/TraceUSB-portable/backend/.venv/**' --glob '!backend/.venv/**' --glob '!logs/claude_reviews/**' --glob '!*.map' '(?i)(api[_-]?key|secret|token|private[_-]?key)\s*[:=]\s*[A-Za-z0-9_\-]{20,}|-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----' .
```

Expected: no real secrets. Existing fake fixture `portable-secret-value` in `backend/tests/test_minimax_client.py` may appear.

## Task 11: Final Checkpoint

**Files:**
- Review all changed files.

- [ ] **Step 1: File checkpoint**

Run:

```powershell
Get-ChildItem backend\app\services\windows_events.py,backend\app\api\events.py,backend\app\services\timeline.py,backend\tests\test_windows_event_parser.py,backend\tests\test_timeline.py,backend\tests\test_reports.py,samples\scenarios\multi-hop-trace-001\14_windows_security_events.json,scripts\smoke_portable.py,docs\design\08_LOG_IMPORT_AND_PARSING.md,docs\design\11_REPORT_GENERATOR.md,docs\design\20_P0_FASTAPI_ENDPOINTS.md,docs\design\21_PORTABLE_PACKAGING.md,docs\design\22_P0_STATUS_MATRIX.md | Select-Object FullName,Length,LastWriteTime
```

- [ ] **Step 2: Report exact verification status**

Final response must distinguish:

- Event parser service implemented and tested.
- Timeline includes event-level observations.
- Final Report Draft includes event-level observations without attack conclusions.
- Portable smoke status and new keys.
- Native `.evtx` binary parsing remains future.

## Self-Review Notes

- Spec coverage: Tasks cover JSON/CSV parsing, derived artifact, API, Timeline merge, report behavior, portable smoke, docs, and status matrix.
- Scope: Native `.evtx`, XML, DOCX/PDF, vendor field mapping, full `trace-003`, and event correlation remain out of scope.
- TDD: Each production change has failing tests first where practical.
- Risk control: Tests explicitly assert parser does not mutate Graph or Tasks and report wording does not assert brute force/compromise.
