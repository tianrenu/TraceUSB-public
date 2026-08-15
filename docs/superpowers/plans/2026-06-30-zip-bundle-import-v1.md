# ZIP Bundle Import v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a narrow ZIP Bundle Import path that uploads one ZIP, safely extracts supported files, imports them as raw Evidence, and records manifest plus audit without Graph / Task / confirmed fact side effects.

**Architecture:** Add a focused backend service `bundle_import.py` beside `upload_import.py`, expose it via `POST /api/imports/upload-bundle`, and reuse the existing raw Evidence import pipeline for every extracted regular file. The frontend extends Log Import with a ZIP Bundle tab and uses typed API client helpers; portable smoke verifies the full packaged flow.

**Tech Stack:** Python stdlib `zipfile`, FastAPI multipart upload, SQLite case DB, React + Vite + TypeScript + Ant Design, existing portable smoke script.

---

## File Structure

- Create: `backend/app/services/bundle_import.py`
  - Owns bundle ID allocation, ZIP staging, safe extraction, entry bounds, per-entry import, Evidence note lineage, manifest writing, and bundle audit.
- Modify: `backend/app/api/imports.py`
  - Adds `/api/imports/upload-bundle` endpoint and error mapping.
- Modify: `backend/tests/test_log_import.py`
  - Adds service and API tests for happy path, unsafe ZIP entries, nested ZIP skip, empty/damaged archives, oversized upload, side-effect invariants, and audit.
- Modify: `frontend/src/api/client.ts`
  - Adds bundle request/response types and `uploadBundleEvidence`.
- Modify: `frontend/src/pages/LogImport.tsx`
  - Adds ZIP Bundle Import tab, state, submit handler, and result renderer.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Adds static UI/client contract checks.
- Modify: `scripts/smoke_portable.py`
  - Adds deterministic ZIP upload smoke and result gates.
- Modify: `backend/tests/test_launcher.py`
  - Adds static smoke script contract test for bundle smoke keys.
- Modify docs:
  - `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  - `docs/design/10_UI_WORKFLOW.md`
  - `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - `docs/design/21_PORTABLE_PACKAGING.md`
  - `docs/design/22_P0_STATUS_MATRIX.md`

The repository is currently not a git repository. Replace commit steps with a local checkpoint: run the listed verification command and keep the plan checkbox updated.

---

## Task 1: Backend Tests for Bundle Import Service

**Files:**
- Modify: `backend/tests/test_log_import.py`
- Create later: `backend/app/services/bundle_import.py`

- [ ] **Step 1: Add imports for ZIP tests**

Add imports near the top of `backend/tests/test_log_import.py`:

```python
import zipfile
```

Extend service imports after implementation names are known:

```python
from app.services.bundle_import import (
    MAX_BUNDLE_UPLOAD_BYTES,
    import_uploaded_bundle,
)
```

- [ ] **Step 2: Write failing happy-path service test**

Add this test below the browser upload tests:

```python
def _zip_bytes(entries: dict[str, bytes]) -> BytesIO:
    payload = BytesIO()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    payload.seek(0)
    return payload


def test_import_uploaded_bundle_imports_entries_and_writes_manifest(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bundle", "Bundle Case", "Lab")

    result = import_uploaded_bundle(
        runtime=runtime,
        case_id=case.case_id,
        source_type="generic_log",
        upload_filename="incident.zip",
        file_obj=_zip_bytes(
            {
                "firewall/day1.csv": b"time,src_ip,dst_ip\n2026-06-30T01:00:00Z,10.0.0.5,203.0.113.23\n",
                "notes/readme.txt": b"customer note for upload.example.net",
            }
        ),
    )

    assert result.status == "completed"
    assert result.bundle_id == "BUNDLE-20260630-0001"
    assert len(result.imported) == 2
    assert result.skipped == []
    assert result.zip_rel_path.startswith("cases/CASE-20260630-bundle/imports/bundles/")
    assert result.manifest_rel_path.endswith("/manifest.json")
    assert Path(result.manifest_abs_path).is_file()
    assert len(result.manifest_sha256) == 64
    assert {item.evidence_id for item in result.imported} == {
        "EV-20260630-0001",
        "EV-20260630-0002",
    }
    assert all(item.stored_rel_path.startswith("cases/CASE-20260630-bundle/evidence/raw/") for item in result.imported)

    manifest = json.loads(Path(result.manifest_abs_path).read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "zip_bundle_import_v1"
    assert manifest["bundle_id"] == result.bundle_id
    assert manifest["imported"][0]["evidence_id"] == "EV-20260630-0001"

    with create_session(case.case_dir_abs / "case.db") as session:
        evidence = session.get(EvidenceRecord, "EV-20260630-0001")
        assert evidence is not None
        notes = json.loads(evidence.notes)
        assert notes["bundle_id"] == result.bundle_id
        assert notes["bundle_zip_entry"] == "firewall/day1.csv"
        actions = [item.action_type for item in session.exec(select(AuditEventRecord)).all()]
        assert "evidence.imported" in actions
        assert "ioc.extracted" in actions
        assert "import.bundle.completed" in actions
        assert session.exec(select(GraphNodeRecord)).all() == []
```

