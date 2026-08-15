# Release Handoff UX / First-Run Validation v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a read-only first-run readiness endpoint and Settings UI panel so operators can verify portable runtime, manifest, path, config, MiniMax, and admin status from the Web UI.

**Architecture:** Create a deterministic `readiness` backend service that aggregates existing runtime path, package manifest, config hygiene, MiniMax status, admin status, and backend health evidence without writing files or calling external services. Expose it through `GET /api/system/readiness`, render it in Settings, and extend portable smoke with `readiness_*` keys.

**Tech Stack:** Python + FastAPI backend, existing `RuntimePaths` and package manifest verifier semantics, React + TypeScript + Ant Design frontend, existing `scripts/smoke_portable.py`.

---

## File Structure

- Create: `backend/app/services/readiness.py`
  - Owns `build_readiness_report()`, runtime classification, package manifest summary, config hygiene, checklist, and side effect metadata.
- Create: `backend/app/api/readiness.py`
  - Exposes `GET /api/system/readiness`.
- Modify: `backend/app/main.py`
  - Includes the readiness router.
- Create: `backend/tests/test_readiness.py`
  - Covers service/API behavior, manifest handling, runtime kind, config hygiene, and secret non-disclosure.
- Modify: `frontend/src/api/client.ts`
  - Adds readiness response types and `getSystemReadiness()`.
- Modify: `frontend/src/pages/Settings.tsx`
  - Adds a compact `First-Run Readiness` panel.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Adds source-level UI-state checks for client and Settings panel.
- Modify: `scripts/smoke_portable.py`
  - Adds readiness API call and `readiness_*` metrics.
- Modify: `backend/tests/test_smoke_portable_helpers.py`
  - Adds source-key test for `readiness_*` metrics.
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
  - Adds P1 status snapshot and matrix row after verification.
- Modify: `docs/dev/CURRENT_STATE.md`
  - Records current slice, verification evidence, commits, and next candidates.

## Task 1: Backend Readiness Service And API

**Files:**
- Create: `backend/tests/test_readiness.py`
- Create: `backend/app/services/readiness.py`
- Create: `backend/app/api/readiness.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Write failing backend service tests**

Create `backend/tests/test_readiness.py`:

```python
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_manifest(home: Path, entries: list[tuple[str, Path]]) -> None:
    manifest = home / "manifests" / "package_manifest.sha256"
    manifest.parent.mkdir(parents=True)
    lines = [f"{_sha256(path)}  {rel_path}" for rel_path, path in entries]
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _seed_embedded_runtime(home: Path) -> Path:
    python_exe = home / "runtime" / "python" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_bytes(b"fake-python")
    (python_exe.parent / "TRACEUSB_RUNTIME_INFO.json").write_text(
        json.dumps({"runtime_kind": "embedded"}),
        encoding="utf-8",
    )
    return python_exe


def test_build_readiness_report_marks_embedded_manifest_and_paths(tmp_path, monkeypatch):
    readme = tmp_path / "README_PORTABLE.md"
    readme.write_text("TraceUSB\n", encoding="utf-8")
    _write_manifest(tmp_path, [("README_PORTABLE.md", readme)])
    python_exe = _seed_embedded_runtime(tmp_path)
    monkeypatch.setattr("sys.executable", str(python_exe))

    from app.services.readiness import build_readiness_report

    result = build_readiness_report(RuntimePaths.from_home(tmp_path))

    assert result["schema_version"] == "traceusb.readiness.v1"
    assert result["traceusb_home_abs"] == str(tmp_path.resolve())
    assert result["cases_root_rel"] == "cases"
    assert result["backend"]["status"] == "pass"
    assert result["runtime"]["runtime_kind"] == "embedded"
    assert result["runtime"]["is_embedded"] is True
    assert result["manifest"]["verified"] is True
    assert result["manifest"]["file_count"] == 1
    assert result["side_effects"]["writes_files"] is False


def test_build_readiness_report_reports_missing_manifest_without_crashing(tmp_path):
    from app.services.readiness import build_readiness_report

    result = build_readiness_report(RuntimePaths.from_home(tmp_path))

    assert result["manifest"]["verified"] is False
    assert result["manifest"]["status"] == "warning"
    assert result["manifest"]["error"] == "missing_manifest"
    assert result["overall_status"] in {"warning", "error"}


