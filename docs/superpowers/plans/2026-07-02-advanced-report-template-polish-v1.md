# Advanced Report Template / Polish v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic `full` / `brief` Final Report Draft variants with stronger metadata, Evidence ID gated sections, improved Markdown/DOCX/PDF output, UI controls, portable smoke evidence, docs, and checkpoint.

**Architecture:** Keep `backend/app/services/reports.py` as the single report model source for Markdown, DOCX, and PDF. Add variant normalization and report metadata in the model layer, keep renderers dependency-free beyond existing ReportLab, and expose optional `variant` query parameters through existing report endpoints.

**Tech Stack:** Python + FastAPI + pytest, stdlib OOXML DOCX writer, ReportLab PDF writer, React + TypeScript + Ant Design, Node UI-state tests, portable smoke script.

---

## File Structure

Modify:

- `backend/app/services/reports.py` - report model metadata, variant handling, response fields, audit details, Markdown rendering.
- `backend/app/api/reports.py` - optional `variant` query parameter for final report Markdown/DOCX/PDF endpoints.
- `backend/app/services/pdf_writer.py` - bounded column-oriented PDF table rendering.
- `frontend/src/api/client.ts` - report variant type, response fields, optional variant query parameters.
- `frontend/src/pages/InvestigationNotebook.tsx` - Final Report Draft panel with Full/Brief selection and Markdown/DOCX/PDF actions.
- `scripts/smoke_portable.py` - portable smoke requests and result keys for report polish.
- `docs/design/10_UI_WORKFLOW.md` - UI workflow report panel update.
- `docs/design/11_REPORT_GENERATOR.md` - P1 Advanced Report Template / Polish v1 design supplement.
- `docs/design/14_ACCEPTANCE_CRITERIA.md` - report polish acceptance scenario.
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - endpoint variant contract.
- `docs/design/22_P0_STATUS_MATRIX.md` - P1 status matrix and future-gap update.

Test:

- `backend/tests/test_reports.py`
- `backend/tests/test_report_docx.py`
- `backend/tests/test_report_pdf.py`
- `backend/tests/test_smoke_portable_helpers.py`
- `frontend/src/pages/__tests__/ui-state.test.mjs`

Create:

- `logs/release_checkpoints/<timestamp>-p1-advanced-report-polish/` during final verification.

---

### Task 1: Backend Report Model And API Variant Contract

**Files:**
- Modify: `backend/tests/test_reports.py`
- Modify: `backend/app/services/reports.py`
- Modify: `backend/app/api/reports.py`

- [ ] **Step 1: Write failing backend tests for metadata, variants, audit, and invalid variant**

Add these tests near the existing final report tests in `backend/tests/test_reports.py`:

```python
def test_final_report_full_variant_adds_v2_metadata_side_effects_and_audit(tmp_path):
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260702-report-polish-full")
    case_id = scenario["case"]["case_id"]

    result = save_final_report_draft_artifact(runtime, case_id, variant="full")

    markdown = result["markdown"]
    assert result["schema_version"] == "traceusb.final_report.v2"
    assert result["variant"] == "full"
    assert result["report_id"].startswith("RPT-")
    assert result["side_effects"]["calls_llm"] is False
    assert result["side_effects"]["renders_images"] is False
    assert "## Report Metadata" in markdown
    assert "## Executive Summary" in markdown
    assert "DRAFT - 待人工复核" in markdown
    assert "Report ID:" in markdown
    assert "Variant: `full`" in markdown
    assert "Confirmed Facts require Evidence ID" in markdown
    assert "No image rendering" in markdown

    confirmed = _section(markdown, "## Confirmed Facts", "## Investigation Timeline Summary")
    fact_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]
    assert fact_lines
    assert all("EV-" in line for line in fact_lines)

    audits = list_audit_events(runtime, case_id)
    saved_event = [
        event for event in audits if event["action_type"] == "report.final_draft.saved"
    ][0]
    assert saved_event["details"]["schema_version"] == "traceusb.final_report.v2"
    assert saved_event["details"]["report_id"] == result["report_id"]
    assert saved_event["details"]["variant"] == "full"


def test_final_report_brief_variant_is_shorter_and_keeps_evidence_gating(tmp_path):
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260702-report-polish-brief")
    case_id = scenario["case"]["case_id"]

    full = save_final_report_draft_artifact(runtime, case_id, variant="full")
    brief = save_final_report_draft_artifact(runtime, case_id, variant="brief")

    assert brief["schema_version"] == "traceusb.final_report.v2"
    assert brief["variant"] == "brief"
    assert "Variant: `brief`" in brief["markdown"]
    assert "## Report Metadata" in brief["markdown"]
    assert "## Executive Summary" in brief["markdown"]
    assert "## Graph Findings / Attack Path Draft" not in brief["markdown"]
    assert len(brief["markdown"]) < len(full["markdown"])

    confirmed = _section(brief["markdown"], "## Confirmed Facts", "## Investigation Timeline Summary")
    fact_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]
    assert fact_lines
    assert all("EV-" in line for line in fact_lines)
    assert "FinanceUpdater" not in confirmed


def test_final_report_invalid_variant_api_returns_400(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, scenario = _load_report_case(tmp_path, "CASE-20260702-report-polish-invalid")
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{scenario['case']['case_id']}/reports/final-draft?variant=poster"
    )

    assert response.status_code == 400
    assert "variant" in response.text
    assert "MiniMax_API_KEY" not in response.text
```

