# PDF Report Export v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic `.pdf` export for the existing Final Report Draft, preserving Evidence ID traceability, portable artifact paths, audit coverage, and Chinese-readable output.

**Architecture:** Add PDF as a third renderer target beside Markdown and DOCX. The PDF writer consumes the existing `_build_final_report_draft_model(runtime, case_id)` model and writes bytes only; service/API code saves the artifact and audit event. No PDF path reads case.db directly, calls MiniMax, executes commands, or mutates Graph / Task / Evidence / Command records.

**Tech Stack:** Python 3.11, FastAPI, pytest, `reportlab>=5.0.0`, React + TypeScript + Ant Design, existing portable smoke script.

---

## Current Constraints

- Workspace is not a Git repository; replace commit steps with file checkpoints.
- Do not add command restrictions, approval gates, dangerous-command blocking, or default redaction.
- Do not log, display, or write real `MiniMax_API_KEY`, `.env`, token, password, or private key content.
- Do not call MiniMax from PDF export.
- Do not add WeasyPrint, Playwright, Pandoc, LibreOffice, Office automation, `python-docx`, or `lxml`.
- Do not add case.db tables or alter existing database schema.
- Do not change Graph, Task, Evidence, Command, Timeline, or confirmed fact semantics.
- PDF export is an artifact export only; it does not create investigative facts.

## Files

- Create: `D:\Projects\TraceUSB\backend\app\services\pdf_writer.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_report_pdf.py`
- Modify: `D:\Projects\TraceUSB\backend\app\services\reports.py`
- Modify: `D:\Projects\TraceUSB\backend\app\api\reports.py`
- Modify: `D:\Projects\TraceUSB\backend\pyproject.toml`
- Modify: `D:\Projects\TraceUSB\packaging\requirements-runtime.txt`
- Modify: `D:\Projects\TraceUSB\frontend\src\api\client.ts`
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\AiProgress.tsx`
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\__tests__\ui-state.test.mjs`
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_smoke_portable_helpers.py`
- Modify: `D:\Projects\TraceUSB\docs\design\11_REPORT_GENERATOR.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

## Task 1: Backend RED Tests for PDF Export

**Files:**
- Create: `D:\Projects\TraceUSB\backend\tests\test_report_pdf.py`
- Later modify: `D:\Projects\TraceUSB\backend\app\services\reports.py`
- Later modify: `D:\Projects\TraceUSB\backend\app\api\reports.py`
- Later create: `D:\Projects\TraceUSB\backend\app\services\pdf_writer.py`

- [ ] **Step 1: Create the failing PDF test file**

Create `backend/tests/test_report_pdf.py`:

