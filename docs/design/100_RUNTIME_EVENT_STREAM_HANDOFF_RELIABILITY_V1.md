# Runtime Event-Stream Handoff Reliability v1

## 1. 目的

本切片只为 provider-free、probe-only 诊断增加一个受界定的观察面，定位 Runtime
事件从 Gateway 翻译到 TraceUSB durable projection 之间的停止阶段。它用于解释
`runtime_event_stream_failed`，不改变生产 Runtime、Gateway、MCP、Store 或 UI 的
权威语义。

目标观察链路：

```text
gateway_translated
  → runtime_event_seen
  → projector_accepted
  → mcp_durable_accepted
  → tool_completed
  → terminal
```

## 2. 已确认边界

* `RuntimeEventStreamDiagnostics` 默认值为 `None`，只能由 deterministic probe 或
  synthetic fixture 显式注入；环境变量、HTTP、UI 和普通生产构造路径不能开启它。
* 观察器不是 authority，不得驱动 Run status、Tool execution、retry、replay、
  Evidence Gate、cleanup 或任何副作用。
* 观察器只接收 bounded primitive：事件序号、allowlist 内 event kind、阶段计数、
  terminal flag、固定 closure reason 和 server-owned failure code。
* 永远不接收或保存 Runtime event、Tool name、arguments、result、ID、SSE、stderr、
  路径、异常正文、provider raw 或 secret。
* observer 异常、overflow、unknown kind、unclosed、序列冲突全部使 evidence
  `fail`，但带 observer 与不带 observer 的 durable Run/ToolCall/Audit/Artifact
  必须保持一致。
* `closure_reason` 仅属于 probe artifact：
  `turn_terminal`、`protocol_error`、`process_exit`、`stream_eof`、
  `projector_error`。
* 跨 sidecar/event-loop 的 event ordinal 是 observation order，不是跨线程因果证明；
  source/package parity 保留各自原始 bounded 事件序列，同时以阶段计数、closure、terminal
  和 event-kind multiset 做 canonical parity。
* 生产 Runtime Registry 必须保持 exact 42，生产 Runtime/Gateway/serial-read
  policy 继续 `REJECT`；不新增 Tool、DB/schema、authority、UI、retry/fallback 或
  provider protocol 变更。

## 3. 诊断契约

probe payload 的顶层必须严格包含以下 bounded 字段（finalizer 不接受额外字段）：

```text
schema_version
status = pass | not_reproduced | fail
synthetic_input_only
provider_called = false
synthetic_provider_called = true
production_policy = REJECT
runtime_registry_tool_count = 42
registry_exact_42 = true
raw_provider_content_persisted = false
secret_scan_passed = true
happy_path
fault_matrix
replay_and_observer_parity
persistence_cut
source_package_parity = pending
```

`happy_path` 只允许 three-tool durable counts、bounded Gateway diagnostics 与
`runtime_event_diagnostics`；`fault_matrix` 只允许四个命名场景及其 bounded event
sequence/count、projector accepted count、closure、terminal、sentinel、tail 组合；
`replay_and_observer_parity` 只允许 on/off/throwing durable summaries、completed
exact-once、unknown replay block 与 TurnDriver parity；`persistence_cut` 只允许
completed adoption 与 side-effect uncertainty recovery 摘要。任何 provider payload、
event object、ID、arguments、path、secret、raw exception 或额外字段均 fail closed。
无法由 deterministic fixture 复现时只能写 `not_reproduced`，不能猜测 MiniMax、provider
或真实 Runtime race 的根因。

## 4. Deterministic Phase A 矩阵

至少覆盖：

1. 三步 handoff 全成功：3 个 translated ToolCall、3 个 durable completed、terminal。
2. 第三步进入 provider 后、Runtime event 前 EOF：前两步 completed，closure=`stream_eof`。
3. 第三步 fatal `ProtocolError`：completed prefix=2，closure=`protocol_error`。
4. 第三个 event 已 seen、projector 前 synthetic exception：closure=`projector_error`，
   不保存异常类型或正文。
5. `ProcessExited`、尾部事件、sentinel 的严格顺序可观察。
6. 第三个 ToolCall durable 后 persistence cut：completed call 可 exact replay 且
   handler 只执行一次；存在 side-effect uncertainty 时为 `outcome_unknown`，禁止
   自动 replay。
7. observer exception、overflow、unclosed、unknown event kind 均 fail closed，且
   不改变 Runtime 结果。

## 5. 验证与停止条件

验证顺序：focused Process/Turn/Projector/MCP/Store/probe → affected/full backend →
compileall、docs governance、`git diff --check` → fresh package component、strict
manifest、portable smoke、health/hygiene → source/package payload parity。