- [ ] **Step 2: Run the focused report tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py -q
Pop-Location
```

Expected: FAIL because `save_final_report_draft_artifact()` does not accept `variant`, response payloads do not include `schema_version`, `report_id`, or `side_effects`, and invalid variant is not handled.

- [ ] **Step 3: Implement report variant helpers and metadata in `reports.py`**

Add constants and helpers near the report type aliases:

```python
REPORT_SCHEMA_VERSION = "traceusb.final_report.v2"
REPORT_VARIANTS = {"full", "brief"}


def _normalize_report_variant(variant: str | None) -> str:
    normalized = (variant or "full").strip().lower()
    if normalized not in REPORT_VARIANTS:
        raise ValueError("variant must be one of: full, brief")
    return normalized


def _new_report_id(generated_at: datetime) -> str:
    timestamp = generated_at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"RPT-{timestamp}-{uuid4().hex[:8]}"


def _report_side_effects() -> dict[str, bool]:
    return {
        "writes_files": True,
        "writes_audit": True,
        "writes_graph": False,
        "writes_tasks": False,
        "writes_evidence_record": False,
        "writes_command": False,
        "calls_llm": False,
        "executes_commands": False,
        "creates_confirmed_fact": False,
        "renders_images": False,
    }
```

Change public service signatures:

```python
def save_final_report_draft_artifact(
    runtime: RuntimePaths,
    case_id: str,
    *,
    variant: str = "full",
) -> dict[str, Any]:
    report_model = _build_final_report_draft_model(runtime, case_id, variant=variant)
    markdown = _render_report_model_markdown(report_model)
    return _save_markdown_report_artifact(
        runtime=runtime,
        case_id=case_id,
        markdown=markdown,
        subdir="final-drafts",
        filename_prefix=f"final-draft-{report_model['variant']}",
        action_type="report.final_draft.saved",
        report_model=report_model,
    )
```

Apply the same `variant` keyword pattern to `save_final_report_draft_docx_artifact()`, `save_final_report_draft_pdf_artifact()`, and `build_final_report_draft_markdown()`.

Change `_build_final_report_draft_model()` signature and model return:

```python
def _build_final_report_draft_model(
    runtime: RuntimePaths,
    case_id: str,
    *,
    variant: str = "full",
) -> ReportModel:
    normalized_variant = _normalize_report_variant(variant)
    case_status = build_case_status(runtime, case_id)
    case = case_status["case"]
    graph = read_graph(runtime, case_id)
    evidence = list_evidence(runtime, case_id)
    commands = list_commands(runtime, case_id)
    tasks = list_tasks(runtime, case_id)
    audit_events = list_audit_events(runtime, case_id)
    timeline = build_case_timeline(runtime, case_id)
    generated_at_dt = datetime.now(timezone.utc)
    generated_at = generated_at_dt.isoformat()
    report_id = _new_report_id(generated_at_dt)
    side_effects = _report_side_effects()
    summary_counts = case_status["summary_counts"]
    sections = _full_report_sections(
        case=case,
        case_status=case_status,
        graph=graph,
        evidence=evidence,
        commands=commands,
        tasks=tasks,
        audit_events=audit_events,
        timeline=timeline,
        generated_at=generated_at,
        report_id=report_id,
        variant=normalized_variant,
        side_effects=side_effects,
    )
    if normalized_variant == "brief":
        sections = _brief_report_sections(sections)
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_id": report_id,
        "variant": normalized_variant,
        "title": "TraceUSB 最终报告草稿",
        "draft_notice": "DRAFT - 待人工复核",
        "generated_at": generated_at,
        "case": {
            "case_id": case["case_id"],
            "name": case.get("name") or "未填写",
            "customer_name": case.get("customer_name") or "未填写",
        },
        "summary_counts": summary_counts,
        "side_effects": side_effects,
        "sections": sections,
    }
