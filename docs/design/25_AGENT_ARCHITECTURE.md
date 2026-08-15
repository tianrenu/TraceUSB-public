# 25_AGENT_ARCHITECTURE.md：AI 对话主控与工具编排架构

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 设计定位

TraceUSB 下一阶段采用 `Agent-first` 产品范式：默认入口是 `AI Investigation Console`，用户通过自然语言描述调查目标，AI 负责规划、调用工具、执行操作、整理证据、解释阻塞并给出下一步建议。

本架构不推翻当前已实现能力。现有 Evidence、Graph、Task、Command、Notebook、Report、Archive 等能力被纳入 Tool Registry，成为 AI 可调用的工具。现有页面继续保留，但定位从主流程入口调整为 inspector / viewer / settings。

人机职责进一步定义为“AI 主控、Evidence-constrained、Human-as-Field-Interface”：Runtime 自动化规划、Tool orchestration 和 durable context，Operator 继续承担物理访问、设备操作、授权、事实确认与最终交付。该工作流使用动态可重入 phase concepts，不建立固定 Wizard；证据语义、field action 组合和 Golden Scenario 见 [26_HUMAN_AI_INVESTIGATION_WORKFLOW.md](26_HUMAN_AI_INVESTIGATION_WORKFLOW.md)。

### 1.1 2026-07-15 Codex CLI-derived Runtime Spike

用户批准先验证基于 Apache-2.0 开源 `openai/codex` Codex CLI 源码构建 `traceusb-agent-runtime.exe`，复用通用 Agent Loop、conversation context、streaming 和 tool orchestration。该方向不使用闭源 Codex App、Codex Cloud、ChatGPT 登录、个人 `auth.json` 或 Python Codex SDK。

Spike 采用以下权威边界：

* Codex-derived runtime 负责 Thread/Turn、模型上下文和动态 Agent Loop。
* TraceUSB 继续作为 InvestigationRun、动态 Step、ToolCall、Evidence、Command、Audit、Artifact、Claim 和 replay decision 的 single writer。
* 控制面使用 stable stdio JSONL；调查 Tool 优先使用 stable MCP transport，不依赖 experimental `dynamicTools`。
* Runtime 不获得 host execution environment；Windows command 只能通过 TraceUSB Command Executor。
* Runtime 自由 narrative 永远是 advisory；confirmed fact 只能通过 `claim_propose` 和 Evidence Gate 产生。
* 原 Task 6 自研 Coordinator 已冻结到 `codex/task6-durable-coordinator-snapshot@b4a09fd`，只作为 Spike No-Go 回退。

截至 2026-07-16，Spike Task 1–2 已完成：pinned source audit、最小 Windows runtime build、component provenance 和 stable default capability manifest 均通过。Runtime 通过 `CODEX_EXEC_SERVER_URL=none` 启动为无 host environment 模式，并用顶层 `web_search = "disabled"` 移除默认 Cached hosted tool；fail-closed probe 同时审计 function name 与 hosted tool type，model-visible Tool 只剩已审计的 `update_plan`。shell、exec、apply_patch、view_image、web、request_user_input 和 skills 的主动调用均被 deterministic rejection。Task 2 的证据只证明可以继续协议 Spike，不代表生产迁移或完整调查闭环完成。

Spike Task 3 已完成最小 MiniMax protocol golden contract：Codex Responses request 通过纯 translator 映射到 Anthropic-compatible Messages，Anthropic SSE 通过确定性 state machine 还原 text/function-call Responses events；Tool result continuation、raw `partial_json`、stop/usage/error/cancellation 和 secret-free transport 已由 sanitized synthetic fixtures 验证。普通 function argument delta 会被 pinned parser 忽略，因此最终 `response.output_item.done.arguments` 是唯一权威 Tool 输入。真实 MiniMax network round trip、loopback capability、Case-bound MCP 和 production API migration 尚未完成。

Spike Task 4 已完成 stable MCP Tool Bridge 的实现与真实 pinned runtime probe。Backend 通过短生命周期 bearer capability 在服务端绑定 Case/Run/runtime instance，只开放 `case_status_read` 与 `windows_command_execute`；同一 Case 只有一个 active runtime owner，领域 Tool handler in-flight 时拒绝 rotation 和并发领域调用。Internal MCP 只接受 loopback client，允许原生 client 不发送 `Origin`，但拒绝非 loopback 或 malformed Origin；合法无 `id` notification 返回空 HTTP 202，同步领域 handler 通过 threadpool 离开 ASGI event loop。上述 transport 行为由 expanded focused tests 证明，不是 runtime probe 字段。

Command 必须复用 TraceUSB Command Executor。`CommandResult` additive 增加 `audit_id`，因此既有 `/api/commands/run` response 也 additive 返回该字段；`execute_command()` 的所有调用路径都让 child environment 排除 `MiniMax_API_KEY` 与 `TRACEUSB_MCP_*`。原始 command/stdout/stderr Evidence bytes 不改写，不引入默认脱敏。正式 `/api/agent/chat` 的 runtime path 未迁移。实际 runtime manifest 还固定包含 `list_mcp_resources`、`list_mcp_resource_templates`、`read_mcp_resource` 三个 Codex read-only bookkeeping Tool 和 `update_plan`；前三者已主动调用 internal server 的 resource methods 并精确以 `-32601 Method not found` fail closed，不能访问任意 resource URI，也不消耗领域 step。

Task 4 probe 使用 deterministic fake Responses server 完成 6 次 model request，并实际完成 Case read 与 Windows command 两个 MCP Tool calls。6 次 request 的 manifest 与两个 TraceUSB wire schema 均逐次精确一致，server-bound 字段逐次缺席；Tool result 通过 `TraceUSBToolOutcomeV1` strict JSON 校验。指定 Command 的 stdout/stderr bytes、Evidence JSON、组合 SHA256、portable refs、三个 Artifact hash、ToolOutcome、Command/Evidence DB、Audit DB/日志和 Case linkage 全部精确通过；capability 不在 model requests、Case/runtime state 或 runtime stdout/stderr 中，且没有 `auth.json`。Expanded Task 4 focused tests 为 `120 passed, 1 warning`，backend full regression 为 `940 passed, 1 warning`。该证据不是最终 MiniMax network round trip。10-step 目前只在 session/pre-execution gate 证明；Task 5 必须把动态 ToolCall、terminal state、run ownership、in-flight/recovery 和 replay decision 投影到 durable InvestigationRun/ToolCall state。

Task 5 已完成 runtime events、durable projection 与 recovery Spike 实现。Preflight 提供 model-visible、secret-safe 的 bounded `stdout_preview` / `stderr_preview`，保留原始 byte count、encoding/truncation 标记和最多各 1000 字符的 head/tail；原始 stdout/stderr Evidence bytes 不改写。系统 MiniMax key/name 与 `TRACEUSB_MCP_*` assignment 不进入 preview，但不对客户数据做默认脱敏。MCP Tool deadline 为 240 秒，相对 Command 180 秒上限固定保留 60 秒 transport/serialization 余量。

实现采用“极小 pinned-source correlation patch + additive schema V2 + 独立 `RuntimeProjectionStorePort`”。普通 custom MCP 缺少 model/runtime `call_id`，因此 derived runtime 只为 server `traceusb` 在 model-hidden `_meta` 注入 `traceusb/runtimeCallId`；HTTP MCP 与 stdio event 任一先到都以 `case_id + run_id + thread_id + turn_id + call_id` 幂等收敛，Tool/version/input hash 不一致 fail closed。一个 Run 对应一个 Codex Turn；legacy fixed-plan Store 不放宽。

V2 只追加 runtime thread/turn/call refs、Case-monotonic owner generation、observed PID、完整 secret-safe `outcome_json` 和 terminal Artifact/Audit refs。`validated -> running` 的短事务 commit 是副作用 point-of-no-return，Command 使用由 `tool_call_id` 确定的 command ID 和 prompt context；完整 Evidence/Audit/Artifact 链可在 crash 后重建 outcome，但 completed command 与 unknown write/command 都不得自动重跑。Owner heartbeat 覆盖 180 秒 Command，stale generation completion 拒绝；第 10 个 durable Step 可执行，第 11 个在 handler 前拒绝。Terminal Artifact 使用 deterministic `AGTURN-<run_id>.json`、atomic replace 和 validate-and-adopt。Case descendant junction/reparse alias 在正常写入和 crash reconciliation 两侧均 fail closed；Projector 在每个 event/finalize 前刷新当前 MiniMax key，同时保留旧 key 作为 secret set。

Task 5 证据必须按层级解释：第一层是真实 patched runtime 加 deterministic fake Responses server 的 6-request happy path，证明 stdio/MCP correlation、两个 durable Steps、terminal Artifact/Audit、Command/Evidence 链和 capability isolation；第二层是 deterministic fault injection、Store/backend/runtime abstraction restart、fake stdio child 与 `thread/resume` exact replay；第三层的 live MiniMax network round trip、真实 pinned-runtime/process kill 和 Windows Command 子进程启动后 kill 仍未完成。不得把前两层写成“8/8 真实 crash/resume 已验证”。Fresh Task 5 focused aggregate 为 `311 passed, 1 warning`，backend full regression 为 `1123 passed, 1 warning`，durable runtime 与 capability/component 两条 fresh probes 均为 pass。Store 虽提供专用 `retry_runtime_read_call(...)` 原语，但调用该方法本身就表示可信控制面已经作出显式 `retry_safe` 决策；当前 Bridge/API 没有该 read policy 入口，因此 read unknown 的 runtime 重送不会自动创建 attempt 2。Command unknown 的 exact replay 会自动校验完整 durable chain：链完整时创建 completed reconciliation attempt 2 但绝不重新执行 Command，链不完整时保持 unresolved。正式 `/api/agent/chat`、通用 Outbox 与完整 runtime event schema 仍不在 Task 5 范围。

