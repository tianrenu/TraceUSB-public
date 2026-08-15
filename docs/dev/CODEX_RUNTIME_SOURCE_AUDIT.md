# Codex CLI-derived Runtime Source Audit

## 1. 审计结论

TraceUSB 已将开源 `openai/codex` 源码固定到：

```text
repository=https://github.com/openai/codex
commit=b24aa20107f365a1d0f06de9e0b28df5c516c7dd
license=Apache-2.0
component=traceusb-agent-runtime
```

本审计的 Task 1 部分证明该 pinned commit 具备继续 Architecture Spike 所需的源码入口；后续 `5.1`–`5.3` 追加 Task 2 的实际 runtime build 与 host-tool isolation 证据，`5.4` 追加 Task 4 的实际 MCP manifest 与 resource fail-closed 证据，`5.5` 追加 Task 7 的 release provenance、versioned sidecar 与真实 launcher smoke 证据。Task 5 durable projection/recovery 与 Task 6 Claim Gate 的权威语义仍见 Spike spec/worklog。本文不表示 live MiniMax network round trip、真实 pinned-runtime/Windows Command process-kill、正式 API/legacy Report/Graph 迁移或真实 SSD/cross-host 已经通过。

`codex app-server` 是开源 Codex CLI 仓库中的 Rust crate/命令名。TraceUSB 评估的是该开源源码组件，不是闭源 Codex App、Codex Cloud、ChatGPT 登录或 Python Codex SDK。

## 2. 可重复审计

审计脚本只读取显式提供的本地源码目录，不 clone、不联网、不读取 credential 或环境变量：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\audit_codex_runtime_source.ps1 -SourceDir <pinned-openai-codex-source>
```

成功时输出固定 markers：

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
codex_source_audit_status=pass
```

任一 marker 为 `False` 时脚本 fail closed，退出码为 `1`。

## 3. 协议与 Transport 证据

### 3.1 WireApi 只有 Responses

源码：`codex-rs/model-provider-info/src/lib.rs`

* `WireApi` enum 只有 `Responses` variant。
* `CHAT_WIRE_API_REMOVED_ERROR` 明确说明 `wire_api = "chat"` 已不再支持。
* MiniMax 提供的是 Anthropic-compatible `/v1/messages`，因此不能直接作为当前 Codex provider；Spike 必须验证 Responses-to-Anthropic translation gateway，或在 fork 内新增受测试约束的 Anthropic WireApi。

### 3.2 stdio JSONL 是文档化默认 transport

源码：

* `codex-rs/app-server/README.md`
* `codex-rs/app-server-transport/src/transport/stdio.rs`

README 把 stdio 描述为默认 transport，并明确使用 newline-delimited JSON（JSONL）。`start_stdio_connection` 提供对应实现。README 同时说明 app-server schema 默认生成 stable-only API surface，只有显式 opt-in 才暴露 experimental fields/methods。

这里的“可用于 Spike”来自 pinned source、默认 transport、stable-only schema gate 和可重复 contract test，不解释为 upstream 对未来 commit 的永久兼容承诺。TraceUSB 每次升级 pinned commit 都必须重新运行 source audit、schema diff 和 runtime contract tests。

### 3.3 WebSocket 与 dynamicTools 不进入目标架构

源码：`codex-rs/app-server/README.md`

* WebSocket transport 被明确标记为 `experimental / unsupported`。
* `dynamicTools` 和 `item/tool/call` 被明确标记为 experimental API，且要求 `experimentalApi=true`。

TraceUSB 因此只采用 stdio JSONL control/events，并通过 stable MCP 暴露领域 Tool；Spike 不依赖 WebSocket 或 `dynamicTools`。

## 4. MCP Client 证据

源码：

* `codex-rs/rmcp-client/src/lib.rs`
* `codex-rs/core/src/mcp.rs`
* `codex-rs/core/src/session/mcp_runtime.rs`

Pinned source 包含 `RmcpClient`、stdio server launcher、`McpManager` 和 thread/session MCP runtime 组合能力。Task 1 只确认 MCP client implementation 存在；MCP Tool 是否能绑定 server-side Case capability、是否会泄露 capability、是否存在其他 host-tool bypass，仍由后续 runtime manifest 和 Case-isolation tests 裁决。

## 5. Host Execution Capability 证据与风险

源码：

* `codex-rs/features/src/lib.rs`
* `codex-rs/core/src/config/config_tests.rs`
* `codex-rs/core/src/tools/handlers/shell_spec.rs`
* `codex-rs/core/src/tools/handlers/unified_exec.rs`

