# Linux Quick Triage Analysis v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic offline Linux triage analysis for imported Linux process, network, cron, systemd, and auth Evidence, with Notebook UI, Timeline observations, portable smoke, docs, and checkpoint evidence.

**Architecture:** Mirror the existing Web Log Analysis pattern. A focused backend service parses already-imported Evidence and produces advisory findings/hypotheses; preview is read-only, commit writes a derived JSON artifact and one audit event. Timeline reads only committed Linux triage artifacts as `linux_event`; the UI exposes this as an Investigation Notebook panel without SSH, command execution, LLM calls, Graph writes, Task writes, or confirmed facts.

**Tech Stack:** Python/FastAPI/SQLite/SQLModel service layer, React/Vite/TypeScript/Ant Design UI, existing portable smoke harness, existing release checkpoint documentation style.

---

## File Structure

Create:

* `backend/app/services/linux_triage_analysis.py` - Linux triage parser, analyzer, preview/commit, artifact loader.
* `backend/app/api/linux_triage_analysis.py` - `POST /api/cases/{case_id}/linux-triage-analysis`.
* `backend/tests/test_linux_triage_analysis.py` - service/API/Timeline TDD coverage.

Modify:

* `backend/app/main.py` - include Linux triage router.
* `backend/app/services/log_import.py` - allow `linux_processes`, `linux_network`, `linux_cron`, `linux_systemd`.
* `backend/app/services/timeline.py` - add `linux_event` and convert committed artifacts.
* `backend/tests/test_smoke_portable_helpers.py` - require Linux smoke keys.
* `scripts/smoke_portable.py` - import synthetic Linux Evidence, preview, commit, Timeline, side-effect checks.
* `frontend/src/api/client.ts` - Linux triage request/response types and client call.
* `frontend/src/pages/InvestigationNotebook.tsx` - Linux Quick Triage panel after Web Log Analysis.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - API/UI contract tests.
* `frontend/src/pages/LogImport.tsx` - source type labels for Linux source types if label map is static.
* `docs/design/07_COLLECTORS.md` - offline Linux triage boundary.
* `docs/design/08_LOG_IMPORT_AND_PARSING.md` - Linux triage analysis semantics.
* `docs/design/10_UI_WORKFLOW.md` - Notebook panel.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - Linux triage scenario and smoke keys.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - endpoint contract and Timeline source type.
* `docs/design/21_PORTABLE_PACKAGING.md` - portable smoke coverage.
* `docs/design/22_P0_STATUS_MATRIX.md` - verified snapshot after full verification.

Repo note: this workspace is not a git repository, so commit steps are replaced by checkpoint artifacts and SHA256 hashes.

---

### Task 1: Backend Service TDD

**Files:**

* Create: `backend/tests/test_linux_triage_analysis.py`
* Create: `backend/app/services/linux_triage_analysis.py`
* Modify: `backend/app/services/log_import.py`

- [ ] **Step 1: Write failing source-type and parser/analyzer tests**

Add tests that seed a case with pasted Evidence:

* `linux_processes` containing `ps aux` output with a `/tmp/.cache/updater` process;
* `linux_network` containing `ss -tunap` or `netstat -tunap` output with an established public outbound connection and a high-port listener;
* `linux_cron` containing a `curl | sh` or `/dev/shm` cron line;
* `linux_systemd` containing an enabled service with suspicious `ExecStart`;
* `auth_log` containing three failed SSH password events from the same IP within ten minutes.

Assert preview returns:

* `schema_version=traceusb.linux_triage_analysis.v1`;
* parsed process/network/cron/systemd/auth counts;
* finding kinds `linux_suspicious_process_path`, `linux_suspicious_outbound_connection`, `linux_cron_persistence` or `linux_systemd_persistence`, and `linux_auth_failure_burst`;
* every finding/hypothesis has at least one Evidence ID, `advisory=true`, and `confirmed_fact=false`;
* preview side effects are all false and Graph/Task/Command/Evidence/Audit state is unchanged.

Run:

```powershell
Push-Location backend
python -m pytest tests/test_linux_triage_analysis.py -q
Pop-Location
```

