# Live MiniMax-M3 Findings-first Agent Quality Gate 操作说明

本文档说明如何在**授权的 synthetic lab** 中手工运行 TraceUSB 的
MiniMax-M3 Findings-first Agent Quality Gate。当前只允许一次、单场景 candidate；
它是操作员 runbook，不是
产品质量或模型通用能力的保证；最终能力和证据仍以
`docs/design/22_P0_STATUS_MATRIX.md`、`docs/dev/CURRENT_STATE.md` 与 Gate
输出 JSON 为准。

## 1. 这个 Gate 验证什么

Gate 使用当前生产异步 Runtime 和仓库内置 fixture；当前 semantic re-entry 只验证：

1. `independent_security_finding`：从 Windows netstat/process Evidence 中生成
   有 Evidence 支持的独立安全发现，但不能升级为恶意性、感染或事件归因；
`bounded_zero_hit` 保留为后续独立 Gate，不得与本次 candidate 串行运行。

目标只用自然语言描述，不枚举 Tool 顺序、参数或 Evidence ID。评估器只读取
现有 Run、ToolOutcome、Finding、Claim、Review、Report、Dossier 和 terminal
artifact authority；不调用第二个 LLM，不把 assistant prose 当成事实，不写入
新的 DB、Audit、Graph、Task 或文件状态。

Confirmed Claim text 与 Coverage `known_limitations` 采用 protected-target
default-deny 边界：只有明确绑定当前 target 的 bounded limitation 可以通过；转折词
`but/但` 不会把前半句的否定传播到后半句。

## 2. 运行前检查

仅在 TraceUSB synthetic lab 中运行。确认：

* 当前 checkout 是 `D:\Projects\TraceUSB`，且没有把客户 Case 作为 fixture；
* `--traceusb-home` 必须指向 fresh packaged `TRACEUSB_HOME`（包含并通过 strict
  Agent Runtime component verifier 的 `runtime/agent` sidecar），不能直接指向不含
  pinned Runtime binary 的 source checkout；
* `MiniMax_API_KEY` 已通过系统环境或便携 `config/local.env` 配置；不要在
  命令行、截图、日志或报告中显示 Key；
* 模型为 `MiniMax-M3`；Runtime Registry 仍为 exact `42`；
* 环境变量 `TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT` 未设置；该变量只供
  deterministic contract tests，live Gate 会 fail closed；
* 输出目录位于 `build/live-validation/` 或其他不会进入发布包的本地目录；本次必须使用新的输出文件。

在任何 live candidate 前，必须先运行 provider-free diagnostics Oracle：

```powershell
python scripts/probe_minimax_gateway_diagnostics.py `
  --output D:\Projects\TraceUSB\build\live-validation\<cycle>\diagnostics.json
```

该 Oracle 只使用 synthetic provider frame，必须输出 `status=pass`、
`external_provider_called=false`、observer parity/primitive boundary、closure/overflow、
Registry exact `42`、production policy `REJECT` 和 secret/path/raw scan 通过。失败时不得
运行下面的 MiniMax candidate。

Gate 会自动为选定场景创建唯一的 `CASE-*-LIVE-QUALITY-*` synthetic Case，
不会切换 Active Case，也不会删除既有 Case；所有 probe-owned Case 都必须在
post-live cleanup 中删除。原始 fixture 仅从仓库读取；不要
替换为客户日志、磁盘镜像、凭据或真实网络标识。

## 3. 命令

从仓库根目录执行（PowerShell）：

```powershell
python scripts/probe_live_minimax_agent_quality.py `
  --live `
  --scenario independent_security_finding `
  --single-tool-turn-candidate `
  --traceusb-home D:\Projects\TraceUSB\dist\<fresh-packaged-TraceUSB> `
  --output D:\Projects\TraceUSB\build\live-validation\20260814-findings-first-provider-diagnostics-live-v1\live-quality.json
```

本周期必须使用全新的输出文件；执行前确认该路径不存在。不要复用或覆盖历史
`20260810-findings-first-semantic-reentry-v1` evidence。

