# Codex Responses → MiniMax Anthropic Protocol Matrix

## 1. 结论

Task 3 采用“纯协议转换核心 + 可注入 Anthropic transport”，只实现 pinned Codex runtime 实际使用的最小 Responses 子集，不实现通用 OpenAI Responses API。

当前 golden contract 已覆盖：

- system / developer / user / assistant text 映射；
- function 与 namespaced function Tool schema；
- `function_call` / `function_call_output` continuation；
- Anthropic text/tool streaming；
- Tool `partial_json` 原样拼接和 object validation；
- stop reason、usage、incomplete、timeout、transport error 和 cancellation；
- raw SSE framing / JSON validation；
- namespace alias collision、多 ToolCall、hosted Tool 和 secret echo 的 fail-closed 行为。

2026-07-18 production migration live probe 已补充真实 MiniMax direct Gateway 的 text、ToolCall 和 Tool result continuation：首次实测发现标准 Anthropic `ping` keepalive，补齐协议后复验通过。该证据不表示 pinned runtime→MCP 全链 live、正式 Agent API 迁移或 portable release 已完成。

## 2. Pinned 输入契约

审计对象：

```text
openai/codex commit: b24aa20107f365a1d0f06de9e0b28df5c516c7dd
request type: codex-rs/codex-api/src/common.rs::ResponsesApiRequest
event parser: codex-rs/codex-api/src/sse/responses.rs::process_responses_event
```

Gateway 接受：

| Responses 字段 | Task 3 策略 |
|---|---|
| `model` | 接收但不直传；backend 固定使用 `MiniMax-M3` |
| `instructions` | Anthropic top-level `system` 的第一段 |
| leading `developer/system` message | 按原顺序提升到 top-level `system`，使用明确 role boundary |
| `user/assistant` text message | 保序映射到 `messages[]` text blocks；相同 role 连续 block 合并 |
| `function_call` | assistant `tool_use`；arguments 必须是 JSON object |
| `function_call_output` | user `tool_result`；必须匹配先前 `call_id` |
| function tool | `name/description/parameters` → `name/description/input_schema` |
| namespace function tool | 使用 `namespace__name` 可逆 alias，并检测长度、字符集和 collision |
| `tool_choice="auto"` | `{"type":"auto"}` |
| `parallel_tool_calls=false` | 唯一支持模式；provider 返回第二个 ToolCall 时拒绝 |
| `reasoning={"summary":"auto"}` | 已知兼容字段，验证后不发送给 MiniMax |
| `include=["reasoning.encrypted_content"]` | 已知兼容字段，验证后不发送给 MiniMax |
| `prompt_cache_key` | 接收但不发送，避免 Thread/installation correlation 外泄 |
| `client_metadata` | 接收但不发送，避免 Thread/Turn 标识外泄 |
| `service_tier=null/auto/default` | 接收但不发送 |
| `stream=true`, `store=false` | 必须满足 |
| `max_tokens` | Responses request 不提供；由 backend 注入 bounded value |

以下输入 deterministic rejection：

- hosted `web_search`；
- custom/tool-search/local-shell Tool；
- image、structured/encrypted Tool output；
- late system/developer message；
- orphan、duplicate 或 unknown `call_id`；
- `store=true`、`stream=false`、非 auto tool choice、parallel ToolCall；
- `text` / output schema、stream options、未知 reasoning/include/service tier；
- provider tool name 超长、非法字符或 namespace alias collision。

## 3. Streaming 事件矩阵

| MiniMax Anthropic event | Responses event | 约束 |
|---|---|---|
| `ping` | 不产生下游事件 | 作为 Anthropic keepalive 忽略；不能替代 `message_start` 或 terminal event |
| `message_start` | `response.created` | 只能出现一次；读取非负 input/cache tokens |
| text `content_block_start` | `response.output_item.added` message | index 不得重复 |
| `text_delta` | `response.output_text.delta` | 同时累积完整 text |
| text `content_block_stop` | `response.output_item.done` message | done 包含完整 text |
| tool `content_block_start` | `response.output_item.added` function call | provider name 必须存在于当前 request alias map |
| `input_json_delta` | `response.function_call_arguments.delta` | 原始 `partial_json` 不 canonicalize |
| tool `content_block_stop` | `response.output_item.done` function call | 拼接结果必须是 JSON object；done arguments 是权威输入 |
| `message_delta.stop_reason=tool_use` | terminal state cache | 最终 `end_turn=false` |
| `end_turn` / `stop_sequence` | terminal state cache | 最终 `end_turn=true` |
| `max_tokens` | `response.incomplete` | 不伪装 `response.completed` |
| `message_stop` | `response.completed` 或 `response.incomplete` | 所有 block 必须先 stop |
| provider `error` | sanitized `response.failed` | 不透传原始 provider body/message |

