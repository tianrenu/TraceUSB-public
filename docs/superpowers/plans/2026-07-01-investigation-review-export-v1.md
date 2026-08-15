# Investigation Review Export v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build deterministic Investigation Review Export v1 as JSON + Markdown case review artifacts.

**Architecture:** Add a focused backend service that aggregates existing case read services, timeline, graph, tasks, commands, audit, and artifact refs into a bounded review model, saves JSON/Markdown under `reports/reviews/`, and writes `report.review.saved` audit. Add a reports API endpoint, a small Notebook UI panel, smoke keys, and design/status documentation.

**Tech Stack:** Python + FastAPI backend, React + TypeScript + Ant Design frontend, existing SQLite/case workspace services, stdlib JSON/Markdown file writing.

---

## File Structure

- Create: `backend/app/services/investigation_review.py`
  - Builds review model, renders Markdown, saves JSON/Markdown artifacts, hashes outputs, writes audit, enforces credential hygiene.
- Modify: `backend/app/api/reports.py`
  - Adds `POST /api/cases/{case_id}/reports/review`.
- Test: `backend/tests/test_investigation_review.py`
  - Focused service and API tests.
- Modify: `frontend/src/api/client.ts`
  - Adds response types and `saveInvestigationReview()`.
- Modify: `frontend/src/pages/InvestigationNotebook.tsx`
  - Adds Investigation Review panel.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Adds static UI/API contract tests.
- Modify: `scripts/smoke_portable.py`
  - Adds portable smoke assertions and printed evidence keys.
- Modify: `backend/tests/test_smoke_portable_helpers.py`
  - Asserts smoke script exposes Investigation Review keys.
- Modify: design docs:
  - `docs/design/10_UI_WORKFLOW.md`
  - `docs/design/11_REPORT_GENERATOR.md`
  - `docs/design/14_ACCEPTANCE_CRITERIA.md`
  - `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - `docs/design/22_P0_STATUS_MATRIX.md`

---

### Task 1: Backend Failing Tests

**Files:**
- Create: `backend/tests/test_investigation_review.py`

- [ ] **Step 1: Write focused service tests**

Add tests that seed `multi-hop-trace-001`, create a persistence graph edge, save a final draft, create a credential-looking derived artifact, and call the not-yet-existing service.

```python
def test_save_investigation_review_writes_json_markdown_audit_and_preserves_state(tmp_path, monkeypatch):
    monkeypatch.setenv("MiniMax_API_KEY", "review-secret-value")
    runtime, scenario = _seed_review_case(tmp_path)
    case_id = scenario["case"]["case_id"]
    graph_before = deepcopy(read_graph(runtime, case_id))
    tasks_before = deepcopy(list_tasks(runtime, case_id))
    commands_before = deepcopy(list_commands(runtime, case_id))

    result = save_investigation_review_artifact(runtime, case_id)

    assert result["schema_version"] == "traceusb.investigation_review.v1"
    assert result["review_id"].startswith("REVIEW-")
    assert result["json_rel_path"].startswith(f"cases/{case_id}/reports/reviews/")
    assert result["md_rel_path"].startswith(f"cases/{case_id}/reports/reviews/")
    assert Path(result["json_abs_path"]).is_file()
    assert Path(result["md_abs_path"]).is_file()
    assert len(result["json_sha256"]) == 64
    assert len(result["md_sha256"]) == 64
    assert result["audit"]["action_type"] == "report.review.saved"
    assert result["side_effects"]["renders_images"] is False

    review = json.loads(Path(result["json_abs_path"]).read_text(encoding="utf-8"))
    assert review["schema_version"] == "traceusb.investigation_review.v1"
    assert review["trace_paths"]
    assert review["timeline_highlights"]
    assert all(item["evidence_ids"] for item in review["confirmed_facts"])
    assert all(item["confirmed_fact"] is False for item in review["hypotheses"])
    assert any(item["advisory"] is True for item in review["hypotheses"])
    assert "image" not in json.dumps(review).lower()
    assert "review-secret-value" not in Path(result["json_abs_path"]).read_text(encoding="utf-8")
    assert "MiniMax_API_KEY" not in Path(result["md_abs_path"]).read_text(encoding="utf-8")

    assert read_graph(runtime, case_id) == graph_before
    assert list_tasks(runtime, case_id) == tasks_before
    assert list_commands(runtime, case_id) == commands_before