`--live` 必须配合恰好一个显式 `--scenario`。缺失或重复选择会在 preflight、Case
创建和 provider 请求前返回 `not_run` / exit `2`；不会自动运行第二场景。
`--single-tool-turn-candidate` 只在本次 probe 显式启用，生产默认仍为 `REJECT`。
`python scripts/probe_live_minimax_agent_quality.py --help` 中也明确提示只能指定一次；不要
重复 `--scenario`。

如果 packaged sidecar 缺失或完整性校验失败，Gate 会在创建 synthetic Case 前返回
`runtime_component_unavailable`；不要通过复制/替换 binary、重试 prompt 或切换到 source
checkout 绕过该检查。Runtime composition/start 分阶段诊断和 deterministic evidence 见
`docs/design/89_FINDINGS_FIRST_REPLAY_ORACLE_V1.md`。

`--live` 是强制开关；缺失它不会运行 Provider。单个 candidate 默认 soft ceiling
为 360 秒、hard ceiling 为 480 秒，最多 10 个 Tool request 加 terminal
response；不会自动 retry。candidate 开始后，无论成功、语义失败、transport
failure、timeout 或 cleanup failure，都不得在同一周期再调用 provider。若要重新
运行，应另开 Gate 周期，使用新的输出文件并保留旧结果。

## 4. 退出码和结果解释

| 退出码 | `status` | 含义 |
| ---: | --- | --- |
| 0 | `completed_quality_pass` | 当前单场景完成，且所有 required/critical authority checks 通过 |
| 1 | `completed_quality_fail` | Runtime 到达可评估终态，但 Findings-first authority checks 未全部通过 |
| 2 | `not_run` | 未提供 `--live` 或 Gate 未启动 |
| 3 | `provider_unavailable` | 没有 durable ToolCall 的明确 Provider timeout/transport unavailable，或缺少 Key |
| 4 | `transport_failed` | Runtime/provider 协议或中断失败；不能把它当成语义质量失败 |

`transport_and_quality_separated=true` 时，必须分别报告 transport 与 semantic
quality。一次 `completed_quality_pass` 只证明本次 synthetic fixture、当前源码/
packaged Runtime 和本次 M3 调用；不代表真实客户、Windows 10 外部主机、物理
SSD handoff、长期 pass-rate 或模型通用自主调查能力。一次 `transport_failed` 也
不等于 TraceUSB 工程失败。

## 4.1 本周期收口结果（2026-08-14）

本周期只执行了一次 `independent_security_finding` +
`--single-tool-turn-candidate`，结果为 `transport_failed`，Run=`interrupted`，
`failure_code=runtime_event_stream_failed`，`semantic_evaluator_entered=false`。
该结果表示语义质量未进入评估，不能解释为语义质量失败、MiniMax 根因或产品生产故障。

脱敏结果保存在：
`build/live-validation/20260814-findings-first-provider-diagnostics-live-v1/live-quality.json`。
其中 `provider_diagnostics_valid=true`、`closure_complete=true`、`overflow=false`、
`outcome_unknown=0`、`automatic_retry=false`、`case_cleanup=true`、
`raw_provider_content_persisted=false`、`secret_scan_passed=true`。post-live health、
manifest、component verifier 和 package hygiene 均通过。使用
`scripts/finalize_live_provider_quality_evidence.py` 生成同目录 `artifact-scan.json` 与
`evidence-index.json`，两者均为 `pass`；component 原始 verifier（含路径字段）不进入 bounded index。
禁止在本周期再次调用 Provider。

## 5. 历史 Gate 结果（不可替代当前单场景 Gate）

当前已保存的脱敏结果为：

* `build/live-validation/20260808-quality-gate/live-quality-package-v2.json`
* `build/live-validation/20260808-quality-gate/live-quality-diagnosis.json`