结论：

1. `shell_tool` 是 stable feature，pinned commit 中默认开启。
2. `unified_exec` 也是 stable feature；其默认值为 `!cfg!(windows)`，在 Windows build 上默认关闭，但不能依赖平台默认值。
3. Config tests 明确覆盖 `shell_tool = false` 并断言 `Feature::ShellTool` disabled，证明存在配置关闭路径。
4. 对应 handler/runtime 源码仍被编译进上游组件；Task 1 不能证明它们在 TraceUSB runtime 中不可达。

因此 Task 2 必须显式设置 `shell_tool=false`、`unified_exec=false`，启动实际 runtime 后捕获 model-visible tool manifest，并主动请求禁用 Tool 验证 deterministic rejection。若实际 manifest 仍出现 shell、exec、apply_patch、web、browser、file write 或其他直接主机副作用 Tool，则优先建立 compile-time capability profile；若仍需大范围改写 Codex core，触发 No-Go。

这与 Initial Full-Access Prototype 不冲突：TraceUSB Command Executor 接受未加 command whitelist 的 Windows command，但 runtime 不能绕过 TraceUSB 的 Evidence/Audit 执行通道。

### 5.1 无 Host Environment 的 stable 启动边界

Pinned source：

* `codex-rs/exec-server/src/environment.rs`：`CODEX_EXEC_SERVER_URL=none` 明确取消 default environment，并省略 local environment。
* `codex-rs/core/src/tools/spec_plan.rs`：无 environment 时 `add_shell_tools` 直接返回；`apply_patch`、`view_image` 和 `request_permissions` 也都要求 `environment_mode.has_environment()`。
* `codex-rs/config/src/config_toml.rs` 与 `codex-rs/core/src/config/mod.rs`：`request_user_input`、orchestrator skills/MCP 和 skill instructions 都有正式 TOML 关闭路径。

TraceUSB capability probe 采用 stable default `thread/start`，不发送 experimental `environments` 字段；受控子进程环境固定设置 `CODEX_EXEC_SERVER_URL=none`，同时使用正式顶层 `web_search = "disabled"` 并显式关闭 shell、unified exec、legacy web features、code mode、collaboration、apps、plugins、memory、`request_user_input`、orchestrator skills/MCP 和 bundled skill instructions。Manifest 提取器必须同时检查 function `name` 与无 `name` 的 hosted tool `type`，防止默认 Cached `web_search` 被漏检。

`environments: []` 只作为 diagnostic comparator 运行。它同样通过，但需要 `experimentalApi`，因此不进入产品集成边界。Task 7 的 Launcher/Backend 已用环境变量 allowlist 复现 `CODEX_EXEC_SERVER_URL=none`；Task 2 probe 本身仍只能证明 capability baseline，sidecar packaging 结论必须引用 `5.5` 的独立真实 launcher/release evidence。

### 5.2 `update_plan` 允许清单审计

Pinned source：

* `codex-rs/core/src/tools/handlers/plan.rs`
* `codex-rs/core/src/tools/handlers/plan_spec.rs`
* `codex-rs/protocol/src/plan_tool.rs`

`PlanHandler` 只解析 bounded `UpdatePlanArgs`，随后向当前 runtime session 发送 `EventMsg::PlanUpdate` 并返回 `Plan updated`。该 handler 不调用 command executor、不访问任意文件路径、不发起网络请求，也不写 TraceUSB Case/Evidence/Audit/Claim 领域状态。Runtime 自己对 conversation/rollout 的持久化仍受 Case-local `CODEX_HOME` 约束。

因此 `update_plan` 被列为唯一允许的 non-domain bookkeeping Tool。它只能表达模型的 advisory task plan，不能创建 InvestigationStep、Task、confirmed fact 或任何领域副作用。

### 5.3 Task 2 实际 Capability Manifest

Stable default probe 已对实际 Windows runtime 完成 `initialize`、`thread/start`、`turn/start` 和 `turn/completed` round trip，且无需 ChatGPT login、个人 `auth.json` 或 OpenAI cloud auth。

实际 model-visible manifest：

```text
tool_names=[update_plan]
unexpected_tools=[]
```

Fake Responses provider 随后主动请求七类禁用能力，runtime 均返回 `unsupported call`：

```text
shell=True
exec_command=True
apply_patch=True
view_image=True
web_search=True
request_user_input=True
skills=True
```

