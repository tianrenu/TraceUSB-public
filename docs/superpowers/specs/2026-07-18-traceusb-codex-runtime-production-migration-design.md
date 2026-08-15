# TraceUSB Codex Runtime Production Migration 设计

## 1. 文档状态

本文档是 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md` 作出 **GO** 后的正式生产迁移设计。它选择 production migration 的 ownership、兼容、Gate 和回滚边界；不表示正式 `/api/agent/chat`、live MiniMax、真实 process-kill、Claim→Report/Graph 或产品 release 已完成。

统一术语为 `Codex CLI-derived Agent Runtime`。本项目只使用 pinned `openai/codex` 开源源码构建的 `traceusb-agent-runtime.exe`，不接入闭源 Codex App、Codex Cloud、ChatGPT 登录、个人 `auth.json` 或 Python Codex SDK。

## 2. 目标与不变量

目标是把正式 AI Console 从固定 deterministic Planner 迁移为：

```text
User
  -> /api/agent/chat
  -> AgentChatApplicationService
  -> CodexRuntimeAgentChatBackend
  -> InvestigationRun + owner lease
  -> per-Run Gateway/MCP/sidecar
  -> RuntimeEventProjector
  -> ToolCall -> Evidence/Audit -> verified Claim
  -> Report/Graph confirmed surfaces
```

迁移必须保留：

- Case/Evidence/Audit/SHA256 与绝对/相对 portable path 双记录。
- TraceUSB 是 InvestigationRun、ToolCall、Command、Evidence、Audit、Claim 的 single writer。
- confirmed fact 只能来自 verified Claim；raw narrative 永远是 advisory。
- 任意 Windows Command 只能经过 TraceUSB Command Executor；单 Run 最多 10 个领域 Tool steps。
- Initial Full-Access Prototype 不新增命令白名单、默认脱敏或审批阻断。
- live MiniMax、真实 runtime/Command kill 未通过前，不切换正式默认 backend。
- simulated media 不得表述为真实 SSD/cross-host evidence。

## 3. 当前基线

正式 `POST /api/agent/chat` 仍直接调用 `run_agent_chat_turn()`。该实现生成固定 plan，返回 `planner.mode=deterministic_phase1`、`calls_llm=false`、`executes_commands=false`。

Spike 已验证 pinned source/build、stdio protocol、Responses→MiniMax translation、MCP Bridge、Projector、durable recovery、Claim Gate 和 portable sidecar；缺失项以 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md` 为准。

## 4. Application Facade 与 backend selection

`/api/agent/chat` 只依赖 `AgentChatApplicationService`，不得在 API 层写 backend 分支。Facade 维护封闭模式：

- `legacy_deterministic`：包装现有 `run_agent_chat_turn()`，迁移初期默认。
- `codex_runtime`：由后续 production backend 实现；未装配时返回 HTTP 503。

选择来自部署配置 `TRACEUSB_AGENT_BACKEND`，不允许单次请求任意切 backend。未知模式或未装配 backend fail closed；同一请求中绝不尝试第二 backend。

禁止自动 fallback。Runtime 失败时可能已经执行 Command；自动调用 legacy 会造成双写或重复副作用。回滚只能由部署配置显式执行。

## 5. Runtime ownership

### 5.1 初始并发上限

首个 production 版本限制为 **单机最多 1 个 active Codex Runtime Turn**。这是资源与隔离策略，不是命令审批：Task 7 观测到单 sidecar peak working set 约 227 MB，当前 Bridge 又绑定单 Projector。第二个 Turn 返回 conflict/unavailable，不排队、不启动另一 sidecar。

只有在多 Run 资源、port allocation、Projector routing、Job Object 和 cleanup evidence 完成后，才允许提高上限。

### 5.2 per-Run host

每个 active InvestigationRun 独占：

- owner lease 与 runtime instance ID；
- random loopback-only Gateway port 和 MCP port；
- `cases/<case_id>/ai/runtime/<run_id>/codex-home/` state root 与物化后的 `config.toml`；
- MCP Session Registry、Capability、Tool Registry、Projector 和 Bridge；
- `AgentRuntimeProcess` 与 Windows Job Object。

