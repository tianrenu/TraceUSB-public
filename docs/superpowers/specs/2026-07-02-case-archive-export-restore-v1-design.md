# Case Archive Export / Restore v1 Design

## 1. Background

TraceUSB 已完成 P0 release-candidate，并在 P1 中补齐了导入、映射、Notebook、Artifact Viewer、Blocker Recovery、Web / Linux offline analysis、Evidence Bundle、Evidence Pack、Investigation Review、Complex Synthetic Lab 和 Advanced Report Template / Polish 等能力。

当前剩余的便携产品缺口是案件连续性：Evidence Bundle Export v1 可以生成交付包，但它不是可恢复的完整案件工作区。真实移动 SSD / U 盘使用会遇到换机器、换介质、备份、交接和恢复。TraceUSB 需要一个受控的 full case archive，使操作员能把 `cases/<case_id>/` 打包，在另一个 `TRACEUSB_HOME/cases` 下恢复并继续调查。

## 2. Claude External Review Summary

Claude 外部审查建议下一条 P1 切片选择 **Case Archive Export / Restore v1**。

关键理由：

1. TraceUSB 的核心卖点是 portable incident response；整案交接 / 恢复是便携定位的真实缺口。
2. Evidence Bundle 是交付物，不是可恢复 workspace；Case Archive 正好补上 continuity layer。
3. 该切片是 external `cases_root` migration 的低风险替代：仍固定在当前 `TRACEUSB_HOME/cases` 内，不改变 P0 路径根模型。
4. 现有 `case_read` 已基于 rel path 重新计算 abs path，`evidence_bundle.py` 已有 manifest / SHA256 / hygiene，`bundle_import.py` 已有 ZIP bounds 和 zip slip 防护，可复用而不是重造。

Codex 综合判断：接受该建议。`Guided Scenario Playback` 有 demo 价值，但 `Case Archive Export / Restore` 更直接补产品连续性；external `cases_root`、Linux live collector 和 publication-grade report branding 继续延后。

## 3. Goal

Case Archive Export / Restore v1 提供一个同版本、全量、可校验、可恢复的案件工作区归档能力：

* 将 `cases/<case_id>/` 下的完整 case workspace 打包为 ZIP archive。
* 生成机器可读 JSON manifest 和人可读 Markdown manifest。
* Manifest 记录 archive_id、case_id、schema_version、file_count、total_bytes、每个文件的 case-local rel path、TRACEUSB_HOME rel path、size 和 SHA256。
* Archive 输出保存到 `TRACEUSB_HOME/exports/case-archives/<case_id>/<archive_id>/`，避免归档文件位于被归档的 case 目录内造成递归备份。
* Restore 从上传的 archive ZIP 恢复到当前 `TRACEUSB_HOME/cases/<case_id>/`。
* Restore 后重写 case.db 中可重算的绝对路径，使 Evidence / Command / Case 记录指向当前 `TRACEUSB_HOME`。
* Export 和 Restore 都写 audit，且不调用 LLM、不执行命令、不写 Graph / Task / confirmed fact。

## 4. Non-Goals

本切片不实现：

* external `cases_root` 挂载、切换或迁移。
* 跨版本 schema migration。v1 只声明 same-version restore。
* 增量备份、差异备份、自动同步、云端上传。
* 加密、签名、license、tamper-proof release signing。
* 自动改名恢复。v1 默认且唯一策略是目标 case_id 已存在时返回 conflict 并拒绝覆盖。
* 默认脱敏、证据内容裁剪或敏感证据阻断。
* 把 `TRACEUSB_HOME/config`、`.env`、API key 文件或 case 外文件纳入 archive。
* 运行主机命令、PowerShell、cmd、Python 子进程或 MiniMax。
* 自动恢复为 Active Case。Restore 返回 restored case_id，用户可在 Settings 中显式选择 Active Case。

## 5. Existing Grounding

本地代码已经支持本切片的关键前置条件：

* `backend/app/core/paths.py::RuntimePaths.abs_from_rel()` 可以从 `TRACEUSB_HOME` 和 rel path 重算当前绝对路径，并拒绝绝对路径、盘符路径和路径穿越。
* `backend/app/services/case_read.py` 的 `_abs_from_rel()` 已经优先用 rel path 重算 Evidence / Command 返回值。`backend/tests/test_api_case_read.py::test_case_read_recalculates_absolute_paths_from_relative_paths` 已覆盖 stale abs path 场景。
* `backend/app/services/evidence_bundle.py` 已实现 manifest、SHA256、case-local hygiene 和 archive write pattern。
* `backend/app/services/bundle_import.py` 已实现 ZIP upload bounds、entry safe rel path、zip slip 防护、compression ratio 检查和 partial cleanup pattern。

Implementation plan 必须复用这些模式，不引入新的路径语义。

