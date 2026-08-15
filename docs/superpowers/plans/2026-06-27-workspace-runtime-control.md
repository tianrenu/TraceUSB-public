# Workspace Runtime Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist and restore the operator's active case from Settings while keeping `cases_root` fixed at `TRACEUSB_HOME/cases`.

**Architecture:** Add a small backend runtime settings service that stores only non-secret UI context in `TRACEUSB_HOME/config/runtime_settings.json`. Extend Settings API to compose runtime paths, available cases, persisted active case, and MiniMax status, then initialize React `CaseContext` from that response. Only Settings persists active case changes; investigation pages keep their existing local shared-case updates after successful actions.

**Tech Stack:** Python 3.11, FastAPI, Pydantic, SQLite-backed case workspaces, pytest, React, Vite, TypeScript, Ant Design.

---

## Git / Checkpoint Note

Current workspace `D:\Projects\TraceUSB` is not a Git repository. Replace commit steps with checkpoints:

```powershell
git rev-parse --show-toplevel
# Expected in current workspace: fatal: not a git repository
```

At each checkpoint, report changed files and verification output. Do not run destructive cleanup against `cases/`, `dist/`, `frontend/node_modules/`, or generated cache folders.

## File Structure

Create:

- `backend/app/services/runtime_settings.py`: read, validate, select, and persist non-secret runtime UI settings under `TRACEUSB_HOME/config/`.
- `backend/tests/test_runtime_settings.py`: unit tests for missing, invalid, persisted, fallback, and recent-case behavior.
- `backend/tests/test_api_runtime_settings.py`: API tests for extended Settings response and active-case persistence.

Modify:

- `backend/app/api/settings.py`: keep `resolve_runtime_paths()` as root authority, extend `GET /api/settings`, and add `PUT /api/settings/active-case`.
- `frontend/src/api/client.ts`: add runtime settings fields and `setActiveCase()`.
- `frontend/src/state/CaseContext.tsx`: initialize shared `caseId` from backend Settings and expose loading/error/runtime refresh state.
- `frontend/src/pages/Settings.tsx`: show runtime paths, available cases, active-case selector, warnings, and read-only MiniMax status.
- `frontend/src/pages/__tests__/ui-state.test.mjs`: add source-contract tests for active-case runtime state.
- `frontend/src/styles.css`: add a stable width constraint for the Settings Active Case selector.
- `scripts/smoke_portable.py`: assert Settings path invariants and active-case persistence in portable smoke.
- `docs/design/10_UI_WORKFLOW.md`: sync Settings active-case behavior.
- `docs/design/17_TECH_STACK_AND_RUNTIME.md`: sync fixed `TRACEUSB_HOME/cases` P0 behavior and active-case persistence.
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`: document extended Settings shape and active-case endpoint.
- `docs/design/21_PORTABLE_PACKAGING.md`: document portable runtime settings file and smoke invariant.

Do not modify:

- `RuntimePaths.cases_root` semantics in `backend/app/core/paths.py`.
- Any command whitelist, redaction, approval gate, or MiniMax secret display behavior.
- Existing per-page successful-action `setCaseId()` behavior outside changes needed for shared context typing.

### Task 1: Runtime Settings Service

**Files:**
- Create: `backend/app/services/runtime_settings.py`
- Create: `backend/tests/test_runtime_settings.py`

- [ ] **Step 1: Write failing unit tests**

Create `backend/tests/test_runtime_settings.py`:

```python
import json

from app.services.runtime_settings import (
    DEFAULT_ACTIVE_CASE_ID,
    RuntimeSettingsState,
    choose_active_case,
    read_runtime_settings,
    runtime_settings_path,
    write_runtime_settings,
)


def test_missing_runtime_settings_returns_empty_state(tmp_path):
    state = read_runtime_settings(tmp_path / "config")

    assert state == RuntimeSettingsState(
        active_case_id=None,
        recent_case_ids=[],
        warnings=[],
    )


def test_write_runtime_settings_persists_non_secret_json(tmp_path):
    config_dir = tmp_path / "config"

    state = write_runtime_settings(
        config_dir,
        active_case_id="CASE-20260627-alpha",
        recent_case_ids=[
            "CASE-20260627-beta",
            "CASE-20260627-alpha",
            "CASE-20260627-gamma",
        ],
    )

    settings_file = runtime_settings_path(config_dir)
    payload = json.loads(settings_file.read_text(encoding="utf-8"))
    assert payload == {
        "active_case_id": "CASE-20260627-alpha",
        "recent_case_ids": [
            "CASE-20260627-alpha",
            "CASE-20260627-beta",
            "CASE-20260627-gamma",
        ],
    }
    assert state.active_case_id == "CASE-20260627-alpha"
    assert state.recent_case_ids == [
        "CASE-20260627-alpha",
        "CASE-20260627-beta",
        "CASE-20260627-gamma",
    ]


