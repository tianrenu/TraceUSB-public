# 101_FINDINGS_FIRST_LIVE_EVENT_HANDOFF_REENTRY_V1：Findings-first live event handoff 语义重入

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目的

本切片把 `100_RUNTIME_EVENT_STREAM_HANDOFF_RELIABILITY_V1.md` 已验证的 probe-only
`RuntimeEventStreamDiagnostics` 接入下一次 Findings-first 单候选质量 Gate，使同一份脱敏证据能同时回答：

1. provider request / Gateway translation 是否闭合；
2. Runtime event stream 是否开始、如何闭合、是否到达 durable projector / MCP；
3. durable ToolCall 序列是否与语义 evaluator 的结论一致。

它只扩展 synthetic/live quality probe 和新版本 evidence finalizer，不修改生产 Runtime、Gateway、
MCP、Store、UI 或 authority。生产 Runtime/Gateway/serial-read policy 继续 `REJECT`，Registry exact
42；不新增 Tool 43、DB/schema、retry/fallback、第二 authority 或审批 Gate。

## 2. 单候选与执行边界

* 只允许显式 `independent_security_finding` + `--single-tool-turn-candidate`。
* fresh source/package deterministic Gate 全部通过后，最多执行一次新的 MiniMax-M3 synthetic
  candidate；不得 retry、第二场景、prompt rerun、serial-read candidate 或 direct Gateway canary。
* execution factory 同时注入一个 `MiniMaxGatewayDiagnostics` 和一个
  `RuntimeEventStreamDiagnostics`；两者都默认不进入生产 composition，observer 异常不得改变 durable
  outcome。
* deterministic Oracle、provider diagnostics、Runtime diagnostics 与 durable sequence 互相校验，但
  都不能替代 Evidence/Claim/Review/Report/Dossier evaluator。

## 3. Runtime observation state

live scenario 新增外层 `runtime_event_observation_state`：

| 状态 | 含义 |
| --- | --- |
| `not_started` | Run acceptance 尚未成立，collector 保持 pristine：零 event/MCP count、无 closure、无 terminal；不得伪造成 `stream_eof` |
| `closed` | Run 已接受，collector exact schema、bounded counts、event ordinal、closure/terminal/failure-code 组合全部有效 |
| `invalid` | observer failed/overflow/unknown/duplicate/unclosed、accepted Run 仍为 pristine，或 schema/count/closure 任何一项不一致 |

`runtime_event_diagnostics` 保存 collector 的 bounded primitive snapshot。Run 已接受后只允许
`closed`；`invalid` 必须把 scenario 收束为 `transport_failed`、
`failure_codes=[runtime_event_diagnostics_invalid]`、`semantic_evaluator_entered=false`。Runner 不得通过
主动调用 `close()` 为 Runtime 补写 closure。

closure 继续只允许 `turn_terminal`、`protocol_error`、`process_exit`、`stream_eof`、
`projector_error`。组合必须 exact：

* `turn_terminal`：terminal=true；completed/max-steps 使用 `server_failure_code=null`，interrupted 使用
  `runtime_turn_interrupted`；
* `protocol_error`：terminal=true，code=`runtime_protocol_failure`；
* `process_exit`：terminal=true，code=`runtime_process_exited`；
* `stream_eof` / `projector_error`：terminal=false，code=`runtime_event_stream_failed`。

event list 的 ordinal 必须从 1 连续增长，kind multiset 必须与 `event_counts` exact；projector counts
不得超过 seen counts；MCP stage 总数不得超过 collector 上限。

## 4. Scenario artifact 合约

每个已进入 `_run_scenario()` 的结果都必须显式包含：

```text
provider_called
provider_diagnostics / provider_diagnostics_valid
runtime_event_observation_state
runtime_event_diagnostics / runtime_event_diagnostics_valid
durable_tool_sequence / durable_tool_sequence_authority / durable_tool_sequence_valid
durable_outcome_unknown
automatic_retry = false
semantic_evaluator_entered
raw_provider_content_persisted = false
secret_scan_passed = true
case_cleanup
```

外层 payload 的 `provider_called` 必须由 non-empty、valid Gateway request observations 推导，不接受
调用方布尔声明。preflight / selection failure 使用 `not_started` canonical empty Runtime snapshot，
不得生成伪 closure。

## 5. 新 finalizer 与结果矩阵

历史 `finalize_live_provider_quality_evidence.py` 保持不变；本切片新增
`finalize_live_event_handoff_reentry_evidence.py` 与 versioned index，避免旧 evidence contract 被
retroactively 改写。新 finalizer 对 live artifact、post-live health/manifest/component/hygiene、exit
code 做 exact/bounded 验证，并支持：

| candidate status | exit | semantic evaluator | Runtime status / closure |
| --- | ---: | --- | --- |
| `completed_quality_pass` | 0 | entered | `completed` + `turn_terminal/null` |
| `completed_quality_fail` | 1 | entered | bounded quality terminal + valid closed diagnostics |
| `provider_unavailable` | 3 | not entered | provider timeout/transport observation；valid closed diagnostics |
| `transport_failed` | 4 | not entered | bounded Runtime failure；closure code 与 durable failure 不冲突 |

