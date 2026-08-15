# TraceUSB Codex Runtime Production Migration Implementation Plan

**Goal:** 在不越过 live/kill Gate 的前提下，把正式 Agent API 从 concrete fixed Planner 迁移到可回滚的 application facade，再依次落地 per-Run Runtime host、真实恢复验证、verified Claim surfaces 和默认切换。

**Architecture:** `AgentChatApplicationService` 是唯一 API application entry；Codex Runtime backend 以单机 1 active Turn、per-Run sidecar/Gateway/MCP/Projector 运行；TraceUSB durable Store 是唯一真源。详细约束见 `docs/superpowers/specs/2026-07-18-traceusb-codex-runtime-production-migration-design.md`。

## Global Gates

- 不自动 fallback，不同时维护两个默认 Agent Loop。
- 默认切换前完成 live MiniMax、真实 runtime/Command kill、Report/Graph verified Claim consumption。
- 所有新写入保持 single-writer、Evidence/Audit/SHA256 和 portable path。
- 每个任务完成后更新 `docs/dev/TASK_PROGRESS.md`；超过 1 KB 清理最早约一半完整记录。
- 真实 SSD/cross-host 只接受外部实测 evidence。

## Task 1: Agent Chat Application Facade

**Status:** completed

**Files:**

- Create `backend/app/application/agent_chat.py`
- Modify `backend/app/api/agent.py`
- Create `backend/tests/test_agent_chat_application.py`
- Modify `backend/tests/test_api_agent.py`

**Steps:**

1. 定义 `AgentChatMode`、async `AgentChatBackendPort`、`AgentChatApplicationService`、configuration/unavailable errors。
2. `LegacyDeterministicAgentChatBackend` lazy-load 现有 coordinator；`CodexRuntimeUnavailableBackend` 明确 503 语义。
3. 从 `TRACEUSB_AGENT_BACKEND` 解析封闭模式，默认 `legacy_deterministic`。
4. API 只调用 facade，未知/未装配 backend 返回 secret-safe 503。
5. 测试 exactly-once selection、unknown fail closed、codex unavailable 不调用 legacy、legacy API contract 不变。

**Acceptance:**

- 默认 API 现有 contract 全过。
- 未选择 Runtime 时不 import/init Runtime process/MCP/Gateway。
- 任何失败路径不执行第二 backend，不产生案件副作用。

**Evidence:** focused `15 passed, 1 warning`；backend full `1213 passed, 1 warning`；docs governance、compileall、diff check 通过；commit `b42ff76`。

## Task 2: Runtime Gateway ASGI Adapter

**Status:** completed

**Files (candidate):**

- Create `backend/app/api/internal_agent_gateway.py`
- Modify `backend/app/services/codex_minimax_gateway.py`
- Create `backend/tests/test_internal_agent_gateway.py`

**Acceptance:** loopback-only、strict Responses contract、SSE cancellation、429/503/timeout safe mapping、MiniMax key exact-value scan 无泄漏。

**Evidence:** Gateway/Runtime adjacency `152 passed, 1 warning`；真实 MiniMax direct Gateway text→ToolCall→Tool result continuation 通过；live 暴露的 Anthropic `ping` 已补 contract，Gateway focused `32 passed`。docs governance、compileall、diff check 通过。

## Task 3: Per-Run Host And Composition Root

**Status:** completed as unregistered preview

**Files (candidate):**

- Create `backend/app/services/agent_runtime_host.py`
- Create `backend/app/services/agent_runtime_config.py`
- Create `backend/app/services/codex_runtime_agent_chat.py`
- Create `backend/app/services/agent_chat_response.py`
- Modify `backend/app/application/agent_chat.py`
- Add focused host/coordinator/API tests

**Steps:**

1. 单机 active Turn gate。
2. OS random loopback ports；per-Run state root/config materialization（component SHA256、portable Case path、capability env header、listener/process reverse cleanup 已完成）。
3. 成套创建 Store/lease/Projector/Session/Bridge/Gateway/sidecar。
4. 唯一 event consumer 与 terminal cleanup。
5. 只从 durable finalized state 映射 API v1 additive response。

