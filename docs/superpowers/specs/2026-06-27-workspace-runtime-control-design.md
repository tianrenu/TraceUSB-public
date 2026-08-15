# Workspace Runtime Control Design

## Status

Approved direction: **方案 B: active case + Settings runtime view/control, with `cases_root` fixed to `TRACEUSB_HOME/cases`**.

This spec is based on:

- User approval on 2026-06-27.
- Claude external review in `logs/claude_reviews/20260627-next-p0-after-task-advancement-review.md`.
- Current repo inspection of `frontend/src/state/CaseContext.tsx`, `backend/app/api/settings.py`, `backend/app/core/paths.py`, and all API `resolve_runtime_paths()` call sites.

The implementation plan must follow this spec unless a later user decision changes it.

## Problem

TraceUSB P0 already has the core investigation loop: scenario import, log import, NAT Trace, Task advancement, AI Recommendations, AI Direct Command, Windows Quick Triage, Case Read APIs, and deterministic Progress Note artifact saving.

The remaining workflow gap is the operator entry context:

1. The UI starts with a hard-coded default case ID (`CASE-20260624-demo`).
2. Most pages already share `CaseContext`, but the active case is not restored from backend Settings.
3. Settings currently displays runtime state, but does not let the operator select and persist the active case.
4. `TRACEUSB_HOME` and `cases_root` path invariants must stay stable for portable evidence recovery.

This slice makes the selected case explicit, persistent, and visible in Settings while preserving the portable path model.

## Goals

1. Settings shows the current runtime context:
   - `TRACEUSB_HOME`
   - `cases_root`
   - MiniMax configured / not configured
   - administrator status
   - Agent Loop max steps
   - current `active_case_id`
   - available case list
2. The UI initializes `CaseContext.caseId` from backend Settings instead of always using the hard-coded default.
3. The user can choose an active case from existing cases in Settings.
4. The chosen active case is persisted under `TRACEUSB_HOME/config/`.
5. All pages continue using the shared `CaseContext` case ID.
6. `cases_root` remains exactly `TRACEUSB_HOME/cases`.
7. No API key, token, `.env` value, or secret is returned to the frontend.

## Non-Goals

This slice must not implement:

- Arbitrary external `cases_root` selection.
- Runtime switching of `TRACEUSB_HOME` while the backend process is running.
- Mounting cases outside `TRACEUSB_HOME/cases`.
- A generic settings editor.
- Writing or displaying `MiniMax_API_KEY`.
- Editing Agent Loop max steps.
- Multi-workspace concurrency.
- User authentication, roles, or permissions.
- Graph editing or report-generation features.
- Any command whitelist, redaction, or approval gate.

## Current Evidence

Current code already supports important pieces:

- `RuntimePaths.cases_root` is computed as `traceusb_home / "cases"` in `backend/app/core/paths.py`.
- `resolve_runtime_paths()` is centralized in `backend/app/api/settings.py` and used by the business API routers.
- `GET /api/cases` exists and returns case IDs from the current `cases_root`.
- `CaseProvider` already wraps the whole React app in `frontend/src/App.tsx`.
- Dashboard, Scenario Import, Log Import, Case Graph, NAT Trace, Command Center, AI Recommendations, and AI Progress already consume `useCaseContext()` or set the shared case after actions.

Important correction to Claude's broad recommendation:

- Claude proposed switching the entire `TRACEUSB_HOME`.
- The approved P0 slice does **not** switch `TRACEUSB_HOME` at runtime. The launcher/environment remains the authority for `TRACEUSB_HOME`.
- This slice persists only `active_case_id` and exposes runtime context in Settings.

## Backend Design

### Runtime Settings File

Add a small service, recommended path:

`backend/app/services/runtime_settings.py`

It manages a JSON file:

`TRACEUSB_HOME/config/runtime_settings.json`

P0 schema:

```json
{
  "active_case_id": "CASE-20260624-demo",
  "recent_case_ids": ["CASE-20260624-demo"]
}
```

Rules:

- Missing file is valid and means no persisted active case.
- Invalid JSON should not crash Settings; return a warning and fall back to default selection.
- The file must never contain secrets.
- `recent_case_ids` keeps at most 5 IDs.
- A persisted `active_case_id` is valid only if the case exists under the current `TRACEUSB_HOME/cases`.
- If the persisted case no longer exists, Settings should fall back to the first available case, then to the default demo case ID if no case exists.

