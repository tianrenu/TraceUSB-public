# Codex CLI-derived Runtime Spike 工作管理日志

## 1. 用途

本文档是 `codex/codex-cli-runtime-spike` 的持续工作台账，用于在长时间开发、上下文压缩或操作员离线期间记录：

- 当前任务与完成度。
- 已验证证据和失败证据。
- 架构决策及其依据。
- 未解决风险与下一步。
- 必须由用户确认的事项。

权威产品边界仍以 `docs/design/00_MAIN.md`、`docs/design/16_CONFIRMED_DECISIONS.md` 和 `docs/superpowers/specs/2026-07-15-traceusb-codex-cli-runtime-spike-design.md` 为准；本文不替代验收矩阵，也不把 Spike evidence 写成生产迁移完成。

## 2. 工作区

```text
worktree: D:\Projects\TraceUSB-phase1
branch: codex/codex-cli-runtime-spike
phase1 baseline: d6edd741950a99c64690f3e914838c05d9d5fdcc
task6 fallback: codex/task6-durable-coordinator-snapshot@b4a09fd
pinned codex source: b24aa20107f365a1d0f06de9e0b28df5c516c7dd
```

主仓库 `D:\Projects\TraceUSB` 不作为本 Spike 的实现工作区。

## 3. 总体看板

| Task | 状态 | 当前结论 | 下一步 |
|---|---|---|---|
| 0. Freeze Task 6 Snapshot | completed | `b4a09fd`，只作 No-Go 回退 | 不修改 |
| 1. Pinned Source Audit | completed | `fb7ceaf`，source/stable/experimental/license audit 通过 | 升级 pinned commit 时重跑 |
| 2. Minimal Runtime Build / Manifest | completed | Windows runtime、三重 provenance、stable/Case-local manifest 和七类 rejection 均通过 | 升级 pinned source/toolchain 时重跑 |
| 3. MiniMax Translation Gateway | completed | 纯 translator、Anthropic transport/SSE、continuation 和 secret-free golden matrix 通过 | 真实 MiniMax network round trip 留后续集成 Gate |
| 4. Stable MCP / Case Binding | completed | `f05860e`；Case-bound capability、两个领域 Tool、resource fail-closed、真实 pinned runtime probe 和全量回归均通过 | 不修改 |
| 5. Runtime Projection / Recovery | completed | additive schema V2、runtime correlation patch、durable projection/replay、terminal Artifact/Audit 与分层 crash evidence 均通过 | 保持正式 Agent API 未迁移边界 |
| 6. Claim Gate | completed | 实现、分层/full regression、静态安全 Gate 与 fresh pinned runtime Claim probe 均通过，独立提交边界已形成 | 保持正式 API/legacy confirmed surfaces 未迁移边界 |
| 7. Sidecar Packaging / Launcher | completed | versioned sidecar、静态 release、真实 packaged launcher、extract/relocation、12/12 marker 与最终回归 Gate 全部通过 | 保持独立提交边界 |
| 8. Go / No-Go Freeze | pending | 尚未开始；不得与 Task 7 混合 | 下一切片执行 evidence freeze |

状态只允许使用 `pending`、`in_progress`、`verification`、`completed`、`blocked`。`completed` 必须有可重复验证证据。

## 4. Task 2–7 当前证据

### 4.1 Build

```text
binary: build/agent-runtime/b24aa201.../traceusb-agent-runtime.exe
size: 283896320 bytes
SHA256: 651e457296842048336427dbb87e93c5d661894f82c02407509fcf2118c9a7b5
component provenance: pass
```

以上是 Task 2 pre-source-patch 历史基线。Task 5 当前同一路径 runtime 大小为 `283930624` bytes，SHA256 为 `e8303353df49922c254a7fe9abd0764876d581943b9cb810d2cae530a535d576`；source correlation patch SHA256 为 `74d6a7781de2de34c6cbd29b11d7228a3a2c11666568ff8b729c8c724ebde701`，component provenance 为 pass。

Build 使用可审计的 `cargo-xwin 0.23.0` 最小兼容 patch；不修改 Cargo registry source，保留 MIT license，并记录 source、Cargo.lock、patch、patched driver binary SHA256、LLVM clang 22.1.8 和 LLD 22.1.8 版本。

### 4.2 Stable capability boundary

产品候选路径使用 stable default stdio JSONL，不发送 experimental `thread/start.environments`：

```text
CODEX_EXEC_SERVER_URL=none
initialize=True
thread_started=True
turn_completed=True
tool_names=[update_plan]
unexpected_tools=[]
disabled_tools_rejected=True
component_provenance=pass
case_local_config_present=True
case_local_auth_json_absent=True
```

主动拒绝探测：

```text
shell=True
exec_command=True
apply_patch=True
view_image=True
web_search=True
request_user_input=True
skills=True
```

`environments: []` 只作为 experimental comparator，不进入产品依赖。

### 4.3 已确认决策

