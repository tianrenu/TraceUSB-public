# TraceUSB Customer-authorized MiniMax Evidence Egress 设计

状态：Codex implementation baseline；唯一外部战略审查调用失败，未获得审查意见

日期：2026-07-27

> 本议题属于重大客户数据出口边界，因此 Codex 在独立形成本文后按用户规则发起
> 一次 Claude Code post-hoc review。调用失败且 stdout/stderr 均为空；failure
> artifact 已保存到 `logs/claude_reviews/`。本任务不再重试 Claude，后续设计判断、
> 实现和验证由 Codex 基于本地 source of truth 完成。

## 1. 目标

在客户已经给出案件级云端分析授权后，允许 Agent 自动把当前调查所需的、有限的
原始文本 Evidence 片段发送给 MiniMax，同时满足：

1. 默认拒绝，模型 narrative 或 Tool 参数不能自行产生授权；
2. 每次发送都绑定 current Case、Run、ToolCall、Evidence、data category、purpose、
   byte range 和仍有效的 pre-approved scope；
3. 原始片段只在 provider egress 边界读取和注入，不进入 Audit、UI 列表、普通
   ToolOutcome、terminal Artifact 或日志；
4. 发送前后有 durable、可恢复、可审计状态，network uncertainty 不得静默重试；
5. 不把“已授权发送”误写成 Evidence、Claim、Graph 或 confirmed fact。

本切片只处理 **TraceUSB-managed Raw Evidence excerpt**。它不是通用 DLP，不能
确定性识别操作员手工粘贴到聊天框的任意客户数据，也不追溯改写现有 bounded
summary / ToolOutcome 数据流。UI 必须明确该限制。

## 2. 已确认产品方向

用户已选择：客户统一授权后，Agent 可以自动发送当前调查所需的必要完整原始片段，
但不默认上传整个 Case。

因此“统一授权”解释为案件级预授权 envelope，不解释为无限数据授权。每次 egress
仍必须通过确定性 scope、Evidence authority、byte budget 和 Audit Gate。

## 3. 威胁模型

需要阻断：

1. prompt injection 或模型伪造授权 ID、Evidence ID、data category、range；
2. cross-Case Evidence、已篡改 Evidence、路径逃逸、junction/reparse alias；
3. 授权过期、撤销、scope mismatch、quota exhausted 后继续发送；
4. 同一完整 Responses history 导致 Raw Evidence 在后续 provider request 中重复发送；
5. provider request 已可能离机但本地未收到响应时自动重试；
6. Audit / terminal Artifact / UI / exception / provider error 泄露原始片段或 API Key；
7. 先生成 excerpt，后替换 Evidence 文件或 authorization；
8. 并发 Run / duplicate ToolCall 超额消费 quota；
9. 把 self-declared operator label 当成 authenticated customer identity。

不声称解决：

1. 操作员主动把客户数据粘贴到 chat prompt；
2. Full-Access Command 主动编码、复制或外传数据；
3. authenticated operator、RBAC、双人审批、credential vault；
4. provider 侧 retention、区域合规、DPA 或法律意见；
5. binary signing 或 tamper-resistant enforcement。

## 4. 推荐架构

### 4.1 两层 durable authority

Schema V6 新增：

#### `cloud_evidence_authorizations`

案件级预授权：

- `authorization_id`
- `case_id`
- `policy_version`
- `status`: `active | revoked | expired`
- `authorization_source`
- `authorization_source_ref`
- `operator_label`（self-declared）
- `allowed_data_categories_json`
- `allowed_evidence_ids_json`
- `max_excerpt_bytes`
- `max_total_bytes`
- `bytes_committed`
- `valid_from`
- `expires_at`
- `created_at`
- `updated_at`
- `revoked_at`
- `create_audit_id`
- `revoke_audit_id`

V1 不允许 unbounded wildcard。`allowed_evidence_ids` 必须为创建授权时已存在的
current-Case Evidence ID 非空集合；`allowed_data_categories` 必须为闭集。
单段上限建议 `3072 bytes`，案件授权总上限建议不超过 `65536 bytes`，由服务端
closed bounds 强制，不接受客户端扩大。

#### `cloud_evidence_transfers`

一次 ToolCall 准备的 exact excerpt authority：

