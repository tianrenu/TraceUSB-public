# Case Archive List / Download Management v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add read-only Case Archive history listing and bounded archive artifact download for the current case.

**Architecture:** Extend the existing `case_archive` service with a read-only list/resolver layer over `TRACEUSB_HOME/exports/case-archives/<case_id>/`. Add GET endpoints for list and bounded downloads, then expose the list in Investigation Notebook's existing Case Archive panel. Portable smoke verifies archive list visibility, bounded download, SHA256 consistency, and no side effects.

**Tech Stack:** Python + FastAPI + SQLModel test helpers, React + TypeScript + Ant Design, existing `scripts/smoke_portable.py`.

---

## File Structure

- Modify: `backend/app/services/case_archive.py`
  - Add `ARCHIVE_LIST_SCHEMA_VERSION`, `SIDE_EFFECTS_LIST`, `list_case_archives()`, `_archive_root()`, `_list_archive_item()`, `resolve_case_archive_download()`, and bounded archive artifact helpers.
- Modify: `backend/app/api/case_archives.py`
  - Add `GET /api/cases/{case_id}/archives`.
  - Add `GET /api/cases/{case_id}/archives/{archive_id}/download?artifact=manifest_json|manifest_md|zip`.
- Modify: `backend/tests/test_case_archive.py`
  - Add service/API tests for archive list, incomplete/invalid archive handling, bounded download, 404/400 behavior, and no-side-effect.
- Modify: `frontend/src/api/client.ts`
  - Add list response types, `listCaseArchives()`, and `caseArchiveDownloadUrl()`.
- Modify: `frontend/src/pages/InvestigationNotebook.tsx`
  - Load and render Case Archive history in the existing `CaseArchiveExportPanel`.
  - Add refresh and download actions.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Add source-level UI-state assertions for client contract and panel rendering.
- Modify: `scripts/smoke_portable.py`
  - Add archive list and download checks after Case Archive export.
- Modify: `backend/tests/test_smoke_portable_helpers.py`
  - Assert new smoke keys are exposed.
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
  - Add P1 status row and verification snapshot.
- Modify: `docs/dev/CURRENT_STATE.md`
  - Update current state after implementation and verification.

## Task 1: Backend Service And API

**Files:**
- Modify: `backend/tests/test_case_archive.py`
- Modify: `backend/app/services/case_archive.py`
- Modify: `backend/app/api/case_archives.py`

- [ ] **Step 1: Write failing service list test**

Append this test after existing export tests in `backend/tests/test_case_archive.py`:

```python
def test_list_case_archives_returns_exported_archive_metadata_without_side_effects(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-LIST")
    first = export_case_archive(runtime, workspace.case_id)
    second = export_case_archive(runtime, workspace.case_id)
    audit_before = list_audit_events(runtime, workspace.case_id)

    from app.services.case_archive import list_case_archives

    result = list_case_archives(runtime, workspace.case_id)

    audit_after = list_audit_events(runtime, workspace.case_id)
    assert result["schema_version"] == "traceusb.case_archive.list.v1"
    assert result["case_id"] == workspace.case_id
    assert result["archive_root_rel_path"] == f"exports/case-archives/{workspace.case_id}"
    assert result["side_effects"] == {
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
    assert audit_after == audit_before

    archives = result["archives"]
    assert [item["archive_id"] for item in archives] == [
        second["archive_id"],
        first["archive_id"],
    ]
    latest = archives[0]
    assert latest["status"] == "ready"
    assert latest["zip_rel_path"] == second["zip_rel_path"]
    assert latest["zip_sha256"] == second["zip_sha256"]
    assert latest["file_count"] == second["file_count"]
    assert latest["total_bytes"] == second["total_bytes"]
    assert latest["manifest_json_rel_path"] == second["manifest_json_rel_path"]
    assert latest["manifest_md_rel_path"] == second["manifest_md_rel_path"]
    assert latest["warnings"] == []
```

- [ ] **Step 2: Run service list test to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py::test_list_case_archives_returns_exported_archive_metadata_without_side_effects -q
Pop-Location
```

Expected: FAIL with `ImportError` or missing `list_case_archives`.

- [ ] **Step 3: Implement minimal list service**

In `backend/app/services/case_archive.py`, add constants near `SIDE_EFFECTS_RESTORE`:

```python
ARCHIVE_LIST_SCHEMA_VERSION = "traceusb.case_archive.list.v1"

