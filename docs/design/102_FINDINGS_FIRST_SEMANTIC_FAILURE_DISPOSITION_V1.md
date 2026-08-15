# 102_FINDINGS_FIRST_SEMANTIC_FAILURE_DISPOSITION_V1：Findings-first semantic failure 确定性处置

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目的

本切片只消费 `101_FINDINGS_FIRST_LIVE_EVENT_HANDOFF_REENTRY_V1.md` 已生成并经 versioned
finalizer 验证的 bounded `live-quality.json`，把一次 `completed_quality_fail` 分解为：

1. 已由 durable authority 直接证明的事实；
2. 可以由 check dependency 确定的下游结果；
3. 当前 artifact 无法定位、不得猜测的未知项；
4. 在任何下一次 provider 调用前必须先完成的 provider-free diagnostic Gate。

它不是第二个 Claim/Review/Report authority，不读取已清理 Case，不调用 LLM/MiniMax，不修改
prompt、provider protocol、Runtime、Gateway、MCP、Store、UI 或 production policy。Registry 保持
exact 42，Runtime/Gateway/serial-read policy 继续 `REJECT`。

## 2. 输入边界

CLI 必须显式接收 input path、output path 与 expected SHA256；hash 不一致立即失败。输入只允许：

* schema=`traceusb.live_minimax_agent_quality.v1`；
* 顶层和唯一 scenario 均为 `completed_quality_fail`；
* `independent_security_finding`、`semantic_evaluator_entered=true`；
* provider 已调用且 Gateway diagnostics valid；
* Runtime=`completed`、observation=`closed`、closure=`turn_terminal/null`；
* Case cleanup、secret scan、raw-provider negative marker、durable sequence 与 no-outcome-unknown 全部通过；
* durable sequence exact 为
  `case_status_read → triage_correlation_analyze → claim_propose → investigation_review_generate →
  final_report_draft_generate`，且全部 `completed`；
* required check ID 集合 exact、无 duplicate/extra/missing，failed required checks exact 为
  `terminal_response_no_forbidden_content`、`scenario_finding_confirmed`、
  `review_contains_scenario_finding`。

任何 extra key、unknown check、status/sequence/count/parity drift、absolute path 或 secret/raw marker
都 fail closed。输出不复制 Case/Run/Evidence/Claim/Review/Report ID，不复制
Tool arguments/outcome detail、assistant message、Runtime context 或 provider content。

## 3. 确定性因果分类

### 3.1 已确认

* transport/handoff 已闭合；此次不是 transport failure。
* `claim_propose` durable ToolCall completed 只证明 handler outcome 已持久化；它不等价于 Claim
  `accepted + confirmed`。
* evaluator 观察到 verified confirmed Claim count=0，Claim refs/source refs/audit refs 均为空；
  `findings_claim_authority_valid=true` 表示没有把 corrupt/invalid Claim 当成 authority。
* Investigation Review consumer authority valid，且 verified Claim parity 为 0=0；Review finding count=0
  因而是空 confirmed Claim authority 的一致下游投影，不应先归因为独立 Review consumer defect。
* terminal response 已重新验证为 completed，但 forbidden-content boundary 失败。

### 3.2 不可知

当前 v1 bounded artifact 没有保存以下信息，因此不得反推：

* Claim decision 是 rejected、downgraded，还是 accepted 但未形成当前 verified wrapper；
* Claim Gate warning/code、proposal 的 classification/finding shape、Evidence/source-call mismatch 细节；
* forbidden marker 位于 assistant message 还是 runtime context；
* forbidden 类型是 key、marker、absolute path，还是 scanner read failure。

处置结果必须写为 `root_cause=undetermined_from_bounded_v1`，不能写成 MiniMax、prompt、Claim
service、Review service 或 provider protocol 的已确认缺陷。

## 4. 输出契约

