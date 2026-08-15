# Web Log Analysis v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic offline analysis for imported `web_log` and `auth_log` Evidence, including suspicious Web/auth findings, event-level Timeline entries, Notebook UI, portable smoke, docs, and checkpoint evidence.

**Architecture:** Add a focused backend `web_log_analysis` service that parses standard access/auth logs, produces advisory findings and hypotheses, and saves a derived JSON artifact plus audit only on commit. Extend Timeline to read committed web-log-analysis artifacts. Add a FastAPI endpoint and a compact Investigation Notebook panel; keep findings advisory and never write confirmed facts.

**Tech Stack:** Python/FastAPI/SQLite/SQLModel service layer, React/Vite/TypeScript/Ant Design UI, existing portable smoke harness, existing report/checkpoint documentation style.

---

## File Structure

Create:

* `backend/app/services/web_log_analysis.py` - parser, analyzer, preview/commit, artifact persistence.
* `backend/app/api/web_log_analysis.py` - `POST /api/cases/{case_id}/web-log-analysis`.
* `backend/tests/test_web_log_analysis.py` - service/API/Timeline tests.

Modify:

* `backend/app/main.py` - include router.
* `backend/app/services/timeline.py` - load committed web-log-analysis artifacts as `web_event`.
* `backend/tests/test_smoke_portable_helpers.py` - source contract for new smoke keys.
* `scripts/smoke_portable.py` - import synthetic web/auth logs, preview, commit, verify timeline/no side effects.
* `frontend/src/api/client.ts` - request/response types and client.
* `frontend/src/pages/InvestigationNotebook.tsx` - compact Web Log Analysis panel.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - UI/source contract tests.
* `docs/design/08_LOG_IMPORT_AND_PARSING.md` - Web Log Analysis v1 semantics.
* `docs/design/10_UI_WORKFLOW.md` - Notebook panel.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - acceptance scenario and smoke keys.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - endpoint contract.
* `docs/design/22_P0_STATUS_MATRIX.md` - verified snapshot after full verification.

Repo note: this workspace is not a git repository, so commit steps are replaced by checkpoint artifacts and SHA256 hashes.

---

### Task 1: Backend Service TDD

**Files:**

* Create: `backend/tests/test_web_log_analysis.py`
* Create: `backend/app/services/web_log_analysis.py`

- [ ] **Step 1: Write failing parser/analyzer tests**

Add tests that seed a case with pasted `web_log` and `auth_log` Evidence. Assert preview returns parsed Web events, parsed auth events, `suspicious_uri`, `auth_failure_burst`, one `web_auth_candidate_path` hypothesis, and no confirmed fact.

Run:

```powershell
Push-Location backend
python -m pytest tests/test_web_log_analysis.py -q
Pop-Location
```

Expected RED: import failure for `app.services.web_log_analysis`.

- [ ] **Step 2: Implement minimal parser/analyzer**

Implement:

* `analyze_web_logs(runtime, case_id, commit=False, assume_year=None)`
* common/combined access log parser
* SSH failed/accepted auth parser
* bounded constants: max lines per Evidence, max warnings
* suspicious URI, HTTP error burst, auth failure burst, web/auth correlation
* side effects object with preview no writes and commit artifact/audit only

