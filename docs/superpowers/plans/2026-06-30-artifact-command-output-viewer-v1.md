# Artifact / Command Output Viewer v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a read-only case-local Artifact Viewer that opens raw Evidence, command stdout/stderr, command evidence JSON, and known case-local artifact rel paths from the browser.

**Architecture:** Add a backend `artifact_view` service that resolves typed references to existing case-local paths, enforces `TRACEUSB_HOME` and current-case containment, then returns bounded text chunks or binary metadata. Add a reusable React `ArtifactViewerDrawer` and wire it into CommandOutput, CommandCenter, EvidenceSearch, and InvestigationNotebook.

**Tech Stack:** Python/FastAPI, existing SQLite case services, React/Vite/TypeScript/Ant Design, existing portable smoke harness.

---

## File Structure

Create:

* `backend/app/services/artifact_view.py` - typed reference resolution, path containment, bounded reads.
* `backend/tests/test_artifact_view.py` - service and API tests.
* `frontend/src/components/ArtifactViewerDrawer.tsx` - reusable artifact drawer.

Modify:

* `backend/app/api/case_read.py` - add `/cases/{case_id}/artifacts/view` route.
* `backend/tests/test_smoke_portable_helpers.py` - source checks for artifact viewer smoke keys.
* `frontend/src/api/client.ts` - artifact viewer types and API client.
* `frontend/src/components/CommandOutput.tsx` - open stdout/stderr/evidence artifact buttons.
* `frontend/src/pages/CommandCenter.tsx` - open Agent Loop step stdout/stderr/evidence artifacts.
* `frontend/src/pages/EvidenceSearch.tsx` - open raw Evidence artifact.
* `frontend/src/pages/InvestigationNotebook.tsx` - open recent Evidence and Command artifacts.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - frontend source contract tests.
* `scripts/smoke_portable.py` - artifact viewer portable smoke.
* `docs/design/10_UI_WORKFLOW.md` - UI workflow.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - acceptance criteria.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - endpoint contract.
* `docs/design/22_P0_STATUS_MATRIX.md` - verification evidence after tests/smoke pass.

Repo note: this workspace is not a git repository, so commit steps are intentionally omitted.

---

### Task 1: Backend Artifact Viewer Service

**Files:**

* Create: `backend/tests/test_artifact_view.py`
* Create: `backend/app/services/artifact_view.py`

- [ ] **Step 1: Write failing backend service tests**

Create `backend/tests/test_artifact_view.py` with helper setup:

```python
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.artifact_view import read_case_artifact
from app.services.case_read import list_audit_events, list_tasks, read_graph
from app.services.cases import create_case_workspace
from app.services.command_executor import execute_command
from app.services.log_import import import_evidence_path


def _seed_artifact_case(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-ARTIFACT",
        "Artifact Viewer Case",
        "Synthetic Lab",
    )
    source = workspace.case_dir_abs / "imports" / "artifact-source.txt"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("alpha\nbravo\ncharlie\n", encoding="utf-8")
    evidence = import_evidence_path(
        runtime,
        workspace.case_id,
        source,
        "generic_log",
    )
    command = execute_command(
        runtime,
        workspace.case_id,
        "CMD-ARTIFACT-0001",
        "echo artifact-viewer",
        shell_type="cmd",
    )
    return runtime, workspace, evidence, command
```

Add tests:

```python
def test_read_evidence_artifact_by_evidence_id(tmp_path):
    runtime, workspace, evidence, _ = _seed_artifact_case(tmp_path)

    payload = read_case_artifact(
        runtime,
        workspace.case_id,
        ref_type="evidence",
        ref=evidence.evidence_id,
        artifact="raw",
    )

    assert payload["case_id"] == workspace.case_id
    assert payload["ref_type"] == "evidence"
    assert payload["ref"] == evidence.evidence_id
    assert payload["artifact"] == "raw"
    assert payload["rel_path"] == evidence.stored_rel_path
    assert payload["sha256"] == evidence.sha256
    assert payload["is_binary"] is False
    assert "alpha" in payload["content_text"]
    assert payload["side_effects"]["writes_case_db"] is False


def test_read_command_stdout_stderr_and_evidence_json(tmp_path):
    runtime, workspace, _, command = _seed_artifact_case(tmp_path)

    stdout_payload = read_case_artifact(
        runtime, workspace.case_id, "command", command.command_id, "stdout"
    )
    stderr_payload = read_case_artifact(
        runtime, workspace.case_id, "command", command.command_id, "stderr"
    )
    evidence_payload = read_case_artifact(
        runtime, workspace.case_id, "command", command.command_id, "evidence"
    )

    assert "artifact-viewer" in stdout_payload["content_text"]
    assert stderr_payload["content_text"] == ""
    assert command.command_id in evidence_payload["content_text"]
    assert evidence_payload["rel_path"] == command.evidence_rel_path


def test_read_artifact_bounded_offset_and_truncation(tmp_path):
    runtime, workspace, evidence, _ = _seed_artifact_case(tmp_path)

    first = read_case_artifact(
        runtime, workspace.case_id, "evidence", evidence.evidence_id, "raw", offset=0, limit=5
    )
    second = read_case_artifact(
        runtime,
        workspace.case_id,
        "evidence",
        evidence.evidence_id,
        "raw",
        offset=first["next_offset"],
        limit=5,
    )

    assert first["content_text"] == "alpha"
    assert first["truncated"] is True
    assert first["next_offset"] == 5
    assert second["offset"] == 5
    assert second["returned_bytes"] <= 5


def test_binary_artifact_returns_metadata_without_decoding(tmp_path):
    runtime, workspace, _, _ = _seed_artifact_case(tmp_path)
    binary_path = workspace.case_dir_abs / "reports" / "sample.bin"
    binary_path.parent.mkdir(parents=True, exist_ok=True)
    binary_path.write_bytes(b"\x00\xff\x00TRACEUSB")
    rel_path = runtime.rel_to_home(binary_path).as_posix()

    payload = read_case_artifact(
        runtime, workspace.case_id, "rel_path", rel_path, "file"
    )

    assert payload["is_binary"] is True
    assert payload["content_text"] == ""
    assert payload["size"] == binary_path.stat().st_size


@pytest.mark.parametrize(
    "ref",
    [
        "../config/local.env",
        "C:/Windows/win.ini",
        "cases/CASE-OTHER/evidence/raw/file.txt",
    ],
)
def test_path_traversal_and_other_case_rel_paths_are_rejected(tmp_path, ref):
    runtime, workspace, _, _ = _seed_artifact_case(tmp_path)

    with pytest.raises(ValueError):
        read_case_artifact(runtime, workspace.case_id, "rel_path", ref, "file")


def test_read_case_artifact_is_read_only(tmp_path):
    runtime, workspace, evidence, _ = _seed_artifact_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    audit_before = deepcopy(list_audit_events(runtime, workspace.case_id))

    read_case_artifact(runtime, workspace.case_id, "evidence", evidence.evidence_id, "raw")

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_audit_events(runtime, workspace.case_id) == audit_before
```

- [ ] **Step 2: Run backend tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_artifact_view.py -q
Pop-Location
```

Expected: fail with `ModuleNotFoundError: No module named 'app.services.artifact_view'`.

- [ ] **Step 3: Implement `backend/app/services/artifact_view.py`**

Create `backend/app/services/artifact_view.py`:

```python
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.case_read import CaseReadNotFound, list_commands, list_evidence
from app.services.cases import safe_case_dir

DEFAULT_LIMIT_BYTES = 65536
MAX_LIMIT_BYTES = 262144
VALID_REF_TYPES = {"evidence", "command", "rel_path"}
VALID_ARTIFACTS = {"raw", "stdout", "stderr", "evidence", "file"}


