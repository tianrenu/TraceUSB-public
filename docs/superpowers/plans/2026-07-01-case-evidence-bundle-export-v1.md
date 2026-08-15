# Case Evidence Bundle Export v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a deterministic case-level evidence bundle export that writes manifest JSON/Markdown, copies selected case artifacts, creates a ZIP archive, records SHA256 values, enforces credential hygiene, exposes API/UI controls, and validates through portable smoke.

**Architecture:** Add a focused backend `evidence_bundle` service used by the existing exports router. The service reads only current case data and case-local artifacts, runs a hygiene gate before writing, generates immutable bundle artifacts under `cases/<case_id>/exports/bundles/<bundle_id>/`, and writes only `export.bundle.saved` audit. The Notebook UI calls the new export endpoint and displays manifest/ZIP paths and hashes.

**Tech Stack:** Python/FastAPI/SQLite service layer, stdlib `zipfile`, existing RuntimePaths/path recovery helpers, React/Vite/TypeScript/Ant Design UI, existing portable smoke and checkpoint workflow.

---

## File Structure

Create:

* `backend/app/services/evidence_bundle.py` - bundle item collection, hygiene gate, manifest rendering, ZIP creation.
* `backend/tests/test_evidence_bundle.py` - service/API/hygiene/no-side-effect tests.

Modify:

* `backend/app/api/exports.py` - add `POST /api/cases/{case_id}/exports/bundle`.
* `backend/tests/test_smoke_portable_helpers.py` - add required smoke keys.
* `scripts/smoke_portable.py` - generate reports/audit/derived input and verify bundle export.
* `frontend/src/api/client.ts` - response type and `saveCaseEvidenceBundle`.
* `frontend/src/pages/InvestigationNotebook.tsx` - add `Case Evidence Bundle` panel.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - UI/API source contract tests.
* `docs/design/03_STORAGE_AND_CASE_WORKSPACE.md` - document bundle directory.
* `docs/design/11_REPORT_GENERATOR.md` - document case evidence bundle as report-adjacent export.
* `docs/design/12_SECURITY_AND_COMPLIANCE.md` - document bundle hygiene gate.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - add acceptance scenario and smoke keys.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - add endpoint contract.
* `docs/design/22_P0_STATUS_MATRIX.md` - update after full verification.

Repo note: this workspace is not a git repository, so commit steps are replaced by checkpoint artifacts and SHA256 hashes.

---

### Task 1: Backend Service TDD

**Files:**

* Create: `backend/tests/test_evidence_bundle.py`
* Create: `backend/app/services/evidence_bundle.py`

- [ ] **Step 1: Write failing service tests**

Add tests that seed a case with:

* one imported raw Evidence;
* one final report draft artifact;
* one audit log export artifact;
* one derived web-log-analysis JSON artifact.

Assert `save_case_evidence_bundle(runtime, case_id)` returns:

* `schema_version = traceusb.case_evidence_bundle.v1` in manifest;
* bundle paths under `cases/<case_id>/exports/bundles/`;
* manifest JSON/Markdown files exist;
* ZIP file exists and has 64-char SHA256;
* final report, audit export and derived artifact are copied into ZIP;
* raw Evidence is listed as `manifest_only`;
* every item has SHA256;
* audit action is `export.bundle.saved`;
* Graph / Task / Command counts do not change.

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_bundle.py -q
Pop-Location
```

Expected RED: import failure for `app.services.evidence_bundle`.

- [ ] **Step 2: Implement minimal service**

Implement:

* `SCHEMA_VERSION = "traceusb.case_evidence_bundle.v1"`
* `save_case_evidence_bundle(runtime: RuntimePaths, case_id: str) -> dict[str, Any]`
* case-local artifact collection using explicit glob allowlist;
* raw Evidence manifest-only rows from `list_evidence`;
* `_run_hygiene_gate(items)` before writes;
* `manifest.json` and `manifest.md`;
* copied artifacts under `artifacts/...`;
* `case-evidence-bundle.zip` using stdlib `zipfile`;
* `export.bundle.saved` audit after all files are written and hashed.

Keep v1 no request body and no configurable include/exclude options.

- [ ] **Step 3: Verify service GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_bundle.py -q
Pop-Location
```

Expected: tests pass.

---

### Task 2: API and Hygiene TDD

**Files:**

* Modify: `backend/app/api/exports.py`
* Modify: `backend/tests/test_evidence_bundle.py`

- [ ] **Step 1: Add failing API and hygiene tests**

Add tests:

* `POST /api/cases/{case_id}/exports/bundle` returns 200, paths, item counts, ZIP SHA256 and no MiniMax secret in response.
* missing case returns 404.
* case-local artifact with credential-looking content, e.g. `MiniMax_API_KEY=secret`, returns 400.
* hygiene failure writes no `export.bundle.saved` audit and no bundle output directory.

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_bundle.py -q
Pop-Location
```

Expected RED: route missing and/or hygiene gate missing.

- [ ] **Step 2: Implement API route and hygiene errors**

Add:

```python
@router.post("/bundle")
def save_case_evidence_bundle_export(case_id: str):
    try:
        return save_case_evidence_bundle(resolve_runtime_paths(), case_id)
    except EvidenceBundleHygieneError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

Ensure hygiene exception messages mention category, not secret value.

