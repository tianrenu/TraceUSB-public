# Complex Synthetic Lab Pack v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add one high-quality `multi-hop-trace-003` synthetic lab with multi-subnet, NAT, Web/Auth, and Linux triage evidence plus adversarial golden assertions.

**Architecture:** Extend the existing scenario generator/verifier path rather than creating a new scenario platform. Trace-003 loads as a normal built-in scenario, verifies in an isolated case, runs NAT Trace + Web Log Analysis + Linux Quick Triage Analysis, and proves suspicious cross-type evidence remains blocker/hypothesis rather than confirmed compromise.

**Tech Stack:** Python/FastAPI/SQLite/SQLModel service layer, deterministic fixture generation, existing Scenario Validation Workbench, React/Vite/TypeScript UI-state checks, existing portable smoke harness.

---

## File Structure

Create:

* `samples/scenarios/multi-hop-trace-003/topology.json` - trace-003 topology input.
* `samples/scenarios/multi-hop-trace-003/README.md` - human-readable scenario intent.
* Generated trace-003 files under `samples/scenarios/multi-hop-trace-003/`, including Web/Auth/Linux fixture files and `golden_assertions.json`.

Modify:

* `scripts/gen_scenario.py` - optional trace-003 outputs and fixture rendering.
* `backend/app/services/scenarios.py` - import optional scenario source files and trace-003 summary.
* `backend/app/services/scenario_verify.py` - cross-type trace-003 golden verification.
* `backend/app/services/scenario_metadata.py` - richer golden summary for complex scenarios.
* `backend/tests/test_scenario_generator.py` - trace-003 generation and deterministic fixtures.
* `backend/tests/test_scenario_verifier.py` - trace-003 service/script verifier.
* `backend/tests/test_api_scenario_import.py` - trace-003 detail/load/verify API.
* `backend/tests/test_smoke_portable_helpers.py` - smoke keys for trace-003.
* `scripts/smoke_portable.py` - portable smoke trace-003 verify gates.
* `frontend/src/pages/ScenarioImport.tsx` - display complex expected semantics if needed.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - UI-state contract for trace-003 copy/keys.
* `docs/design/08_LOG_IMPORT_AND_PARSING.md`
* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/21_PORTABLE_PACKAGING.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

Repo note: this workspace is not a git repository, so commit steps are replaced by checkpoint artifacts and SHA256 hashes.

---

### Task 1: Trace-003 Generator TDD

**Files:**

* Modify: `backend/tests/test_scenario_generator.py`
* Create: `samples/scenarios/multi-hop-trace-003/topology.json`
* Modify: `scripts/gen_scenario.py`

- [ ] **Step 1: Write failing trace-003 generator tests**

Add tests that run:

```powershell
python scripts/gen_scenario.py --topology samples/scenarios/multi-hop-trace-003/topology.json --out <tmp> --force
```

Assertions:

* required baseline files still exist;
* trace-003 optional files exist:
  * `14_web_access.log`
  * `15_linux_auth.log`
  * `16_linux_processes.txt`
  * `17_linux_network.txt`
  * `18_linux_cron.txt`
  * `19_linux_systemd.txt`
* `golden_assertions.json` has `scenario_id=multi-hop-trace-003`;
* `required_source_types` includes `web_log`, `auth_log`, `linux_processes`, `linux_network`, `linux_cron`, `linux_systemd`;
* generator output is byte-deterministic across two temp directories;
* fixtures contain noise and adversarial strings:
  * `ambiguous_downstream_hosts`;
  * suspicious URI such as `/wp-admin/setup.php` or `/cgi-bin/`;
  * SSH failed password burst;
  * `/tmp/.cache/updater` or `/dev/shm`.

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_generator.py -q
Pop-Location
```

Expected RED: trace-003 topology/files or optional outputs are missing.

- [ ] **Step 2: Add trace-003 topology and generator optional outputs**

Implement conservatively:

* keep existing trace-002 output list working;
* add optional trace-003 filenames to a new list such as `TRACE003_OPTIONAL_OUTPUTS`;
* allow topology keys needed for Web/Linux fixture rendering without requiring old scenarios to use them;
* render deterministic Web/Auth/Linux files from trace-003 topology;
* update `golden_assertions()` to include trace-003 cross-type sections only when `scenario_id == "multi-hop-trace-003"`.

The topology should include at least:

* two internal subnets;
* two ambiguous NAT candidate hosts;
* one Linux web host;
* benign noise flows;
* missing DHCP entry for one candidate;
* suspicious Web/Auth/Linux indicators that must remain hypotheses.

- [ ] **Step 3: Verify generator GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_generator.py -q
Pop-Location
```