def test_invalid_runtime_settings_json_returns_warning(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    runtime_settings_path(config_dir).write_text("{invalid-json", encoding="utf-8")

    state = read_runtime_settings(config_dir)

    assert state.active_case_id is None
    assert state.recent_case_ids == []
    assert state.warnings == ["runtime_settings.json is invalid; using fallback active case."]


def test_choose_active_case_prefers_existing_persisted_case():
    selected = choose_active_case(
        persisted=RuntimeSettingsState(
            active_case_id="CASE-20260627-beta",
            recent_case_ids=["CASE-20260627-beta"],
            warnings=[],
        ),
        available_case_ids=["CASE-20260627-alpha", "CASE-20260627-beta"],
    )

    assert selected.active_case_id == "CASE-20260627-beta"
    assert selected.recent_case_ids == ["CASE-20260627-beta"]
    assert selected.warnings == []


def test_choose_active_case_falls_back_to_demo_then_sorted_first_then_default():
    demo = choose_active_case(
        persisted=RuntimeSettingsState(None, [], []),
        available_case_ids=["CASE-20260627-alpha", DEFAULT_ACTIVE_CASE_ID],
    )
    first = choose_active_case(
        persisted=RuntimeSettingsState(None, [], []),
        available_case_ids=["CASE-20260627-zulu", "CASE-20260627-alpha"],
    )
    empty = choose_active_case(
        persisted=RuntimeSettingsState(None, [], []),
        available_case_ids=[],
    )

    assert demo.active_case_id == DEFAULT_ACTIVE_CASE_ID
    assert first.active_case_id == "CASE-20260627-alpha"
    assert empty.active_case_id == DEFAULT_ACTIVE_CASE_ID
    assert empty.warnings == [
        "No readable case exists under TRACEUSB_HOME/cases; using default active case id."
    ]


def test_choose_active_case_warns_when_persisted_case_is_missing():
    selected = choose_active_case(
        persisted=RuntimeSettingsState(
            active_case_id="CASE-20260627-missing",
            recent_case_ids=["CASE-20260627-missing", "CASE-20260627-alpha"],
            warnings=[],
        ),
        available_case_ids=["CASE-20260627-alpha"],
    )

    assert selected.active_case_id == "CASE-20260627-alpha"
    assert selected.recent_case_ids == ["CASE-20260627-alpha"]
    assert selected.warnings == [
        "Persisted active_case_id CASE-20260627-missing is not available under current TRACEUSB_HOME."
    ]


def test_recent_case_ids_are_deduplicated_and_capped(tmp_path):
    state = write_runtime_settings(
        tmp_path / "config",
        active_case_id="CASE-20260627-006",
        recent_case_ids=[
            "CASE-20260627-001",
            "CASE-20260627-002",
            "CASE-20260627-003",
            "CASE-20260627-004",
            "CASE-20260627-005",
            "CASE-20260627-006",
            "CASE-20260627-002",
        ],
    )

    assert state.recent_case_ids == [
        "CASE-20260627-006",
        "CASE-20260627-001",
        "CASE-20260627-002",
        "CASE-20260627-003",
        "CASE-20260627-004",
    ]
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_runtime_settings.py -q
Pop-Location
```

Expected: FAIL because `app.services.runtime_settings` does not exist.

- [ ] **Step 3: Implement the service**

Create `backend/app/services/runtime_settings.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


DEFAULT_ACTIVE_CASE_ID = "CASE-20260624-demo"
RUNTIME_SETTINGS_FILENAME = "runtime_settings.json"
RECENT_CASE_LIMIT = 5


@dataclass(frozen=True)
class RuntimeSettingsState:
    active_case_id: str | None
    recent_case_ids: list[str]
    warnings: list[str]


def runtime_settings_path(config_dir: str | Path) -> Path:
    return Path(config_dir) / RUNTIME_SETTINGS_FILENAME


def read_runtime_settings(config_dir: str | Path) -> RuntimeSettingsState:
    settings_file = runtime_settings_path(config_dir)
    if not settings_file.is_file():
        return RuntimeSettingsState(active_case_id=None, recent_case_ids=[], warnings=[])

    try:
        payload = json.loads(settings_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return RuntimeSettingsState(
            active_case_id=None,
            recent_case_ids=[],
            warnings=["runtime_settings.json is invalid; using fallback active case."],
        )

    if not isinstance(payload, dict):
        return RuntimeSettingsState(
            active_case_id=None,
            recent_case_ids=[],
            warnings=["runtime_settings.json must be a JSON object; using fallback active case."],
        )

    active_case_id = payload.get("active_case_id")
    if not isinstance(active_case_id, str) or not active_case_id.strip():
        active_case_id = None
    else:
        active_case_id = active_case_id.strip()

    recent_case_ids = payload.get("recent_case_ids")
    if not isinstance(recent_case_ids, list):
        recent_case_ids = []

    return RuntimeSettingsState(
        active_case_id=active_case_id,
        recent_case_ids=_normalize_recent_case_ids(None, recent_case_ids),
        warnings=[],
    )


def write_runtime_settings(
    config_dir: str | Path,
    *,
    active_case_id: str,
    recent_case_ids: list[str],
) -> RuntimeSettingsState:
    normalized_active_case_id = active_case_id.strip()
    normalized_recent_case_ids = _normalize_recent_case_ids(
        normalized_active_case_id,
        recent_case_ids,
    )
    payload = {
        "active_case_id": normalized_active_case_id,
        "recent_case_ids": normalized_recent_case_ids,
    }
    settings_file = runtime_settings_path(config_dir)
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return RuntimeSettingsState(
        active_case_id=normalized_active_case_id,
        recent_case_ids=normalized_recent_case_ids,
        warnings=[],
    )


def choose_active_case(
    *,
    persisted: RuntimeSettingsState,
    available_case_ids: list[str],
) -> RuntimeSettingsState:
    available_set = set(available_case_ids)
    sorted_available_case_ids = sorted(available_set)
    warnings = list(persisted.warnings)

    if persisted.active_case_id and persisted.active_case_id in available_set:
        selected_case_id = persisted.active_case_id
    elif DEFAULT_ACTIVE_CASE_ID in available_set:
        selected_case_id = DEFAULT_ACTIVE_CASE_ID
        if persisted.active_case_id:
            warnings.append(
                f"Persisted active_case_id {persisted.active_case_id} is not available under current TRACEUSB_HOME."
            )
    elif sorted_available_case_ids:
        selected_case_id = sorted_available_case_ids[0]
        if persisted.active_case_id:
            warnings.append(
                f"Persisted active_case_id {persisted.active_case_id} is not available under current TRACEUSB_HOME."
            )
    else:
        selected_case_id = DEFAULT_ACTIVE_CASE_ID
        warnings.append(
            "No readable case exists under TRACEUSB_HOME/cases; using default active case id."
        )

    return RuntimeSettingsState(
        active_case_id=selected_case_id,
        recent_case_ids=[
            case_id
            for case_id in _normalize_recent_case_ids(
                selected_case_id,
                persisted.recent_case_ids,
            )
            if not available_set or case_id in available_set
        ][:RECENT_CASE_LIMIT],
        warnings=warnings,
    )


def _normalize_recent_case_ids(
    active_case_id: str | None,
    recent_case_ids: list[Any],
) -> list[str]:
    normalized: list[str] = []
    candidates: list[Any] = []
    if active_case_id:
        candidates.append(active_case_id)
    candidates.extend(recent_case_ids)

    for value in candidates:
        if not isinstance(value, str):
            continue
        case_id = value.strip()
        if not case_id or case_id in normalized:
            continue
        normalized.append(case_id)
        if len(normalized) >= RECENT_CASE_LIMIT:
            break
    return normalized
```

- [ ] **Step 4: Run targeted unit tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_runtime_settings.py -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Checkpoint**

Report:

```text
Changed:
backend/app/services/runtime_settings.py
backend/tests/test_runtime_settings.py

Verification:
python -m pytest tests/test_runtime_settings.py -q
```

### Task 2: Settings API And Active Case Persistence

**Files:**
- Modify: `backend/app/api/settings.py`
- Create: `backend/tests/test_api_runtime_settings.py`

- [ ] **Step 1: Write failing API tests**

Create `backend/tests/test_api_runtime_settings.py`:

```python
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


def _create_case(client: TestClient, case_id: str, name: str | None = None) -> None:
    response = client.post(
        "/api/cases",
        json={
            "case_id": case_id,
            "name": name or case_id,
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200


def test_settings_returns_runtime_context_and_available_cases(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260624-demo", "Demo Case")
    _create_case(client, "CASE-20260627-alpha", "Alpha Case")

    response = client.get("/api/settings")

    assert response.status_code == 200
    payload = response.json()
    assert payload["traceusb_home_abs"] == str(tmp_path.resolve())
    assert payload["cases_root_abs"] == str((tmp_path / "cases").resolve())
    assert payload["default_cases_root_abs"] == str((tmp_path / "cases").resolve())
    assert payload["active_case_id"] == "CASE-20260624-demo"
    assert [case["case_id"] for case in payload["available_cases"]] == [
        "CASE-20260624-demo",
        "CASE-20260627-alpha",
    ]
    assert payload["recent_case_ids"] == ["CASE-20260624-demo"]
    assert payload["warnings"] == []


def test_settings_falls_back_to_first_case_when_demo_is_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260627-zulu")
    _create_case(client, "CASE-20260627-alpha")

    response = client.get("/api/settings")

    assert response.status_code == 200
    assert response.json()["active_case_id"] == "CASE-20260627-alpha"


def test_settings_never_returns_minimax_api_key_value_or_name(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    _create_case(client, "CASE-20260624-demo")

    response = client.get("/api/settings")

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text


def test_put_active_case_persists_existing_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260624-demo")
    _create_case(client, "CASE-20260627-active")

    response = client.put(
        "/api/settings/active-case",
        json={"case_id": " CASE-20260627-active "},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["active_case_id"] == "CASE-20260627-active"
    assert payload["recent_case_ids"][0] == "CASE-20260627-active"
    settings_file = tmp_path / "config" / "runtime_settings.json"
    assert settings_file.is_file()
    assert "CASE-20260627-active" in settings_file.read_text(encoding="utf-8")

    restored = client.get("/api/settings")
    assert restored.status_code == 200
    assert restored.json()["active_case_id"] == "CASE-20260627-active"


def test_put_active_case_rejects_unknown_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260624-demo")

    response = client.put(
        "/api/settings/active-case",
        json={"case_id": "CASE-20260627-missing"},
    )

    assert response.status_code == 404
    assert "not found" in response.json()["detail"]


def test_put_active_case_rejects_invalid_case_id(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    response = TestClient(app).put(
        "/api/settings/active-case",
        json={"case_id": "../outside"},
    )

    assert response.status_code == 400
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_runtime_settings.py -q
Pop-Location
```

Expected: FAIL because the Settings response does not include the new fields and the `PUT` endpoint does not exist.

- [ ] **Step 3: Extend Settings API**

Replace `backend/app/api/settings.py` with:

```python
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.config import get_minimax_status
from app.core.paths import RuntimePaths
from app.services.case_read import list_cases
from app.services.cases import safe_case_dir, validate_case_id
from app.services.runtime_settings import (
    choose_active_case,
    read_runtime_settings,
    write_runtime_settings,
)


router = APIRouter(prefix="/api", tags=["settings"])


class ActiveCaseRequest(BaseModel):
    case_id: str


def resolve_runtime_paths() -> RuntimePaths:
    configured_home = os.environ.get("TRACEUSB_HOME")
    if configured_home:
        return RuntimePaths.from_home(configured_home)

    cwd = Path.cwd().resolve()
    if cwd.name.lower() == "backend" and (cwd / "app").is_dir():
        return RuntimePaths.from_home(cwd.parent)
    return RuntimePaths.from_home(cwd)


@router.get("/settings")
def get_settings():
    runtime = resolve_runtime_paths()
    return _settings_response(runtime)


@router.put("/settings/active-case")
def update_active_case(request: ActiveCaseRequest):
    runtime = resolve_runtime_paths()
    case_id = request.case_id.strip()
    try:
        validate_case_id(case_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    available_cases = list_cases(runtime)
    available_case_ids = {case["case_id"] for case in available_cases}
    if case_id not in available_case_ids:
        raise HTTPException(status_code=404, detail=f"Case not found: {case_id}")

    try:
        safe_case_dir(runtime, case_id)
        persisted = read_runtime_settings(runtime.config_dir)
        write_runtime_settings(
            runtime.config_dir,
            active_case_id=case_id,
            recent_case_ids=persisted.recent_case_ids,
        )
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to write runtime settings: {exc}",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _settings_response(runtime, available_cases=available_cases)


def _settings_response(
    runtime: RuntimePaths,
    *,
    available_cases: list[dict] | None = None,
) -> dict:
    cases = list_cases(runtime) if available_cases is None else available_cases
    persisted = read_runtime_settings(runtime.config_dir)
    selected = choose_active_case(
        persisted=persisted,
        available_case_ids=[case["case_id"] for case in cases],
    )
    cases_root_abs = str(runtime.cases_root.resolve())
    return {
        "minimax": get_minimax_status(config_dir=runtime.config_dir),
        "traceusb_home_abs": str(runtime.traceusb_home),
        "cases_root_abs": cases_root_abs,
        "default_cases_root_abs": cases_root_abs,
        "admin": {
            "is_admin": _is_admin(),
        },
        "agent_loop_max_steps": 10,
        "active_case_id": selected.active_case_id,
        "available_cases": cases,
        "recent_case_ids": selected.recent_case_ids,
        "warnings": selected.warnings,
    }


def _is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False
```

- [ ] **Step 4: Run API tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_runtime_settings.py tests/test_api_runtime_settings.py tests/test_api_p0.py::test_settings_reports_minimax_configured_without_exposing_key tests/test_api_p0.py::test_settings_uses_traceusb_home_environment_path -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Checkpoint**

Report:

```text
Changed:
backend/app/api/settings.py
backend/tests/test_api_runtime_settings.py

Verification:
python -m pytest tests/test_runtime_settings.py tests/test_api_runtime_settings.py tests/test_api_p0.py::test_settings_reports_minimax_configured_without_exposing_key tests/test_api_p0.py::test_settings_uses_traceusb_home_environment_path -q
```

### Task 3: Frontend API Client And CaseContext Initialization

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/state/CaseContext.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Modify `frontend/src/pages/__tests__/ui-state.test.mjs` so the top helper block becomes:

```js
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const testDir = dirname(fileURLToPath(import.meta.url));
const pagesDir = join(testDir, "..");
const srcDir = join(testDir, "..", "..");

function readPageSource(fileName) {
  return readFileSync(join(pagesDir, fileName), "utf8");
}

function readSource(relativePath) {
  return readFileSync(join(srcDir, relativePath), "utf8");
}
```

Append these tests:

```js
test("API client exposes runtime Settings active-case contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /active_case_id:\s*string/);
  assert.match(source, /available_cases:\s*RuntimeAvailableCase\[\]/);
  assert.match(source, /recent_case_ids:\s*string\[\]/);
  assert.match(source, /warnings:\s*string\[\]/);
  assert.match(source, /cases_root_abs:\s*string/);
  assert.match(source, /export async function setActiveCase/);
  assert.match(source, /method:\s*"PUT"/);
  assert.match(source, /\/api\/settings\/active-case/);
});

test("CaseContext initializes shared case from backend Settings", () => {
  const source = readSource("state/CaseContext.tsx");

  assert.match(source, /getSettings/);
  assert.match(source, /caseContextLoading/);
  assert.match(source, /caseContextError/);
  assert.match(source, /refreshRuntimeSettings/);
  assert.match(source, /availableCases/);
  assert.match(source, /payload\.active_case_id/);
  assert.match(source, /setCaseIdState\(payload\.active_case_id\)/);
});
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL because `client.ts` and `CaseContext.tsx` do not expose the new runtime contract.

- [ ] **Step 3: Extend API client types and function**

In `frontend/src/api/client.ts`, add this interface near `MiniMaxSettings`:

```ts
export interface RuntimeAvailableCase {
  case_id: string;
  name: string;
  customer_name: string;
  status: string;
  case_dir_abs?: string;
  case_dir_rel?: string;
  created_at?: string;
  updated_at?: string;
}
```

Replace `RuntimeSettings` with:

```ts
export interface RuntimeSettings {
  minimax: MiniMaxSettings;
  traceusb_home_abs: string;
  cases_root_abs: string;
  default_cases_root_abs: string;
  admin: {
    is_admin: boolean;
  };
  agent_loop_max_steps: number;
  active_case_id: string;
  available_cases: RuntimeAvailableCase[];
  recent_case_ids: string[];
  warnings: string[];
}
```

After `getSettings()`, add:

```ts
export async function setActiveCase(caseId: string): Promise<RuntimeSettings> {
  const response = await fetch("/api/settings/active-case", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ case_id: caseId })
  });
  return readJsonOrThrow<RuntimeSettings>(response, "active case");
}
```

- [ ] **Step 4: Replace CaseContext with backend initialization**

Replace `frontend/src/state/CaseContext.tsx` with:

```tsx
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode
} from "react";
import { getSettings, type RuntimeAvailableCase } from "../api/client";

export const DEFAULT_CASE_ID = "CASE-20260624-demo";

interface CaseContextValue {
  caseId: string;
  setCaseId: (caseId: string) => void;
  latestProgressNote: string;
  setLatestProgressNote: (markdown: string) => void;
  caseContextLoading: boolean;
  caseContextError: string | null;
  availableCases: RuntimeAvailableCase[];
  refreshRuntimeSettings: () => Promise<void>;
}

const CaseContext = createContext<CaseContextValue | null>(null);

export function CaseProvider({ children }: { children: ReactNode }) {
  const [caseId, setCaseIdState] = useState(DEFAULT_CASE_ID);
  const [latestProgressNote, setLatestProgressNote] = useState("");
  const [caseContextLoading, setCaseContextLoading] = useState(true);
  const [caseContextError, setCaseContextError] = useState<string | null>(null);
  const [availableCases, setAvailableCases] = useState<RuntimeAvailableCase[]>([]);

  const setCaseId = useCallback((nextCaseId: string) => {
    const normalizedCaseId = nextCaseId.trim();
    if (normalizedCaseId) {
      setCaseIdState(normalizedCaseId);
    }
  }, []);

  const refreshRuntimeSettings = useCallback(async () => {
    setCaseContextLoading(true);
    setCaseContextError(null);
    try {
      const payload = await getSettings();
      setAvailableCases(payload.available_cases ?? []);
      if (payload.active_case_id) {
        setCaseIdState(payload.active_case_id);
      }
    } catch (currentError) {
      setCaseContextError(
        currentError instanceof Error
          ? currentError.message
          : "settings request failed"
      );
    } finally {
      setCaseContextLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshRuntimeSettings();
  }, [refreshRuntimeSettings]);

  const value = useMemo<CaseContextValue>(
    () => ({
      caseId,
      setCaseId,
      latestProgressNote,
      setLatestProgressNote,
      caseContextLoading,
      caseContextError,
      availableCases,
      refreshRuntimeSettings
    }),
    [
      availableCases,
      caseContextError,
      caseContextLoading,
      caseId,
      latestProgressNote,
      refreshRuntimeSettings,
      setCaseId
    ]
  );

  return <CaseContext.Provider value={value}>{children}</CaseContext.Provider>;
}

export function useCaseContext(): CaseContextValue {
  const context = useContext(CaseContext);
  if (context === null) {
    throw new Error("useCaseContext must be used inside CaseProvider.");
  }
  return context;
}
```

- [ ] **Step 5: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: PASS. The build may still print the existing Vite chunk-size warning; that warning is not a failure.

- [ ] **Step 6: Checkpoint**

Report:

```text
Changed:
frontend/src/api/client.ts
frontend/src/state/CaseContext.tsx
frontend/src/pages/__tests__/ui-state.test.mjs

Verification:
npm run test:ui-state
npm run build
```

### Task 4: Settings Active Case UI

**Files:**
- Modify: `frontend/src/pages/Settings.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
- Modify: `frontend/src/styles.css`

- [ ] **Step 1: Add failing Settings source-contract tests**

Append to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```js
test("Settings page exposes Active Case controls without secret input", () => {
  const source = readPageSource("Settings.tsx");

  assert.match(source, /useCaseContext/);
  assert.match(source, /setActiveCase/);
  assert.match(source, /保存 Active Case/);
  assert.match(source, /available_cases/);
  assert.match(source, /<Select/);
  assert.doesNotMatch(source, /MiniMax_API_KEY/);
  assert.doesNotMatch(source, /name=["']minimax/i);
});
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL because Settings has no active-case selector yet.

- [ ] **Step 3: Replace Settings page**

Replace `frontend/src/pages/Settings.tsx` with:

```tsx
import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Descriptions,
  Result,
  Select,
  Skeleton,
  Space,
  Tag,
  Typography,
  message
} from "antd";
import { ReloadOutlined, SaveOutlined } from "@ant-design/icons";
import {
  getSettings,
  setActiveCase,
  type RuntimeSettings
} from "../api/client";
import { useCaseContext } from "../state/CaseContext";

function Settings() {
  const { caseId, setCaseId, refreshRuntimeSettings } = useCaseContext();
  const [settings, setSettings] = useState<RuntimeSettings | null>(null);
  const [selectedCaseId, setSelectedCaseId] = useState(caseId);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSettings = async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await getSettings();
      setSettings(payload);
      setSelectedCaseId(payload.active_case_id || caseId);
      if (payload.active_case_id) {
        setCaseId(payload.active_case_id);
      }
    } catch (currentError) {
      setError(
        currentError instanceof Error
          ? currentError.message
          : "settings request failed"
      );
    } finally {
      setLoading(false);
    }
  };

  const saveActiveCase = async () => {
    setSaving(true);
    try {
      const payload = await setActiveCase(selectedCaseId);
      setSettings(payload);
      setSelectedCaseId(payload.active_case_id);
      setCaseId(payload.active_case_id);
      await refreshRuntimeSettings();
      message.success("Active Case 已保存");
    } catch (currentError) {
      message.error(
        currentError instanceof Error
          ? currentError.message
          : "保存 Active Case 失败"
      );
    } finally {
      setSaving(false);
    }
  };

  useEffect(() => {
    void loadSettings();
  }, []);

  const activeCaseMissing =
    settings !== null &&
    !settings.available_cases.some((item) => item.case_id === settings.active_case_id);
  const casesRoot = settings?.cases_root_abs ?? settings?.default_cases_root_abs ?? "";

  return (
    <section className="page-section" id="settings">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>Settings</Typography.Title>
          <Typography.Text type="secondary">
            运行环境、Active Case、MiniMax 配置状态与 Agent Loop 参数
          </Typography.Text>
        </div>
        <Button icon={<ReloadOutlined />} onClick={loadSettings}>
          刷新
        </Button>
      </div>

      {loading ? (
        <div className="panel">
          <Skeleton active paragraph={{ rows: 5 }} />
        </div>
      ) : error ? (
        <Result
          status="warning"
          title="无法读取 Settings"
          subTitle={error}
          extra={
            <Button type="primary" onClick={loadSettings}>
              重试
            </Button>
          }
        />
      ) : settings ? (
        <div className="panel">
          {!settings.admin.is_admin && (
            <Alert
              type="warning"
              showIcon
              message="当前为普通权限"
              description="部分 Windows Quick Triage 和高权限 Command 能力可能受限，建议以管理员权限重启。"
              className="settings-alert"
            />
          )}

          {settings.warnings.map((warning) => (
            <Alert
              key={warning}
              type="warning"
              showIcon
              message="Runtime Warning"
              description={warning}
              className="settings-alert"
            />
          ))}

          {activeCaseMissing && (
            <Alert
              type="warning"
              showIcon
              message="Active Case 不在当前案件列表中"
              description="请先导入样例或创建案件，再保存新的 Active Case。"
              className="settings-alert"
            />
          )}

          <Descriptions bordered column={1} size="middle">
            <Descriptions.Item label="Active Case">
              <Space wrap>
                <Tag color="blue">{settings.active_case_id}</Tag>
                <Select
                  value={selectedCaseId}
                  className="settings-case-select"
                  onChange={setSelectedCaseId}
                  options={settings.available_cases.map((item) => ({
                    value: item.case_id,
                    label: `${item.case_id} · ${item.name || "未命名案件"}`
                  }))}
                  placeholder="选择现有 Case"
                />
                <Button
                  type="primary"
                  icon={<SaveOutlined />}
                  loading={saving}
                  disabled={!selectedCaseId}
                  onClick={() => void saveActiveCase()}
                >
                  保存 Active Case
                </Button>
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="MiniMax">
              <Space>
                <Tag color={settings.minimax.configured ? "green" : "red"}>
                  {settings.minimax.configured ? "已配置" : "未配置"}
                </Tag>
                <Typography.Text type="secondary">
                  仅显示配置状态，不显示密钥明文
                </Typography.Text>
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="TRACEUSB_HOME">
              <Typography.Text copyable>{settings.traceusb_home_abs}</Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label="Cases 目录">
              <Typography.Text copyable>{casesRoot}</Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label="管理员状态">
              <Tag color={settings.admin.is_admin ? "green" : "orange"}>
                {settings.admin.is_admin ? "管理员权限" : "普通权限"}
              </Tag>
            </Descriptions.Item>
            <Descriptions.Item label="Agent Loop 最大步数">
              {settings.agent_loop_max_steps}
            </Descriptions.Item>
            <Descriptions.Item label="Recent Cases">
              <Space wrap>
                {settings.recent_case_ids.map((recentCaseId) => (
                  <Tag key={recentCaseId}>{recentCaseId}</Tag>
                ))}
              </Space>
            </Descriptions.Item>
          </Descriptions>
        </div>
      ) : null}
    </section>
  );
}

export default Settings;
```

- [ ] **Step 4: Add stable width for the selector**

Add this CSS to `frontend/src/styles.css` near the existing `.settings-alert` rule:

```css
.settings-case-select {
  min-width: 320px;
  max-width: 100%;
}
```

- [ ] **Step 5: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: PASS.

- [ ] **Step 6: Checkpoint**

Report:

```text
Changed:
frontend/src/pages/Settings.tsx
frontend/src/pages/__tests__/ui-state.test.mjs
frontend/src/styles.css

Verification:
npm run test:ui-state
npm run build
```

### Task 5: Portable Smoke And Documentation Sync

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/17_TECH_STACK_AND_RUNTIME.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`

- [ ] **Step 1: Extend portable smoke for Settings invariants**

In `scripts/smoke_portable.py`, after the scenario load request and before downstream API calls that use the smoke case, add:

```python
        active_case_status, _, active_case_body = request(
            "PUT",
            f"{BASE_URL}/api/settings/active-case",
            {"case_id": args.case_id},
        )
```

Near existing JSON parsing for `settings` and `scenario`, add:

```python
        active_case_settings = json.loads(active_case_body.decode("utf-8"))
```

Near existing settings path checks, add:

```python
        settings_cases_root_matches = (
            Path(settings["cases_root_abs"]).resolve() == cases_root
            and Path(settings["default_cases_root_abs"]).resolve() == cases_root
        )
        active_case_persisted = (
            active_case_settings["active_case_id"] == args.case_id
            and args.case_id in active_case_settings["recent_case_ids"]
        )
        runtime_settings_file_exists = (home / "config" / "runtime_settings.json").is_file()
```

In the `checks` dictionary, add:

```python
            "settings_cases_root": settings["cases_root_abs"],
            "settings_cases_root_matches": settings_cases_root_matches,
            "settings_active_case_id": settings["active_case_id"],
            "settings_available_cases_count": len(settings["available_cases"]),
            "active_case_status": active_case_status,
            "active_case_persisted": active_case_persisted,
            "runtime_settings_file_exists": runtime_settings_file_exists,
```

In the HTTP status failure condition, add:

```python
            or active_case_status != 200
```

In the semantic failure condition near `not settings_home_matches`, add:

```python
            or not settings_cases_root_matches
            or not active_case_persisted
            or not runtime_settings_file_exists
```

- [ ] **Step 2: Sync UI workflow doc**

In `docs/design/10_UI_WORKFLOW.md`, update Settings section to state:

```markdown
P0 Settings 已实现 Active Case 选择与持久化：页面展示当前 `TRACEUSB_HOME`、固定 `cases_root`、MiniMax 配置状态、管理员权限、Agent Loop 最大步数、当前 `active_case_id` 和可用案件列表。用户只能从现有案件中选择 Active Case 并保存到 `TRACEUSB_HOME/config/runtime_settings.json`；P0 不提供任意外部 `cases_root` 选择器。
```

- [ ] **Step 3: Sync tech stack and runtime doc**

In `docs/design/17_TECH_STACK_AND_RUNTIME.md`, revise the workspace strategy section so P0 behavior is explicit:

```markdown
P0 当前固定案件根目录为 `TRACEUSB_HOME/cases`。Settings 可选择并持久化当前 `active_case_id`，但不在运行时切换 `TRACEUSB_HOME`，也不挂载 `TRACEUSB_HOME` 外部的 cases_root。后续产品化阶段若重新引入外部工作区选择，需要单独设计路径迁移、证据链恢复和安全边界。
```

Also add:

```markdown
运行时 UI 上下文保存到 `TRACEUSB_HOME/config/runtime_settings.json`，P0 仅保存 `active_case_id` 和最近案件 ID，不保存密钥、token、命令输出策略或任意可执行配置。
```

- [ ] **Step 4: Sync FastAPI endpoint doc**

In `docs/design/20_P0_FASTAPI_ENDPOINTS.md`, extend section `1. 运行时与 Settings`:

```markdown
`GET /api/settings` 额外返回：

* `cases_root_abs`：当前固定案件根目录，必须等于 `TRACEUSB_HOME/cases`。
* `active_case_id`：当前 UI Active Case。优先读取 `TRACEUSB_HOME/config/runtime_settings.json`，若不存在则回退到 demo case、首个可读 case 或默认 demo ID。
* `available_cases`：当前 `TRACEUSB_HOME/cases/` 下可读取的案件列表。
* `recent_case_ids`：最近保存过的最多 5 个案件 ID。
* `warnings`：runtime settings JSON 损坏、持久化案件不存在、当前没有可读案件等非致命警告。

`PUT /api/settings/active-case`

请求字段：

* `case_id`

行为：

* 复用现有 `case_id` 校验规则。
* 只能选择当前 `TRACEUSB_HOME/cases/` 下已存在且可读取的案件。
* 将 `active_case_id` 和 `recent_case_ids` 保存到 `TRACEUSB_HOME/config/runtime_settings.json`。
* 返回与 `GET /api/settings` 相同的 Settings shape。

错误：

* 非法 `case_id` 返回 400。
* 案件不存在返回 404。
* settings 文件写入失败返回 500。

约束：

* 不返回、打印或记录 `MiniMax_API_KEY` 明文。
* 不允许通过此 endpoint 修改 `TRACEUSB_HOME` 或 `cases_root`。
* 不引入全局 Settings audit；该状态只表示 UI 当前案件上下文。
```

- [ ] **Step 5: Sync portable packaging doc**

In `docs/design/21_PORTABLE_PACKAGING.md`, add to the portable directory or smoke sections:

```markdown
`config/runtime_settings.json` 是运行时生成文件，用于保存当前 Active Case 和最近案件 ID。发布包不预置该文件；首次保存 Active Case 时由后端创建。该文件不得包含 MiniMax API Key、token、密码或 `.env` 内容。
```

Update smoke list to include:

```markdown
19. 调用 `PUT /api/settings/active-case` 保存 smoke case，确认 `runtime_settings.json` 位于当前 `TRACEUSB_HOME/config/`，且 `cases_root_abs` 仍等于当前 `TRACEUSB_HOME/cases`。
```

- [ ] **Step 6: Run targeted checks**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_runtime_settings.py tests/test_api_runtime_settings.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: PASS.

- [ ] **Step 7: Checkpoint**

Report:

```text
Changed:
scripts/smoke_portable.py
docs/design/10_UI_WORKFLOW.md
docs/design/17_TECH_STACK_AND_RUNTIME.md
docs/design/20_P0_FASTAPI_ENDPOINTS.md
docs/design/21_PORTABLE_PACKAGING.md

Verification:
python -m pytest tests/test_runtime_settings.py tests/test_api_runtime_settings.py -q
npm run test:ui-state
npm run build
```

### Task 6: Full Regression Verification

**Files:**
- No planned code changes.

- [ ] **Step 1: Run full backend tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: PASS. Existing warning output is acceptable only if tests pass.

- [ ] **Step 2: Run frontend checks**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: PASS. Existing Vite chunk-size warning is acceptable only if `npm run build` exits successfully.

- [ ] **Step 3: Run portable smoke if the portable layout is current**

Run:

```powershell
python scripts/smoke_portable.py --home dist/TraceUSB-portable --case-id CASE-20260627-PORTABLE-SMOKE
```

Expected: PASS with output containing:

```text
settings_cases_root_matches=True
active_case_status=200
active_case_persisted=True
runtime_settings_file_exists=True
```

If `dist/TraceUSB-portable` is stale or missing, report portable smoke as skipped with the exact reason and run:

```powershell
Test-Path dist/TraceUSB-portable
```

- [ ] **Step 4: Final checkpoint**

Report:

```text
Backend tests: PASS/FAIL with command summary
Frontend UI-state: PASS/FAIL with command summary
Frontend build: PASS/FAIL with command summary
Portable smoke: PASS/FAIL/SKIPPED with reason
Docs synced: yes/no
```

## Plan Self-Review

Spec coverage:

- Settings shows runtime context: Tasks 2 and 4.
- UI initializes `CaseContext.caseId` from backend Settings: Task 3.
- User can choose active case from existing cases in Settings: Task 4.
- Active case persisted under `TRACEUSB_HOME/config/`: Tasks 1, 2, and 5.
- Pages continue using shared `CaseContext`: Task 3 preserves provider contract and local `setCaseId()`.
- `cases_root` remains `TRACEUSB_HOME/cases`: Tasks 2 and 5 assert invariants; no `RuntimePaths` semantic change.
- No API key or secret is returned/displayed: Tasks 2 and 4 include tests and implementation wording.
- Invalid JSON and missing persisted case degrade with warnings: Task 1 service tests and Task 2 response builder.
- `PUT /api/settings/active-case` 400/404/500 behavior: Task 2.
- Documentation sync: Task 5.
- Build and regression verification: Task 6.

Placeholder scan:

- No `TBD`, `TODO`, `implement later`, or unspecified "add appropriate handling" steps are present.
- Every created file has exact content or exact snippets to add.
- Existing-file modifications are tied to concrete commands and expected outcomes.

Type consistency:

- Backend uses `active_case_id`, `available_cases`, `recent_case_ids`, `warnings`, and `cases_root_abs` consistently between tests, service, and API.
- Frontend `RuntimeSettings` matches backend response fields.
- `setActiveCase()` maps to `PUT /api/settings/active-case`.
- `CaseContext` exposes `caseContextLoading`, `caseContextError`, `availableCases`, and `refreshRuntimeSettings` as asserted by source-contract tests.

Non-goals preserved:

- No arbitrary external `cases_root`.
- No runtime `TRACEUSB_HOME` switching.
- No settings editor for MiniMax secrets.
- No command restrictions, redaction, approval gates, authentication, roles, or graph/report feature expansion.