```

Create `_metadata_section()`, `_executive_summary_section()`, `_full_report_sections()`, and `_brief_report_sections()` in `reports.py`. `_brief_report_sections()` must keep these headings in order: `Report Metadata`, `Executive Summary`, `Confirmed Facts`, `Investigation Timeline Summary`, `Open Blockers / Missing Information`, `Unconfirmed Risks / Hypotheses`, `Evidence Appendix`.

- [ ] **Step 4: Return model metadata from save helpers**

Change `_save_markdown_report_artifact()`, `_save_docx_report_artifact()`, and `_save_pdf_report_artifact()` to accept `report_model: ReportModel | None = None`. Include these keys in each response when `report_model` is present:

```python
"schema_version": report_model["schema_version"],
"report_id": report_model["report_id"],
"variant": report_model["variant"],
"side_effects": report_model["side_effects"],
```

Include the same fields in audit details.

- [ ] **Step 5: Add API query parameter pass-through**

In `backend/app/api/reports.py`, change final draft endpoint signatures:

```python
@router.post("/final-draft")
def save_case_final_report_draft(case_id: str, variant: str = "full"):
    try:
        return save_final_report_draft_artifact(
            resolve_runtime_paths(),
            case_id,
            variant=variant,
        )
```

Apply the same pattern to `/final-draft/docx` and `/final-draft/pdf`.

- [ ] **Step 6: Run focused tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py -q
Pop-Location
```

Expected: all tests in `test_reports.py` pass.

- [ ] **Step 7: Commit Task 1**

Run:

```powershell
git add backend/tests/test_reports.py backend/app/services/reports.py backend/app/api/reports.py
git commit -m "feat: add deterministic report variants"
```

---

### Task 2: DOCX And PDF Variant Coverage Plus PDF Table Ergonomics

**Files:**
- Modify: `backend/tests/test_report_docx.py`
- Modify: `backend/tests/test_report_pdf.py`
- Modify: `backend/app/services/pdf_writer.py`

- [ ] **Step 1: Write failing DOCX/PDF variant tests**

Add to `backend/tests/test_report_docx.py`:

```python
def test_final_report_docx_brief_variant_carries_metadata_and_evidence(tmp_path: Path):
    runtime, _ = _load_report_case(tmp_path, "CASE-20260702-docx-brief")

    result = save_final_report_draft_docx_artifact(runtime, "CASE-20260702-docx-brief", variant="brief")
    text = _docx_text(Path(result["abs_path"]))

    assert result["schema_version"] == "traceusb.final_report.v2"
    assert result["variant"] == "brief"
    assert result["report_id"].startswith("RPT-")
    assert result["side_effects"]["renders_images"] is False
    assert "Report Metadata" in text
    assert "Variant: brief" in text or "Variant: `brief`" in text
    assert "Executive Summary" in text
    assert "Graph Findings / Attack Path Draft" not in text
    assert "EV-" in text
```

Add to `backend/tests/test_report_pdf.py`:

```python
def test_final_report_pdf_brief_variant_carries_metadata_and_evidence(tmp_path: Path):
    runtime, _ = _load_report_case(tmp_path, "CASE-20260702-pdf-brief")

    result = save_final_report_draft_pdf_artifact(runtime, "CASE-20260702-pdf-brief", variant="brief")
    pdf_text = _pdf_latin_text(Path(result["abs_path"]))

    assert result["schema_version"] == "traceusb.final_report.v2"
    assert result["variant"] == "brief"
    assert result["report_id"].startswith("RPT-")
    assert result["side_effects"]["calls_llm"] is False
    assert "TraceUSB" in pdf_text
    assert "Report Metadata" in pdf_text
    assert "Executive Summary" in pdf_text
    assert "EV-" in pdf_text
```

