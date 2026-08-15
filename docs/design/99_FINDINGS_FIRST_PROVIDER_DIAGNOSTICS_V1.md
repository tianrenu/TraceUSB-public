# 99_FINDINGS_FIRST_PROVIDER_DIAGNOSTICS_V1：Provider bounded diagnostics

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目的

上一轮 Findings-first MiniMax-M3 candidate 在 4 个 durable ToolCall 后以
`transport_failed`/`unknown_runtime_failure` 结束，现有 artifact 只能确认中断，无法区分
provider request、SSE protocol、Gateway translation 和 Runtime control 阶段。本切片增加
**probe-only、只读、非权威**的 bounded observation plane，为下一次单候选 Gate 提供可行动但
不泄密的诊断证据。

本切片不改变生产 Agent Loop、Gateway payload、Tool Registry、DB/schema、Audit/Claim authority、
retry/fallback、审批 Gate 或 UI；生产 Runtime/Gateway/serial-read policy 继续 `REJECT`。

## 2. Observation plane 合约

### 2.1 默认与注入

- `CodexMiniMaxGateway` 默认不创建 observer，现有 production composition 行为保持不变。
- 只有显式 synthetic/live quality probe 可以注入 collector；不接受环境变量、请求字段或 UI
  参数启用生产 observer。
- collector 的异常必须被吞掉并标记 `observer_failed=true`，不得改变 provider stream、Run、
  ToolCall 或终态；observer 失败时 Gate evidence 无效，不能被写成通过。

### 2.2 允许字段

顶层固定包含 `candidate_ordinal=1`、`observer_enabled`、`observer_failed`、`overflow`、
`closure_complete` 和 `request_observations`。早期/preflight failure 可以使用
`observer_enabled=true`、零 request、`closure_complete=true`；未通过单场景选择的 `not_run`
保持 observer disabled。

每个 request observation 只允许以下 bounded metadata，最多 11 个 request：

```json
{
  "ordinal": 1,
  "response_started": true,
  "provider_event_count": 7,
  "translated_tool_call_count": 1,
  "result_code": "completed"
}
```

`result_code` 仅允许 `completed`、`invalid_provider_stream`、`provider_timeout`、
`provider_transport_error`、`cancelled`、`gateway_error`、`unknown`。事件只计数，不保存事件
对象、SSE、文本、参数、URL、HTTP body、stderr 或异常 detail。超出上限时记录
`overflow=true` 并停止收集，不中断 Runtime。

Gateway 只向 observer 传递 `event_type`、`is_tool_call` 和 allowlisted `result_code` 等 primitive；
observer 不接收 provider 或 translated event 对象，避免可变对象/原始内容跨越观察边界。
任何 active/unclosed request、duplicate finish、observer exception 或 schema/overflow invalidation
都使本次 diagnostics evidence 无效。

### 2.3 Durable Tool snapshot

Runner 在 Case cleanup 前从只读 durable aggregate 生成最多 10 项的
`ordinal/tool_name/status` 快照；只允许 Registry 中的 tool name 和 bounded status。它与
 provider observation 分开保存，不能把 provider 事件计数当作 durable authority。未知 name/status、
 aggregate 形状异常或超过 10 项必须 fail closed，不能写入 `unknown_tool` 占位后继续宣称
 `durable_aggregate` authority。

## 3. Secret、path 与 raw 边界

- Gate artifact 的 scanner 必须使用 `get_minimax_api_key_values()` 返回的**实际配置值**，同时
  检查环境变量值、`config/local.env` fallback 值、key 名称和 synthetic marker。
- 任何 API key、provider raw marker、prompt/argument/raw payload、绝对路径、UNC 路径、Windows
  drive/drive-relative path、extended path、root-relative path 或 stderr 进入 JSON 都使 Gate 失败；
  relative evidence name 可以保留。扫描失败不得回写 `secret_scan_passed=true`，只保存布尔值和
  closed reason。
- 输出文件只使用相对 evidence 名称和 SHA256；不得把 `TRACEUSB_HOME` 或 source/package
  绝对路径写入 artifact。

## 4. Gate 顺序与停止条件

1. Gateway/Runtime/runner focused tests 与 deterministic diagnostics probe；
2. source/package Findings-first Oracle、受影响与完整 backend regression、compileall、docs
   governance、`git diff --check`；
3. fresh package component、strict manifest、portable smoke、health/hygiene；
4. 所有前置通过后，最多运行一次 `independent_security_finding` + explicit
   `--single-tool-turn-candidate`；不得 retry、第二场景、prompt rerun 或 direct Gateway canary；
5. 无论 live 结果如何，保存脱敏 execution/quality/diagnostics/health/hygiene/manifest/scan/index，
   清理 Case、process、listener、owner、pycache 和 runtime settings。

provider-free 前置证据收口由 `scripts/finalize_provider_diagnostics_evidence.py` 执行。该 finalizer 先按 BOM/UTF-8/UTF-16
兼容读取 Windows transcript，再只生成不含绝对路径、secret、raw marker 的 bounded summary 和 evidence
index；原始 verifier/transcript 不进入 index。读取、摘要生成或 artifact scan 任一失败时不得输出
`status=pass`。它还必须显式校验 source/package diagnostics 与 replay Oracle 的 `status`、provider-call
标志、Registry/production policy、secret/raw 标志和 canonical payload parity；one-shot preflight 必须为
`status=not_run` 且显式保存 `provider_called=false`。任一字段缺失或篡改都使 `gate-input-summary` 与
最终 index fail closed，不能用默认值补齐。

唯一 live candidate 结束后由 `scripts/finalize_live_provider_quality_evidence.py` 收口
`live-quality.json`、post-live health/manifest/component/hygiene 和 exit code；它只把相对 evidence
名称、bounded summaries 与 SHA256 写入 live `evidence-index.json`，并对这些 artifacts 做 secret/path/raw
scan。component 原始 verifier/transcript（可能包含绝对路径）不得进入 bounded index；扫描、摘要或 cleanup
任一失败都使 live index=`fail`。

任一 observer parity、secret/path/raw scan、authority、`outcome_unknown`、cleanup、manifest 或
health 失败都立即停止且不再调用 provider。`completed_quality_pass` 只代表一次 synthetic
candidate，不启用 production。

## 5. DoD 与未覆盖范围

DoD 为 deterministic source/package diagnostics=`pass` 且 `external_provider_called=false`；focused、
affected、full backend regression、package/health/hygiene/secret scan 全部有直接证据；单候选
artifact 能区分 provider/Gateway/Runtime/unknown，且不泄露任何原文。未覆盖 bounded_zero_hit、
真实客户、外部 Windows 10、SSD/physical cross-host、process-kill、签名、public binary 和
GitHub visibility；这些必须另开 Gate。
