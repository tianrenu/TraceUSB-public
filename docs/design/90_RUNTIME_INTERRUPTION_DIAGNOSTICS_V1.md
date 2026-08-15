# 90_RUNTIME_INTERRUPTION_DIAGNOSTICS_V1：Runtime 中断诊断与故障矩阵

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目标与范围

本切片把 `runtime_status=interrupted` 的离线诊断边界固定为可重放的
deterministic fault matrix。它只验证 TraceUSB 自有 Runtime Host、Turn Driver、事件投影、
durable Store 和后台任务在单一故障注入下的安全终态；不调用 MiniMax、不保存 provider 原文，
也不把结果写成 live semantic quality。

生产默认保持 `SerialReadBatchPolicy.REJECT`、generic Gateway `REJECT`、Runtime Registry exact 42，
不新增 Tool 43、retry、fallback、ToolCall 拆分、第二套 authority 或新的审批 Gate。

## 2. Server-owned 诊断契约

### 2.1 允许的 boundary

```text
runtime_turn
runtime_process
event_stream
listener
operator_cancel
durable_store
replay
background_task
```

### 2.2 允许的 phase

```text
turn_event
process_exit
protocol
event_stream
thread_start
turn_start
soft_timeout
hard_timeout
gateway_listener
mcp_listener
cancel_before_bind
cancel_after_bind
lease_recovery
outcome_unknown
completed_prefix
background_failure
background_cancel
```

诊断只能暴露 phase/boundary/错误码、durable 状态、计数和清理布尔值。异常类型、路径、
stderr、stack trace、provider payload、secret 和临时目录不属于诊断字段。

## 3. 故障矩阵

`scripts/probe_runtime_interruption_diagnostics.py` 使用一个 synthetic fixture 逐一注入单个故障，
覆盖：

* Turn interrupted、unexpected ProcessExited、fatal ProtocolError；
* stream EOF without terminal、Thread/Turn startup failure；
* soft timeout、hard ceiling、Gateway/MCP listener failure；
* cancel before/after Thread/Turn binding；
* background task failure/cancel；
* lease expiry、durable `outcome_unknown`、completed prefix exact replay。

每个场景都检查：

1. Run/ToolCall/Step 的 durable 状态只能向安全终态推进；
2. unresolved ToolCall 是 `outcome_unknown`，不得自动 retry/replay；
3. completed prefix 保留且 exact replay 不创建第二次尝试；
4. interrupted/planning-failed 不创建 terminal Artifact/Audit 伪成功；
5. owner、admission、sidecar process、Gateway/MCP listener 和 synthetic Case 清理完成；
6. Registry 仍为 exact 42，production policy 仍为 `REJECT`。

Probe 的 Registry 数量、ordered namespace fingerprint 和 production policy 从 server-owned
Runtime 常量读取；仅当 `is_exact_runtime_registry()`、expected count=42 与
`SerialReadBatchPolicy.REJECT` 同时成立时才允许 artifact 通过。发生 Registry/policy drift
时会 fail closed，而不会因为 probe 内部静态常量同步变化而继续报 pass。

## 4. Turn Driver 中断投影

`CodexRuntimeTurnError` 现在携带 server-owned `code`/`phase`，不携带底层异常文本。
Thread/Turn startup 的底层 `RuntimeProtocolFailure` 只保留 allowlisted code；未知异常映射为
固定的 `runtime_thread_start_failed` 或 `runtime_turn_start_failed`。事件流异常统一映射为
`runtime_event_stream_failed` 并先 durable interrupt，再向调用方抛出 bounded error。

`runtime_request_error` 与 `runtime_request_timeout` 也属于 server-owned allowlist。质量诊断会保留
这两个安全错误码并给出 `runtime_request_failure_before_durable_tool`；由于 request 可能发生在
Thread 或 Turn 控制阶段，phase 保持 `unknown`，不猜测具体边界，也不保存底层异常文本。

`CodexRuntimeTurnTimeout` 默认暴露 `runtime_hard_ceiling_exceeded/hard_timeout`；listener failure
暴露 `runtime_gateway_listener_failed` 或 `runtime_mcp_listener_failed`。所有路径仍由既有
`AgentRuntimeExecution.fail/close` 负责 host、owner、admission 和 MCP cancellation 清理。

## 5. Store 修复

`SQLiteRunStore._mark_unknown()` 在把当前 Step/ToolCall 写为 `outcome_unknown` 时同步写入
Run-level `error_code`。这样 lease/persistence interruption 不会在 owner 清空后退化为只有
通用 `runtime_status_interrupted` 的不可区分状态。该修复不改变重试策略：unknown 仍必须先经过
既有 reconciliation/人工决策，不能自动重试。

## 6. 验证证据

本切片的 deterministic artifact：

```text
build/live-validation/20260810-runtime-interruption-diagnostics-v1/interruption.json
```

artifact 必须标记 `synthetic_input_only=true`、`provider_called=false`、
`raw_provider_content_persisted=false`、`raw_exception_persisted=false`、`secret_scan_passed=true`。
它只支持 local/source deterministic Runtime reliability diagnosis，不代表 live MiniMax、真实客户、
Windows 10 外部主机、真实 SSD/physical cross-host、embedded runtime、code signing、public binary
或 GitHub visibility 完成。

## 7. Targeted remediation 与 packaged evidence（2026-08-10）

同一 Sol 对本切片唯一 P1-1 进行了定向复核。`scripts/probe_live_minimax_agent_quality.py` 保留
`runtime_request_error` / `runtime_request_timeout`，将其映射为
`runtime_request_failure_before_durable_tool`；phase 保持 `unknown`，因为该类 request failure 不能
安全区分 Thread/Turn 控制阶段。raw error detail 不进入 artifact。Registry、exact namespace 与
production policy 从 server-owned posture 读取；`is_exact_runtime_registry()`、count=`42` 与
`SerialReadBatchPolicy.REJECT` 任一不满足时，probe fail closed。

Source 与 packaged matrix artifact 均为 `status=pass`、17/17 场景通过：

```text
build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/interruption.json
build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/packaged-interruption.json
```

两者 SHA256 均为
`B5D73570A24D7C4DCCF72364C26798BCE1DC423CF354398B207C7EDBCC36BD48`，并满足
`provider_called=false`、`raw_exception_persisted=false`、`raw_provider_content_persisted=false`、
`secret_scan_passed=true`。最终 focused regression=`66 passed in 38.75s`；compileall、docs governance
与 `git diff --check` 均通过。Fresh package
`dist/TraceUSB-runtime-interruption-diagnostics-v1-remediation` 的 strict manifest=`462/0/0/0`，
`verify_agent_runtime_component.py --strict-package-scan`=`pass`；pinned sidecar commit 为
`b24aa20107f365a1d0f06de9e0b28df5c516c7dd`，binary SHA256 为
`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。Portable smoke 使用外部
`D:\LeStoreDownload\Python311\python.exe`，结束后 Case 与 `8765/8766` listener 均清理；该包不含
`TraceUSB.exe` 或 embedded Python，不是最终 USB 发布包。

Targeted remediation verdict=`PASS`，无 P0/P1。P2 durable persistence failure 注入、真实
`AgentRunApplicationService` cancel/audit path、TurnStarted 前后 process/stream fault 顺序和更完整
owner/lease/persistence recovery 组合不属于本 v1，留待独立 reliability slice。该 evidence 只支持
local/source/packaged synthetic diagnosis，不代表 live MiniMax semantic quality、provider 根因、真实
客户、Windows 10 外部主机、SSD/physical cross-host、embedded runtime、code signing、public binary
或 GitHub visibility 完成。