- [ ] **Step 2: Run DOCX/PDF tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_docx.py tests/test_report_pdf.py -q
Pop-Location
```

Expected: FAIL until Task 1 implementation is available and PDF metadata/table handling is updated.

- [ ] **Step 3: Improve PDF table rendering without new dependencies**

Replace `_PdfRenderer.table()` in `backend/app/services/pdf_writer.py` with a bounded column renderer:

```python
    def table(self, block: dict[str, Any]) -> None:
        rows = block.get("rows", [])
        headers = [_clean_text(value) for value in block.get("headers", [])]
        if not rows:
            self.paragraph(_clean_text(block.get("empty_text", "")))
            return
        all_rows = [headers, *[[_clean_text(value) for value in row] for row in rows]]
        column_count = max(len(headers), max((len(row) for row in all_rows), default=0), 1)
        column_width = self.max_width / column_count
        for row_index, row in enumerate(all_rows):
            self._table_row(row, column_count, column_width, header=row_index == 0)
        self.y -= 4

    def _table_row(
        self,
        row: list[str],
        column_count: int,
        column_width: float,
        *,
        header: bool,
    ) -> None:
        font_size = 7 if not header else 8
        leading = 9 if not header else 10
        font_name = _font_for_text(" ".join(row), bold=header)
        wrapped_cells: list[list[str]] = []
        for column_index in range(column_count):
            cell = row[column_index] if column_index < len(row) else ""
            wrapped_cells.append(
                _wrap_text(_bound_cell_text(cell), font_name, font_size, column_width - 4)
            )
        row_lines = max((len(lines) for lines in wrapped_cells), default=1)
        self._ensure_space(row_lines * leading + 2)
        start_y = self.y
        for column_index, lines in enumerate(wrapped_cells):
            x = LEFT_MARGIN + (column_index * column_width)
            for line_index, line in enumerate(lines):
                self.pdf.setFont(font_name, font_size)
                self.pdf.drawString(x, start_y - (line_index * leading), line)
        self.y -= row_lines * leading + 2
```

Add helper near `_clean_text()`:

```python
def _bound_cell_text(text: str, *, max_chars: int = 96) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[: max_chars - 14]}...[truncated]"
```

- [ ] **Step 4: Run DOCX/PDF tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_docx.py tests/test_report_pdf.py -q
Pop-Location
```

Expected: all DOCX/PDF report tests pass.

- [ ] **Step 5: Commit Task 2**

Run:

```powershell
git add backend/tests/test_report_docx.py backend/tests/test_report_pdf.py backend/app/services/pdf_writer.py
git commit -m "feat: polish report docx and pdf variants"
```

---

### Task 3: Frontend Report Template Controls

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/InvestigationNotebook.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Write failing UI-state tests**

Add to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes final report variant contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export type ReportVariant = "full" \| "brief"/);
  assert.match(source, /schema_version:\s*string/);
  assert.match(source, /report_id:\s*string/);
  assert.match(source, /variant:\s*ReportVariant \| string/);
  assert.match(source, /side_effects:\s*Record<string,\s*boolean>/);
  assert.match(source, /variant\?:\s*ReportVariant/);
  assert.match(source, /URLSearchParams/);
});

test("InvestigationNotebook renders Final Report Draft polish panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");

  assert.match(source, /saveFinalReportDraft/);
  assert.match(source, /saveFinalReportDocx/);
  assert.match(source, /saveFinalReportPdf/);
  assert.match(source, /最终报告草稿 \/ Final Report Draft/);
  assert.match(source, /报告模板 \/ Report Template/);
  assert.match(source, /Full/);
  assert.match(source, /Brief/);
  assert.match(source, /DRAFT - 待人工复核/);
  assert.match(source, /Confirmed Facts require Evidence ID/);
  assert.match(source, /No image rendering/);
  assert.match(source, /finalReportVariant/);
  assert.match(source, /report_id/);
  assert.match(source, /variant/);
});
```

- [ ] **Step 2: Run UI-state tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL because client and Notebook do not expose the new variant contract.

- [ ] **Step 3: Update frontend API client**

In `frontend/src/api/client.ts`, add:

```typescript
export type ReportVariant = "full" | "brief";

