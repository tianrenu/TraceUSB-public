# TraceUSB Codex CLI-derived Agent Runtime Architecture Spike 设计

## 1. 文档状态

本文档记录 2026-07-15 用户批准的架构 Spike 方向。

本 Spike 的目标是验证：TraceUSB 能否基于 Apache-2.0 开源 `openai/codex` Codex CLI 源码构建专用 Agent runtime，从而复用成熟的 Agent Loop、conversation context、streaming 和 tool orchestration，同时继续由 TraceUSB 掌握调查领域的唯一权威状态。

本文档不是迁移完成声明。Spike 通过前：

- 不替换正式 `/api/agent/chat` 主路径。
- 不删除当前 Durable InvestigationRun 资产。
- 不声明 AI 主控完整调查闭环已经由 Codex-derived runtime 实现。
- 不声明真实 SSD、跨主机、signing、Outbox 或 Process Supervisor 已完成。

## 2. 术语与产品边界

统一术语：

> `Codex CLI-derived Agent Runtime`

目标二进制：

```text
traceusb-agent-runtime.exe
```

本设计只使用：

- 开源 `openai/codex` 仓库中的 Rust crates。
- 从 pinned source 构建的 TraceUSB 自有 runtime 二进制。
- TraceUSB 自己的 MiniMax provider adapter、tool bridge、domain projection 和 portable packaging。

明确不使用：

- 闭源 Codex desktop App。
- Codex Cloud。
- ChatGPT 登录或个人 `auth.json`。
- OpenAI 云模型作为默认依赖。
- Python Codex SDK 作为产品运行时依赖。

`codex-rs/app-server` 如果被复用，只表示开源 CLI 仓库中的 Rust crate 和 stdio JSONL protocol 实现，不表示 TraceUSB 接入闭源 Codex App。

## 3. 当前基线与问题

Phase 1 已提交：

- `754cd67`：forward-only migration runner。
- `200b551`：InvestigationRun domain。
- `c436323`：durable Run/Step/ToolCall persistence。
- `57d372d`：CaseSnapshot 与 Evidence Gate。
- `d6edd74`：typed Planner 与 Tool Registry。

原 Task 6 自研 Durable Coordinator 已冻结到：

```text
branch: codex/task6-durable-coordinator-snapshot
commit: b4a09fd
verification: 234 passed, 1 warning
```

快照用于保护已有成果和提供 No-Go 回退，不是新架构的生产实现。

当前核心冲突是：

1. 继续完成 Task 6 会形成第二套通用 Agent Loop。
2. Codex-derived runtime 和自研 Coordinator 会同时拥有 planning、tool sequencing、conversation 和 resume 语义。
3. 双 Agent Loop 会导致重复 ToolCall、双状态机、conversation divergence 和恢复责任不清。

因此，新路线必须替换通用 Agent Loop，而不是在其外层再包一层 Codex。

## 4. Spike 目标与非目标

### 4.1 目标

1. Pin 并可重复构建开源 Codex CLI 源码。
2. 构建最小 `traceusb-agent-runtime.exe` sidecar。
3. 验证稳定 stdio JSONL 控制协议和 conversation recovery。
4. 验证 MiniMax Responses-to-Anthropic protocol translation。
5. 强制所有调查 Tool 和 Windows command 经过 TraceUSB。
6. 建立 Codex runtime event 到 TraceUSB Run/Step/ToolCall 的单向领域投影。
7. 验证 crash/resume、幂等、`outcome_unknown` 和 Evidence Gate。
8. 验证 sidecar packaging、relocation、license 和真实 launcher 启动链。
9. 形成明确 Go/No-Go 结论。

### 4.2 非目标

Spike 不实现：

- 完整 Phase 2/3 Tool Registry。
- 新 AI Console 页面。
- SSE/WebSocket 产品接口。
- 通用 Outbox exactly-once。
- 完整 Process Supervisor 产品化。
- external `cases_root`。
- 默认脱敏、命令白名单、危险命令阻断或审批 gate。
- 真实 SSD/cross-host 完成声明。
- code signing 或防篡改签名。

