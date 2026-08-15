# 98_FINDINGS_FIRST_SEMANTIC_REENTRY_V1：Findings-first 单场景语义重入 Gate

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目标

本切片为 `independent_security_finding` synthetic 场景建立一次、单候选 Run 的
MiniMax-M3 Findings-first L4 semantic re-entry Gate。它先收口 Gate harness 的
one-shot 选择、Case 清理与 bounded failure artifact，再在 fresh packaged Runtime
前置条件全部通过后最多调用一次 MiniMax candidate。

本切片不改变生产 Agent Loop 或安全边界。deterministic Oracle 仍是下层 authority
回放基线，live candidate 只用于观察真实 provider transport/continuation 是否能够
进入现有 Evidence → Finding/Claim → Review → Report/Dossier evaluator。

## 2. 决策边界

| 项目 | 当前决策 |
| --- | --- |
| 生产默认 | `prototype_full_access`，Runtime/Gateway/serial-read policy 继续 `REJECT` |
| Runtime Registry | exact 42，不新增第 43 个 Tool |
| Candidate | 仅 probe 显式 `independent_security_finding` + `--single-tool-turn-candidate` |
| 调用次数 | 一个候选 Run；候选开始后不运行第二场景、direct Gateway canary、prompt rerun 或 retry |
| 语义 authority | 仅 `evaluate_agent_quality_gate()` 从 durable Evidence/ToolOutcome/Claim/Review/Report/Dossier 读取的结果可判定 semantic pass |
| 失败策略 | transport/runtime failure 记录 closed guidance 与 uncertainty，semantic=`not_evaluated`，fail-closed |
| UX | 本切片不改 UI；failure guidance / terminal recovery UX 已在 97 完成 |

不以 deterministic Oracle、单次 transport candidate 或 provider prose 代替 semantic
quality pass；不把一次 pass 外推为长期模型质量、真实客户、Windows 10 外部主机、
真实 SSD/physical cross-host、OS process-kill、签名或 public binary 证据。

## 3. Harness 合约

### 3.1 One-shot selection

显式 `--live` 必须同时提供**恰好一个** `--scenario`。缺失、重复或多场景选择在
preflight、Case 创建和 provider 请求前返回 `not_run` / exit `2`，不创建 synthetic
Case。它防止一个失败场景自动串行进入第二场景，使结果无法再被解释为单候选 Gate。

### 3.2 Fixture 与 Case 生命周期

所有 fixture 在 Case 创建前检查。生成 Case ID 后即视为 probe-owned；创建、导入、
service 初始化或 Runtime 启动的任何早期异常都经过统一 `finally` 清理。清理失败
覆盖任何质量状态，将 Gate 收束为 `transport_failed`。

### 3.3 Bounded failure artifact

失败 artifact 必须包含：

- `failure_guidance` 的 closed code/category/phase/reason；
- `durable_tool_call_count`、`completed_tool_call_count`、`outcome_unknown_tool_call_count`、`failed_tool_call_count`；
- `automatic_retry=false`；
- `semantic_evaluator_entered=false`；
- `raw_provider_content_persisted=false` 与 `secret_scan_passed=true`。

ToolCall count 还必须带 `tool_call_counts_authority`：

- `pre_acceptance`：Run acceptance 尚未返回，count 为 0；这只是生命周期观察，不证明 durable Run 不存在；
- `durable_aggregate`：count 来自 current-Case `get_run_read_only()` 的 durable aggregate；
- `unavailable`：保留已知 `run_id`，`runtime_status=unknown`，四个 count 使用 `null`，不得伪造为 0。

service constructor、poll、aggregate reload 和 shutdown 的异常均必须生成 bounded artifact 并进入
Case cleanup；只读 aggregate reload 失败不能被 raw exception 覆盖或升级为 provider 根因。

原始异常、路径、stderr、provider payload、prompt、secret 和客户数据不得进入
artifact。未知/非 allowlist Runtime code 统一映射为 `unknown_runtime_failure`。

## 4. Gate 顺序

1. focused one-shot/cleanup/failure projection tests；
2. Findings-first deterministic Oracle、受影响 Runtime/Agent regression、compileall、docs governance、diff check；
3. fresh embedded package：component verifier、strict manifest、portable smoke、packaged Oracle、health/cleanup；
4. 仅在前置全部通过时执行一次 `independent_security_finding` live candidate；
5. 不论 candidate 结果如何，执行 post-live health、Case/listener/pycache 清理、manifest 与 secret/raw/path scan；
6. 文档收口并由同一 Sol 做一次 full acceptance。

## 5. 结果分类

| status | 语义 |
| --- | --- |
| `completed_quality_pass` | 当前一次 synthetic candidate 进入 evaluator，Evidence-backed Finding/Claim/Review/Report/Dossier 与 required authority checks 全部通过 |
| `completed_quality_fail` | Runtime 到达可评估终态，但 authority evaluator 未全部通过；不是 transport failure |
| `provider_unavailable` | 未观察到 durable ToolCall 的明确 provider timeout/transport unavailable，或缺少 Key |
| `transport_failed` | Runtime/provider 协议、中断、清理或发布前置失败；semantic 未评估或不可信 |
| `not_run` | one-shot 选择或 `--live` 开关不满足，provider 未调用 |

`case_cleanup=false`、Registry drift、production policy drift、authority tamper、
`outcome_unknown` 安全边界破坏、secret/raw/path 泄漏或 fresh package 不一致都阻塞
本切片，即使质量 evaluator 曾显示 pass。

## 6. 当前实现与验证入口

- runner：`scripts/probe_live_minimax_agent_quality.py`
- focused tests：`backend/tests/test_probe_live_minimax_agent_quality.py`
- deterministic Oracle：`scripts/probe_findings_first_replay_oracle.py`
- quality evaluator：`backend/app/services/agent_quality_gate.py`
- failure projection：`backend/app/services/runtime_failure_guidance.py`
- operator runbook：`docs/operator/LIVE_MINIMAX_AGENT_QUALITY_GATE.md`

本切片产物保存到 `build/live-validation/20260810-findings-first-semantic-reentry-v1/`
及不进入发布包的 `dist/TraceUSB-findings-first-semantic-reentry-v1`。产物必须只包含
脱敏 bounded metadata；source/package/live 证据分开保存并计算 SHA256。

## 7. 未覆盖范围

`bounded_zero_hit` 需另开独立 semantic Gate；一次 candidate 不支持 pass-rate 或
生产策略放宽。真实客户、外部 Windows 10、SSD/physical cross-host、OS process-kill、
code signing、public binary/GitHub visibility 仍是后续 Gate。

## 8. Offline reliability remediation（2026-08-10）

上一轮 acceptance 的 P2/P3 已在不调用 provider 的离线周期修复：one-shot CLI help 与 exact-one
契约一致；service lifecycle 纳入 bounded `try/finally`；post-acceptance failure 保留 `run_id`，
优先读取 durable aggregate，读取失败使用 `unavailable`/`null` counts；无效 acceptance response
保持 `pre_acceptance`；shutdown/cleanup fault 重建完整 bounded failure artifact；quality evaluator
分支显式标记 `semantic_evaluator_entered=true`。最终 focused=`42 passed`、affected=`164 passed /
1 warning`；fresh package/Oracle/smoke/manifest/health/hygiene 证据保存于
`build/live-validation/20260811-findings-first-offline-reliability-remediation-v2/`。该 remediation
只改变 Gate harness artifact 解释，不改生产 Runtime/Gateway/authority。