- [ ] **Step 3: Write failing unsafe-entry and nested-ZIP tests**

Add:

```python
def test_import_uploaded_bundle_skips_unsafe_and_nested_entries(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bunsafe", "Bundle Unsafe", "Lab")

    nested = BytesIO()
    with zipfile.ZipFile(nested, "w") as archive:
        archive.writestr("inside.txt", b"nested")

    result = import_uploaded_bundle(
        runtime=runtime,
        case_id=case.case_id,
        source_type="generic_log",
        upload_filename="unsafe.zip",
        file_obj=_zip_bytes(
            {
                "../escape.txt": b"escape",
                "C:/escape.txt": b"drive",
                "nested/child.zip": nested.getvalue(),
                "ok/log.txt": b"203.0.113.23",
            }
        ),
    )

    assert result.status == "partial"
    assert len(result.imported) == 1
    skipped_reasons = {item.reason for item in result.skipped}
    assert "unsafe_path" in skipped_reasons
    assert "nested_zip_not_supported" in skipped_reasons
    assert not (case.case_dir_abs.parent / "escape.txt").exists()
```

- [ ] **Step 4: Write failing damaged, empty, and oversized tests**

Add:

```python
def test_import_uploaded_bundle_returns_empty_for_zip_without_importable_files(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bempty", "Bundle Empty", "Lab")

    result = import_uploaded_bundle(
        runtime=runtime,
        case_id=case.case_id,
        source_type="generic_log",
        upload_filename="empty.zip",
        file_obj=_zip_bytes({}),
    )

    assert result.status == "empty"
    assert result.imported == []
    assert result.skipped == []
    assert Path(result.manifest_abs_path).is_file()


def test_import_uploaded_bundle_rejects_damaged_zip(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bbadzip", "Bundle Bad", "Lab")

    with pytest.raises(ValueError, match="uploaded bundle must be a valid ZIP"):
        import_uploaded_bundle(
            runtime=runtime,
            case_id=case.case_id,
            source_type="generic_log",
            upload_filename="bad.zip",
            file_obj=BytesIO(b"not a zip"),
        )


def test_import_uploaded_bundle_rejects_oversized_upload_and_deletes_partial(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bbig", "Bundle Big", "Lab")

    with pytest.raises(ValueError, match="uploaded bundle exceeds maximum size"):
        import_uploaded_bundle(
            runtime=runtime,
            case_id=case.case_id,
            source_type="generic_log",
            upload_filename="too-big.zip",
            file_obj=BytesIO(b"a" * (MAX_BUNDLE_UPLOAD_BYTES + 1)),
        )

    bundle_root = case.case_dir_abs / "imports" / "bundles"
    assert not list(bundle_root.rglob("too-big*")) if bundle_root.exists() else True
```

- [ ] **Step 5: Run tests and verify failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py -q
Pop-Location
```

Expected: fail with `ModuleNotFoundError: No module named 'app.services.bundle_import'` or missing `import_uploaded_bundle`.

---

## Task 2: Implement Backend Bundle Import Service

**Files:**
- Create: `backend/app/services/bundle_import.py`
- Modify if needed: `backend/tests/test_log_import.py`

- [ ] **Step 1: Create service data structures and constants**

Create `backend/app/services/bundle_import.py` with:

```python
from __future__ import annotations

import json
import re
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, BinaryIO

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.log_import import (
    SAFE_FILENAME_PATTERN,
    ImportResult,
    _require_case_workspace,
    import_evidence_path,
    validate_source_type,
)
from app.services.upload_import import UPLOAD_CHUNK_BYTES


MAX_BUNDLE_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_BUNDLE_ENTRY_COUNT = 200
MAX_BUNDLE_ENTRY_BYTES = 100 * 1024 * 1024
MAX_BUNDLE_TOTAL_BYTES = 500 * 1024 * 1024
MAX_BUNDLE_COMPRESSION_RATIO = 100
BUNDLE_SCHEMA_VERSION = "zip_bundle_import_v1"


@dataclass(frozen=True)
class BundleSkippedEntry:
    zip_entry: str
    reason: str
    detail: str = ""


@dataclass(frozen=True)
class BundleImportedEntry:
    zip_entry: str
    extracted_abs_path: str
    extracted_rel_path: str
    evidence_id: str
    source_type: str
    stored_abs_path: str
    stored_rel_path: str
    sha256: str
    detected_format: str
    ioc_summary: dict[str, list[str]]
    warnings: list[str]


