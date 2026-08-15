# Event-Level Timeline Parser v1 Design

## 1. Decision Summary

The next TraceUSB development slice is **Event-Level Timeline Parser v1**.

Current `GET /api/cases/{case_id}/timeline` is useful for investigation workflow, but it only merges record-level system timestamps from Evidence, Command, and Audit records. That means the current Timeline shows when TraceUSB imported, executed, or recorded something, not when the original Windows security event occurred.

This slice adds a conservative event-level parser for exported Windows Event Log evidence so Timeline and Final Report Draft can display real event times while preserving Evidence ID traceability.

The external Claude review recommended the same direction: do Event-Level Timeline Parser v1 now, fold the minimum event fixture into this slice, and defer DOCX/PDF, vendor field mapping, full `trace-003`, and native `.evtx` binary parsing.

## 2. Goals

1. Parse exported Windows Event Log evidence into normalized event observations.
2. Preserve every parsed event's source `evidence_id`, source file hash, parser name, and source event index.
3. Save parsed events as derived artifacts under the current case workspace.
4. Extend Timeline to merge record-level events with parsed event-level observations.
5. Mark event-level entries clearly with `kind=windows_event` and `time_source=event_level`.
6. Keep event rows as evidence-backed observations, not confirmed facts.
7. Add tests and portable smoke keys proving event time differs from TraceUSB record time.
8. Keep Initial Full-Access Prototype boundaries unchanged: no command restrictions, no default redaction, no approval gate.

## 3. Non-Goals

This slice explicitly does not:

* Parse native binary `.evtx` files.
* Add `python-evtx` or other binary parsing dependencies.
* Parse all Windows Event Log channels or all Event IDs.
* Detect attacks, correlate behavior, or write confirmed incident conclusions.
* Automatically create Graph nodes, Graph edges, Tasks, or blockers from event rows.
* Add new case.db tables or a persisted Timeline table.
* Implement multi-vendor firewall / router field mapping.
* Implement DOCX / PDF report export.
* Implement continuous Windows event subscription or live monitoring.
* Build a full `multi-hop-trace-003` scenario.

Native `.evtx` binary parsing remains a future capability after portable runtime dependency risk is better understood.

## 4. Input Scope

v1 supports exported Windows Event Log evidence, prioritizing the format TraceUSB can already collect through Windows Quick Triage:

```powershell
Get-WinEvent -FilterHashtable @{LogName='Security'} -MaxEvents 80 |
  Select-Object TimeCreated,Id,ProviderName,LevelDisplayName,Message |
  ConvertTo-Json -Depth 4
```

Supported v1 input forms:

1. JSON array of event objects.
2. JSON single event object.
3. JSON object containing an event list under `events`, `Events`, `records`, or `Records`.
4. CSV with columns compatible with `TimeCreated`, `Id`, `ProviderName`, `LevelDisplayName`, `Message`.

XML export support is out of scope for this implementation plan. The parser boundary should leave room for XML later, but v1 implementation work is JSON + CSV only.

## 5. Event IDs and Fields

v1 recognizes these high-value Windows event IDs as normalized event observations:

* `4624` - successful logon
* `4625` - failed logon
* `4688` - process creation
* `7045` - service installed
* `106` / `200` - scheduled task lifecycle observations
* `4104` - PowerShell script block logging

Unknown Event IDs may be preserved as generic Windows event observations when required fields are present, but they must not produce special conclusions.

Normalized event fields:

```json
{
  "event_uid": "WEV-<evidence_id>-<index>",
  "case_id": "CASE-...",
  "evidence_id": "EV-...",
  "source_event_index": 0,
  "event_time": "2026-06-24T02:14:31+00:00",
  "time_source": "event_level",
  "time_uncertain": false,
  "channel": "Security",
  "provider": "Microsoft-Windows-Security-Auditing",
  "event_id": 4624,
  "level": "Information",
  "computer": "",
  "record_id": "",
  "message": "...",
  "summary": "Windows Event 4624 from Security",
  "parser_name": "windows_event_export_v1",
  "observation_type": "windows_event",
  "severity": "info"
}
```

`event_uid` is deterministic for the source evidence and event index. It is not a database primary key.

## 6. Artifact Boundary

Parsed events are derived artifacts, not new first-class database records.

Output path:

```text
cases/<case_id>/derived/events/<evidence_id>.events.json
```

Derived artifact shape:

```json
{
  "case_id": "CASE-...",
  "evidence_id": "EV-...",
  "source_sha256": "<sha256 from EvidenceRecord>",
  "parser_name": "windows_event_export_v1",
  "parsed_at": "2026-06-28T04:00:00+00:00",
  "abs_path": "...",
  "rel_path": "cases/<case_id>/derived/events/<evidence_id>.events.json",
  "event_count": 3,
  "skipped_count": 1,
  "truncated": false,
  "warnings": [],
  "events": []
}
```

The parser response returns:

* `case_id`
* `evidence_id`
* `status`
* `event_count`
* `skipped_count`
* `truncated`
* `warnings`
* `abs_path`
* `rel_path`
* `sha256`
* `events`
* `audit.action_type = windows_events.parsed`
* `audit.audit_id`

The artifact records the source Evidence SHA256 so future code can detect stale derived events if source evidence is replaced or re-imported.

## 7. API Boundary

Add a new explicit parser endpoint:

```text
POST /api/cases/{case_id}/events/parse
```

Request:

```json
{
  "evidence_id": "EV-20260628-0001",
  "max_events": 500,
  "preview": false
}
```

Behavior:

* `preview=false` writes the derived artifact and writes an audit event.
* `preview=true` returns normalized events without writing an artifact or audit event.
* Missing case or Evidence returns `404`.
* Unsupported source format returns `400` with a clear message.
* Malformed input returns `200` with `status=parsed_with_warnings` when some events can be parsed, or `400` when no event container can be recognized.
* Oversized or over-count input returns `200` with `truncated=true` or non-zero `skipped_count`, not a server error.

No parser endpoint response may include secrets or environment variable values.

## 8. Timeline Integration

Extend Timeline source types:

```text
evidence, command, audit, windows_event
```

Default Timeline includes `windows_event` once derived artifacts exist.

Each event-level Timeline entry must include:

```json
{
  "ts": "2026-06-24T02:14:31+00:00",
  "kind": "windows_event",
  "ref_id": "WEV-EV-20260628-0001-000001",
  "title": "Windows Event 4624 observed in Security.",
  "summary": "...",
  "evidence_ids": ["EV-20260628-0001"],
  "source_type": "windows_event",
  "time_source": "event_level",
  "event_id": 4624,
  "provider": "Microsoft-Windows-Security-Auditing",
  "channel": "Security",
  "severity": "info",
  "rel_path": "cases/<case_id>/derived/events/<evidence_id>.events.json"
}
```

Record-level entries keep existing behavior in this slice. The required v1 distinction is that `windows_event` entries carry `time_source=event_level`.

Sorting:

* Event-level entries sort by parsed `event_time`.
* Missing or uncertain event time sorts last, consistent with existing Timeline null timestamp behavior.
* Existing deterministic sort stability must be preserved.

## 9. Report Integration

Final Report Draft already reads Timeline. Once Timeline contains event-level entries, the report should naturally include selected event-level entries in `Investigation Timeline Summary`.

Report wording must remain conservative:

* Use "observed" / "记录到" style language for Windows events.
* Do not state "confirmed brute force", "confirmed compromise", or similar attack conclusions based only on event rows.
* Confirmed Facts remains Evidence ID gated and Graph/Command/Evidence based as before.

## 10. Bounds and Error Handling

Parser v1 should use explicit limits:

* Default `max_events`: `500`
* Absolute maximum `max_events`: `5000`
* Default max evidence bytes for event parsing: `10 MB`

If the source evidence is larger than the parser bound:

* Parser reads only within safe bounds or rejects with a clear error.
* Response includes `truncated=true` when partial parsing occurs.
* Response includes a warning such as `event_parse_truncated_by_limit`.

If individual rows are malformed:

* Skip those rows.
* Increment `skipped_count`.
* Add warning codes with source indexes when useful.

If event time cannot be parsed:

* Preserve the event only if it has enough non-time context.
* Set `event_time=null` and `time_uncertain=true`.
* Do not silently substitute import time as event time.

## 11. Audit and Traceability

Commit parse writes audit:

```text
action_type = windows_events.parsed
```

Audit details include:

* `case_id`
* `evidence_id`
* `event_count`
* `skipped_count`
* `truncated`
* `parser_name`
* `source_sha256`
* `abs_path`
* `rel_path`
* `sha256`

Traceability remains Evidence-centered:

