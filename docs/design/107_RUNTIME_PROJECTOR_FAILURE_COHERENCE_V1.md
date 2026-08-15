# 107_RUNTIME_PROJECTOR_FAILURE_COHERENCE_V1：Runtime projector failure coherence

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目的

106 只证明 105 的 bounded live evidence 出现：第四个 Agent message 被观察但未被 projector 接受、
closure=`projector_error`、durable `claim_propose=outcome_unknown`，同时 Runtime server code=
`runtime_event_stream_failed` 而 durable failure guidance=`unknown_runtime_failure`。artifact 没有 message
timestamp/item identity 或 exception detail，所以 live root cause 必须继续保持 unknown。

本切片不读取 live raw 或重试 provider，而是在 production 同路径对象上建立 provider-free deterministic
fault matrix，回答两个独立工程问题：

1. 两个 distinct Agent message 合法共享 millisecond timestamp 时，pending checkpoint 是否会把顺序事件
   误判为冲突；
2. Tool outcome 已 durable 为 `outcome_unknown` 并释放 owner 后，紧接着的 server-owned projector failure
   能否在不覆盖既有 authority、不接受 stale owner 的前提下形成 durable/guidance code coherence。

只有 deterministic matrix 确认代码缺陷才实施最小 remediation；不能因此把 105 live 根因改写为已确认。

## 2. Phase A fault matrix

新增 bounded probe，使用 temporary `TRACEUSB_HOME`、real `SQLiteRuntimeProjectionStore`、
`RuntimeEventProjector`、`CodexRuntimeTurnDriver._project_events`、`RuntimeEventStreamDiagnostics` 与 synthetic
read/write ToolOutcome；不调用 provider、不执行 Command、不保存 raw event text。

场景必须 exact：

1. `same_ms_distinct_item_sequence`：同 thread/turn、不同 non-empty `item_id`、不同文本、相同
   `completed_at_ms`，按 stream arrival order保留后一消息；不得产生 projector error。
2. `same_ms_same_item_mutation`：同 `item_id`、同 timestamp 但内容变化必须
   `RuntimePendingCheckpointConflict`，原 checkpoint bytes不变。
3. `projector_error_after_outcome_unknown`：两个 completed read prefix + 一个 durable
   `claim_propose=outcome_unknown` 后注入 projector conflict；observer closure/code 必须为
   `projector_error/runtime_event_stream_failed`。
4. `outcome_unknown_no_replay`：fresh owner 重观察相同 runtime call只能得到 `UNRESOLVED` 与 original
   unknown outcome；ToolCall count、outcome bytes 与 terminal artifact保持不变，自动 handler/retry=0。
5. `failure_code_coherence`：上述同一最新 owner generation 产生的 server failure只能在 durable Run error
   code 为空时 refinement 一次；Runtime server code、durable Run code和 guidance code exact一致。

probe artifact 只保留 schema、closed scenario/status/code/count/boolean、source/package parity，不包含 Case/
Run/Step/ToolCall/item ID、message、argument、outcome detail、path、exception、raw/provider content或secret。

## 3. 最小 remediation contract

### 3.1 same-ms checkpoint

pending checkpoint schema保持 `traceusb.agent_turn.pending.v1`，不新增持久化 identity。projector只在当前
live instance 内保存最近 accepted `item_id`：

- newer timestamp：沿用现有更新；
- same timestamp + same item：exact replay允许，内容变化仍 fail closed；
- same timestamp + distinct item：按当前单一 event stream arrival order更新 checkpoint；
- restarted projector没有 in-memory prior item identity，因此 same-time不同内容继续 fail closed。

这不会使用 timestamp 推断 provider semantic identity，也不会放宽跨 restart/tamper 冲突。

### 3.2 interrupted failure refinement

`interrupt_runtime_run()` 对 already interrupted、owner已释放且 Run error code为空的状态，只在以下条件
全部成立时允许一次 bounded refinement：