```python
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import CommandRecord, EvidenceRecord, GraphEdgeRecord, GraphNodeRecord, TaskRecord
from app.db.session import create_session
from app.main import app
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.persistence_analysis import analyze_persistence
from app.services.reports import (
    build_final_report_draft_markdown,
    save_final_report_draft_pdf_artifact,
)
from app.services.scenarios import load_builtin_scenario
from app.services.windows_events import parse_windows_event_evidence


ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = ROOT / "samples" / "scenarios" / "multi-hop-trace-001"
EVENT_FIXTURE = SCENARIO_DIR / "14_windows_security_events.json"


def _load_report_case(tmp_path: Path, case_id: str = "CASE-20260628-pdf"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)
    return runtime, scenario


def _pdf_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _pdf_latin_text(path: Path) -> str:
    return _pdf_bytes(path).decode("latin-1", errors="ignore")


def _section(markdown: str, heading: str, next_heading: str) -> str:
    start = markdown.index(heading)
    end = markdown.index(next_heading, start)
    return markdown[start:end]


def _record_counts(db_path: Path) -> dict[str, int]:
    with create_session(db_path) as session:
        return {
            "evidence": len(session.exec(select(EvidenceRecord)).all()),
            "commands": len(session.exec(select(CommandRecord)).all()),
            "tasks": len(session.exec(select(TaskRecord)).all()),
            "nodes": len(session.exec(select(GraphNodeRecord)).all()),
            "edges": len(session.exec(select(GraphEdgeRecord)).all()),
        }


def test_save_final_report_pdf_writes_artifact_and_audit(tmp_path: Path):
    runtime, scenario = _load_report_case(tmp_path)
    case_id = scenario["case"]["case_id"]

    result = save_final_report_draft_pdf_artifact(runtime, case_id)

    output_path = Path(result["abs_path"])
    pdf_bytes = _pdf_bytes(output_path)
    pdf_text = _pdf_latin_text(output_path)
    audits = list_audit_events(runtime, case_id)
    saved_events = [
        event for event in audits if event["action_type"] == "report.final_draft_pdf.saved"
    ]

    assert result["case_id"] == case_id
    assert result["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    assert result["rel_path"].endswith(".pdf")
    assert output_path.is_file()
    assert len(result["sha256"]) == 64
    assert result["size"] == output_path.stat().st_size
    assert result["audit"]["action_type"] == "report.final_draft_pdf.saved"
    assert result["audit"]["audit_id"]
    assert pdf_bytes.startswith(b"%PDF-")
    assert b"/STSong-Light" in pdf_bytes
    assert "TraceUSB" in pdf_text
    assert "Incident Overview" in pdf_text
    assert "Confirmed Facts" in pdf_text
    assert "Investigation Timeline Summary" in pdf_text
    assert "Evidence Appendix" in pdf_text
    assert "EV-" in pdf_text
    assert scenario["evidence"][0]["sha256"] in pdf_text
    assert len(saved_events) == 1
    assert saved_events[0]["details"]["rel_path"] == result["rel_path"]
    assert saved_events[0]["details"]["sha256"] == result["sha256"]
    assert saved_events[0]["details"]["format"] == "pdf"
    assert saved_events[0]["details"]["source"] == "deterministic_final_report_draft"


def test_final_report_pdf_matches_markdown_evidence_gating(tmp_path: Path):
    runtime, _ = _load_report_case(tmp_path, "CASE-20260628-pdf-gating")
    case_id = "CASE-20260628-pdf-gating"

    markdown = build_final_report_draft_markdown(runtime, case_id)
    result = save_final_report_draft_pdf_artifact(runtime, case_id)
    pdf_text = _pdf_latin_text(Path(result["abs_path"]))
    confirmed = _section(markdown, "## Confirmed Facts", "## Investigation Timeline Summary")
    confirmed_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]

    assert confirmed_lines
    assert all("EV-" in line for line in confirmed_lines)
    assert "EV-" in pdf_text
    assert "FinanceUpdater" not in confirmed


def test_final_report_pdf_includes_windows_event_observation_without_confirming_attack(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-pdf-events",
        name="PDF Events",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    result = save_final_report_draft_pdf_artifact(runtime, workspace.case_id)
    pdf_text = _pdf_latin_text(Path(result["abs_path"]))

    assert "Windows Event 4625 observed in Security." in pdf_text
    assert evidence.evidence_id in pdf_text
    assert "confirmed brute force" not in pdf_text.lower()
    assert "确认暴力破解" not in pdf_text


def test_final_report_pdf_does_not_create_case_records(tmp_path: Path):
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260628-pdf-nomutate")
    case_id = scenario["case"]["case_id"]
    db_path = tmp_path / "cases" / case_id / "case.db"
    before = _record_counts(db_path)

    save_final_report_draft_pdf_artifact(runtime, case_id)

    after = _record_counts(db_path)
    assert after == before


def test_final_report_pdf_api_returns_paths_and_does_not_expose_minimax_key(
    tmp_path: Path,
    monkeypatch,
):
    secret_key = "pdf-report-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    _runtime, scenario = _load_report_case(tmp_path, "CASE-20260628-pdf-api")
    case_id = scenario["case"]["case_id"]
    client = TestClient(app)

    response = client.post(f"/api/cases/{case_id}/reports/final-draft/pdf")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == case_id
    assert payload["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    assert payload["rel_path"].endswith(".pdf")
    assert Path(payload["abs_path"]).is_file()
    assert len(payload["sha256"]) == 64
    assert payload["size"] > 0
    assert payload["audit"]["action_type"] == "report.final_draft_pdf.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert secret_key not in response.text


def test_final_report_pdf_api_missing_case_returns_404(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260628-pdf-missing/reports/final-draft/pdf")

    assert response.status_code == 404


def test_final_report_pdf_sparse_case_is_readable(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260628-pdf-sparse",
        "Sparse PDF",
        "Trace Lab",
    )

    result = save_final_report_draft_pdf_artifact(runtime, workspace.case_id)
    pdf_text = _pdf_latin_text(Path(result["abs_path"]))

    assert "TraceUSB" in pdf_text
    assert "Confirmed Facts" in pdf_text
    assert "Evidence Appendix" in pdf_text
```

- [ ] **Step 2: Run the new tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_pdf.py -q
Pop-Location
```

Expected: fail during import because `save_final_report_draft_pdf_artifact` does not exist.

## Task 2: Runtime Dependency and PDF Writer

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\pyproject.toml`
- Modify: `D:\Projects\TraceUSB\packaging\requirements-runtime.txt`
- Create: `D:\Projects\TraceUSB\backend\app\services\pdf_writer.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_report_pdf.py`

