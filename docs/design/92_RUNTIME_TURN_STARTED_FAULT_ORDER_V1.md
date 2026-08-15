# 92_RUNTIME_TURN_STARTED_FAULT_ORDER_V1：TurnStarted 前后故障顺序契约

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目标

本切片冻结 Runtime 事件流在 `TurnStarted` durable identity 建立前后发生故障时的
安全投影。它补充 `90_RUNTIME_INTERRUPTION_DIAGNOSTICS_V1` 的故障种类，不重开 live
MiniMax，不启动 pinned Agent Runtime，不执行 Windows 命令。

真实执行链路仍是：

```text
AgentRuntimeExecution
  → AgentRuntimeHost / Loopback listeners
  → CodexRuntimeTurnDriver
  → RuntimeEventProjector
  → SQLiteRuntimeProjectionStore
```

测试 process 只用 barrier 控制事件到达顺序，避免以 `sleep` 推断竞态。

## 2. 顺序矩阵

故障集合：`ProcessExited(unexpected)`、fatal `ProtocolError`、event stream EOF。

每类故障分别在以下边界注入：

* `before_turn_started`：故障已被 projector 消费，但没有 durable `TurnStarted`；Run
  保持 `planning_failed`，`runtime_thread_id` / `runtime_turn_id` 为空。
* `after_turn_started`：`TurnStarted` 已被 projector 消费、Run 已绑定 identity，随后故障；
  Run 收束为 `interrupted`，保留 Thread/Turn identity。此 identity 只表示运行边界已经
  被观察到，不表示主机命令已经停止或结果安全。

故障与公开诊断映射固定为：

| 故障 | `error_code` | `phase`（仅异常对象） |
|---|---|---|
| unexpected process exit | `runtime_process_exited` | 由 durable Run 状态读取 |
| fatal protocol error | `runtime_wire_invalid` | 由 durable Run 状态读取 |
| event stream EOF | `runtime_event_stream_failed` | `event_stream` |

Process/Protocol 事件本身已经投影出 durable Run，因此 Driver 返回 bounded result；EOF
没有 terminal event，Driver 抛出 `CodexRuntimeTurnError(code=runtime_event_stream_failed,
phase=event_stream)`。异常不携带路径、stderr、stack trace、provider 原文或 secret。

## 3. 共同安全不变量

六个场景必须同时满足：

1. 没有 terminal Artifact 或 terminal Audit 伪成功；
2. owner 已清空，admission 可重新 acquire/release；
3. Runtime process、Gateway/MCP listener、后台事件任务和 synthetic Case 均清理；
4. 不生成 ToolCall，不 replay/retry，不把未知副作用写成 `completed` 或 `cancelled`；
5. provider 未调用，raw exception/provider 内容/secret 不进入 probe artifact；
6. Runtime Registry 仍 exact 42，`SerialReadBatchPolicy.REJECT` 保持 server-owned。

`after_turn_started` 的 late `execution.bind_runtime_turn()` 只能保留已存在的内存
identity，不能把已被故障收束且 owner 已释放的 Run 恢复为 `running`。本切片验证现有
composition/Store 行为已经满足该边界，不新增 Store 状态、Tool、DB schema、authority
或审批 Gate。

## 4. 实现与验证入口

* focused test：`backend/tests/test_runtime_turn_started_fault_order.py`
* source probe：`scripts/probe_runtime_turn_started_fault_order.py`
* source artifact：
  `build/live-validation/20260810-runtime-turn-started-fault-order-v1/order.json`

Probe 使用真实 `AgentRuntimeExecution` 与 `CodexRuntimeTurnDriver`，只替换
`process_factory` 为 `BarrierFaultProcess`。每个场景结束后删除 Case 目录，并以 loopback
端口连接失败验证两个 listener 已关闭。每个 scenario 还必须显式投影以下可审计的
负面结果，避免只靠测试内部断言推断：

* `tool_call_count=0`：没有任何 Runtime ToolCall 被 durable 投影；
* `replay_or_retry=false`：没有自动 replay 或 retry attempt；
* `event_pump_settled=true`：Driver 返回前 event-pump 已被 await，未留下活动任务；
* `case_removed=true`：synthetic Case 目录在场景收束后已删除。

Artifact 根级同时汇总 `tool_call_count`、`replay_or_retry`、
`event_pumps_settled` 与 `cases_removed`。Artifact 必须标记：

```text
synthetic_input_only=true
provider_called=false
raw_provider_content_persisted=false
raw_exception_persisted=false
secret_scan_passed=true
registry_exact_42=true
production_policy=REJECT
tool_call_count=0
replay_or_retry=false
event_pumps_settled=true
cases_removed=true
```

## 5. 产品体验影响

Console/poll/history 应继续区分：

* `planning_failed`：Turn 尚未形成可追踪的 durable identity，不能显示“主机已停止”；
* `interrupted`：已观察到 Thread/Turn，但执行边界未知，不能显示“命令完成”或“主机已安全”；
* `runtime_process_exited`、`runtime_wire_invalid`、`runtime_event_stream_failed`：仅是
  bounded 诊断，不是 provider 根因或客户事件结论。

无需新增 UI 页面、确认按钮或自动重试；已有 Evidence/Run/Audit viewer 读取 durable 状态即可。

## 6. 非范围与停止条件

非范围：live MiniMax 语义质量、真实 OS process-kill、durable DB/persistence failure、
owner/lease takeover、真实 Windows 10/11 外部主机、SSD/跨物理机、embedded runtime、签名、
public binary 或 GitHub visibility。

若出现 raw `RunConflict`/路径/secret 泄漏、late bind 将故障 Run 恢复为 `running`、owner/
admission/listener/Case 未清理、terminal Artifact/Audit 伪成功或 unknown side effect 被
写成 `completed/cancelled`，必须停在 P1/P0 修复，不能推进 persistence slice。

## 7. 当前证据

2026-08-10 source probe 覆盖 3 类故障 × 2 个顺序，共 6/6 通过；focused test 为 `6 passed`。
Artifact 已显式记录 0 ToolCall、无 replay/retry、event-pump settled 和 Case 删除，避免把
清理与负面结果隐藏在 probe 实现内部。该证据只支持 local/source deterministic reliability，
不代表 live MiniMax、真实客户或正式生产/商业发布。下一独立 slice 再考虑 durable
persistence fault 与 owner/lease recovery。