端口由 OS ephemeral bind 分配，不从 Run ID 推导。非秘密端口写入该 Run 独占 `CODEX_HOME/config.toml`；Capability 只经进程环境传递，不写配置、Artifact、Audit 或日志。listener 任一启动失败时，Turn fail closed，清理已经启动的 listener/process，不排队重试。

Turn terminal 后按 sidecar→listener→capability/state-handle 的顺序清理。backend 异常退出时 Windows Job Object 的 kill-on-close 必须清除 sidecar/process tree；真实证据在默认切换 Gate 中完成。

## 6. Gateway 与 MCP 边界

Gateway 只监听 loopback，只实现 pinned runtime 需要的 `/v1/responses` streaming adapter。它要求 `X-TraceUSB-Gateway-Capability` 与 `X-TraceUSB-Runtime-Instance` 双绑定；前者通过 model provider `env_http_headers` 从独立进程环境注入，不写入 `config.toml`。Gateway 读取 `MiniMax_API_KEY`，但 key 不进入 sidecar environment、model-visible input、错误、日志或 durable state。

MCP listener 只监听 loopback，并要求 Bearer Capability、runtime instance header 和精确 protocol version。Model-visible Tool 只包括：

- `case_status_read`
- `windows_command_execute`
- `claim_propose`
- pinned runtime 必需的三个 resource bookkeeping tools

Case ID、Run ID、path、cwd 与 capability 继续由服务端绑定。Bridge、Projector、Store 和 Tool Registry 必须共享同一个 canonical `TRACEUSB_HOME`。

## 7. Run/Turn lifecycle

1. 校验 Case 和单机 active Turn 上限。
2. 创建或恢复 durable `InvestigationRun`，获得 owner lease。
3. 创建 per-Run host、MCP grant、Projector 与 sidecar。
4. 新 Run 执行 `thread/start`；恢复 Run 从 durable thread ID 执行 `thread/resume`。
5. 启动 Turn，唯一 event consumer 把所有 Runtime event 投影到 Store。
6. MCP ToolCall 由 Projector 建立 correlation，Bridge 执行 Tool，completed outcome exact replay。
7. `TurnCompleted` 触发 terminal artifact atomic finalize 与 Audit mirror。
8. 清理 process/listener/capability；保留案件内 durable Artifact/Evidence/Audit。
9. process-local background task 完成清理和 confirmed surface reconciliation 后，Application backend 才把该 durable Run 暴露为 `terminal=true`，并只从 finalized Run/terminal artifact 重建 API response；清理期间 polling 继续返回 `terminal=false + retry_after_ms`。

HTTP disconnect、operator cancel、Gateway timeout、MCP failure、runtime exit 和 backend crash 必须映射到明确 terminal/interrupted 状态。Command 已启动但结果未知时写 `outcome_unknown`，不得自动重放。completed ToolCall 不得重复执行。

## 8. 对话与恢复真源

`conversation_context` 保留在 API v1 以兼容现有前端，但 `codex_runtime` 不把它用于 Thread recovery、base instructions 或 confirmed state。恢复只使用 durable InvestigationRun、thread/turn correlation、CaseSnapshot、Evidence、ToolOutcome、Claim 和 terminal artifacts。

前端历史展示后续从案件内 terminal artifacts 重建。Legacy backend 可继续记录 `conversation_context_count`，但该字段不升级为权威状态。

## 9. `traceusb.agent_chat.v1` 兼容契约

迁移期间保持 API top-level `schema_version=traceusb.agent_chat.v1`，旧字段不删除、不改义。Codex Runtime 只增加 optional：

```json
{
  "runtime_context": {
    "run_id": "...",
    "thread_id": "...",
    "turn_id": "...",
    "status": "completed"
  },
  "terminal_artifact": {
    "abs_path": "...",
    "rel_path": "...",
    "sha256": "..."
  },
  "truncated_counts": {
    "tool_calls": 0
  }
}
```