- [ ] **Step 1: Add reportlab to dependency manifests**

In `backend/pyproject.toml`, add to `[project].dependencies`:

```toml
    "reportlab>=5.0.0",
```

In `packaging/requirements-runtime.txt`, add:

```text
reportlab>=5.0.0
```

If the local backend environment cannot import `reportlab`, install it for development:

```powershell
Push-Location backend
python -m pip install "reportlab>=5.0.0"
Pop-Location
```

Expected: `python -c "import reportlab"` succeeds in the backend environment.

- [ ] **Step 2: Create the PDF writer**

Create `backend/app/services/pdf_writer.py`:

```python
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas


CJK_FONT = "STSong-Light"
BODY_FONT = "Helvetica"
BOLD_FONT = "Helvetica-Bold"
PAGE_WIDTH, PAGE_HEIGHT = A4
LEFT_MARGIN = 18 * mm
RIGHT_MARGIN = 18 * mm
TOP_MARGIN = 18 * mm
BOTTOM_MARGIN = 18 * mm


def write_pdf_report(
    output_path: Path,
    report_model: dict[str, Any],
    *,
    created_at: datetime | None = None,
) -> None:
    created = created_at or datetime.now(timezone.utc)
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    created_text = created.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    _register_fonts()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    pdf = canvas.Canvas(str(output_path), pagesize=A4, pageCompression=0)
    pdf.setCreator("TraceUSB")
    pdf.setAuthor("TraceUSB")
    pdf.setTitle("TraceUSB Final Report Draft")
    renderer = _PdfRenderer(pdf)

    title = _clean_text(report_model.get("title") or "TraceUSB 最终报告草稿")
    renderer.heading(title, level=0)
    renderer.paragraph(f"Generated At UTC: {created_text}", size=9)

    for section in report_model.get("sections", []):
        renderer.heading(_clean_text(section.get("heading", "")), level=1)
        for block in section.get("blocks", []):
            renderer.block(block)

    pdf.save()


class _PdfRenderer:
    def __init__(self, pdf: canvas.Canvas) -> None:
        self.pdf = pdf
        self.y = PAGE_HEIGHT - TOP_MARGIN
        self.max_width = PAGE_WIDTH - LEFT_MARGIN - RIGHT_MARGIN

    def heading(self, text: str, *, level: int) -> None:
        if level == 0:
            self._draw_wrapped(text, size=17, bold=True, leading=22, gap_after=8)
            return
        self._draw_wrapped(text, size=13, bold=True, leading=17, gap_before=8, gap_after=4)

    def paragraph(self, text: str, *, size: int = 10, indent: int = 0) -> None:
        self._draw_wrapped(text, size=size, indent=indent, leading=13, gap_after=2)

    def bullet(self, text: str, *, indent: int = 0) -> None:
        prefix = "- "
        self._draw_wrapped(prefix + text, size=10, indent=indent * 14, leading=13, gap_after=2)

    def block(self, block: dict[str, Any]) -> None:
        block_type = block.get("type")
        if block_type == "table":
            self.table(block)
        elif block_type == "bullet":
            self.bullet(_clean_text(block.get("text", "")), indent=int(block.get("indent", 0)))
        else:
            self.paragraph(_clean_text(block.get("text", "")))

    def table(self, block: dict[str, Any]) -> None:
        rows = block.get("rows", [])
        if not rows:
            self.paragraph(_clean_text(block.get("empty_text", "")))
            return
        headers = [_clean_text(value) for value in block.get("headers", [])]
        self._draw_wrapped(" | ".join(headers), size=8, bold=True, leading=11, gap_after=2)
        for row in rows:
            cells = [_clean_text(value) for value in row]
            self._draw_wrapped(" | ".join(cells), size=7, leading=10, gap_after=1)
        self.y -= 4

    def _draw_wrapped(
        self,
        text: str,
        *,
        size: int,
        leading: int,
        bold: bool = False,
        indent: int = 0,
        gap_before: int = 0,
        gap_after: int = 0,
    ) -> None:
        self.y -= gap_before
        font_name = _font_for_text(text, bold=bold)
        available_width = self.max_width - indent
        for line in _wrap_text(text, font_name, size, available_width):
            self._ensure_space(leading)
            self.pdf.setFont(font_name, size)
            self.pdf.drawString(LEFT_MARGIN + indent, self.y, line)
            self.y -= leading
        self.y -= gap_after

    def _ensure_space(self, needed: int) -> None:
        if self.y - needed >= BOTTOM_MARGIN:
            return
        self.pdf.showPage()
        self.y = PAGE_HEIGHT - TOP_MARGIN


def _register_fonts() -> None:
    registered = pdfmetrics.getRegisteredFontNames()
    if CJK_FONT not in registered:
        pdfmetrics.registerFont(UnicodeCIDFont(CJK_FONT))


def _font_for_text(text: str, *, bold: bool) -> str:
    if _contains_non_ascii(text):
        return CJK_FONT
    return BOLD_FONT if bold else BODY_FONT


def _contains_non_ascii(text: str) -> bool:
    return any(ord(char) > 127 for char in text)


def _clean_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.replace("`", "")
    text = text.replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", text).strip()


