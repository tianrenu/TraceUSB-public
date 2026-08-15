# Investigation Review Export v1 Design

## Purpose

TraceUSB P1 has accumulated many deterministic investigation artifacts: Graph, Timeline, Traceability, Notebook, AI context, Web Log Analysis, Blocker Recovery, Evidence Pack, Final Report, and Case Evidence Bundle. What is still missing is a deterministic review artifact that explains how the investigation moved from evidence to trace path to open hypotheses.

Investigation Review Export v1 creates that review layer. It generates a machine-readable JSON artifact and a human-readable Markdown artifact that summarize the investigation path for a case without adding new facts, calling an LLM, rendering images, or changing task or graph state.

## User-Facing Boundary

The operator can generate an `Investigation Review` from Investigation Notebook. The UI shows artifact paths, SHA256 values, summary counts, and a bounded Markdown preview.

The artifact answers:

- 当前调查 trace 是如何推进的。
- 哪些 Graph path / Timeline events / Evidence IDs support the current state.
- 哪些内容是 Confirmed Facts。
- 哪些内容仍是 Hypotheses / blockers / advisory findings。
- 后续 report image / advanced report polish 可以从哪份 deterministic review data 开始。

## Non-Goals

- No graph image export.
- No browser capture, Playwright, canvas screenshot, or frontend rendering pipeline.
- No LLM call.
- No new analysis engine.
- No new confirmed facts.
- No Graph / Task / EvidenceRecord / Command writes.
- No command execution.
- No default redaction, approval gate, command whitelist, or dangerous-command blocker.
- No external `cases_root` support.
- No release signing or case bundle signing.

## Backend API

Add:

`POST /api/cases/{case_id}/reports/review`

Response fields:

- `schema_version = traceusb.investigation_review.v1`
- `case_id`
- `review_id`
- `generated_at`
- `review`
- `json_abs_path`
- `json_rel_path`
- `json_sha256`
- `md_abs_path`
- `md_rel_path`
- `md_sha256`
- `summary`
- `warnings`
- `side_effects`
- `audit.action_type = report.review.saved`

Error behavior:

- Missing case or missing `case.db`: `404`.
- Invalid `case_id` or hygiene violation: `400`.

## Artifact Location

Save artifacts under:

`cases/<case_id>/reports/reviews/`

File names:

- `investigation-review-<UTC>-<suffix>.json`
- `investigation-review-<UTC>-<suffix>.md`

## Review JSON Shape

The saved JSON contains:

- `schema_version`
- `case_id`
- `review_id`
- `generated_at`
- `case`
- `summary_counts`
- `trace_paths`
- `timeline_highlights`
- `confirmed_facts`
- `hypotheses`
- `blockers`
- `artifact_refs`
- `evidence_refs`
- `boundary`
- `side_effects`

### Trace Paths

`trace_paths` are derived from existing Graph edges, grouped into a deterministic path-like list. v1 does not need full graph traversal or attack-chain inference. It lists evidence-backed Graph edges first, then unsupported or hypothesis-related edges in a separate advisory section.

Each trace item must include:

- `trace_id`
- `edge_id`
- `edge_type`
- `source_node_id`
- `source_label`
- `target_node_id`
- `target_label`
- `evidence_ids`
- `confidence`
- `confirmed_fact`
- `advisory`

Rules:

- If an edge has an Evidence ID, it may be included in `confirmed_facts`.
- If an edge has no Evidence ID, or is attached to `HypothesisNode` / `QuestionNode`, it must stay advisory and cannot become confirmed.

### Timeline Highlights

Timeline highlights come from existing `build_case_timeline()`. v1 includes a bounded subset:

- first 8 events
- last 8 events
- all events are count-summarized

Each event keeps `kind`, `ref_id`, `title`, `summary`, `evidence_ids`, `time_source`, `rel_path`, and `audit_action`.

### Confirmed Facts

Confirmed facts must be Evidence ID gated.

Allowed inputs:

- Evidence-backed Graph edges.
- Evidence records.
- Commands that produced an Evidence ID.
- Timeline events with Evidence IDs.

Every confirmed fact item must include:

- `fact_id`
- `kind`
- `title`
- `evidence_ids`
- `source_ref`
- `confirmed_fact = true`
- `advisory = false`

### Hypotheses

Hypotheses include:

