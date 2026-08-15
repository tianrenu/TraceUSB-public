# Browser File Upload Import v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add single-file browser upload for raw Evidence import while preserving existing Evidence ID, SHA256, audit, raw preview, IOC summary, path, and portable runtime invariants.

**Architecture:** Add a focused backend upload staging service that streams multipart `UploadFile` bytes into `cases/<case_id>/imports/uploads/`, sanitizes filenames, enforces a size cap, then reuses `import_evidence_path`. The frontend adds a Log Import tab that sends `FormData` and reuses the existing result panel. Portable smoke verifies the endpoint in embedded runtime.

**Tech Stack:** Python + FastAPI `UploadFile`, pytest, React + TypeScript + Ant Design Upload, PowerShell portable build, Python portable smoke.

---

## File Structure

Create:

- `backend/app/services/upload_import.py`

Modify:

- `backend/app/api/imports.py`
- `backend/app/services/log_import.py`
- `backend/tests/test_log_import.py`
- `backend/tests/test_launcher.py`
- `backend/pyproject.toml`
- `packaging/requirements-runtime.txt`
- `frontend/src/api/client.ts`
- `frontend/src/pages/LogImport.tsx`
- `frontend/src/pages/__tests__/ui-state.test.mjs`
- `scripts/smoke_portable.py`
- `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- `docs/design/10_UI_WORKFLOW.md`
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- `docs/design/21_PORTABLE_PACKAGING.md`
- `docs/design/22_P0_STATUS_MATRIX.md`

No git commits: this workspace is not a git repository. Use test output and status matrix updates as checkpoint records.

---

### Task 0: Multipart Dependency Go / No-Go

**Files:**

- Modify: `backend/pyproject.toml`
- Modify: `packaging/requirements-runtime.txt`

- [ ] **Step 1: Confirm current dependency gap**

Run:

```powershell
python -c "import importlib.util; print(importlib.util.find_spec('multipart') is not None)"
build\embedded-python-runtime\python\python.exe -c "import importlib.util; print(importlib.util.find_spec('multipart') is not None)"
```

Expected before implementation:

```text
True
False
```

Interpretation: development Python has the package, prepared embedded runtime does not yet.

- [ ] **Step 2: Add runtime dependency**

In `backend/pyproject.toml`, add:

```toml
    "python-multipart>=0.0.20",
```

to `[project].dependencies`.

In `packaging/requirements-runtime.txt`, add:

```text
python-multipart>=0.0.20
```

- [ ] **Step 3: Defer embedded runtime verification until packaging task**

Do not manually patch the existing embedded runtime. The release path must prove dependency installation by rebuilding embedded runtime or portable output with the updated requirements and running smoke.

---

### Task 1: Backend Upload Service

**Files:**

- Create: `backend/app/services/upload_import.py`
- Modify: `backend/app/services/log_import.py`
- Test: `backend/tests/test_log_import.py`

- [ ] **Step 1: Write failing service tests**

Append tests to `backend/tests/test_log_import.py`:

```python
from io import BytesIO

from app.services.upload_import import (
    MAX_UPLOAD_BYTES,
    import_uploaded_file,
    safe_upload_filename,
)


def test_safe_upload_filename_ignores_paths_and_sanitizes_name():
    safe = safe_upload_filename(r"..\..\C:\tmp\evil file.csv")

    assert safe.endswith(".csv")
    assert "\\" not in safe
    assert "/" not in safe
    assert ".." not in safe
    assert "evil-file" in safe