def _wrap_text(text: str, font_name: str, size: int, max_width: float) -> list[str]:
    if not text:
        return [""]
    words = text.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidates = [word] if not current else [f"{current} {word}"]
        candidate = candidates[0]
        if pdfmetrics.stringWidth(candidate, font_name, size) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
        split_word = _split_long_token(word, font_name, size, max_width)
        lines.extend(split_word[:-1])
        current = split_word[-1] if split_word else ""
    if current:
        lines.append(current)
    return lines or [text]


def _split_long_token(token: str, font_name: str, size: int, max_width: float) -> list[str]:
    parts: list[str] = []
    current = ""
    for char in token:
        candidate = current + char
        if not current or pdfmetrics.stringWidth(candidate, font_name, size) <= max_width:
            current = candidate
            continue
        parts.append(current)
        current = char
    if current:
        parts.append(current)
    return parts
```

- [ ] **Step 3: Run writer tests again**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_pdf.py -q
Pop-Location
```

Expected: still fail because service/API functions are not wired, not because `reportlab` is missing.

## Task 3: Backend Service and API Wiring

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\app\services\reports.py`
- Modify: `D:\Projects\TraceUSB\backend\app\api\reports.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_report_pdf.py`

- [ ] **Step 1: Import the PDF writer**

In `backend/app/services/reports.py`, add near the DOCX import:

```python
from app.services.pdf_writer import write_pdf_report
```

- [ ] **Step 2: Add public PDF save function**

Add after `save_final_report_draft_docx_artifact`:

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

- [ ] **Step 3: Add internal PDF artifact saver**

Add after `_save_docx_report_artifact`:

```python
def _save_pdf_report_artifact(
    *,
    runtime: RuntimePaths,
    case_id: str,
    report_model: ReportModel,
    subdir: str,
    filename_prefix: str,
    action_type: str,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")
    output_dir = case_dir / "reports" / subdir
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = output_dir / f"{filename_prefix}-{timestamp}-{uuid4().hex[:8]}.pdf"
    write_pdf_report(output_path, report_model)
    content = output_path.read_bytes()
    sha256 = hashlib.sha256(content).hexdigest()
    abs_path = str(output_path.resolve())
    rel_path = runtime.rel_to_home(output_path).as_posix()
    audit_id = append_audit_event(
        case_dir,
        action_type,
        {
            "case_id": case_id,
            "abs_path": abs_path,
            "rel_path": rel_path,
            "sha256": sha256,
            "size": len(content),
            "source": "deterministic_final_report_draft",
            "format": "pdf",
        },
    )

    return {
        "case_id": case_id,
        "abs_path": abs_path,
        "rel_path": rel_path,
        "sha256": sha256,
        "size": len(content),
        "audit": {
            "action_type": action_type,
            "audit_id": audit_id,
        },
    }
```

- [ ] **Step 4: Add API endpoint**

In `backend/app/api/reports.py`, update imports:

```python
from app.services.reports import (
    save_final_report_draft_artifact,
    save_final_report_draft_docx_artifact,
    save_final_report_draft_pdf_artifact,
    save_progress_note_artifact,
)
```

Add after the DOCX endpoint:

```python
@router.post("/final-draft/pdf")
def save_case_final_report_draft_pdf(case_id: str):
    try:
        return save_final_report_draft_pdf_artifact(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 5: Run PDF tests to verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_pdf.py -q
Pop-Location
```

Expected: pass.

- [ ] **Step 6: Run report regression tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_pdf.py tests/test_report_docx.py tests/test_reports.py -q
Pop-Location
```

Expected: pass. This proves PDF did not regress Markdown or DOCX report paths.

## Task 4: Frontend RED Tests and PDF Control

**Files:**
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\__tests__\ui-state.test.mjs`
- Modify: `D:\Projects\TraceUSB\frontend\src\api\client.ts`
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\AiProgress.tsx`

- [ ] **Step 1: Add failing UI-state tests**

In `frontend/src/pages/__tests__/ui-state.test.mjs`, add after the DOCX API contract test:

```js
test("API client exposes final report PDF artifact contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface SaveFinalReportPdfResponse/);
  assert.match(source, /size:\s*number/);
  assert.match(source, /export async function saveFinalReportPdf/);
  assert.match(source, /reports\/final-draft\/pdf/);
});
```

Add after the DOCX AiProgress test:

```js
test("AiProgress exposes Final Report PDF export controls", () => {
  const source = readPageSource("AiProgress.tsx");

  assert.match(source, /saveFinalReportPdf/);
  assert.match(source, /pdfExporting/);
  assert.match(source, /pdfRelPath/);
  assert.match(source, /pdfSha256/);
  assert.match(source, /导出 PDF/);
  assert.match(source, /Final Report PDF 已落盘/);
});

test("AiProgress clears PDF export state when case context changes", () => {
  const source = readPageSource("AiProgress.tsx");
  const effectSource = source.match(/useEffect\(\(\) => \{[\s\S]*?\}, \[caseId, latestProgressNote\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setPdfRelPath\(""\)/);
  assert.match(effectSource, /setPdfSha256\(""\)/);
});
```

- [ ] **Step 2: Run UI-state tests to verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fail on missing `SaveFinalReportPdfResponse`, `saveFinalReportPdf`, and PDF UI state.

- [ ] **Step 3: Add frontend API type and client function**

In `frontend/src/api/client.ts`, add after `SaveFinalReportDocxResponse`:

```ts
export interface SaveFinalReportPdfResponse {
  case_id: string;
  abs_path: string;
  rel_path: string;
  sha256: string;
  size: number;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}
```

Add after `saveFinalReportDocx`:

```ts
export async function saveFinalReportPdf(
  caseId: string
): Promise<SaveFinalReportPdfResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/final-draft/pdf`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveFinalReportPdfResponse>(response, "final report pdf");
}
```

- [ ] **Step 4: Add AI Progress PDF button and result state**

In `frontend/src/pages/AiProgress.tsx`, update icon import:

```ts
import {
  FileDoneOutlined,
  FilePdfOutlined,
  FileWordOutlined,
  ReloadOutlined,
  SaveOutlined
} from "@ant-design/icons";
```

Update API import:

```ts
import {
  getCaseStatus,
  getSampleProgressNote,
  saveFinalReportDocx,
  saveFinalReportDraft,
  saveFinalReportPdf,
  saveProgressNoteArtifact
} from "../api/client";
```

Add state after DOCX state:

```ts
  const [pdfExporting, setPdfExporting] = useState(false);
  const [pdfRelPath, setPdfRelPath] = useState("");
  const [pdfSha256, setPdfSha256] = useState("");
```

In the `useEffect`, clear PDF state:

```ts
    setPdfRelPath("");
    setPdfSha256("");
```

Add action after `exportFinalDraftDocx`:

```ts
  const exportFinalDraftPdf = async () => {
    setPdfExporting(true);
    try {
      const result = await saveFinalReportPdf(caseId);
      setPdfRelPath(result.rel_path);
      setPdfSha256(result.sha256);
      message.success("Final Report PDF 已导出");
    } catch (currentError) {
      message.error(
        currentError instanceof Error
          ? currentError.message
          : "final report pdf export failed"
      );
    } finally {
      setPdfExporting(false);
    }
  };
```

Add button after the DOCX export button:

```tsx
          <Button
            icon={<FilePdfOutlined />}
            onClick={() => void exportFinalDraftPdf()}
            loading={pdfExporting}
          >
            导出 PDF
          </Button>
```

Add success alert after the DOCX success alert:

```tsx
      {pdfRelPath && (
        <Alert
          type="success"
          showIcon
          message="Final Report PDF 已落盘"
          description={
            <Space direction="vertical" size={4}>
              <Tag color="green">{pdfRelPath}</Tag>
              <Typography.Text type="secondary">SHA256: {pdfSha256}</Typography.Text>
            </Space>
          }
          className="workbench-alert"
        />
      )}
```

- [ ] **Step 5: Run UI-state tests to verify GREEN**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: pass.

## Task 5: Portable Smoke RED Tests and PDF Smoke Keys

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\tests\test_smoke_portable_helpers.py`
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`

- [ ] **Step 1: Add failing smoke helper tests**

In `backend/tests/test_smoke_portable_helpers.py`, add after DOCX helper tests:

```python
def test_pdf_has_pdf_magic_accepts_pdf_header(tmp_path):
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF-1.7\n% TraceUSB test\n")

    assert smoke_portable.pdf_has_pdf_magic(pdf_path)


def test_pdf_has_pdf_magic_rejects_non_pdf_and_missing_file(tmp_path):
    bad_pdf = tmp_path / "bad.pdf"
    bad_pdf.write_text("not a pdf", encoding="utf-8")

    assert not smoke_portable.pdf_has_pdf_magic(bad_pdf)
    assert not smoke_portable.pdf_has_pdf_magic(tmp_path / "missing.pdf")


def test_pdf_bytes_contains_marker_reads_latin_text(tmp_path):
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF-1.7\n(EV-20260628-0001) Tj\n")

    assert smoke_portable.pdf_bytes_contains_marker(pdf_path, "EV-20260628-0001")
    assert not smoke_portable.pdf_bytes_contains_marker(pdf_path, "EV-20260628-9999")
```

- [ ] **Step 2: Run helper tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: fail because `pdf_has_pdf_magic` and `pdf_bytes_contains_marker` do not exist.

- [ ] **Step 3: Add PDF helper functions**

In `scripts/smoke_portable.py`, add after `docx_document_text`:

```python
def pdf_has_pdf_magic(path: Path) -> bool:
    try:
        return path.read_bytes().startswith(b"%PDF-")
    except OSError:
        return False


def pdf_bytes_contains_marker(path: Path, marker: str) -> bool:
    try:
        text = path.read_bytes().decode("latin-1", errors="ignore")
    except OSError:
        return False
    return marker in text
```

- [ ] **Step 4: Call PDF endpoint after DOCX endpoint**

In `scripts/smoke_portable.py`, after the DOCX request:

```python
        final_draft_pdf_status, _, final_draft_pdf_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft/pdf",
        )