@dataclass(frozen=True)
class BundleImportResult:
    case_id: str
    bundle_id: str
    status: str
    source_type: str
    original_filename: str
    zip_abs_path: str
    zip_rel_path: str
    zip_sha256: str
    zip_size: int
    manifest_abs_path: str
    manifest_rel_path: str
    manifest_sha256: str
    imported: list[BundleImportedEntry]
    skipped: list[BundleSkippedEntry]
    warnings: list[str]
    audit: dict[str, str | None]
```

- [ ] **Step 2: Implement public import function**

Add:

```python
def import_uploaded_bundle(
    runtime: RuntimePaths,
    case_id: str,
    source_type: str,
    upload_filename: str | None,
    file_obj: BinaryIO,
) -> BundleImportResult:
    normalized_source_type = validate_source_type(source_type)
    case_dir = _require_case_workspace(runtime, case_id)
    bundle_id = _next_bundle_id(case_dir, case_id)
    bundle_root = case_dir / "imports" / "bundles" / bundle_id
    source_dir = bundle_root / "source"
    extracted_dir = bundle_root / "extracted"
    source_dir.mkdir(parents=True, exist_ok=True)
    extracted_dir.mkdir(parents=True, exist_ok=True)

    original_filename = _safe_zip_filename(upload_filename)
    staged_zip = source_dir / original_filename
    _assert_path_under(staged_zip, source_dir)

    try:
        total_size = _stream_to_file(file_obj, staged_zip)
        if total_size == 0:
            raise ValueError("uploaded bundle must not be empty.")
        if staged_zip.suffix.lower() != ".zip" or not zipfile.is_zipfile(staged_zip):
            raise ValueError("uploaded bundle must be a valid ZIP archive.")

        imported, skipped, warnings = _extract_and_import_entries(
            runtime=runtime,
            case_id=case_id,
            case_dir=case_dir,
            bundle_id=bundle_id,
            bundle_root=bundle_root,
            source_zip=staged_zip,
            extracted_dir=extracted_dir,
            source_type=normalized_source_type,
        )
        status = _bundle_status(imported, skipped, warnings)
        manifest_abs_path, manifest_rel_path, manifest_sha256 = _write_manifest(
            runtime=runtime,
            case_id=case_id,
            case_dir=case_dir,
            bundle_id=bundle_id,
            status=status,
            source_type=normalized_source_type,
            original_filename=original_filename,
            staged_zip=staged_zip,
            imported=imported,
            skipped=skipped,
            warnings=warnings,
        )
        _attach_manifest_lineage(case_dir, imported, manifest_rel_path)
        audit_id = _write_bundle_audit(
            case_dir=case_dir,
            case_id=case_id,
            bundle_id=bundle_id,
            status=status,
            imported=imported,
            skipped=skipped,
            warnings=warnings,
            manifest_rel_path=manifest_rel_path,
        )
        _update_manifest_audit_id(Path(manifest_abs_path), audit_id)
        manifest_sha256 = _sha256_file(Path(manifest_abs_path))
        return BundleImportResult(
            case_id=case_id,
            bundle_id=bundle_id,
            status=status,
            source_type=normalized_source_type,
            original_filename=original_filename,
            zip_abs_path=str(staged_zip.resolve()),
            zip_rel_path=runtime.relative_to_home(staged_zip),
            zip_sha256=_sha256_file(staged_zip),
            zip_size=staged_zip.stat().st_size,
            manifest_abs_path=manifest_abs_path,
            manifest_rel_path=manifest_rel_path,
            manifest_sha256=manifest_sha256,
            imported=imported,
            skipped=skipped,
            warnings=warnings,
            audit={"action_type": "import.bundle.completed", "audit_id": audit_id},
        )
    except Exception:
        if staged_zip.exists() and staged_zip.stat().st_size > MAX_BUNDLE_UPLOAD_BYTES:
            staged_zip.unlink(missing_ok=True)
        raise
```

- [ ] **Step 3: Implement streaming, ID allocation, path helpers**

Add helpers:

```python
def _stream_to_file(file_obj: BinaryIO, destination: Path) -> int:
    total_size = 0
    with destination.open("wb") as output:
        while True:
            chunk = file_obj.read(UPLOAD_CHUNK_BYTES)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > MAX_BUNDLE_UPLOAD_BYTES:
                raise ValueError(f"uploaded bundle exceeds maximum size: {MAX_BUNDLE_UPLOAD_BYTES} bytes")
            output.write(chunk)
    return total_size


