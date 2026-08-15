# Final Report Draft v1 Design

## 1. Goal

Add a deterministic Final Report Draft v1 for TraceUSB P0.

The draft is a Markdown artifact generated from already persisted case records. It is a restate layer, not a new judgment layer. It must help an incident responder export the current investigation state while preserving Evidence ID traceability and clearly separating confirmed facts from hypotheses.

## 2. Decision

After completing Evidence Traceability, Persistence Analysis, and Investigation Timeline, the next P0 slice is:

`POST /api/cases/{case_id}/reports/final-draft`

This endpoint generates and saves a Markdown final report draft under:

`cases/<case_id>/reports/final-drafts/`

It returns:

- `case_id`
- `markdown`
- `abs_path`
- `rel_path`
- `sha256`
- `audit.action_type = report.final_draft.saved`
- `audit.audit_id`

The endpoint does not call MiniMax or any other LLM.

## 3. Product Boundaries

In scope:

- Deterministic Markdown generation from persisted case state.
- Artifact save with current runtime absolute path and `TRACEUSB_HOME` relative path.
- SHA256 of the generated report Markdown file.
- Audit event `report.final_draft.saved`.
- UI action in the existing AI Progress / report area to generate and preview the draft.
- Backend, frontend, docs, and portable smoke verification.

Out of scope:

- MiniMax or LLM narrative generation.
- Word, PDF, HTML, or rich-text export.
- Report template customization.
- Report version diff, merge, or edit workflow.
- Raw log event-level timestamp parsing.
- New evidence collection, graph mutation, or task mutation.
- Any command restriction, approval gate, or default redaction.

## 4. Data Sources

The service reuses existing read and aggregation functions:

- `build_case_status(runtime, case_id)`
- `build_case_timeline(runtime, case_id)`
- `read_graph(runtime, case_id)`
- `list_evidence(runtime, case_id)`
- `list_commands(runtime, case_id)`
- `list_tasks(runtime, case_id)`
- `list_audit_events(runtime, case_id)`

The report service must not write business records other than the final report artifact file and the single audit event.

## 5. Markdown Structure

The generated report uses stable section headings:

1. `# TraceUSB 最终报告草稿`
2. `## Incident Overview`
3. `## Confirmed Facts`
4. `## Investigation Timeline Summary`
5. `## Graph Findings / Attack Path Draft`
6. `## Command & Collection Summary`
7. `## Open Blockers / Missing Information`
8. `## Unconfirmed Risks / Hypotheses`
9. `## Evidence Appendix`

The overview section must include:

- case_id
- case name
- customer name
- generation time in UTC
- a fixed draft notice: `DRAFT - 待人工复核`

The appendix lists Evidence metadata only:

- Evidence ID
- source_type
- original_filename
- SHA256
- stored_rel_path

The draft must not inline raw evidence bodies or large command outputs.

## 6. Confirmed Facts Gate

`Confirmed Facts` is evidence-gated.

Allowed confirmed fact inputs:

- Graph nodes with `properties.evidence_ids`.
- Graph edges with `evidence_id`.
- Command records with `evidence_id`.
- Evidence records themselves as imported/collected artifacts.

Disallowed from confirmed facts:

- Graph nodes without Evidence IDs.
- Graph edges without `evidence_id`.
- Task titles without Evidence IDs.
- Blocker text without Evidence IDs.
- Audit-only operational events without Evidence IDs.
- Heuristic-only persistence findings.
- Any new inference created by report generation.

Each confirmed fact line must contain at least one `EV-...` reference.

## 7. Hypotheses Handling

`Unconfirmed Risks / Hypotheses` must be clearly marked as unverified.

Inputs:

- Ready tasks and blocker tasks that indicate unresolved investigation work.
- Graph `HypothesisNode` and `QuestionNode`.
- Audit details that contain hypotheses, blockers, or no-evidence findings.

Each line must use wording such as:

- `假设 / 待验证: ...`
- `未经证实，需进一步验证。`

