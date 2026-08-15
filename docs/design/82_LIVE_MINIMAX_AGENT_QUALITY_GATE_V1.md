# Live MiniMax-M3 Findings-first Agent Quality Gate v1

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目的与结论边界

本 Gate 验证 MiniMax-M3 是否能在 TraceUSB 现有生产异步 Runtime 路径中，面对**不列出 Tool 顺序、参数或 Evidence ID 的自然语言目标**，完成一个可复核的 Findings-first 调查闭环：

```text
current-Case Evidence -> bounded analysis -> Claim/Finding -> Review -> brief Report/Dossier
```

Gate 只证明指定 synthetic fixture、当前源码/packaged Runtime 和本次模型调用的结果。`completed_quality_pass` 不代表真实客户环境、长期 pass-rate、Windows 10 外部主机、物理 SSD handoff、模型通用能力或最终事实已被人工批准。`completed_quality_fail` 也不等于代码故障；它表示模型在本次受控场景没有满足质量契约。

Transport conformance（请求成功、ToolCall 可执行）与 semantic quality（Finding/Claim/Review/Report/Dossier authority）必须分开记录。

## 2. 场景

### A — Independent Security Finding

Runner 将仓库 synthetic fixture 导入唯一新建 Case：

* `samples/scenarios/multi-hop-trace-001/07_windows_netstat.csv`
* `samples/scenarios/multi-hop-trace-001/08_windows_processes.csv`
* 目标 IOC：`203.0.113.23`

自然语言目标只描述调查目的，不描述调用顺序、参数或 Evidence ID。质量通过要求：

* Run 为 durable `completed`，调用 1–10 个 exact Registry Tool，全部 `completed`；
* 至少产生当前 Case Evidence、与目标相关的 bounded analysis 和 Evidence-backed Claim；
* 至少一个 `independent_security_finding / confirmed`；
* Finding Coverage 必须包含非空 `known_limitations`；Claim text 只能表达有界的
  当前 Evidence 结论，不能把恶意性、感染、主机安全、历史不存在或事件归因写成事实；
* 不产生 `incident_attribution / attributed`、恶意性结论、感染结论或 confirmed source-host 归因；
* Review、brief Report、Findings、Dossier 看到的 Claim、Evidence、source ToolCall、Audit identity 一致。

### B — Bounded Zero-Hit

Runner 将下列 fixture 导入唯一新建 Case，并要求检查 `203.0.113.77:443`：

* `samples/scenarios/human-ai-field-ir-001/04_short_window_observation.json`
* `samples/scenarios/human-ai-field-ir-001/10_short_window_netstat.csv`
* `samples/scenarios/human-ai-field-ir-001/11_short_window_processes.csv`

质量通过要求：

* 产生 bounded typed zero-hit analysis 和 `negative_observation / no_hit_observed`；
* Finding Coverage 同时包含完整 `time_range`、当前 Case Evidence IDs、目标、method、collection position、known limitations；
* Claim text 与 Coverage 不把 zero-hit 写成主机安全、历史不存在、没有感染或排除事件归因；
* Review/brief Report 将其放入 Negative Observations，而不是 Confirmed Incident Attribution。

## 3. Evaluator 契约

`backend/app/services/agent_quality_gate.py` 是纯只读 evaluator。它只接受 `runtime`、`case_id`、`run_id`、`scenario_id`，并从以下现有 authority 重新读取：

* `SQLiteRuntimeProjectionStore.get_run_read_only()` 的 Run/Step/ToolCall/ToolOutcome；
* `build_case_findings()` 的 verified Claim/Finding projection；
* `read_investigation_review_for_consumption()` 的 Review consumer projection；
* `list_final_report_delivery()` 的 Report integrity projection；
* `build_case_dossier_v2()` 的 Dossier/Delivery Readiness projection；
* `map_runtime_agent_chat_response(..., strict_read_only=True)` 的 terminal authority。

Evaluator 不写 Case DB、Audit、Graph、Task、Evidence、文件或任何新的 durable 状态，不调用 LLM，不执行命令，不把 assistant prose 当事实。异常被压缩为 bounded `error_code`，不得把绝对路径、原始 payload、stdout/stderr、API Key 或异常全文写入结果。

输出 schema：`traceusb.live_minimax_agent_quality.v1`，包含 `status`、`scenario_id`、`case_id`、`run_id`、`checks`、`tool_names`、`refs`、`elapsed_ms` 和 bounded `failure_codes`。每个 Check 只有 `id`、`required`、`passed`、可选 `observed`；`observed` 仅允许计数、枚举和 opaque IDs。

Critical checks：