**Current evidence:** component/config、loopback host、composition root、唯一 event pump、新 Thread/Turn driver、durable response mapper 和 `CodexRuntimeAgentChatBackend` 已完成；backend focused `28 passed, 1 warning`，backend full `1252 passed, 1 warning`。backend 故意不注册，正式 `codex_runtime` 选择继续返回 503。

## Task 4: Live MiniMax And Real Crash Gates

**Status:** completed for blocking Gate；natural provider 429/503 observational

**Acceptance matrix:** live text/Tool continuation、429/503/timeout/cancel、Gateway/MCP/backend/runtime 独立 crash、真实 pinned-runtime kill、Windows Command child kill、Job Object cleanup、resume manifest、completed replay、finalize/Audit idempotency、最长同步 Turn budget。

**Current evidence:** direct Gateway live text、ToolCall、Tool result continuation 与 client cancellation 已通过；真实 pinned sidecar 已完成 `runtime→Gateway→live MiniMax→MCP→durable Store→terminal Artifact/Audit→API mapper` 全链和 exactly-once Command→Evidence→verified Claim→Graph/Report。actual endpoint timeout、受控 network failure、Gateway/MCP/backend/runtime/Command kill、Job Object cleanup、startup recovery、completed replay、finalize/Audit idempotency 与 async 15/30min budget 均有对应 Gate。429/503 exact safe mapping 由 deterministic transport tests 阻断验证；自然 provider 429/503 因无安全可控 fault mechanism 改为 observational，禁止洪泛制造。

## Task 5: Verified Claim → Report

**Status:** completed

`reports.py` 只通过 `report_confirmed_inputs()` 增量消费 verified Claim。覆盖 cross-Case/cross-Run、unverified、narrative pollution、Evidence 失效和 deterministic rendering。

**Evidence:** Markdown/DOCX/PDF 共用 report model 已接入 opaque `VerifiedClaimProjection`；Final Report 默认从当前 Case durable ToolCalls 自动发现有效 Claims，每次渲染重新验证 authority。raw projection、伪 wrapper、cross-home Claim 和 Evidence mutation 均 fail closed。

## Task 6: Verified Claim → Graph

**Status:** completed

`case_graph.py` 只通过 `graph_confirmed_inputs()` 幂等投影。覆盖 duplicate projection、edge reconciliation、Evidence/Audit refs 与 portable recovery。

**Evidence:** deterministic Claim/Evidence nodes、support edges、Graph Audit 与 invalidation Audit 已实现；duplicate exact replay、缺 edge/Audit DB/mirror repair、Evidence mutation 撤销、same-Case cross-Run、cross-Case rejection、portable relocation 通过。Runtime backend 在 Turn 完成后、response mapper 前自动 reconciliation，失败 fail closed。Graph/Runtime/Report 邻接 `105 passed, 1 warning`。

## Task 7: Default Switch And UI Runtime Observability

**Status:** completed；default=`codex_runtime`

把部署默认改为 `codex_runtime`；UI additive 展示 Run/Thread/Turn、terminal status、Tool trace、truncation 和 artifact link。若同步 HTTP 实测不满足最长 Turn budget，先增加 async Run + SSE/polling。

### Task 7B: Runtime UI observability

**Status:** completed

Frontend 已区分 legacy synchronous result 与 Runtime `202 accepted`，按 `retry_after_ms` 轮询 durable Run；展示 Run/Thread/Turn、terminal status、Tool trace、Evidence/Artifact、terminal artifact 和 truncation metadata。Case 切换/卸载阻止 stale update；刷新通过 per-Case active Run ID 恢复查询；polling 失败保留 Run ID 并允许重新查询。关闭页面不自动 cancel，operator cancel endpoint 仍 deferred。

**Evidence:** UI-state `104/104`、frontend build pass；真实浏览器从 `planning`、`running` 到 `completed / terminal=true`，显示 exactly-once PowerShell Command、Evidence ID、stdout/stderr/evidence artifacts、terminal artifact 和 `TRACEUSB_UI_TERMINAL_OK`。Legacy 同步 turn 仍正常；Artifact Viewer 以 `rel_path + file` 实际读取 Turn JSON、SHA256 与 portable path，browser console 0 error/warning。默认仍为 `legacy_deterministic`。

