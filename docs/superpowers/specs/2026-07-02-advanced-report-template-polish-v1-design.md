# Advanced Report Template / Polish v1 Design

## 1. Goal

Advanced Report Template / Polish v1 improves the deterministic Final Report Draft so it is easier for an operator to review, export, and hand off after an investigation.

This slice is about structure and usability, not publication-grade visual design. It strengthens the existing single report model used by Markdown, DOCX, and PDF exports, while preserving Evidence ID gating, Initial Full-Access Prototype boundaries, and portable runtime constraints.

## 2. External Review Summary

`strategic-claude-review` recommended this as the next P1 slice after Rich Field Mapping Wizard v1.

The review rationale:

* TraceUSB now has enough case artifacts to produce a more useful final output.
* Final Report Draft, DOCX, PDF, Investigation Review, Evidence Bundle, Timeline, and analysis artifacts already exist.
* The shortest current product gap is report structure and readability, not more collection surface.
* Linux live collection, external `cases_root`, release signing, and true vendor-certified templates should remain deferred.

Adopted constraints:

* Keep this slice deterministic.
* Reuse the single report model for Markdown / DOCX / PDF.
* Do not add graph image rendering, browser capture, Playwright, visual branding, or new report-rendering dependencies.
* Do not call MiniMax or any LLM for report facts.
* Do not weaken Confirmed Facts Evidence ID gating.

## 3. Current Baseline

Existing implemented pieces:

* `POST /api/cases/{case_id}/reports/final-draft`
* `POST /api/cases/{case_id}/reports/final-draft/docx`
* `POST /api/cases/{case_id}/reports/final-draft/pdf`
* `backend/app/services/reports.py`
* `backend/app/services/docx_writer.py`
* `backend/app/services/pdf_writer.py`
* `frontend/src/pages/InvestigationNotebook.tsx`
* report focused backend tests
* frontend UI-state tests
* portable smoke coverage for final draft, DOCX, and PDF

Important baseline property:

* Markdown, DOCX, and PDF already use `_build_final_report_draft_model()` as their common source.
* Confirmed Facts are currently filtered in the report model layer and must remain Evidence ID backed.

## 4. Scope

### In Scope

1. Add a deterministic report `variant` option:
   * `full` as the default current report shape with enhanced structure.
   * `brief` as a shorter handoff-oriented report that keeps metadata, confirmed facts, timeline summary, blockers, hypotheses, and evidence appendix.
2. Extend the report model with explicit metadata:
   * `schema_version`
   * `report_id`
   * `variant`
   * `case_id`
   * `case_name`
   * `customer_name`
   * `generated_at`
   * `draft_notice`
   * `source_summary`
   * `side_effects`
3. Improve report structure:
   * Front Matter / Report Metadata section.
   * Executive Summary section with deterministic counts and boundaries.
   * Confirmed Facts section that remains Evidence ID gated.
   * Timeline Summary section with bounded event table.
   * Graph Findings / Trace Path Draft section.
   * Command & Collection Summary section.
   * Open Blockers / Missing Information section.
   * Unconfirmed Risks / Hypotheses section.
   * Evidence Appendix with structured table.
4. Improve table ergonomics across Markdown / DOCX / PDF:
   * Markdown table cell escaping remains explicit.
   * DOCX table rendering remains stdlib-only OOXML.
   * PDF table rendering improves from raw pipe-joined lines to bounded column-oriented rows.
5. Add `variant` support to the three final report endpoints using query parameter or small request model:
   * Markdown final draft.
   * DOCX final draft.
   * PDF final draft.
6. Preserve current endpoint compatibility by defaulting to `variant=full`.
7. Record `variant`, `report_id`, and `schema_version` in audit details for all final report artifact writes.
8. Add frontend controls in Investigation Notebook or report-related panel:
   * `报告模板 / Report Template`
   * `Full`
   * `Brief`
   * Generate Markdown / DOCX / PDF actions using the selected variant.
   * Show artifact path, SHA256, and draft boundary.
9. Extend tests, portable smoke, and status matrix evidence.

### Out of Scope

* Graph image export.
* Timeline image export.
* Browser capture, Playwright, canvas screenshot, or frontend-rendered report images.
* Logo, cover art, brand theme, publication-grade design, bookmarks, table of contents, or page header/footer polish.
* User-custom template editor or arbitrary template engine.
* Cross-case report template management.
* LLM-authored narrative, LLM-generated facts, or automatic conclusion upgrades.
* New DOCX/PDF runtime dependencies.
* External `cases_root` support.
* Release signing.
* Default redaction, approval gates, command whitelists, or dangerous command blockers.

## 5. API Contract

Existing endpoints remain:

* `POST /api/cases/{case_id}/reports/final-draft`
* `POST /api/cases/{case_id}/reports/final-draft/docx`
* `POST /api/cases/{case_id}/reports/final-draft/pdf`

Each endpoint accepts optional `variant`:

```text
full | brief
```

Default:

```text
full
```

Invalid variant returns HTTP 400 with a bounded message that does not include secrets.

Response additions:

```json
{
  "schema_version": "traceusb.final_report.v2",
  "report_id": "RPT-20260702T010203Z-1a2b3c4d",
  "variant": "full",
  "side_effects": {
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
}
```

Markdown endpoint keeps returning `markdown`, `abs_path`, `rel_path`, `sha256`, and `audit`.

DOCX / PDF endpoints keep returning `abs_path`, `rel_path`, `sha256`, `size`, and `audit`.