此前两个场景都成功启动 MiniMax-M3 并完成首个 `case_status_read`，随后以
`runtime_status=interrupted`、`failure_codes=["runtime_error"]` 结束；没有
`outcome_unknown`，也没有生成 Findings-first 闭环。独立诊断显示，Provider
在请求 `parallel_tool_calls=false` 时仍可能在一个响应返回多个 `tool_use`
block；当前 Gateway 按 fail-closed 单 ToolCall 契约拒绝第二个 ToolCall。

因此历史结果应记录为 `transport_failed`，而不是 `completed_quality_fail`，也
不能写成“MiniMax 质量通过”或“TraceUSB 产品失败”。本轮不修改 Gateway、不增加
Tool 43、不加自动 retry；若未来放宽多 ToolCall 契约，必须另开 reliability
slice，重新验证并发、single-writer、exactly-once、replay/recovery 和
`outcome_unknown` 语义。

## 6. 结果保留与清理

输出 JSON 只允许保存 schema version、场景、Case/Run/Tool/Claim/Evidence/Audit
opaque refs、bounded checks、耗时、模型名和错误分类；不保存 API Key、完整
Provider stream、原始异常、stdout/stderr、fixture 内容或绝对路径。
`raw_provider_content_persisted` 必须为 `false`，`secret_scan_passed` 必须为
`true`。provider diagnostics 只能包含 candidate/request ordinal、response_started、
bounded event/tool-call count、closed result code 和 `closure_complete`；observer
异常、overflow 或未闭合 request 会使 evidence 无效。

失败结果中的 `tool_call_counts_authority` 必须按以下方式解释：`pre_acceptance` 表示
acceptance 尚未返回的生命周期观察；`durable_aggregate` 表示 counts 来自只读 durable Run
aggregate；`unavailable` 表示已知 `run_id` 仍保留但 aggregate 读取失败，四个 counts 为
`null`，不得把它解释为零 ToolCall。

Gate 结束后：

1. 保留输出 JSON 和脱敏诊断作为可复核证据；
2. 删除本轮新建的 `CASE-*-LIVE-QUALITY-*` synthetic Case，但先确认路径
   在本次 Gate 的专用 `TRACEUSB_HOME/cases` 根目录内；
3. 不删除用户既有 Case，不覆盖旧 Gate 结果，不把临时 Case 写入发布包；
4. 若出现 `outcome_unknown`、cross-Case Evidence、secret/path/raw 泄漏、
   tampered authority 或需要第43个 Tool，应立即停止并保留现场证据。

## 7. 本地回归

Gate 不进入默认 pytest、GitHub CI、portable smoke 或 release checkpoint。
完成文档或脚本变更后，至少运行：

```powershell
Push-Location D:\Projects\TraceUSB\backend
python -B -m pytest -q tests/test_agent_quality_gate.py tests/test_probe_live_minimax_agent_quality.py
Pop-Location

python -B -m compileall -q backend scripts
python scripts/check_docs_governance.py
git diff --check
```

离线 reliability remediation 的 packaged Gate 还必须把 smoke 原始输出、exit/执行状态、前后
manifest、health/hygiene、source/package runner hash 和 secret scan 结果保存到独立的
`build/live-validation/<cycle>/` evidence 目录；只在对照这些 bounded artifacts 完成清理后，
才能把 packaged smoke 写成通过。该目录不得进入发布包，也不得包含 API Key、Provider 原文或客户数据。
Windows PowerShell transcript 可能是 UTF-16LE；收口时使用
`scripts/finalize_provider_diagnostics_evidence.py` 兼容读取，并只将不含绝对路径、secret、raw marker
的 bounded summary 写入 evidence index。finalizer 还必须校验 source/package diagnostics 与 replay Oracle
的状态、provider-call 标志、payload parity，以及 one-shot preflight 的显式
`provider_called=false`；任何缺失或篡改都必须 fail closed。finalizer 或 artifact scan 失败时，不得把
Gate 写成 `pass`。

deterministic test-provider 只能验证 runner contract；它不能替代显式 `--live`
的真实 M3 结果。任何 live 失败都应保留原始脱敏 Gate artifact，并在报告中区分
“工程基础设施已验证”“Provider transport 失败”“语义质量未评估/未通过”。