Task 6 已完成 `claim_propose` 的 Spike 实现、本地 final Gate verification 和独立提交边界。Runtime 可提出结构化 Claim，但 TraceUSB 只在当前 Run 的 prior completed source ToolCalls、durable ToolOutcome Evidence refs 和既有 Evidence Gate 同时通过时接受 confirmed Claim。Runtime call ID 与 durable ToolCall ID 都可作为 source alias，服务层必须唯一解析并规范化为 latest durable ToolCall ID；跨 Run、未知、歧义、自引用、非 latest 或非 completed source 均拒绝。`confirmed + empty Evidence` 降级为 hypothesis；伪造、跨 Case、metadata/path/hash 不可恢复或 descendant junction/reparse alias Evidence 均拒绝。

Task 6 不新增 Claim table。`traceusb.claim_projection.v1` 保存在 completed durable `ToolOutcome.details.claim_projection`，确定性 `agent.claim.proposed` Audit 作为审计镜像；Audit 本身不是 confirmed authority。Report/Graph confirmed adapter 只接收由 store-backed durable reload 验证 completed ToolCall、`evidence_gate_status=passed`、completed ToolOutcome、exact Claim/Audit ID 与 Evidence/Audit refs 后构造的 opaque verified projection；caller 不能注入 ToolCall/ToolOutcome 作为 authority。Claim Service 的 Runtime、Store 与 EvidenceGate 必须解析到同一 canonical `TRACEUSB_HOME`，store-backed factory 也拒绝 Runtime/Store mixed Home；authority DB/path 不可用时只返回 empty verified input。每次构造 verified input 都重新检查当前 Evidence/Audit，接受后发生的篡改会让下一次验证 fail closed；caller 修改 factory 返回的 detached projection 也不能改变 wrapper authority。没有 durable RuntimeEventProjector 的旧 Bridge 不展示或执行 `claim_propose`，且不会消耗领域 step。raw projection、孤立 Audit、`outcome_unknown`、downgraded/rejected Claim 和自由 assistant narrative 都不能进入该 adapter。

Fresh Task 6 evidence：Claim focused `39 passed`；MCP Tool focused `70 passed, 1 warning`；邻接 aggregate `171 passed, 1 warning`；legacy API/Coordinator/Report/Review/Traceability focused subset `28 passed, 1 warning`；build contract `31 passed`；backend full regression `1182 passed, 1 warning`。真实 pinned runtime + deterministic fake Responses server probe 位于 `build/agent-runtime-probes/task6-claim-final-20260717T053536`，结果为 `status=pass`、7 次 model requests、3 个 durable Steps/ToolCalls，并实际执行 `case_status_read`、`windows_command_execute` 与 `claim_propose`；Claim Evidence Gate、DB Audit、`audit.log` mirror、store-backed confirmed adapter 与 final narrative advisory boundary 全部通过。该 adapter 仍只是 Spike contract，legacy `reports.py`、Graph service/DB 和正式 `/api/agent/chat` 尚未迁移或消费它；Task 6 独立收口不表示生产迁移或完整 Spike 已完成。

Task 6 的 exact-value secret 清理只约束已知当前值和 Turn 内保留值的意外明文持久化，不是完整产品安全边界。Initial Full-Access Command 仍可主动编码或变换系统 secret、写入 `TRACEUSB_HOME` 外部路径，或经网络外传；蓄意变换后的值无法由 exact-value 清理可靠识别。该残余风险必须进入 Task 8 Go/No-Go 的显式接受、缓解或 No-Go 决策，不能由 Task 6 pass 覆盖。

Task 7 已完成 sidecar packaging 与真实 launcher 核心 Gate。Runtime 以 `runtime/agent/<pinned-commit>/` versioned sidecar 交付，不进入 PyInstaller onefile；build/release pipeline 复验 binary/config/source patch/driver/LICENSE/NOTICE provenance，并从静态 allowlist 重建 release staging。mutable Case/log/audit/export root 只保留 `.keep`；session/cache/credential/token、`auth.json`、`local.env`、Codex state、空 forbidden directory 和 reparse point 均被拒绝。SourceHome/Checkpoint overlap、Source/Output/Work overlap、reparse ancestor，以及带 Windows 尾随点别名或 DOS reserved device basename 的 unsafe `ReleaseName` 均 fail closed；clean build 删除旧 output 时不沿 junction target 递归。Launcher backend 使用显式 environment allowlist，强制 `CODEX_EXEC_SERVER_URL=none`，不继承宿主 Codex/OpenAI/Anthropic/MCP state；fake MiniMax response 只能由 portable smoke 的显式 test-only 参数注入。Windows Job Object 使用 `KILL_ON_JOB_CLOSE` 管理 backend 进程树，browser-open 异常也必须触发 backend tree cleanup。

真实 packaged-launcher 对比 smoke、extracted release manifest、`.zip.sha256`、strict manifest/component/hygiene 结果和最终回归计数均已通过，并保存在 ZIP 外的 `logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt`、`dist/releases/TraceUSB-Task7-AgentRuntime-20260717/` 与 `docs/dev/CODEX_RUNTIME_SPIKE_WORKLOG.md`。本文会随 portable 进入 ZIP，因此不硬编码当前 artifact 自身的 SHA256、archive/portable size 或性能数值；外部 `.zip.sha256` 与 `release_manifest.json` 是每次 release 的权威 artifact-specific 记录。当前 checkpoint 仍为 `incomplete_evidence`，所以这只是 Task 7 Spike evidence，不是产品 release-candidate 或 Task 8 Go 结论。

Task 7 的 focused/backend regression、frontend build、PyInstaller、compileall、PowerShell parser、docs governance、diff 与 secret Gate 均通过，精确计数记录在 ZIP 外 worklog。Task 7 因此已完成并保持为独立提交边界；该 Task 7 commit 没有混入后续决策文档。

Task 7 不改变前述未迁移边界：正式 `/api/agent/chat` 和 legacy Report/Graph 仍未消费 Codex-derived runtime/verified Claim adapter；live MiniMax network round trip、Task 5 所述真实 pinned-runtime/Windows Command process-kill matrix、真实 SSD/cross-host 仍未验证。后续 Task 8 已在下文单独冻结 Full-Access Command 风险处置与架构决策。