Pinned parser 会忽略普通 `response.function_call_arguments.delta`；因此当前 runtime 的 Tool 执行只能以 `response.output_item.done.arguments` 为权威。Delta 仍保留在 wire contract 中，供诊断和未来 parser 升级使用，但不能被解释为已执行 ToolCall。

## 4. Usage 与 terminal shape

Completed usage 固定生成：

```json
{
  "input_tokens": 0,
  "input_tokens_details": {"cached_tokens": 0},
  "output_tokens": 0,
  "output_tokens_details": {"reasoning_tokens": 0},
  "total_tokens": 0
}
```

所有值必须来自验证过的非负整数。`total_tokens=input_tokens+output_tokens`；不透传未知 provider usage 字段。

## 5. Error、timeout、transport 与 cancellation

- Request contract 失败：`GatewayRequestInvalid`。
- Provider event/order/JSON 失败：`GatewayProtocolError`。
- Timeout：`GatewayTimeout`，只暴露固定 public message。
- HTTP/transport failure：`GatewayTransportError`，不读取或转发非 2xx response body。
- Cancellation：原样传播 `asyncio.CancelledError`，并关闭 upstream iterator/HTTP stream。
- `safe_failure_event()` 只写 bounded code 和 fixed message；不包含 exception cause、header、API Key、完整 prompt 或原始 body。
- API Key 只存在于 backend transport 的 `x-api-key` header；不进入 translated payload、event、fixture 或 error。

## 6. Golden evidence

Fixtures：

```text
backend/tests/fixtures/minimax_protocol/
```

测试：

```text
backend/tests/test_codex_minimax_gateway.py
32 passed
```

Fixture manifest 明确标记 `sanitized_synthetic`，并由测试扫描：

- UTF-8 / JSON / JSONL 可解析；
- 无 `MiniMax_API_KEY`、authorization/header marker、token prefix；
- 无本机绝对路径；
- 无真实客户 Case、日志或 prompt。

## 7. 外部审查状态

Codex 已先完成 pinned source、实际 runtime request 和现有 MiniMax client 审计。随后按用户要求启动独立 Claude Code 反方审查，但本机连接返回：

```text
UNKNOWN_CERTIFICATE_VERIFICATION_ERROR
```

失败诊断已保存到 `logs/claude_reviews/2026-07-16-task3-minimax-gateway-claude-review.md`。外部审查不可用不改变本地 source/test evidence，也未被伪装成 Claude pass。

## 8. Spike 快照与后续 Gate

以下列表是 Task 3 当时的 evidence 快照；production migration 新增 live evidence 见 8.2：

1. 真实 MiniMax streaming/tool transcript 与网络 round trip；
2. loopback listener、短生命周期 capability 和 Case binding；
3. runtime → gateway → MiniMax → MCP Tool 的真实两轮 Agent Loop；
4. production `/api/agent/chat` 迁移；
5. sidecar packaging、process supervision 和 portable launcher smoke。

Task 4 已建立 server-bound MCP session，并用真实 pinned runtime 证明 actual TraceUSB MCP manifest、三个 resource bookkeeping Tool 的 fail-closed 行为以及两个领域 Tool result continuation。该 probe 直接使用 deterministic fake Responses server，尚未经过真实 MiniMax network；因此它只关闭 runtime→MCP transport/Case binding，不关闭 live provider gate。Task 5–7 再验证 runtime event projection、crash recovery 和真实 sidecar round trip。Task 8 在缺少这些 evidence 时不得给出 Go。

### 8.1 Task 4 runtime→MCP 补充证据

`logs/architecture_spikes/task4-agent-mcp-runtime-probe.json` 记录：

```text
status=pass
model_request_count=6
manifest_exact_each_request=true
traceusb_wire_schema_exact_each_request=true
forbidden_schema_keys_absent_each_request=true
mcp_resource_calls_fail_closed=true
mcp_resource_errors_exact=true
mcp_tool_results_strict_json_valid=true
mcp_read_tool_result_completed=true
mcp_command_tool_result_completed=true
domain_steps_reserved=2
command_evidence_complete=true
capability_absent_from_model_requests=true
capability_absent_from_runtime_and_case_state=true
capability_absent_from_runtime_process_output=true
auth_json_absent=true
```

