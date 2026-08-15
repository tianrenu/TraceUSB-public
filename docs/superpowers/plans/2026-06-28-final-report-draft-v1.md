# Final Report Draft v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build deterministic Final Report Draft v1 as a Markdown artifact endpoint with a small UI action and portable smoke coverage.

**Architecture:** Extend the existing reports service with a reusable artifact saver and a deterministic Markdown renderer that reads Case Status, Timeline, Graph, Evidence, Tasks, Commands, and Audit. Expose it through the existing reports router and add a button to the current AI Progress / report page. Keep the report layer read-only except for the artifact file and `report.final_draft.saved` audit event.

**Tech Stack:** Python, FastAPI, SQLModel-backed case read services, pytest, React, TypeScript, Ant Design, Node test runner, portable smoke script.

---

## File Structure

- Modify: `backend/app/services/reports.py`
  - Add shared artifact save helper.
  - Add `build_final_report_draft_markdown`.
  - Add `save_final_report_draft_artifact`.
- Modify: `backend/app/api/reports.py`
  - Add `POST /api/cases/{case_id}/reports/final-draft`.
- Modify: `backend/tests/test_reports.py`
  - Add service and API tests before implementation.
- Modify: `frontend/src/api/client.ts`
  - Add final draft response type and API function.
- Modify: `frontend/src/pages/AiProgress.tsx`
  - Add final draft action, state, and preview.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Add static UI/client contract tests.
- Modify: `scripts/smoke_portable.py`
  - Add final draft endpoint and artifact assertions.
- Modify: `docs/design/11_REPORT_GENERATOR.md`
  - Document Final Report Draft v1 endpoint.
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - Add endpoint contract.
- Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
  - Add final draft acceptance bullet.

---

### Task 1: Backend RED Tests

**Files:**
- Modify: `backend/tests/test_reports.py`

- [ ] **Step 1: Add failing service/API tests**

Add tests that call the not-yet-implemented `save_final_report_draft_artifact` and `/reports/final-draft`.

Required assertions:

```python
assert result["markdown"].startswith("# TraceUSB 最终报告草稿")
assert "## Incident Overview" in result["markdown"]
assert "## Confirmed Facts" in result["markdown"]
assert "## Evidence Appendix" in result["markdown"]
assert result["rel_path"].startswith(f"cases/{case_id}/reports/final-drafts/")
assert result["audit"]["action_type"] == "report.final_draft.saved"
```

Add a helper for section extraction:

```python
def _section(markdown: str, heading: str, next_heading: str) -> str:
    start = markdown.index(heading)
    end = markdown.index(next_heading, start)
    return markdown[start:end]
```

Assert confirmed facts are evidence-gated:

```python
confirmed = _section(markdown, "## Confirmed Facts", "## Investigation Timeline Summary")
fact_lines = [line for line in confirmed.splitlines() if line.startswith("- ")]
assert fact_lines
assert all("EV-" in line for line in fact_lines)
assert "FinanceUpdater" not in confirmed
```

Assert heuristic text is not confirmed:

```python
hypotheses = _section(markdown, "## Unconfirmed Risks / Hypotheses", "## Evidence Appendix")
assert "未经证实" in hypotheses or "假设 / 待验证" in hypotheses
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py -q
Pop-Location
```

Expected: FAIL because `save_final_report_draft_artifact` or endpoint is missing.

---

### Task 2: Backend GREEN Implementation

**Files:**
- Modify: `backend/app/services/reports.py`
- Modify: `backend/app/api/reports.py`
- Test: `backend/tests/test_reports.py`

- [ ] **Step 1: Implement shared artifact helper**

In `reports.py`, extract:

```python
def _save_markdown_report_artifact(
    runtime: RuntimePaths,
    case_id: str,
    markdown: str,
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
    output_path = output_dir / f"{filename_prefix}-{timestamp}-{uuid4().hex[:8]}.md"
    output_path.write_text(markdown, encoding="utf-8")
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
        },
    )
    return {
        "case_id": case_id,
        "markdown": markdown,
        "abs_path": abs_path,
        "rel_path": rel_path,
        "sha256": sha256,
        "audit": {"action_type": action_type, "audit_id": audit_id},
    }
```

- [ ] **Step 2: Implement deterministic Markdown rendering**

Add `build_final_report_draft_markdown(runtime, case_id)` that:

- Calls existing read services.
- Builds the required 9 headings.
- Uses helper functions for Markdown table cells and Evidence ID suffixes.
- Filters Confirmed Facts to lines containing `EV-`.
- Places unresolved tasks, `HypothesisNode`, `QuestionNode`, and audit hypotheses in `Unconfirmed Risks / Hypotheses`.
- Avoids raw evidence or stdout/stderr bodies.

- [ ] **Step 3: Implement save function**

Add:

