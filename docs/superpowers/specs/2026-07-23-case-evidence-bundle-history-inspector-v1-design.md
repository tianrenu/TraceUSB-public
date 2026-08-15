# Case Evidence Bundle History Inspector v1（Codex preliminary/final）

## 目标

让操作员在刷新或重启后仍能从 Investigation Notebook 发现current Case已有的Case Evidence Bundle snapshots，bounded preview manifest，并下载经过Audit authority与SHA256复核的manifest/ZIP。

本切片是read-only inspector，不生成新bundle，不删除、覆盖、修复或重打包，不新增Runtime model-visible Tool。正式Runtime继续保持exact 18 domain tools与10-step budget。

## Codex初步方案

新增独立模块：

```text
backend/app/services/evidence_bundle_history.py
```

新增HTTP surface：

```text
GET /api/cases/{case_id}/exports/bundles?limit=50
GET /api/cases/{case_id}/exports/bundles/{bundle_id}/download?artifact=manifest_json|manifest_md|zip
```

Notebook复用既有`ArtifactViewerDrawer`读取manifest，不在list response内联manifest items或Raw Evidence内容。

## Claude事后审查状态与Codex裁决

Codex先完成仓库审计与完整baseline，再按既有同项目session调用Claude Code事后审查。外部网关返回403余额不足并最终映射为500无可用channel，没有产生有效审查意见；未继续重试。

最终方案由Codex依据本地source-of-truth裁决：

- 接受独立history service，不把Case Archive和Evidence Bundle过早泛化成generic framework。
- 唯一`export.bundle.saved` Audit是`ready`与download的authority硬门槛。
- list只做bounded manifest/metadata验证，不在每次刷新时hash全部ZIP。
- download前重新计算目标artifact SHA256并与Audit expected hash比较。
- invalid/incomplete snapshot可通过existing Artifact Viewer做diagnostic manifest preview，但正式download endpoint对Audit/hash fail closed。
- list只返回portable relative paths，不新增absolute host paths。
- read不写Audit，保持0 side effects并避免审计噪声。
- `FileResponse` hash后reopen的TOCTOU残余与既有Case Archive/Artifact Viewer边界一致；跨全系统handle-level verified streaming属于独立hardening，不在本切片抽取私有Evidence Gate helper。

## List contract

Schema：

```text
traceusb.case_evidence_bundle.list.v1
```

请求：

- `limit`默认`50`
- 最小`1`
- 最大`200`

目录：

```text
cases/<case_id>/exports/bundles/<bundle_id>/
```

约束：

- 只枚举bundle root的direct child。
- bundle ID必须匹配`BUNDLE-YYYYMMDDTHHMMSSZ-<suffix>`。
- 结果按bundle ID/created_at倒序。
- unknown directory不进入items，只累计`skipped_entry_count`。
- manifest JSON读取上限`8 MiB`；单个snapshot异常降级，不让整个列表失败。
- response不含absolute path、manifest items、Raw Evidence内容或secret。

Response：

```json
{
  "schema_version": "traceusb.case_evidence_bundle.list.v1",
  "case_id": "CASE-...",
  "bundle_root_rel_path": "cases/CASE-.../exports/bundles",
  "total_count": 2,
  "returned_count": 2,
  "skipped_entry_count": 0,
  "truncated": false,
  "bundles": [
    {
      "bundle_id": "BUNDLE-...",
      "created_at": "2026-07-23T00:00:00+00:00",
      "status": "ready",
      "manifest_json_rel_path": ".../manifest.json",
      "manifest_json_sha256": "...",
      "manifest_md_rel_path": ".../manifest.md",
      "manifest_md_sha256": "...",
      "zip_rel_path": ".../case-evidence-bundle.zip",
      "zip_sha256": "...",
      "included_file_count": 3,
      "manifest_only_count": 12,
      "audit_id": "AUD-...",
      "download_verifies_sha256": true,
      "warnings": []
    }
  ],
  "side_effects": {
    "writes_files": false,
    "writes_audit": false,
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

Status：

```text
ready
incomplete
invalid_manifest
unverified_audit
integrity_metadata_mismatch
invalid_path
```

`ready`需要：

1. manifest JSON/Markdown/ZIP均存在；
2. manifest JSON在8 MiB内且可解析；
3. schema/case_id/bundle_id identity exact；
4. 恰好一个current Case `export.bundle.saved` Audit绑定相同bundle ID；
5. Audit中的三个expected rel paths、SHA256与counts与当前snapshot metadata一致。

`ready`不表示list已重新hash ZIP；response固定`download_verifies_sha256=true`。

## Download contract

Artifact closed enum：

```text
manifest_json
manifest_md
zip
```

下载前必须：

1. 验证Case存在；
2. 严格验证bundle ID；
3. 确认bundle目录是bundle root direct child且不存在symlink/junction/reparse alias；
4. 找到唯一`export.bundle.saved` Audit；
5. Audit expected rel path必须等于服务端计算路径；
6. 文件存在；
7. 当前bytes SHA256必须等于Audit expected hash。

错误映射：

- missing Case/artifact：HTTP 404
- bad bundle ID/artifact/path：HTTP 400
- Audit missing/ambiguous或path/hash authority mismatch：HTTP 409

下载返回：

- JSON：`application/json`
- Markdown：`text/markdown; charset=utf-8`
- ZIP：`application/zip`

filename包含bundle ID，避免多个snapshot下载时互相覆盖。

## Notebook inspector

`CaseEvidenceBundlePanel`增加：

- 自动history load；
- Refresh；
- 手工export成功后刷新；
- status/count/hash/Audit/warnings展示；
- manifest JSON/Markdown bounded Preview，复用`ArtifactViewerDrawer`；
- 三类download按钮；
- 非`ready`项不突出或不启用正式download，只保留diagnostic preview。

不把history合并进Notebook聚合response，避免Notebook payload和服务职责继续膨胀。

## 安全与不变量

- read-only：0 Files/DB/Audit/Graph/Task/Evidence/Command/Claim/confirmed fact writes。
- 不调用LLM、不执行Command。
- 不上传外部。
- 不复制或下载Raw Evidence bytes；ZIP保持既有manifest-only规则。
- caller不能提供path或hash。
- Case、bundle root、artifact filename与expected authority均由服务端绑定。
- 不返回API Key、credential内容、absolute host path或manifest item内容。
- exact 18 tools、10-step不变。

## Acceptance

- empty list、two snapshots ordering、limit/truncation通过。
- invalid ID、unknown directory、missing artifact、manifest过大/损坏/schema/case/bundle mismatch按契约处理。
- Audit missing/ambiguous/path/count mismatch不成为ready。
- 三类download MIME/filename/hash通过。
- tampered artifact download返回409。
- traversal、cross-Case path、symlink/junction/reparse alias fail closed。
- list/preview/download前后Audit/Graph/Task/Command/Evidence不变。
- Frontend types/client/Notebook inspector与UI-state tests通过。
- portable smoke验证list、preview/download、ZIP hash、no-side-effect和path bounded。
- focused/full/UI/build/docs/compile/diff/secret、embedded portable与source hash通过。

## 暂不做

- Runtime bundle list/read Tool。
- bundle delete/overwrite/latest alias/cleanup。
- split/incremental bundle。
- Audit mirror reconciler。
- delivery approval。
- inline完整manifest或Raw Evidence bytes。
- 全系统handle-level verified streaming重构。
- 真实SSD/cross-host、M6或code signing完成声明。