Expected: generator tests pass.

---

### Task 2: Scenario Import Source Types

**Files:**

* Modify: `backend/tests/test_api_scenario_import.py`
* Modify: `backend/app/services/scenarios.py`
* Modify: `backend/app/services/log_import.py` only if source types are rejected.

- [ ] **Step 1: Write failing trace-003 load/detail tests**

Add tests for:

* `GET /api/imports/scenarios` lists `multi-hop-trace-003`;
* `GET /api/imports/scenarios/multi-hop-trace-003` returns `has_topology=true`, `has_golden_assertions=true`, and `golden_summary.expected_result == "complex_cross_type_blocker"`;
* `POST /api/imports/scenarios/multi-hop-trace-003/load` imports required source types:
  * `web_log`
  * `auth_log`
  * `linux_processes`
  * `linux_network`
  * `linux_cron`
  * `linux_systemd`
* load does not create confirmed compromise Graph nodes/edges.

Expected RED: trace-003 is missing or optional source files are not imported.

- [ ] **Step 2: Extend scenario import mapping**

Modify scenario import so optional files are imported if present:

```python
SCENARIO_FILE_SOURCE_TYPES = {
    ...
    "14_web_access.log": "web_log",
    "15_linux_auth.log": "auth_log",
    "16_linux_processes.txt": "linux_processes",
    "17_linux_network.txt": "linux_network",
    "18_linux_cron.txt": "linux_cron",
    "19_linux_systemd.txt": "linux_systemd",
}
```

Keep trace-001/002 compatible by skipping missing optional files rather than failing old scenarios.

Add trace-003 summary to `SCENARIO_EXPECTED_SUMMARIES` with `downstream_host_ip=""` and Linux/Web summary fields where useful.

- [ ] **Step 3: Verify import GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_scenario_import.py -q
Pop-Location
```

Expected: scenario import tests pass.

---

### Task 3: Cross-Type Golden Verifier

**Files:**

* Modify: `backend/tests/test_scenario_verifier.py`
* Modify: `backend/app/services/scenario_verify.py`
* Modify: `scripts/verify_scenario.py` only if output formatting needs new lines.

- [ ] **Step 1: Write failing trace-003 verifier tests**

Add tests that call:

```python
verify_scenario(
    runtime=RuntimePaths.from_home(tmp_path),
    scenario_dir=TRACE003_DIR,
    options=ScenarioVerifyOptions(
        scenario_id="multi-hop-trace-003",
        case_id="CASE-20260701-VERIFY-trace003-clean",
        keep_case=False,
    ),
)
```

Assert:

* `status == "passed"`;
* `required_source_types_present is True`;
* NAT preview has ambiguity blocker and no confirmed downstream host edge;
* Web analysis commit created artifact/audit but no confirmed fact;
* Linux triage commit created artifact/audit but no confirmed fact;
* Timeline includes `web_event` and `linux_event`;
* no confirmed compromise is created;
* cleanup removes the verification case.

Also add script-level test:

```powershell
python scripts/verify_scenario.py --scenario-id multi-hop-trace-003 --case-id CASE-20260701-VERIFY-trace003-script --home <tmp>
```

Expected RED: verifier only checks NAT.

- [ ] **Step 2: Implement trace-003 verifier path**

Extend `verify_scenario()` with a small branch driven by golden sections:

* always run existing NAT checks;
* if `golden_assertions.json` contains `web_log_analysis`, run `analyze_web_logs(..., commit=True)`;
* if it contains `linux_triage_analysis`, run `analyze_linux_triage(..., commit=True)`;
* call Timeline with `source_types=web_event` and `source_types=linux_event`;
* evaluate positive and negative assertions from golden;
* include trace-003 keys in `result` and `_evidence_lines()`.

Do not modify active cases. Do not call LLM. Do not execute host commands.

- [ ] **Step 3: Verify verifier GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_verifier.py tests/test_api_scenario_import.py -q
Pop-Location
```

Expected: trace-003 verifier tests pass.

---

### Task 4: Scenario Metadata and UI-State

**Files:**