```python
def save_final_report_draft_artifact(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    markdown = build_final_report_draft_markdown(runtime, case_id)
    return _save_markdown_report_artifact(
        runtime,
        case_id,
        markdown,
        "final-drafts",
        "final-draft",
        "report.final_draft.saved",
    )
```

- [ ] **Step 4: Add API route**

In `backend/app/api/reports.py`, import `save_final_report_draft_artifact` and add:

```python
@router.post("/final-draft")
def save_case_final_report_draft(case_id: str):
    try:
        return save_final_report_draft_artifact(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 5: Run backend report tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_reports.py -q
Pop-Location
```

Expected: PASS.

---

### Task 3: Frontend RED and GREEN

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/AiProgress.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI/client static tests**

In `ui-state.test.mjs`, assert:

```javascript
assert.match(source, /SaveFinalReportDraftResponse/);
assert.match(source, /export async function saveFinalReportDraft/);
assert.match(source, /reports\/final-draft/);
```

For `AiProgress.tsx`, assert:

```javascript
assert.match(source, /生成 Final Report Draft/);
assert.match(source, /saveFinalReportDraft/);
assert.match(source, /finalDraftSaving/);
assert.match(source, /finalDraftRelPath/);
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL because final draft client/UI are missing.

- [ ] **Step 3: Add API client contract**

Add:

```typescript
export interface SaveFinalReportDraftResponse {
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

export async function saveFinalReportDraft(
  caseId: string
): Promise<SaveFinalReportDraftResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/final-draft`,
    { method: "POST" }
  );
  return readJsonOrThrow<SaveFinalReportDraftResponse>(response, "final report draft");
}
```

- [ ] **Step 4: Add UI action**

In `AiProgress.tsx`:

- import `FileDoneOutlined`
- import `saveFinalReportDraft`
- add `finalDraftSaving`, `finalDraftRelPath`, and `finalDraftMarkdown` state
- clear final draft saved path on case change
- add a `generateFinalDraft` handler
- add a button labeled `生成 Final Report Draft`
- render success path and preview panel when generated

- [ ] **Step 5: Run frontend tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: PASS.

---

### Task 4: Smoke and Docs

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `docs/design/11_REPORT_GENERATOR.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`

- [ ] **Step 1: Extend portable smoke**

After timeline checks, call:

```python
final_draft_status, _, final_draft_body = request(
    "POST",
    f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft",
)
final_draft = json.loads(final_draft_body.decode("utf-8"))
```

Add checks:

```python
final_draft_markdown = final_draft["markdown"]
final_draft_confirmed = section_between(
    final_draft_markdown,
    "## Confirmed Facts",
    "## Investigation Timeline Summary",
)
final_draft_has_sections = all(
    heading in final_draft_markdown
    for heading in (
        "## Incident Overview",
        "## Confirmed Facts",
        "## Evidence Appendix",
    )
)
```

Assert:

- `final_draft_status == 200`
- artifact exists
- rel path under `reports/final-drafts`
- confirmed section contains `EV-`
- confirmed section does not contain `FinanceUpdater`
- case audit includes `report.final_draft.saved`

- [ ] **Step 2: Update docs**

Document endpoint and acceptance criteria in the design docs listed above.

- [ ] **Step 3: Run targeted smoke helper test if needed**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: PASS.

---

### Task 5: Full Verification

**Files:** all touched files.

- [ ] **Step 1: Run backend suite**

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 2: Run frontend UI tests and build**

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: PASS. Existing Vite chunk-size warning is acceptable.

- [ ] **Step 3: Rebuild portable package**

```powershell
scripts\build_portable.ps1 -Clean -CreateVenvRuntime
```

Expected: exit code 0.

- [ ] **Step 4: Run portable smoke**

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-FINAL-DRAFT-SMOKE
```

Expected output includes:

```text
final_draft_status=200
final_draft_exists=True
final_draft_rel_path_under_reports=True
final_draft_has_sections=True
final_draft_confirmed_has_evidence=True
final_draft_finance_updater_not_confirmed=True
final_draft_audit_present=True
```

- [ ] **Step 5: Hygiene check**

Check:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-FINAL-DRAFT-SMOKE
netstat -ano | Select-String ":8765"
```

Expected:

- only `local.env.example` in config unless runtime generated files were restored
- smoke case removed unless `--keep-case` was used
- no listening backend remains on port 8765

---

## Self-Review

- Spec coverage: endpoint, service, UI, docs, tests, smoke, and acceptance are covered.
- Placeholder scan: no `TBD`, generic future steps, or undefined task names remain.
- Type consistency: backend function is `save_final_report_draft_artifact`; API function is `save_case_final_report_draft`; frontend function is `saveFinalReportDraft`.
- Scope check: no LLM report generation, Word/PDF, raw log parsing, command restriction, default redaction, or new DB table.
