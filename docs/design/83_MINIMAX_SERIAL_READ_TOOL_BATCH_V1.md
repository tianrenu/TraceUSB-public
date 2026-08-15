# MiniMax Serial Read-Tool Batch Compatibility v1

状态：`strategy-approved / dispatcher-patched / reliability-candidate-verified / remediation-accepted / production-dormant-boundary / compatibility-disabled`（2026-08-08）

## 1. 背景与范围

2026-08-08 的 synthetic MiniMax-M3 Findings-first Gate 观察到：请求明确为
`parallel_tool_calls=false`，provider 仍在同一个 Anthropic `message` 中返回两个
`tool_use` block。当前 Gateway 在第一个 block 已向下游发出后才发现第二个 block，随后
fail-closed；这会留下已完成的 durable read ToolCall，但没有形成完整调查结论。

本设计只处理 provider 兼容性，不改变 Case、Run、ToolCall、Evidence、Claim、Graph、
Report、Audit 的 authority。v1 候选能力是**同一 Response/Turn 内最多两个、均为 read-only
且无领域副作用的 ToolCall，按 provider block index 串行执行**。

默认仍为 `reject`。只有 deterministic Runtime preflight、Gateway buffer、故障矩阵和
packaged synthetic Gate 全部通过后，才允许把 server-owned 策略切换为
`serial_read_batch_v1`。

## 2. 明确不做的事情

* 不把 `parallel_tool_calls=true` 发送给或传给 pinned Runtime；
* 不丢弃、改写、重排或拆分 provider 的 ToolCall；
* 不把一个 provider message 伪造成多个 Response/Turn；
* 不自动重问模型、retry、切 provider 或引入隐式跨请求 deferred state；
* 不接受 write/barrier/Command/Claim/Review/Report/Confirmation batch；
* 不增加 Runtime Tool、DB 表、authority、schema 或 LLM-as-judge；
* 不把 batch 当事务；前缀成功保留，后续失败/取消/unknown 不回滚前缀。

## 3. 协议契约

### 3.1 Provider → Responses 映射

完整 provider `message` 通过验证后只产生一个 `response.created`、按 block index
顺序产生 `function_call` output items，以及一个 `response.completed`（`end_turn=false`）。
每个 call 保留原始 provider call ID、tool alias、参数和 block index 对应顺序；不在首个
下游 ToolCall 前发出任何 output item。

### 3.2 Batch 校验

`serial_read_batch_v1` 仅接受：

1. `stop_reason=tool_use` 且 stream 生命周期完整；
2. ToolCall 数量为 1 或 2；
3. block index、provider call ID 唯一且顺序稳定；
4. 每个参数是完整 JSON object，tool name 属于本次 server-owned alias map；
5. 所有 Tool 均由服务端 manifest 判定为 `ToolCategory.READ` 且 side effects 为空；
6. secret、path、schema、stream 和响应 ID 检查均通过。

任何失败必须在第一个下游 ToolCall 之前返回 `invalid_provider_stream`。默认
`reject` 对任意第二个 block 维持现有行为。

### 3.3 Runtime 继续执行

Pinned Runtime 收到同一 Responses message 的两个 function call 后，必须按 provider index
串行调用 MCP；两个结果都完成后才发送一次 continuation。TraceUSB MCP 当前仍保持
`supports_parallel_tool_calls=false` 和每 Case 一个 in-flight domain Tool；不通过 MCP
到达顺序 mutex 模拟 provider 顺序。

## 4. Durable 状态与安全不变量

* **Single writer**：只有现有 `RuntimeEventProjector + SQLiteRuntimeProjectionStore`
  写 durable state。
* **Exactly once**：provider/runtime/canonical call ID 一一对应；相同 ID/输入的 completed
  replay 返回原 ToolOutcome；相同 ID/不同输入 fail-closed。
* **Stable order**：执行顺序等于 provider content block index。
* **No early emission**：完整 message 验证前零 MCP side effect。
* **Unknown barrier**：副作用、完成持久化、owner lease 或 Audit mirror 无法证明时进入
  `outcome_unknown`，revoke session，后续 queued call 不执行，Run 不得伪装 completed。
* **Prefix semantics**：Call 1 completed、Call 2 failed/cancelled/unknown 时保留 Call 1，
  不回滚、不自动继续原 batch。