## 5. Pinned Source 基线

初始审计基线：

```text
repository: https://github.com/openai/codex
commit: b24aa20107f365a1d0f06de9e0b28df5c516c7dd
license: Apache-2.0
```

当前只读审计已确认：

1. `WireApi` 当前只有 `Responses`。
2. 旧 `chat` wire API 已明确移除。
3. stable control transport 是 stdio JSONL。
4. WebSocket transport 仍是 experimental / unsupported。
5. `dynamicTools` / `item/tool/call` 同通道回调仍是 experimental API。
6. Codex 已有 MCP client。
7. `shell_tool` 可关闭，但还必须检查 `unified_exec`、`apply_patch`、`view_image`、web、code mode 和 environment-derived tools。
8. Apache-2.0 允许修改和再分发，但必须保留许可证/NOTICE；许可证不授予 OpenAI 商标或云服务权利。

这些事实必须由仓库内 machine-readable source lock 和审计脚本重新验证，不能长期依赖临时目录或聊天记录。

## 6. 目标架构

```text
AI Investigation Console
          |
          v
TraceUSB Investigation Kernel
  - authoritative Case/Evidence/Audit/Command/Claim
  - AgentRuntimePort
  - RuntimeEventProjector
  - DomainToolExecutor
  - Evidence Gate
          |
          | stable stdio JSONL control/events
          v
traceusb-agent-runtime.exe
  - Codex-derived Agent Loop
  - Thread/Turn conversation state
  - MiniMax provider path
  - no host execution environment
          |
          | stable MCP tool transport
          v
TraceUSB Internal MCP Tool Bridge
  - server-bound Case session
  - typed tool schema
  - no model-supplied case_id
          |
          v
TraceUSB Application Use Cases
```

## 7. Single-Writer 权威边界

### 7.1 Codex conversation state

Codex runtime 只权威负责：

- Thread messages。
- Turn ordering。
- assistant narrative。
- model context 和 runtime event history。

Codex rollout/state DB 是 conversation log，不是 Evidence、Audit 或 confirmed fact 的权威来源。

### 7.2 TraceUSB investigation state

TraceUSB SQLite 和 Case workspace 权威负责：

- InvestigationRun。
- 动态 InvestigationStep。
- Domain ToolCall execution attempt。
- Evidence、Artifact、Command 和 Audit。
- Graph、Task、Blocker 和 Report。
- accepted/downgraded/rejected Claim。
- completed ToolCall 是否允许重放。

### 7.3 ToolCall 重放规则

1. Runtime call ID、thread ID、turn ID、tool identity 和 canonical input hash 形成调用关联。
2. TraceUSB 在执行领域副作用前持久化 ToolCall。
3. completed ToolCall 返回已保存结果，绝不重复执行。
4. Store 提供 read Tool `outcome_unknown` 的显式 `retry_safe` 原语；当前 Bridge/API 没有可信 read policy decision 入口，read runtime replay 不会自动创建 attempt 2。
5. `write_artifact`、`write_case` 和 `command` 的 `outcome_unknown` 禁止自动重放。
6. Runtime conversation 表示“模型请求了什么”，TraceUSB ToolCall 表示“领域动作实际发生了什么”。
7. 两者冲突时，以 TraceUSB durable state 决定副作用和恢复行为。

### 7.4 Task 5 精确关联冻结

Pinned source `b24aa20107f365a1d0f06de9e0b28df5c516c7dd` 已确认：`item/started` / `item/completed` 的 `McpToolCall.id` 使用 model/runtime `call_id`，custom MCP request 已携带 `threadId` 和包含 `turn_id` 的 `x-codex-turn-metadata`，但普通 custom server 不携带 `call_id`。MCP JSON-RPC request id、rollout trace bridge UUID、FIFO、时间窗口或 `tool + input hash` 都不能无歧义替代 model/runtime call identity。

