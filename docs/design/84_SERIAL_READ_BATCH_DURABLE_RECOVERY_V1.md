# Serial Read Batch Durable Recovery / Finalization Fault Matrix v1

## 1. 目的与边界

本文档定义 `serial_read_batch_v1` 在进入 compatibility enablement 之前必须具备的
deterministic durable recovery 证据。它不是新的运行时协议，也不启用生产兼容性；生产
`AgentRuntimeComposition` 继续使用 `SerialReadBatchPolicy.REJECT`。

本切片只组合现有 `AgentRuntimeExecution`、`SQLiteRuntimeProjectionStore`、
`RuntimeEventProjector`、MCP bridge 和 pinned Runtime 的已有恢复原语，目标是证明两次
read-only ToolCall 发生持久化、租约或终态收束故障时不会伪造结论、重复执行或丢失已完成前缀。

## 2. 不变量

* Runtime Registry 保持 exact 42；不新增 Tool、DB 表/字段、migration、authority、retry
  或 continuation 语义。
* Fault injection 只能位于 test/probe dependency seam，不能通过生产环境变量、HTTP、UI
  或 release 配置打开。
* 已完成的 ToolCall 是唯一可 replay 的副作用；`outcome_unknown` 永远不自动重试。
* 前序已完成调用不能因后续调用故障回滚；queued 后续调用在 unknown barrier 后不得进入
  listener、handler 或 durable Store。
* 未解决 ToolCall/Step 不得生成 terminal `completed` Artifact；Run 应为
  `interrupted` 或其他保守非完成状态。
* Terminal Artifact、terminal Audit、pending checkpoint 都必须以 current Case 的
  rel-path、bytes、SHA256、ID 做 exact adopt；重复终态事件只能 no-op/replay。
* stale owner 的 generation、completion 和 finalize 均必须被拒绝；接管后 generation
  单调增加，handler 不因接管重复执行。

## 3. Durable cut-points 与 required Oracle

| Cut-point | 注入点 | 必须观察的结果 |
|---|---|---|
| A | Call1 handler 已进入，completion durable write 失败 | Call1=`outcome_unknown`；Call2 listener/handler/Store=0；Run 非 completed；无 terminal Artifact |
| B | Call1 completed，Call2 ensure/settlement 持久化失败 | Call1 completed prefix exact 保留；Call2 unknown；不回滚、不 retry；无 completed Artifact |
| C | lease 到期后 owner takeover | generation 增加；stale owner completion/finalize 拒绝；completed prefix exact replay；handler count 不增 |
| D | narrative checkpoint 后 `finalize_runtime_run` fail-once | restart/adopt 生成相同 Artifact bytes/hash/ID；exact one terminal Audit；owner release；checkpoint 删除 |
| E | DB finalize 成功、Audit mirror fail-once | durable terminal projection 保持；重放只修复 mirror；Artifact/Audit 不重复 |

每个 cut-point 必须分别记录：provider/listener 观察、handler 次数、Step/ToolCall 数量和
状态、owner instance/generation、Run status、Artifact rel-path/hash/bytes、terminal Audit
ID/count、pending checkpoint 是否存在，以及 Case/process/listener cleanup。不能用固定
`sleep` 作为主要成功判据。

## 4. 实现方法

先写 source deterministic fixture，复用已有测试 seam（Store/Projector/bridge monkeypatch、
fake provider、synthetic Case）。只有 fixture 证明 production recovery 原语存在缺陷时，才
做最小实现修复；不得顺手重构恢复系统。

随后在独立 child process 中以相同 required matrix 运行 disposable packaged fixture：当前
backend source、pinned Runtime sidecar、synthetic provider、真实 Store/MCP/Turn Driver。
child 只从 fixture 内的 copied backend/scripts 导入，并以 `python -I -B` 启动；source 与
packaged 共享 scenario 名称和 Oracle 字段，但 evidence 文件独立保存：
`build/agent-runtime/serial-read-batch-durable-recovery-v1.json`。

## 5. Definition of Done

### L0 静态 Gate

`compileall`、`git diff --check`、docs governance 通过；Registry fingerprint exact 42；
默认 constructor/policy 为 `REJECT`；不存在生产 fault hook。

### L1 focused Gate

serial reliability、runtime recovery、Projector、Projection Store、Turn Driver、Composition/
Host、cancellation/settlement focused tests 全部 exit 0；本切片新增 durable recovery focused
`6 passed`。

### L2 source Gate

五个 cut-point 使用实际 Store/MCP/Runtime 组件逐项通过，并证明 handler、durable records、
Artifact/Audit/checkpoint 与 cleanup 的 exact 数量和状态。

### L3 backend Gate

从当前工作树 fresh 执行 `pytest -q backend`，记录实际 exit code、passed/skipped/warning；
不得沿用历史 full count。

### L4 packaged Gate

仅 synthetic input；记录 Runtime commit/hash、copied backend/probe tree provenance 和 package
root；child process 内执行 source 同一五场景与 pinned Runtime unknown barrier；Case、listener、
child process 全部清理；任何 cleanup failure 使 probe exit 1。

## 6. Stop conditions

若发现重复 handler/ToolCall/Step/Artifact/Audit、stale owner 可提交、unknown 生成
completed Artifact、Call2 在 unknown 后执行、prefix 回滚、exact adopt/repair 失败、需要
新增 schema/authority/retry/continuation、source/package Oracle 不一致或无法清理，立即保持
`REJECT` 并记录阻塞。即使本切片全部通过，也只能进入后续真实 process-kill/clean-launcher
Gate 设计，不能直接启用 compatibility。