```

Decode it with the other report bodies:

```python
        final_draft_pdf = json.loads(final_draft_pdf_body.decode("utf-8"))
```

- [ ] **Step 5: Add PDF audit and artifact checks**

After `final_draft_docx_audit_present`:

```python
        final_draft_pdf_audit_present = any(
            item.get("action_type") == "report.final_draft_pdf.saved"
            for item in audit_read["audit_events"]
        )
```

After DOCX path checks:

```python
        final_draft_pdf_path = Path(final_draft_pdf["abs_path"])
        final_draft_pdf_exists = final_draft_pdf_path.is_file()
        final_draft_pdf_rel_path_under_reports = rel_path_under_case_subdir(
            home,
            args.case_id,
            final_draft_pdf["rel_path"],
            "reports/final-drafts",
        )
        final_draft_pdf_has_pdf_magic = (
            pdf_has_pdf_magic(final_draft_pdf_path)
            if final_draft_pdf_exists
            else False
        )
        final_draft_pdf_has_evidence_reference = (
            pdf_bytes_contains_marker(final_draft_pdf_path, "EV-")
            if final_draft_pdf_exists
            else False
        )
```

- [ ] **Step 6: Print and enforce PDF smoke keys**

In the `checks` dict after DOCX keys, add:

```python
            "final_draft_pdf_status": final_draft_pdf_status,
            "final_draft_pdf_rel_path": final_draft_pdf["rel_path"],
            "final_draft_pdf_exists": final_draft_pdf_exists,
            "final_draft_pdf_rel_path_under_reports": final_draft_pdf_rel_path_under_reports,
            "final_draft_pdf_sha256_len": len(final_draft_pdf["sha256"]),
            "final_draft_pdf_has_pdf_magic": final_draft_pdf_has_pdf_magic,
            "final_draft_pdf_has_evidence_reference": final_draft_pdf_has_evidence_reference,
            "final_draft_pdf_audit_present": final_draft_pdf_audit_present,
