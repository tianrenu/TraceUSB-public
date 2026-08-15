# 91_RUNTIME_CANCEL_APPLICATION_INTEGRATION_V1：ApplicationService 取消与审计闭环

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目标

本切片把 AI Investigation Console 暴露的 Runtime 取消动作，从 Store/Runtime 局部测试
提升为一条可重放的应用服务证据链：

```text
start_run
  → AgentRunTaskRegistry
  → cooperative cancel_for_operator
  → AgentRunApplicationService.cancel_run
  → request/disposition Audit + durable Store
  → poll/history
  → Runtime process/listener/owner/admission cleanup
```

它只验证 TraceUSB 自有应用服务和 Runtime composition 的 deterministic synthetic seam，
不启动 pinned Agent Runtime、不调用 MiniMax、不执行真实 Windows 命令、不改变生产策略。

## 2. 取消状态契约

### 2.1 post-bind、无活动子操作

运行已绑定 Thread/Turn，但没有未决 ToolCall。取消请求仍先发送 cooperative
`cancel_turn(thread_id, turn_id)`，随后 Store 在同一锁事务中生成 `cancelled` disposition、
terminal Artifact 和 terminal Audit。HTTP 首次响应可以是 `202`，因为后台 Task 尚未退出；
随后 poll/history 必须看到 terminal `available` 结果。取消结果仍是 advisory，
`confirmed_fact=false`、`retry_allowed=false`、`automatic_replay=false`。

### 2.2 活动 side-effecting child

活动的 `windows_command_execute` ToolCall 不能被解释为安全取消。Store 必须把 Run 收束为
`interrupted`，未决 ToolCall/Step 收束为 `outcome_unknown`，不生成 terminal Artifact 或
terminal Audit；poll 必须返回 `result_status=outcome_unknown`，不得自动 replay/retry。

### 2.3 completed race 与重复请求

当 Runtime 已经完成并有 terminal Artifact 后到达取消请求，Store 返回
`completed_race`，保留原 Artifact、hash、terminal Audit 和 `completed` Run 状态。重复 POST
采用 deterministic request/disposition Audit identity exact-adopt，不新增第二份 Audit，不重复
调用 process `cancel_turn`，也不修改原 Artifact。

### 2.4 pre-bind callback 不可用

Thread/Turn 尚未绑定时，`AgentRuntimeExecution.cancel_for_operator()` 返回 `False`；应用服务
返回 `unavailable`，不得 PID kill、不得伪造取消成功、不得直接写 `cancelled`。之后由正常
Runtime cleanup 收束 reservation；该负向路径只证明没有错误的强杀或 authority 越权。

## 3. 安全与边界

* cooperative `cancel_turn` 是唯一进程控制动作；本切片不允许 PID kill。
* 取消请求和 disposition Audit 使用现有 deterministic ID；重复调用只能 exact-adopt。
* 未知副作用不得写成 `cancelled` 或 `completed`。
* 取消结果不创建 confirmed fact，不新增 Evidence、Claim、Tool、DB schema 或审批 Gate。
* Runtime Registry 必须保持 exact 42；`SerialReadBatchPolicy` 与 generic Gateway 继续
  `REJECT`，`serial_read_batch_v1` 继续 disabled。
* 本切片非范围：durable persistence fault 注入、TurnStarted 前后 fault order、owner/lease
  recovery 组合、live MiniMax、真实客户、Windows 10 外部主机、SSD/跨物理机、embedded runtime、
  code signing、public binary 或 GitHub visibility。

## 4. 实现与验证入口

* focused integration：`backend/tests/test_runtime_cancel_application_integration.py`
* deterministic probe：`scripts/probe_runtime_cancel_application.py`
* source artifact：
  `build/live-validation/20260810-runtime-cancel-application-v1/cancel.json`

Probe 复用真实 `AgentRunApplicationService`、`AgentRunTaskRegistry`、
`AgentRuntimeExecution`、`SQLiteRuntimeProjectionStore` 和 Loopback Gateway/MCP listener，
仅将 process/provider 替换为受控 synthetic seam。Artifact 必须满足：

```text
synthetic_input_only=true
provider_called=false
raw_provider_content_persisted=false
raw_exception_persisted=false
secret_scan_passed=true
production_policy=reject
runtime_registry_tool_count=42
```

每个场景还必须证明：

* request/disposition Audit 数量与 deterministic identity 正确；
* process、listener、background Task、owner 和 admission 均清理；
* cancel callback 调用次数与绑定状态匹配；
* terminal Artifact 若存在则 hash 可复核；
* Case 临时目录清理，不泄漏临时路径或 provider 内容。

## 5. 产品体验影响

UI 不需要新增页面或按钮。本契约使已有 Console 取消状态可信：操作员看到的
`requested/cancelling` 不会被误读成主机已停止；活动命令会明确显示
`interrupted / outcome_unknown`，已完成竞态保留原结果；`unavailable` 表示取消尚未拥有
可安全绑定的 Thread/Turn，而不是成功或失败的主机处置结论。

## 6. 当前证据与后续顺序

2026-08-10 source deterministic probe 已覆盖 post-bind、active child、completed race/duplicate
和 pre-bind 四个场景并通过；该证据只支持本机 synthetic 应用服务闭环。下一独立切片再考虑
TurnStarted 前后 process/stream fault order，随后才是 durable persistence fault 与 owner/lease
recovery 组合。live MiniMax 当前仍不重开，必须重新满足 fresh packaged preflight 并由独立策略周期
决定是否只执行一次 synthetic-only candidate。
