# Runtime Operator Cancel & Recovery v1

状态：`done local/source/packaged synthetic`
更新时间：2026-08-03

## 1. 目的

为现场操作员提供一个可审计的“取消当前 Runtime Run”控制。取消不是
`kill PID`，也不是确认主机已经安全；它先写入确定性的 operator intent，再通过
当前 Run 的本地 Runtime process 协作取消 Turn。任何无法证明副作用已经停止的情况都
必须保持 `interrupted` / `outcome_unknown`，不自动重放。

本切片不新增 Runtime Tool、不新增 Agent Loop、不新增 Mission/DB 表或字段，保持
exact 42-tool Registry、TraceUSB Store single-writer、Evidence Gate 和 Initial
Full-Access Prototype 边界。

当前实现已覆盖 bounded Backend/API/Console contract：cooperative callback fail-closed、
deterministic request/disposition Audit、Run/Step/ToolCall authority 复核、safe
cancel terminal Artifact、interrupted/outcome_unknown read projection 与双语
Confirm Cancel UX。取消重复请求在 `BEGIN IMMEDIATE` 锁内 exact-adopt；异常/未知
authority（含 malformed 或 wrong-type JSON）统一 durable 为 `OUTCOME_UNKNOWN`，不会
伪造安全取消或抛出不可读的重建异常。正式 focused、邻接回归、portable/release-hardening
与同一 Sol 子代理最终只读验收均已通过。

## 2. 状态语义

取消请求本身通过 `agent.runtime.cancel.requested` Audit 表示；请求后的
`cancelling` 是 GET/list 的只读派生状态，不写第二套状态机。最终状态只有：

| 条件 | Run 状态 | 处理 |
| --- | --- | --- |
| 所有 child 尚未越过执行边界，且没有未知结果 | `cancelled` | PLANNED/VALIDATED/READY/BLOCKED child 标记 cancelled；生成确定性的 synthetic terminal artifact 与既有 terminal Audit |
| 任意 active side-effecting child、active READ 也无法证明未完成、缺少/非法 child authority、控制/lease 不确定 | `interrupted` | RUNNING child → `outcome_unknown`，可能副作用保守记录；无 terminal artifact，不自动重试 |
| 取消请求到达已完成/失败 Run 之后 | 保留原终态 | 只返回 `completed_race`，不覆盖原结果 |
| 本进程没有 task 且 lease 尚未过期 | 不强杀 | 只读返回 `unavailable`，等待既有 lease recovery |

`cancelled` 不表示主机状态已停止，不表示感染、归因或安全结论。`outcome_unknown`
和取消 Audit 永远不进入 confirmed Claim/Report authority。

## 3. API 契约

```http
POST /api/agent/runs/{run_id}/cancel
Content-Type: application/json

{"case_id":"CASE-..."}
```

请求 `extra=forbid`，不从客户端接受 operator label、PID、命令、任意 note 或
幂等键。Backend 按 `case_id + run_id` 生成确定的 request Audit ID：
`AUD-AGCANCEL-<sha256(case_id|run_id)[:24]>`。跨 Case、unknown Run、路径不安全和
stale owner 均 fail closed。

响应 schema 为 `traceusb.agent_run_cancel.v1`，包含 `case_id`、`run_id`、`status`、
`terminal`、可选 `poll_url/retry_after_ms` 和：

```json
{
  "cancellation": {
    "schema_version": "traceusb.runtime_cancellation.v1",
    "phase": "requested|cancelling|cancelled|interrupted|completed_race|unavailable",
    "source": "operator",
    "request_audit_id": "AUD-AGCANCEL-...",
    "disposition_audit_id": "AUD-AGCANCEL-DISP-...",
    "active_side_effecting_child": false,
    "retry_allowed": false,
    "automatic_replay": false
  }
}
```

active local task 返回 HTTP 202；已经落盘的终态或幂等重复请求返回 HTTP 200。取消
请求 Audit 与 disposition Audit 必须 exact-idempotent；mirror 冲突不能重执行或创建
第二条 Audit。