因此 Task 5 固定采用一个极小、可审计的 pinned-source patch：只对 server name `traceusb`，在 model-hidden MCP `_meta` 增加：

```json
{"traceusb/runtimeCallId": "<call_id>"}
```

该字段不得进入 model-visible Tool arguments、Tool schema、Case Snapshot、Artifact、Audit、报告或模型请求。HTTP MCP 与 stdio event 任一先到，都调用同一个幂等 `ensure_runtime_call()`；后到者必须精确匹配，不等待或猜测另一 transport 的顺序。

权威 invocation identity 为：

```text
case_id + run_id + runtime_thread_id + runtime_turn_id + runtime_call_id
```

`tool_name`、`tool_version` 和 raw canonical input SHA256 是不可变一致性约束；同一 identity 出现不同值必须 fail closed。`runtime_instance_id`、owner UUID 和 generation 只表示当前执行所有权，不属于跨 backend/runtime restart 的 invocation identity。

## 8. Runtime State 与 Case 隔离

Spike 默认每个 active Case 使用独立 runtime state root：

```text
cases/<case_id>/ai/runtime/codex-home/
```

要求：

1. Case 切换不能复用其他 Case 的 Thread。
2. Runtime state 可以包含 conversation 内容，因此属于 mutable Case state，不得进入静态 release payload。
3. Runtime state 不得保存 MiniMax 系统密钥或 MCP session capability。
4. Case Archive 是否包含 runtime conversation state 留到 Spike 后决定；Spike 只验证路径隔离和 relocation。
5. Phase 1 Spike 同一 Case 只允许一个 active runtime owner，避免并发写入语义扩张。

## 9. Tool Boundary

### 9.1 Runtime 能力约束

Runtime 启动时：

- 不提供 Codex host execution environment。
- 关闭 `shell_tool`。
- 关闭 `unified_exec`。
- 关闭 web search。
- 关闭 code mode、collaboration、apps、plugins 和 memory tools。
- 不暴露 `apply_patch`、view-image 或其他直接文件能力。

验收不只检查配置值，而是检查实际 model-visible tool manifest：

> 不得出现任何能够绕过 TraceUSB 直接执行主机命令、写文件或访问外部网络的 Tool。

允许保留无领域副作用的 runtime bookkeeping tool，但必须列入显式审计清单。

### 9.2 Stable MCP Tool Bridge

Spike 优先使用：

```text
stable stdio control + stable MCP tool transport
```

不把 experimental `dynamicTools` 作为产品基础，也不先在 Fork 中发明新的 stdio tool callback。

Internal MCP endpoint 只监听 loopback，并使用短生命周期 session capability：

- capability 在 backend 内存中绑定 `case_id/run_id/runtime_instance_id`。
- 模型可见 Tool schema 不包含 `case_id`。
- capability value 只通过受限 runtime environment 提供，不写入 config、Case、Audit、Artifact 或 conversation。
- backend restart 后旧 capability 失效，Run 进入 interrupted/recovery，而不是自动继续副作用。

### 9.3 Spike Tools

初始只开放：

1. `case_status_read`
2. `windows_command_execute`
3. `claim_propose`

`windows_command_execute` 不建立命令白名单。它继续允许当前进程权限下的任意 PowerShell/cmd 命令，但必须通过现有 Command Executor 产生：

- command record。
- stdout/stderr 完整文件。
- exit code 和耗时。
- SHA256。
- Evidence ID。
- Audit ID。
- 相对和当前绝对路径。

TraceUSB 在执行第 11 个领域 Tool step 前停止 Run 并进入 `max_steps_reached`；不能只依赖模型 prompt 实现 10 步上限。

## 10. MiniMax Provider Spike

TraceUSB 当前使用 MiniMax Anthropic-compatible `/v1/messages`，Codex pinned source 只支持 Responses wire API，不能直接连接。

Spike 顺序：

