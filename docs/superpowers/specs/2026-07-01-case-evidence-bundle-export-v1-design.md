# Case Evidence Bundle Export v1 Design

## 1. Background

TraceUSB 已完成 P0 release-candidate 和多条 P1 调查能力切片：Investigation Notebook、Artifact Viewer、Customer Request Pack、Blocker Recovery、Web Log Analysis、AI Context、Timeline、EVTX parser、NAT Trace、Persistence Analysis、Triage Correlation、Final Report Draft、DOCX/PDF export 和 Audit Log Export 均已有测试或 portable smoke 证据。

当前缺口在交付端：操作员可以生成报告、审计导出和 derived artifacts，但还没有一个案件级动作把这些交付物汇总成带 manifest、SHA256 和 ZIP 的证据包。真实应急交付通常需要把案件报告、审计、关键派生分析和证据清单一起归档或交给客户/上级，而不是让操作员手工收集路径。

## 2. Claude External Review Summary

Claude 外部审查建议下一条 P1 切片选择 **Case Evidence Bundle Export v1**，并明确把它定义为可交付证据包，而不是 report polish。

关键理由：

1. 当前调查能力已经较厚，交付端一键打包是最高杠杆缺口。
2. 该切片复用已有 final report、audit export、derived artifact、SHA256 和 package manifest 模式，确定性强、风险低。
3. 它与 release package 不重复：release package 是软件分发包，Evidence Bundle 是单个案件的取证交付物。
4. 最大风险是把凭据或非案件配置打入交付包，因此 v1 必须使用 case-local 白名单聚合和 credential hygiene gate。

Codex 综合判断：接受该建议。RAG 和 Linux Quick Triage 仍有战略价值，但当前更适合先闭合案件交付出口。

## 3. Goal

Case Evidence Bundle Export v1 为当前案件生成一个可交付证据包：

* 汇总当前案件的 deterministic report artifacts。
* 汇总当前案件的 audit export artifacts。
* 汇总当前案件的重要 derived artifacts 和 AI context / recovery / request artifacts。
* 生成 JSON manifest 和 Markdown manifest。
* 每个 bundle item 记录 type、label、rel_path、abs_path、size、sha256 和 bundle inclusion mode。
* 生成 ZIP archive，并记录 ZIP SHA256。
* 写入 `export.bundle.saved` audit。

## 4. Non-Goals

本切片不实现：

* 报告品牌、封面、正式排版或 PDF 美化。
* 默认脱敏、遮罩或裁剪 Evidence 内容。
* LLM / MiniMax 调用。
* 命令执行。
* Graph / Task / EvidenceRecord / Command 写入。
* confirmed fact 生成。
* 加密、签名、上传、邮件发送、ticket 集成。
* 跨 case 打包。
* 引入新的打包依赖。
* 把 `config/`、`.env`、API key、token、password、private key 或任何 `TRACEUSB_HOME` 非当前 case 文件打入 bundle。

## 5. Bundle Scope

v1 只从当前案件目录下聚合已知 artifact 类型。

### 5.1 Included File Classes

允许作为 ZIP 内容复制或写入 manifest 的文件：

* `cases/<case_id>/reports/progress-notes/*.md`
* `cases/<case_id>/reports/final-drafts/*.md`
* `cases/<case_id>/reports/final-drafts/*.docx`
* `cases/<case_id>/reports/final-drafts/*.pdf`
* `cases/<case_id>/reports/request-packs/*.md`
* `cases/<case_id>/reports/request-packs/*.json`
* `cases/<case_id>/exports/audit/*.json`
* `cases/<case_id>/exports/audit/*.md`
* `cases/<case_id>/derived/**/*.json`
* `cases/<case_id>/ai/context/*.json`
* `cases/<case_id>/recovery/blocker-links/*.json`

### 5.2 Manifest-Only File Classes

Raw Evidence 和 Command stdout/stderr 可能很大。v1 默认不复制这些大体积原始文件进 ZIP，只在 manifest 中列出元数据：

* Evidence ID
* source_type
* original_filename
* stored_rel_path
* current abs_path
* sha256
* size
* inclusion = `manifest_only`

如果后续需要 full raw evidence bundle，应单独设计容量策略、选择器和介质检查。

## 6. Hygiene Gate

打包前必须执行 hygiene gate。

拒绝打包条件：

1. 候选文件不在 `cases/<case_id>/` 下。
2. 候选路径包含 `config/` 路径段、明确配置文件名、`.env`、`local.env`、`secret`、`token`、`password`、`passwd`、`private-key`、`apikey`、`api_key` 等凭据型名称。合法取证步骤或文件名中的业务词，例如 Quick Triage 的 `network-config.evidence.json`，不得被误判为系统配置路径。
3. 候选文件内容命中明显 secret assignment，例如 `MiniMax_API_KEY=...`、`OPENAI_API_KEY=...`、`ANTHROPIC_API_KEY=...`、`api_key: ...`、`password=...`、`token=...`。
4. 候选 rel_path 是绝对路径、盘符路径、UNC 路径或路径遍历。

如果 hygiene gate 失败，endpoint 返回 400，且不写 bundle artifact、不写 audit。

注意：Initial Full-Access Prototype 不做默认证据脱敏。这里的 hygiene gate 不是脱敏策略，而是交付包不得误纳入系统凭据和配置文件的产品红线。