1. 至少一个 durable latest-generation ToolCall 为 `outcome_unknown`；
2. 调用方 `owner_instance_id/generation` 与该 latest unknown generation exact一致；
3. Run无 terminal artifact/audit authority；
4. existing error code为空；existing non-empty code保持 immutable；
5. error code/detail继续经过既有 bounded/secret scrub。

stale owner、无 unknown child、terminal Run、existing non-empty error code均不得改写。unknown ToolOutcome与
no-replay barrier不变，refinement不把 side effect写成 completed/failed。

## 4. Gate 与边界

验证顺序：Phase A focused signal → remediation focused/negative → projector/store/Turn/guidance/handoff
direct regression → compileall/docs/diff → source probe → fresh embedded package → source/package byte parity、
component、strict manifest、portable smoke与post-smoke hygiene。

本切片不修改 finalizer历史 contract，不新增 Tool/DB/schema/authority/UI/prompt/provider protocol/retry/
fallback；Registry exact 42，生产 Runtime/Gateway/serial-read policy=`REJECT`。任何 probe/remediation pass
都不等于 105 live root cause proof、semantic pass或production enablement。真实客户、外部 Windows、SSD/
physical cross-host、签名/public binary不在本 Gate。

## 5. 实现与验证结果（2026-08-15）

Phase A 在未修生产代码上得到预期 `status=fail`，SHA256=
`4F2F2FE3F5BAB71C72EA22C5901CDCB08982257305143915906EAF236D5ECC24`：distinct item/same-ms 被错误拒绝；
projector observer 已闭合为 `projector_error/runtime_event_stream_failed`，但 durable Run code为空、failure
guidance=`unknown_runtime_failure`；stale owner没有显式拒绝。same-item mutation原 bytes、outcome-unknown
no-replay和无 terminal artifact均保持成立。

最小 remediation 已落地：

1. `RuntimeEventProjector` 只在当前实例内记住最近 accepted `item_id`；same timestamp + distinct item按该
   单一 stream arrival order更新，same item mutation仍冲突，restart后没有 identity时仍 fail closed；pending
   schema保持 `traceusb.agent_turn.pending.v1`，没有持久化 `item_id`。
2. `interrupt_runtime_run()` 对 owner已释放、code为空的 interrupted Run只允许 latest unknown owner
   generation refinement一次；stale owner、无 unknown child、terminal authority与existing non-empty code均
   不可改写。ToolOutcome、ToolCall count/hash、no-replay barrier和terminal authority未改变。

remediation 后 source/package probe byte-identical且 `status=pass`，SHA256=
`B6779192CCF3C38A1737ED07D2345E271D1FB560270B184ADA3395F8C4B53919`；server/durable/guidance code exact为
`runtime_event_stream_failed`。projector/store=`66 passed`，probe contract=`1 passed`，directly related
Runtime regression=`106 passed`，backend full=`2625 passed / 3 skipped / 1 warning`；compileall、docs governance
与 diff check通过。full runner最初因本机 Python 对含中文的 `PSModulePath` 环境值产生mojibake，导致既有
PowerShell fixtures无法auto-load `Get-FileHash`；未改产品脚本，改用Windows system module的ASCII路径后
8/8 targeted与full通过。

fresh embedded package=`dist/TraceUSB-runtime-projector-failure-coherence-v1`，Agent Runtime component=
`pass`、strict manifest=`5137/0/0/0`、portable smoke=`exit 0`，post-smoke Case/pycache/pyc/runtime settings/
auth-or-local-env/listener=`0/0/0/0/0/0/0`。第一次 packaged probe漏加`-B`，产生540个untracked bytecode并
被strict manifest准确拒绝；随后使用clean rebuild与`-B`重跑，最终source/package parity、smoke前后manifest
和hygiene均通过。

本切片未调用 MiniMax，没有新增 Runtime Tool、DB/schema、authority、retry/fallback，也没有修改
finalizer、prompt/provider protocol或UI。105 live root cause继续是
`undetermined_from_bounded_v1`；deterministic reproduction只能证明同型代码缺陷存在，不能retroactively
证明105就是该路径。Registry exact 42，生产 policy继续`REJECT`。
