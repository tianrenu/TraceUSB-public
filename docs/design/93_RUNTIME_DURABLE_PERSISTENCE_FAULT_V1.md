# 93_RUNTIME_DURABLE_PERSISTENCE_FAULT_V1：持久化故障与恢复边界

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目标与范围

本切片冻结 Runtime 在关键 SQLite durable write 失败时的安全边界。它使用真实
`AgentRuntimeExecution`、`CodexRuntimeTurnDriver`、`RuntimeEventProjector` 和 loopback
Host，只把 `store_factory` 替换为一次性或持续失败的 synthetic Store seam；不启动 pinned
Agent Runtime、不调用 MiniMax、不执行 Windows 命令。

目标不是把数据库故障伪装成普通 Runtime 中断，而是明确区分：

* durable write 已成功：可以读取已提交的安全状态；
* durable write 失败：不能创建 completed/cancelled、terminal Artifact/Audit 或 ToolCall
  authority；
* owner 清理也无法 durable 提交：内存 process/listener/admission 仍必须清理，但 Run
  必须标记为 `recovery_required`，等待 lease expiry/startup recovery，不能宣称 durable
  owner 已释放。

## 2. 故障矩阵

| 故障边界 | 注入时机 | 预期 durable 结果 | recovery |
|---|---|---|---|
| `reserve_runtime_run` | Run 建立前 | 无 Run authority；不创建 process/listener | admission 可重新 acquire |
| `acquire_runtime_owner` | Host/listener/process 初始化后 | reservation 只能收束为 `planning_failed`；owner 为空 | 无需 lease takeover |
| `bind_runtime_turn` | Thread/Turn event 被观察时 | interrupt 成功时为 `planning_failed`，无 Thread/Turn identity | 不得 late-bind 为 running |
| `interrupt_runtime_run` | 故障收束时持续失败 | 不能伪造 `interrupted`；owner 仍保留且显式等待恢复 | lease expiry 后 startup recovery |
| `finalize_runtime_run` | TurnCompleted 写 terminal projection 时一次失败 | 不得伪造 terminal Artifact/Audit；interrupt 成功则为 `interrupted` | 不得 replay/retry 当前未知副作用 |

`interrupt_runtime_run` 持续失败是唯一允许暂时保留 durable owner 的场景。它表示数据库
写入边界未知，不表示 process 仍在运行；内存 cleanup 与 durable owner recovery 是两个
独立事实，UI/History 只能显示 `recovery_required` 提示，不能显示“主机已安全停止”。

## 3. 共同安全不变量

每个 scenario 必须验证：

1. provider 未调用；raw exception、路径、stderr、provider payload 和 secret 不进入
   artifact；
2. store fault 不创建伪 terminal Artifact/Audit、confirmed fact 或第二次 ToolCall attempt；
3. process、Gateway/MCP listener、后台 event pump 和 admission 在内存层清理；
4. durable owner 清空只能由成功的 Store transaction 或 expiry/startup recovery 证明；
5. 持久化失败后不自动 replay/retry，`outcome_unknown` 不被改写成 `completed` 或
   `cancelled`；
6. Runtime Registry exact 42，`SerialReadBatchPolicy.REJECT` 保持 server-owned。

## 4. Artifact 契约

source/package probe 的每个 scenario 显式投影：

```text
status=pass
fault_boundary=<allowlisted>
durable_write_failed=<bool>
recovery_required=<bool>
run_status=<bounded RunStatus>
owner_released=<bool>
recovered_after_lease=<bool>
terminal_artifact=false
terminal_audit=false
tool_call_count=0
replay_or_retry=false
event_pump_settled=true
case_removed=true
```

根级 artifact 汇总 `provider_called=false`、`raw_provider_content_persisted=false`、
`raw_exception_persisted=false`、`secret_scan_passed=true`、Registry exact 42 与生产
`REJECT`。`recovery_required=true` 只表示需要后续 durable recovery，不是成功或失败的
客户事件结论。

## 5. 产品体验影响

Console/History 应区分：

* `planning_failed`：持久化失败发生在可追踪 Thread/Turn identity 之前；
* `interrupted`：持久化 interrupt 成功，但副作用边界仍未知；
* `recovery_required`：内存资源已清理而 durable owner 尚未提交释放，需等待启动恢复；
* `completed`：只有 terminal Artifact、terminal Audit 和 Run 状态在同一 durable transaction
  中成功提交时才能展示。

本切片不新增 UI 页面、Tool、DB schema、authority 或审批 Gate；现有 Dossier/Run History
读取 durable 状态即可。

## 6. 非范围与停止条件

非范围：live MiniMax 语义质量、真实 SQLite 磁盘损坏、OS process-kill、真实 Windows
10/11 外部主机、SSD/跨物理机、embedded runtime、签名、public binary、GitHub visibility
以及多故障并发组合。

若 store fault 导致 raw `RunConflict`/路径/secret 泄漏、Run 伪造 completed/cancelled、
owner 永久无法由 lease recovery 收束、process/listener/admission 泄漏或自动 replay/retry，
必须停在 P1/P0 修复，不能推进 owner/lease/persistence 组合。

## 7. 实现入口

* focused test：`backend/tests/test_runtime_durable_persistence_fault.py`
* source probe：`scripts/probe_runtime_durable_persistence_fault.py`
* source artifact：
  `build/live-validation/20260810-runtime-durable-persistence-fault-v1/persistence.json`
