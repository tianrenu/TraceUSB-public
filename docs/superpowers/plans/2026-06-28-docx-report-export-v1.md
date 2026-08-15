# DOCX Report Export v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a stdlib-only `.docx` export path for the deterministic Final Report Draft, preserving Evidence ID traceability, audit coverage, portable paths, and portable smoke evidence.

**Architecture:** Refactor Final Report Draft generation around a small private report model, render Markdown and DOCX from the same model, and expose `POST /api/cases/{case_id}/reports/final-draft/docx`. Generate DOCX using a minimal OOXML package writer built with Python stdlib `zipfile` and XML escaping, avoiding `python-docx`, `lxml`, Office automation, Pandoc, or LibreOffice.

**Tech Stack:** Python stdlib (`zipfile`, `xml.sax.saxutils`, `xml.etree.ElementTree` in tests), FastAPI, pytest, React + TypeScript + Ant Design UI-state tests, existing portable smoke script.

---

## Current Constraints

- Workspace is not a Git repository; replace commit steps with file checkpoints.
- Do not add command restrictions, approval gates, or default redaction.
- Do not log, display, or write real `MiniMax_API_KEY`, `.env`, token, password, or private key content.
- Do not add new third-party runtime dependencies.
- Do not add `python-docx`, `lxml`, LibreOffice, Pandoc, or Office automation.
- Do not add case.db tables or alter existing database schema.
- Do not change Graph, Task, Evidence, Command, Timeline, or confirmed fact semantics.
- DOCX export is an artifact export only; it does not create new investigative facts.

## Files

- Create: `D:\Projects\TraceUSB\backend\app\services\docx_writer.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_report_docx.py`
- Modify: `D:\Projects\TraceUSB\backend\app\services\reports.py`
- Modify: `D:\Projects\TraceUSB\backend\app\api\reports.py`
- Modify: `D:\Projects\TraceUSB\frontend\src\api\client.ts`
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\AiProgress.tsx`
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\__tests__\ui-state.test.mjs`
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`
- Modify: `D:\Projects\TraceUSB\docs\design\11_REPORT_GENERATOR.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

## Task 1: Backend RED Tests for DOCX Export

**Files:**
- Create: `D:\Projects\TraceUSB\backend\tests\test_report_docx.py`
- Later modify: `D:\Projects\TraceUSB\backend\app\services\reports.py`
- Later modify: `D:\Projects\TraceUSB\backend\app\api\reports.py`

- [ ] **Step 1: Create the failing DOCX test file**

Create `backend/tests/test_report_docx.py`:

```python
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from fastapi.testclient import TestClient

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
    save_final_report_draft_docx_artifact,
)
from app.services.scenarios import load_builtin_scenario
from app.services.windows_events import parse_windows_event_evidence


ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = ROOT / "samples" / "scenarios" / "multi-hop-trace-001"
EVENT_FIXTURE = SCENARIO_DIR / "14_windows_security_events.json"


def _load_report_case(tmp_path: Path, case_id: str = "CASE-20260628-docx"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)
    return runtime, scenario


def _docx_required_names(path: Path) -> set[str]:
    with zipfile.ZipFile(path) as archive:
        return set(archive.namelist())


def _docx_document_xml(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return archive.read("word/document.xml").decode("utf-8")


def _docx_text(path: Path) -> str:
    xml_text = _docx_document_xml(path)
    root = ElementTree.fromstring(xml_text)
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    return "\n".join(
        node.text or ""
        for node in root.findall(".//w:t", namespace)
    )


def _section(markdown: str, heading: str, next_heading: str) -> str:
    start = markdown.index(heading)
    end = markdown.index(next_heading, start)
    return markdown[start:end]


def test_save_final_report_docx_writes_ooxml_artifact_and_audit(tmp_path: Path):
    runtime, scenario = _load_report_case(tmp_path)
    case_id = scenario["case"]["case_id"]

    result = save_final_report_draft_docx_artifact(runtime, case_id)

    output_path = Path(result["abs_path"])
    names = _docx_required_names(output_path)
    document_xml = _docx_document_xml(output_path)
    text = _docx_text(output_path)
    audits = list_audit_events(runtime, case_id)
    saved_events = [
        event for event in audits if event["action_type"] == "report.final_draft_docx.saved"
    ]

    assert result["case_id"] == case_id
    assert result["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    assert result["rel_path"].endswith(".docx")
    assert output_path.is_file()
    assert len(result["sha256"]) == 64
    assert result["size"] == output_path.stat().st_size
    assert result["audit"]["action_type"] == "report.final_draft_docx.saved"
    assert result["audit"]["audit_id"]
    assert "[Content_Types].xml" in names
    assert "_rels/.rels" in names
    assert "docProps/core.xml" in names
    assert "docProps/app.xml" in names
    assert "word/document.xml" in names
    assert "word/styles.xml" in names
    ElementTree.fromstring(document_xml)
    assert "TraceUSB 最终报告草稿" in text
    assert "Incident Overview" in text
    assert "Confirmed Facts" in text
    assert "Investigation Timeline Summary" in text
    assert "Evidence Appendix" in text
    assert "EV-" in text
    assert scenario["evidence"][0]["sha256"] in text
    assert len(saved_events) == 1
    assert saved_events[0]["details"]["rel_path"] == result["rel_path"]
    assert saved_events[0]["details"]["sha256"] == result["sha256"]
    assert saved_events[0]["details"]["format"] == "docx"
    assert saved_events[0]["details"]["source"] == "deterministic_final_report_draft"


def test_final_report_docx_matches_markdown_evidence_gating(tmp_path: Path):
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260628-docx-gating")
    case_id = scenario["case"]["case_id"]

    markdown = build_final_report_draft_markdown(runtime, case_id)
    result = save_final_report_draft_docx_artifact(runtime, case_id)
    text = _docx_text(Path(result["abs_path"]))
    confirmed = _section(markdown, "## Confirmed Facts", "## Investigation Timeline Summary")
    confirmed_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]

    assert confirmed_lines
    assert all("EV-" in line for line in confirmed_lines)
    assert "EV-" in text
    assert "FinanceUpdater" not in confirmed
    assert "FinanceUpdater" not in text.split("Unconfirmed Risks / Hypotheses")[0]


def test_final_report_docx_includes_windows_event_observation_without_confirming_attack(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-docx-events",
        name="DOCX Events",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        EVENT_FIXTURE,
        "windows_event_log",
    )
    parse_windows_event_evidence(runtime, workspace.case_id, evidence.evidence_id)

    result = save_final_report_draft_docx_artifact(runtime, workspace.case_id)
    text = _docx_text(Path(result["abs_path"]))

    assert "Windows Event 4625 observed in Security." in text
    assert evidence.evidence_id in text
    assert "confirmed brute force" not in text.lower()
    assert "确认暴力破解" not in text


def test_final_report_docx_does_not_create_case_records(tmp_path: Path):
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260628-docx-nomutate")
    case_id = scenario["case"]["case_id"]
    db_path = tmp_path / "cases" / case_id / "case.db"
    with create_session(db_path) as session:
        before = {
            "evidence": len(session.query(EvidenceRecord).all()),
            "commands": len(session.query(CommandRecord).all()),
            "tasks": len(session.query(TaskRecord).all()),
            "nodes": len(session.query(GraphNodeRecord).all()),
            "edges": len(session.query(GraphEdgeRecord).all()),
        }

    save_final_report_draft_docx_artifact(runtime, case_id)

    with create_session(db_path) as session:
        after = {
            "evidence": len(session.query(EvidenceRecord).all()),
            "commands": len(session.query(CommandRecord).all()),
            "tasks": len(session.query(TaskRecord).all()),
            "nodes": len(session.query(GraphNodeRecord).all()),
            "edges": len(session.query(GraphEdgeRecord).all()),
        }
    assert after == before


def test_final_report_docx_api_returns_paths_and_does_not_expose_minimax_key(tmp_path: Path, monkeypatch):
    secret_key = "docx-report-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    runtime, scenario = _load_report_case(tmp_path, "CASE-20260628-docx-api")
    case_id = scenario["case"]["case_id"]
    client = TestClient(app)

    response = client.post(f"/api/cases/{case_id}/reports/final-draft/docx")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == case_id
    assert payload["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
    assert payload["rel_path"].endswith(".docx")
    assert Path(payload["abs_path"]).is_file()
    assert len(payload["sha256"]) == 64
    assert payload["size"] > 0
    assert payload["audit"]["action_type"] == "report.final_draft_docx.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert secret_key not in response.text
    _ = runtime  # Keep runtime explicit in this test setup.


def test_final_report_docx_api_missing_case_returns_404(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260628-docx-missing/reports/final-draft/docx")

    assert response.status_code == 404


def test_final_report_docx_sparse_case_is_readable(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260628-docx-sparse",
        "Sparse DOCX",
        "Trace Lab",
    )

    result = save_final_report_draft_docx_artifact(runtime, workspace.case_id)
    text = _docx_text(Path(result["abs_path"]))

    assert "TraceUSB 最终报告草稿" in text
    assert "Confirmed Facts" in text
    assert "暂无已确认事实。" in text
    assert "Evidence Appendix" in text
```

