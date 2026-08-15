# 74_EVIDENCE_LINKED_RESPONSE_GUIDANCE_V1.md：Evidence-linked 处置建议 v1

状态：`implemented-local-source-packaged-synthetic`

## 1. 目标

TraceUSB 第一版调查闭环的交付终点是：

> Evidence 接入 → AI 调查 → Evidence-backed conclusion → 报告与处置建议。

本切片为已有的 verified Semantic Finding 增加一个确定性、只读、逐项可复核的
`traceusb.response_guidance.v1` 投影。它不是新的 Claim authority，也不是自动处置
执行器。

## 2. 权威来源与生成规则

* 只读取当前 `TRACEUSB_HOME/cases/<case_id>` 的 `case_findings` 投影。
* `case_findings` 必须已经通过现有 Claim / Evidence Gate；跨 Case、stale、tampered
  或无权威的 Claim 不得进入建议。
* 仅支持封闭的 `finding_category + disposition` → `action_code` 矩阵；不支持的语义
  进入 `manual_review`，禁止根据 Claim 文本自由推断命令或目标。
* 每条 guidance 必须同时携带 `claim_id`、`evidence_ids`、coverage 和 limitations。
  `data_source_evidence_ids` 必须是该 Claim 的 Evidence 子集。
* 输出只保留 bounded metadata，不暴露 Claim 原文、raw stdout/stderr、host path 或
  credential。发现 path、secret marker 或 raw-output marker 时 fail closed，转人工复核。
* 排序按 `priority`、`action_code`、`claim_id` 稳定排序，并限制条数，重复读取除
  `observed_at` 外保持稳定。

## 3. 不变量

所有 guidance 与 manual-review 条目永久标记：

```json
{
  "advisory": true,
  "confirmed_fact": false,
  "executed": false,
  "requires_operator_decision": true
}
```

读取 API 和 Report projection 的副作用必须全部为 `false`：不写 case DB、文件、Audit，
不调用 LLM，不执行 Command。该切片不新增 Runtime Tool（Registry 继续 exact 42）、
Agent API、DB schema、Task、Command 或审批状态。

## 4. Action catalog

当前矩阵覆盖四类 Finding：incident attribution、independent security finding、
negative observation、control validation。动作只表达审查方向，例如
`remediation_review`、`collect_confirmatory_evidence` 或
`repeat_control_validation`，不生成可执行命令，也不自动隔离、封禁、终止、清除或恢复。

## 5. API、Console 与报告

* `GET /api/cases/{case_id}/response-guidance`：返回 current-Case projection；不存在
  的 Case 返回 404。
* AI Investigation Console 展示 loading、ready、review_required、degraded、error 和
  stale 状态，默认中文并提供完整 `en-US` copy；面板明确 advisory、未执行和人工决定。
* Final Report 的 Markdown、DOCX、PDF 共用同一 report model，并加入
  `Response Guidance / 处置建议` 章节。空结果保留“暂无可由已确认 Semantic Finding
  生成的建议”提示；manual review 不升级为 confirmed fact。

## 6. 验证范围与边界

本切片的证据仅覆盖本机、source tree、packaged portable 和 synthetic fixtures。
不得据此宣称 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD / physical
cross-host、code signing 或 public binary 已完成。后续 smoke、报告三格式、UI 和
authority negative tests 必须继续保持这些边界。
