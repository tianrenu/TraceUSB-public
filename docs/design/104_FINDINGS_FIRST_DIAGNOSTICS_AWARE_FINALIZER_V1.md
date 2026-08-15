# 104_FINDINGS_FIRST_DIAGNOSTICS_AWARE_FINALIZER_V1：Findings-first diagnostics-aware finalizer

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目的

103 已在 quality artifact 中增加两个 bounded optional diagnostic check，但 101 的 live finalizer 只验证
generic `observed` shape，不能证明 diagnostic key/type/enum/relationship exact。本切片新增一个 versioned
diagnostics-aware finalizer 与 provider-free preflight，使未来 completed semantic candidate 只有在以下证据
全部闭合时才可被可靠分类：

1. 101 已验证的 Gateway/Runtime/durable/status/exit/cleanup 链保持通过；
2. Claim outcome diagnostic exact、bounded、无 raw/ID；
3. terminal forbidden diagnostic exact，且与 required forbidden check 的 verdict 一致。

历史 `finalize_live_provider_quality_evidence.py` 与
`finalize_live_event_handoff_reentry_evidence.py` 均不修改，不 retroactively 改写已 hash-pinned artifact。

## 2. Completed candidate diagnostic contract

仅当 `semantic_evaluator_entered=true` 且 candidate 为
`completed_quality_pass|completed_quality_fail` 时，checks 必须恰好包含一次：

* `claim_outcome_diagnostics_available`；
* `terminal_response_forbidden_diagnostics_available`；
* required `terminal_response_no_forbidden_content`。

Claim observed 必须 exact 为 `count + items`，count=`0..10` 且与 item 数相等；ordinal 从 1 连续。每个 item
必须使用 103 的 exact 16-key schema。ToolCall status、decision、classification、finding category/
disposition、warning code 都来自 server-owned closed enum；unknown warning 只允许 bounded count。missing/
invalid projection 必须使用固定 unavailable/false/empty/zero fallback。optional check `passed` 必须等于
`count>0 and every projection_state=valid`。

Terminal observed 必须 exact 为 103 的 6-key schema。surface/category 有固定顺序、唯一且只取 closed
enum；`match_count=0..64`。`scan_complete=false` 必须 `matched=true`、optional check fail；
`matched=false` 必须 zero count、empty surface/category、not truncated。`truncated=true` 必须 count=64。
required forbidden check 必须满足：

```text
passed == scan_complete and not matched
```

## 3. 非 completed outcome

`provider_unavailable|transport_failed` 没有进入 semantic evaluator，不要求 diagnostics；仍由 101 versioned
finalizer 的 provider/Runtime/durable/failure-guidance contract 分类。若未进入 semantic evaluator却伪造
quality diagnostics，new finalizer fail closed，避免把非语义路径误写为 diagnostic authority。

## 4. 输出与安全边界

新 summary/index 只增加：diagnostics contract status、Claim item/valid/rejected/unknown-warning count、terminal
scan/match count 与 closed surface/category。不得复制 Case/Run/Claim/Evidence/ToolCall/Audit/Review/Report ID、
Claim text、assistant message、matched value、coverage、arguments、ToolOutcome detail、path、raw/provider
content 或 secret。

new finalizer 继续扫描 live artifact、bounded summaries、configured secret 与 additional raw marker；post-live
health/manifest/component/hygiene 与 exact exit 仍是 index pass 必要条件。index pass 只表示分类可靠，不表示
semantic pass、root-cause proof 或 production enablement。

## 5. Provider-free preflight 与 Gate

先用 synthetic completed pass/fail artifact 调用 new validator，证明 source/package output byte parity，
`provider_called_by_preflight=false`。负向至少覆盖：missing/duplicate diagnostic、extra key、unknown enum/
warning/status、ordinal/count drift、invalid fixed fallback、terminal surface/category order/duplicate、count/
truncated/scan relationship、required forbidden parity、non-semantic outcome 伪造 diagnostics、raw/path/secret。

验证顺序：focused new finalizer/preflight → directly related old finalizer/quality/runner regression →
compileall/docs/diff → fresh embedded package、source/package preflight parity、component、strict manifest、
portable smoke 与 post-smoke hygiene。本切片不调用 MiniMax；若必须修改 prompt/provider protocol、生产
Runtime/authority 或 retry/fallback 才能继续，则停止。

Registry exact 42，生产 Runtime/Gateway/serial-read policy=`REJECT`；不新增 Tool、DB/schema/UI/authority。
真实客户、外部 Windows、SSD/physical cross-host、签名/public binary 仍不在本 Gate。

## 6. 实现与验证结果（2026-08-15）

已新增 `finalize_findings_first_diagnostics_aware_evidence.py` 与 provider-free preflight，组合 101
event-handoff validator，但没有修改 historical provider/event-handoff finalizer。completed pass/fail 必须
exact 验证两个 diagnostics、required terminal verdict 与 `failure_codes` parity；provider unavailable/
transport failed 的 diagnostics 为 `not_applicable`，伪造 diagnostics authority fail closed。Claim
ordinal/count/key/type/closed enum/fallback/warning/status 与 terminal canonical surface/category、scan/match/
truncated/count relationship 均有负向测试；JSON non-scalar 与 bool-as-int ordinal 不会绕过 exact contract，
未知 terminal enum/path 不进入 bounded summary。

验证结果：new finalizer focused=`19 passed`；directly related old finalizer/Quality/Claim/Findings/Review/
live-harness regression=`254 passed / 1 warning`，唯一 warning 为既有 FastAPI/Starlette `httpx`
deprecation。source/package 四状态 preflight byte-identical，均为 `status=pass`、
`provider_called_by_preflight=false`，SHA256=
`4292257ec540e1de5ed3dbf0e759591fb6bdd715a8bc73b31e713c0d79c3acdf`。

fresh embedded package=`dist/TraceUSB-findings-first-diagnostics-aware-finalizer-v1`；Agent Runtime component
verifier=`pass`、smoke 前后 strict manifest=`5132/0/0/0`、portable smoke=`exit 0`，post-smoke
Case/pycache/runtime settings/listener=`0/0/0/0`。本切片未调用 MiniMax，未修改 prompt/provider protocol、
生产 Runtime/authority、Tool/DB/schema/UI 或 retry/fallback。index pass 仍只表示 evidence contract 可可靠
分类，不表示 semantic pass、根因已确认或 production enablement。下一步必须以新切片重新冻结 single
live candidate 的前置条件；在此之前 production policy 继续 `REJECT`，Registry exact 42。