def _next_bundle_id(case_dir: Path, case_id: str) -> str:
    match = re.match(r"^CASE-(\d{8})-", case_id)
    if not match:
        raise ValueError("case_id must include date segment CASE-YYYYMMDD-*.")
    case_date = match.group(1)
    bundle_root = case_dir / "imports" / "bundles"
    max_sequence = 0
    if bundle_root.is_dir():
        pattern = re.compile(rf"^BUNDLE-{case_date}-(\d{{4}})$")
        for child in bundle_root.iterdir():
            current = pattern.fullmatch(child.name)
            if current:
                max_sequence = max(max_sequence, int(current.group(1)))
    return f"BUNDLE-{case_date}-{max_sequence + 1:04d}"


def _safe_zip_filename(filename: str | None) -> str:
    if filename is None or not filename.strip():
        raise ValueError("uploaded bundle filename must not be empty.")
    candidate = Path(PurePosixPath(PureWindowsPath(filename.strip()).name).name)
    stem = SAFE_FILENAME_PATTERN.sub("-", candidate.stem).strip(".-") or "bundle"
    return f"{stem}.zip"


def _assert_path_under(path: Path, root: Path) -> None:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("bundle path escapes expected directory.") from exc
```

- [ ] **Step 4: Implement safe extraction and per-entry import**

Add:

```python
def _extract_and_import_entries(
    runtime: RuntimePaths,
    case_id: str,
    case_dir: Path,
    bundle_id: str,
    bundle_root: Path,
    source_zip: Path,
    extracted_dir: Path,
    source_type: str,
) -> tuple[list[BundleImportedEntry], list[BundleSkippedEntry], list[str]]:
    imported: list[BundleImportedEntry] = []
    skipped: list[BundleSkippedEntry] = []
    warnings: list[str] = []
    total_extracted = 0
    seen_outputs: set[Path] = set()

    with zipfile.ZipFile(source_zip) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_BUNDLE_ENTRY_COUNT:
            warnings.append(f"entry count exceeds limit {MAX_BUNDLE_ENTRY_COUNT}; extra entries skipped")
        for index, info in enumerate(infos):
            if index >= MAX_BUNDLE_ENTRY_COUNT:
                skipped.append(BundleSkippedEntry(info.filename, "entry_count_exceeded"))
                continue
            if info.is_dir():
                continue
            safe_rel = _safe_entry_relative_path(info.filename)
            if safe_rel is None:
                skipped.append(BundleSkippedEntry(info.filename, "unsafe_path"))
                continue
            if safe_rel.suffix.lower() == ".zip":
                skipped.append(BundleSkippedEntry(info.filename, "nested_zip_not_supported"))
                continue
            if info.file_size > MAX_BUNDLE_ENTRY_BYTES:
                skipped.append(BundleSkippedEntry(info.filename, "entry_too_large"))
                continue
            if info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_BUNDLE_COMPRESSION_RATIO:
                skipped.append(BundleSkippedEntry(info.filename, "compression_ratio_exceeded"))
                continue

            output_path = _dedupe_output_path(extracted_dir / safe_rel, seen_outputs)
            _assert_path_under(output_path, extracted_dir)
            output_path.parent.mkdir(parents=True, exist_ok=True)

            written = 0
            with archive.open(info, "r") as source, output_path.open("wb") as target:
                while True:
                    chunk = source.read(UPLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    written += len(chunk)
                    total_extracted += len(chunk)
                    if written > MAX_BUNDLE_ENTRY_BYTES:
                        skipped.append(BundleSkippedEntry(info.filename, "entry_too_large"))
                        target.close()
                        output_path.unlink(missing_ok=True)
                        break
                    if total_extracted > MAX_BUNDLE_TOTAL_BYTES:
                        skipped.append(BundleSkippedEntry(info.filename, "total_size_exceeded"))
                        target.close()
                        output_path.unlink(missing_ok=True)
                        warnings.append(f"total extracted bytes exceeded limit {MAX_BUNDLE_TOTAL_BYTES}; extraction stopped")
                        return imported, skipped, warnings
                    target.write(chunk)
            if not output_path.exists():
                continue

            result = import_evidence_path(runtime, case_id, output_path, source_type)
            _attach_bundle_lineage(case_dir, result.evidence_id, bundle_id, runtime.relative_to_home(source_zip), info.filename, "")
            imported.append(_imported_entry(runtime, info.filename, output_path, result))

    return imported, skipped, warnings
```

- [ ] **Step 5: Implement entry path, manifest, lineage, and audit helpers**

Add:

```python
def _safe_entry_relative_path(entry_name: str) -> Path | None:
    normalized = entry_name.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or not normalized.strip():
        return None
    if PureWindowsPath(normalized).drive or normalized.startswith("//"):
        return None
    if any(part in {"", ".", ".."} for part in pure.parts):
        return None
    safe_parts = [SAFE_FILENAME_PATTERN.sub("-", part).strip(".-") or "entry" for part in pure.parts]
    return Path(*safe_parts)


def _dedupe_output_path(path: Path, seen_outputs: set[Path]) -> Path:
    candidate = path
    index = 1
    while candidate.resolve() in seen_outputs or candidate.exists():
        candidate = path.with_name(f"{path.stem}-{index}{path.suffix}")
        index += 1
    seen_outputs.add(candidate.resolve())
    return candidate


def _imported_entry(runtime: RuntimePaths, zip_entry: str, extracted_path: Path, result: ImportResult) -> BundleImportedEntry:
    return BundleImportedEntry(
        zip_entry=zip_entry,
        extracted_abs_path=str(extracted_path.resolve()),
        extracted_rel_path=runtime.relative_to_home(extracted_path),
        evidence_id=result.evidence_id,
        source_type=result.source_type,
        stored_abs_path=result.stored_abs_path,
        stored_rel_path=result.stored_rel_path,
        sha256=result.sha256,
        detected_format=result.detected_format,
        ioc_summary=result.ioc_summary,
        warnings=result.warnings,
    )


def _attach_bundle_lineage(case_dir: Path, evidence_id: str, bundle_id: str, zip_rel_path: str, zip_entry: str, manifest_rel_path: str) -> None:
    with create_session(case_dir / "case.db") as session:
        evidence = session.get(EvidenceRecord, evidence_id)
        if evidence is None:
            raise FileNotFoundError(f"Evidence not found after bundle import: {evidence_id}")
        notes = json.loads(evidence.notes or "{}")
        notes.update(
            {
                "bundle_id": bundle_id,
                "bundle_source_zip_rel_path": zip_rel_path,
                "bundle_zip_entry": zip_entry,
                "bundle_manifest_rel_path": manifest_rel_path,
            }
        )
        evidence.notes = json.dumps(notes, ensure_ascii=False, sort_keys=True)
        session.add(evidence)
        session.commit()
```

Complete `_write_manifest`, `_attach_manifest_lineage`, `_write_bundle_audit`, `_update_manifest_audit_id`, `_sha256_file`, and `_bundle_status` using `asdict()` for dataclasses and `runtime.relative_to_home(path)` for rel paths.

- [ ] **Step 6: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py -q
Pop-Location
```

Expected: all `test_log_import.py` tests pass.

---

## Task 3: API Endpoint for ZIP Bundle Upload

**Files:**
- Modify: `backend/app/api/imports.py`
- Modify: `backend/tests/test_log_import.py`

- [ ] **Step 1: Add failing API test**

Add:

```python
def test_upload_bundle_api_imports_zip_and_returns_manifest(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260630-apibundle",
            "name": "API Bundle Case",
            "customer_name": "Lab",
        },
    )

    response = client.post(
        "/api/imports/upload-bundle",
        data={"case_id": "CASE-20260630-apibundle", "source_type": "generic_log"},
        files={"file": ("incident.zip", _zip_bytes({"a.log": b"203.0.113.23"}).getvalue(), "application/zip")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["bundle_id"] == "BUNDLE-20260630-0001"
    assert payload["status"] == "completed"
    assert payload["imported"][0]["evidence_id"] == "EV-20260630-0001"
    assert payload["manifest_rel_path"].startswith("cases/CASE-20260630-apibundle/imports/bundles/")
```

- [ ] **Step 2: Add endpoint implementation**

In `backend/app/api/imports.py`, import:

```python
from app.services.bundle_import import import_uploaded_bundle
```

Add endpoint after `/upload`:

```python
@router.post("/upload-bundle")
def upload_bundle(
    case_id: str = Form(...),
    source_type: str = Form("generic_log"),
    file: UploadFile = File(...),
):
    try:
        result = import_uploaded_bundle(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            source_type=source_type,
            upload_filename=file.filename,
            file_obj=file.file,
        )
        return asdict(result)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except IsADirectoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        detail = str(exc)
        if "exceeds maximum size" in detail:
            raise HTTPException(status_code=413, detail=detail) from exc
        raise HTTPException(status_code=400, detail=detail) from exc
    finally:
        file.file.close()
```

- [ ] **Step 3: Run API focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py -q
Pop-Location
```

Expected: pass.

---

## Task 4: Frontend API Client and UI

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/LogImport.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing frontend static tests**

Add to `ui-state.test.mjs`:

```javascript
test("API client exposes ZIP Bundle Import contract", () => {
  const source = readSource("api/client.ts");
  const uploadFunctionSource =
    source.match(/export async function uploadBundleEvidence[\s\S]*?\n}/)?.[0] ?? "";

  assert.match(source, /export interface UploadBundleRequest/);
  assert.match(source, /export interface BundleImportResponse/);
  assert.match(source, /imported:\s*BundleImportedEntry\[\]/);
  assert.match(source, /skipped:\s*BundleSkippedEntry\[\]/);
  assert.match(source, /export async function uploadBundleEvidence/);
  assert.match(uploadFunctionSource, /new FormData\(\)/);
  assert.match(uploadFunctionSource, /\/api\/imports\/upload-bundle/);
  assert.doesNotMatch(uploadFunctionSource, /Content-Type/);
});