`command_evidence_complete=true` 的子检查覆盖 exact stdout/stderr bytes、Evidence JSON、组合 SHA256、portable paths、ToolOutcome、Artifact hashes、Command/Evidence DB、Audit DB/日志与 Case linkage。这份证据同时确认 pinned runtime 的 MCP Tool `outputSchema` 没有进入 Responses wire；gateway 不需要为该字段增加未经实际 wire 证明的兼容逻辑。HTTP MCP 自身仍用统一 `TraceUSBToolOutcomeV1` 保证 advertised schema 与 `structuredContent` 一致。

Internal MCP 的 Origin policy、合法 notification empty-202 和同步 handler off-event-loop 由 expanded Task 4 focused `120 passed, 1 warning` 证明，不是上述 probe JSON 字段。Probe 仍直接连接 deterministic fake Responses server，不经过真实 MiniMax network；它关闭 runtime→MCP schema/result/Case/secret transport gate，但不关闭 live provider 或 durable recovery gate。正式 `/api/agent/chat` runtime path 未迁移；`/api/commands/run` additive `audit_id` 与 Command child-env secret exclusion 是共享 Command Executor 的实际兼容性变化。

Task 5 Preflight 已把 secret-safe bounded `stdout_preview` / `stderr_preview` 放入 strict ToolOutcome；每项包含原始 byte count、`utf-8-errors-replace`、truncation 和最多各 1000 字符的 head/tail，原始 stdout/stderr Evidence bytes 不改写。真实 pinned runtime probe 逐字段精确验证指定 Command marker 位于 preview，且 Command schema 180 秒、MCP deadline 240 秒、margin 60 秒。由此关闭“模型无需 file/resource bypass 即可读取第 1 步 Command 内容”的语义 Gate；durable projection、crash/replay 和完整 pinned runtime live 链仍未关闭，因此仍不能声明完整 2–10 步恢复闭环。

### 8.2 Production migration live Gateway evidence（2026-07-18）

`scripts/probe_live_minimax_gateway.py` 使用系统配置的 MiniMax credential，仅发送 synthetic marker 与 synthetic Tool outcome，不发送 Case/Evidence/客户数据，也不持久化 provider raw content。证据保存到 ignored local artifact `logs/architecture_spikes/live-minimax-gateway.json`。

```text
status=pass
model=MiniMax-M3
text_marker_observed=true
tool_call_observed=true
tool_name=case_status_read
tool_arguments_json_object=true
tool_result_continuation_observed=true
live_cancellation_propagated=true
secret_scan_passed=true
raw_provider_content_persisted=false
```

首次 live 失败精确暴露 `message_start` 后的 Anthropic `ping`；Gateway 现按 keepalive 语义忽略 `ping`，但仍要求真实 `message_start`、content lifecycle 和 terminal event。后续 live probe 在收到首个下游 event 后取消 synthetic 长 stream，`asyncio.CancelledError` 穿过 Gateway/translator/HTTP transport 原样传播。此证据关闭 direct Gateway live text→Tool→continuation 与 client cancellation，不关闭真实 429/503/timeout、Runtime operator cancel、pinned runtime/MCP crash 或真实 process-kill Gate。

### 8.3 Production migration full Runtime live evidence（2026-07-18）

`scripts/probe_live_codex_runtime.py` 使用 strict component verifier 已通过的 ignored portable home，创建全新 synthetic empty Case，并直接调用故意未注册的 `CodexRuntimeAgentChatBackend`。模型被明确要求只调用一次 `case_status_read`，禁止 Command 和 Claim。

```text
status=pass
runtime_component_commit=b24aa20107f365a1d0f06de9e0b28df5c516c7dd
runtime_component_sha256=e8303353df49922c254a7fe9abd0764876d581943b9cb810d2cae530a535d576
runtime_status=completed
agent_chat_schema_valid=true
planner_mode=codex_runtime
runtime_thread_id_present=true
runtime_turn_id_present=true
case_status_read_exactly_once=true
tool_calls_completed=true
terminal_audit_present=true
terminal_artifact_sha256_present=true
windows_command_executed=false
claim_proposed=false
final_marker_observed=true
secret_scan_passed=true
```

该证据关闭 pinned runtime→loopback Gateway→live MiniMax→MCP read Tool→durable Store→terminal Artifact/Audit→API mapper 的 synthetic 全链。它不关闭 live Command/Claim、429/503/timeout/cancel、进程 kill/crash、默认 backend 或 portable release Gate。

### 8.4 Production migration live Command→Claim evidence（2026-07-20）