Legacy response 必须逐字段保持现状且不增加上述字段。Runtime response 的 `plan[]` 和 `tool_calls[]` 从 durable aggregate/terminal artifact 映射；bounded API 超限时截断并写 `truncated_counts`，完整记录仍以 terminal artifact 为准。不得从 in-memory narrative 拼装终局响应，也不得重复写 turn artifact 或 finalize Audit。

## 10. Claim → Report/Graph

默认 backend 切换前完成两个独立切片：

1. Report 通过 `report_confirmed_inputs()` 只读消费 verified Claim；未验证 Claim 和 narrative 不进入 confirmed section。
2. Graph 通过 `graph_confirmed_inputs()` 幂等写 confirmed projection；必须覆盖 cross-Case、cross-Run、重复投影、Evidence 失效和 Audit repair。

顺序为 Report 先、Graph 后，因为 Report 是 deterministic read surface，Graph 是持久 confirmed surface。两者都通过后才允许默认切换。

## 10.1 Async Agent Run / Polling（2026-07-21）

10 个 Tool steps 与现有 1800 秒整 Turn timeout 无法形成可证明的最长同步 HTTP 闭环。默认切换前增加 additive async Run API；Runtime UI 使用 polling，SSE 延后。

- `POST /api/agent/runs` 在快速 operation 中 durable create Run、claim owner、注册 background task，返回 `202 + run_id + poll_url`；task 注册/启动失败必须 durable interrupt。
- `GET /api/agent/runs/{run_id}` 只读 durable Store/terminal artifact，active response 提供 `retry_after_ms`；即使 durable status 已 terminal，只要当前 process 的 background task 仍在清理 host 或投影 confirmed surface，就继续返回 `terminal=false`，避免导出/relocation 与 runtime 文件变更竞态。
- Runtime 模式 `/api/agent/chat` 成为 async-aware 202 wrapper；legacy 同步 contract 不变。
- 预算采用 per-stage deadline、15 分钟 cumulative soft stop 与 30 分钟 hard ceiling；不用单一 3300 秒常量。
- backend startup 回收 expired owners；completed ToolCall 不重放，unknown Command 不自动重跑。

验收使用 compressed-time deterministic contract，加一次真实长 Command 的 HTTP 202→polling→terminal probe；不执行 10×180 秒 sleep。operator cancel schema 与 SSE 另做 additive slice。

## 11. Rollout Gate

### M0 Facade

新增 application facade、封闭 selection 和 strict no-fallback。默认仍 legacy；`codex_runtime` 未装配返回 503。

### M1 Production Host Preview

实现 Gateway ASGI adapter、per-Run loopback host、composition root、Coordinator 和 durable response mapper。仅用于测试/preview；正式默认仍 legacy。

### M2 Live/Crash And Async Budget Gate

必须获得：

- live MiniMax text、ToolCall、Tool result continuation；429/503、timeout、network error、cancel。
- Gateway、MCP listener、backend、pinned runtime 各自 crash/restart matrix。
- Windows Command child 启动后 kill、Job Object cleanup、`outcome_unknown`/cancel disposition。
- completed ToolCall 不重复、terminal finalize 幂等、Audit 不重复。
- `thread/resume` 后 manifest/capability 与 start path 一致。
- 同步 HTTP 最长 Turn 实测；若无法支撑产品预算，默认切换前增加 additive async Run + SSE/polling 接口。
- 当前已选择 additive async Run + polling 作为 Runtime UI 主路径；完成 10.1 的 deterministic/live Gate。

2026-07-22 Gate 解释更新：429/503 的 exact status、retry/error 和 secret-safe mapping 必须继续由 deterministic transport contract 阻断验证；真实 MiniMax success/Tool continuation、actual endpoint timeout 和受控 network failure 继续作为 live blocking evidence。MiniMax 未提供安全可控的 429/503 fault mechanism，禁止用请求洪泛或故意消耗额度制造错误；自然发生的真实 provider 429/503 改为 observational evidence，不再无限期阻塞 Initial Full-Access Prototype 的 M4。该重分类不降低 no-fallback、durable interrupted state、exactly-once 或 secret boundary。

