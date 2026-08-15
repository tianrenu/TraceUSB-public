# 106_FINDINGS_FIRST_DIAGNOSTICS_FAILURE_DISPOSITION_V1：Findings-first diagnostics failure 确定性处置

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目的

105 的唯一 live candidate 在 semantic evaluator 前以 `transport_failed` 结束；104 finalizer 因 durable
`outcome_unknown` 与 Runtime/scenario failure-code 不一致返回 `status=fail`。本切片新增 provider-free、
hash-pinned strict disposition，只消费 105 已保存的 bounded `live-quality.json` 与 failed
`evidence-index.json`，把证据分为：

1. bounded artifact 直接证明的事实；
2. 可以由 exact relationship 确定的 mismatch；
3. 当前 artifact 无法定位、不得猜测的未知项；
4. 下一次 provider 调用前必须完成的 deterministic fault matrix。

它不是新的 Runtime、Claim、Review、Report 或 finalizer authority，不读取已清理 Case，不调用
LLM/MiniMax，不修改 prompt、provider protocol、Runtime、Gateway、MCP、Store、UI 或 production policy。

## 2. 输入与 strict relationship

CLI 必须显式接收 live artifact、failed index、两个 expected SHA256 与 output path；任一 hash 不一致、
input/output alias、非 UTF-8 JSON、non-object root 或结构超限均在写输出前失败。

live artifact 必须 exact 验证：

- schema=`traceusb.live_minimax_agent_quality.v1`、candidate=`transport_failed`、scenario exact one、
  `semantic_evaluator_entered=false`、provider called、raw not persisted、secret scan pass、Registry=42；
- Gateway observer valid：四次 request 的 result exact 为 `completed,completed,completed,cancelled`，每次
  translated ToolCall count=1，closure complete；
- Runtime observer valid/closed：closure=`projector_error`、server code=`runtime_event_stream_failed`、terminal
  absent；第四个 `agent_message_completed` 已观察但 projector accepted count 只有 3，其余 event/count
  relationship exact；
- durable sequence exact 为 `case_status_read(completed) → triage_correlation_analyze(completed) →
  claim_propose(outcome_unknown)`，且 no replay；
- failure guidance 只接受 server-owned bounded schema，scenario/guidance code exact 为
  `unknown_runtime_failure`、phase=`unknown`、`automatic_retry=false`，durable count 与 sequence parity；
- Case cleanup、synthetic-only 与所有 negative markers 保持通过。

failed index 必须 hash-pinned、exact schema/key/type，且 `status=fail`、candidate/semantic/Runtime closure 与
live artifact 一致；item 集合必须 exact，唯一 `live-quality.json` item 的 bytes/SHA256 必须与实际 input
一致。index 的其他 item 只作为 bounded manifest metadata，不跟随路径读取。

任何 extra/missing/duplicate、unknown enum、bool-as-int、non-scalar status/code/count、Gateway/result drift、
durable outcome drift、closure/server/scenario code drift、raw/path/secret marker均 fail closed。

## 3. 确定性分类

### 3.1 已确认

- provider 调用发生在 source candidate；disposition 自身不调用 provider。
- Gateway 前三次 request completed，第四次 cancelled；这只描述 bounded observer 结果，不证明 cancel
  发起方或根因。
- Runtime event stream 已 closed，closure=`projector_error`，server failure code=
  `runtime_event_stream_failed`；四个 Agent message event 中只有三个被 projector 接受。
- durable authority 保存了三个 ToolCall：前两个 completed，`claim_propose=outcome_unknown`；该状态禁止
  自动重放，也不能写成 handler side effect 已完成或未完成。
- scenario/failure-guidance code=`unknown_runtime_failure` 与 Runtime server code 不一致；failed index 因而
  不能作为可靠 transport classification pass。
- semantic evaluator 未进入，所以没有 Claim/terminal semantic diagnostics authority。

### 3.2 不可知

当前 bounded v1 artifact 没有 projector exception class/message、checkpoint timestamp/content、handler
commit boundary、cancel source 或 failure-code mapping trace。因此不得把根因写成 checkpoint 同毫秒冲突、
provider、prompt、Claim service、Runtime projector 的某个具体分支或 Gateway protocol defect。

