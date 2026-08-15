# TraceUSB Case Findings Read Projection v1

状态：`implemented-local/source/packaged synthetic verified`
更新时间：2026-08-02

## 1. 目的

`traceusb.case_findings.v1` 是面向 AI Investigation Console 的 current-Case、
deterministic、read-only 案卷投影。它把已有 Evidence-gated Claim 变成操作员可以
复核的 Findings 列表，不创建新的事实、写入路径、Tool、Run 或 Mission 状态。

产品目标是让操作员直接回答：

* 当前 Case 已经有哪些 Evidence-backed 结论；
* 每条结论属于哪一种 finding category / disposition；
* 它引用哪些 Evidence、哪个 Runtime Run / ToolCall / Audit；
* 这条结论是 confirmed 还是 advisory / hypothesis；
* 它能进入报告的哪个语义分组。

## 2. 权威与边界

1. **single-writer 不变**：投影只读取 durable Runtime Claim、Evidence、Audit authority。
2. **Evidence ID Gate 不变**：confirmed Finding 只能来自可重新验证的 confirmed Claim；
   hypothesis 只在其 Evidence/ToolCall 链仍然可验证时展示为 advisory，不能进入 confirmed
   surface。自由 narrative、Turn 文本、孤立 Graph node、`outcome_unknown` 不得成为 Finding。
3. **current-Case 绑定**：只接受 `case_id` 对应 Case 与当前 `TRACEUSB_HOME` 的 authority；
   cross-Case、tamper、失效路径和 malformed Claim fail closed。
4. **无副作用**：`writes_case_db=false`、`writes_files=false`、`writes_audit=false`、
   `calls_llm=false`、`executes_commands=false`。
5. **不新增 Tool**：exact Runtime Registry 仍为 42；此能力属于 read projection，而非
   `agent_tools` 或 Runtime MCP Tool。

## 3. Projection contract

顶层结构：

```json
{
  "schema_version": "traceusb.case_findings.v1",
  "case_id": "CASE-...",
  "findings": [],
  "summary": {
    "total": 0,
    "confirmed_count": 0,
    "advisory_count": 0,
    "semantic_count": 0,
    "legacy_count": 0,
    "invalid_count": 0,
    "by_category": {},
    "by_disposition": {}
  },
  "warnings": [],
  "authority": "verified_claim_projection",
  "advisory": true,
  "confirmed_fact": false,
  "side_effects": {
    "writes_case_db": false,
    "writes_files": false,
    "writes_audit": false,
    "calls_llm": false,
    "executes_commands": false
  }
}
```

每个 `finding` 至少包含：

* `finding_id` / `claim_id`：稳定 Claim identity；
* `text`：Claim 的 bounded text；
* `classification`：requested/effective classification；
* `decision`、`advisory`、`confirmed_fact`；
* `finding`：Semantic Claim 的 category、disposition、coverage；Legacy Claim 为 `null`；
* `evidence_refs`、`source_tool_call_ids`、`audit_id`；
* `authority`：`case_id`、`run_id`、`tool_call_id`、`claim_id`；
* `report_surface`：确定性报告语义分组名称；`report_eligible=true` 只表示按当前
  `reports.py` adapter 生成报告时会被纳入，不表示已有报告 artifact 已包含该 Claim。

Findings 先按 confirmed，再按 semantic/legacy、category、disposition、Claim ID
确定性排序；不暴露原始命令输出或 Evidence bytes。

## 4. Evidence / semantic mapping

* `incident_attribution / attributed` → `confirmed_incident_attribution`
* `incident_attribution / unresolved_due_evidence_gap|excluded` → `unresolved_attribution`
* `independent_security_finding` → `independent_security_findings`
* `negative_observation` → `negative_observations`
* `control_validation` → `control_validation`
* Legacy v1 confirmed Claim → `legacy_confirmed_facts`
* hypothesis → 保留原 category（若为 Semantic Claim），但始终 `advisory=true`、
  `confirmed_fact=false`，不能进入 confirmed report / Graph surface。

`incident_attribution=unresolved_due_evidence_gap` 是合法、Evidence-backed 的终态，
但不得被 UI 或报告解释为“已确认事件归因”。

## 5. API 与 UI 使用

* API：`GET /api/cases/{case_id}/findings`。
* API 返回 404/400 规则复用 case-read；不接受客户端提交的 authority 数据。
* Console 以只读 Findings 区域展示确认事实与 advisory/hypothesis 的视觉分层；点击
  `evidence_refs` 复用现有 Artifact Viewer / traceability 入口。
* Empty、loading、degraded、tamper-invalid、outcome_unknown 均显式说明边界；不把
  缺失 Finding 解释成“没有安全问题”。

## 6. 验收

1. Empty Case 返回空 Findings、固定 summary、无副作用。
2. Legacy confirmed、Semantic confirmed、Semantic hypothesis 可 deterministic round-trip。
3. Evidence bytes、Claim Audit、ToolCall 或 Case DB 被篡改后对应 Finding 不再出现，并
   产生 bounded authority warning；其余合法 Finding 不被伪造为 confirmed。
4. Cross-Case / mixed runtime home 不泄露或混入 Findings。
5. Mission `coverage.verified_claim_count` 与 Findings confirmed count 一致；hypothesis
   不计入 confirmed count。
6. API、frontend UI-state、build、portable smoke、strict manifest、docs governance
   通过；不调用 MiniMax、不执行命令、不新增 Runtime Tool。