* **Cancellation/timeout**：发出前零 durable ToolCall；执行中按既有 side-effect
  recovery 语义落状态；queued call 只能是 not-started，不得渲染 completed。
* **Recovery**：completed call exact replay；running call 按既有 recovery 进入 unknown；
  不自动恢复 batch，必须新 Run/显式 reconciliation。
* Runtime Registry 继续为 exact ordered 42。

## 5. 实施顺序与 DoD

1. **Deterministic Runtime preflight**：fake Responses server 返回两个 read ToolCall，
   证明 MCP 调用顺序、`max_in_flight=1`、每 call exactly once、一次 continuation、历史
   call/result 完整匹配、domain steps +2 且没有 `session_busy`。失败则保留默认 reject。
2. **Gateway buffer**：增加显式 server-owned 策略；完整缓冲/验证后才发 output item；
   单 Tool golden 与当前 reject 行为保持不变。
3. **Fault/replay matrix**：覆盖 malformed/duplicate/unknown/mixed-write/count>2、
   prefix failure、cancel/timeout、persistence/lease loss、crash、unknown barrier 和
   completed replay。
4. **Packaged synthetic Gate**：仅 synthetic fake provider，不调用 live MiniMax；通过后
   才能启用 `serial_read_batch_v1`，再单独发起一次 live synthetic 观察。

### 5.1 当前 preflight 结果

已用现有 pinned Runtime binary 与真实 loopback MCP/durable Store 执行 5 个独立 synthetic trial：
`scripts/probe_runtime_serial_read_batch.py`。fake Responses server 返回同一响应的两个
`case_status_read`，每个 trial 都只发起一次 continuation、两个 MCP 调用均完成、
`max_in_flight=1`、两个 durable ToolCall 均 `completed`；但 5/5 trial 的 MCP 到达顺序均为
`serial-read-call-2 → serial-read-call-1`，不是 provider block index 的
`serial-read-call-1 → serial-read-call-2`。

因此本候选在没有新的 pinned Runtime dispatcher 变更前**不可启用**：Gateway 保持默认
`reject`，不修改生产 Gateway，不增加 retry 或隐藏重排状态。脱敏 synthetic 结果保留在
ignored `build/agent-runtime/serial-read-batch-preflight.json`；该 schema v2 文件的
`iteration_count=5`、aggregate `status=fail`
是兼容性 preflight 失败，不是 Evidence/Claim 语义质量判定。

本次重跑还观察到 `turn_completed=true` 但 sidecar teardown 前 durable Run 的快照仍为
`runtime_status=running`。该字段不被纳入兼容性 `status` 判定，也不能被解释为 terminal Run
通过；它只记录 probe 在 bounded teardown 时未等待到 Run terminal projection。后续若继续实现
dispatcher patch，应把 terminal projection / cleanup 明确纳入 replay/crash Gate，不能把此处的
ToolCall completed 当成完整 Run completed。

Probe 的 pass 聚合同时要求每个 trial 恰好两个 model request、`error` 为空且所有 trial 均按
provider ordinal 到达；这些显式检查防止未来出现部分 continuation、偶然一次顺序正确或被吞掉
的 probe 异常时误报 compatibility pass。重复 trial 是 bounded observation，不是生产 Agent
retry、模型重问或 provider fallback。

### 5.2 Pinned Runtime dispatcher patch 结果

针对上述顺序失败，已在 pinned Codex commit `b24aa20107f365a1d0f06de9e0b28df5c516c7dd`
上生成可重建的 canonical patch，精确修改 `mcp_tool_call.rs`、`mcp_tool_call_tests.rs` 与
`tools/parallel.rs` 三个上游文件。patch 在 pristine scratch source 上通过
`git apply --check --whitespace=error-all`，`cargo fmt --all -- --check` 通过；构建脚本、
component verifier、capability verifier 与 source lock 均核对了 exact file set、marker 和
artifact provenance。