### Task 7C: Portable backend selection pass-through

**Status:** completed；default value unchanged

Launcher host environment allowlist 透传 `TRACEUSB_AGENT_BACKEND`，使便携启动路径能显式选择 `codex_runtime`，也为未来默认切换后的 `legacy_deterministic` 部署回滚保留同一入口。枚举校验和 strict no-fallback 仍只由 application facade 决定；未知值不会被 Launcher 静默改写。Focused launcher/facade/API tests：`68 passed, 1 warning`。

### Task 7D: Default backend switch

**Status:** completed

部署默认改为 `codex_runtime`；`TRACEUSB_AGENT_BACKEND=legacy_deterministic` 保留为 Launcher allowlisted、restart-scoped rollback。API/Frontend 不增加 per-request switch，不自动 fallback。新增严格只读 Runtime health service/CLI，跨 Case 汇总 status/error、active/owned/expired owner 与最近 Run；`--require-no-active` 用作切换/回滚 Gate。默认路径 live probe 在未设置 backend 环境变量时完成 HTTP 202→`planning/running`→`completed`、Command exactly-once 与 terminal Artifact SHA256，随后 health 为 0 active/owned、`switch_safe=true`。Focused default/health `71 passed, 1 warning`；backend full `1282 passed, 1 warning`；frontend UI-state `104/104`、build、docs/compile/diff/secret Gates 通过。Evidence：`logs/architecture_spikes/default-runtime-http.json`。

### Task 7A: Async Run + Polling Budget Gate

**Status:** completed

POST 原子 create+claim 后注册 background task并返回 202；GET 只读 durable status；Runtime `/chat` 返回同一 202 wrapper。实现 per-stage deadline + 15min soft/30min hard budget、startup expired-owner recovery、compressed-time tests 与一次 live HTTP long-Command polling probe。Polling 完成前不做 SSE；operator cancel schema 分开推进。

**Evidence:** atomic reservation、task registration/startup failure disposition、read-only polling、startup expired-owner recovery 和 compressed-time soft/hard budget tests 已通过。真实独立 Uvicorn + pinned Runtime + live MiniMax 使用 4 秒 PowerShell Command，`POST 202` 后 polling 观察到 `planning/running` 并最终 `completed`；Command durable exactly-once、marker 与 terminal Artifact SHA256 均通过。两次 fresh backend full regression 均为 `1279 passed, 1 warning`；compileall、docs governance 与 diff check 通过。Evidence：`logs/architecture_spikes/async-runtime-http.json`。默认仍为 `legacy_deterministic`；SSE/cancel schema 仍 deferred。

## Task 8: Portable/Release Reverification

**Status:** completed

执行 focused/full backend、frontend、portable、relocation、真实 launcher、strict manifest/component/license、secret scan。真实 SSD/cross-host 单列外部 Gate。

**Evidence:** focused `120 passed`；backend full `1287 passed, 1 warning`；frontend UI-state `104 passed` 与 build pass。默认 Runtime broad smoke、short-root relocation、真实 packaged launcher/sidecar、strict manifest/component/license、docs/compile/parser/diff/secret Gates 全部通过。Release ZIP SHA256 为 `f7d1f3e883b6e2851482150e59f6ae9d7f477f00bf8aab9ca20912c11ac95564`；final checkpoint `logs/release_checkpoints/m5-default-runtime/final/20260722T053118Z/checkpoint.json` 为 `release_candidate`，post-checkpoint media final provenance pass。真实 SSD/cross-host 未声明完成。

## Task 9: Legacy Cleanup

**Status:** blocked by successful field-validation window

在约定真实试点次数完成且无 P0 defect 后，删除 per-request legacy selection 和 fixed Planner 默认入口；保留 Git branch/version rollback，不长期维护双通用 Loop。

## Current Resume Point

Task 3 preview、Task 5–6 confirmed surfaces、Task 4 blocking live/crash Gate、Task 7A async polling、Task 7B Runtime UI、Task 7C Launcher selection、Task 7D default=`codex_runtime` 与 Task 8/M5 portable release 均已完成。自然 provider 429/503 为 observational，不靠洪泛伪造。下一步等待真实 field-validation window；M6 前不删除 legacy rollback backend。
