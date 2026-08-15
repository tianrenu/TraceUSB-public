# 105_FINDINGS_FIRST_DIAGNOSTICS_AWARE_LIVE_CANDIDATE_V1：Findings-first diagnostics-aware live candidate

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目的

104 已完成 provider-free/source/package exact Gate。本切片只执行一个新的
`independent_security_finding` + `single-tool-turn` synthetic MiniMax-M3 candidate，并由 104 的
versioned finalizer 分类。目标是取得带 Claim outcome 与 terminal forbidden closed diagnostics 的新证据，
而不是 retry 旧 artifact、猜测旧根因、修改 prompt/provider protocol 或启用 production。

## 2. 冻结输入与唯一调用

* source commit 起点：`922f2e7`；使用 fresh embedded package
  `dist/TraceUSB-findings-first-diagnostics-aware-finalizer-v1`。
* 只允许一次 `--live --scenario independent_security_finding --single-tool-turn-candidate`；不得 retry、
  第二场景、prompt rerun、serial-read candidate、direct Gateway canary 或 fallback。
* 只检查 `MiniMax_API_KEY` 是否存在且非空；不得打印、记录或复制值。runner/finalizer 继续负责现有
  configured-secret scan，artifact 不得包含 secret。
* provider 调用前必须确认工作树、source/package preflight parity、Runtime health、package component、
  strict manifest、Case/pycache/runtime settings/listener hygiene 全部通过。

## 3. 证据与分类

证据目录固定为
`build/live-validation/20260815-findings-first-diagnostics-aware-live-v1`。保留 runner 的 bounded
`live-quality.json` 与 exact exit code；调用后生成 health、manifest、component、hygiene 原始结果，再由
`finalize_findings_first_diagnostics_aware_evidence.py` 生成 bounded summaries、artifact scan 与 versioned
index。

允许的 candidate outcome 仍只有：

| candidate status | exit | diagnostics |
| --- | ---: | --- |
| `completed_quality_pass` | 0 | Claim/terminal exact contract pass |
| `completed_quality_fail` | 1 | semantic evaluator entered，failure/diagnostics exact |
| `provider_unavailable` | 3 | diagnostics not applicable，不伪造 semantic authority |
| `transport_failed` | 4 | diagnostics not applicable，不伪造 semantic authority |

finalizer index `status=pass` 只表示 candidate 被完整、脱敏、可审计地分类；只有 candidate status 本身为
`completed_quality_pass` 才是本次 semantic pass，但仍不自动启用 production。

## 4. 停止条件与边界

若任何 preflight 失败，停止且不调用 provider。若执行已开始，无论 outcome 如何都不重试，先完成
post-live cleanup/finalizer/文档 closeout。若需要改 prompt/provider protocol、Runtime、Gateway、authority、
Tool/DB/schema、retry/fallback 或生产 policy，另开后续设计切片。

Registry exact 42；生产 Runtime/Gateway/serial-read policy=`REJECT`。真实客户、外部 Windows、真实 SSD/
physical cross-host、OS process-kill、code signing、public binary 与 GitHub visibility 不在本 Gate。

## 5. 唯一 candidate 结果（2026-08-15）

调用前 source/package preflight byte-identical，SHA256=
`4292257ec540e1de5ed3dbf0e759591fb6bdd715a8bc73b31e713c0d79c3acdf`；package component=`pass`、
strict manifest=`5132/0/0/0`、Runtime health/switch-safe 与 Case/pycache/runtime settings/listener hygiene=
`0/0/0/0`。只确认 Key 存在后执行了唯一一次 candidate；没有 retry、第二场景、prompt rerun、
serial-read candidate 或 direct Gateway canary。

runner 返回 `transport_failed` / exit `4`，semantic evaluator 未进入。bounded evidence 显示 Gateway 前
3 个 request=`completed`、第 4 个=`cancelled`；durable sequence 为
`case_status_read(completed) → triage_correlation_analyze(completed) → claim_propose(outcome_unknown)`。
Runtime observation=`closed`，closure=`projector_error`，server code=`runtime_event_stream_failed`，但 scenario
failure code=`unknown_runtime_failure`。Case cleanup=true，post-live health/component/manifest/hygiene 与 artifact
secret/path/raw scan 均通过。

104 finalizer 正确返回 index `status=fail`，原因恰为 `durable:outcome_unknown`、
`scenario:durable_outcome_unknown` 与 `outcome:closure_code_mismatch`。因此本次不能写成已可靠分类的
transport outcome，更不能写成 semantic fail/pass 或 production enablement。live artifact SHA256=
`9a65e8a912649362f6cebad608cc1c035e24f3d49a9ebcf713657d1dc2cc7808`；failed bounded index SHA256=
`02d41bd61db078a7eee07b9637e79bfb5edea8a8080e312b6411290d759e0917`。

下一恢复点是 provider-free reliability disposition/remediation：只消费该 bounded artifact，定位
`projector_error`、server/scenario failure-code coherence 与 `outcome_unknown` evidence contract；不得重试
provider。生产 policy 继续 `REJECT`，Registry exact 42。