def read_case_artifact(
    runtime: RuntimePaths,
    case_id: str,
    ref_type: str,
    ref: str,
    artifact: str = "raw",
    offset: int = 0,
    limit: int = DEFAULT_LIMIT_BYTES,
) -> dict[str, Any]:
    normalized_ref_type = _normalize_ref_type(ref_type)
    normalized_artifact = _normalize_artifact(artifact)
    normalized_offset = _normalize_offset(offset)
    normalized_limit = _normalize_limit(limit)
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir():
        raise CaseReadNotFound(f"Case directory not found: {case_id}")

    rel_path, expected_sha256 = _resolve_ref(
        runtime,
        case_id,
        normalized_ref_type,
        ref,
        normalized_artifact,
    )
    path = _resolve_case_local_path(runtime, case_dir, rel_path)
    if not path.is_file():
        raise FileNotFoundError(f"Artifact not found: {rel_path}")

    size = path.stat().st_size
    read_result = _read_bounded_text(path, normalized_offset, normalized_limit)
    file_sha256 = expected_sha256 or _sha256_file(path)

    return {
        "case_id": case_id,
        "ref_type": normalized_ref_type,
        "ref": ref,
        "artifact": normalized_artifact,
        "rel_path": rel_path,
        "abs_path": str(path),
        "filename": path.name,
        "size": size,
        "sha256": file_sha256,
        **read_result,
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }
```

Continue implementation with helpers:

```python
def _resolve_ref(
    runtime: RuntimePaths,
    case_id: str,
    ref_type: str,
    ref: str,
    artifact: str,
) -> tuple[str, str]:
    normalized_ref = ref.strip()
    if not normalized_ref:
        raise ValueError("ref must not be empty.")
    if ref_type == "evidence":
        if artifact != "raw":
            raise ValueError("evidence ref only supports artifact=raw.")
        for item in list_evidence(runtime, case_id):
            if item["evidence_id"] == normalized_ref:
                return str(item["stored_rel_path"]), str(item.get("sha256") or "")
        raise FileNotFoundError(f"Evidence not found in case: {normalized_ref}")
    if ref_type == "command":
        for item in list_commands(runtime, case_id):
            if item["command_id"] != normalized_ref:
                continue
            if artifact == "stdout":
                return str(item["stdout_rel_path"]), ""
            if artifact == "stderr":
                return str(item["stderr_rel_path"]), ""
            if artifact == "evidence":
                return str(item["evidence_rel_path"]), ""
            raise ValueError("command ref supports artifact=stdout, stderr, or evidence.")
        raise FileNotFoundError(f"Command not found in case: {normalized_ref}")
    if ref_type == "rel_path":
        if artifact != "file":
            raise ValueError("rel_path ref only supports artifact=file.")
        return normalized_ref.replace("\\", "/"), ""
    raise ValueError(f"Unsupported ref_type: {ref_type}")
```

Add path, bounds, decoding, and SHA256 helpers:

```python
def _resolve_case_local_path(runtime: RuntimePaths, case_dir: Path, rel_path: str) -> Path:
    path = runtime.abs_from_rel(rel_path)
    try:
        path.relative_to(case_dir)
    except ValueError as exc:
        raise ValueError("Artifact path escapes current case workspace.") from exc
    return path


def _read_bounded_text(path: Path, offset: int, limit: int) -> dict[str, Any]:
    size = path.stat().st_size
    with path.open("rb") as handle:
        probe = handle.read(min(4096, size))
        is_binary = _looks_binary(probe)
        handle.seek(offset)
        chunk = handle.read(limit)
    returned = len(chunk)
    next_offset = offset + returned if offset + returned < size else None
    truncated = next_offset is not None
    warnings: list[str] = []
    if is_binary:
        return {
            "offset": offset,
            "limit": limit,
            "returned_bytes": 0,
            "next_offset": None,
            "truncated": False,
            "is_binary": True,
            "encoding": "",
            "content_text": "",
            "warnings": ["binary_artifact_not_decoded"],
        }
    content_text, encoding, decode_warnings = _decode_text(chunk)
    warnings.extend(decode_warnings)
    return {
        "offset": offset,
        "limit": limit,
        "returned_bytes": returned,
        "next_offset": next_offset,
        "truncated": truncated,
        "is_binary": False,
        "encoding": encoding,
        "content_text": content_text,
        "warnings": warnings,
    }
