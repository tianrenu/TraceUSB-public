# TraceUSB Runtime write_case Tools v1 设计

## 1. 目标与边界

正式 Codex CLI-derived Runtime 新增 `task_create`、`task_block`、`task_resume`，形成“识别调查缺口 → 建立 blocker → 新 Evidence 到达 → 恢复调查”的 conversational write_case 闭环。

本切片不开放通用 terminal transition，不把模型 narrative 导入为 Evidence，不接受任意 host path，不实现两阶段 confirmation。Import 等待 server-issued staged attachment handle；用户资料继续由 Upload/Paste 先形成 Evidence。

## 2. Codex 决策与 Claude 事后审查

Codex 独立推荐受限三工具。Claude 事后审查支持该方向。

接受：Audit DB commit 后 mirror 失败必须 fail-fast 并落为 `outcome_unknown`；补并发 transition、missing/tampered/cross-case/Command Evidence、initial blocking 与 exact domain manifest Gates。

拒绝：Task ID 不额外混入 input hash。每次 Runtime call 已有唯一 durable ToolCall ID，且 ToolCall input 被 canonical correlation 绑定；Case/Run/ToolCall ID 已是充分 identity。拒绝“现有 Evidence Gate 只查 DB”的判断：源码已验证 managed file、size、SHA256 及 Command/Evidence composite lineage，本切片直接复用并补 Task resume 回归。

暂缓：audit reconciliation endpoint、SideEffects 字段拆分、递归 Command parent validation。现有 Case Audit UI 从 DB 读取 deterministic Audit，`audit.log` mirror failure 仍通过 `outcome_unknown` 显式暴露。

## 3. Tool contract

### `task_create`

输入：title、priority、`initial_status=ready|blocked|waiting_customer|waiting_authorization`、blocker_reason、可选 related_evidence_id。blocking status 必须有 reason；非 blocking 不保留 reason。server 固定 `source=codex_runtime` 与 durable ToolCall source_ref。

### `task_block`

输入：task_id、`to_status=blocked|waiting_customer|waiting_authorization`、blocker_reason、可选 note。仅允许 `ready|in_progress` 转 blocking。

### `task_resume`

输入：task_id、`to_status=ready|in_progress`、必填 new_evidence_id、可选 note。仅允许 blocking Task 恢复；Evidence Gate 必须返回该 Evidence 为完整有效 ref。

所有 schema strict/bounded；模型不能提供 Case/Run/source/source_ref/path/capability/Task/Audit identity。Task/blocker text 是 workflow state，不是 confirmed fact。

## 4. Durable mutation

新增 Runtime Task service：先验证当前 running durable ToolCall 的 Case/Run/tool/input，再以 `BEGIN IMMEDIATE` 串行化 Task mutation。`task_create` 的 Task ID、三工具的 Audit ID由 canonical Case/Run/durable ToolCall/action 派生。

Task 与 `AuditEventRecord` 同一 SQLite transaction。deterministic identity 已存在时只允许 canonical payload 完全一致的重建；任何 identity/payload/state 冲突 fail closed。DB commit 后以 durable Audit mirror helper 写 `audit.log`；失败抛出异常，由 Runtime settlement 标为 `outcome_unknown` 并 revoke session。completed replay 不执行 handler，write_case 不自动 retry。

## 5. Runtime 与 confirmation

三个工具加入 wire identity、MCP allowlist、composition/config/probe exact boundary。最终是 10 个 domain tools；MCP bookkeeping methods 不属于 domain manifest/10-step budget。

Initial Full-Access Prototype 不为 additive create、block、Evidence-gated resume 增加复杂 confirmation。generic Tool card 继续透明展示 write action。terminal close/exclude/fail 与 Graph commit 后续另行设计 confirmation。

## 6. 验收

- exact 10 domain tools，近似名/未知名 fail closed，第 11 个 domain call 在 handler 前拒绝。
- source/identity/case/run/path forgery 不可进入 schema 或 service。
- create/block/resume happy path、initial blocker、状态机、同 Task 并发写冲突通过。
- missing/cross-case/tampered/orphan Command Evidence resume fail closed。
- deterministic Task/Audit、completed replay、DB commit 后 mirror failure、completion failure通过；未知结果不重复 mutation。
- deterministic pinned Runtime、受控 live MiniMax、focused/full、frontend、docs/static/secret、portable rebuild/smoke 通过。