SIDE_EFFECTS_LIST = {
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
```

Add these functions after `export_case_archive()`:

```python
def list_case_archives(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")

    archive_root = _archive_root(runtime, case_id)
    archives: list[dict[str, Any]] = []
    if archive_root.is_dir():
        for archive_dir in sorted(archive_root.iterdir()):
            if archive_dir.is_dir():
                archives.append(_list_archive_item(runtime, archive_root, archive_dir, case_id))

    archives.sort(
        key=lambda item: (str(item.get("created_at") or ""), str(item.get("archive_id") or "")),
        reverse=True,
    )
    return {
        "schema_version": ARCHIVE_LIST_SCHEMA_VERSION,
        "case_id": case_id,
        "archive_root_abs_path": str(archive_root.resolve()),
        "archive_root_rel_path": runtime.rel_to_home(archive_root).as_posix(),
        "archives": archives,
        "side_effects": dict(SIDE_EFFECTS_LIST),
    }


def _archive_root(runtime: RuntimePaths, case_id: str) -> Path:
    return runtime.traceusb_home / "exports" / "case-archives" / case_id


def _list_archive_item(
    runtime: RuntimePaths,
    archive_root: Path,
    archive_dir: Path,
    case_id: str,
) -> dict[str, Any]:
    archive_dir = archive_dir.resolve()
    _assert_archive_child(archive_root, archive_dir)
    manifest_json_path = archive_dir / "manifest.json"
    manifest_md_path = archive_dir / "manifest.md"
    zip_path = archive_dir / ARCHIVE_ZIP_NAME
    warnings: list[str] = []
    status = "ready"
    manifest: dict[str, Any] = {}

    if manifest_json_path.is_file():
        try:
            manifest = json.loads(manifest_json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            status = "invalid_manifest"
            warnings.append("manifest_json_invalid")
            manifest = {}
    else:
        status = "incomplete"
        warnings.append("manifest_json_missing")

    if manifest and manifest.get("schema_version") != SCHEMA_VERSION:
        status = "invalid_manifest"
        warnings.append("schema_version_mismatch")
    if manifest and manifest.get("case_id") != case_id:
        status = "invalid_manifest"
        warnings.append("case_id_mismatch")

    if not manifest_md_path.is_file():
        status = "incomplete" if status == "ready" else status
        warnings.append("manifest_md_missing")
    if not zip_path.is_file():
        status = "incomplete" if status == "ready" else status
        warnings.append("zip_missing")

    summary = manifest.get("summary") if isinstance(manifest.get("summary"), dict) else {}
    archive_id = str(manifest.get("archive_id") or archive_dir.name)
    created_at = str(manifest.get("created_at") or "")
    return {
        "archive_id": archive_id,
        "created_at": created_at,
        "status": status,
        "archive_dir_abs_path": str(archive_dir),
        "archive_dir_rel_path": runtime.rel_to_home(archive_dir).as_posix(),
        "manifest_json_abs_path": str(manifest_json_path.resolve()),
        "manifest_json_rel_path": runtime.rel_to_home(manifest_json_path).as_posix(),
        "manifest_json_sha256": _sha256_file(manifest_json_path) if manifest_json_path.is_file() else "",
        "manifest_md_abs_path": str(manifest_md_path.resolve()),
        "manifest_md_rel_path": runtime.rel_to_home(manifest_md_path).as_posix(),
        "manifest_md_sha256": _sha256_file(manifest_md_path) if manifest_md_path.is_file() else "",
        "zip_abs_path": str(zip_path.resolve()),
        "zip_rel_path": runtime.rel_to_home(zip_path).as_posix(),
        "zip_sha256": _sha256_file(zip_path) if zip_path.is_file() else "",
        "file_count": int(summary.get("file_count") or 0),
        "total_bytes": int(summary.get("total_bytes") or 0),
        "warnings": warnings,
    }


def _assert_archive_child(archive_root: Path, archive_dir: Path) -> None:
    resolved_root = archive_root.resolve()
    resolved_dir = archive_dir.resolve()
    try:
        rel = resolved_dir.relative_to(resolved_root)
    except ValueError as exc:
        raise CaseArchiveError("Case archive path escapes archive root.") from exc
    if len(rel.parts) != 1 or rel.parts[0] in {"", ".", ".."}:
        raise CaseArchiveError("Case archive path must be a direct archive child.")
```

- [ ] **Step 4: Run service list test to verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py::test_list_case_archives_returns_exported_archive_metadata_without_side_effects -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Write failing incomplete/invalid archive tests**

Append:

```python
def test_list_case_archives_marks_incomplete_and_invalid_archives(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-BAD")
    archive_root = tmp_path / "exports" / "case-archives" / workspace.case_id
    incomplete = archive_root / "CARCH-20260703T010203Z-incomplete"
    invalid = archive_root / "CARCH-20260703T010204Z-invalid"
    incomplete.mkdir(parents=True)
    invalid.mkdir(parents=True)
    (incomplete / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.case_archive.v1",
                "archive_id": incomplete.name,
                "case_id": workspace.case_id,
                "created_at": "2026-07-03T01:02:03+00:00",
                "summary": {"file_count": 1, "total_bytes": 2},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (invalid / "manifest.json").write_text("{not-json", encoding="utf-8")

    from app.services.case_archive import list_case_archives

    result = list_case_archives(runtime, workspace.case_id)
    by_id = {item["archive_id"]: item for item in result["archives"]}

    assert by_id[incomplete.name]["status"] == "incomplete"
    assert "manifest_md_missing" in by_id[incomplete.name]["warnings"]
    assert "zip_missing" in by_id[incomplete.name]["warnings"]
    assert by_id[invalid.name]["status"] == "invalid_manifest"
    assert "manifest_json_invalid" in by_id[invalid.name]["warnings"]
```

- [ ] **Step 6: Implement only what the test requires**

If Step 5 is already green from Step 3, do not add extra implementation. If it fails, adjust `_list_archive_item()` so:

```python
status = "incomplete" if a ready archive is missing manifest.md or zip
status = "invalid_manifest" if manifest JSON cannot parse
warnings include exact strings asserted in the tests
```

- [ ] **Step 7: Write failing download resolver/API tests**

Append:

```python
def test_case_archive_download_api_returns_bounded_manifest_and_zip(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-DL")
    archive_result = export_case_archive(RuntimePaths.from_home(tmp_path), workspace.case_id)
    client = TestClient(app)

    list_response = client.get(f"/api/cases/{workspace.case_id}/archives")
    assert list_response.status_code == 200
    listed = list_response.json()
    assert listed["archives"][0]["archive_id"] == archive_result["archive_id"]

    manifest_response = client.get(
        f"/api/cases/{workspace.case_id}/archives/{archive_result['archive_id']}/download",
        params={"artifact": "manifest_json"},
    )
    assert manifest_response.status_code == 200
    assert manifest_response.headers["content-type"].startswith("application/json")
    assert manifest_response.json()["archive_id"] == archive_result["archive_id"]

    zip_response = client.get(
        f"/api/cases/{workspace.case_id}/archives/{archive_result['archive_id']}/download",
        params={"artifact": "zip"},
    )
    assert zip_response.status_code == 200
    assert zip_response.headers["content-type"].startswith("application/zip")
    assert hashlib.sha256(zip_response.content).hexdigest() == archive_result["zip_sha256"]


def test_case_archive_download_api_rejects_bad_artifact_and_missing_archive(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-DL-ERR")
    client = TestClient(app)

    bad_artifact = client.get(
        f"/api/cases/{workspace.case_id}/archives/CARCH-20260703T000000Z-deadbeef/download",
        params={"artifact": "secrets"},
    )
    assert bad_artifact.status_code == 400

    missing = client.get(
        f"/api/cases/{workspace.case_id}/archives/CARCH-20260703T000000Z-deadbeef/download",
        params={"artifact": "zip"},
    )
    assert missing.status_code == 404


def test_resolve_case_archive_download_rejects_archive_id_traversal(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260703-ARCHIVE-TRAVERSAL")

    from app.services.case_archive import resolve_case_archive_download

    with pytest.raises(ValueError, match="archive_id"):
        resolve_case_archive_download(runtime, workspace.case_id, "../config", "zip")
```

Also add `import hashlib` at the top of `backend/tests/test_case_archive.py`.

- [ ] **Step 8: Run download tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py::test_case_archive_download_api_returns_bounded_manifest_and_zip tests/test_case_archive.py::test_case_archive_download_api_rejects_bad_artifact_and_missing_archive tests/test_case_archive.py::test_resolve_case_archive_download_rejects_archive_id_traversal -q
Pop-Location
```

Expected: FAIL with missing endpoint or missing resolver.

- [ ] **Step 9: Implement bounded download resolver**

In `backend/app/services/case_archive.py`, add:

```python
ARCHIVE_DOWNLOAD_ARTIFACTS = {
    "manifest_json": ("manifest.json", "application/json"),
    "manifest_md": ("manifest.md", "text/markdown; charset=utf-8"),
    "zip": (ARCHIVE_ZIP_NAME, "application/zip"),
}


def resolve_case_archive_download(
    runtime: RuntimePaths,
    case_id: str,
    archive_id: str,
    artifact: str,
) -> dict[str, str]:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    normalized_archive_id = archive_id.strip()
    _assert_archive_id(normalized_archive_id)
    if artifact not in ARCHIVE_DOWNLOAD_ARTIFACTS:
        raise ValueError(f"Unsupported case archive artifact: {artifact}")
    filename, media_type = ARCHIVE_DOWNLOAD_ARTIFACTS[artifact]
    archive_root = _archive_root(runtime, case_id)
    archive_dir = (archive_root / normalized_archive_id).resolve()
    _assert_archive_child(archive_root, archive_dir)
    path = (archive_dir / filename).resolve()
    try:
        path.relative_to(archive_dir)
    except ValueError as exc:
        raise CaseArchiveError("Case archive artifact escapes archive directory.") from exc
    if not path.is_file():
        raise FileNotFoundError(f"Case archive artifact not found: {artifact}")
    return {
        "path": str(path),
        "filename": filename,
        "media_type": media_type,
    }


def _assert_archive_id(value: str) -> None:
    if not re.fullmatch(r"CARCH-[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9_-]{8,32}", value):
        raise ValueError("archive_id must be a Case Archive ID.")
```

- [ ] **Step 10: Implement API endpoints**

In `backend/app/api/case_archives.py`, update imports:

```python
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
```

Import service functions:

```python
    list_case_archives,
    resolve_case_archive_download,
```

Add endpoints:

```python
@router.get("/cases/{case_id}/archives")
def list_case_archives_endpoint(case_id: str):
    try:
        return list_case_archives(resolve_runtime_paths(), case_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (CaseArchiveError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/cases/{case_id}/archives/{archive_id}/download")
def download_case_archive_artifact_endpoint(
    case_id: str,
    archive_id: str,
    artifact: str = Query("zip"),
):
    try:
        resolved = resolve_case_archive_download(
            resolve_runtime_paths(),
            case_id,
            archive_id,
            artifact,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (CaseArchiveError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(
        resolved["path"],
        media_type=resolved["media_type"],
        filename=resolved["filename"],
    )
```

- [ ] **Step 11: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py -q
Pop-Location
```

Expected: all `test_case_archive.py` tests pass.

- [ ] **Step 12: Commit backend service/API**

Run:

```powershell
git add backend/app/services/case_archive.py backend/app/api/case_archives.py backend/tests/test_case_archive.py
git commit -m "feat: list case archives"
```

## Task 2: Frontend Client And Investigation Notebook UI

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/InvestigationNotebook.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Write failing UI-state client test**

In `frontend/src/pages/__tests__/ui-state.test.mjs`, add:

```javascript
test("API client exposes Case Archive list and download contracts", () => {
  const source = readSource("api/client.ts");
  assert.match(source, /interface CaseArchiveListResponse/);
  assert.match(source, /interface CaseArchiveListItem/);
  assert.match(source, /function listCaseArchives/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/archives/);
  assert.match(source, /function caseArchiveDownloadUrl/);
  assert.match(source, /artifact=manifest_json/);
  assert.match(source, /artifact=zip/);
});
```

- [ ] **Step 2: Run UI-state client test to verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL because client types/functions do not exist.

- [ ] **Step 3: Add client types and functions**

In `frontend/src/api/client.ts`, add after `CaseArchiveRestoreResponse`:

```typescript
export interface CaseArchiveListItem {
  archive_id: string;
  created_at: string;
  status: "ready" | "incomplete" | "invalid_manifest" | string;
  archive_dir_abs_path: string;
  archive_dir_rel_path: string;
  manifest_json_abs_path: string;
  manifest_json_rel_path: string;
  manifest_json_sha256: string;
  manifest_md_abs_path: string;
  manifest_md_rel_path: string;
  manifest_md_sha256: string;
  zip_abs_path: string;
  zip_rel_path: string;
  zip_sha256: string;
  file_count: number;
  total_bytes: number;
  warnings: string[];
}

export interface CaseArchiveListResponse {
  schema_version: string;
  case_id: string;
  archive_root_abs_path: string;
  archive_root_rel_path: string;
  archives: CaseArchiveListItem[];
  side_effects: Record<string, boolean>;
}

export type CaseArchiveDownloadArtifact = "manifest_json" | "manifest_md" | "zip";
```

Add near `exportCaseArchive()`:

```typescript
export async function listCaseArchives(
  caseId: string
): Promise<CaseArchiveListResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/archives`);
  return readJsonOrThrow<CaseArchiveListResponse>(response, "case archive list");
}

export function caseArchiveDownloadUrl(
  caseId: string,
  archiveId: string,
  artifact: CaseArchiveDownloadArtifact
): string {
  const params = new URLSearchParams({ artifact });
  return `/api/cases/${encodeURIComponent(caseId)}/archives/${encodeURIComponent(
    archiveId
  )}/download?${params.toString()}`;
}
```

- [ ] **Step 4: Write failing Notebook UI-state test**

Add:

```javascript
test("InvestigationNotebook renders Case Archive history list and downloads", () => {
  const source = readSource("pages/InvestigationNotebook.tsx");
  assert.match(source, /listCaseArchives/);
  assert.match(source, /caseArchiveDownloadUrl/);
  assert.match(source, /Case Archive 历史/);
  assert.match(source, /Download ZIP/);
  assert.match(source, /manifest\.json/);
  assert.match(source, /manifest\.md/);
  assert.match(source, /Archive status/);
});
```

- [ ] **Step 5: Run UI-state tests to verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL because Notebook does not render archive history.

- [ ] **Step 6: Implement Notebook list UI**

In `frontend/src/pages/InvestigationNotebook.tsx`, update imports from `../api/client` to include:

```typescript
  CaseArchiveDownloadArtifact,
  CaseArchiveListResponse,
  caseArchiveDownloadUrl,
  listCaseArchives,
```

Add state near existing Case Archive export state:

```typescript
const [caseArchiveListLoading, setCaseArchiveListLoading] = useState(false);
const [caseArchiveList, setCaseArchiveList] =
  useState<CaseArchiveListResponse | null>(null);
```

Add loader:

```typescript
const refreshCaseArchives = async () => {
  setCaseArchiveListLoading(true);
  try {
    const payload = await listCaseArchives(notebook.case_id);
    setCaseArchiveList(payload);
  } catch (error) {
    message.error(error instanceof Error ? error.message : "Case Archive list 加载失败");
  } finally {
    setCaseArchiveListLoading(false);
  }
};
```

Add effect:

```typescript
useEffect(() => {
  void refreshCaseArchives();
}, [notebook.case_id]);
```

In `exportArchive()`, after `setCaseArchiveExportResult(payload);`, add:

```typescript
void refreshCaseArchives();
```

Update `CaseArchiveExportPanel` props:

```typescript
archives={caseArchiveList}
listLoading={caseArchiveListLoading}
onRefresh={() => void refreshCaseArchives()}
```

Update the component signature:

```typescript
function CaseArchiveExportPanel({
  loading,
  result,
  archives,
  listLoading,
  onExport,
  onRefresh
}: {
  loading: boolean;
  result: CaseArchiveExportResponse | null;
  archives: CaseArchiveListResponse | null;
  listLoading: boolean;
  onExport: () => void;
  onRefresh: () => void;
}) {
```

Inside the panel after export result block, add:

```tsx
<Divider />
<div className="panel-heading">
  <Typography.Title level={5}>Case Archive 历史</Typography.Title>
  <Button loading={listLoading} onClick={onRefresh}>
    刷新
  </Button>
</div>
<Typography.Text type="secondary" className="path-text">
  Root: {archives?.archive_root_rel_path ?? "exports/case-archives"}
</Typography.Text>
{archives && archives.archives.length > 0 ? (
  <List
    size="small"
    dataSource={archives.archives}
    renderItem={(item) => (
      <List.Item>
        <Space direction="vertical" size={4} className="full-width">
          <Space wrap>
            <Tag color="purple">{item.archive_id}</Tag>
            <Tag color={item.status === "ready" ? "green" : "orange"}>
              Archive status: {item.status}
            </Tag>
            <Tag>{item.file_count} files</Tag>
            <Tag>{item.total_bytes} bytes</Tag>
          </Space>
          <Typography.Text copyable className="path-text">
            ZIP: {item.zip_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            ZIP SHA256: {item.zip_sha256 || "missing"}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            manifest.json: {item.manifest_json_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            manifest.md: {item.manifest_md_rel_path}
          </Typography.Text>
          {item.warnings.length > 0 && (
            <Alert type="warning" showIcon message={item.warnings.join("；")} />
          )}
          <Space wrap>
            <Button
              href={caseArchiveDownloadUrl(archives.case_id, item.archive_id, "manifest_json")}
              target="_blank"
            >
              manifest.json
            </Button>
            <Button
              href={caseArchiveDownloadUrl(archives.case_id, item.archive_id, "manifest_md")}
              target="_blank"
            >
              manifest.md
            </Button>
            <Button
              type="primary"
              href={caseArchiveDownloadUrl(archives.case_id, item.archive_id, "zip")}
              target="_blank"
            >
              Download ZIP
            </Button>
          </Space>
        </Space>
      </List.Item>
    )}
  />
) : (
  <Empty description="暂无 Case Archive 历史" />
)}
```

Ensure `Divider` is imported from `antd` if not already present.

- [ ] **Step 7: Run frontend checks**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes; build exits 0 with only existing Vite chunk-size warning.

- [ ] **Step 8: Commit frontend work**

Run:

```powershell
git add frontend/src/api/client.ts frontend/src/pages/InvestigationNotebook.tsx frontend/src/pages/__tests__/ui-state.test.mjs
git commit -m "feat: show case archive history"
```

## Task 3: Portable Smoke Coverage

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `backend/tests/test_smoke_portable_helpers.py`

- [ ] **Step 1: Write failing smoke key test**

In `backend/tests/test_smoke_portable_helpers.py`, extend `test_smoke_portable_exposes_case_archive_keys()` expected keys with:

```python
        "case_archive_list_status",
        "case_archive_list_has_entry",
        "case_archive_list_sha256_present",
        "case_archive_list_file_count_present",
        "case_archive_list_manifest_json_download_status",
        "case_archive_list_manifest_md_download_status",
        "case_archive_list_zip_download_status",
        "case_archive_list_zip_sha256_matches_export",
        "case_archive_list_no_side_effect",
        "case_archive_list_path_bounded",
```

- [ ] **Step 2: Run smoke key test to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_case_archive_keys -q
Pop-Location
```

Expected: FAIL because keys are not present in `scripts/smoke_portable.py`.

- [ ] **Step 3: Add smoke archive list checks**

In `scripts/smoke_portable.py`, after `case_archive_export_status` and `case_archive_conflict_status` are collected, add GET requests:

```python
case_archive_list_status, _, case_archive_list_body = request(
    f"{base_url}/api/cases/{quote(args.case_id)}/archives"
)
case_archive_list_probe = json.loads(case_archive_list_body.decode("utf-8"))
case_archive_list_archives = case_archive_list_probe.get("archives", [])
case_archive_list_first = case_archive_list_archives[0] if case_archive_list_archives else {}
case_archive_list_archive_id = str(case_archive_list_first.get("archive_id", ""))
case_archive_list_manifest_json_download_status, _, case_archive_list_manifest_json_body = request(
    f"{base_url}/api/cases/{quote(args.case_id)}/archives/{quote(case_archive_list_archive_id)}/download?artifact=manifest_json"
)
case_archive_list_manifest_md_download_status, _, case_archive_list_manifest_md_body = request(
    f"{base_url}/api/cases/{quote(args.case_id)}/archives/{quote(case_archive_list_archive_id)}/download?artifact=manifest_md"
)
case_archive_list_zip_download_status, _, case_archive_list_zip_body = request(
    f"{base_url}/api/cases/{quote(args.case_id)}/archives/{quote(case_archive_list_archive_id)}/download?artifact=zip"
)
case_archive_list_post_graph_status, _, case_archive_list_post_graph_body = request(
    f"{base_url}/api/cases/{quote(args.case_id)}/graph"
)
case_archive_list_post_tasks_status, _, case_archive_list_post_tasks_body = request(
    f"{base_url}/api/cases/{quote(args.case_id)}/tasks"
)
case_archive_list_post_commands_status, _, case_archive_list_post_commands_body = request(
    f"{base_url}/api/cases/{quote(args.case_id)}/commands"
)
```

In the metrics section, compute:

```python
case_archive_list_manifest_json = json.loads(
    case_archive_list_manifest_json_body.decode("utf-8")
) if case_archive_list_manifest_json_download_status == 200 else {}
case_archive_list_has_entry = (
    case_archive_list_status == 200
    and case_archive_list_archive_id == str(case_archive.get("archive_id"))
)
case_archive_list_sha256_present = (
    str(case_archive_list_first.get("zip_sha256", "")) == str(case_archive.get("zip_sha256", ""))
    and len(str(case_archive_list_first.get("zip_sha256", ""))) == 64
)
case_archive_list_file_count_present = int(case_archive_list_first.get("file_count", 0) or 0) > 0
case_archive_list_zip_sha256_matches_export = (
    hashlib.sha256(case_archive_list_zip_body).hexdigest()
    == str(case_archive.get("zip_sha256", ""))
)
case_archive_list_manifest_readable = (
    case_archive_list_manifest_json.get("archive_id") == case_archive.get("archive_id")
    and b"# TraceUSB Case Archive" in case_archive_list_manifest_md_body
)
case_archive_list_no_side_effect = (
    case_archive_list_post_graph_status == 200
    and case_archive_list_post_tasks_status == 200
    and case_archive_list_post_commands_status == 200
    and json.loads(case_archive_list_post_graph_body.decode("utf-8")) == case_archive_post_graph
    and json.loads(case_archive_list_post_tasks_body.decode("utf-8")) == case_archive_post_tasks
    and json.loads(case_archive_list_post_commands_body.decode("utf-8")) == case_archive_post_commands
    and case_archive_list_probe.get("side_effects", {}).get("writes_files") is False
)
case_archive_list_path_bounded = (
    str(case_archive_list_first.get("zip_rel_path", "")).startswith(
        f"exports/case-archives/{args.case_id}/"
    )
    and str(case_archive_list_first.get("manifest_json_rel_path", "")).startswith(
        f"exports/case-archives/{args.case_id}/"
    )
)
```

Add all keys to the printed key dictionary and failure gate:

```python
"case_archive_list_status": case_archive_list_status,
"case_archive_list_has_entry": case_archive_list_has_entry,
"case_archive_list_sha256_present": case_archive_list_sha256_present,
"case_archive_list_file_count_present": case_archive_list_file_count_present,
"case_archive_list_manifest_json_download_status": case_archive_list_manifest_json_download_status,
"case_archive_list_manifest_md_download_status": case_archive_list_manifest_md_download_status,
"case_archive_list_zip_download_status": case_archive_list_zip_download_status,
"case_archive_list_zip_sha256_matches_export": case_archive_list_zip_sha256_matches_export,
"case_archive_list_manifest_readable": case_archive_list_manifest_readable,
"case_archive_list_no_side_effect": case_archive_list_no_side_effect,
"case_archive_list_path_bounded": case_archive_list_path_bounded,
```

Gate failure if any of these are false or download statuses are not 200.

- [ ] **Step 4: Run smoke helper focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_case_archive_keys -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260703-CARCH-LIST-SMOKE *> logs\portable-smoke-case-archive-list-20260703.txt
```

Expected output contains:

```text
case_archive_list_status=200
case_archive_list_has_entry=True
case_archive_list_manifest_json_download_status=200
case_archive_list_zip_sha256_matches_export=True
case_archive_list_no_side_effect=True
case_archive_list_path_bounded=True
```

If `dist\TraceUSB-portable` has not been rebuilt after backend/frontend changes, first run:

```powershell
scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime
```

- [ ] **Step 6: Commit smoke coverage**

Run:

```powershell
git add scripts/smoke_portable.py backend/tests/test_smoke_portable_helpers.py
git commit -m "test: cover case archive list in smoke"
```

## Task 4: Docs, Status, And Final Verification

**Files:**
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
- Modify: `docs/dev/CURRENT_STATE.md`

- [ ] **Step 1: Update status matrix**

Add a P1 section after Case Archive Export / Restore v1:

```markdown
## 2.21 P1 增量验证快照：Case Archive List / Download Management v1

本节记录 P1 Case Archive List / Download Management v1 增量切片验证。该切片只读列出当前 Case 的 Case Archive 历史并提供受限 manifest / ZIP download；不做删除、一键 restore、external cases_root、archive encryption / signature 或 cross-version migration。
```

Add evidence bullets using the actual command outputs from this run:

```markdown
* Backend focused tests：填入本轮实际 `pytest` 输出，例如 `N passed, 1 warning`；不得保留占位符。
* Frontend UI-state tests：填入本轮实际 `npm run test:ui-state` 输出；不得保留占位符。
* Frontend build：通过；仅有既有 Vite chunk-size warning。
* Embedded portable smoke：`case_archive_list_status=200`，`case_archive_list_has_entry=True`，`case_archive_list_zip_sha256_matches_export=True`，`case_archive_list_no_side_effect=True`。
```

Add P1 matrix row:

```markdown
| Case Archive List / Download Management v1 | `GET /api/cases/{case_id}/archives`, `GET /api/cases/{case_id}/archives/{archive_id}/download`, `backend/app/services/case_archive.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_case_archive.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, embedded portable smoke | `case_archive_list_status=200`, `case_archive_list_has_entry=True`, `case_archive_list_zip_sha256_matches_export=True`, `case_archive_list_no_side_effect=True`, `case_archive_list_path_bounded=True` | portable smoke verified |
```

- [ ] **Step 2: Update current state**

In `docs/dev/CURRENT_STATE.md`, add:

```markdown
* Case Archive List / Download Management v1
* 目标：只读列出当前 Case Archive 历史并提供 bounded manifest / ZIP download。
* 边界：不删除 archive；不一键 restore；不实现 external cases_root；不改变 Case Archive restore policy。
```

Update recent commits and verification evidence with actual results.

- [ ] **Step 3: Run final verification**

Run:

```powershell
git diff --check

Push-Location backend
python -m pytest tests/test_case_archive.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_case_archive_keys -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260703-CARCH-LIST-SMOKE *> logs\portable-smoke-case-archive-list-20260703-final.txt

git status --short
```

Expected:

```text
git diff --check exits 0
backend focused tests pass
frontend ui-state pass
frontend build exits 0
portable smoke exits 0 and prints case_archive_list_* keys
git status shows only intended docs changes before commit
```

- [ ] **Step 4: Commit docs/status**

Run:

```powershell
git add docs/design/22_P0_STATUS_MATRIX.md docs/dev/CURRENT_STATE.md
git commit -m "docs: record case archive list verification"
```

- [ ] **Step 5: Final git status**

Run:

```powershell
git status --short
git log --oneline -5
```

Expected: clean worktree or only intentionally untracked logs/artifacts that are not meant to be committed.

## Implementation Notes

- Keep this slice strictly read-only except for existing export action.
- Do not add archive delete, restore-from-list, active-case switching, signing, encryption, or external cases root.
- Do not expand `Artifact Viewer` to top-level `exports/`; use the dedicated archive download endpoint.
- Keep UI dense and operational; no landing-page or marketing layout.
- Do not expose any key values or `.env` content in logs, UI, docs, or archive metadata.