使用仓库内便携 Rust 1.95、LLVM 22.1.8 与 `cargo-xwin 0.23.0` 完成 MSVC release build，
生成 Runtime binary SHA256=`7cd6fdb4705c7511fb26372ad269bda6e8449bef381fe15dd548c6a2c0d2fc13`，
canonical source patch SHA256=`4e1f2543e970553af9e57f3e38e52d0e6579f7824e3c612efceb9b790acc4abe`。
使用该新 binary 重跑 `scripts/probe_runtime_serial_read_batch.py`，证据
`build/agent-runtime/dispatcher-serial-read-batch-preflight.json`（SHA256=
`6bbdcb117bd9d42bbd661c8249e1ab5782f8e7f487f48d78590e4922e76a1980`）为 schema v2、5/5
trial `pass`：每次 MCP 顺序均为 `serial-read-call-1 → serial-read-call-2`，
`max_in_flight=1`，每次恰好 2 个 model request、2 个 durable ToolCall completed、1 次
continuation，无 error、`session_busy`、重复执行或 secret leakage。该结果仅证明 normal-path
dispatcher preflight；每次 bounded teardown 的 durable snapshot 仍为 `runtime_status=running`，
不能写成 terminal Run completed。

因此 dispatcher patch 已完成并可复建，但 `serial_read_batch_v1` **仍不可启用**：生产 Gateway
继续默认 `reject`。新增 Rust `#[cfg(test)]` dispatcher tests 尚未实际执行；GNU host 因
`rusty_v8_release_x86_64-pc-windows-gnu.lib.gz` HTTP 404 阻断，MSVC release build 不执行
unit tests。reservation drop、fault/replay、cancel/timeout、persistence/lease loss、crash 与
`outcome_unknown` 仍递延到下一独立 reliability slice，不得把本次 normal-path 证据解释为完整
兼容性或可靠性 Gate。

### 5.3 Rust focused unit-test recovery（2026-08-08）

5.2 记录的“unit tests 尚未执行”是当时的状态，现已解决。GNU host 失败的原因是
`x86_64-pc-windows-gnu` 没有 `rusty_v8 v149.2.0` 对应的预编译静态库（HTTP 404），不是
TraceUSB 业务代码错误。使用仓库内便携 Rust 1.95、LLVM 22.1.8 与 `cargo-xwin 0.23.0` 构建
`x86_64-pc-windows-msvc` 后，`cargo-xwin test` 只因默认 runner 尝试调用本机不存在的 `wine`
而未自动启动测试；生成的 Windows test executable 在本机直接执行成功。

直接执行 `codex-core` test binary 的 focused 证据为：5 个
`traceusb_serial_dispatcher` tests 全部通过，MCP runtime-call-id metadata test `1/1` 通过；
日志为 `build/agent-runtime/b24aa20107f365a1d0f06de9e0b28df5c516c7dd/dispatcher-rust-unit-tests.log`
及 `.mcp`，汇总为同目录 `dispatcher-rust-unit-tests.json`。编译期间发现的 test-only
`serde_json::Value.contains_key` 类型错误已改为 `.get(...).is_none()`，canonical patch 与 source
lock 已同步，patch SHA256=`6b7e6e1de419af1a7542a8382d6f14a238c4caff9b129f95632a877bb536016b`。
按正确的 `runtime/agent` sidecar 目录重建后，strict component verification=`pass`；driver
binary SHA256=`229299eae53e0201f5bb92fed584c17b9d9ff8c827a073d3be19d62721b97730` 已同步到 source lock。

该恢复只关闭 Rust focused unit-test 缺口，不启用 `serial_read_batch_v1`，不改变生产 Gateway
默认 `reject`；fault/replay、cancel/timeout、lease/persistence loss、crash、`outcome_unknown`
和 packaged compatibility Gate 仍按 5.2 递延。

### 5.4 Reliability candidate evidence（2026-08-08）

本轮按 Sol 复核结论新增了**仅测试夹具/Oracle**的 deterministic reliability matrix，未修改
`backend/app/services/codex_minimax_gateway.py`，未新增 Runtime Tool、batch_id、数据库字段、
Registry、authority、schema 或 retry。夹具先完整消费 synthetic provider frames，再依据
`1..2` 个 ToolCall、连续 provider ordinal、唯一 call ID、严格 JSON object、read-only alias
和实际 Tool Registry 的零 `SideEffects` 做验证；无效场景在 downstream emission 前返回 reject。

证据：

* `scripts/serial_read_batch_reliability_fixture.py`：test-only provider-frame Oracle；
* `scripts/probe_runtime_serial_read_reliability.py`：schema
  `traceusb.serial_read_batch_reliability_probe.v1`，12 个 synthetic 场景（1 个 happy、11 个
  invalid/cancel/timeout-before-terminal），`status=pass`；