### M3 Confirmed Surfaces

Report adapter 通过后再做 Graph adapter；两者都不得消费 raw narrative。

### M4 Default Switch

只有 M1–M3 全过才把部署默认改为 `codex_runtime`。切换前必须用严格只读 Runtime health Gate 确认没有 active/owned Run；失败返回 Runtime error，不自动 fallback。`TRACEUSB_AGENT_BACKEND=legacy_deterministic` 是部署/启动级 rollback，不是 per-request 选择；Launcher 必须透传该 allowlisted 环境变量，修改后重启 backend 生效，无需 rebuild。健康与回滚规则见 `docs/operator/RUNTIME_BACKEND_ROLLBACK.md`。

### M5 Portable/Release

执行 focused/full backend、frontend build、portable build、relocation、真实 packaged launcher、strict manifest/component/license 与 secret scan。M5 验证 `codex_runtime` 默认产品路径，但不删除 legacy rollback backend。真实 SSD/cross-host 仍是外部 release Gate。

### M6 Legacy Cleanup

默认切换后最多保留一个明确的现场验证窗口；窗口以真实试点次数而不是日历天数决定。达到约定试点证据且无 P0 defect 后，删除 per-request legacy selection 和固定 Planner 默认入口；rollback 保留为版本/分支级恢复，不长期维护双 Loop。

## 12. 回滚

默认切换前可通过部署配置显式选择 `legacy_deterministic`。默认切换后，回滚步骤是：停止接收新 Turn、等待或明确 interrupt active Turn、确认 durable terminal/interrupted 状态、切换配置并重启。

默认切换后的部署级回滚使用 `TRACEUSB_AGENT_BACKEND=legacy_deterministic` 并重启 Launcher/backend；API 与 Frontend 不提供单请求 backend switch。已完成或 interrupted 的 Runtime artifact、Evidence、Audit 和 Claim 按原 schema 保留，不删除、不改写、不伪装为 legacy artifact；legacy 只负责后续新 Turn。恢复 `codex_runtime` 前重新确认无 active Run 并重跑对应 focused/live Gate。

若 single-writer、Evidence Gate、completed replay、live continuation 或真实 kill Gate 无法满足，停止迁移并回到：

```text
codex/task6-durable-coordinator-snapshot
b4a09fd347742be686d08a1cbe28166e14e69985
```

Spike evidence 不删除。

## 13. Claude 事后审查与 Codex 判断

2026-07-18 使用同项目 Claude session 完成事后反方审查。

接受：

- 明确定义 application facade，不把分支放在 API 层。
- 初始限制单机 1 个 active Runtime Turn。
- API v1 使用 additive `runtime_context`/`terminal_artifact`。
- Runtime 不使用前端 `conversation_context` 作为恢复真源。
- M2 增加 MiniMax error、cancel 与 Gateway/MCP/backend/runtime 独立 crash matrix。
- Claim surfaces 前移到默认切换前，Report 先于 Graph。

拒绝或修正：

- 未装配 Runtime 使用 HTTP 503，而不是 501；这是暂时不可用的已知 backend，不是未知 HTTP capability。
- 端口不通过新增环境变量传给 runtime；沿用现有 per-Run `CODEX_HOME/config.toml` 模板物化。Capability 仍只经环境传递。
- 不按 Claude 建议固定“2 周至 1 月”清理窗口；便携现场工具缺少持续在线流量，应以明确试点次数和 P0 defect 证据决定。
- 不在 M2 人为规定“10×60 秒 sleep”作为唯一验收；先测实际产品最长 Turn budget，触发条件不满足时再引入 async API。

暂缓：

- shared sidecar/capability multiplexer。当前 Bridge 是单 Projector，且 Spike 已接受冷启动性能；只有单机一并发成为真实瓶颈后才重新评估。

## 14. 非生产声明

Full-Access Command 仍可主动读取、变换系统 secret、外写或网络外传。Exact-value scrub 不能消除该风险。本迁移只服务于授权、受控 Initial Full-Access Prototype，不构成 commercial/default production 安全声明。