export interface FinalReportArtifactMeta {
  schema_version: string;
  report_id: string;
  variant: ReportVariant | string;
  side_effects: Record<string, boolean>;
}
```

Extend report responses:

```typescript
export interface SaveFinalReportDraftResponse extends FinalReportArtifactMeta {
  case_id: string;
  markdown: string;
  abs_path: string;
  rel_path: string;
  sha256: string;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}
```

Apply `extends FinalReportArtifactMeta` to `SaveFinalReportDocxResponse` and `SaveFinalReportPdfResponse`.

Add URL helper:

```typescript
function reportVariantQuery(variant?: ReportVariant): string {
  if (!variant) {
    return "";
  }
  const params = new URLSearchParams({ variant });
  return `?${params.toString()}`;
}
```

Change report functions:

```typescript
export async function saveFinalReportDraft(
  caseId: string,
  variant?: ReportVariant
): Promise<SaveFinalReportDraftResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/final-draft${reportVariantQuery(variant)}`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveFinalReportDraftResponse>(response, "final report draft");
}
```

Apply the same optional `variant?: ReportVariant` signature to `saveFinalReportDocx()` and `saveFinalReportPdf()`.

- [ ] **Step 4: Add Notebook panel**

In `frontend/src/pages/InvestigationNotebook.tsx`, import report functions and type:

```typescript
  saveFinalReportDocx,
  saveFinalReportDraft,
  saveFinalReportPdf,
  type ReportVariant,
  type SaveFinalReportDocxResponse,
  type SaveFinalReportDraftResponse,
  type SaveFinalReportPdfResponse,
```

Add state inside `NotebookBody`:

```typescript
  const [finalReportVariant, setFinalReportVariant] = useState<ReportVariant>("full");
  const [finalReportSaving, setFinalReportSaving] = useState<
    "markdown" | "docx" | "pdf" | null
  >(null);
  const [finalReportResult, setFinalReportResult] = useState<{
    format: "markdown" | "docx" | "pdf";
    payload:
      | SaveFinalReportDraftResponse
      | SaveFinalReportDocxResponse
      | SaveFinalReportPdfResponse;
  } | null>(null);
```

Add action:

```typescript
  const generateFinalReport = async (format: "markdown" | "docx" | "pdf") => {
    setFinalReportSaving(format);
    try {
      const payload =
        format === "markdown"
          ? await saveFinalReportDraft(notebook.case_id, finalReportVariant)
          : format === "docx"
            ? await saveFinalReportDocx(notebook.case_id, finalReportVariant)
            : await saveFinalReportPdf(notebook.case_id, finalReportVariant);
      setFinalReportResult({ format, payload });
      message.success("Final Report Draft 已生成");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Final Report Draft 生成失败");
    } finally {
      setFinalReportSaving(null);
    }
  };
```

Render a new `<FinalReportDraftPanel />` after `<InvestigationReviewPanel />`.

Create `FinalReportDraftPanel` near other panel components:

```tsx
function FinalReportDraftPanel({
  variant,
  saving,
  result,
  onVariantChange,
  onGenerate
}: {
  variant: ReportVariant;
  saving: "markdown" | "docx" | "pdf" | null;
  result: {
    format: "markdown" | "docx" | "pdf";
    payload:
      | SaveFinalReportDraftResponse
      | SaveFinalReportDocxResponse
      | SaveFinalReportPdfResponse;
  } | null;
  onVariantChange: (value: ReportVariant) => void;
  onGenerate: (format: "markdown" | "docx" | "pdf") => void;
}) {
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>最终报告草稿 / Final Report Draft</Typography.Title>
        <Tag color="blue">DRAFT - 待人工复核</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message="Confirmed Facts require Evidence ID"
        description="Deterministic report export；No image rendering；不调用 LLM、不写 Graph / Task / Command。"
      />
      <Space direction="vertical" size={12} className="full-width">
        <Space wrap>
          <Typography.Text strong>报告模板 / Report Template</Typography.Text>
          <Button
            type={variant === "full" ? "primary" : "default"}
            onClick={() => onVariantChange("full")}
          >
            Full
          </Button>
          <Button
            type={variant === "brief" ? "primary" : "default"}
            onClick={() => onVariantChange("brief")}
          >
            Brief
          </Button>
          <Button loading={saving === "markdown"} onClick={() => onGenerate("markdown")}>
            生成 Markdown
          </Button>
          <Button loading={saving === "docx"} onClick={() => onGenerate("docx")}>
            生成 DOCX
          </Button>
          <Button loading={saving === "pdf"} onClick={() => onGenerate("pdf")}>
            生成 PDF
          </Button>
        </Space>
        {result ? (
          <Space direction="vertical" size={6} className="full-width">
            <Space wrap>
              <Tag>{result.format}</Tag>
              <Tag>{result.payload.variant}</Tag>
              <Tag>{result.payload.schema_version}</Tag>
              <Tag>{result.payload.audit.action_type}</Tag>
            </Space>
            <Typography.Text copyable>{result.payload.report_id}</Typography.Text>
            <Typography.Text copyable className="path-text">
              {result.payload.rel_path}
            </Typography.Text>
            <Typography.Text copyable className="path-text">
              SHA256: {result.payload.sha256}
            </Typography.Text>
          </Space>
        ) : (
          <Empty description="尚未生成 Final Report Draft" />
        )}
      </Space>
    </div>
  );
}
```