## 7. Output Model

`POST /api/cases/{case_id}/exports/bundle` 返回：

```json
{
  "case_id": "CASE-...",
  "bundle_id": "BUNDLE-20260701T010203Z-1a2b3c4d",
  "created_at": "2026-07-01T01:02:03+00:00",
  "bundle_dir_abs_path": "...",
  "bundle_dir_rel_path": "cases/CASE-.../exports/bundles/BUNDLE-...",
  "manifest_json_abs_path": "...",
  "manifest_json_rel_path": "...",
  "manifest_json_sha256": "...",
  "manifest_md_abs_path": "...",
  "manifest_md_rel_path": "...",
  "manifest_md_sha256": "...",
  "zip_abs_path": "...",
  "zip_rel_path": "...",
  "zip_sha256": "...",
  "included_file_count": 6,
  "manifest_only_count": 13,
  "items": [],
  "warnings": [],
  "side_effects": {
    "writes_files": true,
    "writes_audit": true,
    "writes_graph": false,
    "writes_tasks": false,
    "writes_evidence_record": false,
    "writes_command": false,
    "calls_llm": false,
    "executes_commands": false,
    "creates_confirmed_fact": false
  },
  "audit": {
    "action_type": "export.bundle.saved",
    "audit_id": "AUDIT-..."
  }
}
```

## 8. Manifest Schema

JSON manifest schema:

```json
{
  "schema_version": "traceusb.case_evidence_bundle.v1",
  "case_id": "CASE-...",
  "bundle_id": "BUNDLE-...",
  "created_at": "...",
  "case": {},
  "summary_counts": {},
  "items": [
    {
      "item_id": "BITEM-001",
      "category": "final_report_pdf",
      "label": "Final Report Draft PDF",
      "source_rel_path": "cases/CASE-.../reports/final-drafts/final-draft.pdf",
      "source_abs_path": "...",
      "bundle_rel_path": "artifacts/reports/final-drafts/final-draft.pdf",
      "size": 12345,
      "sha256": "...",
      "inclusion": "copied",
      "evidence_ids": [],
      "advisory": false,
      "confirmed_fact": false
    }
  ],
  "hygiene": {
    "passed": true,
    "checked_item_count": 6,
    "blocked_reasons": []
  },
  "side_effects": {}
}
```

Markdown manifest is a human-readable index of the same content.

## 9. Save Semantics

Bundle files are saved under:

* `cases/<case_id>/exports/bundles/<bundle_id>/manifest.json`
* `cases/<case_id>/exports/bundles/<bundle_id>/manifest.md`
* `cases/<case_id>/exports/bundles/<bundle_id>/case-evidence-bundle.zip`
* copied files under `cases/<case_id>/exports/bundles/<bundle_id>/artifacts/...`

`manifest.json` should not include volatile self paths before hashing if those paths would become stale. It may include current source paths and final bundle paths because the artifact is generated once and read as immutable output.

Commit behavior:

* writes bundle directory, manifest files, copied files and ZIP;
* writes one `export.bundle.saved` audit;
* does not write Graph / Task / EvidenceRecord / Command / confirmed fact;
* does not call MiniMax;
* does not execute commands.

## 10. API Contract

Endpoint:

* `POST /api/cases/{case_id}/exports/bundle`

No request body in v1.

Error handling:

* missing case: 404
* invalid case ID or hygiene failure: 400
* packaging IO failure: 500 via FastAPI default unless converted to a clear error

## 11. UI Design

Add a compact `Case Evidence Bundle` panel to Investigation Notebook.

Controls:

* `导出案件证据包`

Result view:

* `bundle_id`
* copied item count
* manifest-only count
* ZIP rel path
* manifest JSON / Markdown rel paths
* SHA256 values
* warnings

Copy should be Chinese UI + English security terms:

* "Bundle 只聚合当前 Case artifacts；不调用 LLM、不执行命令、不写 confirmed fact。"
* "Raw Evidence 默认 manifest_only，避免大包体积。"

## 12. Portable Smoke Keys

Portable smoke must validate:

```text
evidence_bundle_status=200
evidence_bundle_manifest_json_exists=True
evidence_bundle_manifest_md_exists=True
evidence_bundle_zip_exists=True
evidence_bundle_zip_sha256_len=64
evidence_bundle_contains_final_report=True
evidence_bundle_contains_audit_export=True
evidence_bundle_contains_derived_artifact=True
evidence_bundle_items_have_sha256=True
evidence_bundle_manifest_only_raw_evidence=True
evidence_bundle_rel_under_exports=True
evidence_bundle_audit_present=True
evidence_bundle_no_credential_leak=True
evidence_bundle_no_graph_task_command_side_effect=True
```

## 13. Acceptance

This slice is accepted when:

1. Backend service and API tests pass.
2. Hygiene gate blocks credential-looking case-local artifacts before bundle/audit write.
3. Bundle manifest and ZIP are written under `cases/<case_id>/exports/bundles/`.
4. Manifest lists copied artifacts and manifest-only raw Evidence with SHA256.
5. Bundle includes existing report, audit export and derived analysis artifacts when present.
6. UI-state tests and frontend build pass.
7. Portable smoke validates the keys above.
8. Status matrix and checkpoint record exact verification evidence.
