# DOCX Report Export v1 Design

## 1. Decision Summary

Next TraceUSB development slice: **DOCX Report Export v1**.

The current investigation pipeline is already deep enough for a P0 evidence-driven workflow: scenario import, Evidence Search, NAT Trace, Windows Quick Triage, deterministic correlation, Persistence Analysis, Evidence Traceability, Timeline, Event-Level Timeline Parser, Progress Note artifact, Final Report Draft Markdown, Audit Export, and portable smoke are verified.

The next highest-value bounded slice is to turn the deterministic Final Report Draft into a Word-compatible `.docx` artifact. This makes the P0 output closer to a practical incident-response deliverable while reusing the existing deterministic report content and Evidence ID gating.

The external Claude review recommended DOCX before native `.evtx`, field mapping, AI-to-Task queue, or PDF. Codex agrees with that order, but will avoid `python-docx` / `lxml` for v1 because `lxml` introduces C-extension and portable runtime risk. v1 should use a small stdlib-only OOXML writer based on `zipfile`, `xml.sax.saxutils.escape`, and deterministic report sections.

## 2. Goals

1. Add a backend endpoint that exports the current deterministic Final Report Draft as `.docx`.
2. Preserve the same report semantics as Markdown Final Report Draft.
3. Preserve Evidence ID references in headings, paragraphs, bullet lists, timeline entries, and Evidence Appendix.
4. Save the DOCX artifact under the current case workspace with absolute and relative paths.
5. Compute SHA256 for the `.docx` artifact.
6. Write an audit event for the export action.
7. Include DOCX export in portable smoke.
8. Avoid new binary dependencies and keep portable runtime risk low.

## 3. Non-Goals

This slice does not:

* Implement PDF export.
* Implement Word template selection, customer branding, logo insertion, cover pages, headers, footers, or page numbering.
* Render Graph images, ECharts screenshots, or embedded visual diagrams.
* Add a WYSIWYG report editor.
* Call MiniMax or any other LLM.
* Add case.db tables or alter existing database schema.
* Change confirmed fact logic, hypothesis logic, Timeline logic, or Evidence ID gating.
* Parse native `.evtx` files.
* Add field mapping profiles or vendor-specific log mapping.

## 4. Product Boundary

DOCX v1 is an artifact export capability, not a new analysis capability.

It must not create new facts, reinterpret evidence, redact content, summarize with AI, or modify Graph / Task / Evidence / Command records. It only renders the deterministic report content already available from the Final Report Draft flow.

The `.docx` report remains a draft and must preserve the visible report language:

* Title: `TraceUSB 最终报告草稿`
* Draft marker: `DRAFT - 待人工复核`
* Existing English security headings such as `Confirmed Facts`, `Investigation Timeline Summary`, `Evidence Appendix`
* Evidence IDs such as `EV-...`
* Observation wording for Windows Event entries

## 5. Architecture

### 5.1 Report Model Boundary

Current `build_final_report_draft_markdown(runtime, case_id)` directly builds a Markdown string from internal sections. DOCX v1 should introduce a small internal report model so Markdown and DOCX share one content source.

Recommended model shape:

```python
{
    "title": "TraceUSB 最终报告草稿",
    "sections": [
        {
            "heading": "Incident Overview",
            "blocks": [
                {"type": "bullet", "text": "DRAFT - 待人工复核"},
                {"type": "bullet", "text": "Case ID: CASE-..."},
            ],
        },
        {
            "heading": "Evidence Appendix",
            "blocks": [
                {
                    "type": "table",
                    "headers": ["Evidence ID", "Source Type", "Original Filename", "SHA256", "Stored Rel Path"],
                    "rows": [["EV-...", "firewall_log", "...", "...", "cases/..."]],
                }
            ],
        },
    ],
}
```

The implementation can keep this model private to `backend/app/services/reports.py` or a focused helper module. It does not need to become a public API schema.

### 5.2 Markdown Renderer