- `transfer_id`
- `case_id`
- `authorization_id`
- `run_id`
- `tool_call_id`
- `evidence_id`
- `evidence_sha256`
- `data_category`
- `byte_start`
- `byte_length`
- `excerpt_sha256`
- `purpose`
- `status`: `prepared | sending | sent | outcome_unknown | rejected`
- `committed_bytes`
- `prepare_audit_id`
- `send_audit_id`
- `created_at`
- `sending_at`
- `sent_at`

`(case_id, tool_call_id)` 唯一。quota 在 `prepared -> sending` 的
`BEGIN IMMEDIATE` transaction 中一次性 committed；`sent` 与
`outcome_unknown` 都不释放 quota。

### 4.2 新 Runtime Tool

新增 exact 第 26 个 Tool：

```text
evidence_excerpt_share
```

输入：

```json
{
  "authorization_id": "CEA-...",
  "evidence_id": "EVID-...",
  "data_category": "security_log",
  "byte_start": 0,
  "byte_length": 1024,
  "purpose": "Inspect the complete raw event around the observed IOC."
}
```

Tool 在 current Case 内验证授权、Evidence row、文件 SHA256、路径 authority、
文本可解码性和 range，但 **不把 Raw Evidence 放入 ToolOutcome**。ToolOutcome
只返回：

```json
{
  "content_type": "cloud_evidence_excerpt_prepared",
  "transfer_id": "CET-...",
  "evidence_id": "EVID-...",
  "data_category": "security_log",
  "byte_start": 0,
  "byte_length": 1024,
  "excerpt_sha256": "...",
  "purpose": "...",
  "raw_excerpt_in_outcome": false
}
```

这样 durable ToolCall、MCP event、terminal Artifact、Audit mirror 和 UI 不复制
原始片段。

### 4.3 Provider egress substitution

Codex Runtime 会在后续 Responses request 中提交完整 history。若 Raw Evidence
直接成为 `function_call_output`，它会在每轮被重复发送。因此禁止让 ToolOutcome
携带 raw excerpt。

Internal Gateway 在翻译 request 前：

1. 将 `function_call` 与 `function_call_output` 按 `call_id` 配对；
2. 只识别 canonical `traceusb__evidence_excerpt_share` 输出；
3. 从 bounded JSON 中取得 `transfer_id`，不信任其中其他字段；
4. 通过 server-bound Case/Run authority 重读 transfer、authorization、Evidence；
5. 重新校验文件 SHA256、exact range 与 excerpt SHA256；
6. 在 `BEGIN IMMEDIATE` 中将 `prepared -> sending` 并 commit quota；
7. 只对本次 translated provider payload，把 opaque ToolOutcome 替换为带明确
   Evidence ID / range / category / purpose 的 raw excerpt envelope；
8. 第一个合法 provider SSE event 到达后记为 `sent`；
9. 在首个 event 前发生 timeout / transport error 时记为 `outcome_unknown`，
   禁止同一 transfer 自动重试；
10. 后续 full-history request 遇到 `sent/outcome_unknown` transfer 时只保留
    sanitized `already delivered / unavailable` marker，不再次注入 raw bytes。

Gateway callback 必须由 `AgentRuntimeExecution` 以 server-bound `case_id/run_id`
构造，不能接受模型或 HTTP body 传入 Case/Run authority。

### 4.4 Audit

只记录 metadata 和 digest：

```text
cloud.evidence.authorization_created
cloud.evidence.authorization_revoked
cloud.evidence.transfer_prepared
cloud.evidence.transfer_sending
cloud.evidence.transfer_sent
cloud.evidence.transfer_outcome_unknown
cloud.evidence.transfer_rejected
```

Audit details 禁止包含 excerpt text、base64、原始文件路径或 API Key。允许：
Case/Run/ToolCall/Evidence/authorization/transfer refs、category、range、byte count、
Evidence/excerpt SHA256、purpose digest、decision、provider model 和时间。

### 4.5 API / UI

case-local API：

```text
GET  /api/agent/cloud-evidence-authorizations?case_id=...
POST /api/agent/cloud-evidence-authorizations
POST /api/agent/cloud-evidence-authorizations/{id}/revoke
GET  /api/agent/cloud-evidence-transfers?case_id=...
```