1. 不修改 pinned Codex source 来关闭 `view_image`。
2. 使用 pinned source 已文档化的 `CODEX_EXEC_SERVER_URL=none` 移除 host execution/filesystem environment。
3. 使用正式 TOML 开关关闭 `request_user_input`、orchestrator skills/MCP、bundled skills 和 skill instructions。
4. 保留 `update_plan`：pinned handler 只发出 runtime `PlanUpdate` event，不执行命令、不访问任意文件、不发起网络请求，也不写 TraceUSB 领域状态。
5. Task 7 launcher 必须通过 environment allowlist 复现同一无 host environment 边界。

### 4.4 Task 3 MiniMax protocol golden contract

```text
domain: backend/app/domain/codex_responses.py
gateway: backend/app/services/codex_minimax_gateway.py
fixtures: backend/tests/fixtures/minimax_protocol/
matrix: docs/dev/CODEX_MINIMAX_PROTOCOL_MATRIX.md
focused tests: 30 passed
fixture provenance: sanitized_synthetic
production API modified: false
live MiniMax round trip claimed: false
```

Task 3 只实现 pinned runtime 实际 request/event 的最小子集：text message、function/namespaced function Tool、Tool result continuation、text/tool streaming、stop/usage/error/cancellation。Hosted/custom/image/structured output、parallel ToolCall、未知 event/order 和 alias collision 均 fail closed。普通 function arguments 的权威输入是最终 `response.output_item.done.arguments`，因为 pinned parser 会忽略 `response.function_call_arguments.delta`。

### 4.5 Task 6 Claim projection contract