## 6. Archive Format

Archive ZIP 内容固定为：

```text
manifest.json
manifest.md
case/<case_id>/case.db
case/<case_id>/evidence/raw/<files>
case/<case_id>/evidence/commands/<files>
case/<case_id>/reports/<files>
case/<case_id>/derived/<files>
```

ZIP 内不得包含绝对路径、盘符路径、UNC 路径或 `..` path segment。

`case/<case_id>/` 内容来自当前 `TRACEUSB_HOME/cases/<case_id>/`，包括：

* `case.db`
* raw Evidence
* command stdout / stderr / evidence JSON
* imports
* derived artifacts
* reports
* audit exports
* AI context
* request packs
* blocker recovery links
* case-local mapping profiles and templates
* existing case-local audit files if present

Archive export must exclude:

* files outside `cases/<case_id>/`
* `__pycache__/`
* `*.pyc`
* `*.pyo`
* any path with unsafe names listed in section 8
* the output archive directory itself, because it is under top-level `exports/` and not under `cases/<case_id>/`

## 7. Manifest Schema

`manifest.json` schema:

```json
{
  "schema_version": "traceusb.case_archive.v1",
  "archive_id": "CARCH-20260702T010203Z-1a2b3c4d",
  "case_id": "CASE-20260702-DEMO",
  "created_at": "2026-07-02T01:02:03+00:00",
  "traceusb_version": "0.1.0",
  "archive_kind": "full_case_workspace",
  "restore_policy": {
    "target": "TRACEUSB_HOME/cases",
    "conflict": "reject_existing",
    "schema_migration": "same_version_only"
  },
  "case": {
    "case_dir_rel": "cases/CASE-20260702-DEMO",
    "case_db_rel": "cases/CASE-20260702-DEMO/case.db"
  },
  "summary": {
    "file_count": 42,
    "total_bytes": 1234567
  },
  "files": [
    {
      "archive_rel_path": "case/CASE-20260702-DEMO/case.db",
      "case_rel_path": "case.db",
      "home_rel_path": "cases/CASE-20260702-DEMO/case.db",
      "size": 65536,
      "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }
  ],
  "hygiene": {
    "passed": true,
    "checked_file_count": 42,
    "blocked_reasons": []
  },
  "side_effects": {
    "writes_files": true,
    "writes_audit": true,
    "writes_case_db": false,
    "writes_graph": false,
    "writes_tasks": false,
    "writes_evidence_record": false,
    "writes_command": false,
    "calls_llm": false,
    "executes_commands": false,
    "creates_confirmed_fact": false
  }
}
```

`manifest.md` is a human-readable rendering of the same summary and file table.

## 8. Hygiene Gate

Case Archive v1 includes raw evidence by design and does not perform default redaction. Hygiene is narrowly scoped to prevent TraceUSB system credentials or case-external files from being archived.

Export must reject before writing archive files when:

1. A candidate file is not under `TRACEUSB_HOME/cases/<case_id>/`.
2. A candidate path is absolute, drive-qualified, UNC, contains empty path segments, `.` or `..`.
3. A candidate path contains system credential/config names: `.env`, `local.env`, `config/local.env`, `secret`, `token`, `api-key`, `api_key`, `apikey`, `private-key`, `private_key`.
4. A small TraceUSB-controlled text artifact outside `evidence/raw/`, `imports/`, and `evidence/commands/` contains provider secret assignment markers such as `MiniMax_API_KEY=`, `OPENAI_API_KEY=`, `ANTHROPIC_API_KEY=`, or `client_secret=`.

The gate must not reject ordinary raw evidence merely because the evidence text contains generic security words such as `password`, `token`, or `secret`. Initial Full-Access Prototype keeps raw evidence intact; the red line is preventing system credentials and config files from being accidentally packaged.

Restore must reject archives when:

1. `manifest.json` is missing or `schema_version` is not `traceusb.case_archive.v1`.
2. Any ZIP entry fails safe relative path validation.
3. Any manifest file entry is missing from ZIP.
4. Any file SHA256 does not match manifest.
5. The archive case_id is invalid.
6. Target `TRACEUSB_HOME/cases/<case_id>` already exists.
7. `case/<case_id>/case.db` is missing.

Restore failure must not leave a half-restored case directory under `TRACEUSB_HOME/cases`.

## 9. Service Design

Create `backend/app/services/case_archive.py`.

Primary function signatures:

* `export_case_archive(runtime: RuntimePaths, case_id: str) -> dict[str, Any]`
* `restore_case_archive(runtime: RuntimePaths, archive_file: BinaryIO, filename: str) -> dict[str, Any]`

Export flow:

1. Validate case_id using existing `safe_case_dir`.
2. Require `case.db`.
3. Build deterministic file list from `case_dir.rglob("*")`, excluding cache files.
4. Run hygiene gate.
5. Create top-level output directory `exports/case-archives/<case_id>/<archive_id>/`.
6. Write `manifest.json`, `manifest.md`, and archive ZIP.
7. Compute archive SHA256.
8. Append `case.archive.exported` audit to the source case.
9. Return paths, SHA256, counts, side_effects and audit metadata.

Restore flow:

1. Stream uploaded archive to a temporary restore workspace under `TRACEUSB_HOME/_rt/<restore_id>/` to keep release / relocation restore paths short on Windows.
2. Validate ZIP, manifest, bounds, safe entry paths and SHA256.
3. Validate target case conflict before extraction into `cases/`.
4. Extract to a temporary case directory outside final target.
5. Move temporary case directory to `TRACEUSB_HOME/cases/<case_id>`.
6. Open restored `case.db` and rewrite absolute path fields:
   * `CaseRecord.case_dir_abs`
   * `CaseRecord.case_dir_rel`
   * `EvidenceRecord.stored_abs_path` from `stored_rel_path`
   * `CommandRecord.traceusb_home_abs`
   * `CommandRecord.case_dir_abs`
   * `CommandRecord.cwd_abs` when `cwd_rel` is present
   * `CommandRecord.stdout_abs_path` from `stdout_rel_path`
   * `CommandRecord.stderr_abs_path` from `stderr_rel_path`
   * `CommandRecord.evidence_abs_path` from `evidence_rel_path`
7. Append `case.archive.restored` audit to the restored case.
8. Verify `read_case`, `list_evidence`, `list_commands`, and basic file existence / SHA256 checks.
9. Remove restore temp workspace.
10. Return restored case metadata, rewritten record counts, verified file count and audit metadata.

If restore fails after temporary extraction but before final move, cleanup the temp directory. If it fails after final move, remove the final target unless audit has already been appended and verification passed.

## 10. API Contract

Create `backend/app/api/case_archives.py` and include it in `backend/app/main.py`.

Endpoints:

* `POST /api/cases/{case_id}/archive`
* `POST /api/case-archives/restore`

Restore endpoint accepts multipart upload:

* field `file`: required ZIP file

Responses:

Export response:

```json
{
  "schema_version": "traceusb.case_archive.v1",
  "case_id": "CASE-20260702-DEMO",
  "archive_id": "CARCH-20260702T010203Z-1a2b3c4d",
  "archive_dir_abs_path": "D:/TraceUSB/exports/case-archives/CASE-20260702-DEMO/CARCH-20260702T010203Z-1a2b3c4d",
  "archive_dir_rel_path": "exports/case-archives/CASE-20260702-DEMO/CARCH-20260702T010203Z-1a2b3c4d",
  "manifest_json_abs_path": "D:/TraceUSB/exports/case-archives/CASE-20260702-DEMO/CARCH-20260702T010203Z-1a2b3c4d/manifest.json",
  "manifest_json_rel_path": "exports/case-archives/CASE-20260702-DEMO/CARCH-20260702T010203Z-1a2b3c4d/manifest.json",
  "manifest_json_sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "manifest_md_abs_path": "D:/TraceUSB/exports/case-archives/CASE-20260702-DEMO/CARCH-20260702T010203Z-1a2b3c4d/manifest.md",
  "manifest_md_rel_path": "exports/case-archives/CASE-20260702-DEMO/CARCH-20260702T010203Z-1a2b3c4d/manifest.md",
  "manifest_md_sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
  "zip_abs_path": "D:/TraceUSB/exports/case-archives/CASE-20260702-DEMO/CARCH-20260702T010203Z-1a2b3c4d/case-archive.zip",
  "zip_rel_path": "exports/case-archives/CASE-20260702-DEMO/CARCH-20260702T010203Z-1a2b3c4d/case-archive.zip",
  "zip_sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
  "file_count": 42,
  "total_bytes": 1234567,
  "warnings": [],
  "side_effects": {
    "writes_files": true,
    "writes_audit": true,
    "writes_case_db": false,
    "writes_graph": false,
    "writes_tasks": false,
    "writes_evidence_record": false,
    "writes_command": false,
    "calls_llm": false,
    "executes_commands": false,
    "creates_confirmed_fact": false
  },
  "audit": {
    "action_type": "case.archive.exported",
    "audit_id": "AUDIT-20260702-0001"
  }
}
```

Restore response:

```json
{
  "schema_version": "traceusb.case_archive.v1",
  "case_id": "CASE-20260702-DEMO",
  "archive_id": "CARCH-20260702T010203Z-1a2b3c4d",
  "restored_case_dir_abs": "E:/TraceUSB/cases/CASE-20260702-DEMO",
  "restored_case_dir_rel": "cases/CASE-20260702-DEMO",
  "archive_sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
  "verified_file_count": 42,
  "path_rewrite_counts": {
    "cases": 1,
    "evidence": 13,
    "commands": 1
  },
  "warnings": [],
  "side_effects": {
    "writes_files": true,
    "writes_audit": true,
    "writes_case_db": true,
    "writes_graph": false,
    "writes_tasks": false,
    "writes_evidence_record": false,
    "writes_command": false,
    "calls_llm": false,
    "executes_commands": false,
    "creates_confirmed_fact": false
  },
  "audit": {
    "action_type": "case.archive.restored",
    "audit_id": "AUDIT-20260702-0002"
  }
}
```

Error mapping:

* missing case on export: 404
* invalid manifest / unsafe archive / hygiene failure: 400
* target case already exists: 409
* malformed upload: 400

## 11. UI Design

Add a compact `Case Archive / Restore` surface.

Investigation Notebook:

* Add an export panel near `Case Evidence Bundle`.
* Button: `导出 Case Archive`
* Copy: `完整案件工作区归档；用于换机、交接和恢复。no LLM、no command execution、不写 Graph / Task / confirmed fact。`
* Result shows archive_id, file_count, zip rel path, manifest rel path, SHA256, audit action.

Settings:

* Add a restore upload panel because restore is global and should work even before selecting the restored case as Active Case.
* Upload button: `选择 Case Archive ZIP`
* Action button: `恢复 Case Archive`
* Warning copy: `目标 case_id 已存在时会拒绝覆盖；恢复后请显式选择 Active Case。`
* Result shows restored case_id, restored rel path, verified_file_count, path rewrite counts and audit action.

UI must not show or request MiniMax API key values.

## 12. Tests

Backend tests in `backend/tests/test_case_archive.py`:

1. Export writes manifest, Markdown, ZIP, SHA256 and `case.archive.exported` audit.
2. Export ZIP contains `manifest.json`, `manifest.md`, `case/<case_id>/case.db`, raw evidence, derived artifacts, reports, commands and audit exports.
3. Export excludes cache files and rejects credential/config path names before writing archive or audit.
4. Export does not call LLM, does not execute commands, and does not write Graph / Task / EvidenceRecord / Command.
5. Restore rejects target case conflict with HTTP 409 and no overwrite.
6. Restore rejects zip slip entries and unsafe manifest paths.
7. Restore rejects missing / mismatched SHA256 and cleans temporary output.
8. Restore into a different `TRACEUSB_HOME` rewrites case, evidence and command absolute paths to the new home while preserving rel paths.
9. Restored case can be read through `/api/cases/{case_id}`, `/evidence`, `/commands`, `/audit`, `/graph`, `/tasks`, and Artifact Viewer.
10. Restore writes `case.archive.restored` audit.
11. API responses do not expose `MiniMax_API_KEY` or actual secret values.

Frontend UI-state tests:

1. `frontend/src/api/client.ts` exposes `exportCaseArchive` and `restoreCaseArchive` multipart API contracts.
2. `InvestigationNotebook.tsx` renders the export panel, boundary copy and result metadata.
3. `Settings.tsx` renders the restore upload panel, conflict warning and result metadata.

## 13. Portable Smoke Keys

Extend `scripts/smoke_portable.py` with:

```text
case_archive_export_status=200
case_archive_manifest_json_exists=True
case_archive_manifest_md_exists=True
case_archive_zip_exists=True
case_archive_zip_sha256_len=64
case_archive_contains_case_db=True
case_archive_contains_raw_evidence=True
case_archive_contains_command_output=True
case_archive_no_config_or_env=True
case_archive_audit_present=True
case_archive_conflict_status=409
case_restore_status=200
case_restore_read_status=200
case_restore_paths_recomputed=True
case_restore_evidence_chain_intact=True
case_restore_command_outputs_readable=True
case_restore_audit_present=True
case_archive_no_llm_call=True
case_archive_no_command_execution=True
case_archive_no_graph_task_command_side_effect=True
```

Smoke should use a fresh restore home or a fresh temporary portable copy for the successful restore path. It may test conflict rejection in the active smoke home before restoring into the fresh target.

## 14. Acceptance

This slice is accepted when:

1. Spec and implementation remain inside current `TRACEUSB_HOME/cases` model and do not introduce external `cases_root`.
2. Export creates a full case archive outside `cases/` under `exports/case-archives/`.
3. Restore rejects conflicts and never silently overwrites an existing case.
4. Restore from a different home recomputes absolute paths from rel paths and preserves Evidence / Command readability.
5. Manifest and ZIP SHA256 verification catch corrupted or incomplete archives.
6. Hygiene blocks system credential/config paths without default-redacting raw evidence.
7. Backend focused tests, backend full tests, frontend UI-state tests, frontend build and portable smoke pass.
8. `docs/design/22_P0_STATUS_MATRIX.md` is updated with exact verification evidence after implementation.
