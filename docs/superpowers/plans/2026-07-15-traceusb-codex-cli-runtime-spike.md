# TraceUSB Codex CLI-derived Agent Runtime Architecture Spike Implementation Plan

> 本计划不依赖已卸载的 superpowers plugin。`docs/superpowers/` 仅沿用仓库既有 spec/plan 归档路径。Codex 按任务顺序执行，每个任务独立测试、独立提交，不并行修改共享核心文件。

**Goal:** 在不替换正式 `/api/agent/chat`、不破坏 Case/Evidence/Audit/portable 不变量的前提下，验证从 pinned `openai/codex` 源码构建 `traceusb-agent-runtime.exe` 的协议、工具、恢复和便携可行性，并形成可审计的 Go/No-Go 结论。

**Architecture:** Codex CLI-derived runtime 负责 conversation/Agent Loop；TraceUSB 通过 stable stdio JSONL 管理 runtime，通过 stable MCP 暴露 typed domain tools，并作为 InvestigationRun/ToolCall/Evidence/Audit 的 single writer。MiniMax 先经 Responses-to-Anthropic gateway 验证。Task 6 自研 Coordinator 只保留在独立 snapshot branch 作为回退。

**Baseline:**

```text
implementation branch: codex/codex-cli-runtime-spike
phase1 baseline: d6edd741950a99c64690f3e914838c05d9d5fdcc
task6 snapshot branch: codex/task6-durable-coordinator-snapshot
task6 snapshot commit: b4a09fd
pinned codex source: b24aa20107f365a1d0f06de9e0b28df5c516c7dd
```

## Global Constraints

- 统一使用 `Codex CLI-derived Agent Runtime` 术语。
- 不接入闭源 Codex App、Codex Cloud、ChatGPT 登录、个人 `auth.json` 或 Python Codex SDK。
- 不把 OpenAI 云模型改成默认依赖；默认模型仍为 MiniMax-M3。
- 不增加 Windows command 白名单、默认脱敏、危险命令阻断或审批 gate。
- 任意 Windows command 必须经过 TraceUSB Command Executor。
- confirmed fact 必须经过 TraceUSB Evidence Gate。
- Model-visible Tool schema 不包含 `case_id`。
- 单个 Run 最多执行 10 个领域 Tool steps。
- Spike 不修改正式 Agent API 行为，除非最终 Go 决策后另写迁移计划。
- Spike 输出和 fixture 不得包含系统密钥、credential、token、完整环境变量或真实客户数据。
- 所有 runtime/build 输出进入 `build/`、`logs/architecture_spikes/` 或 ignored staging，不提交二进制和运行时 session。
- 真实 SSD/cross-host、signing、通用 Outbox 和完整 Process Supervisor 继续保持 deferred。

## Task 0: Freeze Current Task 6 Snapshot

**Status:** completed

**Evidence:**

```text
branch: codex/task6-durable-coordinator-snapshot
commit: b4a09fd
focused verification: 234 passed, 1 warning
git diff --check: pass
```

**Acceptance:**

- [x] 10 个 Task 6 文件已提交到独立 snapshot branch。
- [x] `codex/phase1-durable-investigation-run` 恢复到 clean `d6edd74`。
- [x] Snapshot commit 明确标记为 WIP，不伪装成最终架构。

---

## Task 1: Pinned Codex Source Lock And Capability Audit

**Files:**

- Create: `runtime/agent/codex-source.lock.json`
- Create: `scripts/audit_codex_runtime_source.ps1`
- Create: `backend/tests/test_codex_runtime_source_audit.py`
- Create: `docs/dev/CODEX_RUNTIME_SOURCE_AUDIT.md`

### Step 1: Write source-lock contract tests

测试必须断言：

- repository 是官方 `openai/codex`。
- commit 是完整 40 位 SHA。
- license 标记为 Apache-2.0。
- source lock 不包含 token、credential 或本机临时路径。
- audit script 支持显式 `-SourceDir`，测试不自动联网。

Run:

```powershell
Push-Location backend
python -m pytest tests/test_codex_runtime_source_audit.py -q
Pop-Location
```

Expected: RED，因为 lock、script 和 audit doc 尚不存在。

### Step 2: Implement machine-readable source lock

最小字段：

```json
{
  "schema_version": "traceusb.codex_source_lock.v1",
  "repository": "https://github.com/openai/codex",
  "commit": "b24aa20107f365a1d0f06de9e0b28df5c516c7dd",
  "license": "Apache-2.0",
  "build_component": "traceusb-agent-runtime"
}
```

### Step 3: Implement read-only source audit

`audit_codex_runtime_source.ps1` 读取显式 source directory，验证并输出 bounded markers：

```text
codex_source_commit_matches=True
codex_license_apache_2=True
codex_wire_api_responses_only=True
codex_stdio_jsonl_documented=True
codex_websocket_experimental=True
codex_dynamic_tools_experimental=True
codex_mcp_client_present=True
codex_shell_tool_disable_present=True
codex_unified_exec_feature_present=True
codex_thread_rollout_present=True
codex_state_db_present=True
```

脚本不得修改 upstream source，不得读取凭证文件，不得打印环境变量。

### Step 4: Produce repository-local audit document