```

- [ ] **Step 2: Write API tests**

```python
def test_investigation_review_api_returns_paths_and_no_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "review-api-secret-value")
    _, scenario = _seed_review_case(tmp_path, "CASE-20260701-REVIEW-API")
    client = TestClient(app)

    response = client.post(f"/api/cases/{scenario['case']['case_id']}/reports/review")

    assert response.status_code == 200
    payload = response.json()
    assert payload["json_rel_path"].startswith(
        f"cases/{scenario['case']['case_id']}/reports/reviews/"
    )
    assert payload["md_rel_path"].startswith(
        f"cases/{scenario['case']['case_id']}/reports/reviews/"
    )
    assert payload["audit"]["action_type"] == "report.review.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert "review-api-secret-value" not in response.text
```

- [ ] **Step 3: Verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_investigation_review.py -q
Pop-Location
```

Expected: fail because `app.services.investigation_review` does not exist.

---

### Task 2: Backend Service

**Files:**
- Create: `backend/app/services/investigation_review.py`

- [ ] **Step 1: Implement constants and side effects**

```python
SCHEMA_VERSION = "traceusb.investigation_review.v1"

SIDE_EFFECTS = {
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

- [ ] **Step 2: Implement `save_investigation_review_artifact()`**

The function validates case dir and db, builds a review model, writes JSON and Markdown under `reports/reviews/`, hashes both, appends audit, and returns paths plus review summary.

- [ ] **Step 3: Implement model builders**

Use existing functions:

- `build_case_status()`
- `read_graph()`
- `list_evidence()`
- `list_commands()`
- `list_tasks()`
- `list_audit_events()`
- `build_case_timeline()`

Build:

- `trace_paths` from graph edges.
- `timeline_highlights` from bounded first/last timeline events.
- `confirmed_facts` only from entries with Evidence IDs.
- `hypotheses` from unsupported edges, hypothesis/question nodes, open tasks, and advisory audit details.
- `artifact_refs` by scanning allowlisted case-local artifact patterns, metadata only.

- [ ] **Step 4: Implement hygiene helpers**

Skip credential-looking artifact content and scrub environment secret value from response/model. Do not read `config/` or `.env`.

- [ ] **Step 5: Run focused backend test**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_investigation_review.py -q
Pop-Location
```

Expected: pass.

---

### Task 3: API Endpoint

**Files:**
- Modify: `backend/app/api/reports.py`

- [ ] **Step 1: Import service**

```python
from app.services.investigation_review import save_investigation_review_artifact
```

- [ ] **Step 2: Add route**

```python
@router.post("/review")
def save_case_investigation_review(case_id: str):
    try:
        return save_investigation_review_artifact(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 3: Run API focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_investigation_review.py tests/test_reports.py -q
Pop-Location
```

Expected: pass.

---

### Task 4: Frontend API and Notebook UI

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/InvestigationNotebook.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add frontend static failing tests**

Add two ui-state tests:

```javascript
test("API client exposes Investigation Review export contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface InvestigationReviewResponse/);
  assert.match(source, /traceusb\.investigation_review\.v1/);
  assert.match(source, /export async function saveInvestigationReview/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/reports\/review/);
});

test("InvestigationNotebook renders Investigation Review panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");

  assert.match(source, /saveInvestigationReview/);
  assert.match(source, /Investigation Review/);
  assert.match(source, /生成调查复盘/);
  assert.match(source, /JSON \+ Markdown/);
  assert.match(source, /no image rendering/);
  assert.match(source, /not confirmed/);
  assert.match(source, /investigationReviewResult/);
});
```

