# PDF Report Export v1 Design

## 1. Decision Summary

Next TraceUSB development slice: **PDF Final Report Export v1**.

The current report pipeline already provides:

- deterministic Final Report Draft Markdown artifact
- DOCX Final Report Export v1
- Evidence ID gated confirmed facts
- Windows Event observation wording
- portable smoke coverage for Markdown and DOCX

The next highest-value bounded slice is to add a PDF artifact export that uses the same deterministic report model. This closes the practical report delivery trio:

- Markdown: readable and diffable
- DOCX: editable
- PDF: stable handoff artifact

Claude external review recommended PDF v1 as the next slice, ahead of Rich Field Mapping Wizard and Embedded Python release-hardening. Codex agrees because PDF v1 closes a visible status-matrix gap and can be implemented as a renderer-only addition without changing investigation logic.

## 2. Strategic Review Summary

Claude's review recommended:

- Choose **PDF Final Report Export v1** next.
- Reuse the existing single `_build_final_report_draft_model` used by Markdown and DOCX.
- Add PDF as a third renderer target, not as a new fact-generation path.
- Use `reportlab` rather than WeasyPrint, Playwright, Pandoc, LibreOffice, or a custom stdlib PDF writer.
- Keep v1 scope narrow: linear report layout, Chinese text rendered correctly, Evidence ID references preserved, paths/hash/audit returned.
- Explicitly avoid publication-grade layout, templates, logos, graph images, page headers/footers, outlines, bookmarks, and pixel parity with DOCX.

Codex local dependency probe:

- Current dev Python and current portable venv did not already include `reportlab`.
- `pip download --only-binary=:all: --platform win_amd64 --python-version 311 --implementation cp --abi cp311 reportlab` succeeded.
- Downloaded wheels were `reportlab`, `pillow`, and `charset-normalizer`.
- A temporary venv installed the downloaded wheels offline.
- A probe PDF using `reportlab.pdfbase.cidfonts.UnicodeCIDFont("STSong-Light")` generated a `%PDF-` file containing Chinese text.

This is sufficient for a v1 spec. Implementation must still add the dependency intentionally to runtime requirements and verify portable smoke.

## 3. Goals

1. Add a backend endpoint that exports the current deterministic Final Report Draft as `.pdf`.
2. Reuse the same internal report model as Markdown and DOCX.
3. Preserve the report's Evidence ID gating and hypothesis separation.
4. Render Chinese text without tofu boxes or obvious encoding failure.
5. Save the PDF artifact under the current case workspace.
6. Return current absolute path, relative `TRACEUSB_HOME` path, SHA256, size, and audit metadata.
7. Add a minimal frontend trigger in the existing AI Progress / report area.
8. Add portable smoke keys for PDF export.
9. Update design docs and status matrix after verification.

## 4. Non-Goals

This slice does not:

- Build a publication-grade report layout.
- Add customer branding, logos, cover pages, page headers/footers, watermarks, table of contents, bookmarks, clickable links, or graph screenshots.
- Add PDF templates or advanced Word templates.
- Add PDF preview in browser.
- Convert DOCX to PDF through Office automation, LibreOffice, Pandoc, or Playwright.
- Use WeasyPrint or any dependency that requires GTK, Cairo, Pango, Chromium, or system-level desktop libraries.
- Re-parse Markdown to produce PDF.
- Call MiniMax or any other LLM.
- Add facts, summarize evidence differently, or modify Graph / Task / Evidence / Command records.
- Add command restrictions, approval gates, default redaction, or secret display.

## 5. Product Boundary

PDF v1 is an artifact export capability. It is not a new analysis capability.

The PDF must preserve the same visible semantics as the Markdown and DOCX final draft:

- `TraceUSB 最终报告草稿`
- `DRAFT - 待人工复核`
- `Incident Overview`
- `Confirmed Facts`
- `Investigation Timeline Summary`
- `Graph Findings / Attack Path Draft`
- `Command & Collection Summary`
- `Open Blockers / Missing Information`
- `Unconfirmed Risks / Hypotheses`
- `Evidence Appendix`

The PDF can be visually simple. The hard requirement is semantic consistency and readable text.

## 6. Architecture