`CODEX_RUNTIME_SOURCE_AUDIT.md` 记录：

- 检查的具体 commit。
- 对应源码文件/符号。
- stable、experimental 和 removed 能力分类。
- Thread/Turn conversation state 与 TraceUSB durable state 对照。
- Spike 仍需运行时验证的未知项。

### Step 5: Verify and commit

```powershell
Push-Location backend
python -m pytest tests/test_codex_runtime_source_audit.py -q
Pop-Location

powershell -NoProfile -ExecutionPolicy Bypass -File scripts/audit_codex_runtime_source.ps1 -SourceDir <pinned-source>
git diff --check
```

**Kill criteria:**

- Source commit 无法验证或 license 不满足再分发要求。
- stable stdio control 或 MCP client 不存在。
- 无法配置关闭直接主机执行能力，且需要大范围改写 Codex core。

**Commit:**

```text
docs: pin and audit codex runtime source
```

---

## Task 2: Minimal Runtime Build And Capability Manifest

**Status:** completed

**Evidence:**

```text
runtime binary: build/agent-runtime/b24aa201.../traceusb-agent-runtime.exe
runtime SHA256: 651e457296842048336427dbb87e93c5d661894f82c02407509fcf2118c9a7b5
runtime size: 283896320 bytes
component provenance: pass
stable default stdio initialize/thread/turn: pass
stable default tool manifest: [update_plan]
unexpected tools: []
disabled host/tool probes rejected: shell, exec_command, apply_patch, view_image, web_search, request_user_input, skills
experimental environments=[]: comparator pass, not a product dependency
case-local CODEX_HOME redirect: pass; auth.json absent
focused contract: 13 passed
```

Task 2 采用 pinned source 已文档化的 `CODEX_EXEC_SERVER_URL=none` 取消 host execution/filesystem environment，用顶层 `web_search = "disabled"` 移除默认 Cached hosted tool，并用正式 TOML 开关关闭 `request_user_input`、orchestrator skills/MCP 和 skill instructions；没有修改 pinned Codex source。Fail-closed probe 同时抽取 function name 与 hosted tool type。`update_plan` 已从 pinned handler 审计为只发送 runtime `PlanUpdate` event 的 non-domain bookkeeping Tool。

**Files:**

- Create: `scripts/build_agent_runtime.ps1`
- Create: `scripts/check_agent_runtime_capabilities.py`
- Create: `runtime/agent/config/traceusb-runtime.toml`
- Create: `runtime/agent/patches/cargo-xwin-0.23.0-clang-resource-intrinsics.patch`
- Create: `runtime/agent/licenses/cargo-xwin-0.23.0-LICENSE`
- Create: `backend/tests/test_agent_runtime_build_contract.py`
- Modify: `docs/dev/CODEX_RUNTIME_SOURCE_AUDIT.md`

### Required behavior

1. Build strictly from `codex-source.lock.json` commit。
2. Output only to `build/agent-runtime/<commit>/`。
3. Rename product binary to `traceusb-agent-runtime.exe`。
4. Generate `component.json` with upstream commit、binary SHA256、build timestamp、target triple 和 license refs。
5. Runtime config disables shell/unified exec/web/code mode/collab/apps/plugins/memory。
6. Runtime starts without ChatGPT login、`auth.json` 或 OpenAI cloud auth。
7. Runtime state root can be redirected to a Case-local directory。

### Capability test

Launch runtime against a deterministic fake Responses server and inspect actual model-visible tool manifest.

Pass criteria:

- No shell/exec/apply_patch/web/browser/file-write/network tool。
- Only TraceUSB MCP tools plus explicitly documented no-side-effect bookkeeping tools。
- stdio JSONL initialize/thread/turn round trip works。

**Kill criteria:** 任一直接主机副作用 Tool 无法关闭，或 runtime 强制要求 OpenAI/ChatGPT authentication。

**Commit:**

```text
build: produce minimal codex-derived runtime
```

---

## Task 3: MiniMax Translation Gateway Golden Contract

**Status:** completed

**Evidence:**

```text
focused protocol tests: 30 passed
request translation golden: pass
text/tool SSE golden: pass
tool result continuation: pass
raw partial_json preservation: pass
timeout/transport/cancellation: pass
fixture secret/path scan: pass
fixture provenance: sanitized_synthetic
live MiniMax network round trip: not claimed
production API modified: false
```

Task 3 使用纯 typed translator + Anthropic SSE state machine + 可注入 HTTP transport，不维护跨请求隐式会话状态。普通 function argument delta 在 pinned parser 中被忽略，因此最终 `response.output_item.done.arguments` 是权威 Tool 输入。真实 loopback listener/capability、Case-bound MCP 和 live provider/runtime round trip 继续由 Task 4–7 验证。

**Files:**

- Create: `backend/app/services/codex_minimax_gateway.py`
- Create: `backend/app/domain/codex_responses.py`
- Create: `backend/tests/fixtures/minimax_protocol/`
- Create: `backend/tests/test_codex_minimax_gateway.py`
- Create: `docs/dev/CODEX_MINIMAX_PROTOCOL_MATRIX.md`

### Test-first protocol matrix

覆盖：