* `build/agent-runtime/serial-read-reliability-candidate.json`：`production_gateway_modified=false`、
  `compatibility_enabled=false`、所有 invalid 场景 `downstream_event_count=0`；
* `backend/tests/test_serial_read_batch_reliability.py`：11 个 focused tests，覆盖 actual
  Registry read-only boundary、provider validation、same-ID/different-input fail-closed、
  completed replay、Call1/Call2 unknown 后 session revoke、Run interrupted、queued Call2 不创建。

该证据只关闭 candidate reliability 的 deterministic/Store/Bridge 缺口；它不证明生产 Gateway
已实现 full-buffer，也不证明 `serial_read_batch_v1` 已启用。现有 Gateway 第二个 ToolCall 的
default `reject` golden 保持不变；取消/超时、lease/crash、terminal Runtime 和 packaged
sidecar Gate 仍需独立切片，且 unknown 后若出现第二个 listener arrival，只能在 authorization、
handler execution 和 durable Step 均为零时通过。

### 5.5 Production dormant boundary（2026-08-08，Stage A；compatibility disabled）

Stage A 已把 candidate 的最小边界实现进 production Gateway，但没有改变默认运行策略：

* `SerialReadBatchPolicy.REJECT` 是 `AgentRuntimeComposition` 的 server-owned 默认；不接受
  request、UI、环境变量或字符串隐式切换。正式启动仍拒绝同一 provider message 的第二个 ToolCall。
* `serial_read_batch_v1` 只有在显式 constructor 注入时才可用，并要求由同一个
  `InvestigationToolRegistry` 派生的 closed alias catalog 与 schema validator；当前 catalog
  仅允许 `case_status_read`、`evidence_search`，且仍需实际 manifest 标记为 READ、SideEffects 全 false。
* candidate 模式完整缓冲 provider message，合法 terminal 前不发出任何 Responses event；成功后
  按 provider block ordinal 一次性发送。ToolCall 参数采用拒绝 duplicate key、NaN/Infinity 的
  strict JSON，并在 emission 前再次通过同一 Registry 的 `DURABLE_TOOL_VERSION` schema validate。
* candidate 模式拒绝 mixed text + Tool、`tool_use` 零 ToolCall、非连续 block index、重复 call ID、
  超过 2 个 ToolCall、argument/event/text/call-ID 超界和慢速/超时 provider stream；raw Anthropic
  SSE 同样拒绝 duplicate key 与非有限 JSON 数字。
* Evidence Egress 在首个 upstream provider event 到达时标记 provider accepted，不再依赖首个
  buffered downstream event；失败、取消和 timeout 仍沿用现有 outcome-unknown 语义。

证据：`build/agent-runtime/serial-read-reliability-stage-a.json`（schema v1，synthetic-only，
`production_gateway_modified=true`、`server_policy_default=reject`、
`compatibility_enabled=false`）以及 `backend/tests/test_serial_read_batch_gateway_policy.py`。
该 Stage A 不是 compatibility Gate；packaged pinned Runtime/Store/MCP fault/replay、lease/
crash、terminal projection/cleanup 与 `outcome_unknown` 仍需下一独立 Stage B 切片。

### 5.6 Packaged reliability candidate（2026-08-08，Stage B 覆盖场景；compatibility disabled）

