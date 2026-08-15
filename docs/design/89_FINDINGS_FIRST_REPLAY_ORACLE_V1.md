# 89_FINDINGS_FIRST_REPLAY_ORACLE_V1：Findings-first 规划契约与确定性回放 Oracle

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目标与边界

本切片把自然语言调查入口需要满足的最短 Evidence-first 路径写成通用 Runtime
契约，并用确定性 synthetic Oracle 验证现有 Case、Store、Projector、MCP、Claim、Review
与 Report authority 能否组成完整闭环。它不替代 MiniMax，也不把 deterministic provider
当作生产 fallback 或 live 质量通过替身。

生产默认仍为 `REJECT`，Runtime Registry 仍 exact 42；不新增 Tool、DB schema、authority、
retry/fallback、ToolCall 拆分或丢弃，也不改变 Initial Full-Access Prototype。

## 2. 通用规划契约

在一个 provider response 中最多产生一个 domain ToolCall；每个 Tool outcome 完成后再选择
下一步。需要证据支撑的调查优先采用：

```text
case_status_read → deterministic analyzer → claim_propose →
investigation_review_generate → final_report_draft_generate
```

后续参数只能使用已完成 Tool outcome 返回的 Case/Evidence/ToolCall refs；禁止凭空生成 ID、
路径、参数或结果。分析器已经提供所需 bounded coverage 时，不插入无关的
`notebook_summary`、`timeline_read` 等读取；调查或报告请求不能以 prose-only 结束。

## 3. 确定性 Oracle 覆盖

`scripts/probe_findings_first_replay_oracle.py` 仅使用 `samples/scenarios` synthetic fixture，
覆盖：

* 五步 Findings-first 闭环、exact Tool 顺序、全部 ToolCall completed、terminal Run/Artifact/Audit
  与既有 quality evaluator pass；
* completed replay exactly-once：重复同一 call ID 返回相同 durable 结果且 handler 只执行一次；
* Claim 与 Review 两个 completion persistence cut：进入 `outcome_unknown`，Run interrupted、
  session revoke、无 terminal Artifact，后续 Report fail-closed，不重试或伪造成功。

Oracle 不调用 provider、只写临时 synthetic Case，结果必须标记
`synthetic_input_only=true`、`provider_called=false`、`production_policy=REJECT`，并拒绝保存
provider 原文、路径或 secret。

## 4. 验证结果（2026-08-09）

* Source Oracle：`build/live-validation/20260809-findings-first-replay-oracle-source-v2/oracle.json`，
  `status=pass`，SHA256=`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`。
* Focused tests：Gateway、Runtime composition、turn contract、live quality probe 与 Oracle
  共 `75 passed`；compileall、docs governance、`git diff --check` 通过。
* 一次新的 MiniMax-M3 synthetic positive candidate 运行结果为
  `build/live-validation/20260809-findings-first-planning-contract-live-positive-v2/quality.json`，
  SHA256=`082639FF604AA5C98DA59F63F358F3FC82B959814C3F57499CD0F072841B6173`，
  `status=completed_quality_fail`、`runtime_status=planning_failed`、
  `planning_diagnostic.code=runtime_composition_failed`、durable ToolCall=`0`、cleanup=`true`。
  该运行在进入 Findings/Claim/Review/Report evaluator 前停止，不能写成 semantic pass；同周期不
  重试或继续调整 prompt。
* Fresh package：`dist/TraceUSB-findings-first-replay-v1` 的 Agent Runtime component verifier=`pass`、
  embedded portable smoke=`exit 0`、最终 strict manifest=`5096/0/0/0`；packaged Oracle=`pass`，
  SHA256=`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`。Oracle 额外验证
  `claim_propose` 与 `investigation_review_generate` 的 replay 后 Claim/Audit/file parity。
  证据目录：`build/release-hardening/findings-first-replay-v1/`。

## 5. Runtime composition/start bounded diagnosis（2026-08-09）

针对 live candidate 只持久化 `runtime_composition_failed`、无法区分启动阶段的问题，
Runtime Host 现在把以下 server-owned phase/code 映射为固定诊断：
`component_resolve`、`gateway_listener_start`、`mcp_listener_start`、
`config_materialization`、`process_initialize`。原始异常、路径、stderr 和 provider 内容
仍不进入 Run error detail。Quality probe 只展示 allowlisted `code`、`phase` 和 durable ToolCall
计数；缺少 packaged sidecar 的 live preflight 会在创建 synthetic Case 前 fail closed。

