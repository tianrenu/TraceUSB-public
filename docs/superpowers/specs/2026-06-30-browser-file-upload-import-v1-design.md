# Browser File Upload Import v1 Design

## 1. Decision Summary

Next TraceUSB P1 slice: **Browser File Upload Import v1**.

Claude external review recommended Option B, narrowed to single-file browser upload first. Codex agrees. P0 already has local-path import and paste import, but real operators work from the browser UI and should not need to type a backend-accessible absolute Windows path for every customer log file.

This slice adds a single-file upload entry in Log Import. The uploaded file is streamed into the current case workspace and then imported through the existing Evidence import path, so Evidence ID, SHA256, raw preview, IOC summary, paths, audit, Evidence Search, Field Mapping, NAT Trace, Timeline, and reports all see the same shape as current path imports.

ZIP bundle import is explicitly deferred to a follow-up P1 slice.

## 2. Goals

1. Add browser single-file upload for raw Evidence import.
2. Keep existing local path import and paste import unchanged.
3. Store upload staging files inside the active case workspace.
4. Stream uploaded bytes to disk instead of reading the whole file into memory.
5. Sanitize user-provided filenames and prevent path traversal.
6. Reuse the existing `import_evidence_path` pipeline after the upload is staged.
7. Return the existing `ImportedEvidenceResponse` shape.
8. Ensure uploaded Evidence has normal Evidence ID, SHA256, raw preview, IOC summary, abs/rel paths, and audit records.
9. Add frontend Upload controls in Log Import.
10. Add backend tests, frontend UI-state tests, portable smoke keys, packaging dependency checks, docs, and status matrix updates.

## 3. Non-Goals

This slice does not implement:

* ZIP bundle import.
* Multi-file batch upload.
* Drag-and-drop UX.
* Upload progress bars.
* Browser-side parsing.
* Header auto-detection.
* AI column guessing.
* Automatic Graph / Task / confirmed fact writes.
* Any command execution.
* Any command restriction, approval gate, default redaction, or secret display.

## 4. User Workflow

1. User opens `日志导入 / Log Import`.
2. User selects `浏览器上传 / Browser Upload`.
3. User confirms `case_id` and `source_type`.
4. User chooses one local file from the browser file picker.
5. UI sends multipart form data to backend.
6. Backend streams the file into `cases/<case_id>/imports/uploads/`.
7. Backend imports the staged file through the existing Evidence pipeline.
8. UI shows the same Evidence Import Result panel used by path import and paste import.

The imported file remains raw Evidence. IOC extraction stays candidate-only. The user must still manually promote IOC to Graph or run Field Mapping / NAT Trace as separate actions.

## 5. Backend API

Add:

```text
POST /api/imports/upload
```

Request:

Multipart form fields:

* `case_id`: current case ID.
* `source_type`: existing controlled source type, default `generic_log`.
* `file`: single uploaded file.

Response:

Same shape as `POST /api/imports/evidence`:

* `evidence_id`
* `case_id`
* `source_type`
* `original_filename`
* `source_abs_path`
* `source_rel_path`
* `stored_abs_path`
* `stored_rel_path`
* `sha256`
* `size`
* `imported_at`
* `parser_status`
* `detected_format`
* `ioc_summary`
* `raw_preview`
* `warnings`

Errors:

* Missing case: 404.
* Invalid `case_id`: 400 or existing case validation error.
* Invalid source type: 400.
* Empty filename or empty upload: 400.
* Upload too large: 413.
* NAT consumed source type with invalid CSV contract: 400.
* Staged path escaping the case workspace: 400.

## 6. Backend Service Design

Create a focused upload service in:

```text
backend/app/services/upload_import.py
```

Responsibilities:

* Define `MAX_UPLOAD_BYTES`.
* Define `UPLOAD_CHUNK_BYTES`.
* Define `safe_upload_filename(filename)`.
* Define `stream_upload_to_case_imports(runtime, case_id, filename, file_obj)`.
* Define `import_uploaded_file(runtime, case_id, source_type, upload_filename, file_obj)`.