### 6.1 Shared Report Model

PDF must consume the existing internal report model returned by:

```python
_build_final_report_draft_model(runtime, case_id)
```

Markdown and DOCX already render from this model. PDF must do the same.

Do not parse Markdown into PDF. That would create a second content interpretation path and could weaken Evidence ID gating.

### 6.2 PDF Writer

Create a focused writer:

```python
backend/app/services/pdf_writer.py
```

Public function:

```python
def write_pdf_report(
    output_path: Path,
    report_model: dict[str, Any],
    *,
    created_at: datetime | None = None,
) -> None:
    # Render report_model into a PDF file at output_path.
```

The signature intentionally mirrors `write_docx_report`.

Implementation approach:

- Use `reportlab`.
- Register a built-in CJK font:
  - `UnicodeCIDFont("STSong-Light")`
- Render simple document flow:
  - title
  - section heading
  - paragraph
  - bullet with simple indentation
  - table content as wrapped text rows or a simple grid
- Use a conservative page size such as A4.
- Use fixed margins and line wrapping.
- Start a new page when content reaches the bottom margin.

The writer must not inspect case.db, Graph, Tasks, Evidence, Audit, MiniMax settings, or environment variables. It only receives `report_model` and writes bytes.

### 6.3 Service Function

Add to `backend/app/services/reports.py`:

```python
def save_final_report_draft_pdf_artifact(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    report_model = _build_final_report_draft_model(runtime, case_id)
    return _save_pdf_report_artifact(
        runtime=runtime,
        case_id=case_id,
        report_model=report_model,
        subdir="final-drafts",
        filename_prefix="final-draft",
        action_type="report.final_draft_pdf.saved",
    )
```

The internal `_save_pdf_report_artifact` should mirror `_save_docx_report_artifact`.

Artifact path:

```text
cases/<case_id>/reports/final-drafts/final-draft-<UTC timestamp>-<short uuid>.pdf
```

Audit action:

```text
report.final_draft_pdf.saved
```

Audit details:

- `case_id`
- `abs_path`
- `rel_path`
- `sha256`
- `size`
- `source = deterministic_final_report_draft`
- `format = pdf`

### 6.4 API Endpoint

Add:

```text
POST /api/cases/{case_id}/reports/final-draft/pdf
```

Response:

```json
{
  "case_id": "CASE-20260628-PDF",
  "abs_path": "E:\\TraceUSB\\cases\\CASE-20260628-PDF\\reports\\final-drafts\\final-draft-20260628T000000Z-abcdef12.pdf",
  "rel_path": "cases/CASE-20260628-PDF/reports/final-drafts/final-draft-20260628T000000Z-abcdef12.pdf",
  "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "size": 12345,
  "audit": {
    "action_type": "report.final_draft_pdf.saved",
    "audit_id": "AUD-20260628-0001"
  }
}
```

Endpoint constraints:

- No MiniMax call.
- No command execution.
- No Graph / Task / Evidence / Command mutation.
- Only writes the PDF artifact and `report.final_draft_pdf.saved` audit.
- Returns 404 for missing case or missing case.db.
- Returns 400 for existing validation errors.
- Does not return any secret value or `MiniMax_API_KEY` value.

### 6.5 Frontend Boundary

Add a minimal button to the existing AI Progress / report controls:

- Button text: `导出 PDF`
- Loading state: `pdfExporting`
- Result state:
  - `pdfRelPath`
  - `pdfSha256`
- Success copy should mention the artifact was saved.

Do not implement browser preview, download streaming, template selection, or PDF rendering in frontend.

## 7. Dependency Policy

Add `reportlab` to runtime dependencies only after the backend tests prove the writer path.

Recommended dependency entry:

```text
reportlab>=5.0.0
```

`reportlab` currently pulls:

- `pillow`
- `charset-normalizer`

Implementation must update:

- `packaging/requirements-runtime.txt`
- any backend development dependency file if tests require local import from a fresh environment

Do not add:

- WeasyPrint
- Playwright
- Pandoc
- LibreOffice
- python-docx
- lxml
- native Office automation

## 8. PDF Rendering Rules

Required:

- Use CJK font registration before rendering Chinese text.
- Escape or safely handle special characters through reportlab text APIs.
- Wrap long lines.
- Paginate when reaching the bottom margin.
- Keep Evidence ID strings intact.
- Keep SHA256 strings intact, even if wrapped.
- Render tables in a readable but simple form.

Acceptable simplifications:

- Tables can be rendered as repeated key-value rows if full grid layout is too cramped.
- Backtick/code text can render as normal text.
- Very long command text can wrap across lines.
- PDF byte output may differ between runs because metadata timestamps are allowed.

Not acceptable:

- Chinese text appears as blank boxes or mojibake in normal PDF viewers.
- Confirmed Facts lose `EV-` references.
- Evidence Appendix loses SHA256.
- Hypotheses appear before Confirmed Facts as confirmed findings.
- The PDF writer recalculates or invents facts.

## 9. Backend Tests

Create focused tests in:

```text
backend/tests/test_report_pdf.py
```

Required coverage:

1. `save_final_report_draft_pdf_artifact` writes a `.pdf` file under `reports/final-drafts/`.
2. Response includes `case_id`, `abs_path`, `rel_path`, `sha256`, `size`, and audit metadata.
3. PDF file starts with `%PDF-`.
4. PDF size matches returned `size`.
5. PDF generated for populated scenario includes:
   - `TraceUSB`
   - `Incident Overview`
   - `Confirmed Facts`
   - `Investigation Timeline Summary`
   - `Evidence Appendix`
   - at least one `EV-`
   - at least one Evidence SHA256 value
6. PDF text extraction or raw stream inspection confirms no obvious Chinese rendering failure for title text.
7. Confirmed Facts remain Evidence ID gated, using the Markdown/model comparison pattern from DOCX tests.
8. Windows Event observation wording remains observational and does not become `confirmed brute force` or `确认暴力破解`.
9. PDF export does not create Graph / Task / Evidence / Command records.
10. API endpoint returns 200 and does not expose `MiniMax_API_KEY` or any secret value.
11. Missing case returns 404.
12. Sparse case still generates a readable PDF.
13. `report.final_draft_pdf.saved` audit event is visible through Case Audit API.

If robust text extraction from PDF is not available without adding another dependency, tests may inspect report model parity plus PDF magic/size and use a small writer-level probe for CJK font registration. Do not add a heavy PDF parser solely for tests.

## 10. Frontend UI-State Tests

Update `frontend/src/pages/__tests__/ui-state.test.mjs`.

Required source-inspection coverage:

- `client.ts` exports `SaveFinalReportPdfResponse`.
- `client.ts` exports `saveFinalReportPdf`.
- `saveFinalReportPdf` calls `/reports/final-draft/pdf`.
- `AiProgress.tsx` imports `saveFinalReportPdf`.
- `AiProgress.tsx` has `pdfExporting`.
- `AiProgress.tsx` has `pdfRelPath`.
- `AiProgress.tsx` has `pdfSha256`.
- UI includes `导出 PDF`.
- UI displays `Final Report PDF 已落盘`.
- PDF state is cleared when Active Case changes, same as DOCX / Markdown artifact states.

## 11. Portable Smoke Additions

After DOCX export in `scripts/smoke_portable.py`, call:

```text
POST /api/cases/{case_id}/reports/final-draft/pdf
```

Add output keys:

```text
final_draft_pdf_status=200
final_draft_pdf_rel_path=cases/CASE-20260628-PDF-SMOKE/reports/final-drafts/final-draft-20260628T000000Z-abcdef12.pdf
final_draft_pdf_exists=True
final_draft_pdf_rel_path_under_reports=True
final_draft_pdf_sha256_len=64
final_draft_pdf_has_pdf_magic=True
final_draft_pdf_has_evidence_reference=True
final_draft_pdf_audit_present=True
```

Enforce these keys in smoke failure conditions.

Portable smoke must continue to:

- verify package manifest
- clean up smoke case
- not leave port `8765` listening
- keep `config` free of real secrets

## 12. Documentation Updates

Update:

- `docs/design/11_REPORT_GENERATOR.md`
  - Add PDF Final Report Export v1 behavior.
  - State reportlab dependency and CJK font policy.
  - Keep advanced templates/branding/publishing layout as future.
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - Add `POST /api/cases/{case_id}/reports/final-draft/pdf`.
- `docs/design/21_PORTABLE_PACKAGING.md`
  - Add PDF smoke step and keys.
  - Mention `reportlab` as runtime dependency.
- `docs/design/22_P0_STATUS_MATRIX.md`
  - Add `PDF Final Report Export v1` after verification.
  - Replace PDF gap with `advanced report templates / branding / PDF layout polish`.
- `packaging/requirements-runtime.txt`
  - Add `reportlab>=5.0.0`.

## 13. Verification Commands

Focused backend:

```powershell
Push-Location backend
python -m pytest tests/test_report_pdf.py tests/test_report_docx.py tests/test_reports.py -q
Pop-Location
```

Frontend:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Targeted API / smoke helpers:

```powershell
Push-Location backend
python -m pytest tests/test_api_p0.py tests/test_api_case_read.py tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Portable package:

```powershell
scripts\build_portable.ps1 -Clean
python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-PDF-SMOKE
```

Hygiene:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-PDF-SMOKE
netstat -ano | Select-String ':8765'
rg -n --hidden --glob '!frontend/node_modules/**' --glob '!frontend/dist/**' --glob '!dist/**' --glob '!backend/.venv/**' --glob '!logs/**' --glob '!*.map' '(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*["''][A-Za-z0-9_\-]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----' backend frontend scripts docs config samples
```

## 14. Acceptance Criteria

This slice is complete only when:

1. A populated case can export a `.pdf` artifact through the new endpoint.
2. The PDF artifact lives under `cases/<case_id>/reports/final-drafts/`.
3. The response returns current absolute path and portable relative path.
4. The response returns SHA256 and size.
5. The PDF file starts with `%PDF-`.
6. PDF content preserves required report headings.
7. PDF content preserves Evidence ID references.
8. PDF content preserves Evidence Appendix SHA256 values.
9. PDF title / Chinese content renders using a registered CJK font.
10. PDF export writes `report.final_draft_pdf.saved` audit.
11. PDF export does not call MiniMax.
12. PDF export does not expose secret values.
13. PDF export does not create or modify Graph / Task / Evidence / Command records.
14. Frontend exposes a minimal `导出 PDF` control and displays rel path and SHA256.
15. Portable smoke includes PDF keys and passes.
16. Design docs, runtime requirements, and status matrix are updated.
17. No command restriction, approval gate, default redaction, or new fact-generation path is introduced.

## 15. Risks and Mitigations

### R1: reportlab runtime portability

Mitigation:

- Add explicit runtime dependency.
- Build portable package and run smoke after implementation.
- Keep dependency confined to PDF writer.

### R2: Chinese text rendering failure

Mitigation:

- Register `UnicodeCIDFont("STSong-Light")`.
- Include CJK text in tests and smoke-level generated report.
- Do not rely on default Helvetica for Chinese text.

### R3: Fact drift between Markdown/DOCX/PDF

Mitigation:

- Render PDF from `_build_final_report_draft_model`.
- Do not parse Markdown.
- Reuse evidence-gating tests.

### R4: Scope creep into polished reports

Mitigation:

- v1 promises semantic PDF export, not formal publishing layout.
- Leave branding, templates, graphs, bookmarks, and cover pages as future.

### R5: PDF text extraction is brittle

Mitigation:

- Test file magic, size, audit, path, and model-level content parity.
- Use minimal PDF text checks only where reliable.
- Avoid adding a heavy parser dependency solely for tests.

### R6: Long lines overflow

Mitigation:

- Implement conservative text wrapping.
- Render tables as simple wrapped rows if needed.
- Keep proof focused on readability, not pixel-perfect layout.

## 16. Self-Review Notes

- No placeholders or unresolved product decisions remain.
- Scope is narrow enough for one implementation plan.
- The design preserves Initial Full-Access Prototype boundaries.
- The design adds no command whitelist, dangerous-operation blocker, approval gate, default redaction, or MiniMax call.
- PDF export reuses the same report model as Markdown and DOCX.
- Advanced PDF layout and report templates remain explicitly future work.
- Dependency probe supports reportlab viability, but portable smoke remains the authoritative verification.