- system/developer/user message mapping。
- Responses function tools → Anthropic-compatible tools。
- text streaming delta。
- tool-use start/input delta/complete。
- tool result continuation。
- stop reason。
- usage。
- invalid JSON / malformed tool args。
- timeout、transport error 和 cancellation。
- secret-free error response。

Golden fixtures 必须是清理后的协议样本，不包含真实 key、客户数据或完整敏感 prompt。

Gateway 只监听 loopback；runtime 使用短生命周期本地 capability，MiniMax key 只由 TraceUSB backend 读取。

**Kill criteria:**

- Tool call arguments 无法无损重建。
- Tool result 后无法继续同一 Agent Loop。
- Streaming/error/cancellation 需要依赖大量 Responses-only 隐含状态。
- 长期 gateway 维护面明显大于在 Fork 内增加 Anthropic wire adapter。

**Commit:**

```text
feat: translate codex responses for minimax
```

---

## Task 4: Stable MCP Tool Bridge And Server-Bound Case Context

**Status:** completed

**Evidence:**

```text
expanded Task 4 focused tests: 120 passed, 1 warning
backend full regression: 940 passed, 1 warning
docs governance / compile / git diff check: pass
real pinned runtime model requests: 6
actual manifest: 2 TraceUSB MCP tools + 3 MCP resource bookkeeping tools + update_plan
manifest and TraceUSB wire schema exact on each request: true
forbidden server-bound schema keys absent on each request: true
resource methods: resources/list, resources/templates/list, resources/read -> exact -32601 fail closed
Tool results strict TraceUSBToolOutcomeV1 JSON: true
TraceUSB domain steps reserved: 2
case read Tool result completed: true
Windows command Tool result completed: true
Command bytes/Evidence/SHA/path/ToolOutcome/artifact/DB/Audit verification: exact pass
capability absent from model requests, Case/runtime state and runtime process output: true
auth.json absent: true
MCP Origin/notification/off-event-loop transport contracts: focused pass
production /api/agent/chat runtime migration: false
existing /api/commands/run compatibility: additive audit_id + child env secret exclusion
live MiniMax network round trip: not claimed
```

Task 4 的 10-step acceptance 只表示 session-layer pre-execution gate；第 10 次 reservation 会立即标记 session `max_steps_reached`，第 11 次在 handler 前拒绝。Durable InvestigationRun terminal projection、`run_id` belongs-to-Case、ToolCall attempt/replay 和 crash recovery 属于 Task 5。Reservation 是 handler execution 的 point-of-no-return；同一 Case 在 in-flight handler 完成前拒绝 runtime rotation 和第二个领域 Tool reservation。

Task 4 只证明 Command request 能被 Case-bound 执行并形成完整 Evidence/Audit 链，尚未证明模型能消费命令内容：当前 `windows_command_execute` ToolOutcome 只有 exit code、hash 与 path refs，resource read 又保持 fail closed，因此模型还不能依据 stdout/stderr 规划第 2–10 步。另一个已知边界是 Command 允许 180 秒，而 probe MCP client 的 Tool deadline 同为 180 秒，没有 transport 收尾余量。两项均列为 Task 5 开始前的前置语义 Gate，不得被 Task 4 `completed` 扩大解释为多步调查闭环已可用。

**Files:**