```

Add the remaining validation and utility helpers:

```python
def _normalize_ref_type(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in VALID_REF_TYPES:
        raise ValueError(f"Unsupported ref_type: {value}")
    return normalized


def _normalize_artifact(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in VALID_ARTIFACTS:
        raise ValueError(f"Unsupported artifact: {value}")
    return normalized


def _normalize_offset(value: int) -> int:
    if value < 0:
        raise ValueError("offset must be >= 0.")
    return value


def _normalize_limit(value: int) -> int:
    if value < 1:
        raise ValueError("limit must be >= 1.")
    if value > MAX_LIMIT_BYTES:
        raise ValueError(f"limit must be <= {MAX_LIMIT_BYTES}.")
    return value


def _looks_binary(data: bytes) -> bool:
    if not data:
        return False
    if b"\x00" in data:
        return True
    control_count = sum(1 for item in data if item < 32 and item not in (9, 10, 13))
    return control_count / max(len(data), 1) > 0.10


def _decode_text(data: bytes) -> tuple[str, str, list[str]]:
    if not data:
        return "", "utf-8-sig", []
    try:
        return data.decode("utf-8-sig"), "utf-8-sig", []
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("gb18030"), "gb18030", []
    except UnicodeDecodeError:
        return (
            data.decode("utf-8", errors="replace"),
            "utf-8-replace",
            ["decode_used_replacement_characters"],
        )


def _sha256_file(path: Path) -> str:
    hasher = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()
```

- [ ] **Step 4: Run backend service tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_artifact_view.py -q
Pop-Location
```

Expected: service tests pass before API route tests are added.

---

### Task 2: Artifact Viewer API Route

**Files:**

* Modify: `backend/tests/test_artifact_view.py`
* Modify: `backend/app/api/case_read.py`

- [ ] **Step 1: Add failing API tests**

Append API tests:

```python
def test_artifact_view_api_reads_command_stdout(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, workspace, _, command = _seed_artifact_case(tmp_path)
    client = TestClient(app)

    response = client.get(
        f"/api/cases/{workspace.case_id}/artifacts/view",
        params={
            "ref_type": "command",
            "ref": command.command_id,
            "artifact": "stdout",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["artifact"] == "stdout"
    assert "artifact-viewer" in payload["content_text"]
    assert payload["side_effects"]["writes_case_db"] is False


def test_artifact_view_api_rejects_path_escape(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, _, _ = _seed_artifact_case(tmp_path)
    client = TestClient(app)

    response = client.get(
        f"/api/cases/{workspace.case_id}/artifacts/view",
        params={"ref_type": "rel_path", "ref": "../config/local.env", "artifact": "file"},
    )

    assert response.status_code == 400


def test_artifact_view_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.get(
        "/api/cases/CASE-20260630-MISSING/artifacts/view",
        params={"ref_type": "evidence", "ref": "EV-NOPE", "artifact": "raw"},
    )

    assert response.status_code == 404
```

- [ ] **Step 2: Run API tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_artifact_view.py -q
Pop-Location
```

Expected: API test fails with 404 because `/artifacts/view` route is not registered.

- [ ] **Step 3: Add API route**

In `backend/app/api/case_read.py`, import:

```python
from app.services.artifact_view import read_case_artifact
```

Add route before `/cases/{case_id}/notebook`:

```python
@router.get("/cases/{case_id}/artifacts/view")
def view_case_artifact(
    case_id: str,
    ref_type: str,
    ref: str,
    artifact: str = "raw",
    offset: int = 0,
    limit: int = 65536,
):
    return _read_or_404(
        lambda: read_case_artifact(
            resolve_runtime_paths(),
            case_id,
            ref_type,
            ref,
            artifact=artifact,
            offset=offset,
            limit=limit,
        )
    )
```

- [ ] **Step 4: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_artifact_view.py tests/test_api_case_read.py tests/test_api_p0.py -q
Pop-Location
```

Expected: pass with existing warning only.

---

### Task 3: Frontend Client and Artifact Viewer Drawer

**Files:**

* Modify: `frontend/src/api/client.ts`
* Create: `frontend/src/components/ArtifactViewerDrawer.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Append tests:

```javascript
test("API client exposes Artifact Viewer contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface ArtifactViewRequest/);
  assert.match(source, /export interface ArtifactViewResponse/);
  assert.match(source, /export async function getCaseArtifact/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/artifacts\/view/);
});

test("ArtifactViewerDrawer renders bounded read controls and metadata", () => {
  const source = readSource("components/ArtifactViewerDrawer.tsx");

  assert.match(source, /Artifact Viewer/);
  assert.match(source, /Open artifact/);
  assert.match(source, /Load next chunk/);
  assert.match(source, /Binary artifact/);
  assert.match(source, /content_text/);
  assert.match(source, /side_effects/);
  assert.match(source, /ref_type/);
  assert.match(source, /artifact/);
});
```

- [ ] **Step 2: Run UI-state tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fail because client types and component are missing.

- [ ] **Step 3: Add client contract**

In `frontend/src/api/client.ts`, add:

```typescript
export interface ArtifactViewRequest {
  ref_type: "evidence" | "command" | "rel_path";
  ref: string;
  artifact: "raw" | "stdout" | "stderr" | "evidence" | "file";
  offset?: number;
  limit?: number;
}

export interface ArtifactViewResponse {
  case_id: string;
  ref_type: string;
  ref: string;
  artifact: string;
  rel_path: string;
  abs_path: string;
  filename: string;
  size: number;
  sha256: string;
  offset: number;
  limit: number;
  returned_bytes: number;
  next_offset: number | null;
  truncated: boolean;
  is_binary: boolean;
  encoding: string;
  content_text: string;
  warnings: string[];
  side_effects: Record<string, boolean>;
}

export async function getCaseArtifact(
  caseId: string,
  request: ArtifactViewRequest
): Promise<ArtifactViewResponse> {
  const params = new URLSearchParams({
    ref_type: request.ref_type,
    ref: request.ref,
    artifact: request.artifact,
    offset: String(request.offset ?? 0),
    limit: String(request.limit ?? 65536)
  });
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/artifacts/view?${params.toString()}`
  );
  return readJsonOrThrow<ArtifactViewResponse>(response, "artifact viewer");
}
```

- [ ] **Step 4: Add `ArtifactViewerDrawer.tsx`**

Create a reusable drawer:

```tsx
import { Alert, Button, Descriptions, Drawer, Empty, Skeleton, Space, Tag, Typography } from "antd";
import { useState } from "react";
import { getCaseArtifact, type ArtifactViewRequest, type ArtifactViewResponse } from "../api/client";

interface ArtifactViewerDrawerProps {
  caseId: string;
  open: boolean;
  request: ArtifactViewRequest | null;
  onClose: () => void;
}

function ArtifactViewerDrawer({ caseId, open, request, onClose }: ArtifactViewerDrawerProps) {
  const [loading, setLoading] = useState(false);
  const [artifact, setArtifact] = useState<ArtifactViewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadArtifact = async (offset = 0) => {
    if (!request) return;
    setLoading(true);
    setError(null);
    try {
      const payload = await getCaseArtifact(caseId, { ...request, offset });
      setArtifact(payload);
    } catch (currentError) {
      setError(currentError instanceof Error ? currentError.message : "artifact viewer failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Drawer title="Artifact Viewer" width={820} open={open} onClose={onClose}>
      <Space direction="vertical" size={16} className="full-width">
        <Button type="primary" onClick={() => void loadArtifact(0)} loading={loading}>
          Open artifact
        </Button>
        {error && <Alert type="warning" showIcon message="Artifact Viewer failed" description={error} />}
        {loading ? (
          <Skeleton active paragraph={{ rows: 10 }} />
        ) : artifact ? (
          <ArtifactContent artifact={artifact} onNext={() => void loadArtifact(artifact.next_offset ?? 0)} />
        ) : (
          <Empty description="选择 Artifact 后点击 Open artifact。" />
        )}
      </Space>
    </Drawer>
  );
}
```

Add content rendering with metadata, binary message, `content_text`, and `Load next chunk` button.

```tsx
function ArtifactContent({
  artifact,
  onNext
}: {
  artifact: ArtifactViewResponse;
  onNext: () => void;
}) {
  return (
    <Space direction="vertical" size={16} className="full-width">
      <Descriptions column={1} size="small" className="path-table">
        <Descriptions.Item label="ref_type">
          <Tag>{artifact.ref_type}</Tag>
        </Descriptions.Item>
        <Descriptions.Item label="artifact">
          <Tag>{artifact.artifact}</Tag>
        </Descriptions.Item>
        <Descriptions.Item label="rel path">
          <Typography.Text copyable className="path-text">
            {artifact.rel_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="abs path">
          <Typography.Text copyable className="path-text">
            {artifact.abs_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="sha256">
          <Typography.Text copyable className="hash-text">
            {artifact.sha256}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="range">
          offset {artifact.offset}, returned {artifact.returned_bytes} / size {artifact.size}
        </Descriptions.Item>
        <Descriptions.Item label="side_effects">
          <Typography.Text code>{JSON.stringify(artifact.side_effects)}</Typography.Text>
        </Descriptions.Item>
      </Descriptions>

      {artifact.warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message="Artifact warnings"
          description={artifact.warnings.join("; ")}
        />
      )}

      {artifact.is_binary ? (
        <Alert
          type="info"
          showIcon
          message="Binary artifact"
          description="该 artifact 被识别为 binary，v1 只展示 metadata，请使用文件路径或导出包查看原文件。"
        />
      ) : (
        <pre className="command-text-block artifact-content-block">
          {artifact.content_text}
        </pre>
      )}

      {artifact.truncated && artifact.next_offset !== null && (
        <Button onClick={onNext}>Load next chunk</Button>
      )}
    </Space>
  );
}

export default ArtifactViewerDrawer;
```

- [ ] **Step 5: Run UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: pass after Task 4 integration tests are added and implemented.

---

### Task 4: Frontend Integration Points

**Files:**

* Modify: `frontend/src/components/CommandOutput.tsx`
* Modify: `frontend/src/pages/CommandCenter.tsx`
* Modify: `frontend/src/pages/EvidenceSearch.tsx`
* Modify: `frontend/src/pages/InvestigationNotebook.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests for integration**

Append tests checking these source markers:

```javascript
test("CommandOutput exposes Artifact Viewer actions", () => {
  const source = readSource("components/CommandOutput.tsx");
  assert.match(source, /ArtifactViewerDrawer/);
  assert.match(source, /Open stdout/);
  assert.match(source, /Open stderr/);
  assert.match(source, /Open command evidence/);
});

test("CommandCenter exposes Artifact Viewer actions for loop outputs", () => {
  const source = readPageSource("CommandCenter.tsx");
  assert.match(source, /ArtifactViewerDrawer/);
  assert.match(source, /Open stdout/);
  assert.match(source, /Open stderr/);
  assert.match(source, /Open evidence JSON/);
});

test("EvidenceSearch exposes raw Evidence artifact viewer", () => {
  const source = readPageSource("EvidenceSearch.tsx");
  assert.match(source, /ArtifactViewerDrawer/);
  assert.match(source, /Open raw Evidence/);
});

test("InvestigationNotebook exposes Evidence and Command Artifact Viewer actions", () => {
  const source = readPageSource("InvestigationNotebook.tsx");
  assert.match(source, /ArtifactViewerDrawer/);
  assert.match(source, /Open raw Evidence/);
  assert.match(source, /Open stdout/);
  assert.match(source, /Open stderr/);
});
```

- [ ] **Step 2: Run UI-state tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fail because integration buttons are missing.

- [ ] **Step 3: Implement integration**

For each page/component:

* import `ArtifactViewerDrawer` and `type ArtifactViewRequest`;
* add local state:

```tsx
const [artifactOpen, setArtifactOpen] = useState(false);
const [artifactRequest, setArtifactRequest] = useState<ArtifactViewRequest | null>(null);
const openArtifact = (request: ArtifactViewRequest) => {
  setArtifactRequest(request);
  setArtifactOpen(true);
};
```

* render:

```tsx
<ArtifactViewerDrawer
  caseId={caseId}
  open={artifactOpen}
  request={artifactRequest}
  onClose={() => setArtifactOpen(false)}
/>
```

Button requests:

```tsx
openArtifact({ ref_type: "command", ref: command.command_id, artifact: "stdout" });
openArtifact({ ref_type: "command", ref: command.command_id, artifact: "stderr" });
openArtifact({ ref_type: "command", ref: command.command_id, artifact: "evidence" });
openArtifact({ ref_type: "evidence", ref: evidence.evidence_id, artifact: "raw" });
```

- [ ] **Step 4: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes; build exits 0 with existing Vite chunk-size warning only.

---

### Task 5: Portable Smoke and Documentation

**Files:**

* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `scripts/smoke_portable.py`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Add smoke source test**

Append to `backend/tests/test_smoke_portable_helpers.py`:

```python
def test_smoke_portable_exposes_artifact_viewer_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "artifact_view_status",
        "artifact_view_command_stdout_readable",
        "artifact_view_command_stderr_readable",
        "artifact_view_command_evidence_readable",
        "artifact_view_evidence_readable",
        "artifact_view_bounded_offset_works",
        "artifact_view_path_traversal_rejected",
        "artifact_view_binary_returns_metadata",
        "artifact_view_no_side_effect",
    ]
    for key in expected:
        assert key in source
```

- [ ] **Step 2: Extend `scripts/smoke_portable.py`**

After the final command execution block creates `command`, read artifacts:

* command stdout by `ref_type=command`, `artifact=stdout`;
* command stderr by `artifact=stderr`;
* command evidence JSON by `artifact=evidence`;
* a known raw Evidence by `ref_type=evidence`, `artifact=raw`;
* small chunk with `offset=0&limit=5` then next offset;
* binary case-local file via `ref_type=rel_path&artifact=file`;
* traversal reject via `../config/local.env`.

Compare Graph / Tasks / Audit before and after viewer reads.

Add checks:

```python
"artifact_view_status": artifact_view_status,
"artifact_view_command_stdout_readable": artifact_view_command_stdout_readable,
"artifact_view_command_stderr_readable": artifact_view_command_stderr_readable,
"artifact_view_command_evidence_readable": artifact_view_command_evidence_readable,
"artifact_view_evidence_readable": artifact_view_evidence_readable,
"artifact_view_bounded_offset_works": artifact_view_bounded_offset_works,
"artifact_view_path_traversal_rejected": artifact_view_path_traversal_rejected,
"artifact_view_binary_returns_metadata": artifact_view_binary_returns_metadata,
"artifact_view_no_side_effect": artifact_view_no_side_effect,
```

Add failure gates for non-200 or false keys.

- [ ] **Step 3: Update docs**

Add concise sections:

* `docs/design/10_UI_WORKFLOW.md`: Artifact Viewer drawer and integration points.
* `docs/design/14_ACCEPTANCE_CRITERIA.md`: Artifact Viewer acceptance scenario and smoke keys.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`: `GET /api/cases/{case_id}/artifacts/view` contract.
* `docs/design/22_P0_STATUS_MATRIX.md`: add status only after verification and smoke pass.

- [ ] **Step 4: Run focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_artifact_view.py tests/test_api_case_read.py tests/test_api_p0.py tests/test_smoke_portable_helpers.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: pass with existing warning only.

---

### Task 6: Full Regression, Portable Build, Smoke, and Checkpoint

**Files:**

* Modify: `docs/design/22_P0_STATUS_MATRIX.md`
* Create: `logs/release_checkpoints/<UTC>-p1-artifact-viewer/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-artifact-viewer/checkpoint.md`

- [ ] **Step 1: Run full backend regression**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: all tests pass with only existing warning.

- [ ] **Step 2: Prepare embedded runtime and build portable**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime
```

Expected: runtime imports ok; portable build exits 0.

- [ ] **Step 3: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-20260630-ARTIFACT-SMOKE
```

Expected artifact viewer smoke keys:

```text
artifact_view_status=200
artifact_view_command_stdout_readable=True
artifact_view_command_stderr_readable=True
artifact_view_command_evidence_readable=True
artifact_view_evidence_readable=True
artifact_view_bounded_offset_works=True
artifact_view_path_traversal_rejected=True
artifact_view_binary_returns_metadata=True
artifact_view_no_side_effect=True
```

- [ ] **Step 4: Run hygiene checks**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260630-ARTIFACT-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

* config only contains `local.env.example`;
* smoke case path prints `False`;
* no `LISTENING` output for port 8765.

- [ ] **Step 5: Create checkpoint artifacts and update status matrix**

Create checkpoint:

* `logs/release_checkpoints/<UTC>-p1-artifact-viewer/checkpoint.json`
* `logs/release_checkpoints/<UTC>-p1-artifact-viewer/checkpoint.md`

Include:

* conclusion: `p1_artifact_viewer_verified`
* backend focused result
* backend full result
* frontend UI-state result
* frontend build result
* embedded runtime result
* portable build result
* portable smoke result
* artifact viewer smoke keys
* hygiene result
* boundary statement

Compute hashes and update `docs/design/22_P0_STATUS_MATRIX.md` with the new P1 snapshot and P1 matrix row.

---

## Self-Review

Spec coverage:

* Backend endpoint and read-only service: Tasks 1 and 2.
* Typed refs and path containment: Task 1 tests and implementation.
* Bounded reads and binary metadata: Task 1.
* UI drawer and integration points: Tasks 3 and 4.
* Portable smoke keys and no-side-effect validation: Task 5.
* Checkpoint/status matrix: Task 6.

Boundary checks:

* No command whitelist.
* No dangerous-command blocker.
* No approval gate.
* No default redaction.
* No MiniMax call.
* No command execution.
* No new persistence table.
* No Graph / Task / Audit writes on artifact view.
* Path containment prevents case escape and config/env file reads.