```text
claim tool: claim_propose@1.0.0
projection schema: traceusb.claim_projection.v1
durable payload: ToolOutcome.details.claim_projection
deterministic audit: agent.claim.proposed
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

Task 6 当前只验证 Codex-derived runtime 路径的 Claim projection contract。`source_tool_call_ids` 可提交 runtime call ID 或 durable TraceUSB ToolCall ID，但必须在当前 Run 内唯一解析，并规范化为对应 source Step 的 latest durable attempt；source 必须位于当前 `claim_propose` Step 之前且已经 durable completed。Claim 引用的 Evidence 必须是这些 source ToolCall durable outcome `evidence_refs` 的子集，并继续通过当前 Case 的 Evidence metadata、SHA256、portable path 与 descendant junction/reparse alias 校验。

只有 store-backed factory 重新读取并同时满足“durable ToolCall completed、`evidence_gate_status=passed`、durable ToolOutcome completed、原始 durable input 绑定、prior source outcomes 复验、当前 Evidence Gate、exact DB Audit、deterministic Claim/Audit ID 与 Evidence/Audit refs 精确一致”的 projection 才能封装为 opaque verified input。调用方不能传入预构造 ToolCall/ToolOutcome；verified wrapper 保存 canonical payload，detached projection mutation 不会改变 adapter authority。Report/Graph adapter 不接受 raw `ClaimProjection`，也不从 Audit 表或 `audit.log` 直接恢复 confirmed fact。Audit 已写但 ToolOutcome completion 失败时，ToolCall 保持 `outcome_unknown`，不得进入 confirmed adapter。

Claim authority 还必须绑定到单一 canonical runtime root：Service 的 Runtime、Store、EvidenceGate 不能来自不同 `TRACEUSB_HOME`，使用期间也不能被重绑定；store-backed verifier 的 Runtime 与 Store 不同 Home 或 authority DB/path 不可用时返回 `None`。没有 durable RuntimeEventProjector 的旧 Bridge 不展示或执行 `claim_propose`，并在 step reservation 前拒绝。

残余安全边界：Full-Access Command 可以主动编码、变换、写往 `TRACEUSB_HOME` 外部路径或通过网络外传系统 secret；exact-value 清理不能防御蓄意变换。该风险必须进入 Task 8 Go/No-Go，Task 6 不得写成完整产品安全边界。

### 4.6 Task 7 Sidecar / Launcher evidence

```text
source commit: b24aa20107f365a1d0f06de9e0b28df5c516c7dd
runtime SHA256: e8303353df49922c254a7fe9abd0764876d581943b9cb810d2cae530a535d576
runtime config SHA256: 4d2756d09404b5ae29fb7a1b0331acef34721de1d3d41f3290e27f7613541e69
source patch SHA256: 74d6a7781de2de34c6cbd29b11d7228a3a2c11666568ff8b729c8c724ebde701
driver patch SHA256: 9817713e5208295544d35ad2c74663f0d6d9dafdf50b03da045cba292cc06496
driver binary SHA256: 1ceecedd70c6e1d655b756476fde558189809aab279523f3d8b79a4767ec93f2
LICENSE SHA256: aa5e89edcbbd01fc3fb188a527d8bdc0da5812305cab220c84348c14ea427288
NOTICE: 248 bytes
NOTICE SHA256: 3c505dc54be731583470ef3584e5cb96d60df7add3e7e36294cf4dea8316a5cb
```

真实 launcher 对比 smoke：

```text
evidence: logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt
agent_runtime_smoke_status=pass
12/12 required markers=True
process_observation_complete=True
baseline/new launcher cold start=1508/2598 ms; delta=+1090 ms
baseline/new launcher peak WS=132530176/140656640 bytes; delta=+8126464 bytes
agent runtime probe peak WS=227229696 bytes; baseline=0
baseline/new portable directory tree=169168604/441574251 bytes; delta=+272405647 bytes
```

Extracted release evidence：

```text
release: dist/releases/TraceUSB-Task7-AgentRuntime-20260717/
archive SHA256: 43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73
archive size: 157776637 bytes
release_package_status=pass
release_extract_smoke_status=pass
release_agent_runtime_smoke_status=pass
release_archive_contains_agent_runtime=True
release_archive_contains_agent_runtime_component=True
release_archive_contains_agent_runtime_license=True
release_cleanup_completed=True
checkpoint_conclusion=incomplete_evidence
```

Fresh extracted strict manifest 为 `4871` entries，missing/mismatch/unexpected 均为 `0`，component strict verifier pass。Archive sidecar 精确包含 lock/config 与 commit 目录下的 runtime、component、LICENSE、NOTICE 共 `6` 个文件；forbidden、mutable non-`.keep`、reparse 均为 `0`。Release 顶层只有 `6` 个文件、`0` 个目录，未发现 secret/probe state。该结果是 Task 7 Architecture Spike evidence，不是 product release-candidate 或 Task 8 Go。

## 5. 推进规则

1. 每个 Task 独立测试、独立提交，不修改正式 `/api/agent/chat`，直到 Task 8 得出 Go。
2. 遇到实现细节歧义时优先读 pinned source、现有 TraceUSB service 和计划，不依赖聊天记忆。
3. 任何 secret、credential、真实客户数据和完整环境变量不得进入 fixture、日志、报告或提交。
4. 不需要新授权、不会改变已确认产品边界的正常实现和验证直接推进。
5. 需要扩大权限、改变 Go/No-Go gate、修改正式 Agent API、引入新外部服务或改变用户已确认边界的事项，进入确认队列，不自行决定。
6. 每完成一个 Task，更新本看板、`CURRENT_STATE.md`、`ROADMAP.md` 和对应 plan evidence。

## 6. 确认队列

当前无待用户确认事项。

如后续出现，按以下格式追加，并继续推进其他不受影响的工作：

```text
[ID] 决策主题
背景：
候选：
Codex 推荐：
不确认的影响：
```

## 7. 滚动日志

### 2026-07-15 Task 2 capability 收口

- 完成 stable host-environment disable source audit。
- 完成 `request_user_input` / skills 正式配置关闭。
- Stable default 与 experimental comparator capability probe 均通过。
- 禁用 Tool 主动拒绝覆盖从 1 类扩展到 7 类。
- `component.json` validator 增加 patch 与当前 patched driver binary 的实际 SHA256 对照。
- Claude Code 反方审查有效建议已纳入；其旧 cargo-xwin 会话污染内容未作为架构事实采纳。
- 下一动作：完成 Task 2 最终 gates、提交，然后进入 Task 3 golden contract。

### 2026-07-16 Task 2 最终 Gate 补强

- 最终复核发现 `component.json` validator 对缺失 patched driver 的 `None` 结果仍可能放行，已改为必须严格等于 `True`，并增加 missing-driver contract test。
- Capability probe 的 CLI 默认值已从 experimental `environments: []` comparator 改为 stable `default`；comparator 只能显式选择。
- 实际 request 审计发现旧 `_extract_tool_names()` 只读取 function `name`，会漏掉 hosted `{"type":"web_search"}`。根因是 pinned runtime 在顶层 `web_search` 未设置时默认 `Cached`；已使用正式 `web_search = "disabled"`，并让提取器 fail-closed 检查所有 non-function tool type。
- 修复后的 stable preflight 实际 manifest 重新为 `[update_plan]`，`unexpected_tools=[]`，七类禁用 Tool rejection 全部为 `True`。
- 首次最终重建在链接末段因 `lld-link.exe` 未显式进入子进程 PATH 而失败，未覆盖旧 runtime/component。构建脚本现已显式接收/验证 repository-local LLVM bin，记录 clang/LLD version 并在 `finally` 恢复 PATH；增量重建随后通过。
- Task 3 的 Codex 独立协议审计与测试设计已完成；Claude 反方审查使用独立、无旧 cargo-xwin 污染的 review session，但因 `UNKNOWN_CERTIFICATE_VERIFICATION_ERROR` 无法连接 API，失败诊断已保存且不阻塞 Codex-only 实现。Task 3 实现仍等待 Task 2 最终提交。
- 最终 runtime SHA256 为 `651e457296842048336427dbb87e93c5d661894f82c02407509fcf2118c9a7b5`；patch SHA256 为 `9817713e5208295544d35ad2c74663f0d6d9dafdf50b03da045cba292cc06496`；patched driver SHA256 为 `d594e25332a71de652676b61c47e49b316cffa030d0073677b2f63bd1085a073`。
- Stable default、experimental comparator 和 Case-local probes 全部通过；Case-local `config.toml` 存在且 `auth.json` 不存在。Task 2 gates 完成，进入独立提交。

### 2026-07-16 Task 3 MiniMax golden contract

- Task 2 已独立提交为 `73ea4a9`，Task 3 未混入 runtime build commit。
- 先写 sanitized requests/streams/errors fixtures 和失败测试，确认缺失 domain/gateway 时为 RED；随后实现最小 typed wire model、纯 request translator、Anthropic SSE state machine 和可注入 HTTP transport。
- Responses request 中的 runtime model、reasoning/include、prompt cache key 和 client metadata 不发送给 MiniMax；provider model 与 max tokens 由 backend 注入。
- Namespace Tool 使用可逆 `namespace__name` alias，并对字符集、64 字符长度和 collision fail closed。
- Tool `partial_json` 原样拼接；malformed/non-object arguments 不生成 authoritative done/completed。
- Timeout、transport failure、provider error 和 cancellation 使用 bounded error/close 规则；API Key 只进入 `x-api-key` header，不进入 payload/event/fixture/error。
- Focused protocol tests 为 `30 passed`；fixture scan 验证 UTF-8/JSON/JSONL、synthetic provenance、无 credential marker 和本机路径。
- 真实 MiniMax network transcript、loopback capability、runtime→gateway→MCP 两轮闭环和 production API 仍未完成；这些限制已写入 protocol matrix，不能被 Task 3 pass 覆盖。

### 2026-07-16 Task 4 Stable MCP / Case Binding

- 新增独立 loopback Streamable HTTP MCP ASGI app；允许原生 client 不发送 `Origin`，只允许 loopback Origin，拒绝 remote/malformed Origin；所有合法无 `id` notification 返回空 HTTP 202。同步领域 handler 通过 threadpool 离开 ASGI event loop，notification liveness 和同 Case concurrent busy gate 已由 focused tests 证明。Internal app 未挂载正式生产 FastAPI app，也未迁移 `/api/agent/chat` runtime path。
- capability registry 只保存 SHA256 digest，并绑定 `case_id`、`run_id`、`runtime_instance_id`、expiry、generation、allowed tools、10-step budget 和 in-flight state；同一 Case 只允许一个 active owner，rotation 在旧 handler in-flight 时 fail closed。
- capability issuance 与 Tool dispatch 双层只允许 `case_status_read`、`windows_command_execute`；model-visible schema 不含 Case/path/cwd/command ID/capability。
- Command Tool 复用 TraceUSB `InvestigationToolRegistry -> execute_command()`；`CommandResult` additive 增加 `audit_id`，因此既有 `/api/commands/run` response 也 additive 返回该字段。`execute_command()` 所有调用路径的 child environment 不继承 `MiniMax_API_KEY` 或 `TRACEUSB_MCP_*`，原始 command/stdout/stderr bytes 不改写，不引入默认脱敏。
- `TraceUSBToolOutcomeV1` 同时生成 MCP `outputSchema` 与 `structuredContent`；执行后异常返回 `outcome_unknown` 和 possible side effects，不把已发生的 Command/File/DB 副作用写成全 false。
- 第 10 次成功 reservation 立即进入 session-layer `max_steps_reached`；第 11 次在 handler 前拒绝。权威 `InvestigationRun` terminal projection、`run_id` belongs-to-Case 校验和 crash/replay 仍属于 Task 5。
- JSON-RPC malformed params/id/notification、Origin policy、notification empty-202、event-loop liveness、超长 Tool name、pre-auth 后 rotate/revoke race、真实同 Case concurrent writer、hidden Tool 和 resource methods 均有 fail-closed/no-side-effect contract tests。
- 真实 pinned runtime probe 已扩展为 6 次 model request：三个 Codex MCP resource bookkeeping Tool、`case_status_read`、`windows_command_execute` 和 final completion。实际 manifest 为 `list_mcp_resource_templates`、`list_mcp_resources`、`mcp__traceusb.case_status_read`、`mcp__traceusb.windows_command_execute`、`read_mcp_resource`、`update_plan`。
- 6 次 Responses request 的 manifest、两个 TraceUSB wire schema 和 forbidden-field absence 均逐次精确一致；三个 resource Tool 实际调用 `resources/list`、`resources/templates/list`、`resources/read` 并精确返回 `-32601 Method not found`，领域 steps 保持 2，未获得任意 resource URI 内容。
- 两个 Tool result 通过 `TraceUSBToolOutcomeV1` strict JSON 校验。Probe 精确复验指定 Command 的 stdout/stderr bytes、Evidence JSON、组合 SHA256、portable abs/rel refs、三个 Artifact file SHA256、ToolOutcome、Command/Evidence DB、Audit DB/日志和 Case linkage；同时确认 capability 不进入 model requests、Case/runtime state 或 runtime stdout/stderr，且没有 `auth.json`。证据：`logs/architecture_spikes/task4-agent-mcp-runtime-probe.json`，`status=pass`。
- Expanded Task 4 focused tests 为 `120 passed, 1 warning`；backend full regression 为 `940 passed, 1 warning`；`python scripts/check_docs_governance.py`、Python compile 和 `git diff --check` 均通过。
- Claude 外部反方审查只尝试一次，900 秒超时；诊断保存在 `logs/claude_reviews/task4-agent-mcp-review.md`。外部审查不可用未被写成 Claude pass，也不替代本地 source/test/runtime evidence。
- 真实 MiniMax network round trip 仍未执行；当前 runtime probe 使用 deterministic fake Responses server，不能扩大解释为真实 provider 闭环。
- Task 4 已满足 transport、Case binding 与 Evidence/Audit 链的独立完成条件；下一任务是 Task 5 Runtime Events、Durable Projection 与 Crash Recovery，不在 Task 4 提前伪造 durable Run terminal/replay evidence。
- 最终只读审查保留两个 Task 5 前置 P1：当前 Command ToolOutcome 只有 exit/hash/path refs，模型尚不能读取 bounded stdout/stderr 来规划后续步骤；Command 最大 180 秒与 probe MCP Tool deadline 同为 180 秒，缺少 transport 收尾余量。Task 5 必须先补 model-visible、secret-safe 的 bounded output preview，并让 MCP deadline 严格大于 Command timeout，随后才能声明 2–10 步动态调查语义可用。

### 2026-07-16 Task 5 Preflight semantic gates

- `windows_command_execute` 的 strict ToolOutcome 新增 `stdout_preview` / `stderr_preview`：每项记录原始 `byte_count`、`encoding=utf-8-errors-replace`、`truncated`、最多 1000 字符的 `head` 和最多 1000 字符的 `tail`；短输出只使用 `head`。
- Preview 只清理系统 `MiniMax_API_KEY` 名称/值与 `TRACEUSB_MCP_*` assignment，不默认清理客户 password、token、路径或安全日志内容。Command stdout/stderr 原始 bytes、Evidence JSON、SHA256 和 Artifact hash 不回写、不改写。
- `WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS=180` 成为 runtime Command schema 的共享上限；真实 MCP config 使用 `tool_timeout_sec=240`，固定保留 60 秒 transport/serialization 收尾余量。
- Expanded focused tests 为 `127 passed, 1 warning`，backend full regression 为 `947 passed, 1 warning`。真实 pinned runtime probe 再次为 `status=pass`：`model_request_count=6`，`tool_outcome_exact=true`，`command_preview_marker_present=true`，timeout schema `180`、MCP deadline `240`、margin `60` 且 exact checks 全部通过。证据继续覆盖到 ignored `logs/architecture_spikes/task4-agent-mcp-runtime-probe.json`。
- 该 Preflight 只关闭“模型可以在 strict ToolOutcome 中读取 Command 内容”和 transport deadline Gate；不等于 durable projection、crash/replay、真实 MiniMax network 或正式 `/api/agent/chat` migration 已完成。

### 2026-07-16 Task 5 durable design freeze

- Codex 先独立审计 pinned runtime、现有 migration/domain/store/MCP/Command path，再冻结“极小 source correlation patch + additive schema V2 + 独立 `RuntimeProjectionStorePort`”；没有让 Claude 先提出方案。
- Pinned source 证明 `McpToolCall.id` 是 model/runtime `call_id`，custom MCP 已有 thread/turn metadata 但缺 call ID；因此只为 server `traceusb` 注入 model-hidden `_meta["traceusb/runtimeCallId"]`。FIFO、时间窗口、transport request id、rollout bridge UUID 和 model-visible arguments 均不作为 identity。
- 一个 InvestigationRun 对应一个 Codex Turn。V1 migration/checksum 与 legacy fixed-plan Store 保持不变；V2 增加 runtime refs、owner generation/PID、完整 `outcome_json` 和 terminal refs。
- `validated -> running` commit 是副作用 point-of-no-return；不持有数据库写事务等待 Command。首次 MCP 返回从 commit 后 durable outcome 重建，terminal completed call 仍可 exact replay。
- Command 使用 deterministic `command_id` 与 `prompt_context_id=tool_call_id`；完整 Command/Evidence/Artifact/Audit 链可创建 completed reconciliation attempt，但只重建 outcome、不重跑。read unknown 仅显式 policy 可创建新执行 attempt，write/command unknown 永不自动重新执行。
- owner 使用 UUID + Case-monotonic generation + expiry，heartbeat 覆盖 180 秒 Command；PID 只诊断，stale generation completion 拒绝。10-step 计数转为 durable authority。
- Terminal Artifact 使用 `AGTURN-<run_id>.json`、atomic replace 和 validate-and-adopt；通用 Outbox、完整 runtime event tables 与正式 Agent API migration 延后。
- Claude 事后反方审查使用独立 Task 5 session，只返回拒绝语，没有任何技术 finding。该结果记录为 external review unavailable，不是 pass；不再重复调用，继续以本地源码和测试证据推进。

### 2026-07-17 Task 5 Runtime Projection / Recovery 收口

- additive migration V2 已加入 runtime Thread/Turn/Call refs、Case-monotonic owner generation、observed PID、完整 secret-safe `outcome_json` 和 deterministic terminal Artifact/Audit refs；V1 statements/checksum 与 legacy fixed-plan Store invariant 未修改。
- `RuntimeEventProjector + SQLiteRuntimeProjectionStore + AgentMcpToolBridge + AgentRuntimeProcess` 已完成 HTTP-first/stdio-first correlation、动态 Step/attempt、owner lease/heartbeat、stale generation rejection、completed exact replay、Command chain reconciliation、terminal validate-and-adopt、Audit mirror repair和 strict JSONL supervision。
- Store-level `retry_runtime_read_call(...)` 只供未来可信恢复控制面调用；调用该专用方法本身即表示显式 `retry_safe` 决策。当前 Bridge/API 不调用该 read 原语，因此 read unknown 的 runtime 重送不会自动创建 attempt 2。Command unknown 的 exact replay 会自动校验完整 durable chain：链完整时创建 completed reconciliation attempt 2 但不重新执行，链不完整时保持 unresolved。
- Cut 5+8 新增 deterministic fake stdio child + 两次真实 `AgentRuntimeProcess` 的 backend/runtime abstraction restart、`thread/resume` 与旧 ToolCall exact replay；Command 只执行一次，Step/attempt 不增加。
- Crash evidence 分三层：patched runtime + deterministic fake Responses server happy path；deterministic fault injection / abstraction restart；尚未完成的 live MiniMax 与真实 pinned-runtime/Windows Command process-kill。不得写成“8/8 真实 crash/resume 已验证”。
- 终审修复两个 Case isolation P1：正常 Command managed outputs 与 crash reconciliation 都拒绝 descendant junction/reparse alias，历史跨 Case alias chain 保持 `UNRESOLVED`、attempt 1 且不生成 ArtifactRef。
- 终审修复 secret boundary：Store 每个写事务加载当前 MiniMax key，Projector 每个 event/finalize 合并当前 key 并保留旧 key，同时重清洗 cached narrative、严格校验并原子修复既有 pending checkpoint；Turn 内 key 轮换不会进入 pending/terminal Artifact。
- Fresh Task 5 focused aggregate：`311 passed, 1 warning`。Legacy fixed-plan / Coordinator 邻接集：`167 passed, 1 warning`。Backend full regression：`1123 passed, 1 warning`。
- Fresh patched runtime durable probe：`status=pass`、`model_request_count=6`、2 Steps / 2 completed ToolCalls、terminal completed、correlation/outcome/owner/Artifact/Audit/Command executed once 全部通过。绝对 probe root：`build/agent-runtime-probes/task5-durable-final-20260717T011300000`；证据：`logs/architecture_spikes/task5-agent-mcp-durable-runtime-probe.json`。
- Fresh capability/component probe：`status=pass`、model-visible manifest 仅 `update_plan`、七类 disabled Tool 全部主动拒绝、source patch/binary/toolchain provenance 全部通过。State root：`build/agent-runtime-probes/task5-capabilities-final-20260717T011300000/codex-home`；证据：`logs/architecture_spikes/task5-runtime-capabilities.json`。
- 新增 path-scoped `.gitattributes`，只让 `runtime/agent/patches/*.patch` 的 unified-diff context prefix 不被仓库自身 `git diff --check` 当成 raw trailing whitespace；构建脚本对应用后的 Codex source 仍执行 `git apply --whitespace=error-all` 和 source-stage `git diff --check`，未放宽实际 Rust source 校验。
- 正式 `/api/agent/chat` 未迁移；live MiniMax network round trip、真实 pinned-runtime/process kill、真实 SSD/cross-host 均未声明完成。Task 5 收口时的下一任务为 Task 6 Claim Gate。

### 2026-07-17 Task 6 Claim Gate 实现与 focused verification

- `claim_propose@1.0.0` 已接入 Spike MCP/domain Tool allowlist；model-visible input 只包含 `text`、`requested_classification`、`evidence_ids` 和 `source_tool_call_ids`，不包含 Case、Run、capability、路径或 cwd。Case/Run/当前 durable ToolCall 继续由服务端绑定，Service 在写 Audit 前要求 typed proposal 与当前 running durable ToolCall canonical input 完全一致。
- Claim 决策矩阵已落地：`confirmed + valid Evidence` 为 `accepted/confirmed`；`confirmed + empty Evidence` 为 `downgraded/hypothesis`；伪造、跨 Case、metadata/path/hash 不可验证、descendant junction/reparse alias、未被 source durable outcome 观察的 Evidence 均为 `rejected`。`advisory` / `hypothesis` 可以 accepted，但永远不是 confirmed surface input。
- `source_tool_call_ids` 同时接受 runtime call ID 与 durable ToolCall ID，先唯一解析、规范化并去重为 latest durable ToolCall ID；跨 Run、未知、歧义、自引用、当前 Claim 之后、非 latest attempt 或非 completed source 均 fail closed。
- Evidence provenance 的 Spike 语义是“当前 Run 的 prior completed source durable outcome 已观察并返回该 Evidence”，不是“source ToolCall 创建了 Evidence”。因此未采纳 Claude 提出的 `Evidence.created_by_tool_call_id` 双向 creator attestation：现有 Case Evidence 可以先由导入/Command 等路径创建，再被只读 Tool 观察，且当前 Evidence schema 没有该 creator 字段。实现改为同时校验 source ToolCall 的 durable `evidence_refs`、durable ToolOutcome 的 exact refs 和既有 Evidence Gate。
- `claim_id=AGCLAIM-<digest>`、`audit_id=AUD-AGCLAIM-<digest>` 为确定性 ID；Audit 使用 `agent.claim.proposed` DB-first 写入并幂等镜像 `audit.log`。Spike 不新增 `investigation_claims` table，projection 只保存在 Audit details 与完成后的 durable `ToolOutcome.details.claim_projection`。
- 采纳 Claude 的 Audit orphan 建议，并经独立代码审计进一步收紧：confirmed factory 只接收 Store 与 Case/Run/ToolCall identity，store-backed 重读 ToolCall/ToolOutcome/Audit，复验原始 durable input、prior source outcomes 和当前 Evidence Gate，再构造 canonical immutable wrapper。caller-forged input、raw projection、孤立 Audit、post-accept Evidence/Audit mutation 均不能进入 adapter。Audit 已写、ToolOutcome completion 失败的 fault injection 结果为 `outcome_unknown`，不自动重放，也不产生 confirmed input。
- 自由 assistant narrative 即使使用“已经确认”等肯定措辞，terminal Agent Turn artifact 仍固定 `advisory=true`、`confirmed_fact=false`。Report/Graph adapter 目前只是隔离的 typed input contract；`reports.py`、Graph service/DB、既有正式 `/api/agent/chat` 均未迁移或消费它。
- 暂不采纳 Claude 对 `evidence_gate_status` 二值化的替代方案。Task 6 保留 `passed/downgraded/rejected/not_applicable`，分别表示 accepted confirmed、confirmed downgrade、invalid Claim 和 accepted advisory/hypothesis，以避免在 Spike 中改写既有 durable 状态语义。
- Fresh focused verification：`backend/tests/test_investigation_claims.py` 为 `23 passed`；Task 6 邻接 aggregate 为 `308 passed, 1 warning`；legacy API/Coordinator/Report/Review/Traceability 隔离集为 `52 passed, 1 warning`。除 cross-Run source 与 source ToolCall record/durable outcome mismatch 外，还覆盖 Service proposal/durable input binding、store-backed verifier 拒绝 caller-forged input、detached projection mutation 隔离，以及 accepted 后 Evidence/Audit mutation 在下一次验证时 fail closed。Backend full regression、docs governance、fresh runtime probe、compile/diff/secret scan 和 Task 6 独立提交仍待主智能体完成；在这些 Gate 完成前 Task 6 保持 `verification`，不得写成 production migration completed。

### 2026-07-17 Task 6 final Gate hardening

- 修复 Runtime/Store/EvidenceGate mixed-authority 绕过：三者在 Service 构造和使用时必须解析到同一 canonical `TRACEUSB_HOME`；store-backed verifier 在 Runtime/Store Home 不一致时直接返回 `None`。
- 新增 Home A/B adversarial regression：A 保存合法 completed confirmed Claim；复制到 B 后替换 Evidence bytes 并同步 B 的 size/SHA256/absolute path；`runtime_b + store_a` 组合仍必须 fail closed。
- authority Store 的 DB/path 不可用时 confirmed factory 返回 `None`；不会把存储故障升级为 verified Claim。
- 没有 durable RuntimeEventProjector 的旧 Bridge 现在不展示、不执行 `claim_propose`，并在 step reservation 前拒绝，避免暴露不可完成的 Claim Tool 或消耗 step。
- Final 分层验证：Claim `39 passed`；MCP Tool `70 passed, 1 warning`；Task 6 adjacency aggregate `171 passed, 1 warning`；legacy surface focused subset `28 passed, 1 warning`；build contract `31 passed`；backend full regression `1182 passed, 1 warning`。
- 新增 post-ensure secret rotation 回归：新 secret 在 durable ensure 返回后生效时，Command child 不启动，ToolCall 从 `running` 保守收束为 `outcome_unknown`，不遗留 `validated` call，session in-flight slot 正常释放。
- Fresh real pinned runtime probe：`logs/architecture_spikes/task6-agent-mcp-claim-runtime-probe.json` 为 `status=pass`、`model_request_count=7`、3 个 durable Steps/ToolCalls；probe root 为 `build/agent-runtime-probes/task6-claim-final-20260717T053536`。三个 MCP resource bookkeeping calls 精确 fail closed；Case read、Windows Command、Claim、terminal narrative 全链实际完成。Claim Evidence Gate、projection、DB Audit、`audit.log` mirror、store-backed Report/Graph adapter、final narrative advisory/not-confirmed 和 capability/auth isolation 全部为 true。
- `compileall`、docs governance、`git diff --check`、仓库全部 7 个 PowerShell 脚本 parser 和当前环境 Key 静默扫描均通过；当前 Key 在 diff、源码/文档、probe JSON 与 probe root 产物中均无 exact match。
- 正式 `/api/agent/chat`、legacy Report/Graph consumption、live MiniMax network、真实 process-kill、Task 7 packaging 与真实 SSD/cross-host 仍未迁移或声明完成。Task 6 已按独立提交边界收口为 `completed`。

### 2026-07-17 Task 7 Sidecar Packaging / Real Launcher Smoke

- `build_portable.ps1` 已把 pinned runtime 作为 `runtime/agent/<commit>/` versioned sidecar 复制，复制前运行完整 component provenance validator，复制后重新验证 binary/config/source patch/driver/LICENSE/NOTICE 与 source lock；runtime 不进入 PyInstaller onefile。
- `package_release.ps1` 不再复制整个 portable source tree，而是从静态 allowlist 重建 staging。`cases`、`logs`、`audit`、`exports` 等 mutable root 只创建 `.keep`；credential/token/session/cache、空 forbidden directory、`auth.json`、`local.env`、Codex state、reparse point、Windows 尾随点/DOS reserved device `ReleaseName`、SourceHome/Checkpoint overlap 和 Source/Output/Work overlap 均 fail closed。Clean build 删除旧 output 时不沿 junction target 递归。
- Launcher backend 已改为显式 environment allowlist，保留 backend 所需 MiniMax key 和 Windows/Python/代理/证书变量，丢弃宿主 Codex/OpenAI/Anthropic/MCP state，并固定 `CODEX_EXEC_SERVER_URL=none`。`TRACEUSB_FAKE_MINIMAX_RESPONSES` 只能从 `smoke_portable.py` 的显式 test-only 参数注入。
- Windows launcher 使用 Job Object `KILL_ON_JOB_CLOSE` 管理 backend 进程树；browser-open 抛出异常时也关闭 Job handle、终止并等待 backend tree。Agent smoke 使用 stale-JSON 防护、唯一 probe state、完整进程观测和 PyInstaller 双 bootloader 清理；`-RequireAgentRuntime` 禁止跳过 extract smoke 或真实 launcher smoke。
- 首次 package 的 extracted Agent smoke 因长 ProbeRoot 触发 terminal Artifact atomic temp path 接近/超过传统 `MAX_PATH` 而失败；probe root 已缩短为 release workdir 下的 `ar`。证据仍留在 workdir，release 目录和 ZIP 不包含 probe tree。
- 最新对比 smoke `logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt` 为 pass：12/12 markers、完整进程观测、Case isolation、Command Evidence chain、completed replay、key/auth isolation 与 process cleanup 全部通过；cold start `1508 -> 2598 ms`、launcher peak WS `132530176 -> 140656640` bytes、runtime probe peak `227229696` bytes（baseline `0`）和 portable tree `169168604 -> 441574251` bytes。
- Release `TraceUSB-Task7-AgentRuntime-20260717` 的 archive SHA256 为 `43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73`，大小 `157776637` bytes；package、extract relocation、extracted Agent Runtime smoke、archive content 与 cleanup 均为 pass。Fresh extracted strict manifest `4871` entries、missing/mismatch/unexpected `0/0/0`，component strict verifier pass；forbidden、mutable non-`.keep`、probe、reparse 均为 `0`，agent exact `6`，release 顶层 `6` 文件/`0` 目录。11 个 shipped implementation/design/provenance 文件 repo/portable/ZIP 逐哈希一致。
- 当前 release manifest 的 `checkpoint_conclusion=incomplete_evidence`。正式 `/api/agent/chat`、legacy Report/Graph、live MiniMax、真实 pinned-runtime/Windows Command process-kill、真实 SSD/cross-host 都未迁移或声明完成；Task 8 仍须显式处置 Full-Access Command 的 secret 主动变换/外写/网络外传风险。
- Artifact-specific SHA256、archive/portable size 与性能数值只写入 ZIP 外 sidecar/manifest/smoke/worklog；随包 `docs/design/21`、`25` 只冻结 contract 和外部证据指针，避免 ZIP 自引用循环。
- Task 7 最终 focused 为 `156 passed`，backend full regression 为 `1206 passed, 1 warning`；frontend build、PyInstaller clean build、Python compileall、8 个 PowerShell parser、docs governance、diff check 与 secret scan 全部通过。Task 7 已按独立切片收口为 `completed`，本切片没有进入 Task 8。