`component.json` 同时验证 runtime binary SHA256、pinned upstream commit、Apache-2.0 license refs、cargo-xwin source/lock/patch provenance、LLVM clang/LLD version，并对当前 build tree 中的 patch file 与 patched driver binary 重新计算 SHA256。缺失 patched driver 时 validator 必须 fail closed。Task 2 没有修改 pinned Codex source；兼容性修改只存在于仓库内可审计的 cargo-xwin patch，并保留 upstream MIT license。

### 5.4 Task 4 实际 MCP Manifest 与 Resource Boundary

配置 TraceUSB MCP server 后，真实 pinned runtime 的 model-visible manifest 为：

```text
list_mcp_resource_templates
list_mcp_resources
mcp__traceusb.case_status_read
mcp__traceusb.windows_command_execute
read_mcp_resource
update_plan
```

三个 MCP resource Tool 是 pinned Codex 在存在 MCP server 时加入的 read-only bookkeeping Tool，不是 TraceUSB 领域 Tool。Task 4 fake model 已主动调用它们：runtime 分别请求 internal server 的 `resources/list`、`resources/templates/list`、`resources/read`；由于 TraceUSB internal MCP 不声明 resources，这三项均精确以 `-32601 Method not found` fail closed。它们不消耗领域 step、不产生额外 Command/Evidence/Audit/Artifact，也不能访问任意 resource URI。

同一 probe 随后实际完成 `mcp__traceusb.case_status_read` 与 `mcp__traceusb.windows_command_execute`。6 次 Responses request 的 manifest、两个 TraceUSB wire schema 和 forbidden-field absence 均逐次精确一致；Tool result 通过 `TraceUSBToolOutcomeV1` strict JSON 校验。指定 Command 的 stdout/stderr bytes、Evidence JSON、组合 SHA256、portable refs、Artifact hashes、ToolOutcome、Command/Evidence DB、Audit DB/日志和 Case linkage 全部精确通过，capability 不进入 model requests、Case/runtime state 或 runtime stdout/stderr。Runtime 在 Responses wire 上省略 MCP `outputSchema`，但 HTTP MCP surface 的 `outputSchema` 与 `structuredContent` 均由同一 `TraceUSBToolOutcomeV1` 生成。Probe 证据见 `logs/architecture_spikes/task4-agent-mcp-runtime-probe.json`；它使用 deterministic fake Responses server，不是 live MiniMax provider evidence。

Internal MCP transport 允许无 Origin 的原生 client，只允许 loopback Origin，合法 notification 返回空 HTTP 202，同步领域 handler 在线程池执行；这些是 expanded focused tests 的 transport evidence，不是 probe JSON 字段。正式 `/api/agent/chat` runtime path 未迁移；共享 `CommandResult`/`execute_command()` 的实际兼容性变化是 `/api/commands/run` additive 返回 `audit_id`，以及所有 Command child environment 排除 `MiniMax_API_KEY`/`TRACEUSB_MCP_*`，同时不改写原始 Evidence bytes。

### 5.5 Task 7 Release Provenance 与 Sidecar Evidence

Task 7 将可再分发 component 固定为 versioned sidecar：

```text
runtime/agent/
  codex-source.lock.json
  config/traceusb-runtime.toml
  b24aa20107f365a1d0f06de9e0b28df5c516c7dd/
    traceusb-agent-runtime.exe
    component.json
    licenses/LICENSE
    licenses/NOTICE
```

`runtime/agent/codex-source.lock.json` 的可信 release lock 同时记录并验证：

```text
runtime_binary_sha256=e8303353df49922c254a7fe9abd0764876d581943b9cb810d2cae530a535d576
runtime_config_sha256=4d2756d09404b5ae29fb7a1b0331acef34721de1d3d41f3290e27f7613541e69
source_patch_sha256=74d6a7781de2de34c6cbd29b11d7228a3a2c11666568ff8b729c8c724ebde701
driver_patch_sha256=9817713e5208295544d35ad2c74663f0d6d9dafdf50b03da045cba292cc06496
driver_binary_sha256=1ceecedd70c6e1d655b756476fde558189809aab279523f3d8b79a4767ec93f2
license_sha256=aa5e89edcbbd01fc3fb188a527d8bdc0da5812305cab220c84348c14ea427288
notice_sha256=3c505dc54be731583470ef3584e5cb96d60df7add3e7e36294cf4dea8316a5cb
```