def test_build_readiness_report_config_hygiene_and_minimax_do_not_leak_secret(tmp_path, monkeypatch):
    secret_key = "readiness-secret-value-that-must-not-leak"
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    config = tmp_path / "config"
    config.mkdir()
    (config / "local.env.example").write_text("MiniMax_API_KEY=\n", encoding="utf-8")
    (config / "local.env").write_text("MiniMax_API_KEY=local-secret\n", encoding="utf-8")
    (config / "extra.ini").write_text("token=also-secret\n", encoding="utf-8")

    from app.services.readiness import build_readiness_report

    result = build_readiness_report(RuntimePaths.from_home(tmp_path))
    text = json.dumps(result, ensure_ascii=False)

    assert result["minimax"]["configured"] is True
    assert isinstance(result["minimax"]["configured"], bool)
    assert "extra.ini" in result["config"]["file_names"]
    assert result["config"]["status"] == "warning"
    assert secret_key not in text
    assert "local-secret" not in text
    assert "MiniMax_API_KEY" not in text


def test_readiness_api_uses_traceusb_home_and_does_not_expose_key(tmp_path, monkeypatch):
    secret_key = "api-readiness-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)

    response = TestClient(app).get("/api/system/readiness")

    assert response.status_code == 200
    payload = response.json()
    assert payload["traceusb_home_abs"] == str(tmp_path.resolve())
    assert payload["minimax"]["configured"] is True
    assert payload["side_effects"]["calls_llm"] is False
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
```

- [ ] **Step 2: Run backend service tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_readiness.py -q
Pop-Location
```

Expected: FAIL with missing `app.services.readiness` or missing endpoint.

- [ ] **Step 3: Implement `backend/app/services/readiness.py`**

Create the service with these exact constants and public function:

```python
from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import get_minimax_status
from app.core.paths import RuntimePaths


READINESS_SCHEMA_VERSION = "traceusb.readiness.v1"
SIDE_EFFECTS_READINESS = {
    "writes_files": False,
    "writes_audit": False,
    "writes_case_db": False,
    "writes_graph": False,
    "writes_tasks": False,
    "writes_evidence_record": False,
    "writes_command": False,
    "calls_llm": False,
    "executes_commands": False,
    "creates_confirmed_fact": False,
}
ALLOWED_CONFIG_FILES = {"local.env.example", "local.env", "runtime_settings.json"}


def build_readiness_report(runtime: RuntimePaths) -> dict[str, Any]:
    runtime_info = classify_python_runtime(runtime, Path(sys.executable))
    manifest = verify_package_manifest(runtime)
    config = inspect_config_hygiene(runtime)
    admin = {"is_admin": is_admin()}
    backend = {"status": "pass", "service": "TraceUSB", "health_endpoint": "/api/health"}
    checklist = build_checklist(runtime_info, manifest, config, admin)
    return {
        "schema_version": READINESS_SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall_status([runtime_info, manifest, config, admin]),
        "traceusb_home_abs": str(runtime.traceusb_home.resolve()),
        "traceusb_home_rel": ".",
        "cases_root_abs": str(runtime.cases_root.resolve()),
        "cases_root_rel": "cases",
        "backend": backend,
        "runtime": runtime_info,
        "manifest": manifest,
        "config": config,
        "minimax": get_minimax_status(config_dir=runtime.config_dir),
        "admin": {
            "is_admin": admin["is_admin"],
            "status": "pass" if admin["is_admin"] else "warning",
        },
        "checklist": checklist,
        "side_effects": dict(SIDE_EFFECTS_READINESS),
    }
```

Add helper functions:

```python
def is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def classify_python_runtime(runtime: RuntimePaths, python_executable: Path | None) -> dict[str, Any]:
    if python_executable is None:
        return {
            "status": "warning",
            "python_abs_path": "",
            "python_rel_path": "",
            "runtime_kind": "current_python",
            "python_under_home": False,
            "is_embedded": False,
            "runtime_info_rel_path": "",
            "runtime_info_valid": False,
            "warnings": ["runtime_python_unknown"],
        }
    home = runtime.traceusb_home.resolve()
    python_path = python_executable.resolve()
    under_home = _is_relative_to(python_path, home)
    rel_path = python_path.relative_to(home).as_posix() if under_home else ""
    rel_lower = rel_path.lower()
    runtime_kind = "external"
    is_embedded = False
    runtime_info_rel = ""
    runtime_info_valid = False
    warnings: list[str] = []
    if under_home and rel_lower == "runtime/python/python.exe":
        runtime_kind = "portable_python"
        runtime_info = python_path.parent / "TRACEUSB_RUNTIME_INFO.json"
        runtime_info_rel = runtime.rel_to_home(runtime_info).as_posix()
        try:
            payload = json.loads(runtime_info.read_text(encoding="utf-8"))
            runtime_info_valid = True
            if payload.get("runtime_kind") == "embedded":
                runtime_kind = "embedded"
                is_embedded = True
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            warnings.append("runtime_info_missing_or_invalid")
    elif under_home and rel_lower == "runtime/python/scripts/python.exe":
        runtime_kind = "venv"
        warnings.append("runtime_is_venv_not_embedded")
    else:
        warnings.append("runtime_python_outside_traceusb_home")
    return {
        "status": "pass" if is_embedded else "warning",
        "python_abs_path": str(python_path),
        "python_rel_path": rel_path,
        "runtime_kind": runtime_kind,
        "python_under_home": under_home,
        "is_embedded": is_embedded,
        "runtime_info_rel_path": runtime_info_rel,
        "runtime_info_valid": runtime_info_valid,
        "warnings": warnings,
    }
```

Implement manifest/config/checklist helpers using the existing verifier:

```python
def verify_package_manifest(runtime: RuntimePaths) -> dict[str, Any]:
    script_path = runtime.traceusb_home / "scripts" / "verify_package_manifest.py"
    if not script_path.is_file():
        script_path = Path(__file__).resolve().parents[3] / "scripts" / "verify_package_manifest.py"
    if not script_path.is_file():
        return {
            "status": "warning",
            "verified": False,
            "file_count": 0,
            "missing_count": 0,
            "mismatch_count": 0,
            "unexpected_count": 0,
            "error": "manifest_verifier_missing",
        }
    spec = importlib.util.spec_from_file_location("verify_package_manifest", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    result = module.verify_manifest(runtime.traceusb_home)
    error = str(result.error or "")
    status = "pass" if result.verified else ("warning" if error == "missing_manifest" else "error")
    return {
        "status": status,
        "verified": bool(result.verified),
        "file_count": int(result.file_count),
        "missing_count": len(result.missing),
        "mismatch_count": len(result.mismatched),
        "unexpected_count": len(result.unexpected),
        "error": error,
    }


def inspect_config_hygiene(runtime: RuntimePaths) -> dict[str, Any]:
    config_dir = runtime.config_dir
    file_names = sorted(path.name for path in config_dir.iterdir() if path.is_file()) if config_dir.is_dir() else []
    unexpected = [name for name in file_names if name not in ALLOWED_CONFIG_FILES]
    warnings = [f"unexpected_config_file:{name}" for name in unexpected]
    return {
        "status": "warning" if unexpected else "pass",
        "config_dir_abs": str(config_dir.resolve()),
        "config_dir_rel": "config",
        "file_names": file_names,
        "local_env_example_present": "local.env.example" in file_names,
        "local_env_present": "local.env" in file_names,
        "runtime_settings_present": "runtime_settings.json" in file_names,
        "warnings": warnings,
    }
```

Add `overall_status()` and `build_checklist()` so `pass` outranks no warnings, any `error` makes overall `error`, otherwise `warning`. Checklist IDs must include `manifest_verified`, `runtime_embedded`, `traceusb_home_resolved`, `cases_under_home`, `config_hygiene`, `minimax_bool_only`, and `admin_reviewed`.

- [ ] **Step 4: Implement API router and app registration**

Create `backend/app/api/readiness.py`:

```python
from fastapi import APIRouter

from app.api.settings import resolve_runtime_paths
from app.services.readiness import build_readiness_report


router = APIRouter(prefix="/api", tags=["readiness"])


@router.get("/system/readiness")
def get_system_readiness():
    return build_readiness_report(resolve_runtime_paths())
```

Modify `backend/app/main.py`:

```python
from app.api.readiness import router as readiness_router
...
traceusb_app.include_router(readiness_router)
```

Place the router before `health_router` for readability; route order is not behaviorally important.

- [ ] **Step 5: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_readiness.py tests/test_api_p0.py::test_settings_reports_minimax_configured_without_exposing_key -q
Pop-Location
```

Expected: all tests pass, warnings limited to existing FastAPI/TestClient warning if present.

- [ ] **Step 6: Commit backend readiness**

Run:

```powershell
git add backend/app/services/readiness.py backend/app/api/readiness.py backend/app/main.py backend/tests/test_readiness.py
git commit -m "feat: add first-run readiness api"
```

## Task 2: Frontend Settings Readiness Panel

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/Settings.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Append to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes System Readiness contract", () => {
  const source = readSource("api/client.ts");
  assert.match(source, /interface SystemReadinessResponse/);
  assert.match(source, /interface SystemReadinessCheck/);
  assert.match(source, /export async function getSystemReadiness/);
  assert.match(source, /\/api\/system\/readiness/);
});

test("Settings renders First-Run Readiness panel", () => {
  const source = readPageSource("Settings.tsx");
  assert.match(source, /getSystemReadiness/);
  assert.match(source, /First-Run Readiness/);
  assert.match(source, /Package Manifest/);
  assert.match(source, /Runtime kind/);
  assert.match(source, /Config hygiene/);
  assert.match(source, /No key leak/);
  assert.match(source, /Checklist/);
});
```

- [ ] **Step 2: Run UI-state tests to verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL because client types and Settings panel do not exist.

- [ ] **Step 3: Add client types and fetch function**

In `frontend/src/api/client.ts`, add near `RuntimeSettings`:

```typescript
export interface SystemReadinessCheck {
  id: string;
  label: string;
  status: "pass" | "warning" | "error" | string;
  description: string;
}

export interface SystemReadinessResponse {
  schema_version: string;
  generated_at: string;
  overall_status: "ready" | "warning" | "error" | string;
  traceusb_home_abs: string;
  traceusb_home_rel: string;
  cases_root_abs: string;
  cases_root_rel: string;
  backend: Record<string, unknown>;
  runtime: {
    status: string;
    python_abs_path: string;
    python_rel_path: string;
    runtime_kind: string;
    python_under_home: boolean;
    is_embedded: boolean;
    runtime_info_rel_path: string;
    runtime_info_valid: boolean;
    warnings: string[];
  };
  manifest: {
    status: string;
    verified: boolean;
    file_count: number;
    missing_count: number;
    mismatch_count: number;
    unexpected_count: number;
    error: string;
  };
  config: {
    status: string;
    config_dir_abs: string;
    config_dir_rel: string;
    file_names: string[];
    local_env_example_present: boolean;
    local_env_present: boolean;
    runtime_settings_present: boolean;
    warnings: string[];
  };
  minimax: MiniMaxSettings;
  admin: { is_admin: boolean; status: string };
  checklist: SystemReadinessCheck[];
  side_effects: Record<string, boolean>;
}
```

Add near `getSettings()`:

```typescript
export async function getSystemReadiness(): Promise<SystemReadinessResponse> {
  const response = await fetch("/api/system/readiness");
  return readJsonOrThrow<SystemReadinessResponse>(response, "system readiness");
}
```

- [ ] **Step 4: Implement Settings panel**

In `frontend/src/pages/Settings.tsx`, import the function and type:

```typescript
  getSystemReadiness,
  type SystemReadinessResponse,
```

Add state:

```typescript
  const [readiness, setReadiness] = useState<SystemReadinessResponse | null>(null);
  const [readinessLoading, setReadinessLoading] = useState(true);
  const [readinessError, setReadinessError] = useState<string | null>(null);
```

Add a request ref:

```typescript
  const readinessRequestRef = useRef(0);
```

Add loader:

```typescript
  const loadReadiness = async () => {
    const requestId = ++readinessRequestRef.current;
    setReadinessLoading(true);
    setReadinessError(null);
    try {
      const payload = await getSystemReadiness();
      if (!settingsMountedRef.current || requestId !== readinessRequestRef.current) {
        return;
      }
      setReadiness(payload);
    } catch (currentError) {
      if (!settingsMountedRef.current || requestId !== readinessRequestRef.current) {
        return;
      }
      setReadinessError(
        currentError instanceof Error
          ? currentError.message
          : "system readiness request failed"
      );
    } finally {
      if (settingsMountedRef.current && requestId === readinessRequestRef.current) {
        setReadinessLoading(false);
      }
    }
  };
```

Call it in the existing mount effect after `void loadSettings();`:

```typescript
    void loadReadiness();
```

Update the header refresh button to call both:

```tsx
<Button
  icon={<ReloadOutlined />}
  disabled={saving}
  onClick={() => {
    void loadSettings();
    void loadReadiness();
  }}
>
  刷新
</Button>
```

Render a compact panel before the existing `<Descriptions>`:

```tsx
<FirstRunReadinessPanel
  readiness={readiness}
  loading={readinessLoading}
  error={readinessError}
  onRefresh={() => void loadReadiness()}
/>
```

Add helper component below `Settings`:

```tsx
function statusColor(status: string): "green" | "orange" | "red" | "blue" {
  if (status === "pass" || status === "ready") return "green";
  if (status === "error") return "red";
  if (status === "warning") return "orange";
  return "blue";
}

function FirstRunReadinessPanel({
  readiness,
  loading,
  error,
  onRefresh
}: {
  readiness: SystemReadinessResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}) {
  if (loading) {
    return <Skeleton active paragraph={{ rows: 3 }} />;
  }
  if (error) {
    return (
      <Alert
        type="warning"
        showIcon
        message="First-Run Readiness 读取失败"
        description={error}
        action={<Button onClick={onRefresh}>重试</Button>}
        className="settings-alert"
      />
    );
  }
  if (!readiness) {
    return null;
  }
  return (
    <Space direction="vertical" size={10} className="full-width readiness-panel">
      <Space wrap>
        <Typography.Title level={5}>First-Run Readiness</Typography.Title>
        <Tag color={statusColor(readiness.overall_status)}>
          {readiness.overall_status}
        </Tag>
        <Button size="small" onClick={onRefresh}>刷新</Button>
      </Space>
      <Space wrap>
        <Tag color={statusColor(readiness.runtime.status)}>
          Runtime kind: {readiness.runtime.runtime_kind}
        </Tag>
        <Tag color={statusColor(readiness.manifest.status)}>
          Package Manifest: {readiness.manifest.verified ? "verified" : readiness.manifest.status}
        </Tag>
        <Tag color={statusColor(readiness.config.status)}>
          Config hygiene: {readiness.config.status}
        </Tag>
        <Tag color="blue">No key leak: bool-only</Tag>
      </Space>
      <Typography.Text copyable className="path-text">
        TRACEUSB_HOME: {readiness.traceusb_home_abs}
      </Typography.Text>
      <Typography.Text copyable className="path-text">
        Cases: {readiness.cases_root_abs}
      </Typography.Text>
      <Descriptions bordered size="small" column={1}>
        <Descriptions.Item label="Package Manifest">
          {readiness.manifest.file_count} files · missing {readiness.manifest.missing_count} · mismatch {readiness.manifest.mismatch_count} · unexpected {readiness.manifest.unexpected_count}
        </Descriptions.Item>
        <Descriptions.Item label="Config files">
          {readiness.config.file_names.length > 0 ? readiness.config.file_names.join(", ") : "none"}
        </Descriptions.Item>
        <Descriptions.Item label="Checklist">
          <Space wrap>
            {readiness.checklist.map((item) => (
              <Tag key={item.id} color={statusColor(item.status)}>
                {item.label}
              </Tag>
            ))}
          </Space>
        </Descriptions.Item>
      </Descriptions>
    </Space>
  );
}
```

- [ ] **Step 5: Run frontend checks**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes; build exits 0 with only existing Vite chunk-size warning.

- [ ] **Step 6: Commit frontend readiness UI**

Run:

```powershell
git add frontend/src/api/client.ts frontend/src/pages/Settings.tsx frontend/src/pages/__tests__/ui-state.test.mjs
git commit -m "feat: show first-run readiness"
```

## Task 3: Portable Smoke Coverage

**Files:**
- Modify: `backend/tests/test_smoke_portable_helpers.py`
- Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add failing smoke key test**