- [ ] **Step 5: Run UI-state tests and frontend build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state tests pass and Vite build exits 0. Existing chunk-size warning is acceptable if unchanged.

- [ ] **Step 6: Commit Task 3**

Run:

```powershell
git add frontend/src/api/client.ts frontend/src/pages/InvestigationNotebook.tsx frontend/src/pages/__tests__/ui-state.test.mjs
git commit -m "feat: add report template controls"
```

---

### Task 4: Portable Smoke, Docs, Status Matrix, And Checkpoint

**Files:**
- Modify: `backend/tests/test_smoke_portable_helpers.py`
- Modify: `scripts/smoke_portable.py`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/11_REPORT_GENERATOR.md`
- Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Write failing smoke-helper key test**

Add to `backend/tests/test_smoke_portable_helpers.py`:

```python
def test_smoke_portable_exposes_report_polish_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "report_polish_full_status",
        "report_polish_brief_status",
        "report_polish_schema_version",
        "report_polish_report_id_present",
        "report_polish_variant_full",
        "report_polish_variant_brief",
        "report_polish_brief_shorter",
        "report_polish_front_matter_present",
        "report_polish_evidence_appendix_structured",
        "report_polish_confirmed_evidence_gated",
        "report_polish_hypotheses_not_confirmed",
        "report_polish_docx_variant_status",
        "report_polish_pdf_variant_status",
        "report_polish_audit_variant_present",
        "report_polish_no_image_render",
        "report_polish_no_llm_call",
        "report_polish_no_credential_leak",
    ]
    for key in expected:
        assert key in source
```

- [ ] **Step 2: Run smoke helper tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: FAIL because `scripts/smoke_portable.py` lacks report polish keys.

- [ ] **Step 3: Add portable smoke coverage**

In `scripts/smoke_portable.py`, add a second Markdown report request:

```python
        final_draft_brief_status, _, final_draft_brief_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft?variant=brief",
        )
        final_draft_docx_brief_status, _, final_draft_docx_brief_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft/docx?variant=brief",
        )
        final_draft_pdf_brief_status, _, final_draft_pdf_brief_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft/pdf?variant=brief",
        )
```

Parse those bodies near current final report parsing:

```python
        final_draft_brief = json.loads(final_draft_brief_body.decode("utf-8"))
        final_draft_docx_brief = json.loads(final_draft_docx_brief_body.decode("utf-8"))
        final_draft_pdf_brief = json.loads(final_draft_pdf_brief_body.decode("utf-8"))