Audit details add:

```json
{
  "schema_version": "traceusb.final_report.v2",
  "report_id": "RPT-20260702T010203Z-1a2b3c4d",
  "variant": "full",
  "source": "deterministic_final_report_draft"
}
```

## 6. Report Model

The report model remains a plain dictionary consumed by Markdown, DOCX, and PDF renderers.

Required top-level fields:

```json
{
  "schema_version": "traceusb.final_report.v2",
  "report_id": "RPT-...",
  "variant": "full",
  "title": "TraceUSB 最终报告草稿",
  "draft_notice": "DRAFT - 待人工复核",
  "generated_at": "2026-07-02T01:02:03+00:00",
  "case": {
    "case_id": "CASE-...",
    "name": "...",
    "customer_name": "..."
  },
  "summary_counts": {},
  "side_effects": {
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
  },
  "sections": []
}
```

`brief` uses the same model shape and renderer path, but its section list is shorter.

## 7. Rendering Rules

Markdown:

* Render title, metadata, and sections from the report model.
* Render tables with escaped `|` values.
* Preserve Evidence ID references.
* Include `<!-- end-of-report -->`.

DOCX:

* Continue using the stdlib-only minimal OOXML writer.
* Continue writing normal paragraphs, headings, bullets, and tables.
* Support the enhanced metadata and section blocks without a new dependency.

PDF:

* Continue using ReportLab directly.
* Continue registering `STSong-Light` for Chinese text.
* Improve table rendering by drawing each table row as bounded column text.
* Long cell text must wrap or be truncated with a clear bounded marker, not overlap adjacent columns.
* No image, bookmark, cover, or browser-rendered path is added.

## 8. Frontend

Add a small report polish surface in `InvestigationNotebook.tsx` unless the current component structure reveals a better existing report panel.

UI copy:

* `最终报告草稿 / Final Report Draft`
* `报告模板 / Report Template`
* `Full`
* `Brief`
* `DRAFT - 待人工复核`
* `Confirmed Facts require Evidence ID`
* `No image rendering`

Actions:

* Generate Markdown final draft.
* Generate DOCX final draft.
* Generate PDF final draft.

Result display:

* variant
* report_id
* rel path
* SHA256
* audit action

This panel is not a final report editor and not a branding surface.

## 9. Invariants

* No command whitelist, command blocking, approval gate, or default redaction is added.
* No LLM call is added for final report facts.
* No host command is executed.
* No Graph / Task / EvidenceRecord / Command writes are added.
* All final report artifacts stay under `cases/<case_id>/reports/final-drafts/`.
* Returned paths still include current runtime absolute path and relative `TRACEUSB_HOME` path.
* Confirmed Facts must remain Evidence ID backed.
* Hypotheses, blockers, ready tasks, QuestionNode, HypothesisNode, and advisory findings must not become confirmed facts.
* Evidence Appendix must not inline raw Evidence or complete command output.
* Generated artifacts must not include `MiniMax_API_KEY`, `.env`, `config/local.env`, or credential-looking operational config.

## 10. Acceptance

Backend focused tests must prove:

* `variant=full` is the default and preserves endpoint compatibility.
* `variant=brief` returns a shorter deterministic section set.
* invalid variant returns HTTP 400.
* report model includes schema version, report ID, variant, draft notice, metadata, summary counts, and side effects.
* Confirmed Facts all contain Evidence ID references.
* Hypotheses / blockers / advisory items remain separated from Confirmed Facts.
* Markdown output includes structured front matter and Evidence Appendix.
* DOCX output contains required OOXML parts and Evidence ID references for both variants.
* PDF output starts with PDF magic and contains Evidence ID references for both variants.
* audit details include schema version, report ID, and variant.
* no report path or content leaks `MiniMax_API_KEY` or secret values.
* no image rendering field or artifact is created.

Frontend UI-state tests must prove:

* API client supports `variant` for Markdown / DOCX / PDF final draft calls.
* Investigation Notebook renders `报告模板 / Report Template`, `Full`, `Brief`, `DRAFT - 待人工复核`, `Confirmed Facts require Evidence ID`, and `No image rendering`.
* result display includes variant, report ID, rel path, SHA256, and audit action.

Portable smoke must include:

```text
report_polish_full_status=200
report_polish_brief_status=200
report_polish_schema_version=traceusb.final_report.v2
report_polish_report_id_present=True
report_polish_variant_full=True
report_polish_variant_brief=True
report_polish_brief_shorter=True
report_polish_front_matter_present=True
report_polish_evidence_appendix_structured=True
report_polish_confirmed_evidence_gated=True
report_polish_hypotheses_not_confirmed=True
report_polish_docx_variant_status=200
report_polish_pdf_variant_status=200
report_polish_audit_variant_present=True
report_polish_no_image_render=True
report_polish_no_llm_call=True
report_polish_no_credential_leak=True
```

## 11. Documentation Updates

Update:

* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/11_REPORT_GENERATOR.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

## 12. Design Self-Review

* No placeholders or open TBDs.
* Scope is one deterministic report structure and rendering slice.
* The design does not add command restrictions, default redaction, approval gates, or safety-agent behavior.
* The design does not add graph image rendering, browser capture, Playwright, branding, or publication-grade layout.
* The design preserves the existing single report model as the source for Markdown / DOCX / PDF.
* Confirmed Facts remain Evidence ID gated.
* `brief` and `full` are fixed deterministic variants, not a user-custom template engine.
