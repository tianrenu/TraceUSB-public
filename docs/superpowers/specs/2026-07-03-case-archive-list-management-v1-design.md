# Case Archive List / Download Management v1 设计

## 1. 背景

`Case Archive Export / Restore v1` 已完成 release-level checkpoint。当前缺口是：操作员可以导出完整 Case Archive，也可以上传 ZIP 恢复，但 UI 中只能看到“本次导出结果”，不能重新列出历史 archive、核对 SHA256、查看 manifest 或获取 ZIP 下载入口。

本切片补齐这条能力链路的最后一段：让当前 Active Case 的 Case Archive 历史可见、可核对、可下载。

## 2. Claude 外部审查摘要

Claude 建议优先级为 `B > D > A > C`，其中 B 是 `Case Archive List / Download Management v1`。理由是它直接闭合刚完成的 Case Archive 能力，范围窄、可 TDD、可 portable smoke，并且不会把工作扩散成全局 artifact index、生命周期管理或一键 restore。

Codex 同意该建议。`Release Handoff UX` 和 `Portable Hygiene Dashboard` 已有脚本与 operator guide 基础，增量价值暂不如 Case Archive 可见性；`Investigation Workflow Polish` 价值高但范围较散，应等单项 artifact 管理能力更稳定后再做。

## 3. 目标

实现一个只读的 Case Archive 管理切片：

1. 后端列出当前 `TRACEUSB_HOME/exports/case-archives/<case_id>/` 下的 archive 历史。
2. 每条 archive 展示 `archive_id`、`created_at`、manifest 路径、ZIP 路径、SHA256、file_count、total_bytes、状态和 warnings。
3. 提供受限下载 endpoint，让 UI 可以下载 `manifest.json`、`manifest.md` 和 `case-archive.zip`。
4. Investigation Notebook 的 `Case Archive / Restore` 面板显示 archive 列表，并在导出后自动刷新。
5. portable smoke 覆盖 archive list、manifest download、ZIP download metadata 和 no-side-effect。

## 4. 非目标

本切片不做：

* 删除 archive、清理 archive、保留策略或配额。
* 一键 restore 或自动设为 Active Case。
* 跨 case / 全局 archive index。
* archive encryption、signature、cross-version migration。
* external `cases_root`。
* 默认脱敏、命令限制、审批 gate 或危险操作阻断。

## 5. 后端设计

### 5.1 Service

在 `backend/app/services/case_archive.py` 中新增：

```python
def list_case_archives(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    ...
```

返回结构：

```json
{
  "schema_version": "traceusb.case_archive.list.v1",
  "case_id": "CASE-...",
  "archive_root_abs_path": "...",
  "archive_root_rel_path": "exports/case-archives/CASE-...",
  "archives": [
    {
      "archive_id": "CARCH-...",
      "created_at": "...",
      "status": "ready",
      "archive_dir_abs_path": "...",
      "archive_dir_rel_path": "exports/case-archives/CASE-.../CARCH-...",
      "manifest_json_abs_path": "...",
      "manifest_json_rel_path": "...",
      "manifest_md_abs_path": "...",
      "manifest_md_rel_path": "...",
      "zip_abs_path": "...",
      "zip_rel_path": "...",
      "zip_sha256": "...",
      "file_count": 12,
      "total_bytes": 34567,
      "warnings": []
    }
  ],
  "side_effects": {
    "writes_files": false,
    "writes_audit": false,
    "writes_case_db": false,
    "writes_graph": false,
    "writes_tasks": false,
    "writes_command": false,
    "calls_llm": false,
    "executes_commands": false
  }
}
```

`status` 规则：

* `ready`：`manifest.json`、`manifest.md`、`case-archive.zip` 均存在，manifest schema / case_id / archive_id 可读，ZIP SHA256 可计算。
* `incomplete`：目录存在但缺少 manifest 或 ZIP；返回 warnings，不抛 500。
* `invalid_manifest`：manifest JSON 无法解析或 schema/case_id 不匹配；返回 warnings，不抛 500。

路径边界：

* 只扫描 `runtime.traceusb_home / "exports" / "case-archives" / case_id`。
* 每个 archive dir 必须是该 root 的直接子目录。
* 所有返回 rel path 必须相对当前 `TRACEUSB_HOME`。
* 不读取 `config/`、`.env` 或任何非 archive root 路径。

### 5.2 API

在 `backend/app/api/case_archives.py` 新增：

* `GET /api/cases/{case_id}/archives`
* `GET /api/cases/{case_id}/archives/{archive_id}/download?artifact=manifest_json|manifest_md|zip`

API 行为：

* case 不存在：`404`
* archive 不存在：`404`
* artifact 参数不合法：`400`
* `manifest_json` / `manifest_md` / `zip` 使用 `FileResponse` 返回文件。
* download endpoint 必须复用 bounded resolver，拒绝 archive_id 越界和路径穿越。

Download endpoint 是本切片专用的 archive artifact 边界。现有 `Artifact Viewer` 仍保持 case-local，不扩大到 top-level `exports/`。

## 6. 前端设计

在 `frontend/src/api/client.ts` 新增：

* `CaseArchiveListResponse`
* `CaseArchiveListItem`
* `listCaseArchives(caseId)`
* `caseArchiveDownloadUrl(caseId, archiveId, artifact)`

在 `frontend/src/pages/InvestigationNotebook.tsx` 的 `CaseArchiveExportPanel` 中：

* 面板标题保持 `Case Archive / Restore`。
* 加载当前 case archive 列表。
* 导出成功后刷新列表。
* 列表展示 `archive_id`、`created_at`、`status`、`file_count`、`total_bytes`、ZIP SHA256、manifest rel path、ZIP rel path。
* 提供三个只读动作：下载 `manifest.json`、下载 `manifest.md`、下载 ZIP。
* `incomplete` 或 `invalid_manifest` 显示 warning，不阻断其他 archive 展示。

UI copy 使用中文 UI + English security terms，例如：

* `Case Archive 历史`
* `Archive status`
* `manifest.json`
* `ZIP SHA256`
* `Download ZIP`

## 7. Smoke 验收

在 `scripts/smoke_portable.py` 的 Case Archive 段落增加：

```text
case_archive_list_status=200
case_archive_list_has_entry=True
case_archive_list_sha256_present=True
case_archive_list_file_count_present=True
case_archive_list_manifest_json_download_status=200
case_archive_list_manifest_md_download_status=200
case_archive_list_zip_download_status=200
case_archive_list_zip_sha256_matches_export=True
case_archive_list_no_side_effect=True
case_archive_list_path_bounded=True
```

不要求本切片生成新的 release distribution zip；完成后以 backend focused tests、frontend UI-state、frontend build、portable smoke 为主，必要时再跑 release checkpoint。

## 8. 文档更新

完成后更新：

* `docs/design/22_P0_STATUS_MATRIX.md`
* `docs/dev/CURRENT_STATE.md`

新增 P1 行：

`Case Archive List / Download Management v1`

状态说明必须明确：

* 只读 archive list / download。
* 不做删除。
* 不做一键 restore。
* 不改变 fixed `TRACEUSB_HOME/cases`。

## 9. 风险

1. **路径越界**：download endpoint 必须只允许 archive root 下的 direct child archive artifact。
2. **把只读切片做成生命周期管理**：本切片不做删除、清理、配额和一键 restore。
3. **损坏 archive 导致列表崩溃**：单个损坏 archive 只标记 warning，不影响列表整体返回。
4. **Artifact Viewer 边界被扩大**：不修改 Artifact Viewer 的 case-local 限制，避免让通用读取接口访问 top-level exports。