### Runtime Context Resolution

Do not change `RuntimePaths` semantics:

```text
traceusb_home = launcher/env/cwd resolved root
cases_root = traceusb_home / "cases"
config_dir = traceusb_home / "config"
logs_dir = traceusb_home / "logs"
```

`resolve_runtime_paths()` remains the authority for runtime root detection.

### Settings API

Extend `GET /api/settings`.

Response shape:

```json
{
  "minimax": {
    "configured": true,
    "base_url": "https://api.minimaxi.com/anthropic",
    "model": "MiniMax-M3"
  },
  "traceusb_home_abs": "D:\\Projects\\TraceUSB",
  "cases_root_abs": "D:\\Projects\\TraceUSB\\cases",
  "default_cases_root_abs": "D:\\Projects\\TraceUSB\\cases",
  "admin": {
    "is_admin": false
  },
  "agent_loop_max_steps": 10,
  "active_case_id": "CASE-20260624-demo",
  "available_cases": [
    {
      "case_id": "CASE-20260624-demo",
      "name": "Multi-Hop Trace Demo",
      "customer_name": "Synthetic Lab",
      "status": "active"
    }
  ],
  "recent_case_ids": ["CASE-20260624-demo"],
  "warnings": []
}
```

Compatibility:

- Keep `default_cases_root_abs` for existing frontend/tests.
- Add `cases_root_abs` as the clearer name going forward.
- Do not remove existing fields.

### Active Case API

Add:

`PUT /api/settings/active-case`

Request:

```json
{
  "case_id": "CASE-20260624-demo"
}
```

Behavior:

- Trim and validate `case_id` with the same rules used for cases.
- Case must exist under current `cases_root`.
- Persist `active_case_id` to `config/runtime_settings.json`.
- Update `recent_case_ids`.
- Return the same runtime settings shape as `GET /api/settings`.
- Do not add a new global settings audit system in this slice. Per-case audit remains for investigation actions; active case selection is UI context state.

Errors:

- Empty or invalid `case_id`: `400`.
- Case not found: `404`.
- Settings file write failure: `500` with a clear non-secret error.

### Default Case Behavior

When no persisted active case exists:

1. If `CASE-20260624-demo` exists, use it.
2. Else if any case exists, use the first case sorted by `case_id`.
3. Else return `active_case_id` as `CASE-20260624-demo` but mark it as not available through a warning.

This preserves the current frontend default while making the absence explicit.

## Frontend Design

### CaseContext

Extend `CaseContext` to support backend initialization:

- `caseId`
- `setCaseId`
- `latestProgressNote`
- `setLatestProgressNote`
- `caseContextLoading`
- `caseContextError`
- `refreshRuntimeSettings`
- optional `availableCases`

Startup:

1. On mount, call `GET /api/settings`.
2. If `active_case_id` is present, set it as `caseId`.
3. If the call fails, keep `DEFAULT_CASE_ID` and expose a warning state.

When `setCaseId(nextCaseId)` is called from pages:

- Keep immediate local update for responsiveness.
- Do not persist automatically in this slice.
- Only the Settings page calls `PUT /api/settings/active-case`.
- Other pages continue updating local `CaseContext` after successful actions, as they do today.
- A future slice may add automatic persistence after successful Scenario Import or Dashboard case load, but this slice keeps persistence explicit.

### Settings Page

Add a focused Active Case section:

- Current active case tag.
- Select/dropdown populated from `available_cases`.
- Save button: `保存 Active Case`.
- Refresh button remains.
- Show `TRACEUSB_HOME` and `cases_root` as copyable read-only paths.
- Show warning text if active case does not exist.

Do not add a free-form directory picker in this slice.

### Other Pages

All pages should continue using `useCaseContext()`:

- Dashboard can still change `caseId` after loading a typed case.
- Scenario Import sets `caseId` to the loaded case.
- NAT Trace, Case Graph, Command Center set `caseId` after successful operations.
- AI Recommendations and AI Progress read the shared `caseId`.