1. 使用现有 MiniMax client 记录无密钥的 golden request/response transcript fixture。
2. 实现最小 Responses-to-Anthropic translation gateway。
3. 将 gateway 的 Responses events 与直接 MiniMax 调用语义对照。
4. 覆盖 text streaming、tool call delta、tool result continuation、stop reason、usage、error、timeout 和 cancellation。
5. 评估 proxy 长期维护成本。

Spike 阶段系统密钥只由 TraceUSB backend 读取。Runtime 访问 loopback gateway 时使用短生命周期本地 capability，不获得 MiniMax key。

长期决策：

- gateway 稳定且维护面可接受：保留 gateway，减少 Fork。
- gateway 映射长期脆弱：评估 Fork 内原生 `WireApi::Anthropic`。
- tool calling 或 streaming 无法可靠映射：No-Go，恢复自研 Coordinator 路线。

## 11. Final Narrative 与 Claim Gate

Runtime 自由 narrative 永远是：

```text
advisory=true
confirmed_fact=false
```

只有 `claim_propose` 可以提出结构化 Claim。

最小输入：

- `text`
- `requested_classification`: `advisory`、`hypothesis`、`confirmed`
- `evidence_ids`
- `source_tool_call_ids`

最小输出：

- `claim_id`
- `decision`: `accepted`、`downgraded`、`rejected`
- `effective_classification`
- `valid_evidence_ids`
- `warnings`
- `audit_id`

规则：

1. 无 Evidence 的 confirmed 请求降级为 hypothesis。
2. 虚构、跨 Case、metadata 不完整或路径不可恢复 Evidence 被拒绝。
3. UI/Report 的 confirmed facts 只读取 TraceUSB Gate 后的 Claim projection。
4. assistant narrative 即使包含肯定语气，也不能直接进入 confirmed facts、Graph confirmed edge 或 Report confirmed section。
5. Case/Run/current Claim ToolCall 由服务端绑定；Service 收到的 typed proposal 必须与当前 running durable Claim ToolCall canonical input 完全一致。`source_tool_call_ids` 可提交当前 Run 内的 runtime call ID 或 durable TraceUSB ToolCall ID；服务层必须唯一解析、规范化并去重为 source Step 的 latest durable attempt。未知、歧义、跨 Run、自引用、当前 Claim Step 之后、非 latest 或非 completed source 一律拒绝。
6. Claim Evidence 必须是有效 source ToolCalls 的 completed durable ToolOutcome `evidence_refs` 子集，并继续通过当前 Case 的 metadata、SHA256、portable/canonical path 校验。Case 内 descendant junction/reparse alias 与 Case 逃逸路径都不可作为 Evidence authority。
7. source 关系表示该 prior completed ToolCall 在当前 Run 中观察过 Evidence，不要求只读 source ToolCall 是 Evidence 的 creator；Evidence 的原始导入/Command provenance 继续由 Evidence/Audit 记录承担。
8. Audit 不是 confirmed authority。Confirmed factory 只接受 Store 与 Case/Run/ToolCall identity，不能接受 caller 预构造的 ToolCall/ToolOutcome。它必须从 durable Store 重新读取 completed Claim ToolCall、`evidence_gate_status=passed`、completed durable ToolOutcome，并复验原始 input、prior source outcomes、当前 Evidence Gate、exact DB Audit、可重算的 Claim/Audit ID 与 exact Evidence/Audit refs，全部成立后才能构造 opaque verified projection。
9. Audit 已写但 durable ToolOutcome completion 失败时，Claim 为 `outcome_unknown`；raw projection、孤立 Audit、downgraded/rejected Claim 和自由 narrative 均不得进入 confirmed adapter，也不得自动重放该 write-case Tool。
10. Verified wrapper 必须以 canonical serialized payload 隔离 mutable Pydantic list，调用者修改 detached projection不能改变 wrapper。每次 factory 调用都必须重新读取当前 durable authority；Claim 接受后 Evidence/Audit 被删除或篡改、或 durable source chain 变化时，后续 factory 必须返回空。
11. Claim Service 的 Runtime、Store 与 EvidenceGate 必须解析到同一 canonical `TRACEUSB_HOME`，使用期间不得重绑定到另一 Home；store-backed factory 的 Runtime 与 Store 不同 Home、authority DB/path 不可用或无 durable RuntimeEventProjector 时都必须 fail closed。旧 Bridge 不得展示不可执行的 Claim Tool，也不得为该拒绝消耗领域 step。
12. exact-value secret 清理只覆盖已知当前值和 Turn 内保留值的意外明文持久化；它不能识别 Full-Access Command 对 secret 的蓄意编码/变换，也不能阻止写往 `TRACEUSB_HOME` 外部路径或网络外传。该风险属于 Task 8 Go/No-Go，而不是 Task 6 Claim Gate 已解决能力。

