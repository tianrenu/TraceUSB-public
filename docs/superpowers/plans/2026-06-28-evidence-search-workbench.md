# Evidence Search Workbench Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a read-only case-level Evidence Search Workbench that searches Evidence metadata, IOC summary notes, and bounded raw Evidence content without creating confirmed facts.

**Architecture:** Implement a pure backend search service that reuses existing case read/path recovery behavior and returns explicit scan bounds, skipped reasons, matched fields, and snippets. Expose it through `GET /api/cases/{case_id}/evidence/search`, then add a dedicated React section that displays matches and opens existing Evidence Traceability for selected Evidence. Extend portable smoke and docs only after tests pass.

**Tech Stack:** Python stdlib + FastAPI + SQLModel-backed existing case DB reads, React + Vite + TypeScript + Ant Design, existing portable smoke script.

---

## Current Constraints

- Workspace is not a Git repository; commit steps are replaced by checkpoint commands.
- Follow Initial Full-Access Prototype: do not add command restrictions, approval gates, or default redaction.
- Evidence Search is read-only navigation. It must not write Graph, Task, Audit, Command, or Evidence rows.
- Do not call MiniMax.
- Do not add FTS5, persistent index tables, or schema migrations in this slice.
- Do not scan separate `CommandRecord.stdout_rel_path` / `stderr_rel_path` files in v1.
- Search results must not use confirmed-fact language.

## Files

- Create: `D:\Projects\TraceUSB\backend\app\services\evidence_search.py`
- Modify: `D:\Projects\TraceUSB\backend\app\api\case_read.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_evidence_search.py`
- Modify: `D:\Projects\TraceUSB\frontend\src\api\client.ts`
- Create: `D:\Projects\TraceUSB\frontend\src\pages\EvidenceSearch.tsx`
- Modify: `D:\Projects\TraceUSB\frontend\src\App.tsx`
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\__tests__\ui-state.test.mjs`
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`
- Modify: `D:\Projects\TraceUSB\docs\design\10_UI_WORKFLOW.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`
- Optional Modify: `D:\Projects\TraceUSB\docs\design\14_ACCEPTANCE_CRITERIA.md`

## Task 1: Backend Service Contract Tests

**Files:**
- Create: `D:\Projects\TraceUSB\backend\tests\test_evidence_search.py`
- Later Create: `D:\Projects\TraceUSB\backend\app\services\evidence_search.py`

- [ ] **Step 1: Write failing backend tests**

Create `backend/tests/test_evidence_search.py`:

```python
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from app.db.models import (
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    TaskRecord,
)
from app.db.session import create_session
from app.main import app
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence
from app.services.evidence_search import search_evidence
from app.services.log_import import import_evidence_path
from app.services.scenarios import load_builtin_scenario
from app.api.settings import resolve_runtime_paths


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-001"


def _row_counts(runtime, case_id: str) -> dict[str, int]:
    db_path = runtime.case_dir(case_id) / "case.db"
    with create_session(db_path) as session:
        return {
            "evidence": len(session.exec(select(EvidenceRecord)).all()),
            "commands": len(session.exec(select(CommandRecord)).all()),
            "tasks": len(session.exec(select(TaskRecord)).all()),
            "nodes": len(session.exec(select(GraphNodeRecord)).all()),
            "edges": len(session.exec(select(GraphEdgeRecord)).all()),
            "audit": len(session.exec(select(AuditEventRecord)).all()),
        }


def _load_scenario(runtime, case_id: str = "CASE-20260628-search"):
    return load_builtin_scenario(
        runtime=runtime,
        scenario_id="multi-hop-trace-001",
        scenario_dir=SCENARIO_DIR,
        case_id=case_id,
        case_name="Evidence Search Scenario",
        customer_name="Synthetic Lab",
    )


def test_search_evidence_finds_raw_ioc_with_snippet(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    _load_scenario(runtime)

    payload = search_evidence(runtime, "CASE-20260628-search", "203.0.113.23")

    assert payload["query"] == "203.0.113.23"
    assert payload["total_matched_evidence"] >= 1
    firewall = next(
        item for item in payload["results"] if item["source_type"] == "firewall_log"
    )
    assert "raw_content" in firewall["matched_fields"]
    assert firewall["snippets"]
    assert firewall["snippets"][0]["source"] == "raw_content"
    assert firewall["snippets"][0]["line"] >= 1
    assert "203.0.113.23" in firewall["snippets"][0]["text"]
    assert firewall["stored_rel_path"].startswith("cases/CASE-20260628-search/")
    assert Path(firewall["stored_abs_path"]).is_file()


def test_search_evidence_finds_ioc_summary_notes(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case = create_case_workspace(runtime, "CASE-20260628-searchnotes", "Search Notes")
    source = tmp_path / "ioc-note.log"
    source.write_text("beacon to https://c2.example.net/a.exe from 10.0.0.5", encoding="utf-8")
    imported = import_evidence_path(runtime, case.case_id, source, "generic_log")

    payload = search_evidence(runtime, case.case_id, "c2.example.net")

    assert payload["total_matched_evidence"] == 1
    result = payload["results"][0]
    assert result["evidence_id"] == imported.evidence_id
    assert "ioc_summary" in result["matched_fields"]
    assert "raw_content" in result["matched_fields"]


def test_search_evidence_filters_source_type_and_limits_results(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    _load_scenario(runtime, "CASE-20260628-searchfilter")

    payload = search_evidence(
        runtime,
        "CASE-20260628-searchfilter",
        "EV-20260628",
        source_type="firewall_log",
        limit=1,
    )

    assert payload["source_type"] == "firewall_log"
    assert len(payload["results"]) == 1
    assert payload["results"][0]["source_type"] == "firewall_log"
    assert payload["truncated"] is False

    broad = search_evidence(
        runtime,
        "CASE-20260628-searchfilter",
        "EV-20260628",
        limit=2,
    )
    assert len(broad["results"]) == 2
    assert broad["truncated"] is True


def test_search_evidence_reports_oversized_and_missing_files(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    case = create_case_workspace(runtime, "CASE-20260628-searchskip", "Search Skip")
    oversized = tmp_path / "oversized.log"
    oversized.write_text("oversized needle\n", encoding="utf-8")
    imported = import_file_as_evidence(runtime, case.case_id, oversized, "generic_log", sequence=1)

    db_path = runtime.case_dir(case.case_id) / "case.db"
    with create_session(db_path) as session:
        record = session.get(EvidenceRecord, imported.evidence_id)
        assert record is not None
        record.size = 2 * 1024 * 1024 + 1
        session.add(record)
        session.commit()

    payload = search_evidence(runtime, case.case_id, "oversized")
    assert payload["results"][0]["skipped_reason"] == "file_too_large"
    assert payload["scan_summary"]["evidence_skipped"] == 1
    assert payload["scan_summary"]["skipped_details"][0]["reason"] == "file_too_large"

    Path(imported.stored_abs_path).unlink()
    missing = search_evidence(runtime, case.case_id, "EV-20260628")
    assert any(
        item["reason"] == "file_missing"
        for item in missing["scan_summary"]["skipped_details"]
    )


def test_search_evidence_is_read_only_and_secret_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "evidence-search-secret-value")
    runtime = resolve_runtime_paths()
    _load_scenario(runtime, "CASE-20260628-searchreadonly")
    before = _row_counts(runtime, "CASE-20260628-searchreadonly")

    payload = search_evidence(runtime, "CASE-20260628-searchreadonly", "203.0.113.23")
    after = _row_counts(runtime, "CASE-20260628-searchreadonly")

    assert before == after
    assert "evidence-search-secret-value" not in json.dumps(payload, ensure_ascii=False)


def test_search_evidence_api_and_missing_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    _load_scenario(runtime, "CASE-20260628-searchapi")
    client = TestClient(app)

    response = client.get(
        "/api/cases/CASE-20260628-searchapi/evidence/search",
        params={"q": "203.0.113.23", "source_type": "firewall_log"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == "CASE-20260628-searchapi"
    assert payload["results"]
    assert payload["results"][0]["source_type"] == "firewall_log"

    missing = client.get(
        "/api/cases/CASE-20260628-missing/evidence/search",
        params={"q": "203.0.113.23"},
    )
    assert missing.status_code == 404
```

- [ ] **Step 2: Run backend tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_search.py -q
Pop-Location
```

Expected: failure because `app.services.evidence_search` does not exist.

## Task 2: Backend Evidence Search Service and API

**Files:**
- Create: `D:\Projects\TraceUSB\backend\app\services\evidence_search.py`
- Modify: `D:\Projects\TraceUSB\backend\app\api\case_read.py`

- [ ] **Step 1: Implement search service**

Create `backend/app/services/evidence_search.py` with these exported names:

```python
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.case_read import list_evidence


DEFAULT_LIMIT = 50
MAX_LIMIT = 100
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_SNIPPETS_PER_EVIDENCE = 5
MAX_LINE_CHARS = 1000

TEXT_SCAN_SOURCE_TYPES = {
    "bulletin",
    "firewall_log",
    "router_nat",
    "dhcp_inventory",
    "asset_inventory",
    "customer_supplement",
    "customer_note",
    "generic_log",
    "web_log",
    "auth_log",
    "windows_netstat",
    "windows_process",
    "windows_services",
    "windows_startup_commands",
    "windows_run_keys",
    "windows_scheduled_tasks",
    "quick_triage_manifest",
    "command_output",
}

MATCHED_FIELD_ORDER = ("metadata", "ioc_summary", "notes", "raw_content")


