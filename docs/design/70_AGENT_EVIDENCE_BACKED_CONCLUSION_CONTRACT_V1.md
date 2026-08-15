# TraceUSB Agent Evidence-Backed Conclusion Contract v1

## 1. 目标

本切片把既有 AI Investigation Console、durable Agent Runtime、Evidence Gate、
verified Claim authority、Report、Case Findings、Case Dossier 与 Offline Handoff
收敛为一条可重放、可审计、Evidence-gated 的黄金调查闭环。它是跨投影的一致性
contract 与本地 verifier，不创建新的事实源。

黄金路径为：

```text
Console / Agent API
  → Runtime Tool Calls
  → Evidence
  → verified Claim
  → Findings / Review / Report
  → Dossier / Handoff
```

模型只负责规划和解释；Tool Registry、持久化 Runtime、Evidence Gate 与 Claim
authority 负责确定性执行和事实边界。Agent narrative 永远是 advisory，不能绕过
Evidence ID 直接变成 confirmed fact。

## 2. 跨表面权威契约

同一 Case 的每个 confirmed Claim 必须能够在所有消费面复核到同一组 bounded refs：

| 字段 | 约束 |
|---|---|
| `case_id` | 所有 projection 必须属于当前 Case；跨 Case 立即 fail closed。 |
| `claim_id` | 唯一来自 `traceusb.verified_claim_authority.v1`，不得由 UI/报告重新生成。 |
| `evidence_ids` | 必须是 Claim authority 的 `valid_evidence_ids`；每个 ID 仍通过 Evidence Gate。 |
| `source_tool_call_ids` | 必须指向当前 Run 中已完成、且产生相同 Evidence refs 的 source ToolCall。 |
| `audit_id` | 必须是 Claim proposal 的唯一 Audit authority。 |
| `run_id` / `step_id` / `tool_call_id` | 作为 bounded provenance；不得返回 secret、raw path 或无界原文。 |
| authority status | 只允许 `confirmed`、`advisory/hypothesis`、`outcome_unknown`、`unavailable` 等明确状态。 |

Report、Review、Findings、Dossier 和 Handoff 只能消费 verified Claim adapter；不得
各自扫描目录或复制第二套 Claim authority。Agent Chat response 仅可展示 tool/evidence
refs 与 advisory narrative，不得把 narrative 的 `confirmed_fact` 标记为 true。

## 3. Deterministic replay verifier

复用既有 `scripts/check_agent_ioc_conclusion_runtime.py` 的 7-step synthetic Runtime
fixture，在同一次 durable Run 完成后依次只读投影：

1. terminal artifact 与 durable Run/Step/ToolCall/Outcome；
2. `map_runtime_agent_chat_response(..., strict_read_only=True)`；
3. `build_case_findings`；
4. `build_investigation_review` / final Report artifact；
5. `build_case_dossier`；
6. `export_investigation_handoff` 后读取 `list_investigation_handoffs` 与 snapshot。

Verifier 比较跨表面 `claim_id/evidence_ids/source_tool_call_ids/audit_id`、confirmed /
advisory 分层、Case provenance、Report/Handoff authority，且再次读取只读 surface
时结果必须稳定。nested contract 的输出 schema 是
`traceusb.agent_evidence_backed_conclusion_contract.v1`，当前 synthetic probe 固定
检查 15 个布尔项：Claim authority、Agent Chat advisory/secret、Findings/Review/Report
authority、Case provenance、Dossier refs、Handoff snapshot/readiness/download、read-only
side effects、surface secret/path/raw 边界。它是 verifier 观察结果，不是新的领域状态。

## 4. 负向 contract fixtures

必须 fail closed 或明确降级：

* 缺失 Evidence ID、Evidence SHA256/metadata 被篡改；
* stale/tampered Claim、Claim Audit 或 source ToolCall outcome；
* Claim、Run、Handoff 跨 Case 引用；
* `outcome_unknown` / interrupted 不能进入 confirmed Report/Dossier/Handoff；
* advisory/hypothesis 只能出现在 advisory surface，不能计入 confirmed count；
* secret 或 raw absolute path 出现在 contract payload 时拒绝；
* Handoff snapshot 与 durable Claim authority 不一致时不得宣称 ready。

负向 fixture 只改变 disposable synthetic workspace 的副本，不修改生产 authority，
不自动修复、不自动 retry、不新增 DB schema。

## 5. 明确不做

不新增第 43 个 Runtime Tool、LLM/provider、Command、数据库表或持久化 authority；
不做 live MiniMax、process-kill、Windows 10 外部主机、SSD/physical cross-host、
remote/push/visibility、code signing/binary 发布；不把 verifier 观察结果写成真实
客户调查成功或系统级 readiness。

## 6. Definition of Done

* 7-step golden path 可 deterministic replay，跨 Console/Findings/Report/Dossier/Handoff
  的 confirmed Claim authority 完全一致；
* completed、partial、missing Evidence、stale/tampered、cross-Case、unknown/
  interrupted、advisory 与 secret/raw-path negative fixtures 均 fail closed 或有明确
  `authority_degraded`/`review_required` 结果；当前 probe 的 6 个负向 fixture（missing
  Evidence、stale Claim、cross-Case、`outcome_unknown`、advisory、secret payload）全部
  为 rejected/not-confirmed；
* exact 42-tool、Evidence ID Gate、single-writer、Audit、secret boundary 不变；
* focused/adjacent/backend regression、portable smoke、docs governance 与 Sol acceptance
  有可追溯证据，且恢复点写入 `TASK_PROGRESS.md`。