```

Compute keys near current final report checks:

```python
        final_draft_brief_markdown = final_draft_brief["markdown"]
        report_polish_full_status = final_draft_status
        report_polish_brief_status = final_draft_brief_status
        report_polish_schema_version = final_draft.get("schema_version") == "traceusb.final_report.v2"
        report_polish_report_id_present = str(final_draft.get("report_id", "")).startswith("RPT-")
        report_polish_variant_full = final_draft.get("variant") == "full"
        report_polish_variant_brief = final_draft_brief.get("variant") == "brief"
        report_polish_brief_shorter = len(final_draft_brief_markdown) < len(final_draft_markdown)
        report_polish_front_matter_present = (
            "## Report Metadata" in final_draft_markdown
            and "## Executive Summary" in final_draft_markdown
            and "DRAFT - 待人工复核" in final_draft_markdown
        )
        report_polish_evidence_appendix_structured = (
            "| Evidence ID |" in final_draft_markdown
            and "| Source Type |" in final_draft_markdown
        )
        report_polish_confirmed_evidence_gated = (
            final_draft_confirmed_has_evidence
            and all("EV-" in line for line in final_draft_confirmed.splitlines() if line.startswith("- "))
        )
        report_polish_hypotheses_not_confirmed = "未经证实" in final_draft_markdown
        report_polish_docx_variant_status = final_draft_docx_brief_status
        report_polish_pdf_variant_status = final_draft_pdf_brief_status
        report_polish_audit_variant_present = final_draft.get("variant") == "full"
        report_polish_no_image_render = (
            final_draft.get("side_effects", {}).get("renders_images") is False
            and final_draft_brief.get("side_effects", {}).get("renders_images") is False
        )
        report_polish_no_llm_call = (
            final_draft.get("side_effects", {}).get("calls_llm") is False
            and final_draft_brief.get("side_effects", {}).get("calls_llm") is False
        )
        report_polish_secret_value = os.environ.get("MiniMax_API_KEY", "")
        report_polish_text_for_secret_scan = (
            final_draft_body.decode("utf-8", errors="ignore")
            + final_draft_brief_body.decode("utf-8", errors="ignore")
            + final_draft_docx_brief_body.decode("utf-8", errors="ignore")
            + final_draft_pdf_brief_body.decode("utf-8", errors="ignore")
        )
        report_polish_no_credential_leak = (
            "MiniMax_API_KEY" not in report_polish_text_for_secret_scan
            and (not report_polish_secret_value or report_polish_secret_value not in report_polish_text_for_secret_scan)
        )
```

Add all `report_polish_*` keys to the final result dictionary and failure gate.

- [ ] **Step 4: Update design docs**

Add a P1 supplement to `docs/design/11_REPORT_GENERATOR.md`:

```markdown
## 15. P1 实现补充：Advanced Report Template / Polish v1

P1 提供 deterministic Final Report Draft `full` / `brief` variants。该能力增强 report metadata、front matter、Executive Summary、Evidence Appendix 和 Markdown / DOCX / PDF 表格可读性。

约束：

1. 不调用 MiniMax 或其他 LLM。
2. 不执行命令。
3. 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
4. 不生成 graph image、browser capture、Playwright screenshot、logo、封面美术或出版级模板。
5. Confirmed Facts 必须 Evidence ID backed。
6. `brief` / `full` 是固定 deterministic variants，不是用户自定义模板引擎。
```

Update `docs/design/10_UI_WORKFLOW.md` report section with the Notebook panel copy, `docs/design/14_ACCEPTANCE_CRITERIA.md` with a new report polish scenario, `docs/design/20_P0_FASTAPI_ENDPOINTS.md` final report endpoint sections with `variant`, `schema_version`, `report_id`, and `side_effects`, and `docs/design/22_P0_STATUS_MATRIX.md` with a new P1 row after Rich Field Mapping Wizard.

- [ ] **Step 5: Run focused docs/smoke helper tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py tests/test_reports.py tests/test_report_docx.py tests/test_report_pdf.py -q
Pop-Location
```

Expected: all focused backend tests pass.

- [ ] **Step 6: Build portable package and run smoke**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable-report-polish.txt

python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-20260702-REPORT-POLISH-SMOKE *> logs\release_checkpoints\latest-inputs\portable-smoke-report-polish.txt
```

Expected: embedded runtime prepare exits 0, portable build exits 0, portable smoke exits 0 and prints all `report_polish_*` keys with passing values.

- [ ] **Step 7: Generate checkpoint**

Run:

```powershell
python scripts\release_checkpoint.py `
  --home dist\TraceUSB-portable `
  --output-root logs\release_checkpoints\p1-advanced-report-polish `
  --backend-pytest-output logs\release_checkpoints\latest-inputs\backend-report-polish.txt `
  --backend-pytest-exit-code 0 `
  --frontend-ui-output logs\release_checkpoints\latest-inputs\frontend-ui-report-polish.txt `
  --frontend-ui-exit-code 0 `
  --frontend-build-output logs\release_checkpoints\latest-inputs\frontend-build-report-polish.txt `
  --frontend-build-exit-code 0 `
  --build-portable-output logs\release_checkpoints\latest-inputs\build-portable-report-polish.txt `
  --build-portable-exit-code 0 `
  --smoke-output logs\release_checkpoints\latest-inputs\portable-smoke-report-polish.txt `
  --smoke-exit-code 0 `
  --smoke-case-id CASE-20260702-REPORT-POLISH-SMOKE
```

