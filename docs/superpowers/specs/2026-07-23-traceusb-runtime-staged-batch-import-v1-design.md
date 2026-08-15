# Runtime staged attachment batch Import v1（Codex preliminary）

## 目标

新增 model-visible `evidence_import_staged_batch`，让 Runtime 在一个 durable ToolCall 中处理最多 8 个当前 Case staged attachment，减少多附件调查对 10-step Turn budget 的消耗。现有 `evidence_import_staged` 保持兼容并继续提供单件详细 preview。

## 输入与边界

输入只有：

```json
{
  "items": [
    {"attachment_id": "ATT-...", "source_type": "generic_log"}
  ]
}
```

- `items` 为 1–8 个，顺序稳定，`attachment_id` 必须唯一；需要实际导入的 staged bytes 总和不得超过 256 MiB。
- Case、Run、ToolCall、runtime identity、host path、URL、Evidence ID 和输出路径均由服务端绑定或生成。
- closed `source_type` 复用现有 `ALLOWED_SOURCE_TYPES`。
- exact domain-tool manifest 从 14 增至 15；单 Turn 10-step budget 不变。
- 不新增 UI multi-file upload、source-type 自动推断、Graph/Task/confirmed Claim side effect。

## 推荐语义：preflight + bounded sequential execution

不伪装成 filesystem/DB 全原子 batch。现有 import pipeline 会复制文件、写 Evidence、parser artifact 和 Audit；为 v1 强行做跨文件原子事务会重写已验证 pipeline，并仍无法让多文件 rename 与 SQLite commit 真正原子。

处理分两阶段：

1. **全批 preflight**：验证完整 input、唯一 handle、current Case membership、允许状态、source type、staged bytes/size/SHA256、总字节上限和已 imported linkage。可预见的确定性失败必须在任何新 Evidence import 前暴露。
2. **按输入顺序执行**：每项复用单件 claim、post-claim integrity recheck、unique adoption、Evidence Gate 与 Audit 逻辑。并发状态变化产生的确定性 item rejection 显式记录；互不依赖的后续 item 可以继续。

## 结果语义

- 任一 item 在全批 preflight 失败：outer ToolCall=`failed`，不创建任何新 Evidence；若失败是 staged bytes integrity tamper，可沿用单件语义把该 attachment 标记 invalid 并返回其 Audit。
- 全部成功或 reuse：outer ToolCall=`completed`，`batch_status=completed`。
- 存在确定性 item rejection、但所有 side effect 均可判定：outer ToolCall=`completed`，`batch_status=partial_failure`，逐项返回 `imported|reused|rejected`。这里 completed 表示 batch processor 已完成，不表示每项成功。
- 任一 item 进入不确定 side-effect boundary：立即停止，outer ToolCall=`outcome_unknown`，session revoke；返回此前已确认 item 的 bounded refs 和当前 `unknown` item，不继续处理后续项，不自动 retry。
- exact same durable ToolCall replay 返回已持久化 ToolOutcome，不重复执行。
- 新 ToolCall 可 reuse 已 imported item；`invalid/outcome_unknown/importing` item 不得自动恢复。

Batch 输出不返回 raw preview、文件正文或绝对路径，只返回 bounded attachment/Evidence metadata、per-item status/error、Evidence refs、Audit refs、`adopted/reused`。模型需要正文时继续使用 `evidence_search`。Top-level `evidence_refs/audit_refs` 只聚合 `imported|reused` 的完整 authority；unknown item 即使已有 possible Evidence/Audit ID，也只放在 per-item `possible_*` 字段，不进入 top-level refs。未执行 item 固定标记 `not_started`。

## Audit 与幂等

- 每个成功 item 继续写 `agent.evidence.imported_staged`，但 deterministic Audit ID 绑定 Case、Run、batch ToolCall 与 attachment ID，避免同一 batch 内 collision。单件 Tool 继续使用原 `{case, run, tool_call, action}` ID 和原 Audit details，保持已有 persisted contract。
- attachment durable claim 仍绑定 outer batch ToolCall ID；同一 attachment 的并发 claim 继续由 `BEGIN IMMEDIATE` 串行化。
- 已 imported reuse 返回原 Evidence/Audit linkage，不新增 Audit。
- integrity invalidation 和 outcome-unknown Audit 保持 per attachment；batch ToolOutcome 是 batch summary，不另造容易与 item state 漂移的第二份 summary Audit。
- Audit mirror failure属于 unknown outcome，停止 batch；下一次只能由操作员/新显式 ToolCall基于 attachment list判断，不自动重放。

## 架构改动

1. `EvidenceImportStagedBatchInput` 与 15-tool manifest。
2. 将单件 import 拆成“ToolCall context validation + `_import_one_core`”，single/batch 共用同一 authority pipeline。Preflight 允许 `staged`、可验证的 `imported` reuse，以及仅由当前 batch ToolCall 持有的 `importing` crash recovery；其它 `importing/invalid/outcome_unknown` fail closed。
3. per-item audit identity 显式接收 `tool_name + attachment_id`，single 旧 ID/旧 details 保持兼容。
4. batch service 聚合 per-item result、refs、dynamic side effects，并在 unknown 时保留已知 partial context。无需修改通用 `ToolOutcome` schema；`batch_status/results/counts` 放入现有 bounded `details`。
5. 更新 Runtime config/protocol/build contracts、pinned/live/packaged probes、governance docs 与 portable package。

## Acceptance

- 2–8 个 staged item 单 ToolCall 导入，Evidence/Audit/portable path 均有效。
- input duplicate、cross-Case、secret、unsupported source type、oversize batch fail closed。
- preflight deterministic failure返回 ToolCall `failed`，不产生其它 Evidence import。
- imported reuse + new staged item mixed batch。
- concurrent claim、post-claim tamper、unique/ambiguous adoption。
- middle item deterministic rejection产生明确 `partial_failure`；middle item uncertainty停止后续项并返回 `outcome_unknown`。
- unknown top-level refs 只含此前完整 item；current unknown 只暴露 bounded `possible_*`，remaining 固定 `not_started`。
- per-item Audit 无 collision；completed/unknown replay 不重复副作用。
- exact 15-tool manifest、10-step budget、focused/full/UI/build、pinned/live/packaged、embedded portable Gates。

## 暂不做

- 跨文件强原子事务或 rollback 已导入 Evidence。
- 自动 retry / auto-resume `outcome_unknown`。
- per-file source type inference、batch mapping、nested ZIP、UI multi-file picker。
- 把 imported Evidence 自动写 Graph、Task 或 confirmed Claim。

## Claude 事后审查与 Codex 裁决

接受：

- 明确 preflight failure 的 outer status。
- unknown partial refs 只聚合 fully completed item。
- batch per-item Audit ID 必须包含 attachment ID。
- preflight 检测其它 ToolCall 持有的 `importing` claim。

修正 Claude：

- 当前单件 validation 不是未持久化的 “ToolCall ERROR”，而是 Registry 映射为 durable `ToolCallStatus.FAILED`；batch preflight保持同一语义。
- 当前单件 Audit ID **没有** attachment ID；只对 batch 增加 per-item scope，不能改写 single persisted identity。
- batch metadata 可放在现有 `ToolOutcome.details`，不需要给通用 domain model 增加 optional batch fields。
- preflight 不能一律拒绝 `imported` 或同 ToolCall `importing`，否则破坏 reuse 和 crash adoption。

额外接受的本地补强：

- 8 个单文件理论上可达 800 MiB，而 MCP deadline 为 240 秒；v1 增加 256 MiB staged-work total bound，降低 USB/SSD I/O 导致的 timeout/unknown 风险。