Expected RED: import failure for `app.services.linux_triage_analysis` or rejected Linux source types.

- [ ] **Step 2: Implement minimal service and source types**

Implement:

* allowed source types in `log_import.py`;
* `analyze_linux_triage(runtime, case_id, commit=False, assume_year=None)`;
* bounded line scanning with warnings instead of hard failure;
* parsers for `ps aux`, `ss` / `netstat`, cron lines, systemd snippets, and SSH auth log lines;
* deterministic findings and hypotheses with Evidence IDs;
* preview side effects with no writes;
* commit side effects with artifact + audit only.

- [ ] **Step 3: Verify service GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_linux_triage_analysis.py -q
Pop-Location
```

Expected: Linux triage service tests pass with the repository's existing warning profile only.

---

### Task 2: API and Timeline TDD

**Files:**

* Create: `backend/app/api/linux_triage_analysis.py`
* Modify: `backend/app/main.py`
* Modify: `backend/app/services/timeline.py`
* Modify: `backend/tests/test_linux_triage_analysis.py`

- [ ] **Step 1: Add failing API and Timeline tests**

Extend tests to assert:

* `POST /api/cases/{case_id}/linux-triage-analysis` preview returns 200.
* commit returns artifact rel path under `cases/<case_id>/derived/linux-triage/`, SHA256 length 64, and audit action `linux_triage_analysis.committed`.
* response text does not include `MiniMax_API_KEY` or a configured secret value.
* `GET /api/cases/{case_id}/timeline?source_types=linux_event` returns Linux observations with Evidence IDs.
* missing case returns 404.
* commit still does not write Graph/Task/Command/EvidenceRecord or confirmed facts.

Expected RED: route missing or `linux_event` Timeline source unsupported.

- [ ] **Step 2: Implement API and Timeline integration**

Add router with request fields:

* `commit: bool = False`
* `assume_year: int | None = None`

Timeline:

* add `linux_event` to allowed source filters and sort order;
* load artifacts from `cases/<case_id>/derived/linux-triage/*.json`;
* convert observations and findings to `linux_event` entries;
* use parsed auth event time when available;
* use artifact generated time with `time_source=artifact_level` for process/network/cron/systemd/finding observations without parsed event time;
* set `provider=linux_triage_analysis`, and channel to the relevant source type.

- [ ] **Step 3: Verify API/Timeline GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_linux_triage_analysis.py tests/test_timeline.py -q
Pop-Location
```

Expected: pass.

---

### Task 3: Frontend Notebook Panel

**Files:**

* Modify: `frontend/src/api/client.ts`
* Modify: `frontend/src/pages/InvestigationNotebook.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
* Modify: `frontend/src/pages/LogImport.tsx`

- [ ] **Step 1: Add failing UI-state tests**

Assert:

* API client exposes `LinuxTriageAnalysisRequest`, `LinuxTriageAnalysisResponse`, and `runLinuxTriageAnalysis`.
* endpoint string `/linux-triage-analysis` exists.
* Investigation Notebook renders `Linux Quick Triage`.
* Buttons `运行 Linux Triage Preview` and `写入 Linux Triage Artifact` exist.
* UI copy includes `offline parser`, `no SSH`, `no command execution`, `advisory`, and `not confirmed`.
* source type label map includes `linux_processes`, `linux_network`, `linux_cron`, and `linux_systemd` if the file uses explicit labels.

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected RED: missing API client/panel/source label strings.

- [ ] **Step 2: Implement client and panel**

Add TypeScript interfaces matching the backend response. Add Notebook state and a panel after Web Log Analysis:

* shared `assume_year` numeric input;
* preview button with `commit=false`;
* commit button with `commit=true`;
* count tags for processes, network connections, cron entries, systemd units, auth events, findings, hypotheses;
* finding list with kind, severity, reason, Evidence IDs, `advisory`, `not confirmed`;
* artifact rel path, SHA256, audit action after commit;
* boundary alert explicitly saying offline parser, no SSH, no command execution, advisory / not confirmed.

- [ ] **Step 3: Verify frontend GREEN**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state and build pass; existing Vite chunk warning is acceptable.

---

### Task 4: Portable Smoke

**Files:**

* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add failing smoke helper test**

Require these keys in `scripts/smoke_portable.py`:

```text
linux_process_import_status
linux_network_import_status
linux_cron_import_status
linux_systemd_import_status
linux_triage_preview_status
linux_triage_commit_status
linux_suspicious_process_flagged
linux_suspicious_network_flagged
linux_persistence_flagged
linux_auth_failure_burst_flagged
linux_triage_artifact_exists
linux_triage_audit_present
linux_event_in_timeline
linux_event_has_evidence_id
linux_triage_no_confirmed_fact
linux_suspicious_is_hypothesis
linux_triage_no_graph_task_command_side_effect
```

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_linux_triage_keys -q
Pop-Location
```

Expected RED: missing test or missing key strings.

- [ ] **Step 2: Extend smoke flow**

In portable smoke:

* paste synthetic Linux process/network/cron/systemd Evidence;
* reuse existing `auth_log` Evidence or paste a dedicated Linux SSH auth fixture;
* capture pre Graph/Task/Command state;
* run preview and commit;
* read Timeline with `source_types=linux_event`;
* compute keys above;
* add status gates and boolean failure gates.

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

* Modify: `docs/design/07_COLLECTORS.md`
* Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify: `docs/design/21_PORTABLE_PACKAGING.md`
* Modify after verification: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update design docs except status matrix**

Document:

* Linux Quick Triage Analysis v1 is offline analysis of imported Evidence;
* source types and supported narrow formats;
* endpoint request/response, artifact path, audit action;
* Timeline source type `linux_event`;
* Notebook panel and boundary copy;
* portable smoke keys;
* non-goals: no SSH, no remote agent, no command execution, no LLM, no confirmed compromise, no Graph/Task/Command/EvidenceRecord writes.

- [ ] **Step 2: Update status matrix after final verification**

Add snapshot `P1 增量验证快照：Linux Quick Triage Analysis v1` with exact test counts, smoke keys, checkpoint paths, and hashes after verification completes.

---

### Task 6: Verification, Portable Build, Checkpoint

**Files:**

* Create: `logs/release_checkpoints/<UTC>-p1-linux-triage-analysis/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-linux-triage-analysis/checkpoint.md`

- [ ] **Step 1: Focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_linux_triage_analysis.py tests/test_timeline.py tests/test_smoke_portable_helpers.py -q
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

- [ ] **Step 3: Embedded portable build and smoke**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable-linux-triage.txt

cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-LINUX-SMOKE > logs\release_checkpoints\latest-inputs\portable-smoke-linux-triage.txt 2>&1"
```

- [ ] **Step 4: Hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260701-LINUX-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected: only `local.env.example`, smoke case removed, no LISTENING output.

- [ ] **Step 5: Checkpoint**

Create checkpoint with:

* conclusion `p1_linux_triage_analysis_verified`;
* focused/full/frontend/build/runtime/smoke/hygiene evidence;
* smoke keys;
* boundary statement: offline parser, no SSH, no command execution, no LLM, no confirmed facts, no Graph/Task/Command/EvidenceRecord writes, no default redaction or approval gate;
* SHA256 for checkpoint JSON and Markdown.

---

## Self-Review

Spec coverage:

* parser/analyzer: Tasks 1 and 2
* source types: Task 1
* API: Task 2
* Timeline: Task 2
* UI: Task 3
* portable smoke: Task 4
* docs/status/checkpoint: Tasks 5 and 6
* Initial Full-Access boundary: every task preserves no restrictions, no redaction, no approval gates

Placeholder scan:

* No TODO / TBD placeholders are included.
* No live Linux collection, SSH, remote agent, or LLM scope is included.

Type consistency:

* API endpoint uses `linux-triage-analysis`.
* Audit action is `linux_triage_analysis.committed`.
* Artifact schema is `traceusb.linux_triage_analysis.v1`.
* Timeline source filter is `linux_event`.
* Artifact directory is `derived/linux-triage`.
