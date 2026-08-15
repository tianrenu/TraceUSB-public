# Scenario Validation Workbench v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make trace-002 topology/golden verification visible and executable through backend API, CLI, UI, portable smoke, and status evidence.

**Architecture:** Add focused scenario metadata and verification services under `backend/app/services/`. API endpoints in existing `backend/app/api/imports.py` expose read-only scenario detail and explicit golden verify. CLI `scripts/verify_scenario.py` becomes a thin wrapper over the same service. Frontend Scenario Import page reads scenario detail and runs verify without touching the current Active Case.

**Tech Stack:** Python/FastAPI/SQLModel, React/Vite/TypeScript/Ant Design, existing TestClient and node UI-state tests.

---

## File Structure

Create:

* `backend/app/services/scenario_metadata.py` - read-only scenario detail, file inventory, golden summary.
* `backend/app/services/scenario_verify.py` - shared golden verifier used by API and CLI.

Modify:

* `backend/app/api/imports.py` - add detail and verify endpoints.
* `scripts/verify_scenario.py` - call `scenario_verify.verify_scenario`.
* `backend/tests/test_api_scenario_import.py` - API tests.
* `backend/tests/test_scenario_verifier.py` - service/CLI tests.
* `frontend/src/api/client.ts` - scenario detail/verify types and functions.
* `frontend/src/pages/ScenarioImport.tsx` - detail panel and verify result UI.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - source-based UI-state tests.
* `scripts/smoke_portable.py` - scenario detail/verify smoke keys.
* `docs/design/10_UI_WORKFLOW.md` - UI workflow update.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - scenario validation workbench acceptance.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - endpoint list update.
* `docs/design/22_P0_STATUS_MATRIX.md` - P1 status evidence after verification.

---

### Task 1: Backend Scenario Detail

**Files:**

* Create: `backend/app/services/scenario_metadata.py`
* Modify: `backend/app/api/imports.py`
* Test: `backend/tests/test_api_scenario_import.py`

- [ ] **Step 1: Write failing API tests**

Add tests that call:

```python
response = TestClient(app).get("/api/imports/scenarios/multi-hop-trace-002")
payload = response.json()
assert response.status_code == 200
assert payload["id"] == "multi-hop-trace-002"
assert payload["has_topology"] is True
assert payload["has_golden_assertions"] is True
assert payload["golden_summary"]["expected_result"] == "ambiguous_blocker"
assert payload["side_effects"] == {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}
```

Also add a missing scenario 404 test.

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_scenario_import.py -q
Pop-Location
```

Expected: fails because endpoint/service does not exist.

- [ ] **Step 3: Implement scenario metadata service**

Implement `scenario_metadata.py` with:

* `scenario_detail(scenario_dir: Path, repo_root: Path) -> dict`
* `file_inventory(scenario_dir: Path, repo_root: Path) -> list[dict]`
* `golden_summary(golden_path: Path) -> dict | None`
* `sha256_file(path: Path) -> str`

The service must only read files and must not write DB/audit/files.

- [ ] **Step 4: Add API endpoint**

In `backend/app/api/imports.py`, import `scenario_detail` and add:

```python
@router.get("/scenarios/{scenario_id}")
def get_scenario_detail(scenario_id: str):
    scenario_dir = _resolve_scenario_dir(scenario_id)
    if scenario_dir is None:
        raise HTTPException(status_code=404, detail=f"Scenario not found: {scenario_id}")
    return build_scenario_detail(scenario_dir=scenario_dir, repo_root=Path(__file__).resolve().parents[3])
```

- [ ] **Step 5: Run tests and verify GREEN**

Run the same focused test command. Expected: all selected tests pass.

---

### Task 2: Shared Scenario Verify Service and CLI

**Files:**

* Create: `backend/app/services/scenario_verify.py`
* Modify: `backend/app/api/imports.py`
* Modify: `scripts/verify_scenario.py`
* Test: `backend/tests/test_scenario_verifier.py`
* Test: `backend/tests/test_api_scenario_import.py`

- [ ] **Step 1: Write failing service/API tests**

Add tests for:

```python
from app.services.scenario_verify import ScenarioVerifyOptions, verify_scenario

result = verify_scenario(
    runtime=RuntimePaths(tmp_path),
    scenario_dir=PROJECT_ROOT / "samples" / "scenarios" / "multi-hop-trace-002",
    options=ScenarioVerifyOptions(
        scenario_id="multi-hop-trace-002",
        case_id="CASE-20260630-VERIFY-trace002-test",
        keep_case=False,
    ),
)
assert result["status"] == "passed"
assert result["nat_preview_match_count"] == 2
assert result["nat_commit_committed"] is False
assert result["nat_commit_blocker_committed"] is True
assert result["no_confirmed_downstream_host_edge"] is True
assert result["cleanup_completed"] is True
assert not (tmp_path / "cases" / "CASE-20260630-VERIFY-trace002-test").exists()
```

Add a `keep_case=True` test that asserts the case directory remains and `scenario.verified` exists in audit.

Add API test:

```python
response = client.post(
    "/api/imports/scenarios/multi-hop-trace-002/verify",
    json={"case_id": "CASE-20260630-VERIFY-trace002-api", "keep_case": False},
)
assert response.status_code == 200
payload = response.json()
assert payload["status"] == "passed"
assert payload["side_effects"]["writes_active_case"] is False
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_verifier.py tests/test_api_scenario_import.py -q
Pop-Location
```

Expected: fails because service/API do not exist.

- [ ] **Step 3: Implement verify service**

Implement dataclass:

```python
@dataclass(frozen=True)
class ScenarioVerifyOptions:
    scenario_id: str
    case_id: str | None = None
    keep_case: bool = False