- [ ] **Step 8: Commit Task 4**

Run:

```powershell
git add backend/tests/test_smoke_portable_helpers.py scripts/smoke_portable.py docs/design/10_UI_WORKFLOW.md docs/design/11_REPORT_GENERATOR.md docs/design/14_ACCEPTANCE_CRITERIA.md docs/design/20_P0_FASTAPI_ENDPOINTS.md docs/design/22_P0_STATUS_MATRIX.md
git commit -m "test: add report polish smoke evidence"
```

---

### Task 5: Final Verification And Slice Closure

**Files:**
- Inspect: all changed files.
- No planned production edits unless verification exposes a defect.

- [ ] **Step 1: Run backend full tests**

Run:

```powershell
Push-Location backend
python -m pytest -q *> ..\logs\release_checkpoints\latest-inputs\backend-report-polish.txt
$backendExit = $LASTEXITCODE
Pop-Location
exit $backendExit
```

Expected: exit 0.

- [ ] **Step 2: Run frontend UI-state tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state *> ..\logs\release_checkpoints\latest-inputs\frontend-ui-report-polish.txt
$uiExit = $LASTEXITCODE
npm run build *> ..\logs\release_checkpoints\latest-inputs\frontend-build-report-polish.txt
$buildExit = $LASTEXITCODE
Pop-Location
if ($uiExit -ne 0) { exit $uiExit }
exit $buildExit
```

Expected: exit 0. Existing Vite chunk-size warning is acceptable if build exits 0.

- [ ] **Step 3: Run portable build and smoke if not already done after final changes**

Run the Task 4 Step 6 commands again if any code changed after the previous smoke.

Expected: portable smoke exits 0 and includes passing report polish keys.

- [ ] **Step 4: Run secret scan**

Run:

```powershell
rg -n "MiniMax_API_KEY\\s*=|github_pat_|api[_-]?key\\s*[:=]\\s*[^\\s]+" `
  --glob '!build/**' `
  --glob '!dist/**' `
  --glob '!runtime/**' `
  --glob '!node_modules/**' `
  --glob '!logs/**' `
  --glob '!cases/**' `
  .
```

Expected: no real credential values. Test fake values and documentation references are acceptable only if visibly fake and not an actual token.

- [ ] **Step 5: Inspect Git diff**

Run:

```powershell
git status --short
git diff --stat
git diff --check
```

Expected: only intended source, tests, smoke, docs, and plan/spec files are changed; `git diff --check` exits 0.

- [ ] **Step 6: Commit any final fixes/docs**

If Task 4 docs/checkpoint changed after its commit, commit them:

```powershell
git add docs/design/22_P0_STATUS_MATRIX.md logs/release_checkpoints
git commit -m "docs: record report polish checkpoint"
```

Do not add ignored runtime artifacts from `dist/`, `build/`, `cases/`, or `logs/` unless the repository intentionally tracks a specific checkpoint file.

- [ ] **Step 7: Report slice closure and continue goal**

Report:

* completed capability;
* exact verification commands and pass/fail results;
* checkpoint path;
* residual risk;
* next automatically selected P1 candidate.

Then continue the persistent goal by selecting the next highest-value P1 slice, using `strategic-claude-review` only if the next choice is ambiguous or high-risk.

---

## Self-Review Checklist

* Spec requirement coverage:
  * Backend variant and metadata: Task 1.
  * DOCX/PDF rendering and no new dependency: Task 2.
  * Frontend controls: Task 3.
  * Portable smoke and docs/status: Task 4.
  * Verification/checkpoint: Task 5.
* No implementation step introduces command restrictions, default redaction, approval gates, or dangerous-command blockers.
* No step writes or displays `MiniMax_API_KEY`.
* No step adds graph image rendering, browser capture, Playwright, logo, cover art, or publication-grade layout.
* TDD order is explicit: failing tests before production code in Tasks 1-4.
* All endpoint compatibility requirements keep `variant=full` as default.