- Create: `backend/app/services/agent_mcp_sessions.py`
- Create: `backend/app/services/agent_mcp_tools.py`
- Create: `backend/app/api/internal_agent_mcp.py`
- Create: `backend/tests/test_agent_mcp_sessions.py`
- Create: `backend/tests/test_agent_mcp_tools.py`
- Create: `scripts/check_agent_mcp_runtime_bridge.py`
- Modify: `backend/app/domain/investigation_runs.py`
- Modify: `backend/app/services/command_executor.py`
- Modify: `backend/app/services/investigation_tools.py`
- Modify: `backend/tests/test_agent_runtime_build_contract.py`
- Modify: `backend/tests/test_command_executor.py`
- Modify: `backend/tests/test_investigation_tools.py`
- Modify: `scripts/check_agent_runtime_capabilities.py`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/25_AGENT_ARCHITECTURE.md`
- Modify: `docs/dev/CODEX_MINIMAX_PROTOCOL_MATRIX.md`
- Modify: `docs/dev/CODEX_RUNTIME_SOURCE_AUDIT.md`
- Modify: `docs/dev/CODEX_RUNTIME_SPIKE_WORKLOG.md`
- Modify: `docs/dev/CURRENT_STATE.md`
- Modify: `docs/dev/ROADMAP.md`
- Modify: `docs/superpowers/plans/2026-07-15-traceusb-codex-cli-runtime-spike.md`

### Session contract

Backend 生成短生命周期 capability，并在内存中绑定：

- `case_id`
- `run_id`
- `runtime_instance_id`
- expiry
- allowed Tool names

Tool schema 不包含 `case_id`。任何客户端参数中的 `case_id`、Case path 或 runtime root override 都被拒绝。

### Initial tools

1. `case_status_read`
2. `windows_command_execute`

`windows_command_execute` 必须复用现有 Command Executor，并返回 bounded ToolOutcome refs；不直接在 MCP adapter 内调用 subprocess。

### Tests

- 两个 Case session 调用同一 Tool，不发生数据串线。
- 过期/伪造 capability 被拒绝且不产生副作用。
- Model 参数无法覆盖 Case。
- Command 输出生成 Evidence/Audit/SHA256/path refs。
- 第 11 个领域 Tool step 被 deterministic 拒绝并进入 `max_steps_reached`。
- Key/capability 不进入 Audit、Artifact、response snapshot 或日志。
- 无 Origin 的 native client 与 loopback Origin 可用；remote/malformed Origin 在任何副作用前拒绝。
- 合法无 `id` notification 返回 empty 202，带 `id` notification 仍按 invalid request 拒绝。
- 同步领域 handler 在线程池执行；handler in-flight 时 notification 保持 live，真实并发领域调用命中 same-Case busy gate。
- 真实 runtime probe 逐请求验证 manifest/wire schema，strict 解析 ToolOutcome，精确验证 resource error、Command/Evidence/DB/Audit，并扫描 model request 中的 capability absence。

**Kill criteria:** Case binding 可被绕过，或 runtime 仍能通过其他 Tool 直接执行命令。

**Commit:**

```text
feat: bind runtime tools to traceusb cases
```

---

## Task 5: Runtime Events, Durable Projection And Crash Recovery

**Status:** completed；Preflight、durable implementation、分层 recovery evidence、fresh probes 与 regression gates 已通过

**Preflight evidence:**

```text
command ToolOutcome preview: stdout_preview / stderr_preview exact pass
preview metadata: byte_count + utf-8-errors-replace + truncated + bounded head/tail
preview head/tail bound: <= 1000 chars each
raw Command Evidence bytes: unchanged
Windows command schema maximum: 180 seconds
MCP Tool deadline: 240 seconds
deadline margin: 60 seconds
expanded focused tests: 127 passed, 1 warning
backend full regression: 947 passed, 1 warning
real pinned runtime preview marker: pass
live MiniMax network round trip: not claimed
durable projection/crash recovery: completed with tiered deterministic evidence
Task 5 focused aggregate: 311 passed, 1 warning
legacy fixed-plan / Coordinator adjacency: 167 passed, 1 warning
backend full regression: 1123 passed, 1 warning
fresh durable runtime probe: pass
fresh capability/component probe: pass
real pinned-runtime/process kill: not claimed
```

**Files:**

- Create: `.gitattributes`（仅忽略 patch 文件格式自身的 context-prefix whitespace；应用后 source 仍 strict check）
- Modify: `backend/app/services/investigation_tools.py`
- Modify: `backend/app/services/agent_mcp_tools.py`
- Modify: `backend/app/services/audit.py`
- Modify: `backend/app/services/cases.py`
- Modify: `backend/app/services/case_snapshot.py`
- Modify: `backend/app/services/command_executor.py`
- Create: `backend/app/services/command_output_preview.py`
- Modify: `backend/app/api/internal_agent_mcp.py`
- Modify: `backend/app/domain/investigation_runs.py`
- Modify: `backend/app/db/models.py`
- Modify: `backend/app/db/migrations/registry.py`
- Modify: `backend/tests/test_case_migrations.py`
- Modify: `backend/tests/test_agent_mcp_tools.py`
- Modify: `scripts/check_agent_mcp_runtime_bridge.py`
- Modify: `scripts/build_agent_runtime.ps1`
- Create: `runtime/agent/patches/codex-b24aa201-traceusb-runtime-call-id.patch`
- Create: `backend/app/application/agent_runtime.py`
- Create: `backend/app/services/agent_runtime_process.py`
- Create: `backend/app/services/runtime_event_projector.py`
- Modify: `backend/app/application/ports.py`
- Modify: `backend/app/services/investigation_store.py`
- Create: `backend/tests/test_runtime_event_projector.py`
- Create: `backend/tests/test_runtime_projection_store.py`
- Create: `backend/tests/test_agent_runtime_recovery.py`
- Create: `backend/tests/test_agent_runtime_process.py`
- Create: `backend/tests/test_agent_runtime_protocol.py`
- Create: `backend/tests/test_audit_mirror.py`
- Modify: `backend/tests/test_evidence.py`
- Modify: `backend/tests/test_command_executor.py`
- Modify: `backend/tests/test_agent_runtime_build_contract.py`
- Modify: `scripts/check_agent_runtime_capabilities.py`

### New ports / reused execution boundary

```python
class AgentRuntimePort(Protocol):
    async def start_thread(...): ...
    async def start_turn(...): ...
    async def resume_thread(...): ...
    async def cancel_turn(...): ...
    def events(...) -> AsyncIterator[RuntimeEvent]: ...