```

Implement `verify_scenario(...)` to:

* read golden assertions;
* resolve/generate verification case ID;
* call `load_builtin_scenario`;
* call `run_nat_trace` with `commit=False`;
* call `run_nat_trace` with `commit=True`;
* read tasks/graph using existing service/db helpers or case read services;
* append `scenario.verified` audit;
* build assertion list and evidence lines;
* remove verification case with `shutil.rmtree` when `keep_case=False`.

Do not shell out and do not call MiniMax.

- [ ] **Step 4: Add verify API endpoint**

Add request model:

```python
class VerifyScenarioRequest(BaseModel):
    case_id: str | None = None
    keep_case: bool = False
```

Endpoint:

```python
@router.post("/scenarios/{scenario_id}/verify")
def verify_scenario_endpoint(scenario_id: str, request: VerifyScenarioRequest):
    scenario_dir = _resolve_scenario_dir(scenario_id)
    if scenario_dir is None:
        raise HTTPException(status_code=404, detail=f"Scenario not found: {scenario_id}")
    try:
        return verify_scenario(
            runtime=resolve_runtime_paths(),
            scenario_dir=scenario_dir,
            options=ScenarioVerifyOptions(
                scenario_id=scenario_id,
                case_id=request.case_id,
                keep_case=request.keep_case,
            ),
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 5: Update CLI wrapper**

Keep existing CLI args. Call shared service with `keep_case=True`. Print every `evidence_lines` entry and exit 0 only when `status == "passed"`.

- [ ] **Step 6: Run tests and verify GREEN**

Run focused backend tests again. Expected: pass.

---

### Task 3: Frontend Scenario Workbench UI

**Files:**

* Modify: `frontend/src/api/client.ts`
* Modify: `frontend/src/pages/ScenarioImport.tsx`
* Test: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Write failing UI-state tests**

Add tests asserting:

```javascript
assert.match(source, /export interface ScenarioDetailResponse/);
assert.match(source, /export interface ScenarioVerifyResponse/);
assert.match(source, /export async function getScenarioDetail/);
assert.match(source, /export async function verifyScenario/);
```

For `ScenarioImport.tsx`, assert it contains:

```javascript
assert.match(source, /getScenarioDetail/);
assert.match(source, /verifyScenario/);
assert.match(source, /Golden Verification/);
assert.match(source, /ambiguous_downstream_hosts = PASS/);
assert.match(source, /不会写入当前 Active Case/);
assert.match(source, /Verification Case/);
assert.match(source, /evidence_lines/);
```

- [ ] **Step 2: Run UI-state tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fails because client/UI additions do not exist.

- [ ] **Step 3: Add client types/functions**

Add scenario detail/verify interfaces and functions using:

```typescript
export async function getScenarioDetail(scenarioId: string): Promise<ScenarioDetailResponse> {
  const response = await fetch(`/api/imports/scenarios/${encodeURIComponent(scenarioId)}`);
  return readJsonOrThrow<ScenarioDetailResponse>(response, "scenario detail");
}

export async function verifyScenario(
  scenarioId: string,
  request: ScenarioVerifyRequest
): Promise<ScenarioVerifyResponse> {
  const response = await fetch(`/api/imports/scenarios/${encodeURIComponent(scenarioId)}/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<ScenarioVerifyResponse>(response, "scenario verify");
}
```

- [ ] **Step 4: Update ScenarioImport UI**

Add state for `scenarioDetail`, `detailLoading`, `detailError`, `verifyResult`, `verifyLoading`, `verifyError`.

On selected scenario change, call `getScenarioDetail`. Add a panel showing topology/golden status and a `运行 Golden Verify` button. Verify request should use:

```typescript
await verifyScenario(selectedScenarioId, { keep_case: false });
```

Do not pass current `caseId` to verify.

- [ ] **Step 5: Run tests and verify GREEN**

Run UI-state tests. Expected: pass.

- [ ] **Step 6: Run frontend build**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected: exit 0; existing Vite chunk warning is acceptable.

---

### Task 4: Portable Smoke and Docs

**Files:**

* Modify: `scripts/smoke_portable.py`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Write failing smoke helper expectations**

Extend smoke to call:

* `GET /api/imports/scenarios/multi-hop-trace-002`
* `POST /api/imports/scenarios/multi-hop-trace-002/verify`

Print keys:

```text
scenario_detail_status=200
scenario_detail_has_topology=True
scenario_detail_has_golden=True
scenario_detail_expected_ambiguous_blocker=True
scenario_verify_status=200
scenario_verify_result=passed
scenario_verify_match_count=2
scenario_verify_blocker_committed=True
scenario_verify_no_confirmed_edge=True
scenario_verify_cleanup_completed=True
scenario_verify_no_active_case_pollution=True
```

- [ ] **Step 2: Update docs**

Add Scenario Validation Workbench v1 to UI workflow, acceptance criteria, endpoint inventory, and P1 status matrix. Do not mark verified until tests/smoke have fresh output.

- [ ] **Step 3: Run focused backend and frontend verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_verifier.py tests/test_api_scenario_import.py tests/test_smoke_portable_helpers.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

- [ ] **Step 4: Run full backend tests if time permits**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

- [ ] **Step 5: Run portable build/smoke if time permits before 04:00**

Run:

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
  --case-id CASE-20260630-SCENARIO-WB-SMOKE
```

Expected smoke keys include the new scenario detail / verify keys.

---

## Self-Review

Spec coverage:

* Backend detail endpoint covered by Task 1.
* Shared verifier/API/CLI covered by Task 2.
* UI workbench covered by Task 3.
* Smoke/docs/status covered by Task 4.

No planned task adds command restrictions, default redaction, approval gates, or MiniMax key exposure.

Repo note: this workspace is not a git repository, so commit steps are intentionally omitted.