Implementation notes:

* The staged upload directory is:

```text
cases/<case_id>/imports/uploads/
```

* The staged filename is generated from sanitized basename, a random suffix, and sanitized suffix:

```text
<safe-stem>-<12-hex><safe-suffix>
```

* User path components must be ignored:

```text
..\evil.csv       -> evil-<suffix>.csv
C:\tmp\evil.csv  -> evil-<suffix>.csv
/tmp/evil.csv    -> evil-<suffix>.csv
```

* The final resolved staged path must be checked with `relative_to(case_dir.resolve())`; if it escapes, reject.
* The upload should be streamed in chunks and counted.
* If size exceeds `MAX_UPLOAD_BYTES`, delete the staged partial file and return 413.
* If staging succeeds but later import validation fails, delete the staged source file, matching paste import cleanup behavior.
* After staging, call existing `import_evidence_path(runtime, case_id, staged_path, source_type)`.
* Existing `evidence.imported` and `ioc.extracted` audits remain the durable Evidence import records.

Recommended constants:

```python
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024
```

The size cap is not a redaction or command safety restriction. It is an operational guardrail to avoid exhausting memory or portable media in v1.

## 7. Filename and Path Boundary

Filename handling is the one strict security boundary in this slice.

Rules:

1. Ignore user path directories.
2. Reject empty filenames.
3. Replace non `[A-Za-z0-9_.-]` characters with `-`.
4. Strip leading/trailing `.` and `-` from the stem.
5. Default empty stem to `uploaded-evidence`.
6. Preserve a sanitized suffix when present, otherwise use `.bin`.
7. Verify final staged path remains under `cases/<case_id>/imports/uploads/`.

The backend must never write an uploaded file outside the case workspace.

## 8. Frontend API Contract

Extend `frontend/src/api/client.ts`:

```ts
export interface UploadEvidenceRequest {
  case_id: string;
  source_type: string;
  file: File;
}

export async function uploadEvidence(
  request: UploadEvidenceRequest
): Promise<ImportedEvidenceResponse>
```

Implementation:

* Use `FormData`.
* Append `case_id`, `source_type`, and `file`.
* Do not set `Content-Type` manually; browser must set multipart boundary.
* Reuse `readJsonOrThrow<ImportedEvidenceResponse>()`.

## 9. Frontend UI

Extend `frontend/src/pages/LogImport.tsx`.

Add a new tab before path import:

```text
浏览器上传 / Browser Upload
```

Controls:

* `case_id`
* `source_type`
* Ant Design `Upload` with `beforeUpload={() => false}` for manual submit
* Submit button `上传并导入 Evidence`

Behavior:

* Store one selected file in component state.
* Reject submit if no file selected.
* On Active Case change, reset `case_id`, clear selected upload file, clear previous result and error.
* On success, render the existing `ImportResultPanel`.
* Keep source path and paste tabs unchanged.

UI copy:

```text
浏览器上传 / Browser Upload
从浏览器选择单个 CSV / JSON / TXT / LOG / EVTX 文件上传为 raw Evidence。上传只创建 Evidence 与 Audit，不自动写 Graph / Task / confirmed fact。
```

## 10. Dependency and Packaging

FastAPI requires `python-multipart` for form-data handling.

Update:

* `backend/pyproject.toml`
* `packaging/requirements-runtime.txt`

Add:

```text
python-multipart>=0.0.20
```

Verification must include:

* Local backend tests can import and run upload endpoint.
* Embedded portable build installs `python-multipart`.
* Portable smoke uses `/api/imports/upload` successfully under `dist/TraceUSB-portable/runtime/python/python.exe`.

## 11. Portable Smoke

Extend `scripts/smoke_portable.py` with a small browser-upload equivalent call using multipart form data.

Smoke should verify:

```text
upload_import_status=200
upload_evidence_id_present=True
upload_sha256_len=64
upload_stored_rel_under_cases=True
upload_source_rel_under_imports=True
upload_ioc_summary_present=True
upload_raw_preview_present=True
upload_audit_present=True
```