`scripts/probe_live_codex_command_claim.py` 在 strict component verifier 已通过的 ignored portable home 中创建全新 synthetic Case，直接调用故意未注册的 `CodexRuntimeAgentChatBackend`。真实 MiniMax 被要求 exactly once 执行固定 `Write-Output` Command，从 Tool result 读取 Evidence ID 与 durable `details.source_tool_call_id`，再 exactly once 提交 confirmed Claim。

```text
status=pass
runtime_status=completed
windows_command_exactly_once=true
command_marker_observed=true
source_tool_call_id_round_trip=true
claim_propose_exactly_once=true
claim_confirmed=true
claim_evidence_gate_passed=true
graph_projection_present=true
graph_audit_present=true
report_projection_present=true
final_marker_observed=true
secret_scan_passed=true
raw_provider_content_persisted=false
```

证据保存于 ignored artifact `logs/architecture_spikes/live-codex-command-claim.json`。Command outcome 现在把当前 durable ToolCall ID 作为 `details.source_tool_call_id` 返回；Claim Tool schema description 明确要求模型复用该值，不放宽 Evidence Gate，也不允许伪造 source ID。该证据关闭 synthetic live Command→Evidence→verified Claim→Graph/Report 链，不关闭真实 429/503/timeout/network error、其余独立 crash matrix、默认 backend、portable release 或真实 SSD/cross-host Gate。

### 8.5 Production migration live timeout/network failure evidence（2026-07-20）

`scripts/probe_live_minimax_failures.py` 使用 synthetic prompt 对 actual MiniMax endpoint 施加 `0.001` 秒 client budget，真实 HTTP path 确定映射为 bounded `GatewayTimeout`；另用 OS 分配后关闭的 loopback TCP port 和 synthetic local credential 触发真实 socket connection failure，确定映射为 `GatewayTransportError`。ignored artifact `logs/architecture_spikes/live-minimax-failures.json` 记录：

```text
status=pass
provider_endpoint_timeout_observed=true
controlled_loopback_network_failure_observed=true
controlled_network_failure_is_provider_response=false
provider_429_observed=false
provider_503_observed=false
raw_provider_content_persisted=false
secret_scan_passed=true
```

该证据关闭实际 provider endpoint timeout 与受控 OS network failure 的 secret-safe exception mapping；closed-loopback failure 不是 MiniMax provider response，不能表述为 provider outage。真实 provider 429/503 只有在自然发生或存在可控 provider 条件时才可关闭，当前仍保持未完成。

### 8.6 Active Turn Gateway/MCP listener crash evidence（2026-07-21）

Runtime host 现在公开等待 Gateway/MCP listener task 停止的监督原语；Turn driver 将 listener 与 durable terminal future 竞速，listener 先停止时立即写入固定、secret-safe 的 interrupted disposition，而不是等待 1800 秒 Turn timeout。`scripts/probe_gateway_listener_crash.py` 使用真实 pinned runtime 与 live MiniMax，分别在独立 synthetic Case 的 durable `TurnStarted` 后关闭 Gateway 与 MCP listener：

```text
status=pass
active_turn_observed_before_fault=true
faulted_listener=gateway|mcp
listener_stopped=true
durable_run_status=interrupted
durable_error_code=runtime_gateway_listener_failed|runtime_mcp_listener_failed
terminal_artifact_absent=true
gateway_listener_closed=true
mcp_listener_closed=true
secret_scan_passed=true
raw_provider_content_persisted=false
```

ignored evidence 为 `logs/architecture_spikes/gateway-listener-crash.json` 与 `logs/architecture_spikes/mcp-listener-crash.json`。该证据关闭 Gateway/MCP listener 各自的 active-Turn crash/disposition/cleanup Gate；backend process 的独立 crash 仍需证据。

### 8.7 Backend worker process crash/recovery evidence（2026-07-21）

`scripts/probe_backend_process_crash.py` 启动独立 Python backend worker；worker 使用真实 pinned runtime/live MiniMax 建立 durable active Turn 后，parent 以 OS process kill 终止 backend。Windows Job Object 随 backend handle 关闭而清理 runtime sidecar；Gateway/MCP listeners 同时消失。Probe 使用 30 秒短 lease 缩短故障实验，生产 `SQLiteRuntimeProjectionStore` 默认仍为 300 秒；lease 到期后由新的 Store 实例调用既有 recovery 原语：

```text
status=pass
backend_process_killed=true
backend_exit_code_nonzero=true
runtime_process_survived=false
gateway_listener_closed=true
mcp_listener_closed=true
expired_owner_recovered=true
durable_run_status=interrupted
terminal_artifact_absent=true
secret_scan_passed=true
raw_provider_content_persisted=false
```