def test_import_uploaded_file_streams_to_case_uploads_and_reuses_import_pipeline(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-upload", "Upload Case", "Lab")

    result = import_uploaded_file(
        runtime=runtime,
        case_id=case.case_id,
        source_type="generic_log",
        upload_filename="customer log.txt",
        file_obj=BytesIO(b"203.0.113.23 upload.example.net"),
    )

    assert result.evidence_id == "EV-20260630-0001"
    assert result.source_rel_path.startswith("cases/CASE-20260630-upload/imports/uploads/")
    assert result.stored_rel_path.startswith("cases/CASE-20260630-upload/evidence/raw/")
    assert result.ioc_summary["ipv4"] == ["203.0.113.23"]
    assert Path(result.source_abs_path).is_file()
    assert Path(result.stored_abs_path).is_file()
    assert Path(result.source_abs_path).resolve().is_relative_to(case.case_dir_abs.resolve())

    with create_session(case.case_dir_abs / "case.db") as session:
        evidence = session.get(EvidenceRecord, result.evidence_id)
        assert evidence is not None
        actions = [
            item.action_type
            for item in session.exec(select(AuditEventRecord)).all()
        ]
        assert "evidence.imported" in actions
        assert "ioc.extracted" in actions


def test_import_uploaded_file_deletes_stage_on_nat_contract_failure(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-uploadnat", "Upload NAT", "Lab")

    with pytest.raises(ValueError, match="missing required columns"):
        import_uploaded_file(
            runtime=runtime,
            case_id=case.case_id,
            source_type="firewall_log",
            upload_filename="bad-firewall.csv",
            file_obj=BytesIO(b"src_ip,dst_ip\n10.0.0.1,203.0.113.23\n"),
        )

    upload_dir = case.case_dir_abs / "imports" / "uploads"
    assert not list(upload_dir.glob("*"))
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.exec(select(EvidenceRecord)).all() == []


def test_import_uploaded_file_rejects_empty_upload(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-emptyup", "Upload Empty", "Lab")

    with pytest.raises(ValueError, match="uploaded file must not be empty"):
        import_uploaded_file(
            runtime=runtime,
            case_id=case.case_id,
            source_type="generic_log",
            upload_filename="empty.log",
            file_obj=BytesIO(b""),
        )


def test_import_uploaded_file_rejects_oversized_upload_and_deletes_partial(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bigup", "Upload Big", "Lab")

    with pytest.raises(ValueError, match="uploaded file exceeds maximum size"):
        import_uploaded_file(
            runtime=runtime,
            case_id=case.case_id,
            source_type="generic_log",
            upload_filename="too-big.log",
            file_obj=BytesIO(b"a" * (MAX_UPLOAD_BYTES + 1)),
        )

    upload_dir = case.case_dir_abs / "imports" / "uploads"
    assert not list(upload_dir.glob("*"))
```

- [ ] **Step 2: Run service tests and confirm failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py -q
Pop-Location
```

Expected: FAIL because `app.services.upload_import` does not exist.

- [ ] **Step 3: Make upload staging helper possible**

In `backend/app/services/log_import.py`, export the existing case workspace and source type helpers by keeping their current names stable:

```python
def validate_source_type(source_type: str) -> str:
    ...
```

No code change is needed if `validate_source_type`, `_require_case_workspace`, and `SAFE_FILENAME_PATTERN` remain importable.

- [ ] **Step 4: Implement upload service**

Create `backend/app/services/upload_import.py`:

```python
from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.services.log_import import (
    SAFE_FILENAME_PATTERN,
    ImportResult,
    _require_case_workspace,
    import_evidence_path,
    validate_source_type,
)


MAX_UPLOAD_BYTES = 100 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024


def safe_upload_filename(filename: str | None) -> str:
    if filename is None or not filename.strip():
        raise ValueError("uploaded filename must not be empty.")
    candidate = _basename(filename.strip())
    suffix = Path(candidate).suffix or ".bin"
    stem = Path(candidate).stem or "uploaded-evidence"
    safe_stem = SAFE_FILENAME_PATTERN.sub("-", stem).strip(".-") or "uploaded-evidence"
    safe_suffix = SAFE_FILENAME_PATTERN.sub("", suffix) or ".bin"
    return f"{safe_stem}-{uuid4().hex[:12]}{safe_suffix}"


def import_uploaded_file(
    runtime: RuntimePaths,
    case_id: str,
    source_type: str,
    upload_filename: str | None,
    file_obj: BinaryIO,
) -> ImportResult:
    validate_source_type(source_type)
    case_dir = _require_case_workspace(runtime, case_id)
    upload_dir = case_dir / "imports" / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    staged_path = upload_dir / safe_upload_filename(upload_filename)
    _assert_path_under(staged_path, upload_dir)

    try:
        total_size = _stream_to_file(file_obj, staged_path)
        if total_size == 0:
            raise ValueError("uploaded file must not be empty.")
        return import_evidence_path(
            runtime=runtime,
            case_id=case_id,
            source_path=staged_path,
            source_type=source_type,
        )
    except Exception:
        staged_path.unlink(missing_ok=True)
        raise


def _stream_to_file(file_obj: BinaryIO, destination: Path) -> int:
    total_size = 0
    with destination.open("wb") as output:
        while True:
            chunk = file_obj.read(UPLOAD_CHUNK_BYTES)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > MAX_UPLOAD_BYTES:
                raise ValueError(
                    f"uploaded file exceeds maximum size: {MAX_UPLOAD_BYTES} bytes"
                )
            output.write(chunk)
    return total_size


def _basename(filename: str) -> str:
    windows_name = PureWindowsPath(filename).name
    posix_name = PurePosixPath(windows_name).name
    return Path(posix_name).name


def _assert_path_under(path: Path, root: Path) -> None:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("uploaded file path escapes case upload directory.") from exc
```

- [ ] **Step 5: Run service tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py -q
Pop-Location
```

Expected: PASS.

---

### Task 2: Backend Upload API

**Files:**

- Modify: `backend/app/api/imports.py`
- Test: `backend/tests/test_log_import.py`

- [ ] **Step 1: Add failing API tests**

Append tests:

```python
def test_upload_evidence_api_imports_file_and_preserves_lineage(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260630-apiupload",
            "name": "API Upload Case",
            "customer_name": "Lab",
        },
    )

    response = client.post(
        "/api/imports/upload",
        data={"case_id": "CASE-20260630-apiupload", "source_type": "generic_log"},
        files={"file": ("browser upload.log", b"203.0.113.23 upload.example.net", "text/plain")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["evidence_id"] == "EV-20260630-0001"
    assert payload["source_rel_path"].startswith("cases/CASE-20260630-apiupload/imports/uploads/")
    assert payload["stored_rel_path"].startswith("cases/CASE-20260630-apiupload/evidence/raw/")
    assert payload["sha256"]
    assert payload["ioc_summary"]["ipv4"] == ["203.0.113.23"]


def test_upload_evidence_api_rejects_oversized_file_without_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260630-apiupbig",
            "name": "API Upload Big",
            "customer_name": "Lab",
        },
    )

    response = client.post(
        "/api/imports/upload",
        data={"case_id": "CASE-20260630-apiupbig", "source_type": "generic_log"},
        files={"file": ("too-big.log", b"a" * (MAX_UPLOAD_BYTES + 1), "text/plain")},
    )

    assert response.status_code == 413
    case_dir = tmp_path / "cases" / "CASE-20260630-apiupbig"
    with create_session(case_dir / "case.db") as session:
        assert session.exec(select(EvidenceRecord)).all() == []
```

- [ ] **Step 2: Run API upload tests and confirm failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py::test_upload_evidence_api_imports_file_and_preserves_lineage -q
Pop-Location
```

Expected: FAIL with 404 for missing endpoint.

- [ ] **Step 3: Implement FastAPI endpoint**

In `backend/app/api/imports.py`, update imports:

```python
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from app.services.upload_import import import_uploaded_file
```

Add endpoint:

```python
@router.post("/upload")
def upload_evidence(
    case_id: str = Form(...),
    source_type: str = Form("generic_log"),
    file: UploadFile = File(...),
):
    try:
        result = import_uploaded_file(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            source_type=source_type,
            upload_filename=file.filename,
            file_obj=file.file,
        )
        return asdict(result)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        detail = str(exc)
        if "exceeds maximum size" in detail:
            raise HTTPException(status_code=413, detail=detail) from exc
        raise HTTPException(status_code=400, detail=detail) from exc
    except (IsADirectoryError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        file.file.close()
```

- [ ] **Step 4: Run backend upload focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py -q
Pop-Location
```

Expected: PASS.

---

### Task 3: Frontend API and Log Import UI

**Files:**

- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/LogImport.tsx`
- Test: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Append tests:

```js
test("API client exposes browser upload Evidence contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface UploadEvidenceRequest/);
  assert.match(source, /file:\s*File/);
  assert.match(source, /export async function uploadEvidence/);
  assert.match(source, /new FormData\(\)/);
  assert.match(source, /\/api\/imports\/upload/);
  assert.doesNotMatch(source.match(/export async function uploadEvidence[\s\S]*?\n}/)?.[0] ?? "", /Content-Type/);
});

test("LogImport renders browser upload controls and copy", () => {
  const source = readSource("pages/LogImport.tsx");

  assert.match(source, /uploadEvidence/);
  assert.match(source, /浏览器上传 \/ Browser Upload/);
  assert.match(source, /Upload/);
  assert.match(source, /上传并导入 Evidence/);
  assert.match(source, /不自动写 Graph \/ Task \/ confirmed fact/);
});

test("LogImport clears selected upload file on Active Case change", () => {
  const source = readSource("pages/LogImport.tsx");
  const effectSource =
    source.match(/useEffect\(\(\) => \{[\s\S]*?pathForm\.setFieldsValue[\s\S]*?pasteForm\.setFieldsValue[\s\S]*?\}, \[caseId, pasteForm, pathForm[\s\S]*?\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setSelectedUploadFile\(null\)/);
  assert.match(effectSource, /setResult\(null\)/);
});
```

- [ ] **Step 2: Run UI-state tests and confirm failure**

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "browser upload|LogImport"
Pop-Location
```

Expected: FAIL because upload client and UI controls do not exist.

- [ ] **Step 3: Add frontend client upload function**

In `frontend/src/api/client.ts`, add:

```ts
export interface UploadEvidenceRequest {
  case_id: string;
  source_type: string;
  file: File;
}
```

Add function:

```ts
export async function uploadEvidence(
  request: UploadEvidenceRequest
): Promise<ImportedEvidenceResponse> {
  const formData = new FormData();
  formData.append("case_id", request.case_id);
  formData.append("source_type", request.source_type);
  formData.append("file", request.file);
  const response = await fetch("/api/imports/upload", {
    method: "POST",
    body: formData
  });
  return readJsonOrThrow<ImportedEvidenceResponse>(response, "evidence upload");
}
```

- [ ] **Step 4: Add LogImport upload state**

In `frontend/src/pages/LogImport.tsx`, update imports:

```ts
import { Upload } from "antd";
import { UploadOutlined } from "@ant-design/icons";
import {
  uploadEvidence,
  type UploadEvidenceRequest,
  ...
} from "../api/client";
import type { UploadFile } from "antd/es/upload/interface";
```

Add state:

```ts
const [uploadForm] = Form.useForm<Omit<UploadEvidenceRequest, "file">>();
const [selectedUploadFile, setSelectedUploadFile] = useState<File | null>(null);
```

On Active Case change, set:

```ts
uploadForm.setFieldsValue({ case_id: caseId, source_type: "generic_log" });
setSelectedUploadFile(null);
setResult(null);
setError(null);
setPromotedKeys(new Set());
```

- [ ] **Step 5: Add upload submit handler**

Add:

```ts
const handleUploadImport = async (values: Omit<UploadEvidenceRequest, "file">) => {
  if (!selectedUploadFile) {
    setError("请选择要上传的文件");
    return;
  }
  setImporting(true);
  setError(null);
  try {
    const payload = await uploadEvidence({
      case_id: values.case_id.trim(),
      source_type: values.source_type,
      file: selectedUploadFile
    });
    setResult(payload);
    setPromotedKeys(new Set());
    message.success(`${payload.evidence_id} 已上传并导入`);
  } catch (currentError) {
    setError(currentError instanceof Error ? currentError.message : "evidence upload failed");
  } finally {
    setImporting(false);
  }
};
```

- [ ] **Step 6: Add Browser Upload tab**

Add a tab before path import:

```tsx
{
  key: "upload",
  label: "浏览器上传 / Browser Upload",
  children: (
    <Row gutter={[16, 16]}>
      <Col xs={24} xl={9}>
        <div className="panel log-import-control-panel">
          <Alert
            type="info"
            showIcon
            message="浏览器上传 / Browser Upload"
            description="从浏览器选择单个 CSV / JSON / TXT / LOG / EVTX 文件上传为 raw Evidence。上传只创建 Evidence 与 Audit，不自动写 Graph / Task / confirmed fact。"
            className="workbench-alert"
          />
          <Form
            form={uploadForm}
            layout="vertical"
            onFinish={handleUploadImport}
            initialValues={{ case_id: caseId, source_type: "generic_log" }}
          >
            <Form.Item label="case_id" name="case_id" rules={[{ required: true, message: "请输入 case_id" }]}>
              <Input />
            </Form.Item>
            <Form.Item label="source_type" name="source_type" rules={[{ required: true, message: "请选择 source_type" }]}>
              <Select options={sourceTypeOptions} />
            </Form.Item>
            <Form.Item label="file">
              <Upload
                maxCount={1}
                beforeUpload={(file) => {
                  setSelectedUploadFile(file);
                  return false;
                }}
                onRemove={() => {
                  setSelectedUploadFile(null);
                }}
                fileList={
                  selectedUploadFile
                    ? [{ uid: "selected-upload", name: selectedUploadFile.name } as UploadFile]
                    : []
                }
              >
                <Button icon={<UploadOutlined />}>选择文件</Button>
              </Upload>
            </Form.Item>
            <Button block type="primary" htmlType="submit" icon={<UploadOutlined />} loading={importing}>
              上传并导入 Evidence
            </Button>
          </Form>
        </div>
      </Col>
      <Col xs={24} xl={15}>
        <ImportResultPanel importing={importing} result={result} promotedKeys={promotedKeys} onPromote={handlePromote} />
      </Col>
    </Row>
  )
}
```

- [ ] **Step 7: Run frontend focused tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "browser upload|LogImport"
Pop-Location
```

Expected: PASS.

---

### Task 4: Portable Smoke and Script Tests

**Files:**

- Modify: `scripts/smoke_portable.py`
- Modify: `backend/tests/test_launcher.py`

- [ ] **Step 1: Add failing launcher contract tests**

Append to `backend/tests/test_launcher.py`:

```python
def test_smoke_portable_checks_browser_upload_import():
    script = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")

    assert "/api/imports/upload" in script
    assert "upload_import_status" in script
    assert "upload_evidence_id_present" in script
    assert "upload_stored_rel_under_cases" in script
    assert "upload_source_rel_under_imports" in script
    assert "upload_audit_present" in script
```

- [ ] **Step 2: Run launcher focused tests and confirm failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_smoke_portable_checks_browser_upload_import -q
Pop-Location
```

Expected: FAIL until smoke is updated.

- [ ] **Step 3: Add multipart helper in smoke**

In `scripts/smoke_portable.py`, add a helper that sends multipart body using stdlib only:

```python
def multipart_request(url: str, fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[int, dict[str, str], bytes]:
    boundary = f"----TraceUSB{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.extend([
            f"--{boundary}\r\n".encode("utf-8"),
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode("utf-8"),
            str(value).encode("utf-8"),
            b"\r\n",
        ])
    for key, (filename, content, content_type) in files.items():
        chunks.extend([
            f"--{boundary}\r\n".encode("utf-8"),
            f'Content-Disposition: form-data; name="{key}"; filename="{filename}"\r\n'.encode("utf-8"),
            f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
            content,
            b"\r\n",
        ])
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(chunks)
    return request(
        "POST",
        url,
        body=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
```

Adjust exact signature to match existing `request()` helper.

- [ ] **Step 4: Add upload smoke flow**

After existing log import smoke, call:

```python
upload_import_status, _, upload_import_body = multipart_request(
    f"{BASE_URL}/api/imports/upload",
    fields={"case_id": args.case_id, "source_type": "generic_log"},
    files={
        "file": (
            "browser-upload.log",
            b"browser upload 203.0.113.23 upload.example.net",
            "text/plain",
        )
    },
)
upload_import = json.loads(upload_import_body.decode("utf-8"))
```

Compute:

```python
upload_evidence_id_present = str(upload_import.get("evidence_id", "")).startswith("EV-")
upload_sha256_len = len(str(upload_import.get("sha256", "")))
upload_stored_rel_under_cases = str(upload_import.get("stored_rel_path", "")).startswith(f"cases/{args.case_id}/evidence/raw/")
upload_source_rel_under_imports = str(upload_import.get("source_rel_path", "")).startswith(f"cases/{args.case_id}/imports/uploads/")
upload_ioc_summary_present = bool(upload_import.get("ioc_summary", {}).get("ipv4"))
upload_raw_preview_present = bool(upload_import.get("raw_preview"))
upload_audit_present = _audit_has_action(case_audit_events, "evidence.imported", upload_import.get("evidence_id"))
```

If audit is loaded later in the script, compute `upload_audit_present` after the final audit read.

Print and gate all upload keys.

- [ ] **Step 5: Run launcher focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py -q
Pop-Location
```

Expected: PASS.

---

### Task 5: Design Docs and Status Matrix

**Files:**

- Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update log import design**

Add after Built-in Generic Mapping Template v1:

```markdown
### 4.4 P1 实现补充：Browser File Upload Import v1

P1 增加 Browser File Upload Import v1，用于在 Log Import UI 中通过浏览器选择单个文件上传为 raw Evidence。

该能力只改变文件进入后端的方式。上传文件先流式写入 `cases/<case_id>/imports/uploads/`，随后复用现有 Evidence import pipeline，生成正常 Evidence ID、SHA256、raw preview、IOC summary、绝对路径、相对 `TRACEUSB_HOME` 路径和 audit。

v1 不支持 ZIP bundle、多文件批量、拖拽上传或进度条。ZIP bundle import 保留为后续 P1 v2。
```

- [ ] **Step 2: Update UI workflow**

Add in Log Import page section:

```text
P1 Browser File Upload Import v1 在 Log Import 页面提供 `浏览器上传 / Browser Upload` tab。用户选择单个文件后，后端将文件流式写入当前 case imports/uploads，再复用 raw Evidence import pipeline。上传不会自动写 Graph / Task / confirmed fact。
```

- [ ] **Step 3: Update endpoint docs**

Add:

```markdown
`POST /api/imports/upload`

Multipart 上传单个文件并导入为 raw Evidence。字段包括 `case_id`、`source_type` 和 `file`。后端必须流式写盘到 `cases/<case_id>/imports/uploads/`，消毒文件名并校验路径不逃逸 case workspace，然后复用 `import_evidence_path`。
```

- [ ] **Step 4: Update packaging docs**

Add `python-multipart` dependency note and smoke keys:

```text
upload_import_status=200
upload_evidence_id_present=True
upload_sha256_len=64
upload_stored_rel_under_cases=True
upload_source_rel_under_imports=True
upload_audit_present=True
```

- [ ] **Step 5: Update status matrix**

In `docs/design/22_P0_STATUS_MATRIX.md`, add P1 Browser File Upload Import v1 after verification. Before portable smoke, mark as focused verified only; after embedded portable smoke, mark as portable smoke verified.

---

### Task 6: Verification

**Files:**

- All changed files.

- [ ] **Step 1: Run focused backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py tests/test_launcher.py -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 2: Run frontend UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: PASS.

- [ ] **Step 3: Run frontend build**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected: PASS, existing Vite chunk-size warning acceptable.

- [ ] **Step 4: Run backend full tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Rebuild embedded runtime and portable package**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

build\embedded-python-runtime\python\python.exe -c "import importlib.util; print(importlib.util.find_spec('multipart') is not None)"

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime
```

Expected:

```text
True
```

for the embedded runtime multipart check, and portable build exits 0.

- [ ] **Step 6: Run embedded portable smoke**

Run:

```powershell
python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-20260630-UPLOAD-SMOKE
```

Expected: PASS with upload keys:

```text
upload_import_status=200
upload_evidence_id_present=True
upload_sha256_len=64
upload_stored_rel_under_cases=True
upload_source_rel_under_imports=True
upload_audit_present=True
```

- [ ] **Step 7: Hygiene checks**

Run:

```powershell
Test-Path dist\TraceUSB-portable\cases\CASE-20260630-UPLOAD-SMOKE
Get-ChildItem dist\TraceUSB-portable\config
netstat -ano | Select-String ':8765.*LISTENING'
rg -n "MiniMax_API_KEY=.+[A-Za-z0-9_-]{12,}" logs docs scripts backend config packaging launcher templates --glob "!frontend/node_modules/**" --glob "!build/**" --glob "!dist/**"
```

Expected:

* smoke case path: `False`
* config contains only `local.env.example`
* no `LISTENING`
* no real key values; test fake values or command strings are acceptable only if no real key is present

## Self-Review

* Spec coverage: all requirements in `2026-06-30-browser-file-upload-import-v1-design.md` map to tasks above.
* Scope control: ZIP bundle, multi-file upload, drag-and-drop, and progress bars are not implemented in this plan.
* Dependency handling: `python-multipart` is added to project and runtime dependencies and verified through embedded runtime rebuild.
* Evidence invariants: upload reuses `import_evidence_path`, preserving Evidence ID, SHA256, paths, raw preview, IOC summary, and audit behavior.
* Portable verification: smoke has explicit upload keys and status matrix update follows verification.
