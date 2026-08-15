# Customer-authorized MiniMax Evidence Egress v1

## 1. 状态

状态：`done / local and packaged synthetic verified`

日期：`2026-07-27`

本切片允许 TraceUSB 在客户已经给出案件级云端分析授权后，把当前调查所需的、
有限的原始文本 Evidence 片段一次性发送给 MiniMax。它不默认上传整个 Case，
不把模型 narrative 当作授权，也不把授权或发送记录当作 Evidence / Claim /
confirmed fact。

完整威胁模型和实现基线见：

* `docs/superpowers/specs/2026-07-27-traceusb-minimax-evidence-egress-design.md`

## 2. Durable authority

Schema V6 增加：

* `cloud_evidence_authorizations`
* `cloud_evidence_transfers`

Authorization 是 current-Case 预授权 envelope：

* 只允许创建时已经存在的 current-Case Evidence IDs；
* 只允许 closed data category；
* TTL 不超过 24 小时；
* 单 excerpt 不超过 3072 bytes；
* 单 authorization 累计不超过 65536 bytes；
* `operator_label` 是 self-declared label，不是 authenticated identity；
* revoke 后新 transfer fail closed。

Transfer exact 绑定：

* Case
* Run
* durable ToolCall
* authorization
* Evidence ID 与完整 Evidence SHA256
* data category
* byte range
* excerpt SHA256
* purpose

`prepared -> sending -> sent | outcome_unknown` 是安全状态机。
`BEGIN IMMEDIATE` 在 provider egress 前一次性提交 quota；`sending` 之后的
timeout、cancel、transport failure 或状态不确定性不得自动重试 raw bytes。

## 3. Evidence authority 与 raw-byte boundary

`open_verified_text_evidence(...)` 使用 current-Case managed path guard，并在同一
open file descriptor 上完成：

1. file size 校验；
2. full SHA256 校验；
3. exact excerpt read；
4. UTF-8 严格解码。

Composite `command_output` Evidence 与 binary source type不允许作为本 Tool 的
raw text source。Gateway egress 前会再次验证 authorization、Evidence hash、
excerpt hash、range 与 quota。

Raw excerpt 不进入：

* ordinary ToolOutcome；
* Audit details / `audit.log`；
* authorization / transfer API；
* AI Console inspector；
* terminal Artifact；
* error message。

API Key exact value如果出现在 authorization metadata、purpose或excerpt中，
transfer在 provider egress 前被拒绝。

## 4. Runtime Tool 与 provider one-shot substitution

新增 exact 第 26 个 Runtime Tool：

```text
evidence_excerpt_share
```

ToolOutcome 只返回 opaque transfer metadata：

```text
transfer_id
authorization_id
evidence_id
data_category
byte_start
byte_length
excerpt_sha256
purpose
raw_excerpt_in_outcome=false
confirmed_fact=false
```

Raw excerpt不直接写入 ToolOutcome，因为 Codex Runtime 会在后续 provider request
中携带完整 history。若 raw bytes进入 durable ToolOutcome，同一 Evidence 会在每个
后续 turn 重复上传。

`CodexMiniMaxGateway` 采用 provider-bound one-shot substitution：

1. 解析 exact `evidence_excerpt_share` ToolCall/ToolOutcome；
2. 在 current server-bound Case/Run下取得 transfer lease；
3. 只替换当前 MiniMax provider payload中的对应 `tool_result`；
4. 首个合法 provider event 后将 transfer标记为 `sent`；
5. 后续完整 history只注入 sanitized `already processed` marker。

Codex stable MCP namespace `mcp__traceusb`、内部 `traceusb` 和无 namespace 的
确切 ToolCall格式均被识别；不接受模糊 namespace matching。

## 5. HTTP / UI surface

Operator-facing API：

```text
GET  /api/agent/cloud-evidence-authorizations
POST /api/agent/cloud-evidence-authorizations
POST /api/agent/cloud-evidence-authorizations/{authorization_id}/revoke
GET  /api/agent/cloud-evidence-transfers
```

List API返回 policy constraints和 metadata，明确
`raw_excerpt_in_response=false`。

AI Investigation Console 提供：

* existing Evidence / closed category scope选择；
* source、source ref、self-declared operator label；
* 1–24小时 TTL；
* authorization list与revoke；
* metadata-only transfer inspector；
* default-deny、non-DLP、unauthenticated operator、provider retention与法律边界说明。

## 6. 明确不覆盖

本切片不解决：

* 操作员手工把客户数据粘贴到 chat prompt；
* Full-Access Command主动复制或外传数据；
* 通用 heuristic DLP；
* RBAC、authenticated operator、双人审批；
* provider retention、地域、DPA或法律意见；
* tamper-resistant enforcement、binary signing；
* 真实客户数据或真实 MiniMax provider round trip验证。

## 7. 验证证据

```text
backend focused adjacent = 90 passed, 1 warning
backend full = 1611 passed, 1 warning
frontend UI-state = 113 passed
frontend production build = pass
source synthetic Cloud Egress probe = pass
packaged synthetic Cloud Egress probe = pass
portable full prototype smoke = pass
strict portable manifest = 4952 / 0 missing / 0 mismatch / 0 unexpected
```

Packaged probe证明：

* exact 26-tool boundary；
* Schema V6；
* actual MCP structured ToolOutcome不含raw；
* 首个provider payload exact raw只出现一次；
* durable `sent`；
* replay不再包含raw并携带sanitized marker；
* Audit不含raw。

这些证据只属于 synthetic local/package verification，不代表真实客户授权证明、
真实客户Evidence、live provider、真实SSD或不同物理主机验证。