## 4. 执行与恢复边界

`AgentRunTaskRegistry` 保存 task 与 execution cancel callback。HTTP 层只能调用
callback：callback 向当前 Runtime process 发送 `cancel_turn(thread_id, turn_id)`，
随后 task 允许退出；HTTP 不直接终止任意 PID。shutdown cancellation 使用不同的
`runtime_background_task_cancelled` 来源，不得伪装为 operator cancel。

Store 在 `BEGIN IMMEDIATE` 中重新读取 current Case 的 latest ToolCall attempt、Step、
Run owner/lease，决定 `cancelled` 或 `interrupted`。completion 与 cancel race 以先
成功 durable commit 者为准；迟到的 TurnCompleted/terminal artifact 不能覆盖已定案结果。
lease 过期继续复用既有 `recover_expired_runtime_owners()`，不 replay Command；lease
未过期且没有本进程 task 时只报告 `unavailable`。

## 5. Synthetic cancel artifact

安全 `cancelled` 必须复用现有 terminal artifact contract：路径仍为
`cases/<case>/ai/agent/AGTURN-<run_id>.json`，内容包含 durable plan/tool-call 状态、
固定的取消说明、`advisory=true`、`confirmed_fact=false`，不保存 partial narrative、
PID 或 secret。之后复用 `finalize_runtime_run()` 写入既有
`agent.runtime.turn.finalized` Audit，并 mirror 到 `audit.log`。

## 6. UI

`RuntimeRunPanel` 在 `created/planning/running/waiting_input` 且非 terminal 时显示
Confirm Cancel。点击后按钮 disabled，显示橙色 `cancelling` 状态；不自动 Continue、
不自动 retry、不调用 LLM。`cancelled`、`interrupted/outcome_unknown`、
`completed_race`、`unavailable` 均有中文默认和完整英文说明，保留 Case generation guard、
localStorage active Run recovery、键盘操作和 390×844 无横向溢出。

## 7. 验收矩阵

必须通过：request/disposition Audit exact idempotency 与 mirror conflict、跨 Case、
terminal race、planning/no child、running READ、running WRITE_ARTIFACT/WRITE_CASE/
COMMAND、unknown category、missing latest child、stale owner、registry duplicate signal、
shutdown/operator separation、lease recovery、no replay、secret/path/raw command hygiene；
backend full、frontend UI-state/build、portable fake cancel/race/restart smoke、strict
manifest、compileall、docs governance、diff/secret Gate。真实 MiniMax、真实 SSD/cross-host、
Windows 10 和 code signing 不属于本切片证据。

## 8. 本地验收记录（2026-08-03）

* cancellation focused regression：`26 passed / 1 warning`，覆盖并发 duplicate 的锁内
  exact adoption、completed/failed authority tamper、missing latest child、malformed /
  wrong-type JSON、Audit refs 优先级、pre-existing `INTERRUPTED`、callback、stale owner、
  mirror、API status 与 no replay。
* 受影响邻接回归：`180 passed / 1 warning`；packaging / launcher / toolpack 串行回归：
  `94 passed`；`compileall`、`git diff --check` 与 docs governance 通过。
* clean embedded portable build、portable full smoke、真实 cancellation probe、strict
  manifest 与 relocation smoke 均通过；probe 观察到取消期间无 replay/command execution，
  Registry 仍为 exact `42`。
* frontend UI-state=`146 passed`、TypeScript/Vite build 通过；双语终态说明及
  `390×844` 无横向溢出证据沿用本切片前已通过的 Browser QA。
* 同一 Sol 子代理最终只读验收：`PASS`。上述证据只支持本机/packaged synthetic；不扩大
  为 live MiniMax、真实客户主机、真实 SSD / physical cross-host、Windows 10 外部主机、
  authenticated operator/RBAC、code signing 或 public binary 通过。