No hypothesis line may appear in `Confirmed Facts`.

## 8. Timeline Summary

The report uses record-level Timeline events only.

Rules:

- Reuse `build_case_timeline`.
- Use a small deterministic subset, such as first 8 and latest 8 events, or the latest 16 events when total count is small.
- Show timestamp, kind, ref_id, title, audit_action, and Evidence IDs.
- Do not parse internal event times from raw logs, CSV rows, EVTX, or command stdout.

## 9. Markdown Safety

P0 does not redact raw values, but the report must keep Markdown structure stable.

Rules:

- Escape table cell separators such as `|`.
- Replace newlines in table cells with spaces.
- Put command text inside fenced code blocks or list items rather than Markdown tables when needed.
- Do not inline huge stdout/stderr or raw evidence.

## 10. API Contract

Endpoint:

`POST /api/cases/{case_id}/reports/final-draft`

Request body:

None in P0.

Success response:

```json
{
  "case_id": "CASE-20260628-demo",
  "markdown": "# TraceUSB 最终报告草稿\n...",
  "abs_path": "E:\\TraceUSB\\cases\\CASE-20260628-demo\\reports\\final-drafts\\final-draft-20260628T173000Z-abcdef12.md",
  "rel_path": "cases/CASE-20260628-demo/reports/final-drafts/final-draft-20260628T173000Z-abcdef12.md",
  "sha256": "64 hex chars",
  "audit": {
    "action_type": "report.final_draft.saved",
    "audit_id": "AUDIT-..."
  }
}
```

Errors:

- 400 for invalid case_id.
- 404 for missing case directory or missing `case.db`.

## 11. UI Contract

Extend `frontend/src/pages/AiProgress.tsx`.

Add:

- Button: `生成 Final Report Draft`
- Loading state separate from Progress Note save.
- Success message showing returned `rel_path`.
- Markdown preview for the generated final draft.

Do not create a separate report editor or template selector in this slice.

## 12. Testing

Backend tests:

- Service writes Markdown and audit.
- API returns paths, Markdown, SHA256, and audit.
- Missing case returns 404.
- Markdown contains all required section headings.
- Confirmed facts lines contain Evidence IDs.
- Heuristic-only persistence text such as `FinanceUpdater` is not in Confirmed Facts.
- Evidence appendix includes SHA256 and rel_path from evidence records.
- Sparse case renders without crashing.
- The endpoint does not expose `MiniMax_API_KEY`.

Frontend tests:

- API client exposes `SaveFinalReportDraftResponse` and `saveFinalReportDraft`.
- `AiProgress.tsx` has a Final Report Draft action, loading state, saved path state, and preview state.

Portable smoke:

- Call `POST /api/cases/{case_id}/reports/final-draft`.
- Assert HTTP 200.
- Assert artifact exists under `reports/final-drafts`.
- Assert Markdown has required section headings.
- Assert Confirmed Facts section includes `EV-`.
- Assert `FinanceUpdater` is not in Confirmed Facts.
- Assert `report.final_draft.saved` audit is visible through Case Audit API.

## 13. Acceptance Criteria

This slice is complete when:

1. A user can generate a deterministic Final Report Draft Markdown artifact for an existing case.
2. The artifact is saved inside the case workspace and returns absolute plus relative paths.
3. The artifact has a SHA256 hash and audit event.
4. Confirmed Facts only contain Evidence-backed lines.
5. Hypotheses and unresolved work are separated from confirmed facts.
6. The UI exposes a simple action to generate and preview the draft.
7. Backend tests, frontend tests, frontend build, portable build, and portable smoke pass.

## 14. Self-Review

- No placeholders remain.
- Scope is one endpoint, one service extension, one UI extension, docs, and smoke.
- The service is deterministic and read-only except artifact file and audit write.
- Evidence traceability is enforced by code-level filters, not by wording alone.
- The design does not add command restrictions, redaction, approval gates, or cloud LLM dependency.