Stage B 使用 disposable packaged fixture（当前 backend source、portable Python 依赖与 pinned
patched Runtime sidecar）运行真实 `AgentRuntimeExecution`、durable SQLite Store、MCP Bridge 和
Runtime Turn Driver；provider 仍为 test-only synthetic script，不调用 MiniMax。证据：
`build/agent-runtime/serial-read-batch-packaged-reliability-v2.json`=`pass`，
`synthetic_input_only=true`、`compatibility_enabled=false`，Runtime binary SHA256=`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。

已覆盖并通过：

1. explicit opt-in happy two-read：provider ordinal、serial `max_in_flight=1`、两次 durable
   ToolCall completed、terminal Run/Artifact/hash/Audit、owner lease release、session revoke；
2. packaged 正式默认：`REJECT` 仍只允许历史首个 call 前缀，第二个 call 不被放宽，Run=`interrupted`
   且无 terminal Artifact；
3. production Gateway full-buffer/deferred emission、default reject、buffer cancel/timeout 前零
   成功事件；
4. Call2 `outcome_unknown` 后 authorization/handler/durable barrier、session revoke、completed
   replay exact 且 handler 不重复；synthetic Case cleanup。真实 pinned Runtime unknown 场景实际只观察到
   `batch-call-1` 到达，Call2 未到达；Run=`interrupted`、无 terminal Artifact，host/process/listener
   cleanup 实测通过。

本条是 **packaged synthetic reliability candidate**，不是 compatibility enablement。lease/
persistence-loss、Runtime/backend/MCP crash、terminal finalize fault、live MiniMax、真实客户、
Windows 10 外部主机、SSD/physical cross-host、签名和 public binary 仍未覆盖。未完成这些独立
Gate 前，生产 Gateway 和正式 launcher 继续默认 `reject`。

### 5.7 Reliability v2 remediation evidence（2026-08-08）

针对上一轮 acceptance 指出的 P1，已重建 disposable fixture 并重新执行 packaged probe：

* default reject 现在要求 exact `interrupted`、仅 `batch-call-1`、一个 completed durable ToolCall、
  `provider_script_index=1` 与无 terminal Artifact；
* unknown-barrier 不再依赖 Bridge 直调：真实 pinned `AgentRuntimeExecution`/Store/MCP/Runtime
  场景记录 observed MCP calls、handler IDs、durable prefix、Run 状态和实际 host cleanup；第二个
  call 未到达，故 authorization/handler/durable 均为零；
* probe 的 cleanup 结果在最终 `required` 判定中，Future exception 已显式回收，`build/p/cases` 与
  `traceusb-agent-runtime` 进程在 probe 后均无残留；
* raw Anthropic SSE 增加单行 1 MiB、单事件 data 2 MiB、data-line count 与累计 wire bytes 上限；
  focused Gateway/reliability/provider 回归为 `65 passed`；
* packaged fault matrix 实际执行 same-ID/different-input conflict，观察到
  `runtime_projection_conflict` 且无第二次 handler attempt；happy terminal JSON 保留 artifact
  relative path、SHA256 与 terminal Audit ID。

最新证据：`build/agent-runtime/serial-read-batch-packaged-reliability-v2.json`=`pass`、
`build/agent-runtime/serial-read-reliability-v2.json`=`pass`。两者均为 synthetic-only，
`compatibility_enabled=false`；fresh backend full=`2355 passed / 3 skipped / 1 warning`；本条只关闭本周期
P1 remediation，不启用正式兼容策略。lease/
persistence-loss、Runtime/backend/MCP crash、terminal finalize fault 与 live MiniMax 仍递延到
独立 Gate。

### 5.8 Durable recovery / finalization fault matrix v1（2026-08-08）

后续独立切片已按 `docs/design/84_SERIAL_READ_BATCH_DURABLE_RECOVERY_V1.md` 完成 deterministic
source + disposable packaged child + actual pinned Runtime synthetic evidence：
`build/agent-runtime/serial-read-batch-durable-recovery-v1.json`=`pass`，覆盖 Call1/Call2
persistence unknown、completed prefix、lease takeover/stale owner completion/finalize fencing、
terminal checkpoint exact adopt、Audit mirror repair 与 cleanup；Evidence JSON SHA256=`20A2E1D0752A30A9362596BB009610196F1E84540066177A5663FE6A2D0A93D4`。
这只关闭已有 recovery 原语与 serial candidate 的组合故障证据，仍不启用 compatibility；真实
Runtime/backend/MCP process-kill 与 clean-launcher 是下一独立 3B Gate。

## 6. Kill criteria

若无法在首个 ToolCall 前完成完整验证、Runtime 不能稳定按 provider ordinal 串行、
continuation 丢失/重排、需要 MCP arrival-order mutex、需要 hidden state/retry/provider
fallback、unknown 后仍执行后续调用、出现错误 completed/悬挂，或单 Tool/现有 live
continuation 回归，则停止 compatibility enablement，保持默认 `reject`，重新评估 Fork 内
原生 Anthropic WireApi 或 provider 更换。

本设计不表示 MiniMax 通用调查质量、真实客户环境、Windows 10 外部主机、SSD/cross-host、
签名或发布 Gate 已完成。