所有结果都要求恰好一个 scenario、provider 实际已调用、Runtime observation=`closed`、Case cleanup、
health、manifest、component、hygiene、secret/path/raw scan 通过，且 `durable_outcome_unknown=false`。
候选本身可以是 quality fail/provider unavailable/transport failed；index 的 `status=pass` 只表示该次
候选被可靠、完整、脱敏地分类，不表示 semantic pass 或 production enablement。

## 6. 负向验证

至少覆盖：

* not-started 不伪造 EOF；accepted-but-unclosed、observer exception、overflow、unknown kind、duplicate
  closure 全部 fail closed；
* event ordinal/multiset/count/projector count/MCP count、closure/terminal/failure-code mismatch；
* candidate status、scenario status、Runtime status、semantic marker 与 exit code mismatch；
* provider observation 缺失、durable sequence ordinal/name/status/overflow、`outcome_unknown`；
* extra/missing key、artifact tamper、actual configured secret、raw marker、Windows/UNC/extended/root path；
* post-live Case/listener/pycache/runtime settings、health、manifest 或 component 任一不干净。

## 7. Gate 顺序与停止条件

1. focused runner/runtime diagnostics/new finalizer tests；
2. directly related Runtime/Gateway/Quality/Store regression、compileall、docs governance、diff check；
3. fresh package component、strict manifest、portable smoke、source/package deterministic probes 与
   health/hygiene；
4. 仅当前置全部通过且 `MiniMax_API_KEY` 只检查为存在时，执行唯一 live candidate；
5. 无论结果如何执行 post-live finalizer、scan、health/hygiene，随后文档 closeout 和本地 commit；不 push。

若需要修改 provider protocol、升级 pinned Runtime、放宽 production `REJECT`、增加 retry/fallback，或
observer 改变 durable outcome，则停止本切片，不调用 provider。真实客户、外部 Windows 10、真实
SSD/physical cross-host、OS process-kill、code signing、public binary 与 GitHub visibility 仍为独立
外部 Gate。

## 8. 实现与唯一 live candidate 结果（2026-08-14）

已实现 runner 双 observer 注入、`not_started|closed|invalid` Runtime observation projection、accepted-
but-unclosed fail-closed、completed quality 路径完整 bounded 字段，以及 versioned
`finalize_live_event_handoff_reentry_evidence.py`。历史 provider-only finalizer 未修改。negative tests
覆盖 observer invalid/unclosed/overflow、event/count/projector/closure mismatch、status/semantic/exit、
durable sequence、extra key、actual configured secret、Windows/UNC/extended/root path 与 raw marker。

验证：runner/new finalizer focused=`89 passed`；directly related Runtime/Gateway/Quality/Store=
`410 passed / 1 warning`；完整 backend=`2541 passed / 3 skipped / 1 warning`；compileall、docs
governance、`git diff --check` 通过。fresh embedded package=
`dist/TraceUSB-findings-first-live-event-handoff-reentry-v1`，component=`pass`、strict manifest=
`5125/0/0/0`、portable smoke=`exit 0`、post-smoke health/hygiene=`pass`。source/package diagnostics 与
Oracle exact parity；provider-free index=
`build/live-validation/20260814-findings-first-live-event-handoff-reentry-v1/evidence-index.json`，SHA256=
`8114c6d51c869dea10a7441331d82450e16051c6703e7ea093aa16133f4bf596`。

全部前置通过且只确认 Key 存在后，执行了唯一一次 `independent_security_finding` + single-tool-turn
candidate；没有 retry、第二场景、prompt rerun、serial-read candidate 或 direct Gateway canary。结果为
`completed_quality_fail` / exit `1`，但 transport 与 handoff 已可靠闭合：Gateway 6 个 request 均
`completed`，Runtime observation=`closed`、closure=`turn_terminal`、server failure code=`null`，Run=
`completed`；5 个 durable ToolCall 按
`case_status_read → triage_correlation_analyze → claim_propose → investigation_review_generate →
final_report_draft_generate` 全部 completed，`outcome_unknown=0`，Case cleanup=true。

semantic evaluator 的 bounded failure codes 为 `terminal_response_no_forbidden_content`、
`scenario_finding_confirmed`、`review_contains_scenario_finding`。因此本次不是 transport failure，也不构成
Findings-first semantic pass；不能启用生产策略。live artifact=
`build/live-validation/20260814-findings-first-live-event-handoff-reentry-live-v1/live-quality.json`，SHA256=
`97306d82f782d4f18fc90cbc982c10a7efafbc79720c244de4b55eb204ed166c`；versioned finalizer index=
同目录 `evidence-index.json`，status=`pass`、SHA256=
`68cad0e3014c4a82e0f059738534a8416f0364f4b055f7c53e3f1e19b65cf583`。这里的 index pass 只表示
候选被完整、脱敏、可审计地分类；post-live manifest/component/health/hygiene/artifact scan 均通过。

下一恢复点是一个 provider-free 的 semantic failure disposition 切片：只消费上述 bounded check/
durable authority，定位 Claim/Review 与 terminal forbidden-content contract 的确定性缺口；不得立即重试
MiniMax。生产 Runtime/Gateway/serial-read policy 继续 `REJECT`，Registry exact 42。
