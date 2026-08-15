# Deterministic Timeline Builder Design

## 1. Goal

Build the next P0 slice: a deterministic record-level Timeline that merges current-case Evidence, Command, and Audit records into a readable, strictly ordered investigation event stream.

This slice follows:

- Deterministic Triage Correlation
- Evidence Traceability Workbench
- Deterministic Persistence Analyzer

The product gap is now clear: TraceUSB can collect, correlate, trace, and commit findings, but the operator still lacks a single chronological view of how the case progressed.

## 2. External Review Summary

Claude external review recommended **Deterministic Timeline Builder** as the next slice.

Key recommendation:

- Use only record-level system timestamps for P0.
- Do not parse raw log row timestamps, firewall event times, EVTX times, or netstat output times.
- Do not add timestamp columns to Graph tables.
- Put Graph conclusions on the timeline through the corresponding Audit event, such as `triage_correlation.committed`, `persistence_analysis.committed`, or `nat_trace.committed`.

Codex agrees after repo verification:

- `EvidenceRecord.created_at`, `AuditEventRecord.created_at`, `TaskRecord.created_at`, and `TaskRecord.updated_at` use UTC ISO storage.
- `CommandRecord.started_at` and `CommandRecord.finished_at` use UTC ISO storage when present.
- `GraphNodeRecord` and `GraphEdgeRecord` have no timestamp fields.
- Current `case_read` APIs already expose Evidence, Command, and Audit records with current-drive absolute path restoration.
- Current `reports.py` only saves Progress Note artifacts; final report draft is premature without a timeline.

## 3. Scope

In scope:

- Add a deterministic timeline service over persisted case records.
- Add `GET /api/cases/{case_id}/timeline`.
- Add frontend API types and client function.
- Add a Timeline panel to Dashboard.
- Add source filters for `evidence`, `command`, and `audit`.
- Add a limit parameter with deterministic ordering.
- Extend portable smoke to verify timeline endpoint and ordering.
- Update design docs.

Out of scope:

- No raw log event-level timestamp parsing.
- No EVTX parsing.
- No final report draft.
- No timeline snapshot artifact in this slice.
- No Graph schema migration.
- No manual timeline editing.
- No timezone selector or local-time conversion.
- No LLM call.
- No new command execution.
- No command restriction, approval gate, or default redaction.

## 4. API Contract

Endpoint:

```text
GET /api/cases/{case_id}/timeline
```

Query parameters:

- `source_types`: optional comma-separated list. Allowed values are `evidence`, `command`, `audit`.
- `limit`: optional positive integer. Default is no limit. If present, apply after sorting.

Response:

```json
{
  "case_id": "CASE-20260628-demo",
  "events": [
    {
      "ts": "2026-06-27T17:05:08.123456+00:00",
      "kind": "evidence",
      "ref_id": "EV-20260628-0001",
      "title": "Evidence EV-20260628-0001 imported as firewall_log.",
      "summary": "02_boundary_firewall.csv",
      "evidence_ids": ["EV-20260628-0001"],
      "source_type": "firewall_log",
      "audit_action": "",
      "command_id": "",
      "task_id": "",
      "rel_path": "cases/CASE-20260628-demo/evidence/raw/EV-20260628-0001.csv",
      "abs_path": "E:\\TraceUSB\\cases\\CASE-20260628-demo\\evidence\\raw\\EV-20260628-0001.csv",
      "severity": "info",
      "sort_index": 0
    }
  ],
  "source_types": ["evidence", "command", "audit"],
  "total_events": 1
}
```

Rules:

- `ts` is always an ISO string when available.
- Event ordering is by `(parsed_ts_or_max, kind_order, ref_id)`.
- `kind_order` is `evidence`, `command`, `audit`.
- Null timestamp records sort last but remain visible.
- `sort_index` is assigned after sorting and before limit.
- The endpoint is read-only and writes nothing.

## 5. Timestamp Rules

Evidence:

- Use `created_at`.
- Evidence event title must only describe import/storage metadata.

Command:

- Use `started_at`.
- If `started_at` is missing, use `finished_at`.
- If both are missing, keep `ts=null` and sort last.
- Command event title may mention `command_id`, `generated_by`, `shell_type`, `exit_code`, and `evidence_id`.
- It must not infer maliciousness from command output.