```

实际实现没有创建计划草案中的独立 `DomainToolExecutorPort`。现有 `AgentMcpToolBridge + InvestigationToolRegistry + RuntimeEventProjector` 已共同承担 server-bound typed validation、durable attempt、领域执行和 Evidence/Audit projection；在只有两个 Spike Tool 时再包一层 port 不增加隔离价值。该复用是有意设计，不表示未来 Tool Registry 扩展时禁止提取 facade。不新增第二个 PlannerPort，不预生成 fixed PlanDraft。

### Projection rules

- Runtime ToolCall 到达时增量创建 Step。
- 执行前创建/claim ToolCall attempt。
- runtime identifiers 只作为 correlation refs。
- TraceUSB store 决定副作用和重放。
- owner 使用 UUID + generation + expiry；PID 只记录为 observed diagnostic。
- Windows Job Object/process handle 负责 runtime 进程树。

### Frozen Task 5 implementation contract

- 一个 InvestigationRun 对应一个 Codex Turn；同一 Thread 的新用户 Turn 创建新 Run。
- 普通 custom MCP 不携带 model/runtime call ID；对 pinned source 仅为 server `traceusb` 注入 model-hidden `_meta["traceusb/runtimeCallId"]`。HTTP-first 与 stdio-first 都收敛到幂等 `ensure_runtime_call()`，禁止 FIFO/时间窗口关联。
- V1 migration/checksum 不修改，只追加 V2；legacy fixed-plan Store 不放宽，新增独立 `RuntimeProjectionStorePort`。
- V2 保存 runtime thread/turn/call refs、Case-monotonic owner generation、observed PID、完整 `outcome_json` 和 terminal artifact/audit refs；source patch 与 binary 都进入 component provenance。
- `validated -> running` commit 是副作用 point-of-no-return；不持有 SQLite write transaction 等待 Command。
- 首次 MCP response 从 commit 后重读的 durable outcome 构造；completed terminal replay 不创建 attempt，payload conflict fail closed。
- Command 使用 `CMD-AGENT-<sha256(tool_call_id)[:24]>` 和 `prompt_context_id=tool_call_id`。完整 Command/Evidence/Artifact/Audit 链只重建 outcome，不重跑；不完整则保持 unknown。
- owner heartbeat 覆盖 180 秒 Command；takeover 仅接续 validated，running 进入 unknown，stale generation completion 拒绝。
- 第 10 个 durable Step 可执行；第 11 个新 call 在 handler 前拒绝。terminal Artifact 使用 deterministic path + atomic replace + validate-and-adopt。
- 通用 Outbox、完整 runtime_threads/runtime_turns/runtime_events schema、正式 `/api/agent/chat` migration 不是 Task 5 范围。

### External review disposition

Codex 已先独立完成上述 baseline，再通过独立 Task 5 Claude session 请求事后反方审查。Claude 只返回拒绝语，没有技术 finding；因此没有可接受、拒绝或暂缓的外部意见，也不得写成 Claude pass。实现继续以 pinned source、TraceUSB durable core、focused tests 和真实 runtime probe 为证据。

### Preflight semantic gates

- `windows_command_execute` 必须返回 bounded stdout/stderr preview、原始 byte count、truncation/encoding 标记和现有 Evidence/path refs；原始 stdout/stderr Evidence bytes 继续完整落盘且不改写。
- Preview 进入 model-visible ToolOutcome 前必须移除系统 MiniMax key/capability；不得把 secret protection 误写成原始 Evidence 默认脱敏。
- MCP Tool deadline 必须严格大于 Command 最大 timeout，并覆盖 transport/serialization 收尾余量。
- 真实 pinned runtime probe 必须证明指定 command marker 出现在 strict ToolOutcome preview 中，模型无需 file/resource bypass 即可读取。

### Fault injection

验证设计文档列出的 8 个 crash cut points，重点断言：

- completed 不重复。
- Store-level read unknown 只有可信恢复控制面显式选择 `retry_safe` 才可新建 attempt；当前 Bridge/API 不自动选择。
- write/command unknown 不自动重新执行；Command 只在完整既有 chain 通过校验时创建 completed reconciliation attempt。
- orphan Agent Turn artifact 可识别。
- Audit finalize 失败不创建第二个领域 Run。

Evidence 分级：

1. patched runtime + deterministic fake Responses server 的 happy path：6 次 model request、两个 durable ToolCalls、terminal Artifact/Audit 与 Command/Evidence chain 全部通过。
2. deterministic fault injection / backend-runtime abstraction restart：覆盖 8 个 cut-point contract；Cut 5+8 使用 deterministic fake stdio child、两次真实 `AgentRuntimeProcess`、`thread/resume` 与旧 ToolCall exact replay。Cut 3 仅为 Command Executor running-boundary fault injection。
3. 未完成：live MiniMax network round trip、真实 pinned runtime crash/kill、Windows Command 子进程启动后 kill。不得写成“8/8 真实 crash/resume 已验证”。

最终 hardening 还验证：正常 Command 与 crash reconciliation 同时拒绝 Case descendant junction/reparse alias；Projector 在每个 event/finalize 刷新当前 MiniMax key 并保留旧 key，Turn 内 key 轮换不进入 pending/terminal Artifact。

**Kill criteria:** runtime recovery 必须以重新执行 command 才能继续，或 Codex conversation state 无法与 TraceUSB ToolCall state reconciliation。

**Commit:**

```text
feat: project runtime events into investigation state
```

---

## Task 6: Claim Propose And Final Narrative Boundary

**Status:** completed；实现、分层/full regression、fresh pinned runtime Claim probe、静态/secret Gate 与独立提交边界均已完成

**Current evidence:**

```text
claim projection schema: traceusb.claim_projection.v1
claim focused tests: 39 passed
MCP Tool focused tests: 70 passed, 1 warning
Task 6 adjacency aggregate: 171 passed, 1 warning
legacy API/Coordinator/Report/Review/Traceability focused subset: 28 passed, 1 warning
build contract: 31 passed
backend full regression: 1182 passed, 1 warning
fresh pinned runtime probe: pass (7 model requests / 3 durable Steps)
fresh pinned runtime probe root: build/agent-runtime-probes/task6-claim-final-20260717T053536
production /api/agent/chat migration: false
legacy Report/Graph migration: false
investigation_claims table: not created in Spike
```

**Files:**

- Create: `backend/app/domain/investigation_claims.py`
- Create: `backend/app/services/investigation_claims.py`
- Modify: `backend/app/application/agent_runtime.py`
- Modify: `backend/app/application/ports.py`
- Modify: `backend/app/core/config.py`
- Modify: `backend/app/services/agent_mcp_sessions.py`
- Modify: `backend/app/services/agent_mcp_tools.py`
- Modify: `backend/app/services/audit.py`
- Modify: `backend/app/services/case_snapshot.py`
- Modify: `backend/app/services/command_executor.py`
- Modify: `backend/app/services/evidence_gate.py`
- Modify: `backend/app/services/investigation_planner.py`
- Modify: `backend/app/services/investigation_store.py`
- Modify: `backend/app/services/investigation_tools.py`
- Modify: `backend/app/services/runtime_event_projector.py`
- Create: `backend/tests/test_investigation_claims.py`
- Modify: `backend/tests/test_agent_mcp_tools.py`
- Modify: `backend/tests/test_agent_runtime_build_contract.py`
- Modify: `backend/tests/test_agent_runtime_protocol.py`
- Modify: `backend/tests/test_agent_runtime_recovery.py`
- Modify: `backend/tests/test_command_executor.py`
- Modify: `backend/tests/test_investigation_tools.py`
- Modify: `backend/tests/test_minimax_client.py`
- Modify: `backend/tests/test_runtime_event_projector.py`
- Modify: `scripts/check_agent_mcp_runtime_bridge.py`
- Modify: `docs/design/25_AGENT_ARCHITECTURE.md`
- Modify: `docs/dev/CODEX_RUNTIME_SPIKE_WORKLOG.md`
- Modify: `docs/dev/CURRENT_STATE.md`
- Modify: `docs/dev/ROADMAP.md`
- Modify: `docs/superpowers/specs/2026-07-15-traceusb-codex-cli-runtime-spike-design.md`

Spike 阶段先使用 ToolOutcome/Audit 投影验证契约；正式 `investigation_claims` table 留到 Go 后 migration design，避免在 Spike 前固化未验证 schema。

### Frozen Task 6 implementation contract

- `claim_propose@1.0.0` 的 model-visible input 只包含 `text`、`requested_classification`、`evidence_ids` 和 `source_tool_call_ids`；Case/Run/capability/current ToolCall 由服务端绑定，Service 要求 typed proposal 与 current running durable ToolCall canonical input 一致。
- source 可以使用 runtime call ID 或 durable ToolCall ID，但必须在当前 Run 内唯一解析，并规范化、去重为 source Step 的 latest durable attempt；只有位于 Claim Step 之前且 durable completed 的 source 有效。
- Claim Evidence 必须是 source ToolCalls completed durable outcome `evidence_refs` 的子集；同时复用 Evidence Gate 校验 Case membership、metadata、SHA256、portable path 和 canonical managed path。descendant junction/reparse alias fail closed。
- `confirmed + valid non-empty Evidence` 为 `accepted/confirmed`；无 Evidence 降为 `downgraded/hypothesis`；invalid source/Evidence 为 `rejected`。accepted advisory/hypothesis 仍为 advisory / not confirmed。
- `claim_id=AGCLAIM-<digest>` 与 `audit_id=AUD-AGCLAIM-<digest>` 可由 Case/Run/current Claim ToolCall 重算；Audit action 为 `agent.claim.proposed`，幂等写 case.db 并镜像 `audit.log`。
- completed durable `ToolOutcome.details.claim_projection` 是 Claim projection contract。Report/Graph adapter 只接收 store-backed factory 根据 Case/Run/ToolCall ID 重新读取并验证 completed Claim ToolCall、`evidence_gate_status=passed`、completed durable ToolOutcome、原始 input、prior source outcomes、当前 Evidence Gate、exact DB Audit 与 Evidence/Audit refs 后构造的 opaque verified projection；caller 不能注入 ToolCall/ToolOutcome，raw projection 与 Audit 均不能直接消费，detached projection mutation 不能改变 wrapper authority。
- Claim Service 的 Runtime/Store/EvidenceGate 必须解析到同一 canonical `TRACEUSB_HOME`；factory 的 Runtime/Store mixed Home、使用中 authority rebinding 或 authority DB/path 不可用均 fail closed。没有 durable RuntimeEventProjector 的旧 Bridge 不展示或执行 Claim，也不消耗 step。
- Audit 已写但 ToolOutcome completion 失败时返回 `outcome_unknown`；adapter 必须为空，且 write-case exact replay 不自动重跑。
- 自由 assistant narrative 始终 `advisory=true`、`confirmed_fact=false`。本 Task 不修改 `reports.py`、Graph service/DB 或正式 `/api/agent/chat`，不能把 adapter contract 写成 legacy confirmed surfaces 已迁移。

### External review disposition

Codex 先完成独立设计，再由 Claude 做事后反方审查。采纳：runtime/durable source alias 规则、prior latest completed source 定义、Audit orphan fail-closed adapter、强肯定 narrative 测试和 legacy surface 未迁移边界。拒绝 Claude 提出的 `Evidence.created_by_tool_call_id` creator cross-attestation：当前 Claim provenance 要证明 prior ToolCall 观察过 Evidence，而 Evidence 可以在本 Run 前由导入/Command 创建，现有 Evidence schema 也没有该字段；实现改为校验 source ToolCall refs、source durable outcome exact refs 与既有 Evidence Gate。暂缓 `evidence_gate_status` 二值化，Spike 保留 `passed/downgraded/rejected/not_applicable`，避免改写既有 durable 语义。

### Tests

- confirmed + valid Evidence → accepted。
- confirmed + empty Evidence → downgraded。
- fake/cross-case/unrecoverable Evidence → rejected。
- Service proposal 与 durable Claim ToolCall input 不一致 → fail closed before Audit。
- runtime/durable source alias 唯一规范化并去重；unknown/self/non-completed/non-latest/cross-Run source，以及 ToolCall record/durable outcome refs mismatch → rejected。
- Evidence 不属于 source completed durable outcome refs、被篡改或使用 descendant alias → rejected。
- free-form narrative 永远 `advisory=true`、`confirmed_fact=false`。
- Report/Graph confirmed input adapter 只能消费 store-backed verified durable accepted projection；caller-forged ToolCall/ToolOutcome、raw projection、orphan Audit，以及 post-accept Evidence/Audit mutation 后重新执行 factory → empty；detached projection mutation 不改变 wrapper output。
- Runtime A + Store B、Runtime A + EvidenceGate B、Home A durable Store + Home B Evidence/Audit，以及 authority DB/path unavailable → fail closed；无 durable Projector 的 Bridge 隐藏并拒绝 Claim before step reservation。
- system MiniMax key 不能进入 Claim text/ref、ToolOutcome、Audit、terminal Artifact 或 Case files。
- secret 在 durable ensure 返回后轮转且 Command input 随即成为受保护值 → child 不启动，ToolCall 保守收束为 `outcome_unknown`，不遗留 `validated` call。

**Residual security boundary:** Full-Access Command 可以主动编码、变换、写往 `TRACEUSB_HOME` 外部路径或通过网络外传系统 secret；exact-value 清理不能防御蓄意变换。Task 8 必须显式接受、缓解或以此判定 No-Go，Task 6 pass 不代表完整产品安全边界。

**Kill criteria:** 任一自由 narrative 或未通过 Gate 的 Claim 能进入 confirmed surface。

**Commit:**

```text
feat: gate runtime claims with traceusb evidence
```

---

## Task 7: Sidecar Packaging And Real Launcher Smoke

**Status:** completed；versioned sidecar、静态 release、真实 packaged launcher、extract/relocation、archive content、12/12 marker 与最终回归 Gate 全部通过，保持独立提交边界

**Current evidence:**

```text
real launcher smoke: logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt
agent_runtime_smoke_status: pass
required markers: 12/12 true
process observation: complete
baseline/new launcher cold start: 1508 / 2598 ms (delta +1090 ms)
baseline/new launcher peak WS: 132530176 / 140656640 bytes (delta +8126464)
agent runtime probe peak WS: 227229696 bytes (baseline 0)
baseline/new portable directory tree: 169168604 / 441574251 bytes (delta +272405647)
release: dist/releases/TraceUSB-Task7-AgentRuntime-20260717
release archive SHA256: 43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73
release archive size: 157776637 bytes
release package/extract/agent-runtime-smoke/cleanup: pass
archive runtime/component/license: present
fresh extracted strict manifest: 4871 entries; missing/mismatch/unexpected 0/0/0
component strict verifier: pass
forbidden/mutable-non-.keep/reparse: 0/0/0
agent exact file count: 6
release top-level files/directories: 6/0; secret/probe absent
focused tests: 156 passed
backend full regression: 1206 passed, 1 warning
frontend build / PyInstaller / compileall / PowerShell parser: pass
docs governance / diff check / secret scan: pass
checkpoint conclusion: incomplete_evidence
production /api/agent/chat migration: false
legacy Report/Graph migration: false
live MiniMax / real process-kill / real SSD cross-host: not claimed
```

**Files:**

- Modify: `launcher/traceusb_launcher.py`
- Modify: `scripts/build_portable.ps1`
- Modify: `scripts/package_release.ps1`
- Modify: `scripts/smoke_portable.py`
- Create: `scripts/smoke_agent_runtime.ps1`
- Modify/Create focused launcher and packaging tests

### Required markers

```text
agent_runtime_sidecar_present=True
agent_runtime_component_manifest_valid=True
agent_runtime_source_commit_matches=True
agent_runtime_license_bundle_present=True
agent_runtime_stdio_health=True
agent_runtime_tool_manifest_bounded=True
agent_runtime_case_isolation=True
agent_runtime_command_evidence_complete=True
agent_runtime_completed_call_not_repeated=True
agent_runtime_no_key_leak=True
agent_runtime_no_auth_json=True
agent_runtime_process_tree_cleaned=True
```

### Packaging rules

- Runtime 是 versioned sidecar，不进入 PyInstaller onefile。
- Release staging 由静态 allowlist 重建。
- 排除 Case、logs、session、cache、credential、token、`auth.json` 和 `local.env`。
- 真正启动打包后的 `TraceUSB.exe`，不能只运行开发 Python/Uvicorn。
- 记录当前 release 与新 release 的 package size、cold start 和 peak memory 增量。

### Frozen Task 7 implementation contract

- Runtime 固定复制到 `runtime/agent/<pinned-commit>/`，只携带 binary、`component.json`、LICENSE、NOTICE；source lock 与 runtime config 位于 `runtime/agent/` 顶层。它不进入 PyInstaller onefile。
- `codex-source.lock.json` 的 trusted release artifacts 同时锁定 binary/config/source patch/driver patch/driver binary/LICENSE/NOTICE SHA256。Build 在复制前验证完整 build provenance，不能通过替换 binary 后同步重算 component hash 自声明通过。
- Release staging 由静态 allowlist 重建；`cases/logs/audit/exports` 等 mutable root 只创建 `.keep`。credential/token/session/cache、空 forbidden directory、`auth.json`、`local.env`、`runtime_settings.json`、Codex state、reparse point、SourceHome/Checkpoint overlap 和 source/output/work overlap 均 fail closed；`ReleaseName` 必须是安全单层目录名，并拒绝 Windows 尾随点别名与 DOS reserved device basename。Clean build 删除旧 output 时不沿 junction target 递归。
- Launcher backend 使用显式 environment allowlist，固定 `CODEX_EXEC_SERVER_URL=none`，不继承宿主 Codex/OpenAI/Anthropic/MCP state。`TRACEUSB_FAKE_MINIMAX_RESPONSES` 只能由 portable smoke 的显式 test-only 参数注入。
- Windows launcher 用 Job Object `KILL_ON_JOB_CLOSE` 管理 backend 进程树；browser-open 异常也必须关闭 Job handle、终止并等待 backend tree。Agent smoke 必须完整观测 launcher/runtime PID、拒绝 stale probe JSON、处理 PyInstaller 双 bootloader，并在结束后确认进程树清理。
- `-RequireAgentRuntime` 禁止跳过 extracted relocation smoke 或真实 Agent Runtime launcher smoke。Probe evidence 使用 release workdir 下的短路径 `ar`，不进入 release 目录/ZIP，并避免 Windows 10 传统 `MAX_PATH`。
- Release ZIP sidecar 必须与静态六文件集精确一致；package manifest、component verifier、archive content、fresh extraction、relocation、真实 launcher 和 cleanup 必须全部 pass。
- Artifact-specific SHA256、archive/portable size 与性能数值只写入 ZIP 外 `.zip.sha256`、release manifest、smoke/worklog；随包进入 ZIP 的 design docs 不得硬编码当前 artifact 自身数值，避免不可收敛的自引用。
- Task 7 release 的 `checkpoint_conclusion=incomplete_evidence`；它是 Spike packaging evidence，不是产品 release-candidate、Task 8 Go 或生产 API migration。

### Verification boundary

真实 launcher、extracted release、focused/full regression、compile/parser、docs governance、diff/secret scan 与文档收口均已通过。Task 7 以 `build: package codex-derived runtime sidecar` 保持独立提交；Task 8 未在本 Task 启动。

**Kill criteria:** 静态 release 无法与 mutable runtime state 隔离、进程树残留、license 不完整或真实 launcher smoke 不通过。

**Commit:**

```text
build: package codex-derived runtime sidecar
```

---

## Task 8: Go/No-Go Evidence Freeze

**Files:**

- Create: `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`
- Modify: `docs/design/25_AGENT_ARCHITECTURE.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
- Modify: `docs/dev/CURRENT_STATE.md`
- Modify: `docs/dev/ROADMAP.md`

### Go result must include

- Source/build provenance。
- Protocol matrix。
- Runtime tool manifest。
- Case isolation evidence。
- Command Evidence/Audit chain。
- Crash/recovery matrix。
- Claim Gate results。
- Portable/relocation/extracted-package evidence。
- Size/startup/memory comparison。
- License and rollback evidence。

### Decision

- **Go:** 另写正式 migration design/plan，不在本 Task 直接改写生产 API。
- **No-Go:** 保留 Spike evidence，切回 `codex/task6-durable-coordinator-snapshot@b4a09fd` 继续自研路线。

不得把 partial pass 写成 Go，不得用 simulated-media 替代真实 SSD/cross-host 声明。

**Commit:**

```text
docs: record codex runtime spike decision
```

## Final Acceptance Checklist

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
- [x] Go/No-Go 有明确 evidence，不依赖聊天结论；结果见 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`。