- [ ] **Step 2: Run the new tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_docx.py -q
Pop-Location
```

Expected: fail with `ImportError` or `AttributeError` because `save_final_report_draft_docx_artifact` does not exist.

## Task 2: Shared Report Model and Markdown Renderer

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\app\services\reports.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_reports.py`

- [ ] **Step 1: Add report model helpers without changing public behavior**

In `backend/app/services/reports.py`, add typed helper aliases near imports:

```python
ReportBlock = dict[str, Any]
ReportSection = dict[str, Any]
ReportModel = dict[str, Any]
```

Replace `build_final_report_draft_markdown` with a model + render wrapper:

```python
def build_final_report_draft_markdown(runtime: RuntimePaths, case_id: str) -> str:
    return _render_report_model_markdown(_build_final_report_draft_model(runtime, case_id))
```

Add `_build_final_report_draft_model` immediately below:

```python
def _build_final_report_draft_model(runtime: RuntimePaths, case_id: str) -> ReportModel:
    case_status = build_case_status(runtime, case_id)
    case = case_status["case"]
    graph = read_graph(runtime, case_id)
    evidence = list_evidence(runtime, case_id)
    commands = list_commands(runtime, case_id)
    tasks = list_tasks(runtime, case_id)
    audit_events = list_audit_events(runtime, case_id)
    timeline = build_case_timeline(runtime, case_id)
    generated_at = datetime.now(timezone.utc).isoformat()

    return {
        "title": "TraceUSB 最终报告草稿",
        "generated_at": generated_at,
        "sections": [
            {
                "heading": "Incident Overview",
                "blocks": [
                    {"type": "bullet", "text": "DRAFT - 待人工复核"},
                    {"type": "bullet", "text": f"Case ID: `{_inline(case['case_id'])}`"},
                    {"type": "bullet", "text": f"Case Name: {_inline(case.get('name') or '未填写')}"},
                    {"type": "bullet", "text": f"Customer: {_inline(case.get('customer_name') or '未填写')}"},
                    {"type": "bullet", "text": f"Generated At UTC: `{generated_at}`"},
                    {
                        "type": "bullet",
                        "text": (
                            f"Current Records: {case_status['summary_counts']['evidence']} Evidence, "
                            f"{case_status['summary_counts']['commands']} Commands, "
                            f"{case_status['summary_counts']['tasks']} Tasks, "
                            f"{case_status['summary_counts']['graph_edges']} Graph Edges"
                        ),
                    },
                ],
            },
            {
                "heading": "Confirmed Facts",
                "blocks": _line_blocks(_confirmed_fact_lines(graph, evidence, commands)),
            },
            {
                "heading": "Investigation Timeline Summary",
                "blocks": _line_blocks(_timeline_lines(timeline["events"])),
            },
            {
                "heading": "Graph Findings / Attack Path Draft",
                "blocks": _line_blocks(_graph_finding_lines(graph)),
            },
            {
                "heading": "Command & Collection Summary",
                "blocks": _line_blocks(_command_summary_lines(commands)),
            },
            {
                "heading": "Open Blockers / Missing Information",
                "blocks": _line_blocks(_blocker_lines(case_status["blockers"])),
            },
            {
                "heading": "Unconfirmed Risks / Hypotheses",
                "blocks": _line_blocks(_hypothesis_lines(graph, tasks, audit_events)),
            },
            {
                "heading": "Evidence Appendix",
                "blocks": [
                    {
                        "type": "table",
                        "headers": [
                            "Evidence ID",
                            "Source Type",
                            "Original Filename",
                            "SHA256",
                            "Stored Rel Path",
                        ],
                        "rows": _evidence_appendix_rows(evidence),
                        "empty_text": "暂无 Evidence。",
                    }
                ],
            },
        ],
    }
```

Add line/table renderer helpers near existing line helpers:

```python
def _line_blocks(lines: list[str]) -> list[ReportBlock]:
    blocks: list[ReportBlock] = []
    for line in lines:
        if line.startswith("- "):
            blocks.append({"type": "bullet", "text": line[2:]})
        elif line.startswith("  - "):
            blocks.append({"type": "bullet", "text": line[4:], "indent": 1})
        elif line:
            blocks.append({"type": "paragraph", "text": line})
    return blocks


def _evidence_appendix_rows(evidence: list[dict[str, Any]]) -> list[list[str]]:
    rows: list[list[str]] = []
    for item in evidence:
        rows.append(
            [
                _cell(item.get("evidence_id")),
                _cell(item.get("source_type")),
                _cell(item.get("original_filename")),
                _cell(item.get("sha256")),
                _cell(item.get("stored_rel_path")),
            ]
        )
    return rows


def _render_report_model_markdown(model: ReportModel) -> str:
    lines: list[str] = [f"# {model['title']}", ""]
    for section in model["sections"]:
        lines.extend([f"## {section['heading']}", ""])
        for block in section["blocks"]:
            lines.extend(_render_block_markdown(block))
        lines.append("")
    lines.extend(["<!-- end-of-report -->", ""])
    return "\n".join(lines)


def _render_block_markdown(block: ReportBlock) -> list[str]:
    block_type = block.get("type")
    if block_type == "bullet":
        indent = "  " * int(block.get("indent", 0))
        return [f"{indent}- {block.get('text', '')}"]
    if block_type == "table":
        rows = block.get("rows", [])
        if not rows:
            return [str(block.get("empty_text") or "")]
        headers = [str(value) for value in block["headers"]]
        lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
        ]
        for row in rows:
            lines.append("| " + " | ".join(str(value) for value in row) + " |")
        return lines
    return [str(block.get("text") or "")]
```