输出必须保持 `root_cause=undetermined_from_bounded_v1`，并把 projector exception、pending checkpoint
collision、Claim side-effect completion、cancel origin 与 failure-code mismatch cause列为 unknown。

## 4. 输出与下一 Gate

输出 schema=`traceusb.findings_first_diagnostics_failure_disposition.v1`，只包含固定 enum、布尔值、count、
两个 input SHA256 与静态 next-action code；不复制 Case/Run/ToolCall/Evidence/Claim/Audit ID、时间戳、
provider event正文、Tool argument/outcome、assistant message、path、raw、exception detail 或 secret。

`status=pass` 只表示 disposition contract 可靠，不表示 transport/semantic pass、root-cause proof 或
production enablement。next actions exact 为：

1. projector exception after durable ToolCall deterministic fault；
2. pending checkpoint same-millisecond collision deterministic fault；
3. outcome-unknown no-replay verification；
4. durable/server failure-code coherence verification。

prohibited actions exact 为 retry live candidate、prompt rerun、provider protocol change、relax finalizer、
production enablement。

## 5. 验证与停止条件

验证顺序：focused strict disposition/negative tests → directly related finalizer/runner/Runtime regression →
compileall/docs/diff → current artifact source disposition → fresh embedded package → source/package byte parity、
component、strict manifest、portable smoke 与 post-smoke hygiene。全程
`provider_called_by_disposition=false`。

若必须读取已清理 Case、raw provider/assistant content、exception正文或 API Key 值，或必须调用 MiniMax
才能继续，则停止并保留 unknown。Registry exact 42，生产 Runtime/Gateway/serial-read policy=`REJECT`；
真实客户、外部 Windows、SSD/physical cross-host、code signing、public binary 与 GitHub visibility 不在本 Gate。

## 6. 实现与验证结果（2026-08-15）

已新增 `scripts/disposition_findings_first_diagnostics_failure.py` 与 30 个 focused tests。CLI 对 live/index
双输入分别要求 expected SHA256，拒绝 input/output alias、duplicate JSON key、extra/missing/unknown、
non-scalar、bool-as-int、Gateway/result、durable sequence/outcome、Runtime closure/server code、scenario/
guidance code、index link/bytes/hash 与 raw/path/secret drift；输出未复制 Case/Run ID、时间戳或 raw detail。

current bounded artifact 的 source/package disposition 均为 `pass` 且 byte-identical：live SHA256=
`9a65e8a912649362f6cebad608cc1c035e24f3d49a9ebcf713657d1dc2cc7808`，failed index SHA256=
`02d41bd61db078a7eee07b9637e79bfb5edea8a8080e312b6411290d759e0917`，disposition SHA256=
`71140f0d736a7ab788b35d67450f310ea1703951b1c079caed024a75609d79f4`，script SHA256=
`dc6fd5f2ed71ed808a5d215609200dea2a67bc77dc528ac6cce62763c6387083`。结果保持：

- `transport_classification_authority=not_reliably_finalized`；
- `claim_outcome=outcome_unknown_no_replay`；
- `failure_code_coherence=mismatch_observed`；
- `root_cause=undetermined_from_bounded_v1`；
- `provider_called_by_disposition=false`、`automatic_retry=false`、`production_enablement=false`。

focused + directly related finalizer/runner/Quality/Runtime regression=`190 passed`；compileall、docs governance、
`git diff --check` 通过。fresh embedded package=
`dist/TraceUSB-findings-first-diagnostics-failure-disposition-v1`，Agent Runtime component verifier=`pass`、
smoke 前后 strict manifest=`5135/0/0/0`、portable smoke=`exit 0`，post-smoke Case/pycache/pyc/runtime settings/
listener=`0/0/0/0/0`。

本切片没有调用 MiniMax，没有读取已清理 Case/raw exception，没有修改生产 authority/Runtime/Gateway/
Tool/DB/schema/UI/prompt/provider protocol/retry/fallback。下一恢复点是 provider-free deterministic Runtime
fault matrix：分别覆盖 projector exception after durable ToolCall、pending checkpoint same-millisecond
collision、outcome-unknown no-replay 与 durable/server failure-code coherence；在获得该证据前不修改
projector，也不 retry provider。Registry exact 42，production policy=`REJECT`。