def search_evidence(
    runtime: RuntimePaths,
    case_id: str,
    query: str,
    source_type: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    normalized_query = query.strip()
    if not normalized_query:
        raise ValueError("q must not be empty.")
    normalized_source_type = source_type.strip().lower() if source_type else None
    normalized_limit = _normalize_limit(limit)
    needle = normalized_query.casefold()

    evidence = list_evidence(runtime, case_id)
    results: list[dict[str, Any]] = []
    skipped_details: list[dict[str, str]] = []
    evidence_considered = 0
    evidence_scanned = 0
    matched_seen = 0

    for item in evidence:
        if normalized_source_type and item.get("source_type") != normalized_source_type:
            continue
        evidence_considered += 1

        matched_fields: list[str] = []
        snippets: list[dict[str, Any]] = []
        scanned = False
        skipped_reason: str | None = None

        if _metadata_matches(item, needle):
            matched_fields.append("metadata")

        notes = item.get("notes") if isinstance(item.get("notes"), dict) else {}
        if _ioc_summary_matches(notes, needle):
            matched_fields.append("ioc_summary")
        elif _notes_match(notes, needle):
            matched_fields.append("notes")

        scan_result = _scan_raw_content(runtime, item, needle)
        if scan_result["scanned"]:
            scanned = True
            evidence_scanned += 1
            snippets = scan_result["snippets"]
            if snippets:
                matched_fields.append("raw_content")
        if scan_result["skipped_reason"]:
            skipped_reason = scan_result["skipped_reason"]
            skipped_details.append(
                {"evidence_id": item["evidence_id"], "reason": skipped_reason}
            )

        ordered_fields = [
            field for field in MATCHED_FIELD_ORDER if field in set(matched_fields)
        ]
        has_match = bool(ordered_fields)
        if has_match:
            matched_seen += 1
            if len(results) < normalized_limit:
                results.append(
                    {
                        "evidence_id": item["evidence_id"],
                        "case_id": item["case_id"],
                        "source_type": item["source_type"],
                        "original_filename": item["original_filename"],
                        "stored_abs_path": item["stored_abs_path"],
                        "stored_rel_path": item["stored_rel_path"],
                        "sha256": item["sha256"],
                        "size": item["size"],
                        "parser_status": item["parser_status"],
                        "related_task_id": item.get("related_task_id"),
                        "related_command_id": item.get("related_command_id"),
                        "matched_fields": ordered_fields,
                        "snippets": snippets,
                        "snippet_count": len(snippets),
                        "scanned": scanned,
                        "skipped_reason": skipped_reason,
                    }
                )

    return {
        "case_id": case_id,
        "query": normalized_query,
        "source_type": normalized_source_type,
        "limit": normalized_limit,
        "total_matched_evidence": matched_seen,
        "truncated": matched_seen > len(results),
        "results": results,
        "scan_summary": {
            "evidence_considered": evidence_considered,
            "evidence_scanned": evidence_scanned,
            "evidence_skipped": len(skipped_details),
            "skipped_details": skipped_details,
            "max_file_bytes": MAX_FILE_BYTES,
            "max_snippets_per_evidence": MAX_SNIPPETS_PER_EVIDENCE,
        },
    }
```

Add helper functions in the same file:

```python
def _normalize_limit(limit: int) -> int:
    if limit < 1:
        raise ValueError("limit must be >= 1.")
    return min(limit, MAX_LIMIT)


def _metadata_matches(item: dict[str, Any], needle: str) -> bool:
    values = [
        item.get("evidence_id"),
        item.get("source_type"),
        item.get("original_filename"),
        item.get("stored_rel_path"),
        item.get("sha256"),
        item.get("related_task_id"),
        item.get("related_command_id"),
    ]
    return any(needle in str(value).casefold() for value in values if value)


def _ioc_summary_matches(notes: dict[str, Any], needle: str) -> bool:
    summary = notes.get("ioc_summary")
    if not isinstance(summary, dict):
        return False
    return needle in json.dumps(summary, ensure_ascii=False, sort_keys=True).casefold()


def _notes_match(notes: dict[str, Any], needle: str) -> bool:
    if not notes:
        return False
    return needle in json.dumps(notes, ensure_ascii=False, sort_keys=True).casefold()


def _scan_raw_content(
    runtime: RuntimePaths, item: dict[str, Any], needle: str
) -> dict[str, Any]:
    if item.get("source_type") not in TEXT_SCAN_SOURCE_TYPES:
        return {"scanned": False, "snippets": [], "skipped_reason": "binary_or_unsupported"}

    rel_path = str(item.get("stored_rel_path") or "")
    try:
        path = runtime.abs_from_rel(rel_path)
    except ValueError:
        return {"scanned": False, "snippets": [], "skipped_reason": "path_outside_home"}

    if not path.is_file():
        return {"scanned": False, "snippets": [], "skipped_reason": "file_missing"}

    try:
        size = int(item.get("size") or path.stat().st_size)
    except OSError:
        return {"scanned": False, "snippets": [], "skipped_reason": "read_error"}
    if size > MAX_FILE_BYTES:
        return {"scanned": False, "snippets": [], "skipped_reason": "file_too_large"}

    try:
        data = path.read_bytes()
    except OSError:
        return {"scanned": False, "snippets": [], "skipped_reason": "read_error"}

    if b"\x00" in data[:4096]:
        return {"scanned": False, "snippets": [], "skipped_reason": "binary_or_unsupported"}

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")

    snippets: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if needle in line.casefold():
            snippets.append(
                {
                    "source": "raw_content",
                    "line": line_number,
                    "text": _trim_line(line),
                }
            )
            if len(snippets) >= MAX_SNIPPETS_PER_EVIDENCE:
                break
    return {"scanned": True, "snippets": snippets, "skipped_reason": None}


def _trim_line(line: str) -> str:
    if len(line) <= MAX_LINE_CHARS:
        return line
    return line[: MAX_LINE_CHARS - 1] + "…"
```

- [ ] **Step 2: Add API route**

Modify `backend/app/api/case_read.py` imports:

```python
from app.services.evidence_search import search_evidence
```

Add this route after `get_case_evidence`:

```python
@router.get("/cases/{case_id}/evidence/search")
def search_case_evidence(
    case_id: str,
    q: str,
    source_type: str | None = None,
    limit: int = 50,
):
    return _read_or_404(
        lambda: search_evidence(
            resolve_runtime_paths(),
            case_id,
            q,
            source_type=source_type,
            limit=limit,
        )
    )
```

- [ ] **Step 3: Run backend tests to verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_search.py -q
Pop-Location
```

Expected: `6 passed`.

## Task 3: Frontend API Client and Evidence Search UI Tests

**Files:**
- Modify: `D:\Projects\TraceUSB\frontend\src\api\client.ts`
- Create: `D:\Projects\TraceUSB\frontend\src\pages\EvidenceSearch.tsx`
- Modify: `D:\Projects\TraceUSB\frontend\src\App.tsx`
- Modify: `D:\Projects\TraceUSB\frontend\src\pages\__tests__\ui-state.test.mjs`

- [ ] **Step 1: Write failing UI-state tests**

Append to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes Evidence Search contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface EvidenceSearchResponse/);
  assert.match(source, /export interface EvidenceSearchResult/);
  assert.match(source, /export async function searchEvidence/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/evidence\/search/);
  assert.match(source, /q:\s*string/);
  assert.match(source, /matched_fields:\s*string\[\]/);
  assert.match(source, /scan_summary/);
});