Remove the old `_evidence_appendix_lines` function if it is no longer used, or keep it only if tests still reference it indirectly. The public Markdown output should remain section-compatible and Evidence ID gated.

- [ ] **Step 2: Run existing report tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py -q
Pop-Location
```

Expected: pass. If failures show only minor Markdown spacing differences, adjust `_render_report_model_markdown` to preserve the existing sections and sentinel `<!-- end-of-report -->`.

## Task 3: Stdlib-Only DOCX Writer

**Files:**
- Create: `D:\Projects\TraceUSB\backend\app\services\docx_writer.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_report_docx.py`

- [ ] **Step 1: Add minimal OOXML writer**

Create `backend/app/services/docx_writer.py`:

```python
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CP_NS = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
DC_NS = "http://purl.org/dc/elements/1.1/"
DCTERMS_NS = "http://purl.org/dc/terms/"
DCTYPE_NS = "http://purl.org/dc/dcmitype/"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"


def write_docx_report(
    output_path: Path,
    report_model: dict[str, Any],
    *,
    created_at: datetime | None = None,
) -> None:
    created = created_at or datetime.now(timezone.utc)
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    created_iso = created.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output_path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _content_types_xml())
        archive.writestr("_rels/.rels", _root_relationships_xml())
        archive.writestr("docProps/core.xml", _core_properties_xml(report_model, created_iso))
        archive.writestr("docProps/app.xml", _app_properties_xml())
        archive.writestr("word/document.xml", _document_xml(report_model))
        archive.writestr("word/styles.xml", _styles_xml())


def _document_xml(report_model: dict[str, Any]) -> str:
    body: list[str] = []
    body.append(_paragraph(str(report_model.get("title") or ""), style="Title"))
    for section in report_model.get("sections", []):
        body.append(_paragraph(str(section.get("heading") or ""), style="Heading1"))
        for block in section.get("blocks", []):
            body.extend(_block_xml(block))
    body.append(
        '<w:sectPr>'
        '<w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>'
        "</w:sectPr>"
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}">'
        "<w:body>"
        + "".join(body)
        + "</w:body></w:document>"
    )


def _block_xml(block: dict[str, Any]) -> list[str]:
    block_type = block.get("type")
    if block_type == "bullet":
        indent = int(block.get("indent", 0))
        return [_paragraph(str(block.get("text") or ""), bullet=True, indent=indent)]
    if block_type == "table":
        rows = block.get("rows", [])
        if not rows:
            return [_paragraph(str(block.get("empty_text") or ""))]
        return [_table_xml(block.get("headers", []), rows)]
    return [_paragraph(str(block.get("text") or ""))]


def _paragraph(text: str, *, style: str = "", bullet: bool = False, indent: int = 0) -> str:
    properties: list[str] = []
    if style:
        properties.append(f'<w:pStyle w:val="{_xml_attr(style)}"/>')
    if bullet:
        left = 720 + (indent * 360)
        properties.append(f'<w:ind w:left="{left}" w:hanging="360"/>')
    p_pr = f"<w:pPr>{''.join(properties)}</w:pPr>" if properties else ""
    prefix = "<w:r><w:t>- </w:t></w:r>" if bullet else ""
    return f"<w:p>{p_pr}{prefix}<w:r><w:t xml:space=\"preserve\">{_xml_text(text)}</w:t></w:r></w:p>"


