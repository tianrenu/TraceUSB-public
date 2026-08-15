# Runtime Case Evidence Bundle Export v1（Codex preliminary）

## 目标

让正式 Codex-derived Runtime 在调查交付阶段直接生成 current Case 的 Case Evidence Bundle，并把可验证的 manifest JSON、manifest Markdown、ZIP 与 Audit authority交还给模型和AI Console。

该能力复用既有 `save_case_evidence_bundle()`，不新建第二套 exporter，不上传外部，不复制Raw Evidence bytes，不生成Evidence、Claim、Graph、Task、Command或confirmed fact。

## 推荐方向

新增单个 model-visible Tool：

```text
case_evidence_bundle_generate
```

- category：`WRITE_ARTIFACT`
- input：严格空对象
- output：bounded metadata + 3个case-local ArtifactRef + 1个Audit ref
- exact domain-tool manifest：17 → 18
- 单Turn domain step budget：仍为10

该动作与现有 `investigation_review_generate`、`final_report_draft_generate` 同级，是追加式、本地、可见、可审计artifact write。Initial Full-Access Prototype 不为它自动增加approval gate；模型若确实需要操作员决定调查方向，仍应先显式调用 `confirmation_request`。

## 既有服务契约

`backend/app/services/evidence_bundle.py` 已实现：

- current Case binding；
- report、audit export、derived analysis、AI context、Request Pack、Blocker Recovery artifact收集；
- Raw Evidence只进入manifest metadata，不复制原始bytes；
- credential path/content hygiene；
- bundle-local JSON/Markdown manifest；
- ZIP与SHA256；
- `export.bundle.saved` Audit；
- 不调用LLM、不执行Command、不写Graph/Task/EvidenceRecord/confirmed fact。

Runtime只增加受控adapter，不改变现有API默认语义。

## Runtime-only pre-write resource boundary

成熟API继续保持原行为。Runtime调用service时额外传入可选边界：

```text
max_copied_bytes = 48 MiB
max_item_count = 1000
max_manifest_bytes = 8 MiB
```

service必须在任何bundle directory、copy、manifest、ZIP或Audit写入前完成边界检查。

实现顺序：

1. 收集deduplicated copied candidate paths；
2. 收集manifest-only Evidence metadata；
3. 在hash/copy前检查candidate copied bytes与总item count；
4. 计算item hashes、运行credential hygiene；
5. 在内存中生成manifest JSON/Markdown文本；
6. 检查combined manifest bytes；
7. 通过后才开始写文件、ZIP和Audit。

新异常：

```text
EvidenceBundleLimitError
```

只携带bounded reason code、actual与limit，不携带host path或文件内容。Runtime handler将它与pre-write `EvidenceBundleHygieneError`映射为durable `FAILED`、`SideEffects()`，不revoke session；其它执行异常保留write-side `outcome_unknown` + session revoke语义。

48 MiB copied bytes与8 MiB manifest text为64 MiB单ArtifactRef ZIP上限保留空间；现有Artifact verifier仍保持单文件64 MiB、单ToolCall总计128 MiB，不为本切片全局放宽。

若在写入后遇到crash、Audit mirror失败、ArtifactRef path/hash/size无法重新确认，必须进入`outcome_unknown`，不得伪装completed，也不得自动retry。

## Tool input

只接受：

```json
{}
```

模型不能提供：

- Case ID、Run ID、ToolCall ID；
- host path、relative path或cwd；
- bundle ID、Audit ID；
- include/exclude pattern；
- Raw Evidence copy开关；
- artifact content或credential。

Case、Runtime identity、输出目录与resource policy全部由服务端绑定。

## Tool output

成功时：

```json
{
  "status": "completed",
  "summary": "已生成 Case Evidence Bundle snapshot。",
  "details": {
    "content_type": "case_evidence_bundle",
    "schema_version": "traceusb.case_evidence_bundle.v1",
    "bundle_id": "BUNDLE-...",
    "included_file_count": 7,
    "manifest_only_count": 12,
    "evidence_manifest_summary": {
      "total_count": 12,
      "raw_evidence_manifest_only": true
    },
    "snapshot_semantics": "new_bundle_per_new_tool_call",
    "confirmed_fact": false
  },
  "evidence_refs": [],
  "artifact_refs": [
    {"kind": "case_evidence_bundle_manifest_json", "rel_path": "...", "sha256": "..."},
    {"kind": "case_evidence_bundle_manifest_md", "rel_path": "...", "sha256": "..."},
    {"kind": "case_evidence_bundle_zip", "rel_path": "...", "sha256": "..."}
  ],
  "audit_refs": ["AUD-..."]
}
```