Spike 持久化边界：

- 不新增正式 `investigation_claims` table 或 migration。
- `traceusb.claim_projection.v1` 只进入 `agent.claim.proposed` Audit details 与 completed durable `ToolOutcome.details.claim_projection`。
- Report/Graph adapter 只定义 verified input contract；现有 Report/Graph 生成器、Graph DB 写入和正式 `/api/agent/chat` 不在 Task 6 迁移范围。

## 12. Phase 1 资产处置

| 资产 | 处置 | 说明 |
|---|---|---|
| migration runner/schema ledger | 保留 | 与 runtime 无关的 Case 数据升级底座 |
| InvestigationRun domain | 保留并演进 | Run 继续表示领域调查运行 |
| InvestigationStep | 改为动态投影 | Runtime ToolCall 到达时增量创建，不再由 fixed PlanDraft 预生成 |
| ToolCall persistence/idempotency | 保留并强化 | TraceUSB 决定领域副作用和重放 |
| CaseSnapshot | 保留 | 作为 bounded Case context 和 Tool read model |
| Evidence Gate | 保留并扩展 | 增加 `claim_propose` final-claim boundary |
| typed Tool Registry | 保留 | 作为 MCP schema 和 DomainToolExecutor contract |
| PlannerPort/MiniMaxPlanner | 退出生产路径 | Codex runtime 负责动态 Agent Loop |
| DeterministicPlanner | 仅留快照/测试参考 | 不作为第二套生产 Agent Loop |
| fixed PlanDraft/save_plan() | 退出生产路径 | 可选 plan text 只作为 advisory artifact |
| InvestigationCoordinator.start_run() | 替换 | 改为 AgentRuntimePort + RuntimeEventProjector |
| Task 6 snapshot `b4a09fd` | 保留回退 | No-Go 时恢复自研路线 |

## 13. Runtime Projection 与进程监督

建议新边界：

```text
AgentRuntimePort
  - start_thread()
  - start_turn()
  - resume_thread()
  - cancel_turn()
  - events()

RuntimeEventProjector
  - runtime item -> Run/Step/ToolCall
  - terminal narrative -> Agent Turn artifact
  - crash -> interrupted/outcome_unknown

DomainToolExecutor
  - validate typed input
  - bind Case server-side
  - persist before execution
  - execute Application Use Case
  - Evidence Gate
  - persist result and return bounded ToolOutcome
```

执行 lease 使用不可复用的 owner UUID、generation 和 expiry。Windows process handle / Job Object 管理 sidecar 和子进程树；PID 只作为 observed diagnostic，不能作为 durable ownership identity。

### 13.1 Task 5 durable projection 冻结

Task 5 Spike 固定 `1 InvestigationRun = 1 Codex Turn`；同一 Thread 的后续用户 Turn 创建新 Run。保留 legacy `RunStorePort/save_plan/claim_step` 的 fixed-plan invariant，新增独立 `RuntimeProjectionStorePort`，不得通过放宽旧 Store 混合两套语义。

只追加 schema V2，V1 statements/checksum 永不修改：