- Graph edges without direct Evidence ID.
- `HypothesisNode` and `QuestionNode`.
- ready / blocked / waiting tasks.
- Web Log Analysis findings and correlations that are already marked `advisory=true` / `confirmed_fact=false`.
- Evidence Pack retrieval references if included later by existing artifacts; retrieval hits remain advisory.

Every hypothesis item must include:

- `hypothesis_id`
- `kind`
- `title`
- `evidence_ids`
- `source_ref`
- `confirmed_fact = false`
- `advisory = true`

### Artifact References

The review references existing case-local artifacts without copying them:

- Final Report Draft artifacts.
- Progress Note artifacts.
- Request Pack artifacts.
- AI Context packets.
- Blocker Recovery links.
- Web Log Analysis derived artifacts.
- Evidence Bundle manifest, if present.

Artifact refs must include rel path, SHA256 when available, and category.

## Hygiene Boundary

Investigation Review v1 still preserves raw investigation content where appropriate, consistent with Initial Full-Access Prototype. However, it must not include application secrets or credential-bearing config in the review artifact.

Rules:

- Only read current `cases/<case_id>/`.
- Do not read `TRACEUSB_HOME/config`, `.env`, `local.env`, or case-local config paths.
- Do not include strings matching credential-looking assignments such as `MiniMax_API_KEY=...`, `api_key=...`, `token=...`, `password=...`.
- If a case-local artifact contains credential-looking assignment text, skip the snippet/content and record a bounded warning. The review may still reference safe metadata if it is already an Evidence record.

This is not default evidence redaction. It only prevents TraceUSB operational credentials from leaking into a generated review artifact.

## Side Effects

Expected side effects:

```json
{
  "writes_files": true,
  "writes_audit": true,
  "writes_graph": false,
  "writes_tasks": false,
  "writes_evidence_record": false,
  "writes_command": false,
  "calls_llm": false,
  "executes_commands": false,
  "creates_confirmed_fact": false,
  "renders_images": false
}
```

## Frontend

Add a panel in `InvestigationNotebook.tsx`:

- Title: `Investigation Review`
- Copy: `确定性复盘 artifact；JSON + Markdown；不做 graph image rendering。`
- Button: `生成调查复盘`
- Result display:
  - review id
  - JSON rel path
  - Markdown rel path
  - SHA256 values
  - graph path count
  - timeline highlight count
  - confirmed fact count
  - hypothesis count
  - Markdown preview

The UI must not describe this as a final customer report. It is a review artifact and report-data precursor.

## Tests

Backend focused tests:

- Service writes JSON + Markdown under `reports/reviews/` and appends `report.review.saved`.
- JSON contains graph trace items and timeline highlights from a seeded scenario.
- Confirmed facts all have Evidence IDs.
- Hypotheses are separated and remain `confirmed_fact=false`.
- No image render field or generated image path exists; `side_effects.renders_images=false`.
- API returns `200` with paths and does not expose `MiniMax_API_KEY` or secret value.
- Missing case returns `404`.
- Credential-looking case-local artifact content is skipped or blocked without echoing the secret.
- Graph / Task / Command state is unchanged except for review files and audit.

Frontend UI-state tests:

- API client exposes `InvestigationReviewResponse`.
- API client exposes `saveInvestigationReview()`.
- Investigation Notebook renders `Investigation Review`, `生成调查复盘`, path fields, `JSON + Markdown`, `not confirmed`, and `no image rendering` copy.

Portable smoke keys:

- `investigation_review_status=200`
- `investigation_review_json_exists=True`
- `investigation_review_md_exists=True`
- `investigation_review_has_graph_path=True`
- `investigation_review_has_timeline=True`
- `investigation_review_confirmed_hypothesis_separated=True`
- `investigation_review_items_have_evidence_id=True`
- `investigation_review_no_image_render=True`
- `investigation_review_no_credential_leak=True`
- `investigation_review_advisory_not_confirmed=True`

## Documentation Updates

Update:

- `docs/design/10_UI_WORKFLOW.md`
- `docs/design/11_REPORT_GENERATOR.md`
- `docs/design/14_ACCEPTANCE_CRITERIA.md`
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- `docs/design/22_P0_STATUS_MATRIX.md`

## Design Self-Review

- No placeholders or open TBDs.
- Scope is a single deterministic report artifact slice.
- The spec does not introduce command restrictions, default redaction, approval gates, or any safety-agent behavior.
- The spec explicitly excludes image rendering and browser capture.
- Confirmed fact handling remains Evidence ID gated.
- Credential hygiene is limited to preventing operational credential leakage and does not change raw evidence display semantics.