test("LogImport renders ZIP Bundle Import controls and result copy", () => {
  const source = readPageSource("LogImport.tsx");

  assert.match(source, /uploadBundleEvidence/);
  assert.match(source, /ZIP 包导入 \/ ZIP Bundle Import/);
  assert.match(source, /上传 ZIP 并导入 Evidence/);
  assert.match(source, /Bundle Manifest/);
  assert.match(source, /不自动写 Graph \/ Task \/ confirmed fact/);
});

test("LogImport clears selected bundle file on Active Case change", () => {
  const source = readPageSource("LogImport.tsx");
  const effectSource =
    source.match(/useEffect\(\(\) => \{[\s\S]*?setSelectedUploadFile\(null\)[\s\S]*?\}, \[caseId, pasteForm, pathForm[\s\S]*?\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setSelectedBundleFile\(null\)/);
  assert.match(effectSource, /setBundleResult\(null\)/);
});
```

- [ ] **Step 2: Add client types and function**

In `client.ts`, add:

```typescript
export interface UploadBundleRequest {
  case_id: string;
  source_type: string;
  file: File;
}

export interface BundleSkippedEntry {
  zip_entry: string;
  reason: string;
  detail?: string;
}

export interface BundleImportedEntry {
  zip_entry: string;
  extracted_abs_path: string;
  extracted_rel_path: string;
  evidence_id: string;
  source_type: string;
  stored_abs_path: string;
  stored_rel_path: string;
  sha256: string;
  detected_format: string;
  ioc_summary: Record<string, string[]>;
  warnings: string[];
}

export interface BundleImportResponse {
  case_id: string;
  bundle_id: string;
  status: string;
  source_type: string;
  original_filename: string;
  zip_abs_path: string;
  zip_rel_path: string;
  zip_sha256: string;
  zip_size: number;
  manifest_abs_path: string;
  manifest_rel_path: string;
  manifest_sha256: string;
  imported: BundleImportedEntry[];
  skipped: BundleSkippedEntry[];
  warnings: string[];
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export async function uploadBundleEvidence(
  request: UploadBundleRequest
): Promise<BundleImportResponse> {
  const formData = new FormData();
  formData.append("case_id", request.case_id);
  formData.append("source_type", request.source_type);
  formData.append("file", request.file);
  const response = await fetch("/api/imports/upload-bundle", {
    method: "POST",
    body: formData
  });
  return readJsonOrThrow<BundleImportResponse>(response, "bundle upload");
}
```

- [ ] **Step 3: Add LogImport state and handler**

In `LogImport.tsx`, import `Alert`, `Table`, `Upload` already exists; add API imports:

```typescript
  uploadBundleEvidence,
  type BundleImportResponse,
  type UploadBundleRequest
```

Add state:

```typescript
const [bundleForm] = Form.useForm<Omit<UploadBundleRequest, "file">>();
const [selectedBundleFile, setSelectedBundleFile] = useState<File | null>(null);
const [bundleResult, setBundleResult] = useState<BundleImportResponse | null>(null);
```

Update case-change effect:

```typescript
bundleForm.setFieldsValue({ case_id: caseId, source_type: "generic_log" });
setSelectedBundleFile(null);
setBundleResult(null);
```

Add submit handler:

```typescript
const handleBundleImport = async (
  values: Omit<UploadBundleRequest, "file">
) => {
  if (!selectedBundleFile) {
    setError("请选择要上传的 ZIP 文件");
    return;
  }
  setImporting(true);
  setError(null);
  try {
    const payload = await uploadBundleEvidence({
      case_id: values.case_id.trim(),
      source_type: values.source_type,
      file: selectedBundleFile
    });
    setBundleResult(payload);
    setResult(null);
    setPromotedKeys(new Set());
    message.success(`${payload.bundle_id} 已导入 ${payload.imported.length} 条 Evidence`);
  } catch (currentError) {
    setError(currentError instanceof Error ? currentError.message : "bundle upload failed");
  } finally {
    setImporting(false);
  }
};
```

- [ ] **Step 4: Add ZIP tab and result component**

Add a `Tabs` item before single-file Browser Upload:

```tsx
{
  key: "bundle",
  label: "ZIP 包导入 / ZIP Bundle Import",
  children: (
    <Row gutter={[16, 16]}>
      <Col xs={24} xl={9}>
        <div className="panel log-import-control-panel">
          <Alert
            type="info"
            showIcon
            message="ZIP Bundle Import"
            description="上传一个 ZIP 包，逐个文件导入为 raw Evidence，写入 Bundle Manifest 和 Audit；不自动写 Graph / Task / confirmed fact。"
            className="workbench-alert"
          />
          <Form form={bundleForm} layout="vertical" onFinish={handleBundleImport}>
            <Form.Item label="case_id" name="case_id" rules={[{ required: true, message: "请输入 case_id" }]}>
              <Input />
            </Form.Item>
            <Form.Item label="source_type" name="source_type" rules={[{ required: true, message: "请选择 source_type" }]}>
              <Select options={sourceTypeOptions} />
            </Form.Item>
            <Form.Item label="zip_file">
              <Upload
                maxCount={1}
                accept=".zip,application/zip"
                beforeUpload={(file) => {
                  setSelectedBundleFile(file);
                  return false;
                }}
                onRemove={() => setSelectedBundleFile(null)}
                fileList={
                  selectedBundleFile
                    ? ([{ uid: "selected-bundle", name: selectedBundleFile.name }] as AntUploadFile[])
                    : []
                }
              >
                <Button icon={<UploadOutlined />}>选择 ZIP</Button>
              </Upload>
            </Form.Item>
            <Button block type="primary" htmlType="submit" icon={<UploadOutlined />} loading={importing}>
              上传 ZIP 并导入 Evidence
            </Button>
          </Form>
        </div>
      </Col>
      <Col xs={24} xl={15}>
        <BundleImportResultPanel importing={importing} result={bundleResult} />
      </Col>
    </Row>
  )
}
```

Add `BundleImportResultPanel` and `BundleImportResultView` below `ImportResultPanel`. Use Ant Design `Descriptions`, `Tag`, and two `Table` components for imported and skipped entries.

- [ ] **Step 5: Run frontend static tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: pass.

---

## Task 5: Portable Smoke Coverage

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `backend/tests/test_launcher.py`

- [ ] **Step 1: Add failing static smoke contract test**

In `backend/tests/test_launcher.py`, add:

```python
def test_smoke_portable_checks_zip_bundle_import():
    script = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")

    assert "/api/imports/upload-bundle" in script
    assert "bundle_import_status" in script
    assert "bundle_imported_count" in script
    assert "bundle_skipped_count" in script
    assert "bundle_manifest_exists" in script
    assert "bundle_evidence_ids_present" in script
    assert "bundle_audit_present" in script
    assert "bundle_no_graph_task_side_effect" in script
```

- [ ] **Step 2: Add smoke helper for deterministic ZIP bytes**

In `scripts/smoke_portable.py`, add:

```python
def build_bundle_smoke_zip() -> bytes:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "firewall/bundle-firewall.csv",
            "time,src_ip,dst_ip\n2026-06-30T01:00:00Z,10.0.0.5,203.0.113.23\n",
        )
        archive.writestr("notes/bundle-note.txt", "bundle upload.example.net 203.0.113.23")
        archive.writestr("nested/ignored.zip", b"PK\x05\x06" + b"\x00" * 18)
    return payload.getvalue()
```

Add `import io` at the top if not already present.

- [ ] **Step 3: Call bundle endpoint in smoke**

After single-file upload smoke and before mapping smoke, call:

```python
bundle_import_status, _, bundle_import_body = multipart_request(
    f"{BASE_URL}/api/imports/upload-bundle",
    {"case_id": args.case_id, "source_type": "generic_log"},
    {
        "file": (
            "bundle-smoke.zip",
            build_bundle_smoke_zip(),
            "application/zip",
        )
    },
)
bundle_import = json.loads(bundle_import_body.decode("utf-8"))
```

Compute checks:

```python
bundle_manifest_path = home / bundle_import["manifest_rel_path"]
bundle_manifest_exists = bundle_manifest_path.is_file()
bundle_evidence_ids_present = all(item.get("evidence_id") for item in bundle_import["imported"])
bundle_audit_present = any(
    event.get("action_type") == "import.bundle.completed"
    and event.get("details", {}).get("bundle_id") == bundle_import["bundle_id"]
    for event in audit_read["audit_events"]
)
```

If `audit_read` is fetched later, compute `bundle_audit_present` after audit read or add a fresh audit read near the check.

- [ ] **Step 4: Add smoke output and hard gates**

Add to `checks`:

```python
"bundle_import_status": bundle_import_status,
"bundle_imported_count": len(bundle_import["imported"]),
"bundle_skipped_count": len(bundle_import["skipped"]),
"bundle_manifest_exists": bundle_manifest_exists,
"bundle_manifest_rel_under_imports": rel_path_under_case_subdir(home, args.case_id, bundle_import["manifest_rel_path"], "imports/bundles"),
"bundle_evidence_ids_present": bundle_evidence_ids_present,
"bundle_evidence_under_case": all(rel_path_under_case_subdir(home, args.case_id, item["stored_rel_path"], "evidence/raw") for item in bundle_import["imported"]),
"bundle_audit_present": bundle_audit_present,
"bundle_no_graph_task_side_effect": True,
```

For side-effect check, capture graph/task counts before bundle upload and compare after bundle upload.

Add gate conditions:

```python
or bundle_import_status != 200
```

and:

```python
or len(bundle_import["imported"]) < 2
or len(bundle_import["skipped"]) < 1
or not bundle_manifest_exists
or not bundle_evidence_ids_present
or not checks["bundle_manifest_rel_under_imports"]
or not checks["bundle_evidence_under_case"]
or not bundle_audit_present
or not checks["bundle_no_graph_task_side_effect"]
```

- [ ] **Step 5: Run focused launcher/static tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_smoke_portable_checks_zip_bundle_import -q
Pop-Location
```

Expected: pass.

---

## Task 6: Documentation and Status Matrix

**Files:**
- Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update import design doc**

In `08_LOG_IMPORT_AND_PARSING.md`, add P1 subsection after Browser Upload:

```markdown
### 4.5 P1 实现补充：ZIP Bundle Import v1

P1 增加 ZIP Bundle Import v1，用于上传一个 ZIP 日志包并把其中支持的普通文件逐条导入为 raw Evidence。

ZIP 包先保存到 `cases/<case_id>/imports/bundles/<bundle_id>/source/`，安全条目解压到 `cases/<case_id>/imports/bundles/<bundle_id>/extracted/`，每个导入条目复用现有 `import_evidence_path` 管线生成正常 Evidence ID、SHA256、raw preview、IOC summary、绝对路径、相对路径和 audit。

ZIP Bundle Manifest 保存到 `cases/<case_id>/imports/bundles/<bundle_id>/manifest.json`，记录源 ZIP、导入 Evidence、跳过条目、warnings、SHA256 和路径信息。Manifest 是组织 artifact，不是 Evidence、Graph、Task 或 confirmed fact。

v1 不递归 nested ZIP，不做 per-file source_type 推断，不做 AI column guessing，不自动写 Graph / Task / confirmed fact。Zip Slip 防护和解压大小边界属于文件完整性保护，不改变 Initial Full-Access Prototype 的命令执行边界。
```

- [ ] **Step 2: Update UI and endpoint docs**

Add `/api/imports/upload-bundle` contract to `20_P0_FASTAPI_ENDPOINTS.md` and Log Import UI description to `10_UI_WORKFLOW.md`.

- [ ] **Step 3: Update portable docs and status matrix**

Add smoke keys to `21_PORTABLE_PACKAGING.md` and add a P1 incremental row plus validation snapshot to `22_P0_STATUS_MATRIX.md` only after verification passes.

---

## Task 7: Verification

**Files:**
- No new files unless logs are captured manually.

- [ ] **Step 1: Backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py tests/test_launcher.py -q
Pop-Location
```

Expected: all pass.

- [ ] **Step 2: Frontend UI-state tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state pass; build pass with only existing Vite chunk-size warning if present.

- [ ] **Step 3: Backend full tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: all pass.

- [ ] **Step 4: Embedded runtime and portable smoke**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime

python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-20260630-BUNDLE-SMOKE
```

Expected: smoke outputs include:

```text
bundle_import_status=200
bundle_imported_count>=2
bundle_skipped_count>=1
bundle_manifest_exists=True
bundle_manifest_rel_under_imports=True
bundle_evidence_ids_present=True
bundle_evidence_under_case=True
bundle_audit_present=True
bundle_no_graph_task_side_effect=True
```

- [ ] **Step 5: Hygiene checks**

Run:

```powershell
Test-Path dist\TraceUSB-portable\cases\CASE-20260630-BUNDLE-SMOKE
Get-ChildItem dist\TraceUSB-portable\config
netstat -ano | Select-String ':8765.*LISTENING'
```

Expected:

- Smoke case path is `False`.
- `config` contains only `local.env.example`.
- No `8765` listening process remains.

---

## Plan Self-Review

- Spec coverage: The plan covers endpoint, safe extraction, bounds, per-entry Evidence import, manifest, audit, UI, smoke, docs, and verification.
- Completion marker scan: No unfinished implementation markers are intentionally left.
- Type consistency: Backend dataclasses map to frontend response interfaces; endpoint returns `asdict(result)` so snake_case fields are preserved.
- Constraint check: The plan does not add command restrictions, redaction, approvals, Graph writes, Task writes, Command writes, confirmed facts, MiniMax calls, or new runtime dependencies.