test("EvidenceSearch page renders search controls and traceability drawer", () => {
  const source = readPageSource("EvidenceSearch.tsx");

  assert.match(source, /searchEvidence/);
  assert.match(source, /getEvidenceTraceability/);
  assert.match(source, /Evidence Search/);
  assert.match(source, /搜索命中用于定位原始 Evidence/);
  assert.match(source, /source_type/);
  assert.match(source, /matched_fields/);
  assert.match(source, /Raw Snippets/);
  assert.match(source, /Scan Summary/);
  assert.match(source, /Traceability Drawer/);
});

test("App mounts EvidenceSearch section", () => {
  const source = readSource("App.tsx");

  assert.match(source, /import EvidenceSearch from "\.\/pages\/EvidenceSearch"/);
  assert.match(source, /<EvidenceSearch \/>/);
});
```

- [ ] **Step 2: Run UI-state tests to verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: failure because `EvidenceSearch.tsx` and `searchEvidence` do not exist.

## Task 4: Frontend API Client and Evidence Search UI

**Files:**
- Modify: `D:\Projects\TraceUSB\frontend\src\api\client.ts`
- Create: `D:\Projects\TraceUSB\frontend\src\pages\EvidenceSearch.tsx`
- Modify: `D:\Projects\TraceUSB\frontend\src\App.tsx`

- [ ] **Step 1: Add API client types and function**

In `frontend/src/api/client.ts`, after `EvidenceTraceabilityResponse`, add:

```typescript
export interface EvidenceSearchSnippet {
  source: string;
  line: number;
  text: string;
}

export interface EvidenceSearchResult extends LoadedScenarioEvidence {
  case_id: string;
  size: number;
  parser_status: string;
  related_task_id?: string | null;
  related_command_id?: string | null;
  matched_fields: string[];
  snippets: EvidenceSearchSnippet[];
  snippet_count: number;
  scanned: boolean;
  skipped_reason?: string | null;
}

export interface EvidenceSearchSkippedDetail {
  evidence_id: string;
  reason: string;
}