`build_final_report_draft_markdown` should render the report model to the existing Markdown output. Existing tests should continue to pass with minimal text drift.

Markdown output remains the canonical human-readable text response from `POST /api/cases/{case_id}/reports/final-draft`.

### 5.3 DOCX Renderer

DOCX v1 should use a minimal stdlib-only OOXML writer:

* `zipfile` to create `.docx` package.
* XML escaping via Python stdlib.
* Required files:
  * `[Content_Types].xml`
  * `_rels/.rels`
  * `docProps/core.xml`
  * `docProps/app.xml`
  * `word/document.xml`
  * `word/styles.xml`
  * `word/_rels/document.xml.rels` if needed, otherwise omit relationships not used.

Supported block rendering:

* Title paragraph.
* Heading 1 / Heading 2.
* Normal paragraph.
* Bullet paragraph.
* Simple tables for Evidence Appendix.
* Monospace/backtick text may be rendered as normal text in v1.

Unsupported Markdown constructs should degrade to plain paragraphs rather than fail.

### 5.4 Endpoint

Add:

```text
POST /api/cases/{case_id}/reports/final-draft/docx
```

Response:

```json
{
  "case_id": "CASE-...",
  "abs_path": "E:\\TraceUSB\\cases\\CASE-...\\reports\\final-drafts\\final-draft-20260628T000000Z-abcdef12.docx",
  "rel_path": "cases/CASE-.../reports/final-drafts/final-draft-20260628T000000Z-abcdef12.docx",
  "sha256": "...",
  "size": 12345,
  "audit": {
    "action_type": "report.final_draft_docx.saved",
    "audit_id": 123
  }
}
```

The response does not need to return full DOCX bytes or base64. The UI can use returned paths and metadata.

### 5.5 Artifact Location

Save under:

```text
cases/<case_id>/reports/final-drafts/
```

Filename:

```text
final-draft-<UTC timestamp>-<short uuid>.docx
```

This mirrors existing Markdown final draft naming and keeps the final-draft family together.

### 5.6 Audit

Write:

```text
action_type = report.final_draft_docx.saved
```

Audit details:

* `case_id`
* `abs_path`
* `rel_path`
* `sha256`
* `size`
* `source = deterministic_final_report_draft`
* `format = docx`

No LLM call is made.

## 6. Dependency Policy

DOCX v1 must not add `python-docx`, `lxml`, LibreOffice, Pandoc, or native Office automation.

Reason:

* `python-docx` depends on `lxml`.
* `lxml` is a C-extension dependency and increases embedded runtime / portable packaging risk.
* Office automation requires locally installed Microsoft Office and is not portable.
* LibreOffice / Pandoc increases package size and runtime complexity.

The stdlib-only writer is intentionally small and limited, but enough for a P0 draft report artifact.

## 7. Backend Tests

Add focused tests in `backend/tests/test_reports.py` or a new `backend/tests/test_report_docx.py`.

Required coverage:

1. Service writes a `.docx` file under `reports/final-drafts/`.
2. Response returns `case_id`, `abs_path`, `rel_path`, `sha256`, `size`, and audit metadata.
3. The `.docx` ZIP contains required OOXML files.
4. `word/document.xml` contains:
   * `TraceUSB 最终报告草稿`
   * `Incident Overview`
   * `Confirmed Facts`
   * `Investigation Timeline Summary`
   * `Evidence Appendix`
   * at least one `EV-` reference for a populated case
   * at least one SHA256 value in Evidence Appendix
5. Confirmed Facts section remains Evidence ID gated in the shared report model.
6. Windows Event observation text remains observation wording and does not become `confirmed brute force` or `确认暴力破解`.
7. `report.final_draft_docx.saved` audit event is visible through Case Audit API.
8. Missing case returns 404.
9. Sparse case still generates a readable `.docx`.
10. API response does not expose `MiniMax_API_KEY` or any key value.

## 8. Portable Smoke Additions

After current Final Report Draft Markdown smoke, call:

```text
POST /api/cases/{case_id}/reports/final-draft/docx
```