- [ ] **Step 2: Verify frontend RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fail on missing API/UI contract.

- [ ] **Step 3: Implement client types and function**

Add `InvestigationReviewResponse`, summary/item interfaces, and:

```typescript
export async function saveInvestigationReview(
  caseId: string
): Promise<InvestigationReviewResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/review`,
    { method: "POST" }
  );
  return readJsonOrThrow<InvestigationReviewResponse>(
    response,
    "investigation review"
  );
}
```

- [ ] **Step 4: Implement Notebook panel**

Add state:

```typescript
const [investigationReviewSaving, setInvestigationReviewSaving] = useState(false);
const [investigationReviewResult, setInvestigationReviewResult] =
  useState<InvestigationReviewResponse | null>(null);
```

Add `exportInvestigationReview()` and render a panel after Evidence Pack or Case Evidence Bundle.

- [ ] **Step 5: Run frontend tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: ui-state pass and build exit 0, allowing existing Vite chunk-size warning.

---

### Task 5: Portable Smoke

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `backend/tests/test_smoke_portable_helpers.py`

- [ ] **Step 1: Add smoke helper static test**

Add expected keys:

```python
expected = [
    "investigation_review_status",
    "investigation_review_json_exists",
    "investigation_review_md_exists",
    "investigation_review_has_graph_path",
    "investigation_review_has_timeline",
    "investigation_review_confirmed_hypothesis_separated",
    "investigation_review_items_have_evidence_id",
    "investigation_review_no_image_render",
    "investigation_review_no_credential_leak",
    "investigation_review_advisory_not_confirmed",
]
```

- [ ] **Step 2: Verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_investigation_review_keys -q
Pop-Location
```

Expected: fail until smoke keys are added.

- [ ] **Step 3: Add portable smoke call**

In `scripts/smoke_portable.py`, call `POST /api/cases/{case_id}/reports/review` after enough scenario/graph/timeline artifacts exist. Print all required keys.

- [ ] **Step 4: Run helper test**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: pass.

---

### Task 6: Design Docs and Status Matrix

**Files:**
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/11_REPORT_GENERATOR.md`
- Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update design docs**

Add P1 Investigation Review Export v1 sections and endpoint contract.

- [ ] **Step 2: Update status matrix**

Add a P1 row marked as implemented only after tests and portable smoke pass. Before final smoke, write the row as pending/current slice if needed; after checkpoint, update evidence counts and keys.

---

### Task 7: Full Verification and Checkpoint

**Files:**
- Modify: `scripts/smoke_portable.py`
- Add: `logs/release_checkpoints/<timestamp>-p1-investigation-review/`

- [ ] **Step 1: Run backend focused and full tests**

```powershell
Push-Location backend
python -m pytest tests/test_investigation_review.py tests/test_reports.py tests/test_smoke_portable_helpers.py -q
python -m pytest -q
Pop-Location
```

- [ ] **Step 2: Run frontend verification**

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

- [ ] **Step 3: Run portable build and smoke**

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime

python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-20260701-REVIEW-SMOKE
```

- [ ] **Step 4: Run hygiene checks**

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260701-REVIEW-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

- portable `config` only contains `local.env.example`
- smoke case removed
- no `8765` listener

- [ ] **Step 5: Create release checkpoint**

Use the existing checkpoint pattern from prior P1 slices under `logs/release_checkpoints/`.

---

## Plan Self-Review

- Spec coverage: endpoint, backend artifact, frontend panel, smoke keys, docs, checkpoint are all covered.
- Placeholder scan: no TBD/TODO placeholders.
- Scope guard: image rendering, browser capture, LLM calls, new facts, and UI workbench expansion are explicitly excluded.
- Type consistency: service and API names use `investigation_review`; action type is `report.review.saved`; schema is `traceusb.investigation_review.v1`.
- Repo note: this workspace is not a Git repository, so checkpoint artifacts replace commits.
