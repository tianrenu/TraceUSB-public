# Runtime conversational confirmation v1（Codex preliminary）

## 目标

让正式 Codex-derived Runtime 在调查过程中主动提出一个结构化 operator confirmation，当前 Turn 在请求后停止继续调用 domain tools；操作员在 AI Console 中明确 `approve` 或 `reject`，系统把决定持久化、审计并在下一 Run 中通过确定性 Tool 交还给模型。

该能力服务于调查歧义和操作员方向确认，不是 productization 阶段的高危审批 gate。Initial Full-Access Prototype 仍不默认限制 Command，也不把 operator decision、AI rationale 或 confirmation text 当作 confirmed fact。

## Codex 推荐方向

采用 **TraceUSB-owned cross-Run confirmation protocol**：

1. model-visible `confirmation_request` 写入 case-local Confirmation workflow state 与 request Audit。
2. ToolOutcome=`completed`，但 Agent MCP session 在确认请求成功后立即 revoke，形成 deterministic end-of-domain-tools barrier。
3. Runtime 可以生成等待操作员的自然语言总结并正常完成当前 Turn；现有 terminal Artifact、polling 与 one-Run/one-Turn contract保持不变。
4. 操作员通过专用 API 原子写入 `approved|rejected` 决定与 resolve Audit。
5. 下一 Run 收到固定 continuation message，先调用 read-only `confirmation_status_read`，再根据 durable decision继续或改计划。

P0/P1 v1 不直接启用 Codex App Server 的 `item/commandExecution/requestApproval`。当前 TraceUSB process层对任意 server request均fail closed，上游 approval语义也面向host command approval，不等于TraceUSB调查工作流确认。

## 为什么不直接复用 `WAITING_INPUT`

领域模型已有 `RunStatus.WAITING_INPUT`、blocked ToolCall/Step和legacy `resume_blocked_step()`，但正式Runtime链路仍是one Run / one Thread / one Turn：

- `runtime_turn_id` 绑定后不可变；
- Turn Driver不把`WAITING_INPUT`当返回边界；
- response mapper和async polling不映射waiting payload；
- Runtime process关闭后没有正式same-Run next-Turn恢复入口；
- terminal Artifact/Audit只接受真正terminal状态。

在v1同时改写这些契约会把“一个确认工具”膨胀为multi-Turn Runtime恢复迁移，并扩大crash/replay矩阵。cross-Run confirmation保留完整审计因果链，风险更低；same-Run WAITING_INPUT续跑留给独立v2。

## 数据模型

新增case.db表 `agent_confirmations`：

```text
confirmation_id
case_id
source_run_id
source_tool_call_id
question
context
requested_action
evidence_ids_json
status                  pending | approved | rejected
decision_note
request_audit_id
resolve_audit_id
created_at
resolved_at
```

约束：

- `confirmation_id` 由 Case、Run、ToolCall和canonical input确定性派生，格式`CONF-<24 HEX>`。
- 每个source ToolCall最多一个Confirmation。
- `status` 只允许`pending -> approved|rejected`，first decision wins；相同resolve exact replay幂等，不同decision或note返回conflict。
- Confirmation是workflow state，不是Evidence或confirmed fact。
- Confirmation source authority必须是current Case的completed `confirmation_request` durable ToolCall、exact ToolOutcome和request Audit；孤立table row或Audit不能被`confirmation_status_read`当作有效决定。

## Runtime Tools

### `confirmation_request`

类别：`WRITE_CASE`

输入：

```json
{
  "question": "是否继续执行下一阶段调查？",
  "context": "为什么需要操作员决定",
  "requested_action": "批准后模型准备采取的调查动作",
  "evidence_ids": ["EV-..."]
}
```

边界：

- `question`、`context`、`requested_action`均bounded；`evidence_ids`最多20个、current Case only，可为空。
- 非空Evidence必须通过Evidence Gate；request仍是advisory/workflow state。
- 拒绝secret、caller-supplied Case/Run/ToolCall/path/Audit/Confirmation ID。
- Confirmation row与`agent.confirmation.requested` Audit在同一`BEGIN IMMEDIATE` transaction写入。
- request Audit mirror失败或ToolOutcome持久化不确定时按`outcome_unknown`处理，不自动retry。
- 成功或exact completed replay后立即revoke当前MCP session；后续domain call fail closed。

输出：

- bounded Confirmation metadata；
- validated Evidence refs；
- request Audit ref；
- `confirmed_fact=false`、`workflow_state_not_confirmed_fact=true`；
- 不返回secret、绝对路径或自由文件内容。

### `confirmation_status_read`

类别：`READ`

输入只有server-issued `confirmation_id`。

读取时重新验证：

- current Case Confirmation row；
- source Run/ToolCall为completed `confirmation_request`；
- durable ToolOutcome中的Confirmation identity与request Audit exact；
- current Evidence authority；
- resolve Audit与row decision exact一致。

返回`pending|approved|rejected`和bounded request/decision metadata。Operator decision只是工作流方向，不生成Claim、Graph、Task、Evidence或confirmed fact。

exact domain-tool manifest从15增至17，单Turn 10-step budget不变。

## Operator API

新增：

```text
GET  /api/agent/confirmations?case_id=...&limit=...
GET  /api/agent/confirmations/{confirmation_id}?case_id=...
POST /api/agent/confirmations/{confirmation_id}/resolve
```

resolve body：

```json
{
  "case_id": "CASE-...",
  "decision": "approved",
  "note": "可选操作员说明"
}
```

语义：

