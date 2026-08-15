# TraceUSB Runtime Task Lifecycle Transition v1 设计

## 1. 目标与边界

在现有 `task_create`、`task_block`、`task_resume` 之后新增单一 `task_transition`，补齐 AI 主控的 Task start/conclude 闭环：

* `ready -> in_progress`
* `failed -> in_progress`
* `in_progress -> completed|failed`
* `ready|waiting_customer|waiting_authorization|blocked -> excluded`

本切片不开放任意状态跳转，不改变人工 Task API，不增加新状态，不实现 unexclude，不把 Task workflow state 写成 confirmed fact，也不引入模型可伪造的 confirmation 字段。

## 2. Codex 决策与 Claude 事后审查

Codex 独立推荐一个互补的 `task_transition`，先闭合 Task lifecycle，再做 Graph commit。Claude 事后审查支持单 Tool 方向和该排序。

接受：

* completed 不能强制依赖当前 Run source ToolCall；手工上传和历史 Run Evidence 也是合法 Case Evidence。`evidence_ids` 必须非空并全部通过当前 Case Evidence Gate。
* failed Evidence 表示诊断日志或部分输出，允许为空；提供时必须通过 Evidence Gate。
* `failed -> in_progress` 必须提供非空 reason，Evidence 可选。
* excluded 明确为当前状态机中的不可逆 terminal；只允许排除当前 Run 由 completed `task_create` 创建且 ToolOutcome 精确指向该 Task 的 Runtime Task。
* 并发状态变化返回确定性 `task_already_terminal` 或 `task_status_changed`。
* exact manifest 列出 13 个 Tool；所有 domain read/write/command 仍共享 10-step budget。

拒绝：

* 不把 `source_tool_call_ids` 设计为 optional hint。可省略的 provenance 参数不能构成 authority，且 Task completed 不是 confirmed Claim；本切片直接以 Case Evidence Gate 为权威。
* 不把 excluded“可逆性未定义”视为缺陷。当前 `tasks.py` 已明确 `excluded` 无后继；本切片只补文档和 Runtime scope constraint。
* 不要求 failed 必须有 Evidence。环境/权限/工具缺失可能只有 workflow reason；该 reason 保持 advisory，不升级为事实。
* 不修改既有 `task_create` replay。completed Runtime ToolCall 的 replay 由 durable projector 返回既有 ToolOutcome，不重新调用 handler；在可到达状态中不存在“create 未 settle 却又被后续 Runtime transition”的链。

暂缓：`cancelled` 状态、unexclude、通用 conversational confirmation、Task transition history table 和 Graph commit。

## 3. Tool contract

`task_transition@1.0.0` 输入：

* `task_id`：必填、bounded。
* `to_status`：`in_progress|completed|failed|excluded`。
* `reason`：最多 2000 字符；failed、excluded 以及 `failed -> in_progress` 必填。
* `evidence_ids`：最多 20 个、每项 bounded、不得重复。

规则：

| from | to | reason | Evidence |
|---|---|---|---|
| ready | in_progress | optional | forbidden |
| failed | in_progress | required | optional、Gate |
| in_progress | completed | optional | required、Gate |
| in_progress | failed | required | optional、Gate |
| ready/blocking | excluded | required | forbidden |

excluded 额外要求目标 Task：

1. `source=codex_runtime`；
2. `source_ref` 是当前 Run prior completed `task_create` ToolCall；
3. durable ToolOutcome `details.task.task_id`、Case 和 status 与目标 Task authority chain 一致。

模型不能提供 Case、Run、source/source_ref、path、Audit identity、confirmation token 或 expected current status。

## 4. Durable mutation

`RuntimeTaskService.transition_lifecycle()` 先验证 running durable ToolCall、canonical input 和 shared `TRACEUSB_HOME`，再验证所有 Evidence。进入 `BEGIN IMMEDIATE` 后重新读取 Task：

* 已为 `completed|excluded` 时返回 `task_already_terminal`；
* 当前状态不满足 exact edge 时返回 `task_status_changed`；
* 成功时更新 status、清理 blocker reason（离开 blocking 时）、保留 related Evidence 历史，并在空时关联首个 Evidence；
* 同事务写 deterministic `agent.task.transitioned` Audit，details 保留 exact from/to/reason/Evidence。

Audit DB commit 后 mirror 失败抛出，由 Runtime settlement 进入 `outcome_unknown` 并 revoke session。completed replay 不重新执行 handler；write_case unknown outcome 不自动 retry。

## 5. Model-visible semantics

ToolOutcome 返回 Task、from/to status、reason、source ToolCall ID、Evidence/Audit refs，并固定：

* `content_type=workflow_task_mutation`
* `advisory_only=true`
* `confirmed_fact=false`
* `workflow_state_not_confirmed_fact=true`

Task completed 只表示调查工作流节点完成。任何 confirmed investigation conclusion 仍必须使用 `claim_propose` 与 Evidence Gate。

## 6. 验收

* exact 13-tool manifest；近似名 fail closed；第 11 个 domain reservation 仍在 handler 前拒绝。
* 所有允许/拒绝边、reason/evidence matrix、duplicate/cross-Case/tampered/orphan Command Evidence。
* excluded current-Run authority、manual/other-Run/non-completed/mismatched ToolOutcome rejection。
* stale/concurrent transition、deterministic Audit、completed replay、mirror/completion failure、`outcome_unknown` 不重复 mutation。
* pinned deterministic、live MiniMax、focused/full/frontend/docs/static/secret、portable rebuild/probe/smoke。