* `investigation_runs`：增加 `runtime_thread_id`、`runtime_turn_id`、`owner_generation`、`owner_observed_pid`、`terminal_artifact_rel_path`、`terminal_artifact_sha256`、`terminal_audit_id`；复用 `owner_instance_id + lease_expires_at` 保存当前 owner UUID/expiry。
* `investigation_steps`：增加 `runtime_call_id`，并对非空 `(run_id, runtime_call_id)` 建 partial unique index。
* `agent_tool_calls`：增加完整 canonical、secret-safe `outcome_json`，以及执行时的 `owner_instance_id + owner_generation`。
* 对非空 `(case_id, runtime_thread_id, runtime_turn_id)` 建 partial unique index；Case-wide active owner 通过事务查询、generation CAS 与非空 owner partial uniqueness 共同约束。

新 call 在一个短 `BEGIN IMMEDIATE` 事务中创建动态 Step 和 `validated` attempt。`validated -> running` 使用第二个短事务，commit 后才进入 handler，此处是副作用 point-of-no-return；任何 SQLite write transaction 都不得跨越最长 180 秒 Command。handler 完成后在一个事务中写完整 `outcome_json` 与现有查询投影，commit 后重新读取 durable outcome，再构造首次 MCP 返回，保证首次返回与 restart replay 逐字段一致。

completed/reconciled call 即使 Run 已 terminal，也只返回已保存 outcome，不新建 attempt、不消耗 step。相同 call ID 但 Tool/version/input hash 不同必须 fail closed。Store 提供 read unknown 的显式 `retry_safe` 原语，但当前 Bridge/API 没有可信 read policy decision 入口；read runtime replay 不会自动创建 attempt 2。Command unknown 的 exact replay 会校验既有 Command/Evidence/Artifact/Audit chain，完整时创建 completed reconciliation attempt 但绝不重新执行，链不完整时保持 unresolved；其他 write unknown 也不自动 retry。stale owner generation 的 completion 必须拒绝。

Command 在 handler 前固定：

```text
command_id = "CMD-AGENT-" + sha256(tool_call_id)[:24]
prompt_context_id = tool_call_id
```

若 crash 后 CommandRecord、EvidenceRecord、stdout/stderr、evidence JSON、组合 SHA256、三个 Artifact hash 与 `command.finished` Audit 链完整，则只重建并保存 ToolOutcome，绝不重新执行 Command；链不完整时保持 `outcome_unknown`。

Owner generation 按 Case 单调递增，heartbeat 使用独立短事务覆盖 180 秒 Command；PID 只供诊断。takeover 时 `validated` 可安全接续，`running` 保守进入 `outcome_unknown`，旧 generation 的 event/completion 不得写入。10-step 权威计数来自 durable Steps：第 10 个可执行，新的第 11 个 call 在 handler 前拒绝；terminal projection 根据 durable count 决定 `max_steps_reached`。

Terminal Artifact 固定为 `cases/<case_id>/ai/agent/AGTURN-<run_id>.json`，使用同目录临时文件和 atomic replace。文件已存在但 DB/Audit finalize 未完成时，必须验证 schema/case/run/hash并复用同一文件；不得创建第二个 Run、第二份 Artifact 或第二次领域副作用。通用 Outbox、完整 runtime thread/event 表和正式 API migration 均继续延后到 Spike Go 之后。

## 14. Crash Cut Points

Spike 至少验证：

1. Runtime 发出 ToolCall 前崩溃。
2. ToolCall 已持久化但尚未执行时崩溃。
3. Command 已启动但结果未知时崩溃。
4. Command/Evidence 已完成但 Tool result 尚未返回 runtime 时崩溃。
5. Runtime 已收到 Tool result，但 conversation state 尚未 flush 时崩溃。
6. Final narrative 已生成，但 Agent Turn artifact 尚未完成时崩溃。
7. Agent Turn artifact 已写入，但 Audit append/finalize 失败。
8. Backend 重启后恢复 Codex Thread，并遇到旧 ToolCall request。

任何 cut point 都不能导致 completed command 自动重复执行。

### 14.1 Task 5 实际验证等级

