# Codex CLI-derived Agent Runtime Spike Result

## 1. 决策

**Decision: GO**

本结论允许 TraceUSB 把 Codex CLI-derived runtime 选为下一阶段 Agent Loop 目标架构，并进入一份独立的 production migration design / implementation plan。

这个 `GO` 只表示 Architecture Spike 的核心 kill criteria 未触发，不表示：

- 正式 `/api/agent/chat` 已迁移；
- legacy Report / Graph 已消费 verified Claim；
- live MiniMax network round trip 已通过；
- 8 个 crash cut point 已由真实 OS process-kill 全部验证；
- 当前 Task 7 ZIP 已升级为产品 release-candidate；
- 真实 SSD / Windows 10 / Windows 11 跨主机 handoff、code signing 或防篡改已经完成。

Task 7 artifact 的 `checkpoint_conclusion=incomplete_evidence` 保持不变。Task 8 不回写历史 release manifest，也不把 Spike evidence 伪装成生产迁移 evidence。

## 2. 决策理由

1. Pinned source、build provenance、最小 stable stdio runtime、host Tool isolation 和 Apache-2.0 再分发边界均可复核。
2. Responses-to-Anthropic gateway 的最小协议子集、Tool continuation、stream/error/cancellation 和 fail-closed 行为已有 deterministic golden tests。
3. Runtime 不能直接执行 shell、filesystem 或 network Tool；Windows Command 只能通过 TraceUSB server-bound MCP、Command Executor、Evidence、Audit 和 durable ToolCall 链。
4. Case/Run/runtime identity、动态 Step、owner generation、completed replay、`outcome_unknown` 和 terminal Artifact/Audit 已投影到 TraceUSB single-writer domain。
5. Confirmed Claim 必须通过 prior completed ToolOutcome、Evidence Gate 和 store-backed durable reload；自由 narrative 永远不是 confirmed fact。
6. Versioned sidecar、license、静态 release allowlist、真实 packaged launcher、extract/relocation 和进程树清理均通过。
7. 未发现需要放弃该路线的 kill criterion。回到自研 Coordinator 也不能在保留“任意 Full-Access Command”产品决策的同时消除系统 secret 主动变换或网络外传风险。

因此，正确动作是进入受 Gate 约束的 production migration，而不是继续维护两套通用 Agent Loop，也不是把当前 Spike 直接当作正式产品路径。

## 3. Evidence Freeze

| Evidence area | Frozen result | Evidence |
|---|---|---|
| Source / build provenance | pass | `runtime/agent/codex-source.lock.json` 固定 `openai/codex@b24aa20107f365a1d0f06de9e0b28df5c516c7dd`；fresh source audit 全部 marker pass；runtime SHA256 为 `e8303353df49922c254a7fe9abd0764876d581943b9cb810d2cae530a535d576`。 |
| Protocol matrix | synthetic pass / live pending | `docs/dev/CODEX_MINIMAX_PROTOCOL_MATRIX.md`；gateway focused `30 passed`，fixtures 标记 `sanitized_synthetic`；live MiniMax 不在本结论中伪造为 pass。 |
| Runtime Tool manifest | pass | baseline model-visible manifest 只有 `update_plan`；shell、exec、apply_patch、view_image、web、request_user_input、skills 主动请求均被拒绝；MCP 模式只增加 TraceUSB domain Tool 与三个精确 fail-closed resource bookkeeping Tool。 |
| Case isolation | pass | Case/Run/runtime capability 由服务端绑定；model input 不包含 Case、path、cwd 或 capability；跨 Case、mixed Home、descendant junction/reparse alias 均 fail closed。 |
| Command Evidence / Audit | pass | Task 5/6 pinned-runtime probes 验证 exact command/stdout/stderr、Evidence JSON、组合 SHA256、portable paths、Artifact hashes、Command/Evidence DB、Audit DB/`audit.log` 和 Case linkage；Command handler executed once。 |
| Durable recovery | deterministic pass / real kill pending | 8 个 cut-point contract 有 deterministic coverage；Cut 5+8 使用两次真实 `AgentRuntimeProcess`、fake stdio child、`thread/resume` 和 old-call exact replay。真实 pinned-runtime kill 与 Windows Command 启动后 kill 尚未完成。 |
| Claim Gate | pass | Claim focused `39 passed`；fresh Task 6 probe 为 7 model requests / 3 durable ToolCalls，Claim Evidence Gate、Audit mirror、store-backed adapter 和 narrative boundary 全部通过。 |
| Portable / launcher | pass | `logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt` 12/12 required markers、完整进程观测和 cleanup 通过；fresh strict sidecar verifier 通过。 |
| Package integrity | pass | ZIP SHA256 重新计算与 sidecar 一致：`43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73`；大小 `157776637` bytes；strict manifest `4871` entries，missing/mismatch/unexpected 为 `0/0/0`。 |
| Performance | accepted for prototype | cold start `1508 -> 2598 ms`；launcher peak WS `132530176 -> 140656640` bytes；runtime probe peak `227229696` bytes；portable tree `169168604 -> 441574251` bytes。增量明显，但不触发当前 prototype kill criterion。 |
| License / rollback | pass | Sidecar 精确携带 Apache-2.0 `LICENSE` 与 upstream `NOTICE`；回退分支 `codex/task6-durable-coordinator-snapshot@b4a09fd347742be686d08a1cbe28166e14e69985` 存在且不是当前分支祖先。 |

Task 8 fresh verification：