Add smoke keys:

```text
final_draft_docx_status=200
final_draft_docx_exists=True
final_draft_docx_rel_path_under_reports=True
final_draft_docx_sha256_len=64
final_draft_docx_has_evidence_reference=True
final_draft_docx_has_required_ooxml=True
final_draft_docx_audit_present=True
```

Portable smoke must keep existing cleanup behavior.

## 9. Frontend Boundary

Recommended v1 scope:

1. Backend artifact endpoint first.
2. If backend and smoke are stable, add a small UI trigger in the existing report / AI Progress area:
   * Button text: `导出 DOCX`
   * Shows returned `rel_path`, `sha256`, and audit status.
   * Does not attempt in-browser preview.

Frontend UI can be same-slice if backend remains small, but backend + smoke is the acceptance core.

## 10. Documentation Updates

Update:

* `docs/design/11_REPORT_GENERATOR.md`
  * Add DOCX draft export behavior and constraints.
  * Keep PDF as future.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  * Add `POST /api/cases/{case_id}/reports/final-draft/docx`.
* `docs/design/21_PORTABLE_PACKAGING.md`
  * Add DOCX smoke keys and note stdlib-only OOXML writer.
* `docs/design/22_P0_STATUS_MATRIX.md`
  * Add `DOCX Final Report Export v1` only after tests and portable smoke pass.
  * Keep `PDF formal report export` future.

## 11. Verification Commands

Focused:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py -q
Pop-Location
```

If split into a new test file:

```powershell
Push-Location backend
python -m pytest tests/test_report_docx.py tests/test_reports.py -q
Pop-Location
```

Regression:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Portable:

```powershell
scripts\build_portable.ps1 -SkipFrontendBuild -SkipPyInstaller
python scripts\verify_package_manifest.py --home dist\TraceUSB-portable
python scripts\smoke_portable.py --home dist\TraceUSB-portable --scenario-id multi-hop-trace-001 --case-id CASE-20260628-docx-export-smoke
```

Hygiene:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name,Length
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-docx-export-smoke
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Secret scan should remain unchanged, with only known fake test fixture hits allowed.

## 12. Acceptance Criteria

This slice is complete only when:

1. A populated case can export a Word-compatible `.docx` artifact through the new endpoint.
2. The DOCX artifact lives under the case workspace and returns current absolute path plus relative `TRACEUSB_HOME` path.
3. The artifact SHA256 is computed and returned.
4. The export writes `report.final_draft_docx.saved` audit.
5. DOCX text contains the same required report section headings as Markdown Final Report Draft.
6. DOCX text contains Evidence ID references and Evidence Appendix SHA256 values.
7. DOCX export does not call MiniMax and does not expose secrets.
8. DOCX export does not add confirmed facts, Graph, Task, Evidence, or Command records.
9. Portable smoke includes DOCX export keys and passes.
10. Backend full tests, frontend checks if touched, manifest verification, hygiene checks, and secret scan pass.

## 13. Risks and Mitigations

### R1: Generated DOCX is technically invalid

Mitigation:

* Keep OOXML package minimal and standards-compatible.
* Test required ZIP entries and XML parseability.
* Prefer simple paragraph/list/table structures.

### R2: DOCX content drifts from Markdown report

Mitigation:

* Build a shared internal report model.
* Render Markdown and DOCX from that model.
* Reuse existing report tests and add DOCX content checks.

### R3: Evidence ID gating is weakened

Mitigation:

* Keep confirmed fact generation unchanged.
* Add DOCX readback tests for `EV-` in Confirmed Facts and Evidence Appendix.
* Do not add AI-generated content.

### R4: Scope creep into polished Word templates or PDF

Mitigation:

* v1 is artifact-only and content-equivalent.
* PDF and advanced formatting remain future.

### R5: Portable dependency risk

Mitigation:

* No new third-party dependency for v1.
* Use stdlib-only OOXML writer.
* Portable smoke verifies generated `.docx` artifact.