出现以下任一情况立即停止本切片并保留 `not_reproduced` 或 `fail`：

* observer 改变 durable outcome、调用次数、时序或 cleanup；
* raw、secret、path、ID、arguments 或异常正文进入 artifact；
* completed replay 重执行，或 `outcome_unknown` 被自动 replay；
* unknown/overflow/unclosed 仍可通过；
* Registry 不再 exact 42、生产 policy 不再 `REJECT`；
* source/package 不一致或 cleanup 泄漏；
* 必须升级 pinned Runtime 或修改 provider 协议才能继续。

本切片不能 retroactively 定位 2026-08-14 的 MiniMax live candidate，也不代表
live semantic quality、真实客户、外部 Windows 10、SSD/cross-host、OS process-kill、
签名或 public binary 已完成。

## 6. Phase A 实现证据（2026-08-14；remediation 前历史快照）

Phase A 已在当前 pinned Runtime、SQLite Store、Runtime Projector 和 MCP Bridge
组成的 provider-free synthetic seam 中完成：

* `three_tool_terminal` 与四类事件流 fault matrix 均通过；
* 第三个 ToolCall 已 durable 后中断时，fresh owner generation 可以 adopt 已提交
  completion，replay 返回 `completed` 且 handler 总调用次数保持为 3；
* side-effect uncertainty 在 handler 仍为 `running` 时被中断后，durable 状态为
  `outcome_unknown`；fresh owner 只能读取同一 unknown，不会自动再次执行 handler，
  `replay_completed=0`；
* observer 开关、throwing observer、completed replay、unknown replay block、
  actual configured secret/path/raw scan 和 source/package canonical parity 均通过。

历史证据目录（仅保留作对照）：

```text
build/live-validation/20260814-runtime-event-stream-handoff-v1/
```

其中 `evidence-index.json` 曾为 `status=pass`，source/package payload SHA256 相同，
Registry exact 42，production policy=`REJECT`。由于该快照使用 remediation 前 finalizer，
不能作为当前 revision 的最终 PASS；它只证明当时的本机 source/package synthetic seam，
不替代真实客户、外部 Windows、SSD/cross-host 或 live MiniMax 证据。

## 7. Remediation v4 closeout（2026-08-14；Sol targeted PASS）

P1/P2 remediation 已完成。finalizer 现在对 source/package probe 执行 full-contract、
exact keys/types、event list kind multiset/count/accepted-count、closure/terminal/failure-code
组合、replay/persistence 与 bounded-output 校验；completed happy path 只接受
`turn_terminal + server_failure_code=None`。synthetic
`CodexRuntimeTurnDriver._project_events` seam 记录并校验
`ProcessExited → tail event → stream_finally sentinel` 实际顺序，throwing observer parity
直接穿过同一 TurnDriver projector。负向测试不再依赖 frozenset iteration order。

最终 fresh package/evidence：

```text
dist/TraceUSB-runtime-event-handoff-remediation-v4/
build/live-validation/20260814-runtime-event-stream-handoff-remediation-v4/
```

focused=`17 passed`；affected Runtime/Composition/MCP/Projector/Store=`240 passed /
1 warning`；full backend=`2506 passed / 3 skipped / 1 warning`。component verifier=`pass`、
strict manifest=`5123/0/0/0`、source/packaged probe 与 strict finalizer=`pass`、portable
smoke=`exit 0`，post-smoke health/hygiene、compileall、docs governance 与
`git diff --check` 均通过。v4 `evidence-index.json` SHA256=
`60C2E9F45D0BC967C3F98B38F12107C7FB951D2E2EC70BE0364E1050FB6A5022`；index 引用的
`source_probe.json` / `packaged_probe.json` 均存在；canonical payload SHA256 均为
`ff3eff90f0dfa54192615d5c522b2028fe17e83beee4c5c9f328fb5f1f5a26ec`。

Sol targeted `remediation_check` verdict=`PASS`，P0/P1/P2/P3=`0/0/0/0`；review
fingerprint=`a330cef785f1c18172542a756f774ae183a6c0b10654b2abb62e5a5815ea3ec6`。
该 fingerprint 使用 `traceusb.sol_targeted_review_fingerprint.v2`，覆盖 branch、HEAD、
porcelain entry set、非文档 tracked/staged diff、非文档 untracked 内容 SHA256、v4 evidence
index 与 package manifest；closeout 文档内容由 docs governance 独立验证以避免自引用。该结论
仍只支持 deterministic local/source/packaged evidence，不是 live MiniMax、
真实客户、外部 Windows、SSD/cross-host、签名或 public binary 验证。