确定性 Oracle：`scripts/probe_runtime_composition_diagnostics.py`，证据为
`build/live-validation/20260809-runtime-composition-diagnostics-v1/composition.json`，
`status=pass`，SHA256=`FE881594B9C92D157B47E272A6A543E788707159FE05A99142C481F7A5EE9285`。
六个 synthetic 场景覆盖五类启动故障与成功进入 host running；每个失败场景均验证 durable
`planning_failed`、固定错误码、owner/admission release、无 raw exception，成功场景验证
`host_running` 后正常 close。Oracle 不调用 MiniMax、无 provider 原文，生产 policy 仍为
`REJECT`。

该诊断结果不能 retroactively 把上一轮 live candidate 归因到某一阶段；旧 artifact 没有保存
阶段信息。当前只说明下一次 Gate 能安全区分 component/listener/config/process 启动缺口。

## 6. 下一恢复点

当前 Findings-first live candidate 仍 blocked，正式 Runtime/Gateway/serial-read policy 继续
`REJECT`。下一周期若重开，先独立诊断 Runtime composition/launch failure，再重新满足 transport
与 semantic Gate；不得以一次 deterministic Oracle、transport canary 或 packaged synthetic
结果替代 live MiniMax 语义质量证据。

## 7. Fresh packaged semantic candidate（2026-08-10，transport_failed）

使用 pinned sidecar 构建的 `dist/TraceUSB-live-preflight-20260810` 完成了 source/clean-package/running-package
前置 Gate：component verifier=`pass`、strict manifest=`5926/0/0/0`、portable smoke=`exit 0`（venv runtime，
不是 embedded cross-host）、packaged Oracle=`pass`，并在 live 前后 health/Case/process/listener cleanup 均为
`switch_safe=true`/`0`。packaged Oracle 的 artifact 是
`build/live-validation/20260810-findings-first-fresh-preflight-v1/packaged-oracle.json`，SHA256=
`612124F631380A02896BB776ECC6E32D1A2E43FEB9C7D3F9D3BC49920D08DB2B`。

唯一一次 synthetic-only MiniMax-M3 `independent_security_finding` candidate 的 artifact 为
`build/live-validation/20260810-findings-first-live-candidate-v1/quality.json`，SHA256=
`0EBA3BD9526D1E2768BA5D4F99ADD2D7668CE03D68B506FE14DCB5528649A389`，结果为
`status=transport_failed`、`runtime_status=interrupted`、`failure_codes=[runtime_status_interrupted]`、
`case_cleanup=true`、`raw_provider_content_persisted=false`、`secret_scan_passed=true`。该 Run 没有进入
Findings/Claim/Review/Report evaluator，不能支持 semantic pass；旧 `runtime_composition_failed` 也仍不能
retroactively 归因。生产 Runtime/Gateway/serial-read policy 继续 `REJECT`，不重试、不 fallback、不拆分
ToolCall、不新增 Tool 43。下一阶段只允许离线定位 interrupted 的安全错误分类和 UI/diagnostic projection，再
决定是否启动另一个 live Gate；本次不能外推到真实客户、Windows 10、SSD/cross-host、签名或 public release。

## 8. Interruption diagnostics remediation closeout（2026-08-10）

针对上述 fresh packaged candidate 的 `runtime_status=interrupted`，后续离线 deterministic matrix 与
targeted remediation 已完成；没有重试 MiniMax，也没有把中断诊断写成 semantic quality 结论。quality
probe 对 `runtime_request_error` / `runtime_request_timeout` 现在给出
`runtime_request_failure_before_durable_tool`，phase 保持 `unknown`；Registry/policy posture 从
server-owned runtime 读取并在 drift 时 fail closed。Source 与 packaged matrix 均为 17/17 pass，artifact
分别为：

```text
build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/interruption.json
build/live-validation/20260810-runtime-interruption-diagnostics-v1-remediation/packaged-interruption.json
```

两者 SHA256 均为
`B5D73570A24D7C4DCCF72364C26798BCE1DC423CF354398B207C7EDBCC36BD48`。Fresh package
`dist/TraceUSB-runtime-interruption-diagnostics-v1-remediation` strict manifest=`462/0/0/0`，component
verifier=`pass`，sidecar binary SHA256=`a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2`。
生产 Runtime/Gateway/serial-read policy 继续 `REJECT`，不得把该 deterministic result 外推为 live
MiniMax semantic pass、provider 根因、真实客户或 public release。