Task 5 完成后，crash/recovery 证据必须分三层解释：

1. **Patched runtime happy path**：真实 pinned-source patched executable 配合 deterministic fake Responses server，完成 6 次 model request、两个 MCP ToolCalls、durable terminal Artifact/Audit 和 Command/Evidence chain。
2. **Deterministic recovery coverage**：Store/Projector fault injection、backend/runtime abstraction restart、deterministic fake stdio child、两次真实 `AgentRuntimeProcess`、`thread/resume` 和旧 call exact replay。Cut 3 只证明 Command Executor running-boundary fault injection，不是 Windows Command 子进程启动后 kill。
3. **尚未验证**：live MiniMax network round trip、真实 pinned runtime crash/kill、Windows Command 子进程启动后 kill。

因此，Task 5 可以声明 8 个 cut-point contract 已有 deterministic coverage，但不能声明“8/8 真实 crash/resume 已验证”。Case managed output 的正常执行和 crash reconciliation 都必须拒绝 descendant junction/reparse alias；pending/terminal narrative 在每个 event/finalize 时合并当前与历史 MiniMax key 后再持久化。

## 15. Sidecar Packaging

目标目录：

```text
runtime/
  agent/
    <version>/
      traceusb-agent-runtime.exe
      component.json
      licenses/
        LICENSE
        NOTICE
```

要求：

1. Runtime 不塞进 PyInstaller onefile。
2. `component.json` 记录 upstream repository、pinned commit、build profile、binary SHA256 和 license files；`codex-source.lock.json` 的 trusted release artifacts 还必须锁定 runtime config、source patch、driver patch、driver binary、LICENSE 与 NOTICE SHA256。
3. Build 在复制 sidecar 前验证完整 build provenance；不能允许替换 binary 后只同步重算 component binary hash 的自声明闭环。
4. Release staging 从静态组件白名单重建；mutable root 只创建 `.keep`，不得复制现存 Case、日志或 runtime state。
5. 强制排除 Case 内容、日志、runtime session、cache、credential、token、空 forbidden directory、`auth.json`、`local.env`、`runtime_settings.json`、Codex state 和 reparse point。
6. `ReleaseName` 必须是安全单层目录名，并拒绝 Windows 尾随点别名与 DOS reserved device basename；SourceHome/Checkpoint、Source/Output/Work 路径必须满足受控包含关系且不能重叠，输出/工作/checkpoint 根及复制树的 reparse ancestor/entry 必须 fail closed。Clean build 删除旧 output 时不得沿 junction target 递归。
7. Launcher/Backend 使用环境变量 allowlist，不无条件继承宿主环境；固定 `CODEX_EXEC_SERVER_URL=none`，不得继承宿主 Codex/OpenAI/Anthropic/MCP state。
8. `TRACEUSB_FAKE_MINIMAX_RESPONSES` 不进入正式 launcher host allowlist，只能由 portable smoke 通过显式 test-only 参数注入。
9. Windows launcher 使用 Job Object `KILL_ON_JOB_CLOSE` 管理 backend 及其后代进程树；browser-open 异常路径也必须清理并等待 backend tree。
10. Portable smoke 必须真正启动打包后的 `TraceUSB.exe` 和 sidecar，而不是只启动开发 Python/Uvicorn；`-RequireAgentRuntime` 不允许跳过 fresh extraction relocation 或真实 launcher smoke。
11. Probe evidence 必须位于 release workdir，不能进入交付 release；路径应保持足够短，兼容 Windows 10 传统 `MAX_PATH`。
12. Artifact-specific SHA256、archive/portable size 与性能数值必须保存在 ZIP 外 sidecar/manifest/worklog；随包 design docs 不得硬编码当前 ZIP 自身数值。

### 15.1 Task 7 实际证据与边界

Task 7 最新真实 launcher 对比 smoke：

