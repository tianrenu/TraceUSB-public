# TraceUSB Runtime Staged Attachment Import v1 设计

## 1. 目标

让操作员在 AI Investigation Console 上传文件，但不立即把文件变成 Evidence。TraceUSB 先签发 Case-bound opaque attachment handle；Codex-derived Runtime 只能列出这些 server-issued handles，并通过 `evidence_import_staged` 选择 `source_type` 后导入，形成“上传资料 → AI 识别待导入附件 → Evidence 落盘 → 后续调查”的闭环。

本切片不接受模型提供 host path，不导入任意 URL，不删除附件，不做 ZIP bundle、多文件批处理、terminal Task transition 或 Graph commit。

## 2. Codex 初步方案

### 2.1 API 与持久化

- `POST /api/agent/attachments`：multipart `case_id + file`，流式写入 `cases/<case_id>/imports/staged/<attachment_id>/source/`，沿用 100 MiB 上限、filename sanitization、Case path/reparse boundary。
- `GET /api/agent/attachments?case_id=...`：返回 bounded attachment metadata，供 UI 恢复；不返回文件内容。
- 新增 `StagedAttachmentRecord`：随机 opaque `attachment_id`、Case、原始/安全文件名、abs/rel path、SHA256、size、`staged|importing|imported|invalid|outcome_unknown`、claim ToolCall、claimed source type、Evidence ID、error、timestamps。
- 上传文件成功后，Attachment 与 deterministic Audit 在 Case DB transaction 中写入，再 mirror 到 `audit.log`。失败清理 partial file；不把附件当 Evidence。

### 2.2 Runtime Tools

- `staged_attachment_list`（read）：只列当前 Case 的 staged/importing/imported metadata；model-visible result 不含 abs path、文件正文或任意 host path。
- `evidence_import_staged`（write_case）：输入仅为 `attachment_id` 与 closed `source_type` enum；Case/Run/ToolCall/path/Evidence/Audit identity 均由服务端绑定。
- Runtime domain manifest 从 10 扩展为 12；10-step budget 不改变。

### 2.3 Import exactly-once 与恢复

1. 校验 running durable ToolCall、canonical input、Case 和 secret boundary。
2. `BEGIN IMMEDIATE` claim `staged -> importing`，绑定 durable ToolCall；其他 ToolCall 不能接管。
3. 重新校验 staged managed path、size 与 SHA256，再调用既有 `import_evidence_path`。
4. 导入成功后，把 Attachment、deterministic Runtime Audit 与 Evidence ID 同事务收口，再 mirror Runtime Audit。
5. completed replay 不执行 handler。已 `imported` 的 Attachment只能在 Evidence Gate 重新通过后返回既有 Evidence，绝不重复导入。
6. crash 后若 Attachment=`importing`，只允许通过 source lineage + SHA256 + Case DB Evidence 唯一匹配进行 adoption；无法证明时保持 `outcome_unknown`，不自动重跑。
7. filename/path/size/SHA256 与 NAT contract 在 claim 前验证。managed file 缺失或被篡改时进入 `invalid`；副作用点之后无法证明结果的异常进入 `outcome_unknown` 并 revoke session。
8. 同一 Attachment 的其他 ToolCall在 `importing` 时返回 `attachment_already_importing`；已 `imported` 且 source type 相同则 Evidence Gate 通过后返回既有 Evidence，source type 不同返回 `attachment_source_type_conflict`。
9. Case 内所有 Evidence sequence allocation + import 由同一进程级 Case lock 串行化，避免 Runtime/API/Upload 并发取得相同 Evidence ID；不在本切片重写全部既有 import transaction。

### 2.4 UI

AI Investigation Console 增加附件上传与 pending attachment chips。上传只 stage；UI 明确提示“尚未成为 Evidence”。用户发送调查目标后，AI 通过 list/import Tools 决定导入。现有 Log Import `/api/imports/upload` 即时导入路径保持不变。

`staged_attachment_list` 返回 bounded 的 `staged|importing|imported|invalid|outcome_unknown` 状态。`imported` 只显示 Evidence ID；`importing/outcome_unknown/invalid` 带确定性 guidance，模型不得尝试接管 unresolved claim。

## 3. 方案取舍

- 拒绝把 staged path 拼进 user message：会把 server authority 退化为 prompt convention。
- 拒绝让模型直接调用现有 path import：会开放任意 host path。
- 拒绝上传即 Evidence：现有 `/api/imports/upload` 已提供该能力，不能证明 Runtime Import。
- 选择独立 list Tool，而不是扩展 AgentChatRequest attachment field：Runtime 可在刷新/恢复后从 Case authority 读取 pending handles，不依赖前端上下文。
- 选择 DB record 而不是纯 manifest file：需要 claim、并发、crash/recovery 和 Evidence linkage 的可审计状态。

## 4. Confirmation

Attachment staging 与 Evidence import 都是 additive、可见、可审计动作。Initial Full-Access Prototype 本切片不增加两阶段 confirmation；Tool card 必须展示 filename、size、SHA256、source_type、Evidence ID 与 Audit ID。删除、覆盖、外部路径或 terminal mutation 不在本切片。

## 4.1 Claude 事后审查裁决

- 接受：stage 与 Runtime import 的 mirror failure 必须分别明确；stage DB commit 后 mirror 失败返回 500，但保留可由 GET/list 恢复的 DB record 与文件；Runtime import mirror 失败保持 `outcome_unknown`。
- 接受：定义 same-handle concurrency/error codes，并让 list Tool 展示 unresolved/imported 状态。
- 接受：adoption 必须同时匹配 Case、source type、staged source relative path、SHA256，且只能唯一匹配。
- 接受：现有 Evidence sequence 非 exclusive；本切片增加 Case-scoped process lock，覆盖所有标准 import 入口。
- 拒绝：把 `audit.log` temp/rename 假装成 SQLite+文件原子事务。两种介质无法获得真实原子性，必须显式暴露 commit cut point。
- 拒绝：Evidence file orphan 时自动重跑。无法证明 DB/Audit side effect 的结果保持 `outcome_unknown`，不以“可能覆盖同名文件”为安全依据。
- 暂缓：手工 reconciliation endpoint、附件过期/删除和 reclassification；它们需要独立状态语义与 destructive policy。

## 5. 验收

- opaque handle Case-bound；伪造、跨 Case、path/identity/source forgery fail closed。
- empty/oversized/path escape/reparse/tamper 上传或导入失败且无伪 Evidence。
- list result bounded，无 abs path、正文、secret。
- import 产生正常 Evidence ID、SHA256、raw preview、IOC summary、portable paths 和 Audit。
- same handle 并发/重复/不同 ToolCall 不重复 Evidence；completed replay 不重放。
- 两个不同 Attachment 并发导入也不能取得相同 Evidence ID。
- importing crash 的 proven adoption 与 unresolved `outcome_unknown` 均有测试。
- exact 12-tool manifest、第 10 Step 仍可执行、第 11 Step handler 前拒绝。
- frontend upload/state、focused/full、live MiniMax、portable build/probe/smoke、docs/static/secret Gates 通过。

## 6. 明确保留

真实 SSD/cross-host、M6 legacy cleanup、terminal Task transition、Graph commit、ZIP/batch Runtime Import、附件删除/过期清理和商业产品级 confirmation 仍未完成。