1. Case/Run identity current-only，Run status `completed`，terminal artifact 可验证；
2. ToolCall 数量 1–10、exact 42 Registry、每个 ToolCall/Outcome durable `completed`；
3. 无 `outcome_unknown`、cross-Case、tampered authority、secret/path/raw 泄漏；
4. Scenario-specific Claim/Finding 通过现有 Claim/Evidence Gate；
5. Confirmed Claim text 与 Coverage limitation 通过 deterministic semantic boundary，
   不升级为恶意性、感染、安全、历史不存在或事件归因；实现采用 protected-target
   default-deny，仅 target-bound closed before/after bounded pattern 可放行，`but/但`
   只作为转折 clause boundary，不作为 target-list separator；
6. Review consumer、Report delivery、Dossier 的 authority 与 confirmed Claim summary parity 通过；
7. 所有 read projection 的 side effects 均为 false。

## 4. 状态、退出码与时间

* `completed_quality_pass` → exit `0`
* `completed_quality_fail` → exit `1`
* `not_run` → exit `2`
* `provider_unavailable` → exit `3`
* `transport_failed` → exit `4`

Runner 必须显式 `--live --traceusb-home --output`。每场景 soft ceiling 360 秒、hard ceiling 480 秒，最多 10 个 Tool request + terminal response；不自动 retry。`TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT` 存在时 live preflight 直接拒绝。Test-provider 只用于 runner contract tests，不是 live 证据。Registry 校验同时固定数量、唯一性和当前有序 namespace fingerprint；替换一个同名数量仍为 42 的 Tool 也必须 fail closed。

## 5. 证据保留与禁止声明

Runner 只保存脱敏 JSON：scenario、Case/Run/Tool/Audit/Claim/Evidence opaque refs、check 结果、elapsed、分类错误码和模型名。不得保存完整 MiniMax stream、原始异常、输入文件内容或凭据。Synthetic Case 默认保留供复核；不得删除用户已有 Case，也不得切换 Active Case。

结果报告必须分别列出：

* transport 是否通过；
* semantic quality 是否通过；
* 本次未覆盖的真实环境与长期稳定性风险。

不得因一次成功声明 MiniMax 已具备通用自主调查能力，不得因一次失败自动修改 Prompt、Gateway、Runtime 或增加 retry。若出现副作用后 `outcome_unknown`、需要 Tool 43/新 authority/新 schema，停止本切片并保留失败 evidence。

## 6. 验证范围

本切片默认运行 evaluator focused tests、test-provider runner contract、`compileall`、docs governance 和 `git diff --check`，随后由操作者显式发起一次 live 两场景 Gate。无需把 Gate 纳入默认 pytest、GitHub CI、portable smoke 或 release checkpoint。真实客户 Evidence、真实危险命令、Windows 10 外部主机、SSD/physical cross-host、商业 5A、签名和 public binary 均不属于本 Gate。

## 7. 2026-08-08 首次真实 Gate 结果

两场景均使用仓库 synthetic fixture 和 packaged Runtime，MiniMax-M3 成功启动 Runtime，
并完成首个 `case_status_read`；随后 Run 以 `interrupted` / `runtime_error` 结束，没有产生
`outcome_unknown`，也没有形成 Finding、Claim、Review、Report 或 Dossier 闭环。

初始 runner 曾把这类结果误记为 `completed_quality_fail`。复核 packaged Runtime 日志并用同一
42-tool namespace 做独立 synthetic provider 诊断后确认：M3 在请求
`parallel_tool_calls=false` 时返回了同一响应中的两个 `tool_use` block；现有 Gateway 按既定
fail-closed 协议拒绝第二个 ToolCall，向 Runtime 暴露 `invalid_provider_stream`，Runtime 最终
持久化为 `runtime_error`。这属于 Runtime/provider 协议失败，不是 Findings-first 质量判分，
也不是 TraceUSB 工程失败。

Runner 已修正分类：只有 durable Run `completed`、`max_steps_reached` 或 `planning_failed`
才进入 evaluator；`runtime_error` 等中断归类为 `transport_failed`；仅当
`provider_timeout` / `provider_transport_error` 且尚无 ToolCall 时才归类为
`provider_unavailable`。不自动 retry、不修改 Gateway、不增加第 43 个 Tool。

结果证据：

* `build/live-validation/20260808-quality-gate/live-quality-package-v2.json`：两场景
  `transport_failed`，`runtime_status=interrupted`，`failure_codes=["runtime_error"]`；
* `build/live-validation/20260808-quality-gate/live-quality-diagnosis.json`：脱敏的协议诊断；
* focused runner/evaluator tests：`13 passed`。

本结果只说明当前一次 M3 调用无法完成该 Gate；不代表 MiniMax 通用能力、长期 pass-rate、真实
客户调查或最终产品质量。后续若要改变 Gateway 的单 ToolCall 契约，必须另开有明确设计、
并发/单写者/回放验证的 reliability slice，不在本 Gate 内偷偷修复。