```text
evidence=logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt
agent_runtime_smoke_status=pass
required markers=12/12 true
process_observation_complete=True
baseline/new launcher cold start=1508/2598 ms; delta=+1090 ms
baseline/new launcher peak working set=132530176/140656640 bytes; delta=+8126464 bytes
agent runtime probe peak working set=227229696 bytes; baseline=0
baseline/new portable directory tree=169168604/441574251 bytes; delta=+272405647 bytes
```

最新 extracted release evidence：

```text
release_name=TraceUSB-Task7-AgentRuntime-20260717
archive_sha256=43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73
archive_size_bytes=157776637
release_package_status=pass
release_extract_smoke_status=pass
release_agent_runtime_smoke_status=pass
release_archive_contains_agent_runtime=True
release_archive_contains_agent_runtime_component=True
release_archive_contains_agent_runtime_license=True
release_cleanup_completed=True
checkpoint_conclusion=incomplete_evidence
fresh_extracted_manifest_entries=4871
fresh_extracted_manifest_missing/mismatch/unexpected=0/0/0
component_strict_verifier=pass
forbidden/mutable_non_keep/reparse=0/0/0
agent_exact_files=6
release_top_level_files/directories=6/0
release_secret_or_probe=False
focused_tests=156 passed
backend_full_regression=1206 passed, 1 warning
frontend_build/pyinstaller/compileall/powershell_parser=pass
docs_governance/diff_check/secret_scan=pass
```

Release ZIP 中 sidecar 精确包含 `codex-source.lock.json`、runtime config、commit-scoped binary/component/LICENSE/NOTICE；fresh extracted strict manifest、component verifier、forbidden/mutable/reparse 和 release top-level hygiene 全部通过，不存在 auth/local.env/session/cache/codex-home/secret/probe state。该证据关闭 Task 7 packaging/launcher Gate，但不产生 Task 8 Go，也不表示正式 `/api/agent/chat`、legacy Report/Graph、live MiniMax、真实 pinned-runtime/Windows Command process-kill 或真实 SSD/cross-host 已迁移/验证。

## 16. Go / No-Go Gates

全部核心 Gate 通过才允许迁移正式 `/api/agent/chat`：

1. MiniMax streaming/tool calling translation 无语义丢失。
2. Runtime model-visible tools 中不存在 TraceUSB 之外的直接主机副作用能力。
3. Model 不能提交或覆盖 `case_id`。
4. 每次 Windows command 都生成完整 Evidence/Audit/Artifact 链。
5. completed ToolCall 在 crash/resume 后不重复。
6. write/command `outcome_unknown` 不自动重放。
7. final narrative 不能绕过 `claim_propose` 成为 confirmed fact。
8. Runtime state、MCP capability 和 MiniMax key 不泄露到 Case/response/log/release。
9. Sidecar build、version、license、relocation 和真实 launcher smoke 可重复验证。
10. Windows 包体积、冷启动和内存相对当前 release 的增量可接受。
11. Full-Access Command 对系统 secret 的主动编码、变换、外部写入或网络外传风险已有明确的接受、缓解或 No-Go 决策；不能用 exact-value 扫描 pass 代替该决策。

包体积、启动时间和内存预算必须先测量当前 release baseline，再由增量数据确定；不在设计阶段拍脑袋固定绝对阈值。

任一 Evidence/Audit、Case isolation、Tool bypass、idempotency 或 secret 核心 Gate 失败即 No-Go。No-Go 后恢复 `codex/task6-durable-coordinator-snapshot@b4a09fd` 路线。

## 17. Spike 成功后的迁移边界

Spike 通过后才另写正式 migration design：

- 增加 Runtime ID/Thread ID/Turn ID/Call ID projection 字段。
- 以新 facade 替换 `/api/agent/chat` 内部实现。
- 增加 public Run API、SSE/polling 和 Console history。
- 按 vertical slice 接入 Graph/Task/Blocker/NAT/Triage/Report。
- 升级 launcher Process Supervisor 和 release pipeline。

Spike 通过不等于完整调查闭环完成，也不等于 Phase 2–4 自动完成。