Use a small fixture already present in the portable package, or generate a temporary small file under the smoke workspace. Do not add large fixtures.

## 12. Documentation Updates

Update:

* `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  * Add P1 Browser File Upload Import v1.
  * Keep ZIP bundle import as future v2.
* `docs/design/10_UI_WORKFLOW.md`
  * Add the Browser Upload tab behavior.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  * Document `POST /api/imports/upload`.
* `docs/design/21_PORTABLE_PACKAGING.md`
  * Add upload smoke keys and dependency note.
* `docs/design/22_P0_STATUS_MATRIX.md`
  * Add P1 Browser File Upload Import v1 after verification.

## 13. Tests

Backend tests:

1. Upload endpoint imports a small text file and returns normal Evidence response.
2. Upload endpoint extracts IOC summary and raw preview.
3. Upload endpoint writes EvidenceRecord and audit records.
4. Upload source path is under `cases/<case_id>/imports/uploads/`.
5. Stored Evidence path is under `cases/<case_id>/evidence/raw/`.
6. Dangerous filename path components are sanitized and cannot escape case workspace.
7. Empty upload returns 400 and writes no Evidence.
8. Oversized upload returns 413 and deletes partial staging file.
9. Invalid source type returns 400.
10. NAT consumed source type contract failures return 400 and delete staged source.
11. Existing path import and paste import tests continue passing.

Frontend UI-state tests:

1. API client exposes `uploadEvidence()` using `FormData`.
2. LogImport renders `浏览器上传 / Browser Upload`.
3. LogImport uses Ant Design `Upload`.
4. Upload submit calls `uploadEvidence()`.
5. Upload result reuses `ImportResultPanel`.
6. Active Case change clears selected upload file and prior upload state.

Portable tests:

1. Launcher/script contract tests mention upload smoke keys.
2. Portable smoke executes upload import and gates the expected keys.

## 14. Acceptance Criteria

This slice is complete when:

1. `POST /api/imports/upload` accepts one uploaded file.
2. Uploaded file is streamed to `cases/<case_id>/imports/uploads/`.
3. Uploaded file path cannot escape the case workspace.
4. Upload uses sanitized generated filename, not user-supplied path.
5. Upload reuses existing Evidence import pipeline.
6. Response matches existing `ImportedEvidenceResponse`.
7. Evidence record includes SHA256, size, stored abs/rel paths, original filename, parser status, and notes.
8. Audit includes `evidence.imported` and `ioc.extracted`.
9. IOC summary and raw preview behave like path import.
10. UI exposes Browser Upload tab and shows normal import result.
11. Path import and paste import remain available.
12. `python-multipart` is included in runtime dependencies.
13. Focused backend tests pass.
14. Frontend UI-state tests pass.
15. Frontend build passes.
16. Backend full tests pass.
17. Embedded portable build and smoke pass with upload keys.
18. Design docs and status matrix are updated.
19. No real MiniMax key or secret value is written to code, docs, logs, reports, or UI.
20. No command restriction, approval gate, default redaction, or LLM dependency is introduced.

## 15. Risks

### R1: Upload reads large file into memory

Mitigation: stream chunks to disk and enforce `MAX_UPLOAD_BYTES`.

### R2: Filename path traversal

Mitigation: ignore user path components, sanitize basename, generate random suffix, verify resolved path remains under case upload directory.

### R3: Multipart dependency missing from embedded runtime

Mitigation: add `python-multipart` to both backend project dependencies and runtime requirements; verify through embedded portable smoke.

### R4: Upload Evidence differs from path-import Evidence

Mitigation: staged upload calls existing `import_evidence_path`; response and downstream behavior remain identical.

### R5: Scope creep into ZIP import

Mitigation: ZIP bundle import is explicitly non-goal and future v2.

## 16. Self-Review Notes

* No placeholders remain.
* The scope is one implementation slice.
* The design narrows Claude's Option B to single-file browser upload.
* ZIP bundle import is preserved as the next likely P1 v2.
* Evidence lineage, audit, path safety, portable runtime dependency, and Initial Full-Access Prototype constraints are explicit.