* Modify: `backend/tests/test_api_scenario_import.py`
* Modify: `backend/app/services/scenario_metadata.py`
* Modify: `frontend/src/pages/ScenarioImport.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing metadata/UI-state tests**

Backend assertions:

* `golden_summary.expected_result == "complex_cross_type_blocker"`;
* `golden_summary.negative_assertions.no_confirmed_compromise == true`;
* `golden_summary.web_log_analysis.expected_hypothesis_types` is present;
* `golden_summary.linux_triage_analysis.expected_hypothesis_types` is present.

Frontend UI-state assertions:

* Scenario Workbench source includes `complex_cross_type_blocker`;
* UI copy mentions `synthetic lab`, `multi-subnet`, `web/auth`, `Linux triage`, `hypothesis`, and `not confirmed`.

- [ ] **Step 2: Implement metadata and UI copy**

Extend `_golden_summary()` to pass through bounded Web/Linux summary fields when present. Update Scenario Import copy so trace-003 expected semantics are readable without creating a new page.

- [ ] **Step 3: Verify UI-state GREEN**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state and build pass; existing Vite chunk-size warning is acceptable.

---

### Task 5: Portable Smoke

**Files:**

* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add failing smoke helper test**

Require these key strings in `scripts/smoke_portable.py`:

```text
trace003_scenario_detail_status
trace003_expected_complex_blocker
trace003_verify_status
trace003_required_source_types_present
trace003_nat_ambiguity_blocker
trace003_nat_no_confirmed_downstream_edge
trace003_web_hypothesis_not_confirmed
trace003_linux_hypothesis_not_confirmed
trace003_web_event_in_timeline
trace003_linux_event_in_timeline
trace003_no_confirmed_compromise
trace003_cleanup_completed
trace003_no_active_case_pollution
```

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected RED: missing trace-003 keys.

- [ ] **Step 2: Extend portable smoke**

In `scripts/smoke_portable.py`:

* call `GET /api/imports/scenarios/multi-hop-trace-003`;
* call `POST /api/imports/scenarios/multi-hop-trace-003/verify` with `keep_case=false`;
* compute trace-003 keys;
* add failure gates for all required booleans and status codes.

Keep smoke case cleanup behavior unchanged.

- [ ] **Step 3: Verify smoke helper GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: smoke helper tests pass.

---

### Task 6: Docs and Status Matrix

**Files:**

* Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify: `docs/design/21_PORTABLE_PACKAGING.md`
* Modify after final verification: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update design docs except status matrix**

Document:

* trace-003 purpose;
* required source types;
* negative golden assertions;
* no active-case pollution;
* no LLM / command execution / remote collection;
* portable smoke keys.

- [ ] **Step 2: Update status matrix after verification**

Add snapshot `P1 增量验证快照：Complex Synthetic Lab Pack v1` with exact counts, smoke keys, checkpoint paths, and hashes after verification completes.

---

### Task 7: Verification, Portable Build, Checkpoint

**Files:**

* Create: `logs/release_checkpoints/<UTC>-p1-complex-synthetic-lab/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-complex-synthetic-lab/checkpoint.md`

- [ ] **Step 1: Focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_scenario_generator.py tests/test_scenario_verifier.py tests/test_api_scenario_import.py tests/test_smoke_portable_helpers.py -q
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
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable-trace003.txt

cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-TRACE003-SMOKE > logs\release_checkpoints\latest-inputs\portable-smoke-trace003.txt 2>&1"
```

- [ ] **Step 4: Hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260701-TRACE003-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected: only `local.env.example`, smoke case removed, no LISTENING output.

- [ ] **Step 5: Checkpoint**

Create checkpoint with:

* conclusion `p1_complex_synthetic_lab_verified`;
* focused/full/frontend/build/runtime/smoke/hygiene evidence;
* trace-003 smoke keys;
* boundary statement: synthetic lab only, no LLM, no command execution, no remote collection, no confirmed compromise, no active-case pollution, no default redaction or approval gate;
* SHA256 for checkpoint JSON and Markdown.

---

## Self-Review

Spec coverage:

* trace-003 scenario: Tasks 1 and 2
* cross-type golden assertions: Task 3
* Workbench metadata/UI: Task 4
* portable smoke: Task 5
* docs/status/checkpoint: Tasks 6 and 7
* Initial Full-Access boundary: preserved in all tasks

Placeholder scan:

* No TBD / TODO placeholders are included.
* v1 explicitly avoids scenario editor, generic DSL, remote collection, and LLM behavior.

Type consistency:

* Scenario ID is `multi-hop-trace-003`.
* Checkpoint conclusion is `p1_complex_synthetic_lab_verified`.
* Smoke keys use `trace003_` prefix.
* Expected result label is `complex_cross_type_blocker`.