`build_portable.ps1` 在复制 sidecar 前运行完整 build provenance validator，不能通过替换 binary 后只重算 `component.json` 中的 binary hash 建立自声明闭环。`package_release.ps1` 再从静态 allowlist 重建 staging，并对 staged component、pinned source lock 和 package manifest 复验；SourceHome/Checkpoint overlap、source/output/work overlap、Windows 尾随点/DOS reserved device `ReleaseName`、reparse ancestor/entry、空 forbidden directory 和 mutable/credential state 均 fail closed。Clean build 删除旧 output 时不沿 junction target 递归；launcher 在 browser-open 异常路径也会关闭 Job Object 并清理 backend tree。

真实 launcher smoke `logs/architecture_spikes/task7-agent-runtime-portable-smoke-final.txt` 已让 packaged `TraceUSB.exe` 启动 backend 与 sidecar，12/12 required markers、完整进程观测、Case isolation、Command Evidence chain、completed replay、key/auth isolation 和 process-tree cleanup 全部通过。最终 baseline/new cold start 为 `1508/2598 ms`（delta `+1090`），launcher peak working set 为 `132530176/140656640` bytes（delta `+8126464`），runtime probe peak 为 `227229696` bytes（baseline `0`），portable tree 为 `169168604/441574251` bytes（delta `+272405647`）。Extracted release `TraceUSB-Task7-AgentRuntime-20260717` 的 archive SHA256 为 `43a4180e36a29139f329c278e4282bd232a4f4843fb5f9222d1652cd74830f73`，archive size 为 `157776637` bytes；package、extract relocation、Agent Runtime smoke 和 cleanup 均为 pass。Fresh extracted strict manifest 为 `4871` entries，missing/mismatch/unexpected 都是 `0`；component strict verifier pass。Release ZIP 中 sidecar 与上方静态六文件集精确一致，forbidden、mutable non-`.keep`、probe 和 reparse 都是 `0`；release 顶层只有 `6` 个文件、`0` 个目录。11 个 shipped implementation/design/provenance 文件在 repo、portable 与 ZIP 三处逐哈希一致。

最终验证为 focused `156 passed`、backend full `1206 passed, 1 warning`，并通过 frontend build、PyInstaller、Python compileall、8 个 PowerShell parser、docs governance、diff 与 secret Gate。Artifact-specific 数值只保存在 ZIP 外 sidecar/manifest/worklog，随包 design docs 不自引用当前 ZIP。Task 7 的 source/build/release provenance 因此已按独立切片完成。

该 release manifest 的 `checkpoint_conclusion=incomplete_evidence`。Task 7 pass 只证明 sidecar packaging 和 launcher boundary 可重复验证，不是 Task 8 Go，不表示正式 `/api/agent/chat`、legacy Report/Graph、live MiniMax、真实 process-kill 或真实 SSD/cross-host 已迁移/验证。

## 6. Thread、Rollout 与 State DB 证据

源码：

* `codex-rs/core/src/rollout.rs`：导出 `RolloutRecorder`、Thread item 和 session path 能力。
* `codex-rs/core/src/state_db_bridge.rs`：初始化 `StateDbHandle`。
* `codex-rs/state/src/runtime/threads.rs`：SQLite-backed `StateRuntime` thread metadata 和 `rollout_path` 查询/更新。
* `codex-rs/core/src/codex_thread.rs`：持有 rollout path 与 state DB handle。

这些能力适合保存 conversation context，但不能成为 TraceUSB 领域副作用真相。TraceUSB Store 继续决定 ToolCall attempt 的 `completed`、retry、`outcome_unknown` 和 replay；runtime Thread/rollout 只保留 correlation refs。

后续 crash Spike 必须验证 runtime ToolCall ID 的恢复行为，不能预设它在 crash 后稳定，也不能用 `case_id-run_id-step_index` 这种可能与重新规划冲突的派生字符串代替 durable ToolCall attempt identity。

## 7. License 与再分发

根目录 `LICENSE` 是 Apache License 2.0，允许修改和再分发，但必须遵守许可证中的 license copy、notice、修改声明和 trademark 边界。Pinned source 的根 `NOTICE` 实际为非空 `248` bytes，包含 OpenAI Codex copyright 与 Ratatui 派生代码 notice；Task 7 sidecar 按静态清单携带 `LICENSE` 与 `NOTICE`。当前 `LICENSE` SHA256 为 `aa5e89edcbbd01fc3fb188a527d8bdc0da5812305cab220c84348c14ea427288`，`NOTICE` SHA256 为 `3c505dc54be731583470ef3584e5cb96d60df7add3e7e36294cf4dea8316a5cb`。

