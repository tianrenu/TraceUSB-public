# ZIP Bundle Import v1 Design

## 1. Purpose

ZIP Bundle Import v1 adds a narrow P1 import path for incident evidence delivered as a single ZIP archive. Operators can upload one ZIP from the browser, TraceUSB safely stages and extracts supported entries, imports each supported file as normal raw Evidence, then writes a bundle manifest and bundle-level audit event.

This closes a documented import gap after Browser File Upload Import v1. It preserves the Initial Full-Access Prototype boundary: no command whitelist, no approval gate, no default redaction, no automatic Graph / Task / confirmed fact writes.

## 2. External Review Summary

`strategic-claude-review` was run with project context and the completed P0/P1 status. Claude agreed that ZIP Bundle Import v1 is the best next P1 slice because it is explicitly deferred from Browser Upload v1, is already listed in design docs as an MVP-supported format, and directly reduces real operator friction.

Claude highlighted two non-negotiable file-integrity controls:

1. Zip Slip defense: every ZIP entry must be validated before extraction. Absolute paths, drive paths, `..` traversal, or resolved paths outside the bundle extraction directory are skipped and recorded.
2. Zip bomb bounds: total extracted bytes, per-entry bytes, entry count, and compression ratio must be enforced while extracting, not after the archive is fully expanded.

These controls are file integrity and resource safety for archive ingestion. They do not add command restrictions, redaction, or approval workflow.

## 3. Scope

Included in v1:

- New endpoint: `POST /api/imports/upload-bundle`.
- Multipart upload of one `.zip` archive.
- Stream ZIP upload to `cases/<case_id>/imports/bundles/<bundle_id>/source/`.
- Safe extraction into `cases/<case_id>/imports/bundles/<bundle_id>/extracted/`.
- Import supported regular files through the existing `import_evidence_path` pipeline.
- One source_type override for the whole bundle, defaulting to `generic_log`.
- Bundle manifest JSON with source ZIP, extracted entries, imported Evidence, skipped entries, warnings, SHA256s, and abs/rel paths.
- Bundle-level audit event `import.bundle.completed`.
- Log Import UI section for ZIP Bundle Import.
- Backend tests, frontend state tests, portable smoke keys, and design/status docs updates.

Explicitly not included in v1:

- Nested ZIP recursion.
- Per-file source_type inference.
- AI column guessing.
- Header auto detection.
- Drag/drop upload or progress bars.
- Multi-ZIP or multi-file browser upload.
- Graph / Task / confirmed fact creation.
- Vendor-certified template support.

## 4. API Contract

### `POST /api/imports/upload-bundle`

Request fields:

- `case_id`: target case.
- `source_type`: optional controlled source type applied to every imported entry; default `generic_log`.
- `file`: multipart ZIP file.

Success response:

```json
{
  "case_id": "CASE-20260630-ZIP",
  "bundle_id": "BUNDLE-20260630-0001",
  "status": "completed",
  "source_type": "generic_log",
  "original_filename": "incident-logs.zip",
  "zip_abs_path": "E:\\TraceUSB\\cases\\CASE-20260630-ZIP\\imports\\bundles\\BUNDLE-20260630-0001\\source\\incident-logs.zip",
  "zip_rel_path": "cases/CASE-20260630-ZIP/imports/bundles/BUNDLE-20260630-0001/source/incident-logs.zip",
  "zip_sha256": "64 hex chars",
  "manifest_abs_path": "E:\\TraceUSB\\cases\\CASE-20260630-ZIP\\imports\\bundles\\BUNDLE-20260630-0001\\manifest.json",
  "manifest_rel_path": "cases/CASE-20260630-ZIP/imports/bundles/BUNDLE-20260630-0001/manifest.json",
  "manifest_sha256": "64 hex chars",
  "imported": [
    {
      "zip_entry": "firewall/day1.csv",
      "extracted_rel_path": "cases/CASE-20260630-ZIP/imports/bundles/BUNDLE-20260630-0001/extracted/firewall/day1.csv",
      "evidence_id": "EV-20260630-0007",
      "source_type": "generic_log",
      "stored_rel_path": "cases/CASE-20260630-ZIP/evidence/raw/EV-20260630-0007-day1.csv",
      "sha256": "64 hex chars",
      "detected_format": "csv",
      "ioc_summary": {}
    }
  ],
  "skipped": [
    {
      "zip_entry": "../escape.txt",
      "reason": "unsafe_path"
    }
  ],
  "warnings": [],
  "audit": {
    "action_type": "import.bundle.completed",
    "audit_id": "AUD-..."
  }
}
```