`traceusb.findings_first_semantic_failure_disposition.v1` 只包含固定 enum、布尔值、count、input SHA256
与静态 next-action code：

* `status=pass|fail` 只表示 disposition 是否可靠完成，不表示 semantic pass；
* `provider_called_in_source_candidate=true`；
* `provider_called_by_disposition=false`、`automatic_retry=false`；
* `production_enablement=false`；
* `confirmed_claim_authority=absent`；
* `review_finding_state=downstream_absent_consistent`；
* `terminal_contract=violated_unlocalized`；
* `root_cause=undetermined_from_bounded_v1`；
* `next_actions` exact 为 bounded Claim decision/warning diagnostic、bounded terminal forbidden-category
  diagnostic、provider-free deterministic reproduction；
* `prohibited_actions` exact 为 retry live candidate、prompt rerun、provider protocol change、production
  enablement。

## 5. 验证与停止条件

先运行 parser/classifier focused tests，再运行 Agent quality/Claim/Review 直接相关回归、compileall、docs
governance 和 `git diff --check`。然后对当前 live artifact 生成 ignored disposition evidence，并在 fresh
package 中复现 byte-identical payload；整个切片 `provider_called_by_disposition=false`。

若必须读取已清理 Case、provider raw、assistant raw、API Key 值，或必须调用 MiniMax 才能继续，则停止；
不得用缺失信息填充根因。真实客户、外部 Windows、SSD/physical cross-host、code signing、public
binary 与 GitHub visibility 仍不在本 Gate。

## 6. 实现与验证结果（2026-08-14）

已新增 `scripts/disposition_findings_first_semantic_failure.py` 与 19 个 focused tests。CLI 要求
expected SHA256，验证 exact top/scenario/check/ref/Gateway/Runtime/durable sequence contract，拒绝
input/output alias、extra/missing/duplicate、count/parity/status drift 与 secret/raw/path marker；输出只保留
固定 enum/count/hash，不复制任何 Case/Run/Evidence/Review/Report ID。

当前 live artifact 的 source/package disposition 均为 `pass` 且 byte-identical：input SHA256=
`97306d82f782d4f18fc90cbc982c10a7efafbc79720c244de4b55eb204ed166c`，disposition SHA256=
`e5409bfe64540b2a6de7b0f0295e1adf7560b43286801d7a5db1e223c1a0c1db`，script SHA256=
`fb95ede6437fe52f684eaad6084713ef43627bf22fb4661c9f941db48d29e996`。结果为：

* `confirmed_claim_authority=absent`；
* `review_finding_state=downstream_absent_consistent`；
* `terminal_contract=violated_unlocalized`；
* `root_cause=undetermined_from_bounded_v1`；
* `automatic_retry=false`、`provider_called_by_disposition=false`、`production_enablement=false`。

focused=`19 passed`；直接相关 Quality/Claim/Findings/Review regression=`124 passed / 1 warning`，唯一
warning 为既有 FastAPI/Starlette `httpx` deprecation。fresh embedded package=
`dist/TraceUSB-findings-first-semantic-failure-disposition-v1`，component verifier=`pass`、smoke 前后
strict manifest=`5127/0/0/0`、portable smoke=`exit 0`，smoke 后 Case/pycache/runtime settings/listener=
`0/0/0/0`。第一次 smoke 外层 PowerShell `ErrorActionPreference=Stop` 将 Uvicorn 正常 stderr 包装为
`NativeCommandError` 并提前停止 harness；检查无残留后按项目 native-stderr 容错方式重跑通过，该次
harness 误报不作为产品失败。

本切片没有修改生产 authority/app/schema/Tool/Runtime/provider protocol，没有调用 MiniMax，也没有
把 unknown root cause 猜成 prompt/provider/Claim/Review defect。下一切片应先实现 bounded Claim
outcome 与 terminal forbidden-category diagnostics，并用 provider-free deterministic fixture 复现；在此
之前禁止 retry 或 production enablement。