目标产品名使用 `traceusb-agent-runtime.exe`，不把 OpenAI 商标、模型权利、ChatGPT 服务或闭源产品权利解释为随 Apache-2.0 一并授权。最终 release 的 `component.json` 还必须记录 upstream repository、pinned commit、binary SHA256、build profile 和 license refs。

## 8. Stable、Experimental、Removed 分类

| 能力 | Pinned source 分类 | TraceUSB 决策 |
|---|---|---|
| stdio JSONL transport | 文档化默认 transport；stable-only schema 是默认 surface | 用于 Spike control/events |
| WebSocket transport | experimental / unsupported | 不使用 |
| `dynamicTools` | experimental | 不使用；领域 Tool 走 MCP |
| MCP client | implementation present | Task 4 已验证 manifest、Case-bound capability 和 resource fail-closed；Task 5 继续 durable projection/recovery |
| `shell_tool` | stable，默认开启 | 显式关闭并做实际 manifest/rejection test |
| `unified_exec` | stable；Windows 默认关闭 | 仍显式关闭并做实际 manifest/rejection test |
| `CODEX_EXEC_SERVER_URL=none` | pinned source 文档化 sentinel | stable default thread 启动时禁用 host execution/filesystem environment |
| `update_plan` | core bookkeeping Tool | 允许；只发出 runtime `PlanUpdate` event，不拥有 TraceUSB 领域状态 |
| `thread/start.environments` | experimental | 仅 diagnostic comparator，不作为产品依赖 |
| Versioned runtime sidecar | TraceUSB packaging contract | Task 7 静态 allowlist + provenance verifier + extracted real-launcher smoke 已通过；不进入 PyInstaller onefile |
| Chat WireApi | removed | 不使用 |
| Responses WireApi | 唯一 provider wire variant | gateway 或 fork adapter 二选一继续验证 |
| Thread rollout / state DB | implementation present | 只存 conversation/correlation，不拥有领域副作用真相 |

## 9. Task 1 未知项的当前状态

1. **Task 2 已解决：** 最小 Windows runtime 已在无 ChatGPT login、无 `auth.json` 情况下启动并调用 loopback fake Responses provider。
2. **Task 2 + Task 4 已解决：** baseline manifest 只包含 `update_plan`；加入 MCP 后实际 manifest 只增加两个 TraceUSB Tool 和三个已主动验证 fail-closed 的 resource bookkeeping Tool，七类 host capability 仍无绕过路径。
3. **Task 3 synthetic 已解决，live provider 未解决：** golden fixtures 已覆盖 streaming、partial tool arguments、Tool result continuation、usage、error 和 cancellation；真实 MiniMax network transcript 尚缺。
4. **Task 5 durable boundary 已解决到 deterministic evidence 层：** runtime event、durable attempt、owner/replay、terminal Artifact/Audit 和 Command reconciliation 已验证；completed Command 不重复。真实 pinned-runtime/Windows Command OS process-kill matrix 仍未完成，不能把 deterministic cut-point coverage 写成全部真实 crash evidence。
5. **Task 6 Claim boundary 已解决到 Spike adapter contract：** confirmed Claim 必须经过 prior completed ToolOutcome、Evidence Gate 和 store-backed durable reload；自由 narrative、raw projection 与孤立 Audit 不进入 confirmed adapter。正式 Report/Graph 和 `/api/agent/chat` 尚未消费它。
6. **Task 7 packaging boundary 已解决：** sidecar build/license/provenance、静态 release、relocation、真实 packaged launcher、进程树清理和 size/startup/memory measurement 均有 pass evidence；release checkpoint 仍为 `incomplete_evidence`，不等于 Task 8 Go 或产品 release-candidate。
7. **仍未解决：** live MiniMax network round trip、正式 API/legacy Report/Graph migration、Full-Access Command 对 secret 的主动编码/变换/外写/网络外传决策、真实 process-kill matrix 和真实 SSD/cross-host handoff。

当前结论是 **Task 1–7 已形成 source/build/protocol-golden/session-MCP/durable-Claim/sidecar-launcher 分层证据；Task 8 已在 `docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md` 作出 GO，只允许进入独立 production migration design/plan**。Full-Access secret 主动变换/外传风险仅在受控原型边界接受；正式 API、live MiniMax、真实 process-kill 与产品 release 仍未完成。核心 migration Gate 不可接受时，仍回到 `codex/task6-durable-coordinator-snapshot@b4a09fd`。