创建授权必须由操作员从 current-Case Evidence 中显式选择 Evidence IDs、categories、
expiry 和 byte bounds，并填写 authorization source/ref 与 self-declared label。
UI 必须展示：

- “不是 authenticated customer identity / legal approval proof”；
- allowed Evidence/categories、expiry、remaining quota；
- transfer 状态与 digest，不显示 raw excerpt；
- `outcome_unknown` 不得显示为未发送或可安全重试；
- arbitrary chat paste 和 Full-Access Command 不在本 Gate 覆盖范围。

### 4.6 Data category 闭集

V1：

```text
security_log
network_capture_text
host_triage_text
event_record_text
configuration_text
customer_note
other_text
```

`source_type -> allowed categories` 由服务端 mapping 决定；客户端声明只能进一步
收窄，不能把不兼容 source type 改标为更宽 category。binary PCAP、EVTX、archive、
executable 和 office document 不直接发送，必须先产生独立 text Evidence。

## 5. Replay / failure semantics

1. `prepared` 可在同一 Run 中进入一次 `sending`；
2. `sending/sent/outcome_unknown/rejected` 均禁止 raw reinjection；
3. process crash 后 `sending` 统一恢复为 `outcome_unknown`；
4. Evidence 或 authorization 在发送前变化：transfer `rejected`，不发送；
5. Audit DB commit 后 mirror 失败：fail closed；若已进入 `sending`，按
   `outcome_unknown` 处理，不释放 quota；
6. provider 2xx 后 stream protocol failure仍视为 `sent`，因为 request 已确定离机；
7. new authorization + new ToolCall 才能重新发送同一 range。

## 6. 备选方案及拒绝原因

### A. Raw excerpt 直接放 ToolOutcome

拒绝。完整 Responses history 会重复发送；Raw Evidence 还会进入 durable
ToolOutcome、terminal Artifact、Audit-adjacent surfaces。

### B. Gateway 对所有 prompt 做内容分类/DLP

拒绝作为本切片主 Gate。任意文本数据分类不可做到 deterministic、可证明、无误报；
也无法可靠识别变换/编码后的客户数据。

### C. 授权后允许整个 Case 或未来任意 Evidence

拒绝。scope 不可复核，撤销和 byte accounting 无意义。

### D. 只在 Tool 执行时写“已发送”Audit

拒绝。Tool 完成不等于 provider request 已发生。

### E. 仅 UI warning，不做 provider-bound Gate

拒绝。模型、API 或 replay 可以绕过 UI。

## 7. 实施顺序

1. V6 models/migration、authorization/transfer service和pure tests；
2. case-local API与最小 UI；
3. `evidence_excerpt_share` Tool、exact 26-tool contracts；
4. Gateway pre-send substitution与sent/unknown callback；
5. crash/replay/concurrency、secret/raw absence tests；
6. synthetic provider probe、full backend、UI/build、embedded portable、
   strict manifest/source hash Gate；
7. 文档治理和独立提交。

## 8. 验收标准

必须证明：

1. 无 active exact authorization 时 no raw provider payload；
2. cross-Case、tamper、expired、revoked、category/range/quota mismatch均no send；
3. ToolOutcome、Audit、terminal Artifact、UI、exception中无 raw excerpt；
4. provider 本次 payload恰好包含一次 exact excerpt；
5. 后续 full-history request 不重复包含 raw excerpt；
6. timeout/transport/crash在可能离机时=`outcome_unknown`且不可自动重试；
7. concurrent consume最多一个进入sending；
8. API Key和capability不进入 payload/Audit/log；
9. default existing Runtime / MiniMax path回归不变；
10. portable synthetic probe只使用 synthetic Evidence，不上传客户数据。

## 9. 当前未决问题

1. `max_excerpt_bytes=3072` 是否过小；增大将同时扩大 Runtime event/output contract。
2. provider收到HTTP request但首个SSE event前断线只能标记`outcome_unknown`，无法证明
   provider是否保留内容。
3. 授权来源是独立客户文件、合同引用还是现场口头确认只能由操作员记录；V1不把
   self-declared label包装成身份认证。
4. arbitrary chat paste 与 Full-Access Command 仍是本切片外的明确 residual risk。