def _table_xml(headers: list[Any], rows: list[list[Any]]) -> str:
    all_rows = [[str(value) for value in headers]]
    all_rows.extend([[str(value) for value in row] for row in rows])
    table_rows = []
    for row in all_rows:
        cells = "".join(
            "<w:tc><w:tcPr><w:tcW w:w=\"2400\" w:type=\"dxa\"/></w:tcPr>"
            f"{_paragraph(cell)}</w:tc>"
            for cell in row
        )
        table_rows.append(f"<w:tr>{cells}</w:tr>")
    return (
        "<w:tbl>"
        "<w:tblPr><w:tblW w:w=\"0\" w:type=\"auto\"/>"
        "<w:tblBorders>"
        "<w:top w:val=\"single\" w:sz=\"4\" w:space=\"0\" w:color=\"auto\"/>"
        "<w:left w:val=\"single\" w:sz=\"4\" w:space=\"0\" w:color=\"auto\"/>"
        "<w:bottom w:val=\"single\" w:sz=\"4\" w:space=\"0\" w:color=\"auto\"/>"
        "<w:right w:val=\"single\" w:sz=\"4\" w:space=\"0\" w:color=\"auto\"/>"
        "<w:insideH w:val=\"single\" w:sz=\"4\" w:space=\"0\" w:color=\"auto\"/>"
        "<w:insideV w:val=\"single\" w:sz=\"4\" w:space=\"0\" w:color=\"auto\"/>"
        "</w:tblBorders></w:tblPr>"
        + "".join(table_rows)
        + "</w:tbl>"
    )


def _content_types_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>"""


def _root_relationships_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>"""


def _core_properties_xml(report_model: dict[str, Any], created_iso: str) -> str:
    title = _xml_text(str(report_model.get("title") or "TraceUSB Final Report Draft"))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<cp:coreProperties xmlns:cp="{CP_NS}" xmlns:dc="{DC_NS}" xmlns:dcterms="{DCTERMS_NS}" '
        f'xmlns:dcmitype="{DCTYPE_NS}" xmlns:xsi="{XSI_NS}">'
        f"<dc:title>{title}</dc:title>"
        "<dc:creator>TraceUSB</dc:creator>"
        "<cp:lastModifiedBy>TraceUSB</cp:lastModifiedBy>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{created_iso}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{created_iso}</dcterms:modified>'
        "</cp:coreProperties>"
    )


def _app_properties_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
  xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <Application>TraceUSB</Application>
</Properties>"""


def _styles_xml() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W_NS}">
  <w:style w:type="paragraph" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
  <w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:rPr><w:b/><w:sz w:val="26"/></w:rPr></w:style>
</w:styles>"""


def _xml_text(value: str) -> str:
    return escape(value, {'"': "&quot;", "'": "&apos;"})


def _xml_attr(value: str) -> str:
    return _xml_text(value)
```

- [ ] **Step 2: Run DOCX tests to confirm failures move to missing service**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_docx.py -q
Pop-Location
```

Expected: still fail because `save_final_report_draft_docx_artifact` is not implemented, but no import error for `app.services.docx_writer` should occur once the service imports it in the next task.