- 只接受`approved|rejected`。
- current Case和source authority fail closed。
- row state与`agent.confirmation.resolved` Audit同transaction。
- Audit mirror failure返回专用`confirmation_resolved_audit_mirror_failed`，响应明确“DB decision已提交、mirror未完成”；再次提交exact decision+note时读取既有resolve Audit并只修复/重放mirror，不改decision。不同decision或note固定`409 conflict`。
- list只返回current Case bounded metadata，用于页面刷新后恢复pending cards；不改变model-visible Tool数量。
- API不执行requested action，不自动创建Claim/Graph/Task/Command。
- response不显示API Key或MCP capability。

## AI Console

- 在ToolCall card中识别`operator_confirmation_request`。
- pending card显示question、context、requested action、Evidence chips与`批准 / 拒绝`。
- decision提交期间禁用重复点击。
- resolve成功后显示immutable decision，并生成固定continuation draft：

```text
Operator resolved confirmation CONF-... as approved.
Call confirmation_status_read for this ID before taking follow-up action.
```

- v1不在resolve网络请求内自动启动下一Run；操作员显式点击“继续调查”，避免resolve成功而Run启动结果不确定时产生双Run。
- rejected决定同样可继续对话，让AI改计划；不隐藏或删除原请求。

## Session barrier与replay

- barrier只在`confirmation_request` durable outcome为completed且authority有效时触发。
- schema/correlation validation failure在durable ToolCall创建前fail closed；服务级Evidence/authority validation映射为durable`ToolCallStatus.FAILED`。两者都不revoke、不创建Confirmation row/Audit，允许模型在剩余budget内修正；TraceUSB没有`ERROR`这一ToolCall status。
- `outcome_unknown`沿用现有session revoke。
- completed exact replay必须再次revoke新session，不能因为handler未执行而绕过barrier。
- barrier不依赖模型遵守prompt；即使模型继续调用，capability也已失效。

## Alternatives

### A. 直接启用upstream `requestApproval`

拒绝。它改变process server-request fail-closed协议，且主要对应host command approval；TraceUSB shell/filesystem tools已关闭，调查workflow authority仍需自有Case/Audit/Evidence绑定。

### B. same-Run `WAITING_INPUT` + resume Thread

暂缓到v2。产品语义更漂亮，但需同时修改Run/Turn correlation、App Server thread resume、process lifecycle、poll response、terminal Artifact和crash recovery，切片过大。

### C. 只依赖assistant自然语言询问与下一条用户消息

拒绝。缺少server-issued Confirmation ID、原子decision、Audit、exact replay和cross-Case防护，模型可能把自然语言误读为已批准。

### D. 只用AuditEventRecord代替Confirmation表

拒绝。Confirmation是可变workflow state，Audit是不可变审计记录；把Audit查询当当前状态会弱化模型和并发约束。

## Acceptance

- exact 17-tool wire schema与10-step不变。
- request成功写Confirmation+Audit，Evidence Gate、secret、cross-Case、tamper均fail closed。
- request成功后的下一domain call被session barrier拒绝。
- completed request exact replay不重复row/Audit且再次触发barrier。
- pending resolve、exact resolve replay、conflicting resolve、concurrent approve/reject first-wins。
- row/Audit/source ToolOutcome/Evidence tamper或orphan均不能被status tool采信。
- source authority明确缺失时，status tool可返回bounded `orphaned`诊断，但不得返回operator decision为有效authority；自动cleanup延后。
- API与UI可完成pending→approved/rejected→continuation draft。
- decision不自动执行Command、不自动写Claim/Graph/Task/Evidence、不生成confirmed fact。
- focused/full/UI/build/docs/compile/diff/secret、pinned/live/packaged与embedded portable Gates。

## 暂不做

- same-Run multi-Turn resume或`WAITING_INPUT`正式迁移。
- upstream command/file approval server request。
- 默认高危动作approval policy、RBAC、多人会签、过期、撤回或改判。
- resolve后自动启动Run或自动执行requested action。
- 把operator decision升级为Evidence、Claim或confirmed fact。

## Claude 事后审查与 Codex 裁决

接受：

- 把validation failure明确为schema/correlation pre-call rejection或durable`FAILED`，只有completed request触发barrier。
- 细化resolve DB-commit/mirror-failure后的exact retry与repair语义。
- 增加case-local bounded list API，支持UI刷新后恢复pending confirmation。
- orphan authority提供不携带有效decision的diagnostic；cleanup reconciler延后。
- 实现前必须验证completed replay也执行barrier、`revoke()`幂等、resolve使用`BEGIN IMMEDIATE`。

修正Claude：

- 当前domain没有“ToolCall ERROR”；确定性handler rejection使用`FAILED`，无效schema/correlation在ToolCall创建前被拒绝。
- “validation failure与barrier矛盾”不是已证实代码缺陷，而是spec需要更精确；baseline已明确failure不revoke。
- resolve Audit ID应只绑定Confirmation identity，而不是绑定decision；first-write-wins transaction负责拒绝不同decision，避免为同一Confirmation形成两个合法resolution identity。
- authority tamper不应一律伪装成正常`orphaned`。只有明确缺失可返回diagnostic；conflict/tamper仍fail closed。

暂缓：

- 向`case_status_read`增加pending IDs。UI list API和选中card的固定continuation message已足够；修改成熟read Tool会扩大既有contract。
- continuation Run link、全局router和same-Run continuity。v1展示source Run/ToolCall ID；新Run调用`confirmation_status_read`后已形成可推导durable causal edge。
- expiry、cancel、改判和自动resolve→start Run。v1保持first decision wins与显式“继续调查”。