- [ ] **Step 3: Verify backend service GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_web_log_analysis.py -q
Pop-Location
```

Expected: service tests pass with existing warning profile only.

---

### Task 2: API and Timeline TDD

**Files:**

* Create: `backend/app/api/web_log_analysis.py`
* Modify: `backend/app/main.py`
* Modify: `backend/app/services/timeline.py`
* Modify: `backend/tests/test_web_log_analysis.py`

- [ ] **Step 1: Add failing API and Timeline tests**

Extend tests to assert:

* `POST /api/cases/{case_id}/web-log-analysis` preview returns 200.
* preview does not change Graph/Task/Command/Audit.
* commit returns artifact rel path, SHA256, audit action `web_log_analysis.committed`.
* `GET /api/cases/{case_id}/timeline?source_types=web_event` returns event-level entries with Evidence ID.
* path traversal is not possible because the endpoint takes only `case_id` and reads current case Evidence.

Expected RED: route missing or `web_event` timeline source unsupported.

- [ ] **Step 2: Implement API and Timeline integration**

Add router with request fields:

* `commit: bool = False`
* `assume_year: int | None = None`

Timeline:

* add `web_event` to allowed source filters;
* load artifacts from `cases/<case_id>/derived/web-log-analysis/*.json`;
* convert web/auth events and findings to event-level Timeline entries;
* keep source wording as observation, not conclusion.

- [ ] **Step 3: Verify API/Timeline GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_web_log_analysis.py tests/test_timeline.py -q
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

* API client exposes `runWebLogAnalysis`.
* Investigation Notebook contains `Web Log Analysis`.
* UI copy includes `advisory` and `not confirmed`.
* Buttons for Preview and Commit are present.

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected RED: missing API client/panel strings.

- [ ] **Step 2: Implement client and panel**

Add types for response summary, findings, correlations, artifact, audit. Add a compact Notebook panel below Blocker Recovery:

* Preview button calls `commit=false`.
* Commit button calls `commit=true`.
* Show counts, findings, correlations, artifact rel path, SHA256.
* Never show compromise wording.

- [ ] **Step 3: Verify frontend GREEN**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state and build pass; existing Vite chunk warning acceptable.

---

### Task 4: Portable Smoke

**Files:**

* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add failing smoke helper test**

Require these keys in `scripts/smoke_portable.py`:

```text
web_log_import_status
auth_log_import_status
web_log_analysis_preview_status
web_log_analysis_commit_status
web_log_suspicious_uri_flagged
auth_failure_burst_flagged
web_auth_correlation_present
web_log_analysis_artifact_exists
web_log_analysis_audit_present
web_event_in_timeline
web_event_has_evidence_id
web_log_no_confirmed_fact
web_log_analysis_no_graph_task_command_side_effect
```

Run the single helper test and verify RED.

- [ ] **Step 2: Extend smoke flow**

In portable smoke:

* paste one synthetic `web_log`;
* paste one synthetic `auth_log`;
* capture pre Graph/Task/Command;
* preview analysis;
* commit analysis;
* read audit and Timeline with `source_types=web_event`;
* compute keys above;
* add status and boolean failure gates.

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

* Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify after verification: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update design docs except status matrix**

Document Web Log Analysis v1 boundary, endpoint, Timeline integration, UI panel, acceptance smoke keys, and non-goals.

- [ ] **Step 2: Update status matrix after final verification**

Add snapshot `P1 增量验证快照：Web Log Analysis v1` with exact test counts, smoke keys, checkpoint paths, and hashes.

---

### Task 6: Verification, Portable Build, Checkpoint

**Files:**

* Create: `logs/release_checkpoints/<UTC>-p1-web-log-analysis/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-web-log-analysis/checkpoint.md`

- [ ] **Step 1: Focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_web_log_analysis.py tests/test_timeline.py tests/test_smoke_portable_helpers.py -q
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
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable-web-log-analysis.txt

cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-WEBLOG-SMOKE > logs\release_checkpoints\latest-inputs\portable-smoke-web-log-analysis.txt 2>&1"
```

- [ ] **Step 4: Hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260701-WEBLOG-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected: only `local.env.example`, smoke case removed, no LISTENING output.

- [ ] **Step 5: Checkpoint**

Create checkpoint with:

* conclusion `p1_web_log_analysis_verified`
* focused/full/frontend/build/runtime/smoke/hygiene evidence
* smoke keys
* boundary statement: no LLM, no command execution, no confirmed compromise, no Graph/Task/Command write from analysis commit, no default redaction or approval gate
* SHA256 for checkpoint JSON and Markdown

---

## Self-Review

Spec coverage:

* parser/analyzer: Tasks 1 and 2
* API: Task 2
* Timeline: Task 2
* UI: Task 3
* portable smoke: Task 4
* docs/status/checkpoint: Tasks 5 and 6
* Initial Full-Access boundary: every task preserves no restrictions, no redaction, no approval gates

Placeholder scan:

* No TODO / TBD placeholders are allowed in this plan.
* No unbounded SIEM / IDS scope is included.

Type consistency:

* API endpoint uses `web-log-analysis`.
* Audit action is `web_log_analysis.committed`.
* Artifact schema is `traceusb.web_log_analysis.v1`.
* Timeline source filter is `web_event`.