```text
pinned_source_audit=pass
task8_focused_regression=219 passed, 1 warning
backend_full_regression=1206 passed, 1 warning
portable_sidecar_strict_verifier=pass
archive_sha256_matches=True
docs_governance=pass
python_compileall=pass
rollback_snapshot_present=True
```

其中唯一 warning 是既有 FastAPI / Starlette `httpx` deprecation warning，不是本 Spike 功能失败。

## 4. Crash / Recovery Matrix

| Cut | Contract result | Evidence level | Production migration Gate |
|---|---|---|---|
| 1. ToolCall 发出前 crash | pass | deterministic Projector/process contract | 迁移回归保留 |
| 2. ToolCall 持久化后、执行前 crash | pass | Store fault injection | 迁移回归保留 |
| 3. Command 已启动、结果未知 | partial by design | running-boundary fault injection；不是子进程启动后真实 kill | 默认切换前补真实 kill |
| 4. Command/Evidence 完成、Tool result 未返回 | pass | durable chain reconciliation；不重跑 Command | 迁移回归保留 |
| 5. Tool result 已收到、conversation 未 flush | pass | 两次真实 `AgentRuntimeProcess` abstraction restart + exact replay | 默认切换前补 pinned-runtime kill |
| 6. narrative 已生成、Artifact 未完成 | pass | pending checkpoint / atomic finalize fault injection | 迁移回归保留 |
| 7. Artifact 已写、Audit/finalize 失败 | pass | validate-and-adopt + Audit mirror repair | 迁移回归保留 |
| 8. Backend 重启后遇到旧 ToolCall | pass | `thread/resume` + completed exact replay | 迁移回归保留 |

本矩阵允许进入 migration design，但不允许写成“8/8 真实 crash/resume 已验证”。

## 5. Full-Access Command Residual Risk Disposition

**Disposition: accepted only inside Initial Full-Access Prototype; blocked for commercial/default production claims.**

已经成立的边界：

- Codex-derived runtime 没有直接 host execution Tool；
- Windows Command 必须经过 TraceUSB Command Executor；
- Command child environment 排除 `MiniMax_API_KEY` 与 `TRACEUSB_MCP_*`；
- launcher 不继承宿主 Codex/OpenAI/Anthropic/MCP state；
- release 不携带 `auth.json`、`local.env`、session、cache 或 credential state；
- known exact secret 不进入 model-visible outcome、durable state、Artifact 或 probe evidence。

仍然存在且本 Spike 无法诚实消除的风险：AI 可以通过任意 Full-Access Command 主动读取其他系统 secret，对其编码或变换，写到 `TRACEUSB_HOME` 外部路径，或者通过网络外传。Exact-value scrub 无法识别蓄意变换后的值。

当前 `docs/design/16_CONFIRMED_DECISIONS.md` 明确要求 Initial Full-Access Prototype 不增加命令白名单、默认脱敏或审批阻断。因此 Task 8 对该风险作有限接受：仅用于授权现场、受控操作员和原型验证。该接受不适用于不可信 prompt、互联网暴露服务、无人值守客户环境或正式商业发布。

Productionization 阶段必须另行设计 egress policy、secret source isolation、approval/redaction 和命令风险控制；这些安全减法不在本 Task 提前实现。

## 6. Migration Entry Gates

GO 后必须另写 production migration design/plan，并至少满足：

1. 正式 `/api/agent/chat` 迁移保持 TraceUSB InvestigationRun/ToolCall/Evidence/Audit/Claim single-writer。
2. 迁移期间旧路径仍可回退；不得同时维护两个默认 Agent Loop。
3. 在默认切换前完成 live MiniMax text + ToolCall + Tool result continuation、timeout/error/cancellation 验证。
4. 在默认切换前完成真实 pinned-runtime kill、Windows Command 启动后 kill 和不重复执行验证。
5. 将 verified Claim adapter 接入 Report/Graph confirmed consumption；raw narrative 和 raw projection 继续禁止进入 confirmed surface。
6. 重新执行 focused/full regression、frontend build、portable build、relocation、真实 packaged launcher、strict manifest/component 和 secret Gate。
7. 真实 SSD / cross-host 仍作为外部 release Gate，不作为本次架构选择的虚假前置证据。

## 7. Rollback

若 migration design 发现无法满足 single-writer、Evidence Gate、completed replay、live MiniMax Tool continuation 或真实 kill recovery，则停止迁移并回到：

```text
codex/task6-durable-coordinator-snapshot
b4a09fd347742be686d08a1cbe28166e14e69985
```

不得删除本 Spike evidence；它继续作为架构决策和失败复盘记录。

## 8. Final Acceptance

- [x] Pinned source 可重复审计和构建。
- [x] Runtime 不依赖闭源 Codex App/Cloud/SDK/Auth。
- [x] MiniMax protocol translation 有 golden evidence。
- [x] Runtime 无直接主机副作用 Tool。
- [x] Case context 只由服务端绑定。
- [x] Command Evidence/Audit/Artifact 完整。
- [x] completed ToolCall 不重复。
- [x] write/command `outcome_unknown` 不自动重放。
- [x] final narrative 不能产生 confirmed fact。
- [x] Runtime state 与 release payload 隔离。
- [x] Sidecar、license、relocation 和真实 launcher smoke 通过。
- [x] Go/No-Go 有明确本地 evidence，不依赖聊天结论。

最终结果：**GO to a separate production migration design/plan; NO claim of production migration or commercial release completion.**