ignored evidence 为 `logs/architecture_spikes/backend-process-crash.json`。这关闭 backend worker 独立 OS crash、Job cleanup 与新进程 recovery Gate；它不把缩短的 probe lease 解释为生产 lease 已改变。

### 8.9 Findings-first live quality Gate（2026-08-08）

真实 synthetic Gate 以 packaged Runtime 启动 MiniMax-M3，并在两个自然语言 Findings-first
场景中完成首个 `case_status_read`；随后 M3 返回同一响应中的多个 `tool_use` block。由于当前
Responses→Anthropic Gateway 的 pinned 契约明确设置 `parallel_tool_calls=false`，第二个 ToolCall
按 fail-closed 规则触发 `invalid_provider_stream`，Runtime durable 状态为
`interrupted/runtime_error`。这验证了“provider 可能无视 single-tool 约束”的失败路径，不能
解释为 Evidence、Claim 或报告质量通过。

Runner 已将这类 Runtime/协议中断归类为 `transport_failed`；只有没有任何 ToolCall 的明确
`provider_timeout` / `provider_transport_error` 才归类 `provider_unavailable`。当前未放宽
多 ToolCall、未增加 retry、未增加第 43 个 Tool；若以后改变该契约，必须重新审查并发、single-writer、
ToolOutcome exactly-once 和回放语义。脱敏证据见：
`build/live-validation/20260808-quality-gate/live-quality-package-v2.json` 与
`build/live-validation/20260808-quality-gate/live-quality-diagnosis.json`。

Gate evaluator 的后续 deterministic remediation 已补齐 confirmed Claim text 与
`known_limitations` boundary，并将 Registry 校验收紧为 exact 42 的有序 fingerprint；这只
增强 Gate 的 fail-closed 判定，不放宽 Gateway 的单 ToolCall 契约。

## 9. Kill criteria

出现以下任一证据时停止 gateway 路线，评估 Fork 内原生 Anthropic WireApi：

- 真实 MiniMax `partial_json` 无法无损重建；
- Tool result 后无法继续同一 Agent Loop；
- MiniMax event 顺序偏离 Anthropic contract，必须依赖大量 heuristic；
- Gateway 必须维护无法从完整 Responses history 重建的跨请求隐式状态；
- namespace alias 无法满足 provider name 限制或无法消除 collision；
- parallel ToolCall 无法禁止，导致 durable projection 失真；
- cancellation/timeout 会产生错误 completed、挂死或无限 retry；
- hosted Tool 无法从 runtime manifest 移除；
- Gateway 回归矩阵明显扩大到大部分通用 Responses API。

### 8.10 MiniMax serial read-batch compatibility preflight（2026-08-08）

为验证是否可以在不放宽生产 Gateway 的前提下兼容同一响应中的两个只读 `tool_use`，新增
`docs/design/83_MINIMAX_SERIAL_READ_TOOL_BATCH_V1.md` 与 pinned Runtime probe
`scripts/probe_runtime_serial_read_batch.py`。Probe 使用 fake Responses server、loopback MCP、真实
durable Store 和现有 Runtime binary；不调用 live MiniMax，不使用客户数据，不改 Gateway/Runtime
production code。

结果文件：`build/agent-runtime/serial-read-batch-preflight.json`（schema v2、5 个独立 synthetic
trial、ignored）。关键结果：

```text
status=fail
iteration_count=5
parallel_tool_calls=false=true
provider/function-call order=true
continuation with 2 calls + 2 results=true
all_mcp_calls_ordered=false
mcp_call_orders=serial-read-call-2 -> serial-read-call-1 (5/5)
max_in_flight=1
durable_tool_calls=2 per trial (all completed)
all_model_request_count_is_two=true
all_probe_errors_absent=true
no_session_busy=true
secret_scan_passed=true
```

因此当前 Runtime 虽然没有并发执行、每个 trial 都完成两次调用并发送一次完整 continuation，
但不能证明 MCP 到达顺序等于 provider block index。`serial_read_batch_v1` 不可启用；Gateway 继续对多
ToolCall 默认 `reject`，不增加 arrival-order mutex、retry、provider fallback、隐藏 deferred
state、Tool 43 或新 authority。若未来继续推进，必须先提供可重建且可验证的 pinned Runtime
dispatcher serial patch，再重做 order、exactly-once、fault/replay、cancel/timeout、
`outcome_unknown` 与 packaged synthetic Gate。