Audit:

- Use `created_at`.
- Audit event title may mention `action_type` and deterministic details.
- For audit details containing `evidence_ids`, `evidence_refs`, `created_edge_ids`, or `created_node_ids`, include only evidence references in `evidence_ids`.
- Graph conclusion events enter timeline through audit action, not through Graph node/edge timestamps.

## 6. Evidence Reference Rules

Each event has `evidence_ids`.

Evidence event:

- `evidence_ids = [evidence_id]`.

Command event:

- Include `command.evidence_id` when present.

Audit event:

- Extract evidence IDs from:
  - `details.evidence_id`
  - `details.evidence_ids`
  - `details.evidence_refs`
  - nested blocker `evidence_refs`
  - known analyzer details where evidence IDs are present
- Do not manufacture Evidence IDs.

Confirmed timeline facts must be tied to Evidence IDs when they claim evidence-backed work. Audit-only operational events may have empty `evidence_ids`, but UI must display them as operational events, not confirmed incident facts.

## 7. UI Design

Add a Dashboard panel named `Investigation Timeline`.

UI behavior:

- Fetch `getCaseTimeline(caseId)` when Dashboard case status is loaded.
- Show a compact list or table inside the Dashboard page.
- Provide source filters for Evidence, Command, Audit.
- Display:
  - timestamp
  - kind tag
  - title
  - Evidence ID chips
  - reference ID
  - optional rel path
- Keep Chinese UI labels with English security terms.
- Do not add a new route for P0.
- Do not introduce a third-party timeline library.

P0 does not need to open Traceability Drawer from Dashboard. That remains a future enhancement because the existing Drawer is currently owned by Case Graph state.

## 8. Tests

Backend tests:

- Built-in scenario timeline contains Evidence and Audit events.
- After running persistence analysis and triage correlation commit, timeline contains `persistence_analysis.committed` and `triage_correlation.committed`.
- Timeline is sorted by timestamp, with null timestamp events last.
- `source_types` filter returns only requested kinds.
- `limit` is applied after sorting.
- Timeline endpoint is read-only: row counts do not change after call.
- Newly created case returns at least the operational `case.created` audit event.
- Missing case returns 404.
- API response does not expose `MiniMax_API_KEY` or key values.

Frontend tests:

- API client exposes `CaseTimelineEvent`, `CaseTimelineResponse`, and `getCaseTimeline`.
- Dashboard imports `getCaseTimeline`.
- Dashboard renders `Investigation Timeline`, `Evidence`, `Command`, `Audit`, `Evidence ID`, and timeline loading/error states.

Portable smoke:

- Call `GET /api/cases/{case_id}/timeline` after persistence and triage correlation commits.
- Assert:
  - `timeline_status=200`
  - `timeline_event_count` is positive and at least the sum of known persisted records for the smoke run.
  - timestamps are sorted for non-null events.
  - `persistence_analysis.committed` exists.
  - `triage_correlation.committed` exists.
  - at least one timeline event references Evidence ID.
  - repeated calls produce the same count and action presence.

## 9. Design Decisions

- Timeline is a read model, not a new persisted table.
- The service uses `case_read.list_evidence`, `case_read.list_commands`, and `case_read.list_audit_events` rather than opening new per-source SQL queries.
- No Graph timestamp migration.
- No event-level raw log parsing.
- No timeline artifact in this slice.
- No LLM involvement.

## 10. Acceptance Criteria

This slice is complete when:

1. Operators can see a case-level Investigation Timeline from Dashboard.
2. The timeline includes Evidence, Command, and Audit events.
3. Correlation and Persistence Graph commit events appear through Audit.
4. Ordering is deterministic and null-safe.
5. Source filtering and limit behavior are covered by tests.
6. Timeline endpoint is read-only.
7. Portable smoke verifies timeline status, ordering, and analyzer commit events.
8. No new command execution, LLM call, schema migration, command restriction, approval gate, or default redaction is added.

## 11. Open Decisions

No user decision is required before implementation under the current instruction to continue with recommended defaults.

Default choices:

- Implement record-level timeline only.
- Put the UI panel on Dashboard.
- Use `started_at` for Command timestamp with fallback to `finished_at`.
- Defer timeline artifact and raw log event-level parsing.