```

In the HTTP status failure block, add:

```python
            or final_draft_pdf_status != 200
```

In the invariant failure block after DOCX checks, add:

```python
            or not final_draft_pdf_exists
            or not final_draft_pdf_rel_path_under_reports
            or len(final_draft_pdf["sha256"]) != 64
            or not final_draft_pdf_has_pdf_magic
            or not final_draft_pdf_has_evidence_reference
            or not final_draft_pdf_audit_present
```

- [ ] **Step 7: Run smoke helper tests to verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: pass.

## Task 6: Documentation and Status Matrix

**Files:**
- Modify: `D:\Projects\TraceUSB\docs\design\11_REPORT_GENERATOR.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update report generator design**

In `docs/design/11_REPORT_GENERATOR.md`, add after DOCX section:

```markdown
## 10. P0 实现补充：PDF Final Report Export v1

P0 提供 `POST /api/cases/{case_id}/reports/final-draft/pdf`，将 deterministic Final Report Draft 导出为 `.pdf` artifact。

PDF v1 使用 `reportlab>=5.0.0` 直接生成 PDF，不通过 DOCX 转换，不依赖 Office automation、LibreOffice、Pandoc、Playwright 或 WeasyPrint。PDF writer 注册 `STSong-Light` CID font 以支持中文 UI 文本渲染。

该 endpoint 不调用 MiniMax 或其他云端 LLM，不新增事实判断，不写 Graph / Task / Evidence / Command。PDF 内容必须与 Markdown / DOCX Final Report Draft 使用同一 report model，保留 Evidence ID、Evidence Appendix SHA256 和 Windows Event observation wording。

报告保存到：

* `cases/<case_id>/reports/final-drafts/`

返回：

* `case_id`
* `abs_path`
* `rel_path`
* `sha256`
* `size`
* `audit.action_type = report.final_draft_pdf.saved`
* `audit.audit_id`

PDF v1 只承诺语义可读、Evidence ID 可追溯和便携落盘，不承诺正式出版级封面、品牌模板、图表嵌入、书签、目录、页眉页脚或像素级排版。
```