约束：

- 不返回service原始result、items、absolute paths、Raw Evidence内容或secret。
- 三个ArtifactRef必须全部通过case-local path、存在性、SHA256、单文件与总hash budget验证；任一缺失均不能completed。
- `evidence_refs=[]`表示本Tool不创建或重新声明Evidence authority，不表示bundle没有Evidence metadata。
- Raw Evidence ID、filename、source type与SHA256只存在于manifest artifact；Raw Evidence bytes仍留在Case workspace。
- `confirmed_fact=false`。

## Snapshot、replay与重复调用

- 每个新的durable ToolCall生成新的bundle snapshot；既有bundle不覆盖、不删除。
- completed exact replay只返回原ToolOutcome、原bundle ID与原ArtifactRefs，不重新执行service。
- `outcome_unknown` exact replay不自动执行handler。
- 新ToolCall是新的显式动作，可以生成新的snapshot；v1不限制每Case次数。
- overwrite、latest alias、incremental bundle、split bundle与cleanup不在v1。

## Audit与unknown

既有service写`export.bundle.saved` Audit。Runtime adapter只返回该Audit ID，不创建第二个bundle-domain Audit。

- hygiene/limit rejection发生在任何写入前：durable `FAILED`，无Audit、无artifact。
- service写文件或Audit后的异常：`outcome_unknown`，session revoke。
- completed exact replay不重复Audit。
- Audit mirror repair reconciler不在本切片；unknown不得自动retry。

## UI/API

- 不新增写API，继续复用现有 `POST /api/cases/{case_id}/exports/bundle`。
- AI Console generic Tool card展示Tool status、3个Artifact chips与Audit ref。
- v1不新增专用Confirmation card。
- case-local bundle list/read API与Notebook历史列表有价值，但属于独立read-only v2；不能在本切片顺手扩大。
- Investigation Review已能发现existing bundle manifest，可作为后续聚合入口。

## Claude事后审查与Codex裁决

接受：

- 明确Raw Evidence manifest-only与`evidence_refs=[]`的区别；
- 明确每个新ToolCall生成snapshot，exact replay返回original；
- 增加pre-write Runtime resource hardening；
- 增加small/large/hygiene/replay/two-call测试。

修正Claude：

- 仓库Artifact verifier实际为单文件64 MiB、单ToolCall总计128 MiB；不能只引用单一64 MiB。
- post-write `outcome_unknown`不是defect，而是side-effect boundary后的正确fail-closed状态。
- 不采用`sum * 1.2`模糊ZIP estimate；采用service内部exact copied bytes/item/manifest text边界，并在任何写入前拒绝。

暂缓：

- bundle list/read API与Notebook历史列表；
- Audit mirror reconciler；
- split/incremental bundle；
- 调用频率限制；
- bundle delivery approval gate。

## Acceptance

- exact 18-tool manifest，10-step budget不变。
- strict empty schema；caller不能提供Case/path/identity/include policy。
- small Case生成exact 3 ArtifactRefs，path/hash/size可验证。
- ToolOutcome不含absolute path、items、Raw Evidence内容或secret。
- `evidence_refs=[]`、`confirmed_fact=false`、0 Evidence/Claim/Graph/Task/Command side effects。
- Raw Evidence只在manifest metadata中，ZIP不复制Raw Evidence bytes。
- 48 MiB copied bytes、1000 items、8 MiB manifest任一越界均在写入前durable FAILED。
- credential hygiene rejection在写入前durable FAILED。
- same Case两个不同ToolCall生成两个bundle；completed exact replay不生成第三个。
- post-write uncertainty不自动retry。
- generic AI Console可显示bundle Artifact chips。
- focused/protocol/config/build/full/UI/static/secret通过。
- pinned、live、packaged deterministic与embedded portable Gates通过。
- strict portable manifest、cases/config/ports/pyc hygiene与shipped source hash通过。

## 暂不做

- 复制Raw Evidence bytes进delivery ZIP。
- bundle history list/read/download API。
- overwrite/latest alias、删除、过期、压缩分卷或incremental update。
- same-Run confirmation resume或产品化审批。
- Case Archive export/restore Runtime Tool。
- 真实SSD/cross-host或M6完成声明。