- [ ] **Step 3: Verify API/hygiene GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_bundle.py tests/test_exports.py -q
Pop-Location
```

Expected: pass.

---

### Task 3: Frontend Notebook Panel

**Files:**

* Modify: `frontend/src/api/client.ts`
* Modify: `frontend/src/pages/InvestigationNotebook.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Assert:

* API client contains `saveCaseEvidenceBundle`.
* API path contains `/exports/bundle`.
* Investigation Notebook contains `Case Evidence Bundle`.
* UI copy includes `manifest_only`, `ZIP`, `no LLM`, and `confirmed fact`.

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected RED: missing API client/panel strings.

- [ ] **Step 2: Implement client type and panel**

In `client.ts`, add:

* `CaseEvidenceBundleItem`
* `CaseEvidenceBundleResponse`
* `saveCaseEvidenceBundle(caseId)`

In `InvestigationNotebook.tsx`, add a panel below Web Log Analysis:

* button text: `导出案件证据包`;
* displays `bundle_id`, counts, ZIP rel path, manifest rel paths and SHA256;
* alert says the export is case-local, deterministic, no LLM, no command execution, no confirmed fact creation.

- [ ] **Step 3: Verify frontend GREEN**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state and build pass; existing Vite chunk-size warning remains acceptable if exit code is 0.

---

### Task 4: Portable Smoke

**Files:**

* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add failing smoke helper test**

Require these smoke keys:

```text
evidence_bundle_status
evidence_bundle_manifest_json_exists
evidence_bundle_manifest_md_exists
evidence_bundle_zip_exists
evidence_bundle_zip_sha256_len
evidence_bundle_contains_final_report
evidence_bundle_contains_audit_export
evidence_bundle_contains_derived_artifact
evidence_bundle_items_have_sha256
evidence_bundle_manifest_only_raw_evidence
evidence_bundle_rel_under_exports
evidence_bundle_audit_present
evidence_bundle_no_credential_leak
evidence_bundle_no_graph_task_command_side_effect
```

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected RED: missing required smoke keys.

- [ ] **Step 2: Extend portable smoke flow**

In `scripts/smoke_portable.py`:

* ensure final draft exists by calling existing final draft endpoint;
* ensure audit export exists by calling existing audit export endpoint;
* reuse committed Web Log Analysis derived artifact already produced in smoke;
* capture Graph/Task/Command counts before bundle export;
* call `POST /api/cases/{case_id}/exports/bundle`;
* open manifest JSON and ZIP to verify content;
* read case audit to verify `export.bundle.saved`;
* compare side-effect counts.

- [ ] **Step 3: Verify helper GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: pass.

---

### Task 5: Docs

**Files:**

* Modify: `docs/design/03_STORAGE_AND_CASE_WORKSPACE.md`
* Modify: `docs/design/11_REPORT_GENERATOR.md`
* Modify: `docs/design/12_SECURITY_AND_COMPLIANCE.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify after verification: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update design docs except status matrix**

Document:

* bundle directory: `cases/<case_id>/exports/bundles/<bundle_id>/`;
* endpoint contract;
* copied artifact classes and manifest-only raw Evidence;
* hygiene gate;
* no LLM / no command / no confirmed fact / no default redaction;
* smoke keys.

- [ ] **Step 2: Update status matrix after final verification**

Add `P1 增量验证快照：Case Evidence Bundle Export v1` with exact test counts, smoke keys, checkpoint paths and hashes.

---

### Task 6: Verification, Portable Build, Checkpoint

**Files:**

* Create: `logs/release_checkpoints/<UTC>-p1-case-evidence-bundle/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-case-evidence-bundle/checkpoint.md`

- [ ] **Step 1: Focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_bundle.py tests/test_exports.py tests/test_smoke_portable_helpers.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

- [ ] **Step 2: Full backend regression**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

- [ ] **Step 3: Portable build and smoke**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable-case-evidence-bundle.txt

cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-BUNDLE-EXPORT-SMOKE > logs\release_checkpoints\latest-inputs\portable-smoke-case-evidence-bundle.txt 2>&1"
```

- [ ] **Step 4: Hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260701-BUNDLE-EXPORT-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected: only `local.env.example`, smoke case removed, no LISTENING output.

- [ ] **Step 5: Checkpoint**

Create checkpoint with:

* conclusion `p1_case_evidence_bundle_verified`;
* focused/full/frontend/build/runtime/smoke/hygiene evidence;
* smoke keys;
* boundary statement: deterministic case-local export, no LLM, no command execution, no Graph/Task/Command write, no confirmed fact, no default redaction, credential hygiene gate;
* SHA256 for checkpoint JSON and Markdown.

---

## Self-Review

Spec coverage:

* bundle service: Tasks 1 and 2
* API: Task 2
* UI: Task 3
* portable smoke: Task 4
* docs/status/checkpoint: Tasks 5 and 6
* credential hygiene: Tasks 1, 2 and 4
* Initial Full-Access boundary: all tasks preserve no command restrictions, no redaction, no approval gate

Placeholder scan:

* No TODO / TBD placeholders are allowed in this plan.
* No branding, encryption, signing, sending or cross-case scope is included.

Type consistency:

* API endpoint uses `/exports/bundle`.
* Audit action is `export.bundle.saved`.
* Artifact schema is `traceusb.case_evidence_bundle.v1`.
* Bundle directory is `cases/<case_id>/exports/bundles/<bundle_id>/`.