- [ ] **Step 2: Update endpoint design**

In `docs/design/20_P0_FASTAPI_ENDPOINTS.md`, add after DOCX endpoint section:

```markdown
## 5.4 PDF Final Report Export v1

`POST /api/cases/{case_id}/reports/final-draft/pdf`

基于当前 deterministic Final Report Draft report model 生成 `.pdf` artifact。该 endpoint 不调用 MiniMax，不新增事实判断，不写 Graph / Task / Evidence / Command。

返回：

* `case_id`
* `abs_path`
* `rel_path`
* `sha256`
* `size`
* `audit.action_type = report.final_draft_pdf.saved`
* `audit.audit_id`

约束：

* PDF 保存到 `cases/<case_id>/reports/final-drafts/`。
* 返回路径必须同时包含当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。
* 使用 `reportlab>=5.0.0` 直接生成 PDF，并注册 `STSong-Light` CID font 支持中文文本。
* PDF 必须保留 Evidence ID references 和 Evidence Appendix SHA256。
* 不得返回 `MiniMax_API_KEY` 明文。
```

- [ ] **Step 3: Update portable packaging design**

In `docs/design/21_PORTABLE_PACKAGING.md`, add after the DOCX smoke step:

```markdown
22. 调用 `POST /api/cases/{case_id}/reports/final-draft/pdf`，确认 PDF artifact 位于 `cases/<case_id>/reports/final-drafts/`，包含 `%PDF-` header、Evidence ID reference，并写入 `report.final_draft_pdf.saved` audit。
```

Renumber subsequent smoke steps if the section uses numbered list syntax.

Add to runtime dependency discussion:

```markdown
`packaging/requirements-runtime.txt` 包含 `reportlab>=5.0.0`，用于 PDF Final Report Export v1。便携 smoke 必须验证 runtime 中该依赖可被后端导入并生成 PDF artifact。
```

Add acceptance item:

```markdown
17. 便携 smoke 能生成 PDF Final Report artifact，并确认 `final_draft_pdf_exists=True`、`final_draft_pdf_has_pdf_magic=True`、`final_draft_pdf_has_evidence_reference=True`。
```

- [ ] **Step 4: Update status matrix only after tests and smoke pass**

In `docs/design/22_P0_STATUS_MATRIX.md`, update the verification snapshot with PDF focused test and portable smoke evidence.

Add portable smoke keys:

```text
final_draft_pdf_status=200
final_draft_pdf_exists=True
final_draft_pdf_rel_path_under_reports=True
final_draft_pdf_sha256_len=64
final_draft_pdf_has_pdf_magic=True
final_draft_pdf_has_evidence_reference=True
final_draft_pdf_audit_present=True
```

Add matrix row after DOCX:

```markdown
| PDF Final Report Export v1 | `POST /api/cases/{case_id}/reports/final-draft/pdf` | `backend/tests/test_report_pdf.py`, `backend/tests/test_smoke_portable_helpers.py`, portable smoke | `final_draft_pdf_status=200`, `final_draft_pdf_exists=True`, `final_draft_pdf_has_pdf_magic=True`, `final_draft_pdf_has_evidence_reference=True` | verified |
```

Replace the PDF gap row with:

```markdown
| Advanced report templates / branding / PDF layout polish | future | PDF v1 is implemented as deterministic semantic export; cover pages, branding, graph images, bookmarks, table of contents, and publication-grade layout remain future. |
```

## Task 7: Focused Verification

**Files:**
- No source changes unless fixing focused failures.

- [ ] **Step 1: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_pdf.py tests/test_report_docx.py tests/test_reports.py -q
Pop-Location
```

Expected: all selected tests pass.

- [ ] **Step 2: Run smoke helper tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: all selected tests pass.

- [ ] **Step 3: Run API focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_p0.py tests/test_api_case_read.py tests/test_report_pdf.py -q
Pop-Location
```

Expected: all selected tests pass.

- [ ] **Step 4: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state tests pass and Vite build exits 0. Existing Vite chunk-size warning is acceptable.

## Task 8: Portable Build and Smoke

**Files:**
- Generated package: `D:\Projects\TraceUSB\dist\TraceUSB-portable\`

- [ ] **Step 1: Rebuild portable package**

Run:

```powershell
scripts\build_portable.ps1 -Clean
```

Expected: package prepared at `dist\TraceUSB-portable`; development runtime may be classified as `venv`.

- [ ] **Step 2: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-PDF-SMOKE
```

Expected PDF keys:

```text
final_draft_pdf_status=200
final_draft_pdf_exists=True
final_draft_pdf_rel_path_under_reports=True
final_draft_pdf_sha256_len=64
final_draft_pdf_has_pdf_magic=True
final_draft_pdf_has_evidence_reference=True
final_draft_pdf_audit_present=True
```

Existing key groups such as `mapping_schema_status=200`, `event_parse_status=200`, `timeline_status=200`, `final_draft_docx_status=200`, `audit_export_status=200`, and `command_status=200` must remain green.

## Task 9: Hygiene, Secret Scan, and File Checkpoint

**Files:**
- No source changes unless fixing verification failures.

- [ ] **Step 1: Portable hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name,Length
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-PDF-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

- `config` contains only `local.env.example`.
- Smoke case directory is absent unless `--keep-case` was used.
- No `LISTENING` output for `8765`.

- [ ] **Step 2: Secret scan**

Run:

```powershell
rg -n --hidden --glob '!frontend/node_modules/**' --glob '!frontend/dist/**' --glob '!dist/TraceUSB-portable/runtime/**' --glob '!dist/TraceUSB-portable/frontend/dist/**' --glob '!dist/TraceUSB-portable/backend/.venv/**' --glob '!backend/.venv/**' --glob '!logs/claude_reviews/**' --glob '!*.map' '(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*["''][A-Za-z0-9_\-]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----' backend frontend scripts docs config samples packaging
```

Expected: no real secrets. If test fixtures containing fake secret text appear, verify they are synthetic and do not match the real `MiniMax_API_KEY`.

- [ ] **Step 3: File checkpoint**

Run:

```powershell
Get-ChildItem backend\app\services\pdf_writer.py,backend\app\services\reports.py,backend\app\api\reports.py,backend\tests\test_report_pdf.py,backend\tests\test_smoke_portable_helpers.py,backend\pyproject.toml,frontend\src\api\client.ts,frontend\src\pages\AiProgress.tsx,frontend\src\pages\__tests__\ui-state.test.mjs,scripts\smoke_portable.py,packaging\requirements-runtime.txt,docs\design\11_REPORT_GENERATOR.md,docs\design\20_P0_FASTAPI_ENDPOINTS.md,docs\design\21_PORTABLE_PACKAGING.md,docs\design\22_P0_STATUS_MATRIX.md | Select-Object FullName,Length,LastWriteTime
```

Expected: all changed files exist and have current timestamps.

## Self-Review Notes

- Spec coverage: Tasks cover PDF writer, service/API, frontend UI, portable smoke, docs, dependency manifests, audit, path, hash, secret boundary, and no-mutation requirements.
- Dependency policy: Plan adds only `reportlab>=5.0.0`; it excludes WeasyPrint, Playwright, Pandoc, LibreOffice, Office automation, `python-docx`, and `lxml`.
- TDD: Backend PDF tests are written before PDF service/API implementation; frontend source-inspection tests are written before frontend implementation; smoke helper tests are written before smoke helper implementation.
- Risk control: PDF tests check `%PDF-`, `STSong-Light`, Evidence ID markers, SHA256 markers, audit event details, API secret non-exposure, and case record counts.
- Scope: PDF v1 is semantic export only. Branding, cover pages, graph images, bookmarks, table of contents, native PDF preview, and publication-grade layout remain out of scope.