## Task 4: DOCX Service and API Endpoint

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\app\services\reports.py`
- Modify: `D:\Projects\TraceUSB\backend\app\api\reports.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_report_docx.py`

- [ ] **Step 1: Add service function**

In `backend/app/services/reports.py`, add import:

```python
from app.services.docx_writer import write_docx_report
```

Add public service after `save_final_report_draft_artifact`:

```python
def save_final_report_draft_docx_artifact(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    model = _build_final_report_draft_model(runtime, case_id)
    return _save_docx_report_artifact(
        runtime=runtime,
        case_id=case_id,
        report_model=model,
        subdir="final-drafts",
        filename_prefix="final-draft",
        action_type="report.final_draft_docx.saved",
    )
```

Add `_save_docx_report_artifact` after `_save_markdown_report_artifact`:

```python
def _save_docx_report_artifact(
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
    output_path = output_dir / f"{filename_prefix}-{timestamp}-{uuid4().hex[:8]}.docx"
    write_docx_report(output_path, report_model)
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
            "format": "docx",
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

- [ ] **Step 2: Add API endpoint**

In `backend/app/api/reports.py`, update imports:

```python
from app.services.reports import (
    save_final_report_draft_artifact,
    save_final_report_draft_docx_artifact,
    save_progress_note_artifact,
)
```

Add endpoint after `save_case_final_report_draft`:

```python
@router.post("/final-draft/docx")
def save_case_final_report_draft_docx(case_id: str):
    try:
        return save_final_report_draft_docx_artifact(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 3: Run DOCX tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_docx.py -q
Pop-Location
```

Expected: pass.

- [ ] **Step 4: Run existing report tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py -q
Pop-Location
```

Expected: pass. This proves Markdown Final Report Draft behavior did not regress.

## Task 5: Frontend API Contract and UI Trigger

**Files:**
- Modify: `D:\Projects\TraceUSB\frontend\src\api\client.ts`
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\AiProgress.tsx`
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\__tests__\ui-state.test.mjs`

- [ ] **Step 1: Add frontend API type and client function**

In `frontend/src/api/client.ts`, add after `SaveFinalReportDraftResponse`:

```ts
export interface SaveFinalReportDocxResponse {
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

Add after `saveFinalReportDraft`:

```ts
export async function saveFinalReportDocx(
  caseId: string
): Promise<SaveFinalReportDocxResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/final-draft/docx`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveFinalReportDocxResponse>(response, "final report docx");
}
```

- [ ] **Step 2: Add UI state and action**

In `frontend/src/pages/AiProgress.tsx`, update icon import:

```ts
import { FileDoneOutlined, FileWordOutlined, ReloadOutlined, SaveOutlined } from "@ant-design/icons";
```

Update API import:

```ts
import {
  getCaseStatus,
  getSampleProgressNote,
  saveFinalReportDocx,
  saveFinalReportDraft,
  saveProgressNoteArtifact
} from "../api/client";
```

Add state near final draft state:

```ts
  const [docxExporting, setDocxExporting] = useState(false);
  const [docxRelPath, setDocxRelPath] = useState("");
  const [docxSha256, setDocxSha256] = useState("");
```

In the `useEffect`, clear DOCX state when case changes:

```ts
    setDocxRelPath("");
    setDocxSha256("");
```

Add action after `generateFinalDraft`:

```ts
  const exportFinalDraftDocx = async () => {
    setDocxExporting(true);
    try {
      const result = await saveFinalReportDocx(caseId);
      setDocxRelPath(result.rel_path);
      setDocxSha256(result.sha256);
      message.success("Final Report DOCX 已导出");
    } catch (currentError) {
      message.error(
        currentError instanceof Error
          ? currentError.message
          : "final report docx export failed"
      );
    } finally {
      setDocxExporting(false);
    }
  };
```

Add button next to `生成 Final Report Draft`:

```tsx
          <Button
            icon={<FileWordOutlined />}
            onClick={() => void exportFinalDraftDocx()}
            loading={docxExporting}
          >
            导出 DOCX
          </Button>
```

Add success alert after `finalDraftRelPath` alert:

```tsx
      {docxRelPath && (
        <Alert
          type="success"
          showIcon
          message="Final Report DOCX 已落盘"
          description={
            <Space direction="vertical" size={4}>
              <Tag color="green">{docxRelPath}</Tag>
              <Typography.Text type="secondary">SHA256: {docxSha256}</Typography.Text>
            </Space>
          }
          className="workbench-alert"
        />
      )}
```

- [ ] **Step 3: Add UI-state tests**

In `frontend/src/pages/__tests__/ui-state.test.mjs`, update `API client exposes final report draft artifact contract` or add a new test after it:

```js
test("API client exposes final report DOCX artifact contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface SaveFinalReportDocxResponse/);
  assert.match(source, /size:\s*number/);
  assert.match(source, /export async function saveFinalReportDocx/);
  assert.match(source, /reports\/final-draft\/docx/);
});
```

Add after `AiProgress exposes Final Report Draft generation controls`:

```js
test("AiProgress exposes Final Report DOCX export controls", () => {
  const source = readPageSource("AiProgress.tsx");

  assert.match(source, /saveFinalReportDocx/);
  assert.match(source, /docxExporting/);
  assert.match(source, /docxRelPath/);
  assert.match(source, /docxSha256/);
  assert.match(source, /导出 DOCX/);
  assert.match(source, /Final Report DOCX 已落盘/);
});
```

- [ ] **Step 4: Run frontend UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: pass.

## Task 6: Portable Smoke Integration

**Files:**
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_smoke_portable_helpers.py`

- [ ] **Step 1: Add DOCX helper imports and checks**

At the top of `scripts/smoke_portable.py`, add:

```python
import zipfile
```

Add helper near `section_between`:

```python
def docx_has_required_ooxml(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            return {
                "[Content_Types].xml",
                "_rels/.rels",
                "docProps/core.xml",
                "docProps/app.xml",
                "word/document.xml",
                "word/styles.xml",
            }.issubset(names)
    except (OSError, zipfile.BadZipFile):
        return False


def docx_document_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            xml_text = archive.read("word/document.xml").decode("utf-8", errors="replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""
    return xml_text
```

The smoke can search `word/document.xml` directly for escaped text because Evidence IDs and SHA256 values do not require XML unescaping.

- [ ] **Step 2: Call DOCX endpoint after Markdown Final Draft**

After the current `final_draft_status` request:

```python
        final_draft_docx_status, _, final_draft_docx_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft/docx",
        )
```

Decode it with other JSON bodies:

```python
        final_draft_docx = json.loads(final_draft_docx_body.decode("utf-8"))
```

- [ ] **Step 3: Add DOCX derived checks**

After existing final draft checks:

```python
        final_draft_docx_path = Path(final_draft_docx["abs_path"])
        final_draft_docx_exists = final_draft_docx_path.is_file()
        final_draft_docx_rel_path_under_reports = rel_path_under_case_subdir(
            home,
            args.case_id,
            final_draft_docx["rel_path"],
            "reports/final-drafts",
        )
        final_draft_docx_xml = (
            docx_document_text(final_draft_docx_path)
            if final_draft_docx_exists
            else ""
        )
        final_draft_docx_has_evidence_reference = "EV-" in final_draft_docx_xml
        final_draft_docx_has_required_ooxml = (
            docx_has_required_ooxml(final_draft_docx_path)
            if final_draft_docx_exists
            else False
        )
```

After `final_draft_audit_present`, add:

```python
        final_draft_docx_audit_present = any(
            item.get("action_type") == "report.final_draft_docx.saved"
            for item in audit_read["audit_events"]
        )
```

- [ ] **Step 4: Print DOCX smoke keys**

In the `checks` dict near final draft keys, add:

```python
            "final_draft_docx_status": final_draft_docx_status,
            "final_draft_docx_rel_path": final_draft_docx["rel_path"],
            "final_draft_docx_exists": final_draft_docx_exists,
            "final_draft_docx_rel_path_under_reports": final_draft_docx_rel_path_under_reports,
            "final_draft_docx_sha256_len": len(final_draft_docx["sha256"]),
            "final_draft_docx_has_evidence_reference": final_draft_docx_has_evidence_reference,
            "final_draft_docx_has_required_ooxml": final_draft_docx_has_required_ooxml,
            "final_draft_docx_audit_present": final_draft_docx_audit_present,
```

Add status failure condition near `final_draft_status`:

```python
            or final_draft_docx_status != 200
```

Add invariant failure conditions near final draft checks:

```python
            or not final_draft_docx_exists
            or not final_draft_docx_rel_path_under_reports
            or len(final_draft_docx["sha256"]) != 64
            or not final_draft_docx_has_evidence_reference
            or not final_draft_docx_has_required_ooxml
            or not final_draft_docx_audit_present
```

- [ ] **Step 5: Run smoke helper tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: pass.

## Task 7: Documentation Updates

**Files:**
- Modify: `D:\Projects\TraceUSB\docs\design\11_REPORT_GENERATOR.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update report generator design**

In `docs/design/11_REPORT_GENERATOR.md`, add after section 8:

```markdown
## 9. P0 实现补充：DOCX Final Report Export v1

P0 提供 `POST /api/cases/{case_id}/reports/final-draft/docx`，将 deterministic Final Report Draft 导出为 Word-compatible `.docx` artifact。

DOCX v1 使用 stdlib-only minimal OOXML writer，不引入 `python-docx`、`lxml`、LibreOffice、Pandoc 或 Office automation，降低便携 runtime 风险。

该 endpoint 不调用 MiniMax 或其他云端 LLM，不新增事实判断，不写 Graph / Task / Evidence / Command。DOCX 内容必须与 Markdown Final Report Draft 使用同一 report model，保留 Evidence ID、Evidence Appendix SHA256 和 Windows Event observation wording。

报告保存到：

* `cases/<case_id>/reports/final-drafts/`

返回：

* `case_id`
* `abs_path`
* `rel_path`
* `sha256`
* `size`
* `audit.action_type = report.final_draft_docx.saved`
* `audit.audit_id`

PDF、模板、logo、封面、页眉页脚、图表嵌入和正式排版主题保留为后续阶段。
```

- [ ] **Step 2: Update endpoint design**

In `docs/design/20_P0_FASTAPI_ENDPOINTS.md`, add after `5.2 Deterministic Final Report Draft Artifact`:

```markdown
## 5.3 DOCX Final Report Export v1

`POST /api/cases/{case_id}/reports/final-draft/docx`

基于当前 deterministic Final Report Draft report model 生成 Word-compatible `.docx` artifact。该 endpoint 不调用 MiniMax，不新增事实判断，不写 Graph / Task / Evidence / Command。

返回：

* `case_id`
* `abs_path`
* `rel_path`
* `sha256`
* `size`
* `audit.action_type = report.final_draft_docx.saved`
* `audit.audit_id`

约束：

* DOCX 保存到 `cases/<case_id>/reports/final-drafts/`。
* 返回路径必须同时包含当前运行时绝对路径和相对 `TRACEUSB_HOME` 的相对路径。
* 使用 stdlib-only minimal OOXML writer，不新增 `python-docx` / `lxml` 等 runtime dependency。
* DOCX 必须保留 Evidence ID references 和 Evidence Appendix SHA256。
* 不得返回 `MiniMax_API_KEY` 明文。
```

- [ ] **Step 3: Update portable packaging design**

In `docs/design/21_PORTABLE_PACKAGING.md`, add a smoke step after Final Report Draft:

```markdown
* 调用 `POST /api/cases/{case_id}/reports/final-draft/docx`，确认 DOCX artifact 位于 `cases/<case_id>/reports/final-drafts/`，包含 required OOXML entries、Evidence ID reference，并写入 `report.final_draft_docx.saved` audit。
```

Add acceptance item:

```markdown
* 便携 smoke 能生成 DOCX Final Report artifact，并确认 `final_draft_docx_exists=True`、`final_draft_docx_has_required_ooxml=True`、`final_draft_docx_has_evidence_reference=True`。
```

- [ ] **Step 4: Update status matrix after smoke passes**

Do not mark verified until portable smoke passes. After smoke passes, update `docs/design/22_P0_STATUS_MATRIX.md`:

```markdown
| DOCX Final Report Export v1 | `POST /api/cases/{case_id}/reports/final-draft/docx` | `backend/tests/test_report_docx.py`, portable smoke | `final_draft_docx_status=200`, `final_draft_docx_exists=True`, `final_draft_docx_has_required_ooxml=True`, `final_draft_docx_has_evidence_reference=True` | verified |
```

Update future row wording from `Word / PDF 正式报告导出` to:

```markdown
| PDF formal report export and advanced Word templates | future | DOCX v1 is implemented as deterministic draft export; PDF, branding, cover pages, and advanced templates remain future. |
```

## Task 8: Focused Verification

**Files:**
- No source changes unless fixing focused failures.

- [ ] **Step 1: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_report_docx.py tests/test_reports.py tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: all selected tests pass.

- [ ] **Step 2: Run frontend UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: all UI-state tests pass.

## Task 9: Portable Build and Smoke

**Files:**
- Generated package: `D:\Projects\TraceUSB\dist\TraceUSB-portable\`

- [ ] **Step 1: Rebuild portable package in development mode**

Run:

```powershell
scripts\build_portable.ps1 -SkipFrontendBuild -SkipPyInstaller
```

Expected: package prepared at `dist\TraceUSB-portable`.

- [ ] **Step 2: Verify manifest**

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
python scripts\smoke_portable.py --home dist\TraceUSB-portable --scenario-id multi-hop-trace-001 --case-id CASE-20260628-docx-export-smoke
```

Expected new keys:

```text
final_draft_docx_status=200
final_draft_docx_exists=True
final_draft_docx_rel_path_under_reports=True
final_draft_docx_sha256_len=64
final_draft_docx_has_evidence_reference=True
final_draft_docx_has_required_ooxml=True
final_draft_docx_audit_present=True
```

Existing key groups such as `event_parse_status=200`, `timeline_status=200`, `final_draft_status=200`, `audit_export_status=200`, and `command_status=200` must remain green.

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

- [ ] **Step 2: Run frontend build**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected: build passes. Existing Vite chunk-size warning is acceptable.

- [ ] **Step 3: Portable hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name,Length
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-docx-export-smoke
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
Get-ChildItem backend\app\services\docx_writer.py,backend\app\services\reports.py,backend\app\api\reports.py,backend\tests\test_report_docx.py,backend\tests\test_reports.py,frontend\src\api\client.ts,frontend\src\pages\AiProgress.tsx,frontend\src\pages\__tests__\ui-state.test.mjs,scripts\smoke_portable.py,docs\design\11_REPORT_GENERATOR.md,docs\design\20_P0_FASTAPI_ENDPOINTS.md,docs\design\21_PORTABLE_PACKAGING.md,docs\design\22_P0_STATUS_MATRIX.md | Select-Object FullName,Length,LastWriteTime
```

- [ ] **Step 2: Report exact verification status**

Final response must distinguish:

- DOCX export service implemented.
- DOCX generated by stdlib-only OOXML writer with no new third-party dependency.
- API endpoint path and audit action.
- Frontend DOCX export trigger status.
- Portable smoke status and new DOCX keys.
- PDF, advanced Word templates, branding, and native `.evtx` remain future.

## Self-Review Notes

- Spec coverage: Tasks cover shared report model, Markdown compatibility, DOCX writer, API, UI trigger, portable smoke, docs, status matrix, and verification.
- Dependency policy: No new runtime dependency is introduced; plan explicitly avoids `python-docx`, `lxml`, LibreOffice, Pandoc, and Office automation.
- TDD: New backend tests are written before service/API implementation. Existing report tests verify Markdown behavior remains stable.
- Risk control: DOCX tests inspect ZIP entries and parse `word/document.xml`; portable smoke checks OOXML presence and Evidence ID reference.
- Scope: PDF export, advanced Word templates, branding, Graph images, native `.evtx`, and vendor field mapping remain out of scope.