Append to `backend/tests/test_smoke_portable_helpers.py`:

```python
def test_smoke_portable_exposes_readiness_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "readiness_status",
        "readiness_overall_status_present",
        "readiness_runtime_kind_present",
        "readiness_runtime_is_embedded",
        "readiness_manifest_status_present",
        "readiness_manifest_verified",
        "readiness_traceusb_home_present",
        "readiness_cases_root_present",
        "readiness_minimax_configured_bool_only",
        "readiness_port_health_present",
        "readiness_no_key_leak",
        "readiness_no_side_effect",
    ]
    for key in expected:
        assert key in source
```

- [ ] **Step 2: Run smoke key test to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_readiness_keys -q
Pop-Location
```

Expected: FAIL because `readiness_*` keys are absent.

- [ ] **Step 3: Add smoke readiness call**

In `scripts/smoke_portable.py`, after `/api/settings` is fetched, add:

```python
        readiness_status, _, readiness_body = request("GET", f"{BASE_URL}/api/system/readiness")
```

Near existing settings metrics, parse and compute:

```python
        readiness = json.loads(readiness_body.decode("utf-8")) if readiness_status == 200 else {}
        readiness_text = readiness_body.decode("utf-8", errors="ignore")
        readiness_runtime = readiness.get("runtime", {}) if isinstance(readiness.get("runtime"), dict) else {}
        readiness_manifest = readiness.get("manifest", {}) if isinstance(readiness.get("manifest"), dict) else {}
        readiness_minimax = readiness.get("minimax", {}) if isinstance(readiness.get("minimax"), dict) else {}
        readiness_side_effects = readiness.get("side_effects", {}) if isinstance(readiness.get("side_effects"), dict) else {}
        readiness_secret_value = os.environ.get("MiniMax_API_KEY", "")
        readiness_no_key_leak = (
            "MiniMax_API_KEY" not in readiness_text
            and (not readiness_secret_value or readiness_secret_value not in readiness_text)
        )
        readiness_no_side_effect = all(value is False for value in readiness_side_effects.values())
```

Add printed keys in the final output block:

```python
        print(f"readiness_status={readiness_status}")
        print(f"readiness_overall_status_present={bool(readiness.get('overall_status'))}")
        print(f"readiness_runtime_kind_present={bool(readiness_runtime.get('runtime_kind'))}")
        print(f"readiness_runtime_is_embedded={readiness_runtime.get('is_embedded') is True}")
        print(f"readiness_manifest_status_present={bool(readiness_manifest.get('status'))}")
        print(f"readiness_manifest_verified={readiness_manifest.get('verified') is True}")
        print(f"readiness_traceusb_home_present={bool(readiness.get('traceusb_home_abs'))}")
        print(f"readiness_cases_root_present={bool(readiness.get('cases_root_abs'))}")
        print(f"readiness_minimax_configured_bool_only={isinstance(readiness_minimax.get('configured'), bool)}")
        print(f"readiness_port_health_present={readiness.get('backend', {}).get('status') == 'pass'}")
        print(f"readiness_no_key_leak={readiness_no_key_leak}")
        print(f"readiness_no_side_effect={readiness_no_side_effect}")
```

Gate failure by adding these booleans to the existing failure list:

```python
            readiness_status == 200,
            bool(readiness.get("overall_status")),
            bool(readiness_runtime.get("runtime_kind")),
            readiness_runtime.get("is_embedded") is True,
            bool(readiness_manifest.get("status")),
            readiness_manifest.get("verified") is True,
            bool(readiness.get("traceusb_home_abs")),
            bool(readiness.get("cases_root_abs")),
            isinstance(readiness_minimax.get("configured"), bool),
            readiness.get("backend", {}).get("status") == "pass",
            readiness_no_key_leak,
            readiness_no_side_effect,
```

- [ ] **Step 4: Run smoke helper test**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_readiness_keys -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Commit smoke coverage**

Run:

```powershell
git add scripts/smoke_portable.py backend/tests/test_smoke_portable_helpers.py
git commit -m "test: cover first-run readiness in smoke"
```

## Task 4: Docs, Status, And Final Verification

**Files:**
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
- Modify: `docs/dev/CURRENT_STATE.md`

- [ ] **Step 1: Run focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_readiness.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_readiness_keys -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected:

```text
backend readiness focused tests pass
frontend ui-state pass
frontend build exits 0 with only existing Vite chunk-size warning
```

- [ ] **Step 2: Run embedded portable build and smoke**

Run:

```powershell
scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime

cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260703-READINESS-SMOKE > logs\portable-smoke-readiness-20260703-final.txt 2>&1"
```

Expected:

```text
build exits 0
portable smoke exits 0
readiness_status=200
readiness_runtime_is_embedded=True
readiness_manifest_verified=True
readiness_no_key_leak=True
readiness_no_side_effect=True
```

- [ ] **Step 3: Update status docs**

Add a P1 status section to `docs/design/22_P0_STATUS_MATRIX.md`:

```markdown
## 2.22 P1 增量验证快照：Release Handoff UX / First-Run Validation v1

本节记录 P1 Release Handoff UX / First-Run Validation v1 增量切片验证。该切片提供只读 first-run readiness endpoint 和 Settings UI checklist；不做 updater、signing、telemetry、release package generation、auto repair、external cases_root 或 secret display。
```

Record exact results from the current run:

```markdown
* Backend focused tests：写入本轮 `tests/test_readiness.py` 和 smoke helper focused test 的精确通过数量与 warning 数。
* Frontend UI-state tests：写入本轮 `npm run test:ui-state` 的精确通过数量。
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded portable build：`scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime` exit code `0`。
* Embedded portable smoke：`logs\portable-smoke-readiness-20260703-final.txt` exit code `0`。
```

Replace angle-bracket markers with actual output before committing.

Add portable smoke key block:

```text
readiness_status=200
readiness_overall_status_present=True
readiness_runtime_kind_present=True
readiness_runtime_is_embedded=True
readiness_manifest_status_present=True
readiness_manifest_verified=True
readiness_traceusb_home_present=True
readiness_cases_root_present=True
readiness_minimax_configured_bool_only=True
readiness_port_health_present=True
readiness_no_key_leak=True
readiness_no_side_effect=True
```

Add P1 matrix row:

```markdown
| Release Handoff UX / First-Run Validation v1 | `GET /api/system/readiness`, `backend/app/services/readiness.py`, `frontend/src/pages/Settings.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_readiness.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, embedded portable smoke | `readiness_status=200`, `readiness_runtime_is_embedded=True`, `readiness_manifest_verified=True`, `readiness_no_key_leak=True`, `readiness_no_side_effect=True` | portable smoke verified |
```

Update `docs/dev/CURRENT_STATE.md` with latest commit list, verification commands, and next candidates.

- [ ] **Step 4: Run docs sanity and commit docs**

Run:

```powershell
git diff --check
rg -n "Release Handoff UX / First-Run Validation v1|readiness_status|readiness_no_key_leak|精确通过数量" docs/design/22_P0_STATUS_MATRIX.md docs/dev/CURRENT_STATE.md
```

Expected:

```text
git diff --check exits 0
rg shows readiness section and no unresolved angle-bracket marker
```

Commit:

```powershell
git add docs/design/22_P0_STATUS_MATRIX.md docs/dev/CURRENT_STATE.md
git commit -m "docs: record first-run readiness verification"
```

## Final Verification Gate

- [ ] **Step 1: Run final checks**

Run:

```powershell
git status --short
git diff --check
Push-Location backend
python -m pytest tests/test_readiness.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_readiness_keys -q
Pop-Location
Push-Location frontend
npm run test:ui-state
Pop-Location
rg -n "readiness_status|readiness_no_key_leak|readiness_no_side_effect" logs\portable-smoke-readiness-20260703-final.txt
```

Expected:

```text
working tree clean except intentionally ignored/generated artifacts
diff check exits 0
backend focused tests pass
frontend UI-state tests pass
portable smoke log contains readiness pass keys
```

- [ ] **Step 2: Report residual risks**

Report these remaining boundaries:

* First-run readiness does not replace `verify_release_on_media.ps1` for real SSD / cross-host evidence.
* It does not do code signing, release signing, updater, telemetry, auto repair, or external `cases_root`.
* It reports MiniMax configured state only and never displays key values.