export interface EvidenceSearchResponse {
  case_id: string;
  query: string;
  source_type?: string | null;
  limit: number;
  total_matched_evidence: number;
  truncated: boolean;
  results: EvidenceSearchResult[];
  scan_summary: {
    evidence_considered: number;
    evidence_scanned: number;
    evidence_skipped: number;
    skipped_details: EvidenceSearchSkippedDetail[];
    max_file_bytes: number;
    max_snippets_per_evidence: number;
  };
}
```

Add the API call near `getCaseEvidence`:

```typescript
export async function searchEvidence(
  caseId: string,
  request: { q: string; source_type?: string; limit?: number }
): Promise<EvidenceSearchResponse> {
  const params = new URLSearchParams();
  params.set("q", request.q);
  if (request.source_type) {
    params.set("source_type", request.source_type);
  }
  if (request.limit) {
    params.set("limit", String(request.limit));
  }
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/evidence/search?${params.toString()}`
  );
  return readJsonOrThrow<EvidenceSearchResponse>(response, "evidence search");
}
```

- [ ] **Step 2: Create EvidenceSearch page**

Create `frontend/src/pages/EvidenceSearch.tsx` with:

```typescript
import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Select,
  Skeleton,
  Space,
  Tag,
  Typography,
  message
} from "antd";
import { FileSearchOutlined, ReloadOutlined } from "@ant-design/icons";
import {
  getEvidenceTraceability,
  listImportSourceTypes,
  searchEvidence,
  type EvidenceSearchResponse,
  type EvidenceSearchResult,
  type EvidenceTraceabilityResponse
} from "../api/client";
import { useCaseContext } from "../state/CaseContext";

function EvidenceSearch() {
  const { caseId } = useCaseContext();
  const [form] = Form.useForm<{ q: string; source_type?: string; limit: number }>();
  const [sourceTypes, setSourceTypes] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [result, setResult] = useState<EvidenceSearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [traceabilityOpen, setTraceabilityOpen] = useState(false);
  const [traceabilityLoading, setTraceabilityLoading] = useState(false);
  const [traceability, setTraceability] = useState<EvidenceTraceabilityResponse | null>(null);
  const [traceabilityError, setTraceabilityError] = useState<string | null>(null);

  const refreshSourceTypes = async () => {
    setSourceLoading(true);
    try {
      const payload = await listImportSourceTypes();
      setSourceTypes(payload.source_types);
    } catch {
      setSourceTypes([]);
    } finally {
      setSourceLoading(false);
    }
  };

  useEffect(() => {
    form.setFieldsValue({ limit: 50 });
    void refreshSourceTypes();
  }, [form]);

  const runSearch = async () => {
    const values = await form.validateFields();
    setLoading(true);
    setError(null);
    try {
      const payload = await searchEvidence(caseId, {
        q: values.q.trim(),
        source_type: values.source_type || undefined,
        limit: values.limit
      });
      setResult(payload);
    } catch (currentError) {
      setError(currentError instanceof Error ? currentError.message : "evidence search failed");
    } finally {
      setLoading(false);
    }
  };

  const openTraceability = async (evidenceId: string) => {
    setTraceabilityOpen(true);
    setTraceabilityLoading(true);
    setTraceabilityError(null);
    setTraceability(null);
    try {
      const payload = await getEvidenceTraceability(caseId, evidenceId);
      setTraceability(payload);
    } catch (currentError) {
      setTraceabilityError(currentError instanceof Error ? currentError.message : "evidence traceability failed");
    } finally {
      setTraceabilityLoading(false);
    }
  };

  return (
    <section className="page-section" id="evidence-search">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>Evidence Search</Typography.Title>
          <Typography.Text type="secondary">
            搜索命中用于定位原始 Evidence，不构成 confirmed fact。
          </Typography.Text>
        </div>
        <Button icon={<ReloadOutlined />} loading={sourceLoading} onClick={refreshSourceTypes}>
          刷新 Source Type
        </Button>
      </div>

      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message="Read-only Navigation"
        description="Evidence Search 只读扫描 metadata、IOC summary 和 bounded raw content，不写 Graph、Task、Audit，也不调用 MiniMax。"
      />

      <div className="panel">
        <Form form={form} layout="inline" onFinish={() => void runSearch()} initialValues={{ limit: 50 }}>
          <Form.Item name="q" label="query" rules={[{ required: true, message: "请输入搜索关键词" }]}>
            <Input placeholder="203.0.113.23 / hostname / SHA256" className="case-id-input" />
          </Form.Item>
          <Form.Item name="source_type" label="source_type">
            <Select
              allowClear
              placeholder="All"
              className="case-id-input"
              options={sourceTypes.map((item) => ({ value: item, label: item }))}
            />
          </Form.Item>
          <Form.Item name="limit" label="limit">
            <InputNumber min={1} max={100} />
          </Form.Item>
          <Button type="primary" htmlType="submit" icon={<FileSearchOutlined />} loading={loading}>
            Search
          </Button>
        </Form>
      </div>

      {error && <Alert type="warning" showIcon className="workbench-alert" message="Evidence Search failed" description={error} />}

      {loading ? (
        <div className="panel"><Skeleton active paragraph={{ rows: 8 }} /></div>
      ) : result ? (
        <SearchResults result={result} onTraceability={(id) => void openTraceability(id)} />
      ) : (
        <div className="panel"><Empty description="输入关键词搜索当前 Active Case 的 Evidence。" /></div>
      )}

      <Drawer title="Traceability Drawer" width={720} open={traceabilityOpen} onClose={() => setTraceabilityOpen(false)}>
        {traceabilityLoading ? (
          <Skeleton active paragraph={{ rows: 10 }} />
        ) : traceabilityError ? (
          <Alert type="warning" showIcon message="Traceability failed" description={traceabilityError} />
        ) : traceability ? (
          <EvidenceTraceabilityContent traceability={traceability} />
        ) : (
          <Empty description="请选择 Evidence 查看 Traceability" />
        )}
      </Drawer>
    </section>
  );
}
```

Add helper components in the same file:

```typescript
function SearchResults({
  result,
  onTraceability
}: {
  result: EvidenceSearchResponse;
  onTraceability: (evidenceId: string) => void;
}) {
  const summary = result.scan_summary;
  return (
    <Space direction="vertical" size={16} className="full-width">
      <div className="panel">
        <div className="panel-heading">
          <Typography.Title level={5}>Scan Summary</Typography.Title>
          <Space wrap>
            <Tag color="blue">{result.total_matched_evidence} matched Evidence</Tag>
            <Tag>{summary.evidence_scanned} scanned</Tag>
            <Tag color={summary.evidence_skipped > 0 ? "orange" : "green"}>{summary.evidence_skipped} skipped</Tag>
            {result.truncated && <Tag color="red">truncated</Tag>}
          </Space>
        </div>
        {summary.evidence_skipped > 0 && (
          <Alert
            type="warning"
            showIcon
            message="Skipped Evidence"
            description={summary.skipped_details.map((item) => `${item.evidence_id}: ${item.reason}`).join("；")}
          />
        )}
      </div>

      <div className="panel">
        <List
          size="small"
          dataSource={result.results}
          locale={{ emptyText: "没有匹配 Evidence" }}
          renderItem={(item) => (
            <List.Item actions={[<Button key="trace" size="small" onClick={() => onTraceability(item.evidence_id)}>Traceability</Button>]}>
              <Space direction="vertical" size={6} className="full-width">
                <Space wrap>
                  <Tag color="blue">{item.evidence_id}</Tag>
                  <Tag>{item.source_type}</Tag>
                  {item.matched_fields.map((field) => <Tag color={field === "raw_content" ? "purple" : "geekblue"} key={field}>matched_fields:{field}</Tag>)}
                  {item.skipped_reason && <Tag color="orange">{item.skipped_reason}</Tag>}
                </Space>
                <Typography.Text className="path-text">{item.original_filename}</Typography.Text>
                <Typography.Text copyable className="path-text">{item.stored_rel_path}</Typography.Text>
                <Typography.Text copyable className="hash-text">SHA256 {item.sha256}</Typography.Text>
                <RawSnippets item={item} />
              </Space>
            </List.Item>
          )}
        />
      </div>
    </Space>
  );
}

function RawSnippets({ item }: { item: EvidenceSearchResult }) {
  if (item.snippets.length === 0) {
    return <Typography.Text type="secondary">Raw Snippets: none</Typography.Text>;
  }
  return (
    <div>
      <Typography.Text strong>Raw Snippets</Typography.Text>
      <List
        size="small"
        dataSource={item.snippets}
        renderItem={(snippet) => (
          <List.Item>
            <Space direction="vertical" size={2} className="full-width">
              <Tag>{snippet.source} line {snippet.line}</Tag>
              <pre className="markdown-preview log-preview">{snippet.text}</pre>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

function EvidenceTraceabilityContent({
  traceability
}: {
  traceability: EvidenceTraceabilityResponse;
}) {
  return (
    <Space direction="vertical" size={16} className="full-width">
      <Descriptions column={1} size="small" className="path-table">
        <Descriptions.Item label="Evidence ID">
          <Typography.Text copyable>{traceability.evidence.evidence_id}</Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Source Type">{traceability.evidence.source_type}</Descriptions.Item>
        <Descriptions.Item label="Stored Rel Path">
          <Typography.Text copyable className="path-text">{traceability.evidence.stored_rel_path}</Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="SHA256">
          <Typography.Text copyable className="hash-text">{traceability.evidence.sha256}</Typography.Text>
        </Descriptions.Item>
      </Descriptions>
      <Typography.Title level={5}>Confirmed Facts</Typography.Title>
      <List size="small" dataSource={traceability.confirmed_facts} locale={{ emptyText: "暂无 Confirmed Facts" }} renderItem={(item) => <List.Item>{item.title}</List.Item>} />
      <Typography.Title level={5}>Hypotheses</Typography.Title>
      <List size="small" dataSource={traceability.hypotheses} locale={{ emptyText: "暂无 Hypotheses" }} renderItem={(item) => <List.Item>{item.title}</List.Item>} />
      <Typography.Title level={5}>Deterministic Explanation</Typography.Title>
      <Typography.Paragraph>{traceability.deterministic_explanation}</Typography.Paragraph>
    </Space>
  );
}

export default EvidenceSearch;
```

- [ ] **Step 3: Mount page in App**

Modify `frontend/src/App.tsx`:

```typescript
import EvidenceSearch from "./pages/EvidenceSearch";
```

Place it after `LogImport`:

```tsx
<LogImport />
<EvidenceSearch />
<CaseGraph />
```

- [ ] **Step 4: Run UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: all UI-state tests pass.

## Task 5: Portable Smoke Evidence Search

**Files:**
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`

- [ ] **Step 1: Add search calls after scenario import**

After `active_case_readback_status`, add:

```python
        evidence_search_status, _, evidence_search_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/evidence/search?q=203.0.113.23&source_type=firewall_log",
        )
        evidence_search_repeat_status, _, evidence_search_repeat_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/evidence/search?q=203.0.113.23&source_type=firewall_log",
        )
        evidence_search_metadata_status, _, evidence_search_metadata_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/evidence/search?q=firewall_log",
        )