* Timeline event `evidence_ids` points to the source Evidence.
* Derived artifact path points to parser output.
* No new Graph edge is required.

## 12. Sample Fixture

Add a minimal fixture under:

```text
samples/scenarios/multi-hop-trace-001/14_windows_security_events.json
```

The fixture should include:

* One event whose `TimeCreated` is earlier than the Evidence import time, proving event-level time is distinct from record-level time.
* At least one `4624` or `4625`.
* At least one `4688` or `7045`.
* One malformed or incomplete row to prove `skipped_count` and parser warnings.

The fixture should be imported as Evidence during tests or portable smoke, then parsed explicitly through the new endpoint.

This fixture is not a full `trace-003`; it is the smallest consumer-driven fixture needed to prove the parser contract.

## 13. Testing Strategy

Backend tests:

1. Parser handles Quick Triage-style JSON array.
2. Parser handles single-object JSON and wrapped event lists.
3. Parser extracts event time, Event ID, provider, level, and message summary.
4. Parser preserves source `evidence_id`, source SHA256, and deterministic `event_uid`.
5. Parser writes derived artifact on commit and leaves no artifact on preview.
6. Parser writes `windows_events.parsed` audit only on commit.
7. Timeline includes `kind=windows_event` and `time_source=event_level`.
8. Timeline event time is distinct from Evidence record `created_at`.
9. Timeline source filter supports `windows_event`.
10. Malformed rows produce warnings/skips without 500.
11. No parsed event creates Graph confirmed edges, Tasks, or confirmed facts.
12. Secret boundary remains intact.

Portable smoke additions:

```text
event_parse_status=200
event_parse_event_count=<n>
event_parse_skipped_count=<n>
event_parse_artifact_exists=True
timeline_has_event_level_entry=True
timeline_event_time_distinct_from_record_time=True
event_entry_has_evidence_id=True
timeline_event_count_stable=True
```

Focused verification:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py tests/test_timeline.py tests/test_reports.py -q
Pop-Location
```

Full verification:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-<date>-EVENT-TIMELINE-SMOKE
```

## 14. Documentation Updates

Update:

* `docs/design/08_LOG_IMPORT_AND_PARSING.md`
* `docs/design/11_REPORT_GENERATOR.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/22_P0_STATUS_MATRIX.md`
* `docs/design/21_PORTABLE_PACKAGING.md` if portable smoke keys change

Status matrix should only mark Event-Level Timeline verified after backend tests and portable smoke prove the new keys.

## 15. Risks and Mitigations

### R1: Event rows become false confirmed facts

Mitigation:

* Parser output is an observation artifact.
* Timeline wording uses observed / recorded language.
* Tests assert no Graph edge / Task is created by event parsing.

### R2: Timezone ambiguity

Mitigation:

* Preserve timezone-aware event times.
* Normalize naive times to UTC only when the source format is known to be UTC or explicitly document `time_uncertain=true`.
* Never replace missing event time with import time.

### R3: Export format variability

Mitigation:

* v1 prioritizes Quick Triage-style JSON and small CSV.
* Unsupported containers return clear errors.
* XML remains a future extension; v1 implements JSON and CSV only.

### R4: Timeline performance

Mitigation:

* Timeline reads derived artifacts, not raw Evidence.
* Parsing is explicit through `POST /events/parse`, not lazy on every Timeline read.

### R5: Derived artifact staleness

Mitigation:

* Derived artifact records source Evidence SHA256.
* Timeline can ignore or warn on artifacts whose `source_sha256` does not match current Evidence SHA256 in a future enhancement.
* v1 stores the metadata needed for that future check.

## 16. Acceptance Criteria

The slice is complete only when:

1. A Windows event export Evidence can be imported and parsed through `POST /api/cases/{case_id}/events/parse`.
2. The parser writes a derived event artifact under `cases/<case_id>/derived/events/`.
3. The parser writes `windows_events.parsed` audit on commit.
4. Timeline returns `windows_event` entries with `time_source=event_level`.
5. Timeline event timestamps come from parsed event content, not Evidence import time.
6. Every Timeline event-level entry includes the source `evidence_id`.
7. Final Report Draft includes event-level Timeline entries without turning them into confirmed attack conclusions.
8. No parser action creates Graph confirmed facts, Graph edges, or Tasks.
9. Portable smoke includes the event parser and Timeline evidence keys.
10. Full backend, frontend, portable smoke, hygiene, and secret scan remain green.