`status` values:

- `completed`: at least one file imported and no skipped entry.
- `partial`: at least one file imported and at least one skipped entry or warning.
- `empty`: no importable entries were imported.

Error behavior:

- Missing case returns 404.
- Invalid `case_id`, invalid source_type, empty upload, non-ZIP upload, damaged ZIP, or unsupported request returns 400.
- ZIP upload larger than upload staging limit returns 413.
- Extraction bound violations stop further extraction and return `partial` or `empty` with warnings when possible.
- Unexpected internal errors must not include secrets or `.env` content.

## 5. Backend Design

Create `backend/app/services/bundle_import.py`.

Responsibilities:

- Generate deterministic-ish bundle IDs from case date plus sequence, such as `BUNDLE-20260630-0001`.
- Stream uploaded ZIP into bundle source directory using the same chunk size and upload maximum as Browser Upload v1 unless a lower ZIP-specific limit is set.
- Validate ZIP extension and `zipfile.is_zipfile`.
- Open ZIP with stdlib `zipfile`.
- Iterate entries without extracting directories or unsupported special entries.
- Normalize entry names using POSIX ZIP semantics and reject unsafe names:
  - empty name
  - absolute POSIX path
  - Windows drive path
  - UNC path
  - `.` or `..` segments
  - resolved output path outside `extracted/`
- Skip directory entries.
- Skip nested `.zip` entries in v1 with reason `nested_zip_not_supported`.
- Enforce bounds:
  - max entry count: 200
  - max single extracted entry bytes: 100 MB
  - max total extracted bytes: 500 MB
  - max compression ratio: 100:1 when compressed size is nonzero
- Stream each accepted entry to disk and enforce byte counts while reading.
- Use safe generated output names to prevent collisions while preserving the ZIP entry path in manifest and Evidence notes.
- Import each extracted file through `import_evidence_path`.
- Add bundle lineage into imported Evidence notes:
  - `bundle_id`
  - `bundle_source_zip_rel_path`
  - `bundle_zip_entry`
  - `bundle_manifest_rel_path`
- Write `manifest.json` under the bundle root.
- Write `import.bundle.completed` audit with bundle summary.

The existing raw Evidence pipeline remains authoritative for Evidence ID, stored raw path, SHA256, raw preview, IOC summary, and `evidence.imported` audit.

## 6. Manifest Design

Manifest path:

```text
cases/<case_id>/imports/bundles/<bundle_id>/manifest.json
```

Manifest contains:

- `schema_version = "zip_bundle_import_v1"`
- `case_id`
- `bundle_id`
- `status`
- `created_at`
- `source_type`
- original ZIP filename
- source ZIP abs/rel path, SHA256, size
- extraction bounds used
- imported entries with ZIP entry path, extracted paths, Evidence ID, Evidence SHA256, detected format, source_type, and warnings
- skipped entries with reason and bounded details
- manifest abs/rel path and SHA256
- audit ID after audit is written, if available

The manifest is an organizational artifact. It is not Evidence, not Graph, not Task, and not a confirmed fact.

## 7. Frontend Design

Update `frontend/src/pages/LogImport.tsx`.

Add a new tab:

```text
ZIP 包导入 / ZIP Bundle Import
```

UI controls:

- case_id input prefilled from Active Case.
- source_type select, default `generic_log`.
- Upload control accepting one `.zip`.
- Primary button `上传 ZIP 并导入 Evidence`.

Result display:

- status tag: `completed`, `partial`, or `empty`.
- imported count and skipped count.
- manifest rel path and SHA256.
- imported Evidence table with Evidence ID, ZIP entry, detected format, stored rel path, SHA256.
- skipped table with ZIP entry and reason.
- warnings alert.

The UI text must preserve Chinese UI with English security terms such as Evidence, Source Type, ZIP Bundle, IOC, Audit, and Manifest.

## 8. Side Effects and Invariants

ZIP Bundle Import v1 must:

- Create raw Evidence records for imported entries.
- Write normal Evidence import audit events through the existing pipeline.
- Write one bundle-level audit event.
- Preserve abs/rel paths for ZIP source, extracted files, Evidence files, and manifest.
- Preserve raw logs without redaction.
- Preserve candidate IOC semantics.
- Keep key findings Evidence ID gated.

ZIP Bundle Import v1 must not:

- Write Graph nodes or edges.
- Create or transition Tasks.
- Create Commands.
- Create confirmed facts.
- Call MiniMax or any LLM.
- Execute host commands.
- Add command restrictions, redaction, or approval gates.

## 9. Tests

Backend tests:

- Happy path imports multiple files from a ZIP as separate Evidence.
- ZIP source is staged under `imports/bundles/<bundle_id>/source/`.
- Manifest is written under `imports/bundles/<bundle_id>/manifest.json`.
- Imported entries have Evidence IDs, SHA256, raw preview, IOC summary, stored paths, and bundle lineage notes.
- Zip Slip entries are skipped and not written outside extraction root.
- Windows drive-path and UNC-like entries are skipped.
- Duplicate entry basenames do not overwrite each other.
- Nested ZIP entry is skipped.
- Empty ZIP returns `empty`.
- Damaged ZIP returns 400.
- Oversized upload returns 413 and cleans partial ZIP.
- Extraction bounds produce skipped entries or bounded failure without escaping the case directory.
- Bundle import does not write Graph, Task, Command, or confirmed fact side effects.
- Audit contains `import.bundle.completed`.

Frontend tests:

- ZIP Bundle Import tab renders.
- ZIP upload calls `uploadBundle`.
- Completed or partial result renders imported Evidence, skipped entries, manifest path, and warnings.
- Active Case switch resets selected ZIP and result.

Portable smoke:

- Generate a deterministic small ZIP in memory or temp workspace.
- Upload it to `/api/imports/upload-bundle`.
- Verify:
  - `bundle_import_status=200`
  - `bundle_imported_count>=2`
  - `bundle_skipped_count>=1`
  - `bundle_manifest_exists=True`
  - `bundle_manifest_rel_under_imports=True`
  - `bundle_evidence_ids_present=True`
  - `bundle_evidence_under_case=True`
  - `bundle_audit_present=True`
  - `bundle_no_graph_task_side_effect=True`

## 10. Documentation Updates

Update:

- `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- `docs/design/10_UI_WORKFLOW.md`
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- `docs/design/21_PORTABLE_PACKAGING.md`
- `docs/design/22_P0_STATUS_MATRIX.md`

The status matrix should add a P1 incremental entry for ZIP Bundle Import v1 only after tests and portable smoke pass.

## 11. Acceptance Criteria

ZIP Bundle Import v1 is complete when:

1. A browser user can upload one ZIP into the current Active Case.
2. Supported regular files inside the ZIP become normal raw Evidence records.
3. Each imported Evidence has Evidence ID, SHA256, raw preview, IOC summary, stored abs/rel paths, and bundle lineage.
4. Unsafe ZIP entries are skipped and cannot write outside the extraction root.
5. Zip bomb bounds are enforced during extraction.
6. Bundle manifest exists under the case imports directory and records imported/skipped entries.
7. Bundle-level audit exists, while per-file Evidence import audit remains intact.
8. The feature does not write Graph / Task / Command / confirmed fact.
9. Backend tests, frontend UI-state tests, frontend build, embedded portable build, and portable smoke pass for the new smoke keys.