```

After JSON decoding begins, add:

```python
        evidence_search = json.loads(evidence_search_body.decode("utf-8"))
        evidence_search_repeat = json.loads(evidence_search_repeat_body.decode("utf-8"))
        evidence_search_metadata = json.loads(evidence_search_metadata_body.decode("utf-8"))
```

Add derived checks:

```python
        evidence_search_raw_matches = [
            item
            for item in evidence_search["results"]
            if item["source_type"] == "firewall_log"
            and "raw_content" in item["matched_fields"]
            and item["snippets"]
        ]
        evidence_search_key_counts_stable = (
            evidence_search["total_matched_evidence"]
            == evidence_search_repeat["total_matched_evidence"]
            and len(evidence_search["results"]) == len(evidence_search_repeat["results"])
        )
        evidence_search_metadata_has_match = any(
            "metadata" in item["matched_fields"]
            for item in evidence_search_metadata["results"]
        )
```

Add printed keys:

```python
            "evidence_search_status": evidence_search_status,
            "evidence_search_repeat_status": evidence_search_repeat_status,
            "evidence_search_metadata_status": evidence_search_metadata_status,
            "evidence_search_match_count": evidence_search["total_matched_evidence"],
            "evidence_search_has_raw_firewall_snippet": len(evidence_search_raw_matches) > 0,
            "evidence_search_metadata_has_match": evidence_search_metadata_has_match,
            "evidence_search_key_counts_stable": evidence_search_key_counts_stable,
            "evidence_search_skipped_field_present": "evidence_skipped" in evidence_search["scan_summary"],
            "evidence_search_truncated_field_present": "truncated" in evidence_search,