This slice does not remove all per-page `case_id` inputs. Those inputs are still useful for field workflows. The requirement is that after a successful page action, the shared active case is updated consistently.

## Data Flow

```text
Launcher/env
  -> resolve_runtime_paths()
  -> RuntimePaths(traceusb_home)
  -> Settings API reads config/runtime_settings.json
  -> frontend CaseProvider initializes active case
  -> pages use shared caseId
  -> Settings active case update persists runtime_settings.json
```

Path invariant:

```text
cases_root_abs == traceusb_home_abs + "/cases"
```

No evidence, command, report, or audit path may be written outside `TRACEUSB_HOME` because of this feature.

## Error Handling

Settings read:

- Missing `runtime_settings.json`: no error.
- Invalid JSON: return settings with warning, do not expose stack trace.
- Missing `cases/`: return empty `available_cases` and warning; do not create broad directories unless existing service patterns require it.

Active case update:

- Invalid case ID: 400.
- Missing case: 404.
- Write failure: 500, no secrets.

Frontend:

- Settings page displays warnings in Chinese UI + English security terms.
- Keep the workbench usable with default case if Settings cannot load.

## Tests

### Backend Unit Tests

Add tests for runtime settings service:

1. Missing settings file returns no persisted active case.
2. Persisting active case writes `config/runtime_settings.json`.
3. Invalid JSON returns warning and fallback.
4. `recent_case_ids` is deduplicated and capped at 5.

### Backend API Tests

Add or extend settings tests:

1. `GET /api/settings` returns existing fields plus `active_case_id`, `available_cases`, `recent_case_ids`, `cases_root_abs`.
2. `GET /api/settings` never returns `MiniMax_API_KEY` value.
3. `PUT /api/settings/active-case` persists an existing case and returns updated settings.
4. `PUT /api/settings/active-case` rejects unknown cases with 404.
5. `cases_root_abs` equals `TRACEUSB_HOME/cases`.

### Frontend Tests

The repo currently uses a lightweight Node test for UI state contracts. Extend that style or add a focused test that checks:

1. `CaseContext` has backend initialization hooks.
2. Settings page has Active Case controls.
3. No Settings source code displays or accepts `MiniMax_API_KEY` values.

If a proper React test stack is added later, this can move to component tests, but this slice should not expand into a frontend test framework migration.

### Build and Regression Verification

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Portable smoke should be updated only if the implementation changes response fields or startup behavior. At minimum, it should continue asserting settings home and cases root invariants.

## Documentation Updates

Implementation must sync:

- `docs/design/10_UI_WORKFLOW.md`
- `docs/design/17_TECH_STACK_AND_RUNTIME.md`
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- `docs/design/21_PORTABLE_PACKAGING.md` if smoke/settings behavior changes

Docs must state:

- P0 Settings persists active case.
- P0 does not allow arbitrary external `cases_root`.
- `cases_root` remains `TRACEUSB_HOME/cases`.
- MiniMax key remains read-only configured/not-configured status in UI.

## Acceptance Criteria

1. Fresh UI startup reads `GET /api/settings` and uses `active_case_id` when valid.
2. Settings shows current `TRACEUSB_HOME` and `cases_root`.
3. Settings allows selecting an existing active case and persists it.
4. Reloading the browser restores the persisted active case.
5. `GET /api/settings` includes `available_cases`.
6. `PUT /api/settings/active-case` rejects a missing case.
7. `cases_root_abs` always equals `TRACEUSB_HOME/cases`.
8. Existing case/evidence/command/report path behavior remains unchanged.
9. Backend tests pass.
10. Frontend UI-state test and build pass.

## Implementation Notes

- Prefer a small service boundary: runtime settings file parsing/writing should not live directly inside the API handler.
- Do not change `RuntimePaths` to support custom `cases_root`.
- Do not move existing case directories.
- Do not write settings to user home or registry; settings must stay under the portable `TRACEUSB_HOME/config`.
- Keep API responses backward-compatible where possible.

## Spec Self-Review Notes

- No open placeholders are intended.
- The scope is deliberately narrower than Claude's full `TRACEUSB_HOME` switching recommendation because the user approved the narrower方案 B.
- The design preserves Initial Full-Access Prototype command behavior and does not introduce command safety gates.
- The design does not leak API keys and does not store secrets.
