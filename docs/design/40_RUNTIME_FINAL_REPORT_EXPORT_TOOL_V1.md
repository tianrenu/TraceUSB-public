# 40_RUNTIME_FINAL_REPORT_EXPORT_TOOL_V1.md

## 1. 目标

让默认 Codex-derived Runtime 在调查交付阶段直接生成 current Case 的
deterministic DOCX 或 PDF Final Report artifact，补齐：

```text
AI 调查 → Evidence-backed conclusion → 正式报告 artifact → Evidence Bundle
```

现有 `final_report_draft_generate` 继续负责 Markdown。新 Tool 只复用既有
DOCX / PDF report service，不新增第二套报告模型或 writer。

## 2. Tool contract

Tool name：

```text
final_report_export
```

输入：

```json
{
  "variant": "full",
  "format": "docx"
}
```

约束：

* `variant` 只允许 `full | brief`，默认 `brief`；
* `format` 只允许 `docx | pdf`；
* Case ID、输出目录、Runtime identity 和 capability 由服务端绑定；
* 不接受自由文件名、输出路径、模板路径或调用方 Claim 列表。

成功输出：

* `status = completed`
* `details.content_type = final_report_export`
* `details.schema_version = traceusb.final_report.v2`
* server-issued `report_id`
* exact `variant`、`format`、`size`
* `confirmed_fact = false`
* exact 1 个 `ArtifactRef`
* exact 1 个既有 report Audit ref
* `evidence_refs = []`

`evidence_refs=[]` 表示 export Tool 不创建或重新声明 Evidence authority。
报告内部 Confirmed Facts 仍由 existing verified Claim → Report adapter 在生成时
重新验证，并在文档内容中保留 Evidence ID。

## 3. 确定性执行

`format=docx` 调用：

```python
save_final_report_draft_docx_artifact(...)
```

`format=pdf` 调用：

```python
save_final_report_draft_pdf_artifact(...)
```

两条路径共享 existing `traceusb.final_report.v2` report model：

* DOCX 使用 stdlib-only OOXML writer；
* PDF 使用 ReportLab；
* 不调用 MiniMax / LLM；
* 不执行 Command；
* 不写 Graph / Task / EvidenceRecord / Command / Claim / confirmed fact；
* 只写 report file 与 existing report Audit。

## 4. Replay 与 uncertainty

* 新 ToolCall 生成一个新的 report snapshot；
* completed exact replay 返回 durable original ToolOutcome，不重复生成文件或 Audit；
* 在 artifact / Audit 已可能写入但 durable completion 未确认时，Runtime 使用
  `outcome_unknown`，撤销当前 session，禁止自动重试；
* 新的显式 ToolCall 可以生成新的 report snapshot，但不得把旧 unknown 当作未执行。

## 5. 安全与证据边界

* 调用方不能传 Claim、Evidence path、report content 或 absolute path；
* artifact path 必须位于 `TRACEUSB_HOME/cases/<case_id>/reports/final-drafts/`；
* 返回路径同时包含 portable relative path 与运行时 absolute path authority；
* 返回 SHA256 必须匹配 exact written bytes；
* MiniMax secret、MCP capability、`.env` 和 system credential 不得进入 artifact、
  ToolOutcome、Audit 或 UI；
* DOCX/PDF 是 `DRAFT - 待人工复核`，不是自动批准的客户终稿。

## 6. Runtime 与 UI 边界

* current exact Tool boundary 从 26 增至 27；
* 单 Turn domain step budget 保持 10；
* AI Console 复用已有 ArtifactRef card / viewer / download surface，不新增 UI macro；
* legacy deterministic backend 继续作为 deployment rollback，不要求新增同名 legacy
  planner Tool；
* 不改变 `final_report_draft_generate` 或既有 HTTP report endpoints。

## 7. 验收

必须验证：

1. manifest / protocol / build contract exact 27；
2. strict input enum 与 caller-controlled path rejection；
3. DOCX / PDF、full / brief 均生成 exact 1 artifact；
4. artifact magic、SHA256、portable path、size 与 Audit authority一致；
5. report仍消费 verified Claim adapter，hypothesis 不进入 Confirmed Facts；
6. completed replay不重复文件或 Audit；
7. post-write completion uncertainty为`outcome_unknown`且不自动重试；
8. frontend existing ArtifactRef surface无需新增副作用；
9. backend full、UI-state、frontend build、embedded portable build/full smoke、
   packaged probe或等价 exact report export Gate、strict manifest通过。

## 8. 不在本切片

* 自定义 Word 模板或客户品牌模板；
* graph image、截图、logo、目录、书签、页眉页脚或出版级排版；
* report approval / digital signature / code signing；
* 自动邮件、IM、ticket或外部上传；
* authenticated operator / RBAC；
* 默认脱敏、通用 DLP、legal review；
* 真实客户报告内容验证和不同物理主机 cross-host。