```

Add failure gates:

```python
            or evidence_search_status != 200
            or evidence_search_repeat_status != 200
            or evidence_search_metadata_status != 200
```

and:

```python
            or len(evidence_search_raw_matches) < 1
            or not evidence_search_metadata_has_match
            or not evidence_search_key_counts_stable
            or "evidence_skipped" not in evidence_search["scan_summary"]
            or "truncated" not in evidence_search
```

- [ ] **Step 2: Run focused backend + UI tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_search.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: backend search tests pass and UI-state tests pass.

## Task 6: Documentation Updates

**Files:**
- Modify: `D:\Projects\TraceUSB\docs\design\10_UI_WORKFLOW.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`
- Optional Modify: `D:\Projects\TraceUSB\docs\design\14_ACCEPTANCE_CRITERIA.md`

- [ ] **Step 1: Update UI workflow**

In `docs/design/10_UI_WORKFLOW.md`, add a new section after Log Import or before Graph:

```markdown
## 3.1 页面三：Evidence Search

功能：

* 按 query 搜索当前 Active Case 的 Evidence metadata、IOC summary 和 bounded raw content。
* 支持 source_type filter 和 limit。
* 展示 matched_fields、raw snippets、stored_rel_path、stored_abs_path、SHA256 和 skipped/truncated summary。
* 每条结果可以打开 Evidence Traceability Drawer。

约束：

