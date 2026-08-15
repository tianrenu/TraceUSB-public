# Runtime Owner / Lease / Persistence Recovery v1

## 1. 目标与边界

本切片验证 Runtime 在“内存资源已经清理，但 durable owner 写入尚未提交”之后，
经过 lease expiry、startup recovery 和新 owner takeover 的组合行为。它只复用现有
`SQLiteRuntimeProjectionStore`、`AgentRuntimeExecution`、owner generation、lease 和
`outcome_unknown` 状态，不新增 Tool、DB schema、RunStatus、authority、retry/fallback
或审批 Gate。

证据级别为 local/source/packaged synthetic。它不能证明真实 MiniMax、真实客户、Windows
10 外部主机、SSD/physical cross-host、真实磁盘损坏或 OS process-kill 已通过。

## 2. 不变量

1. **内存清理与 durable owner 释放是两个事实。** process、listener、event task、
   admission 清理成功，不能推导数据库 owner 已释放；只有成功 Store transaction 或
   lease-expiry recovery 才能证明 `owner_instance_id` 已清空。
2. **接管必须原子递增 generation。** expired owner 在同一 transaction 中被收束，
   新 owner 获得更高 `owner_generation`；旧 owner 的 renew、complete、interrupt、
   finalize 全部由 identity/generation fence 拒绝。
3. **副作用边界未知不可重放。** takeover/recovery 将仍为 `RUNNING` 的 ToolCall 和
   Step 收束为 `outcome_unknown`，Run 为 `interrupted`（新 owner 可显式 reconciliation，
   不由恢复流程自动重试）。不得创建 terminal Artifact/Audit 或写成 completed/cancelled。
4. **恢复写失败必须 fail closed。** startup recovery 的单次 Store failure 不得清空 owner、
   改变 Run/ToolCall 状态或泄漏 raw SQLite/path/secret；后续重试成功后只发生一次原子收束，
   再次 recovery 是 exact no-op。应用层应继续启动并保留 expired owner，便于下一次恢复。
5. **观察只返回 bounded 状态。** probe 与 API 只输出布尔值、计数和 allowlisted code；
   不输出 owner UUID、绝对路径、时间戳原文、异常文本或 provider 内容。

## 3. 场景矩阵

| 场景 | 注入点 | 必须证明 |
|---|---|---|
| A | interrupt 持续失败 → expiry → fresh takeover | 内存 cleanup 已完成但 owner 仍在；接管原子收束 unknown/interrupted，generation 单调，旧 owner 全部被拒绝 |
| B | takeover 后 stale renew/complete/interrupt/finalize | 旧 owner 不改变 Run、ToolCall、attempt、Artifact 或 Audit；无 replay/retry |
| C | startup recovery fail-once → retry → no-op | 第一次失败保持 durable 快照不变；第二次成功只收束一次；第三次不再修改 |

## 4. 允许的结果与停止条件

允许 `recovery_required` 作为由 durable owner/lease 快照推导的提示，不新增持久化字段。
UI/History 只能显示“恢复待处理 / 执行边界未知”，不能显示“主机已安全停止”。

若出现 raw `RunStoreError`、owner 在失败 transaction 中被清空、旧 owner 改变新 owner
快照、generation 不递增、unknown 被自动完成/取消/重试、重复 recovery 改变状态或任何
process/listener/admission/Case 泄漏，应停止在 P1/P0 修复，不能推进后续 live Gate。

## 5. 验证要求

* `backend/tests/test_runtime_owner_lease_persistence_recovery.py`：固定时钟、fresh Store/
  service、barrier synthetic process，覆盖 A/B/C 与 cleanup、snapshot parity、secret boundary。
* `scripts/probe_runtime_owner_lease_persistence_recovery.py`：场景 A 通过真实
  `AgentRuntimeExecution` + `CodexRuntimeTurnDriver` + `AgentRuntimeHost`，注入 synthetic
  Runtime process、loopback Gateway/MCP listeners、event pump、admission 和 Store failure；
  source 与 packaged 使用同一 normalized payload，记录 owner generation、recovery attempts、
  stale rejection count、每类内存 cleanup 与 durable owner cleanup 分离、Run/ToolCall 状态、
  Artifact/Audit、replay/retry 和 Case cleanup。
* 必须通过 focused/affected regression、compileall、docs governance、`git diff --check`、
  fresh package strict manifest、component verifier、packaged probe 与 portable smoke。