Task 8 已于 2026-07-18 完成 evidence freeze，正式结论为 **GO**：Codex CLI-derived runtime 被选为下一阶段 Agent Loop 目标架构，可以进入一份独立的 production migration design/plan。权威结论见 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md`。该 GO 只允许开始迁移设计，不表示正式 `/api/agent/chat`、legacy Report/Graph、live MiniMax、真实 process-kill 或产品 release 已完成。

Full-Access Command 的 secret 主动编码/变换、`TRACEUSB_HOME` 外写和网络外传风险只在 Initial Full-Access Prototype 的授权现场、受控操作员边界内接受；它继续阻断不可信 prompt、互联网暴露、无人值守客户环境和商业/default production 安全声明。Production migration 已补 live MiniMax Tool continuation 与真实 pinned-runtime/Windows Command kill evidence；产品化安全减法仍另行设计。

Spike 设计与实施计划：

* `docs/superpowers/specs/2026-07-15-traceusb-codex-cli-runtime-spike-design.md`
* `docs/superpowers/plans/2026-07-15-traceusb-codex-cli-runtime-spike.md`

Task 8 GO 不表示正式 `/api/agent/chat` 已切换 runtime，也不表示 AI 主控完整调查闭环已完成迁移；下一步必须先建立独立 production migration design/plan。

### 1.2 Production migration live evidence（2026-07-20）

Production migration 已在故意未注册的 `CodexRuntimeAgentChatBackend` preview 路径完成 synthetic live Command→Claim Gate：真实 MiniMax exactly once 调用 `windows_command_execute`，从 strict ToolOutcome 读取 Evidence ID 与 durable `details.source_tool_call_id`，再 exactly once 调用 `claim_propose`。TraceUSB Evidence Gate 接受 confirmed Claim，Runtime 自动幂等投影 Graph，Final Report 自动发现同一 Case 的 verified Claim；terminal marker、secret scan 与“不持久化 raw provider content”同时通过。证据入口为 `scripts/probe_live_codex_command_claim.py`，ignored 结果为 `logs/architecture_spikes/live-codex-command-claim.json`。

该适配只把真实 durable source ID 暴露给模型并明确 Tool 使用说明，不降低 Evidence Gate、不允许 narrative 升级为事实。后续 failure probe 又证明 actual MiniMax endpoint timeout 映射为 bounded `GatewayTimeout`，受控 closed-loopback socket failure 映射为 `GatewayTransportError`；后者不是 provider response。Turn driver 同时监督 Gateway/MCP listener task；真实 active Turn 分别关闭 listener 后立即持久化 `interrupted/runtime_<listener>_listener_failed`。独立 backend worker被 OS kill 后，Job Object 清理 sidecar/listeners，lease 到期由新 Store 实例恢复 durable `interrupted`；probe lease 30 秒不改变生产默认 300 秒。Async Run/polling、Runtime UI 与 default=`codex_runtime` 已完成；自然 provider 429/503 仅保留 observational evidence。当前仍缺 M5 portable/release reverification 与真实 SSD/cross-host。

### 1.3 Runtime `write_case` Tools v1（2026-07-22）

正式 Runtime 在既有 7 个调查工具上增加 `task_create`、`task_block`、`task_resume`，形成 exact 10-domain-tool boundary。AI 可创建 ready 或 blocking Task、把 `ready|in_progress` Task 置为阻塞，并在新 Evidence 通过当前 Case 完整性 Gate 后恢复调查；不开放 terminal transition、模型 narrative 导入 Evidence、任意 host path 或 Runtime Import。

三工具只接受 server-bound running durable ToolCall。Task 与 deterministic Audit 在同一 `BEGIN IMMEDIATE` transaction 中提交；`audit.log` mirror 失败进入 `outcome_unknown` 并 revoke session，completed replay 不重复 mutation。Task narrative 是 workflow state，不是 confirmed fact。Initial Full-Access Prototype 不为这三个受限动作新增两阶段 confirmation；Graph commit、terminal Task transition 与 Import 仍需独立设计。

`task_create` 后续增加 optional `traceusb.field_action.v1` metadata，用现有 blocking Task 表达必须由现场人员完成的动作。该对象完整、bounded，包含 human requirement、target、preservation warning、steps、stop conditions、required returns、authorization 和 failure recording；不新增 Tool、表、Task 状态机或 terminal enum，该切片完成时 Runtime exact 18-tool boundary 不变。Customer Request Pack 仅在唯一 Task create Audit 与 durable completed ToolCall 的 input hash、Audit ref、Task/source_ref 和 normalized arguments 全部一致时投影 structured metadata；否则退化为 legacy advisory item并 warning。Field Action 是 workflow instruction，不是 Evidence 或 confirmed fact；现场返回材料仍必须经过 staged attachment / Evidence import，Task resume继续Evidence-gated。完整组合契约见`docs/design/28_OPERATOR_FIELD_ACTION_COMPOSITION.md`；AI主控Request Pack生成见`docs/design/48_RUNTIME_CUSTOMER_REQUEST_PACK_GENERATE_TOOL_V1.md`，Evidence-backed IOC candidate promotion见`docs/design/49_RUNTIME_IOC_CANDIDATE_PROMOTE_TOOL_V1.md`；离线文件样本静态分析见`docs/design/51_RUNTIME_FILE_SAMPLE_ANALYZE_TOOL_V1.md`；DNS日志分析见`docs/design/52_RUNTIME_DNS_LOG_ANALYZE_TOOL_V1.md`；深度PCAP协议分析见`docs/design/55_RUNTIME_PCAP_PROTOCOL_ANALYZE_TOOL_V1.md`；Windows Host Structured Collection见`docs/design/56_RUNTIME_WINDOWS_HOST_COLLECT_TOOL_V1.md`；Safe Archive Inventory见`docs/design/57_RUNTIME_SAFE_ARCHIVE_INVENTORY_TOOL_V1.md`；Windows Persistence Structured Collection见`docs/design/59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md`；Windows Authenticode验证见`docs/design/60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md`；Image OCR验证见`docs/design/61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md`；Offline Registry Hive验证见`docs/design/62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md`；当前exact 42-tool边界与YARA-X Ruleset Scan验证见`docs/design/63_RUNTIME_YARA_X_SCAN_TOOL_V1.md`。

### 1.4 Runtime staged attachment Import v1（2026-07-23）

正式 Runtime 增加 `staged_attachment_list` 与 `evidence_import_staged`，形成 exact 12-domain-tool boundary。附件由 Console/API 先流式写入当前 Case 的 managed staging directory，并只向模型提供 Case-bound opaque handle。模型不能提供 host path、URL、Case、Run、runtime identity、目标 Evidence ID 或存储路径。

Import 使用 `BEGIN IMMEDIATE` claim 与 Case-scoped Evidence sequence lock。执行器在 claim 前后验证 staged bytes、size 和 SHA256；只有唯一匹配当前 Case、source type、staged source rel path 与 SHA256 的既有 Evidence 才可 crash-adopt。无法唯一证明、Audit mirror 失败或 Evidence Gate 失败时进入 `outcome_unknown`，不得自动重跑；确定篡改进入 `invalid`。成功导入后 same-handle/same-source replay 返回既有 Evidence，different source type fail closed。

Attachment staging 不等于 Evidence import。只有 Evidence record、metadata/file hash、portable path 与 Audit linkage 全部通过后，ToolOutcome 才可返回 `completed` 和 Evidence ref。模型可见结果不包含绝对路径，并继续执行 MiniMax/MCP secret rejection 与 bounded projection。

### 1.5 Runtime Task lifecycle transition v1（2026-07-23）

正式 Runtime 增加 `task_transition`，形成 exact 13-domain-tool boundary，并保持单 Turn 10-step budget。该 Tool 只补现有 Task tools 未覆盖的 `ready/failed -> in_progress`、`in_progress -> completed|failed` 和受限 `ready|blocking -> excluded`。

completed 必须引用至少一条当前 Case Evidence 并通过 Evidence Gate；failed 的诊断/部分输出 Evidence 与 `failed -> in_progress` 的 resolution Evidence 可选，但提供时同样经过 Gate。failed、excluded 与 failed restart 必须有 reason。Evidence 可以来自人工导入或历史 Run，因此不使用可省略的 current-Run source ToolCall hint 作为伪 authority。

excluded 当前不可逆。Runtime 只允许排除当前 Run completed `task_create` 生成、deterministic Task ID 与 source_ref 完整匹配的 Task。Task 与 `agent.task.transitioned` Audit 同一 transaction；mirror failure=`outcome_unknown`，completed replay 不重复 mutation。所有 lifecycle ToolOutcome 固定为 workflow state / advisory / not confirmed fact。

### 1.6 Runtime Evidence-backed Graph hypothesis commit v1（2026-07-23）

正式 Runtime 增加 `graph_hypothesis_commit`，形成 exact 14-domain-tool boundary，单 Turn 10-step budget 不变。输入只有当前 Run prior `claim_propose` 返回的 `claim_id`；执行器在 commit 时重新验证 accepted hypothesis classification、Claim Audit、source ToolCall authority 与当前 Evidence bytes。

该 Tool 只写独立 `AGH-*` advisory namespace，生成 `HypothesisNode(status=unverified)`、EvidenceNode、`evidence_supports_hypothesis` edge 与 `agent.hypothesis.graph_committed` Audit。Graph/Audit 同一 `BEGIN IMMEDIATE` transaction；same ToolCall exact replay 不重复 mutation，另一个 ToolCall 重复提交、authority tamper、node/edge/Audit collision 均 fail closed；mirror failure=`outcome_unknown` 并 revoke session。

v1 不接受任意 node/edge JSON，不消费 historical/cross-Run Claim，不写 confirmed fact，不做 batch、merge/delete、confirmed/advisory reconciliation 或 unknown-outcome 自动 repair。AI Console 只展示服务端签发的 node/edge refs，并固定标注 `hypothesis / advisory / not confirmed fact`。

### 1.7 Advisory Graph invalidation reconciliation v1（2026-07-23）

正式 sync/async Runtime post-turn callback 已从 confirmed-only projector 切换为 `reconcile_case_runtime_graph()`。组合入口先执行既有 confirmed reconciliation，再以独立 transaction 执行 advisory reconciliation；两阶段 fail fast，只有全部成功才继续映射同步 response 或完成异步 background task。

advisory reconciler 只管理 current Case 的 `AGH-CLAIM-*` namespace。每轮重新验证 Claim ToolCall/ToolOutcome/Audit、Graph ToolCall/ToolOutcome、current Evidence bytes、node/edge 与 Graph commit Audit；失效后删除 active advisory node/owned support edges，并以 `agent.hypothesis.graph_invalidated` Audit 记录 bounded reason codes。EvidenceNode 只有在所有 namespace 都无剩余 edge 时才删除；unexpected/unowned edge 会保留现场并 fail closed。

Invalidation DB transaction 与 `audit.log` mirror 分离：mirror 失败向 Runtime 抛错，下一轮在新 mutation 前 deterministic repair。删除后不自动 reproject；恢复 Evidence 仍需要新的显式 `graph_hypothesis_commit`。该切片不改变 exact 14-domain-tool manifest、10-step budget、UI payload 或 confirmed/advisory 语义。

最终 Gate：Graph/sync/async focused `39 passed`，backend full `1357 passed, 1 warning`，UI-state `104 passed`，frontend production build、docs governance、compileall、diff、changed-file exact secret scan、embedded portable rebuild/smoke 与 repo/portable source hash 均通过。该证据是本机与 portable verification，不是新的 release-level checkpoint，也不替代真实 SSD/cross-host。

### 1.8 Runtime staged attachment batch Import v1（2026-07-23）

正式 Runtime 增加 `evidence_import_staged_batch`，形成 exact 15-domain-tool boundary，10-step Turn budget 不变。输入只包含 1–8 个唯一 opaque attachment handle 与 closed source type；待处理 staged bytes 总和最多 256 MiB。

执行器先完成全批 preflight，再按输入顺序复用 single import 的 claim、post-claim integrity recheck、unique adoption、Evidence Gate 与 Audit authority。preflight failure 不启动其它新 Evidence import；确定性执行期 rejection 显式形成 `partial_failure`；任一 unknown 立即停止、revoke session、保留此前完整 refs，并把后续 item 标为 `not_started`。exact unknown replay 不执行 handler，不自动 retry。

Batch 成功 Audit identity 绑定 outer ToolCall 与 attachment ID，并记录 `batch_index`；single Tool 的既有 Audit ID/details 不变。该 Tool 不实现强原子 rollback、source-type inference、UI multi-file picker、Graph/Task/Claim 自动写入。

最终 Gate：Runtime/Tool focused aggregate `223 passed, 1 warning`，backend full `1368 passed, 1 warning`，UI-state `104 passed`，frontend build、docs governance、compileall 与 diff check通过。pinned 与 packaged deterministic probe 均验证 exact 15-tool wire schema、list→2-item batch、Evidence/Audit linkage、10-step 和 unknown replay/no-retry；live MiniMax synthetic probe验证 list→batch→search与两条 Evidence/Audit linkage；embedded portable clean rebuild/full smoke和 shipped source hash通过。首次 portable smoke因 packaged probe生成 `__pycache__/*.pyc` 被 strict manifest拒绝，改用 `python -B` 并 clean rebuild后恢复为 0 unexpected。该证据不替代真实 SSD/cross-host 或 M6 field-validation。

### 1.9 Runtime conversational confirmation v1（2026-07-23）

正式 Runtime 增加 TraceUSB-owned cross-Run confirmation protocol。`confirmation_request` 在 current Case 写入确定性 Confirmation 与 `agent.confirmation.requested` Audit；只有 durable completed 或 completed exact replay 才立即 revoke 当前 MCP session，形成不依赖模型自觉的本 Turn domain-tool barrier。确定性 validation failure 仍为 durable `FAILED`，不触发 barrier；`outcome_unknown` 延续既有 revoke 语义。

操作员通过 case-local API 原子写入 `approved|rejected` 与 `agent.confirmation.resolved` Audit，first decision wins；exact resolve replay只允许相同decision+note并可修复 Audit mirror。resolve 在持有 `BEGIN IMMEDIATE` 写锁后重新验证source Run/ToolCall/ToolOutcome/request Audit与Evidence authority，避免预检与decision commit间的DB篡改窗口。下一 Run 必须显式调用只读 `confirmation_status_read` 重新验证决定；decision只是workflow direction，不是Evidence、Claim、Graph、Task、Command或confirmed fact。

AI Console展示pending/resolved/orphaned card、Evidence chips、source Run/ToolCall、不可变decision与固定continuation draft。resolve不会自动启动新Run或执行requested action；操作员必须显式点击“继续调查”。该切片不启用upstream command approval，不迁移same-Run `WAITING_INPUT`，也不实现expiry、cancel或改判。

最终 Gate：Confirmation focused `16 passed, 1 warning`，Runtime contract aggregate `203 passed, 1 warning`，backend full `1387 passed, 1 warning`，UI-state `105 passed`，frontend build、docs governance、compileall、diff与changed-file secret scan均通过。pinned与packaged deterministic probe均验证exact 17-tool manifest、10 completed Steps、request/replay barrier、resolve与new-Run status read；live MiniMax synthetic两-Run probe和embedded portable clean rebuild/full smoke通过。portable strict manifest为`4910` files、0 missing/mismatch/unexpected，16个随包改动文件repo/portable SHA256一致。该证据是本机/live/portable verification，不替代真实SSD/cross-host或M6 field-validation。

### 1.10 Runtime Case Evidence Bundle Export v1（2026-07-23）

正式 Runtime 新增 `case_evidence_bundle_generate`，形成 exact 18-domain-tool boundary，10-step Turn budget不变。Tool使用strict EmptyInput，服务端绑定current Case与输出路径，复用既有`save_case_evidence_bundle()`生成追加式snapshot。

成功结果只返回bounded metadata、empty Evidence refs、既有`export.bundle.saved` Audit ref与exact 3个ArtifactRefs（manifest JSON、manifest Markdown、ZIP）。Raw Evidence bytes不复制，只在manifest中保留metadata；Tool不写Evidence、Claim、Graph、Task、Command或confirmed fact。每个新ToolCall生成新snapshot，completed exact replay返回original；写入后无法确认结果时为`outcome_unknown`且不自动重试。

Runtime调用额外启用pre-write `48 MiB copied bytes / 1000 items / 8 MiB manifest bytes`边界。resource或credential hygiene rejection在任何bundle写入前成为durable `FAILED`且session保持可用；其它异常沿用write-side unknown与session revoke语义。Case Evidence Bundle History Inspector v1随后以operator-facing read-only HTTP/UI独立实现，不加入Tool Registry；split/incremental bundle、Audit mirror reconciler与delivery approval gate仍延后。

最终 Gate：focused aggregate `217 passed, 1 warning`，backend full `1397 passed, 1 warning`，Runtime contracts `109 passed`，portable helper/build contract `82 passed`，UI-state `105 passed`，frontend build、docs governance、compileall、diff与changed-file exact secret scan均通过。pinned与packaged deterministic probe验证exact 18-tool wire schema、主Run 10 completed Steps、独立bundle Run、3 refs/hash、manifest-only Raw Evidence、ZIP exact members、Audit/replay与0 fact side effects；live MiniMax synthetic单Tool probe和embedded portable clean rebuild/full smoke通过。portable strict manifest为`4911` files、0 missing/mismatch/unexpected，cases/config/ports/bytecode hygiene通过，15个随包改动文件repo/portable SHA256一致。该证据不替代真实SSD/cross-host或M6 field-validation；portable `/api/agent/chat` smoke使用当前MiniMax transport，不能表述为offline deterministic fake flow。

### 1.11 Agent Run History v1（2026-07-27）

AI Console通过`GET /api/agent/runs?case_id=...&limit=...`读取bounded
current-Case Codex Runtime Runs。Store使用SQLite read-only connection，只列
`planner_mode=codex_runtime`，按`created_at DESC, run_id DESC`排序。terminal
result复用既有strict read-only mapper重新验证Run/Step/ToolCall/ToolOutcome、
terminal artifact与SHA256；损坏authority只返回opaque Run status并标记
`history_integrity_status=degraded`，不从goal或browser state构造替代narrative。

AI Console在刷新、重开或Case切换时恢复有效terminal turns与未结束Run，提供
History turns选择，并继续把最近3个durable turns作为bounded
`conversation_context`。`localStorage`只保存active run hint，不是history
authority；首次poll必须复核response `case_id`，跨Case hint立即清理并拒绝恢复。
本切片不增加Tool、表、migration、LLM调用或领域side effect；exact
Runtime boundary仍为29 tools。

验证：expanded focused=`137 passed, 1 warning`、backend full=`1632 passed,
1 warning`、UI-state=`113 passed`与production build通过；首次clean embedded
portable full smoke验证history schema、当前Run可见、terminal result、
secret boundary和DB mtime no-side-effect，strict manifest=`4962/0/0/0`。

### 1.12 Runtime Native EVTX Parse Tool v1（2026-07-27）

AI Investigation Console现在可用`windows_evtx_parse`把一个显式current-Case
native `.evtx` Evidence转换为canonical/parsed derived artifacts。模型只提交
Evidence ID与bounded `max_events`，不能提交Case、path、PowerShell、script或
Command；执行前必须通过Evidence integrity Gate。Tool复用existing vetted fixed
`Get-WinEvent` collection，成功返回两个portable ArtifactRefs、两个existing
Audit refs与bounded counts，不返回raw event、stdout/stderr或absolute path。

该Tool category为`command`，因为会启动fixed OS-native process，但它不是任意
`windows_command_execute`，不创建Command chain。completed durable replay不重复
converter/artifact/Audit；post-side-effect uncertainty为`outcome_unknown`并撤销
session。parse与Timeline observation都不是confirmed fact。当前Runtime boundary
增至exact 30 tools；完整契约见
`docs/design/44_RUNTIME_NATIVE_EVTX_PARSE_TOOL_V1.md`。

### 1.13 Server-authoritative Bounded Conversation Context v1（2026-07-27）

AI Console不再把浏览器内存中的assistant narrative、Evidence refs或Artifact refs
回传为模型上下文。客户端只提交最近0–3个唯一`turn_id`；Backend在创建新Run之前，
从current-Case durable Runtime Store和terminal artifact重新验证每个terminal
Run的Case、path、SHA256与response projection。missing、active、cross-Case、
duplicate、artifact/hash tamper与客户端伪造字段全部fail closed。

解析后的prior turns按oldest-to-newest进入Codex Runtime真实`turn/start`，本轮
terminal artifact仍只保存原始`user_message`。新Run bootstrap只保存schema、
count、turn IDs与canonical SHA256，不复制完整prior narrative。prior context明确
标记为advisory conversation data；其中出现的Evidence/Artifact ref仍须当前Tool和
Evidence Gate重新验证，不能直接形成Claim、Graph或confirmed fact。该切片不新增
Tool、DB table或领域side effect，exact 30-tool boundary与10-step budget保持不变。
完整契约见`docs/design/45_SERVER_AUTHORITATIVE_CONVERSATION_CONTEXT_V1.md`。

### 1.14 Offline Investigation Handoff v1（2026-07-29）

Offline Handoff是Agent调查闭环的operator-facing continuation boundary，不是第35个
model-visible Tool。Console / Notebook调用既有Backend service，在当前没有active
Run时生成开放JSON、双语README与完整same-version Case Archive；Settings执行验证后
恢复。Runtime仍可在恢复后的Case中读取durable Agent Run、Evidence、Task、Command、
Claim、Graph、Audit和Report authority。

同步Tool不能诚实地把自身最终completed ToolCall与最终Artifact hash同时封装进其正在
生成的Case Archive，否则形成self-reference/hash递归和`outcome_unknown`矛盾。因此
v1不把export/history/download注册进Tool Registry。未来AI触发必须是独立
post-completion durable export job：Tool只提交intent并先完成，worker随后生成Bundle，
job API提供最终Artifact/Audit和replay/recovery。该Handoff切片完成时canonical
Registry保持exact 34；随后独立`pcap_protocol_analyze`切片将当前边界增至exact 35。
完整契约见`docs/design/53_OFFLINE_INVESTIGATION_HANDOFF_V1.md`。

### 1.15 Runtime PCAP Protocol Analyze Tool v1（2026-07-29）

正式Runtime在保留stdlib-only `pcap_analyze`的同时增加第35个read-only
`pcap_protocol_analyze`。Tool只消费一个显式current-Case `packet_capture` Evidence，
通过完整性Gate后启动locked TShark 4.6.7 Tool Pack，按20,000-packet page返回bounded
DNS、TLS、HTTP、TCP/UDP flow、ARP、ICMP、protocol count、exact hint match与Coverage。

模型不能提交path、executable、CLI/filter/field/preference或资源参数；Tool不返回raw
packet、payload、stream、absolute path或raw stderr，不创建领域Evidence、Artifact、
Audit、Graph、Task、Command、Claim或Report。external parser process如实记录
`executes_command=true`；completed replay不重跑engine，timeout/cancel/memory/output/
schema failure不返回partial rows。协议observation、IOC hint和0-hit均不是恶意性、感染、
incident attribution或历史absence结论。Tool Pack缺失显式blocked且不得fallback到
系统`PATH`。完整契约见
`docs/design/55_RUNTIME_PCAP_PROTOCOL_ANALYZE_TOOL_V1.md`。

### 1.16 Runtime Windows Host Structured Collection v1（2026-07-29）

正式Runtime增加第36个command-category `windows_host_collect`。模型只提交严格空对象；
服务端在current Windows host依次执行versioned process、TCP connection与service
PowerShell profile。每个collector都经过current-Case Run/Step/ToolCall authority、
Action Policy preflight和现有Command Executor，保留Command、raw stdout/stderr、
Command Evidence与Audit；成功section再生成canonical process/network/service
Evidence及manifest。

partial failure保留成功Evidence并显式列出缺口；cancel/timeout或post-write authority
不可证明时进入`outcome_unknown`，completed replay不重跑Command。ToolOutcome不返回
raw command line、service path、absolute path或stderr，不把snapshot success、0 rows、
PID join或collector Coverage升级为主机安全、感染、恶意性或incident attribution。
完整契约见`docs/design/56_RUNTIME_WINDOWS_HOST_COLLECT_TOOL_V1.md`。

### 1.17 Runtime Safe Archive Inventory Tool v1（2026-07-29）

正式Runtime增加第37个read-only `safe_archive_inventory`。模型只提交一个显式
current-Case `archive_file` Evidence ID；服务端以同一verified handle复核Case、
canonical portable path、regular file、size与SHA256，并只读取single-disk ZIP/ZIP64
central directory。

Tool对member count/name bytes/central-directory/archive bytes设hard bounds，投影
unsafe path、exact/casefold/Unicode NFC collision、encryption、unsupported method、
link、nested candidate与declared expansion blocker。它不读取member payload、不提取、
不执行、不递归打开nested archive、不破解密码、不调用网络/LLM，也不写Evidence、
Artifact、Audit、Graph、Task、Command、Claim或Report。completed exact replay不重新
读取已变化的Archive；新call继续通过Evidence integrity Gate fail closed。完整契约见
`docs/design/57_RUNTIME_SAFE_ARCHIVE_INVENTORY_TOOL_V1.md`。

### 1.18 Runtime Windows Persistence Structured Collection v1（2026-07-29）

正式Runtime增加第38个command-category `windows_persistence_collect`。模型只提交
strict空对象；服务端在current Windows host依次执行versioned Scheduled Tasks、
Startup Commands、Run / RunOnce Registry和WMI permanent subscription只读PowerShell
profile。四个collector分别经过current-Case Runtime authority、Action Policy和既有
Command Executor，保留Command、raw stdout/stderr、Command Evidence与Audit；成功
section再生成canonical Evidence并由collection manifest汇总。

partial保留成功section并明确Coverage缺口；0项成功返回known failed，cancel/timeout或
post-write authority不确定时进入`outcome_unknown`且不自动重试。completed adoption
复核四条Command/Evidence/Audit链、derived Evidence、manifest/hash与collection Audit，
exact replay不重跑collector。ToolOutcome只投影bounded section counts、refs、Coverage
和limitations；不返回Task action、Startup/Registry/WMI raw content、absolute path或
secret，也不把采集成功、0 rows、Run key/WMI subscription存在升级为主机安全、感染、
恶意性或incident attribution。完整契约见
`docs/design/59_RUNTIME_WINDOWS_PERSISTENCE_COLLECT_TOOL_V1.md`。

### 1.19 Runtime Windows Authenticode Analyze v1（2026-07-29）

正式Runtime增加第39个command-category `windows_authenticode_analyze`。模型只提交
一个current-Case `file_sample` Evidence ID；服务端复核Case membership、canonical
portable path、private regular handle、size与SHA256，并使用固定PowerShell 5.1脚本
调用WinVerifyTrust。调用强制`WTD_CACHE_ONLY_URL_RETRIEVAL`、不检查revocation，只验证
primary embedded signature；不使用PATH中的第三方工具，不执行样本、不查询reputation。

ToolOutcome投影trust status/HRESULT、主签名者证书bounded metadata、engine provenance、
Coverage与limitations，不返回raw engine output、host path或secret，不写Evidence、
Artifact、Audit、Graph、Task、Command、Claim或Report。completed exact replay不重新
运行WinTrust；新ToolCall继续通过Evidence integrity Gate。`valid`不是文件安全、客户
认可发布者或事件归因结论，`not_signed`也不是恶意性结论。完整契约见
`docs/design/60_RUNTIME_WINDOWS_AUTHENTICODE_ANALYZE_TOOL_V1.md`。

### 1.20 Runtime Image OCR Analyze v1（2026-07-30）

正式Runtime增加第40个command-category `image_ocr_analyze`。模型只提交一个
current-Case `image_file` Evidence ID；服务端复核Case membership、canonical
portable path、private regular handle、size、SHA256、PNG/JPEG magic、dimension与
pixel bounds，并使用固定PowerShell 5.1脚本调用Windows内置`Windows.Media.Ocr`。

ToolOutcome只投影bounded识别文本、line/word region、recognizer language、Coverage、
limitations与OCR-derived IOC candidate；不返回raw image、engine stdout/stderr、host
path或secret，不写Evidence、Artifact、Audit、Graph、Task、Command、Claim或Report。
completed exact replay不重新调用OCR engine；新ToolCall继续通过Evidence完整性Gate。
OCR文字、region、candidate、0 hit和识别成功都不是原图事实、恶意性、主机感染或
incident attribution。完整契约见
`docs/design/61_RUNTIME_IMAGE_OCR_ANALYZE_TOOL_V1.md`。

本切片已通过Windows 11 source/package synthetic PNG/JPEG、中文/英文、region、
candidate、Evidence integrity、replay和no-fact Gate；backend full=`2047 passed /
3 skipped / 1 warning`、UI-state=`137 passed`、13个既有packaged Runtime probes、
Investigation Handoff、Agent Runtime、portable full smoke、strict`5026/0/0/0`和双语
双视口Browser QA通过。Windows 10 Guest实际OCR、真实客户截图、handwriting、
table/layout reconstruction、physical cross-host、RBAC/code signing仍未验证。

### 1.21 Runtime Registry Hive Analyze v1（2026-07-30）

正式Runtime增加第41个command-category `registry_hive_analyze`。模型只提交一个
current-Case `registry_hive` Evidence ID与1–8个exact logical key path；服务端复核
Case membership、canonical portable path、private regular handle、size、SHA256和
`regf` header，并使用固定
`python-registry@e649a288b8c62e341eee4a6b95a1337a41c1c163`
Apache-2.0 source Tool Pack，在`python -I -S`子进程与Windows Job Object中执行。

ToolOutcome只投影bounded REGF/header/recovery metadata、requested key的found/missing、
direct subkeys、typed values、binary length/SHA256、Coverage和Registry-string-derived
IOC candidate；不返回raw Hive、raw binary、完整internal hive path、host path或secret，
不写Evidence、Artifact、Audit、Graph、Task、Command、Claim、Report或confirmed fact。
completed exact replay不重新运行parser；新ToolCall继续复核Evidence、Pack与helper完整性。

v1只读取primary Hive，不应用`.LOG1/.LOG2`。dirty base Hive会显式标记可能陈旧或不一致；
Run key、missing key、IOC candidate、0 hit和parser success都不是恶意性、主机感染、
persistence成立或incident attribution。Windows 11 source/package OS-owned
`NTUSER.DAT` actual-engine Gate、既有packaged Runtime/Agent/Golden regressions与双语
双视口多状态Browser QA已通过；changed-surface=`341 passed / 1 warning`、backend
full=`2077 passed / 3 skipped / 1 warning`、UI=`138 passed`、final clean source-only
portable full smoke与strict`5034/0/0/0`通过。Windows 10 Guest、真实客户Hive、
transaction-log recovery、physical cross-host、RBAC/code signing仍未验证。完整契约见
`docs/design/62_RUNTIME_REGISTRY_HIVE_ANALYZE_TOOL_V1.md`。

### 1.22 Runtime YARA-X Scan v1（2026-07-30）

正式Runtime增加第42个command-category `yara_x_scan`。模型只提交一个current-Case
`file_sample` Evidence ID与一个distinct current-Case `yara_ruleset` Evidence ID；
服务端复核Case membership、canonical portable path、private regular handle、size、
SHA256和source type。Engine固定为YARA-X v1.19.0 exact Windows CLI closure；Ruleset
必须是`traceusb.yara_ruleset_pack.v1`，包含strict manifest、license、rule source
hash和operator provenance declaration，并通过include/module/encoding/size policy。

Engine invocation、working directory、environment、CLI参数、Job Object、timeout、
memory、output、match与string-anchor上限全部由服务端固定。ToolOutcome只投影bounded
engine/ruleset provenance、matching rule、namespace、meta/tags、string identifier/
offset/length anchor、Coverage和limitations；不返回raw sample、raw rule、matched
bytes、compiler stderr、host path或secret，不写Evidence、Artifact、Audit、Graph、
Task、Command、Claim、Report或confirmed fact。completed exact replay不重新运行engine；
新ToolCall继续复核sample、Ruleset Pack、Engine Pack与helper完整性。

source与clean embedded package已用repository-owned Apache-2.0 synthetic ruleset完成
actual-engine hit/no-hit、反序Evidence ID、tamper/wrong-source、invalid Pack、
compiler failure、missing Pack、resource、secret/raw/path/no-fact和cleanup Gate。
最终source-only portable不携带`yr.exe`或第三方ruleset。YARA match/no-match、
compiler success和0 hit都不是恶意性、主机感染或incident attribution。Windows 10
Guest、真实客户样本/Ruleset、physical cross-host、RBAC/code signing/public binary
仍未验证。完整契约见`docs/design/63_RUNTIME_YARA_X_SCAN_TOOL_V1.md`。

## 2. 核心原则

1. AI 主控，不是按钮别名：Agent 必须能串联多个工具调用，不能只是把自然语言映射到单个按钮。
2. 复用现有 service：Agent 不做前端 UI macro，不模拟点击页面。
3. Evidence ID gated：confirmed fact 仍必须来自 deterministic service 和 Evidence ID，AI rationale 不能直接升级为事实。
4. 完整审计：每轮对话、tool call、artifact、Evidence 引用和错误都必须可追溯。
5. Full-Access Prototype 不变：不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
6. Secret boundary 不变：不得在 UI、日志、报告、Agent context 或 artifact 中显示 `MiniMax_API_KEY`。
7. Portable boundary 不变：所有 Agent artifact 和 tool output 必须位于当前 `TRACEUSB_HOME/cases/<case_id>/...`。

## 3. 组件

### 3.1 AI Investigation Console

默认 UI 入口，展示：

* 用户消息。
* AI plan。
* Tool Call 卡片。
* Evidence chips。
* Artifact chips。
* Blockers / required inputs。
* Next suggestions。
* Inspector 跳转入口。

Console 不替代 Evidence Viewer、Graph、Command Center 或 Settings。它负责对话主控和执行透明度。

### 3.2 Agent Runtime 与 Investigation Kernel

目标边界拆分为：

1. `AgentRuntimePort`：启动/恢复 Codex-derived Thread/Turn，并消费 runtime events。
2. `RuntimeEventProjector`：把动态 ToolCall event 增量投影为 InvestigationRun/Step/ToolCall。
3. `DomainToolExecutor`：服务端绑定 Case、验证 typed input、持久化 attempt、执行现有 Application Use Case、经过 Evidence Gate 后返回 ToolOutcome。
4. TraceUSB Store：决定 completed、retry、`outcome_unknown` 和 replay，Codex conversation log 不决定领域副作用是否已经发生。

旧 `Agent Coordinator + PlannerPort + fixed PlanDraft` 仍是当前已实现基线和 Task 6 snapshot 的结构，但不再作为新 Spike 的目标生产架构。Spike No-Go 后才恢复该路线。

### 3.3 Tool Registry

Tool Registry 是 Agent 可调用能力的唯一入口。每个 tool 必须声明：

* `tool_name`
* `description`
* `json_schema`
* `category`: `read`、`write_artifact`、`write_case`、`command`
* `side_effects`
* `requires_confirmation`
* `handler`
* `evidence_policy`
* `audit_policy`

Legacy deterministic backend 的 Phase 1 Tool Registry 继续保留 `case_status_read`、`scenario_load`、`evidence_search`、`notebook_summary`、`investigation_review_generate`、`final_report_draft_generate` 作为部署级 rollback。

默认 Codex-derived Runtime 的 internal MCP exact 42-tool allowlist 为：

<!-- traceusb:runtime_tool_order start -->
* `case_status_read`
* `evidence_search`
* `ioc_candidate_promote`
* `evidence_excerpt_share`
* `staged_attachment_list`
* `evidence_import_staged`
* `evidence_import_staged_batch`
* `confirmation_request`
* `confirmation_status_read`
* `notebook_summary`
* `timeline_read`
* `traceability_read`
* `investigation_review_generate`
* `final_report_draft_generate`
* `final_report_export`
* `case_evidence_bundle_generate`
* `windows_command_execute`
* `claim_propose`
* `graph_hypothesis_commit`
* `task_create`
* `task_block`
* `task_resume`
* `task_transition`
* `customer_request_pack_generate`
* `nat_trace_analyze`
* `triage_correlation_analyze`
* `pcap_analyze`
* `pcap_protocol_analyze`
* `web_log_analyze`
* `linux_triage_analyze`
* `persistence_analyze`
* `windows_evtx_parse`
* `windows_event_analyze`
* `file_sample_analyze`
* `safe_archive_inventory`
* `dns_log_analyze`
* `windows_host_collect`
* `windows_persistence_collect`
* `windows_authenticode_analyze`
* `image_ocr_analyze`
* `registry_hive_analyze`
* `yara_x_scan`
<!-- traceusb:runtime_tool_order end -->

42 个已注册 Tool 不代表单个 Turn 可以全部执行；领域 step budget 仍为 10，第 11 次 reservation 必须拒绝。Case、Run、runtime identity、capability、path 与 cwd 均由服务端绑定。

`ioc_candidate_promote`只接受一个current-Case Evidence ID、closed IOC type与该
Evidence `ioc_summary`中的exact candidate。执行前重新验证Evidence membership、
path、size与SHA256；成功只创建或合并Graph `ClueNode(status=candidate)`，并把Graph
mutation与`ioc.promoted_to_graph` Audit放在同一`BEGIN IMMEDIATE` transaction。
该Tool不查询reputation、不写Claim、不创建confirmed fact或incident attribution；
completed replay不重复mutation，post-mutation uncertainty保持`outcome_unknown`。
完整契约见`docs/design/49_RUNTIME_IOC_CANDIDATE_PROMOTE_TOOL_V1.md`。

`evidence_excerpt_share`只为已经存在的current-Case text Evidence创建opaque
transfer，不把Raw excerpt写入ToolOutcome。案件级authorization、closed category、
TTL、byte bounds、Run/ToolCall/Evidence/hash/quota在MiniMax provider egress前重新
验证；Raw text只在当前provider payload one-shot注入，后续history使用sanitized
marker。完整契约见
`docs/design/39_CUSTOMER_AUTHORIZED_MINIMAX_EVIDENCE_EGRESS_V1.md`。

`final_report_export`复用existing Final Report v2 model与DOCX/PDF writers，只允许
`variant=full|brief`、`format=docx|pdf`。Tool成功返回exact一个portable
ArtifactRef与既有report Audit ref，不接受caller path/template/Claim/content，
不创建Evidence或confirmed fact。完整契约见
`docs/design/40_RUNTIME_FINAL_REPORT_EXPORT_TOOL_V1.md`。

`timeline_read`复用existing deterministic Case Timeline builder，但要求1–20个
显式current-Case Evidence IDs并先执行integrity Gate。它支持existing source enum、
timezone-aware inclusive window、asc/desc与1–100 limit；只返回Evidence相交的
bounded event metadata、portable path、per-event Evidence refs与Coverage。0 event
不是absence proof，Timeline observation不能绕过`claim_propose`成为confirmed fact。
完整契约见`docs/design/41_RUNTIME_EVIDENCE_TIMELINE_READ_TOOL_V1.md`。

`traceability_read`要求1–10个显式current-Case Evidence IDs作为authority
anchor并先执行integrity Gate。它复用existing Evidence Traceability聚合器，只返回
bounded Graph edge/node、Command、Task、Audit linkage refs与Coverage；不接受任意
edge/node/audit遍历，不返回absolute path、Command text/output、Raw Evidence、
Audit details或Graph properties。linkage observation不能绕过`claim_propose`
成为incident attribution confirmed fact。完整契约见
`docs/design/42_RUNTIME_EVIDENCE_TRACEABILITY_READ_TOOL_V1.md`。

`nat_trace_analyze` 是首个 Runtime typed deterministic analyzer。它要求模型显式提交 1–20 个 current Case Evidence IDs 与至少一个 NAT query hint，执行前对全部 Evidence 做完整性 Gate，只调用 `run_nat_trace(commit=False)`，并返回不含 raw rows 的 bounded matches、blockers 和 Coverage。该 Tool 不写 Graph、Task、Audit、Evidence、Claim、Command 或 artifact；deterministic match 仍只是 observation，必须经 `claim_propose` 与 Finding Semantics 才能形成 Evidence-backed conclusion。完整契约见 `docs/design/29_RUNTIME_NAT_TRACE_ANALYZE_TOOL_V1.md`。

`triage_correlation_analyze` 是第二个 Runtime typed deterministic analyzer。它只消费显式 current Case canonical Windows netstat/process Evidence 与 canonical IPv4 IOC query hints，不扫描全Case、不读取Quick Triage Command stdout、不把Graph当作IOC authority。Tool返回bounded host/process/connection matches、blockers与Coverage，不返回raw rows或Graph identity，不产生领域副作用。IOC值本身只是查询条件；high confidence只表示当前scope内PID与唯一process记录相关联，不等于感染或恶意归因。完整契约见`docs/design/30_RUNTIME_TRIAGE_CORRELATION_ANALYZE_TOOL_V1.md`。

`pcap_analyze` 是第三个 Runtime typed deterministic analyzer。它只消费显式
current Case raw `packet_capture` Evidence与bounded IP/CIDR/port/protocol
filters，在Python stdlib-only classic PCAP/PCAPNG parser中执行header分析。
Tool返回capture Coverage、parser limitations与最多32个observations，不读取
payload、不写领域状态。0-hit只表示成功解析的请求Coverage内未观察到，不能证明
历史通信从未发生。完整契约见
`docs/design/34_RUNTIME_PCAP_ANALYZE_TOOL_V1.md`。

`pcap_protocol_analyze` 是独立的payload-aware protocol analyzer。它只消费一个
显式current Case raw `packet_capture` Evidence，使用locked TShark 4.6.7与固定EK
field contract，在server-owned分页、进程、内存和输出边界内投影DNS/TLS/HTTP、
TCP/UDP flow、ARP、ICMP、protocol count与exact hint match。Tool不返回raw packet、
payload、stream、path或stderr，不调用任意系统TShark fallback；partial failure不得
伪装成completed 0-hit。完整契约见
`docs/design/55_RUNTIME_PCAP_PROTOCOL_ANALYZE_TOOL_V1.md`。

`web_log_analyze` 是第四个 Runtime typed deterministic analyzer。它只消费
显式 current Case raw `web_log|auth_log` Evidence；auth log必须显式提供
`assume_year`。Runtime scoped path使用bounded bytes/lines与strict UTF-8，
返回Coverage、最多16个heuristic findings、8个candidate correlations及
Evidence line anchors，不返回raw events或path，不调用既有commit路径。完整契约
见`docs/design/35_RUNTIME_WEB_LOG_ANALYZE_TOOL_V1.md`。

`linux_triage_analyze` 是第五个 Runtime typed deterministic analyzer。它只消费
显式 current Case raw Linux process/network/cron/systemd/auth Evidence；
auth log必须显式提供`assume_year`。Web/Linux scoped path共享bounded
UTF-8 reader，Tool返回Coverage、bounded heuristic findings/hypotheses及有限
Evidence line anchors，不返回raw observations、完整command、username或Evidence
path，不调用既有commit路径，也不实现SSH/live collector。完整契约见
`docs/design/36_RUNTIME_LINUX_TRIAGE_ANALYZE_TOOL_V1.md`。

`persistence_analyze` 是第六个 Runtime typed deterministic analyzer。它只消费
1–8个显式current Case canonical Windows services/startup/Run key/scheduled task
Evidence，以及最多16个canonical IPv4/domain/process-name/SHA256 query hints。
Runtime scoped path不读取Graph或Quick Triage Command output，使用shared strict
UTF-8-SIG bounded reader并返回Coverage、bounded exact observations、heuristic
hypotheses与Evidence record anchors；projection不返回raw record、command、user、
完整path/location或Evidence filesystem path。SideEffects全false，完整契约见
`docs/design/37_RUNTIME_PERSISTENCE_ANALYZE_TOOL_V1.md`。

`windows_event_analyze` 是第七个 Runtime typed deterministic analyzer。它只消费
1–8个显式current Case raw Windows Event JSON/CSV Evidence，以及最多32个strict
integer Event ID query hints。Runtime scoped path复用shared strict UTF-8-SIG
bounded reader；candidate category必须同时匹配Event ID与provider/channel context。
Projection只返回Coverage、bounded query/candidate observations与Evidence record
anchors，不返回Message/XML、RecordId、identity、IP、path或command。该Tool不读取
derived Timeline artifact、不转换native EVTX、不执行PowerShell/`Get-WinEvent`，
SideEffects全false。完整契约见
`docs/design/38_RUNTIME_WINDOWS_EVENT_ANALYZE_TOOL_V1.md`。

`file_sample_analyze` 是第八个 Runtime typed deterministic analyzer。它只消费一个
显式current Case raw `file_sample` Evidence，在完整性Gate后使用Python stdlib计算
SHA256/SHA1/MD5、whole-file entropy，并返回bounded PE header/section/overlay/
certificate-table metadata与前16 MiB printable-string IOC candidates。它不执行或
加载样本、不解压、不调用YARA/杀毒/威胁情报/LLM、不返回payload/完整strings/path，
SideEffects全false。hash、entropy、RWX、overlay、certificate presence与IOC
candidate都不是恶意性、感染或incident attribution。完整契约见
`docs/design/51_RUNTIME_FILE_SAMPLE_ANALYZE_TOOL_V1.md`。

`windows_evtx_parse`是fixed native Event collection adapter。它只消费一个
显式current-Case `.evtx` Evidence，在执行前复核canonical path/SHA256/source
authority，并复用vetted OS-native converter。ToolOutcome只返回两个derived
ArtifactRefs、两个Audit refs与bounded counts；不接受任意command，不创建
Evidence/Claim/Graph/Task/Command或confirmed fact。完整契约见
`docs/design/44_RUNTIME_NATIVE_EVTX_PARSE_TOOL_V1.md`。

### 3.4 Inspector / Viewer

现有页面保留，但定位调整：

* `Graph`：调查图谱和 traceability inspector。
* `Command Center`：命令历史、stdout/stderr 和 AI Direct Command inspector。
* `Evidence Search` / `Artifact Viewer`：原始 Evidence 和 artifact 查看器。
* `Investigation Notebook`：案件状态和 deterministic review surface。
* `Settings`：runtime、MiniMax、Admin、handoff readiness。

## 4. Agent Turn 数据模型

既有正式 `/api/agent/chat` 仍使用 timestamp-based v1 JSON artifact；Task 5 Spike 的 Codex runtime Turn 则使用 deterministic Run identity，保存到：

```text
cases/<case_id>/ai/agent/AGTURN-<run_id>.json
```

Task 5 terminal artifact 最小字段：

* `schema_version=traceusb.agent_turn.v1`
* `run_id`
* `turn_id=AGTURN-<run_id>`
* `case_id`
* `runtime_thread_id`
* `runtime_turn_id`
* `user_message`
* `assistant_message`
* `plan`
* `tool_calls`
* `evidence_refs`
* `artifact_refs`
* `audit_refs`
* `blockers`
* `next_suggestions`
* `advisory=true`
* `confirmed_fact=false`
* `side_effects`

## 5. Tool Call 生命周期

1. `planned`：legacy fixed-plan 或 AI advisory 中说明准备调用；runtime 动态路径不依赖预生成 plan。
2. `validated`：Runtime Bridge 与 TraceUSB Store 完成 tool identity、typed input 和 correlation 校验，并持久化 attempt。
3. `running`：短事务提交后进入 handler；这是副作用 point-of-no-return。
4. `completed`：handler 成功，完整 secret-safe outcome 已持久化；相同 call exact replay 不重复执行。
5. `blocked`：缺少 Evidence、权限、配置或用户输入。
6. `failed`：执行失败，保留错误、已完成 tool calls 和下一步建议。
7. `outcome_unknown`：副作用是否完成无法证明；write/command 不自动重新执行，read 只有可信控制面显式调用 `retry_runtime_read_call(...)` 后才能创建新执行 attempt。Command 可在完整既有链通过校验时创建 completed reconciliation attempt，但不会重跑命令。
8. `reconciled`：不是独立枚举状态，而是完整 durable chain 通过校验后创建 completed attempt；不重新执行原领域动作。

### 5.1 Task 6 Claim projection contract

`claim_propose@1.0.0` 的 model-visible 输入严格为：

* `text`
* `requested_classification`: `advisory`、`hypothesis`、`confirmed`
* `evidence_ids`
* `source_tool_call_ids`

Case、Run、capability、当前 `proposal_tool_call_id`、路径和 cwd 都由服务端绑定，不进入模型参数。Service 必须先确认收到的 typed proposal 与当前 running durable Claim ToolCall 的 canonical input 完全一致，防止 Registry/Service 调用间替换输入。`source_tool_call_ids` 至少包含一个 source，可使用 runtime call ID 或 durable TraceUSB ToolCall ID；服务层先在当前 Run 内唯一解析，再规范化并去重为该 Step 的 latest durable attempt。只有位于当前 Claim Step 之前、状态为 completed、且 durable ToolOutcome 与 ToolCall `evidence_refs` 精确一致的 source 可用。

Evidence 规则：

1. Claim 的 `evidence_ids` 必须是全部有效 source ToolCalls durable `evidence_refs` 的子集。
2. 每个 Evidence 必须继续通过当前 Case 的 Evidence Gate，包括记录存在、Case 归属、metadata、SHA256、portable rel path、实际文件和 canonical managed path。
3. Case 内 descendant junction/reparse alias 与逃逸 Case 的路径同样 fail closed。
4. 这里证明 source ToolCall 在当前 Run 中观察过该 Evidence；它不要求只读 source ToolCall 是 Evidence 的 creator。

决策矩阵：

| requested | Evidence / provenance | decision | effective | confirmed surface |
|---|---|---|---|---|
| `confirmed` | valid 且非空 | `accepted` | `confirmed` | eligible |
| `confirmed` | 空 | `downgraded` | `hypothesis` | no |
| 任意 | source 或 Evidence invalid | `rejected` | confirmed 请求降为 `hypothesis`，其余保持 requested | no |
| `advisory` / `hypothesis` | valid，允许空 Evidence | `accepted` | requested | no |

Projection 使用 `schema_version=traceusb.claim_projection.v1`、确定性 `AGCLAIM-<digest>` 与 `AUD-AGCLAIM-<digest>`；Audit action 为 `agent.claim.proposed`。durable `evidence_gate_status` 映射为：accepted confirmed=`passed`、downgraded=`downgraded`、rejected=`rejected`、accepted advisory/hypothesis=`not_applicable`。

Confirmed adapter 的权威输入不是 raw `ClaimProjection` 或 Audit，而是 `verified_claim_projection_from_durable_store(...)` 返回的 opaque verified projection。调用方只能提交 `RuntimePaths + Store + case_id + run_id + tool_call_id`，不能注入预构造的 ToolCall、ToolOutcome 或 projection；factory 必须从当前 Case Store 重新读取完整 authority chain。构造它必须同时验证：

* Claim ToolCall 为 completed 且 `evidence_gate_status=passed`。
* durable ToolOutcome 为 completed。
* Claim/Audit ID 可由 Case、Run、Claim ToolCall deterministic 重算。
* projection、ToolOutcome 与 ToolCall 的 Evidence/Audit refs 完全一致。
* projection 为 `accepted/confirmed`、`confirmed_fact=true`、`advisory=false` 且 Evidence 非空。
* durable ToolCall input 与 projection 的 text/classification/Evidence/source refs 一致，并重新验证 prior source durable outcomes。
* 消费时重新运行 Evidence Gate，并从 case.db 读取 exact deterministic `agent.claim.proposed` Audit；Claim 接受后发生的 Evidence/Audit mutation 必须使验证失败。
* Runtime、Store 与 EvidenceGate 必须共享一个 canonical `TRACEUSB_HOME`；任何 mixed Home、运行中 authority rebinding 或 authority DB/path 不可用都必须 fail closed，不得拼接不同案件根的 Store、Evidence 与 Audit。

返回的 verified wrapper 只保存 canonical serialized projection，并在每次读取时重新解析副本；调用者修改 detached `ClaimProjection` 不能改变 adapter authority。Audit-first 后若 ToolOutcome completion 失败，ToolCall 进入 `outcome_unknown`；孤立 Audit 不能被 adapter 读取，也不允许自动重放这个 write-case Tool。Spike 只提供 `ReportConfirmedClaimInput` / `GraphConfirmedClaimInput` 隔离契约，不修改现有 Report/Graph 生成器或数据库写入路径。

## 6. Confirmation 策略

默认 `prototype_full_access` 采用 TraceUSB-owned cross-Run conversational
confirmation：

* `read`：默认可直接执行。
* `write_artifact`：可直接执行，但必须展示 artifact path 和 audit。
* `write_case`：既有 Tool 不自动增加阻断；模型在确实需要操作员决定调查方向时显式调用 `confirmation_request`。
* `command`：AI Direct Command 在默认profile保持 Full-Access Prototype 能力，但通过对话明确展示即将执行的命令、working directory、case output path 和最大步数。

Confirmation 不是安全审批 gate、命令白名单或confirmed fact。请求完成后当前MCP session被撤销；操作员通过专用API resolve，下一Run以`confirmation_status_read`读取并重新验证durable decision。API resolve不执行requested action，不自动启动Run，不自动写Evidence、Claim、Graph、Task或Command。

### 6.1 Commercial 5A Action Approval

显式 `commercial_5a` 使用独立 Action Approval authority，而不是依赖模型主动调用
Confirmation。中央 `command_executor` 在 process creation 前执行profile-aware Gate：
auto collection可执行，state-change/critical创建exact request并停止当前command path。

Runtime首次危险调用的durable ToolCall可以`COMPLETED`，但其
`content_type=policy_action_approval_request`与`executes_command=false`明确表示只完成
request落盘；当前MCP session被撤销。操作员通过case-local API resolve后，新Run必须
以新durable ToolCall携带同一approval ID和exact action。consume在process创建前一次性
提交；replay/rejected/expired/mismatch/orphan/tamper和uncertainty不得执行或自动重试。
该5A切片本身没有增加Tool，`windows_command_execute`只增加additive policy
context；Customer-authorized MiniMax Evidence Egress后边界为exact 26，Runtime
Final Report Export使边界达到exact 27，Runtime Evidence Timeline Read使边界达到
exact 28，Runtime Evidence Traceability Read再使当前Registry达到exact 29。
Runtime Native EVTX Parse随后把边界提升为exact 30。
Runtime Customer Request Pack Generate把边界提升为exact 31。
Runtime IOC Candidate Promotion再把当前边界提升为exact 32。

Runtime IOC-to-Conclusion Golden Scenario不增加Tool数量。它验证真实pinned Runtime
能在7个领域step内依次消费staged Evidence、IOC candidate promotion、typed
correlation与Claim authority，并生成Review/Report后触发production Graph
reconciliation。该场景只允许confirmed `independent_security_finding`，不得把
candidate或correlation提升为IOC恶意性、感染、incident attribution或confirmed
source-host edge。packaged deterministic provider只是显式test-only upstream
fixture；正式Runtime仍使用MiniMax。

Action Approval的四阶段Audit和result refs是security/workflow authority，不是
Evidence或confirmed fact。`operator_label`仅self-declared。该能力已通过本机
synthetic与packaged portable Gate，但不等于真实客户主机、RBAC或防篡改执行器。

### 6.2 Customer-authorized MiniMax Evidence Egress

Raw customer Evidence默认不因模型请求而获得云端发送权限。操作员必须先创建
case-local authorization，绑定existing Evidence IDs、closed data categories、
24小时内TTL和bounded quota。`operator_label`是self-declared metadata，不是客户
或操作者认证。

Runtime Tool只创建durable `prepared` transfer。Gateway在provider payload边界
执行第二次deterministic Gate并一次性提交quota；首个合法provider event后标记
`sent`。在首个event前发生timeout/cancel/transport uncertainty则标记
`outcome_unknown`并禁止自动重试。Raw excerpt不进入Audit、API/UI inspector、
ordinary ToolOutcome或terminal Artifact。

该能力不覆盖手工粘贴chat、Full-Access Command主动外传、通用DLP、RBAC、
provider retention或法律合规判断。

## 7. 与现有不变量的关系

Agent-first 不改变以下边界：

* 不实现 external `cases_root`。
* 不默认脱敏。
* 默认 `prototype_full_access` 不阻断危险命令；显式 `commercial_5a` 使用独立中央 Gate。
* 不声明真实 SSD / 跨主机 handoff 已完成。
* 不把 simulated media verification 写成真实外部验证。
* 不把 AI judgment 写成 confirmed fact。
* 不在 UI、日志、artifact、prompt 或 response 中泄露 MiniMax API Key。

## 8. Phase 1 验收键

Portable smoke 后续应增加：

```text
agent_chat_status=200
agent_chat_turn_id_present=True
agent_chat_plan_present=True
agent_chat_tool_call_count>=2
agent_chat_scenario_load_called=True
agent_chat_notebook_summary_called=True
agent_chat_evidence_refs_present=True
agent_chat_artifact_refs_bounded=True
agent_chat_advisory_not_confirmed=True
agent_chat_no_key_leak=True
agent_chat_no_command_execution=True
agent_chat_audit_present=True
```

## 9. 延后目标

* 独立 `investigation_claims` table/migration 仍延后；verified Claim 当前通过 durable ToolCall/Audit authority adapter 接入 Final Report 自动发现和 Runtime Graph reconciliation。
* 后台任务队列。
* ZIP expansion Runtime Import、unexclude/cancelled 状态，以及same-Run `WAITING_INPUT`恢复、confirmation expiry/cancel/re-resolve与产品化通用审批策略。
* 跨主机 Agent run handoff。
* GUI 页面精简或删除。
* authenticated operator / RBAC、双人审批、credential vault和tamper-resistant
  5A enforcement。