* Evidence Search 是 read-only navigation，不写 Graph、Task、Evidence、Command 或 Audit。
* Search hit 不构成 confirmed fact。
* 不调用 MiniMax，不执行命令，不默认脱敏。
```

- [ ] **Step 2: Update FastAPI endpoint docs**

In `docs/design/20_P0_FASTAPI_ENDPOINTS.md`, under Case Read APIs add:

```markdown
`GET /api/cases/{case_id}/evidence/search`

搜索当前案件 Evidence metadata、IOC summary 和 bounded raw Evidence content。

Query：

* `q`：必填，case-insensitive substring。
* `source_type`：可选，精确过滤。
* `limit`：可选，默认 50，最大 100。

返回：

* `results`：Evidence ID、source_type、filename、SHA256、stored paths、matched_fields、snippets、skipped_reason。
* `scan_summary`：considered、scanned、skipped、skipped_details、max bounds。
* `truncated`：结果超过 limit 时为 true。

约束：

* 只读，不写 case.db。
* Search hit 不构成 confirmed fact。
* 不调用 MiniMax，不执行命令，不默认脱敏。
```

- [ ] **Step 3: Update P0 status matrix after verification**

Only after tests and smoke pass, update `docs/design/22_P0_STATUS_MATRIX.md`:

- Current snapshot backend count after full tests.
- Frontend UI-state count.
- Portable smoke keys:
  - `evidence_search_status=200`
  - `evidence_search_has_raw_firewall_snippet=True`
  - `evidence_search_metadata_has_match=True`
  - `evidence_search_key_counts_stable=True`
- Add matrix row:

```markdown
| 案件级 Evidence 搜索工作台 | `GET /api/cases/{case_id}/evidence/search`, `frontend/src/pages/EvidenceSearch.tsx` | `backend/tests/test_evidence_search.py`, `frontend/src/pages/__tests__/ui-state.test.mjs` | `evidence_search_status=200`, `evidence_search_has_raw_firewall_snippet=True`, `evidence_search_metadata_has_match=True` | verified |
```

- Remove the future row for “案件级 Evidence 搜索工作台”.

## Task 7: Full Verification and Portable Refresh

**Files:**
- Generated package files under `D:\Projects\TraceUSB\dist\TraceUSB-portable\`

- [ ] **Step 1: Run full backend tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: no failures. Warning count may include existing Starlette/httpx deprecation warning.

- [ ] **Step 2: Run frontend UI-state and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes and build passes. Existing Vite chunk-size warning is acceptable.

- [ ] **Step 3: Refresh portable package**

Run:

```powershell
scripts\build_portable.ps1 -SkipFrontendBuild -SkipPyInstaller
```

Expected:

```text
TraceUSB portable package prepared at: D:\Projects\TraceUSB\dist\TraceUSB-portable
```

- [ ] **Step 4: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --scenario-id multi-hop-trace-001 --case-id CASE-20260628-search-smoke
```

Expected output includes:

```text
evidence_search_status=200
evidence_search_has_raw_firewall_snippet=True
evidence_search_metadata_has_match=True
evidence_search_key_counts_stable=True
command_status=200
audit_export_status=200
```

- [ ] **Step 5: Portable hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name,Length
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-search-smoke
netstat -ano | Select-String ':8765'
```

Expected:

- `config` only contains `local.env.example`.
- Test-Path returns `False`.
- No `LISTENING` line for port `8765`.

## Task 8: Secret Boundary and Final Checkpoint

**Files:**
- Review all changed files from this plan.

- [ ] **Step 1: Secret scan**

Run:

```powershell
rg -n --hidden --glob '!frontend/node_modules/**' --glob '!frontend/dist/**' --glob '!dist/TraceUSB-portable/runtime/**' --glob '!dist/TraceUSB-portable/frontend/dist/**' --glob '!dist/TraceUSB-portable/backend/.venv/**' --glob '!backend/.venv/**' --glob '!logs/claude_reviews/**' --glob '!*.map' '(?i)(api[_-]?key|secret|token|private[_-]?key)\s*[:=]\s*[A-Za-z0-9_\-]{20,}|-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----' .
```

Expected: no real secrets. Existing fake test fixture `portable-secret-value` may appear.

- [ ] **Step 2: File checkpoint**

Run:

```powershell
Get-ChildItem backend\app\services\evidence_search.py,backend\tests\test_evidence_search.py,frontend\src\pages\EvidenceSearch.tsx,docs\design\20_P0_FASTAPI_ENDPOINTS.md,docs\design\22_P0_STATUS_MATRIX.md | Select-Object FullName,Length,LastWriteTime
```

Expected: files exist and reflect current implementation time.

- [ ] **Step 3: Stop condition**

Do not mark the long-running TraceUSB project goal complete. This slice advances the project but does not complete the full product objective.
