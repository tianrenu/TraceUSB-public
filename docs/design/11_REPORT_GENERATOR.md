# 11_REPORT_GENERATOR.md：报告生成与 AI 阶段推进记录

## 1. 报告类型

系统支持两类输出：

### AI 阶段推进记录

AI 阶段推进记录不是正式客户报告，而是调查过程中的工作记忆和推进记录。

它主要给 AI 使用，也要让人能快速看懂当前调查到哪一步、下一步该做什么、有没有遇到瓶颈。

包含：

* 当前进展
* 当前已证实事实
* 当前高可信判断
* 当前待验证假设
* 当前瓶颈
* 需要客户补充的信息
* AI 建议的下一步动作
* 已执行命令摘要
* 新增 evidence_id

它不要求具备完整报告格式，不需要封面、背景长文、正式整改建议或完整附录。

### 最终报告草稿

用于事件结束后整理正式报告。

包含：

* 事件概述
* 事件背景
* 通报信息
* 影响范围
* 证据链
* 时间线
* 攻击路径分析
* 涉事主机判断
* 木马或异常行为分析
* 已采取措施
* 未确认风险
* 后续建议
* 附录：证据清单和哈希

## 2. 报告结论分级

AI 阶段推进记录和最终报告都必须明确区分：

* 已确认事实
* 高可信判断
* 待验证假设
* 无法确认事项

不能把 AI 猜测直接写成确定结论。

## 3. 证据引用

报告中的每个关键结论必须引用证据 ID。

例如：

“根据 EV-20260624-0003 防火墙日志和 EV-20260624-0011 主机网络连接采集结果，可以确认 10.1.2.23 在通报时间段与境外 IP 发生通信。”

## 4. AI 阶段推进记录样式

P0 推荐样式：

```markdown
# AI 阶段推进记录

## 当前进展

用短段落说明现在查到了哪一步。

## 已证实事实

- 每条事实尽量引用 evidence_id。

## 当前判断

说明当前最可能的方向，但不把推断写成最终事实。

## 当前瓶颈

- 缺少哪些日志
- 缺少哪些权限
- 缺少哪些客户补充资料

## 下一步建议

1. 建议执行的 Playbook 或 AI Direct Command。
2. 建议导入的日志。
3. 建议询问客户的问题。
```

参考样例见：

* `samples/scenarios/multi-hop-trace-001/09_expected_ai_progress_note.md`

## 5. 本模块验收标准

1. 系统可以生成 AI 阶段推进记录。
2. 系统可以生成最终报告草稿。
3. AI 阶段推进记录必须说明当前进展、瓶颈和下一步建议。
4. 最终报告中所有关键结论必须带证据 ID。
5. 最终报告必须包含未完成事项和待补充资料。
6. 输出不得把未验证假设写成最终事实。
7. P0 输出 Markdown，后续可扩展 Word / PDF。

## 6. P0 实现补充：Progress Note Artifact

P0 提供 `POST /api/cases/{case_id}/reports/progress-note`，将 `GET /api/cases/{case_id}/status` 中 deterministic 生成的 `progress_note_markdown` 保存为 Markdown artifact。

该 endpoint 不调用 MiniMax 或其他云端 LLM，返回当前运行时绝对路径、相对 `TRACEUSB_HOME` 的相对路径、SHA256 和审计信息。

## 7. P0 实现补充：Investigation Timeline

P0 提供只读 `GET /api/cases/{case_id}/timeline`，用于把 Evidence、Command、Audit 的系统时间戳和已显式解析的 Windows Event Log derived artifact 串成案件推进时间线。

Timeline 是最终报告草稿的前置能力。Record-level entries 继续来自 Evidence、Command 和 Audit；Event-Level Timeline Parser v1 起，Timeline 可合并 Windows Event Log derived artifact 中的 `windows_event` observation。Final Report Draft 可以展示这些 event-level Timeline entries，但必须保持 observation wording，不得把单条或多条事件自动写成攻击结论。

## 8. P0 实现补充：Final Report Draft v1

P0 提供 `POST /api/cases/{case_id}/reports/final-draft`，基于已落盘 case.db 和 derived Timeline artifacts deterministic 生成最终报告草稿 Markdown artifact。

该 endpoint 不调用 MiniMax 或其他云端 LLM，不新增事实判断，只把当前 Case Status、Investigation Timeline、Graph、Evidence、Command、Task、Blocker 与 Audit 中已有的信息按报告章节重排。若 Timeline 包含 `windows_event` observation，报告只按 observed / recorded 语气展示，不自动确认 brute force、compromise 或其他攻击结论。

报告保存到：

* `cases/<case_id>/reports/final-drafts/`

返回：

* `case_id`
* `markdown`
* `abs_path`
* `rel_path`
* `sha256`
* `audit.action_type = report.final_draft.saved`
* `audit.audit_id`

约束：

1. `Confirmed Facts` 章节必须由代码层过滤，只允许带 Evidence ID 的记录进入。
2. `Hypotheses`、ready / blocked Task、QuestionNode 和无 Evidence ID 的内容必须进入未确认或待验证章节。
3. 报告草稿必须声明 `DRAFT - 待人工复核`。
4. Evidence Appendix 只列 Evidence ID、source_type、文件名、SHA256 和相对路径，不内联原始日志或完整命令输出。
5. 该 endpoint 只写报告 artifact 和 `report.final_draft.saved` audit，不写 Graph / Task / Evidence / Command。

## 9. P0 实现补充：DOCX Final Report Export v1

P0 提供 `POST /api/cases/{case_id}/reports/final-draft/docx`，将 deterministic Final Report Draft 导出为 Word-compatible `.docx` artifact。

DOCX v1 使用 stdlib-only minimal OOXML writer，不引入 `python-docx`、`lxml`、LibreOffice、Pandoc 或 Office automation，降低便携 runtime 风险。

该 endpoint 不调用 MiniMax 或其他云端 LLM，不新增事实判断，不写 Graph / Task / Evidence / Command。DOCX 内容必须与 Markdown Final Report Draft 使用同一 report model，保留 Evidence ID、Evidence Appendix SHA256 和 Windows Event observation wording。

报告保存到：

* `cases/<case_id>/reports/final-drafts/`

返回：

* `case_id`
* `abs_path`
* `rel_path`
* `sha256`
* `size`
* `audit.action_type = report.final_draft_docx.saved`
* `audit.audit_id`

## 10. P0 实现补充：PDF Final Report Export v1

P0 提供 `POST /api/cases/{case_id}/reports/final-draft/pdf`，将 deterministic Final Report Draft 导出为 `.pdf` artifact。

PDF v1 使用 `reportlab>=5.0.0` 直接生成 PDF，不通过 DOCX 转换，不依赖 Office automation、LibreOffice、Pandoc、Playwright 或 WeasyPrint。PDF writer 注册 `STSong-Light` CID font 以支持中文 UI 文本渲染。

该 endpoint 不调用 MiniMax 或其他云端 LLM，不新增事实判断，不写 Graph / Task / Evidence / Command。PDF 内容必须与 Markdown / DOCX Final Report Draft 使用同一 report model，保留 Evidence ID、Evidence Appendix SHA256 和 Windows Event observation wording。

报告保存到：

* `cases/<case_id>/reports/final-drafts/`

返回：

* `case_id`
* `abs_path`
* `rel_path`
* `sha256`
* `size`
* `audit.action_type = report.final_draft_pdf.saved`
* `audit.audit_id`

PDF v1 只承诺语义可读、Evidence ID 可追溯和便携落盘，不承诺正式出版级封面、品牌模板、图表嵌入、书签、目录、页眉页脚或像素级排版。

## 11. P1 增量：Evidence-linked Response Guidance v1

Final Report 的 Markdown、DOCX、PDF 使用同一 `response_guidance` report model，新增
`Response Guidance / 处置建议` 章节。该章节只渲染当前 Case 已验证 Semantic Finding
投影出的 bounded advisory metadata：每项包含 Claim/Evidence refs、coverage limitations、
`advisory=true`、`confirmed_fact=false`、`executed=false` 和
`requires_operator_decision=true`。

不支持的 Finding 语义、hypothesis/legacy Claim、stale/tampered/cross-Case authority
只进入人工复核提示，不生成具体动作；空 Case 也保留明确的“暂无可由已确认 Semantic
Finding 生成的建议”提示。报告不得渲染命令、主机绝对路径、raw stdout/stderr、凭据，
也不得把建议解释为已隔离、封禁、终止、清除或案件结案。该章节不调用 LLM、不写
Case/Task/Command/Evidence/Audit。

## 11. P1 实现补充：Customer Request Pack v1

P1 提供 `POST /api/cases/{case_id}/reports/request-pack`，将当前 blocker / waiting Task deterministic 生成客户询问清单 Markdown 和 JSON artifact。

保存位置：

* `cases/<case_id>/reports/request-packs/`

返回：

* `case_id`
* `markdown`
* `pack`
* `md_abs_path` / `md_rel_path` / `md_sha256`
* `json_abs_path` / `json_rel_path` / `json_sha256`
* `audit.action_type = report.request_pack.saved`
* `audit.audit_id`

约束：

1. Request Pack 不调用 MiniMax 或其他 LLM。
2. 不发送邮件、IM、ticket，不跟踪客户回复。
3. 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
4. 每个 request item 必须包含 `source_ref`，并保持 `advisory=true`、`confirmed_fact=false`。
5. 该 artifact 是 blocker recovery 和 AI 上下文恢复资料，不是最终客户正式报告。
6. 不得返回或写入 `MiniMax_API_KEY` 明文。

## 12. P1 实现补充：Blocker Recovery Link Artifact

P1 提供 blocker recovery link JSON artifact，用于记录客户回复 Evidence 与 blocker Task / Request Pack item 的人工显式关联。

保存位置：

* `cases/<case_id>/recovery/blocker-links/`

该 artifact 不是客户正式报告，不调用 MiniMax，不新增事实判断，不自动恢复 Task，只提供 `resume_hint` 和可审计上下文。保存时写入 `blocker.recovery.linked` audit。

## 13. P1 实现补充：Case Evidence Bundle Export v1

P1 提供 `POST /api/cases/{case_id}/exports/bundle`，将当前案件已有 report artifacts、audit export artifacts、derived analysis artifacts、AI context、Request Pack 和 Blocker Recovery Link 聚合为案件级证据包。

保存位置：

* `cases/<case_id>/exports/bundles/<bundle_id>/`

返回：

* `case_id`
* `bundle_id`
* `manifest_json_abs_path` / `manifest_json_rel_path` / `manifest_json_sha256`
* `manifest_md_abs_path` / `manifest_md_rel_path` / `manifest_md_sha256`
* `zip_abs_path` / `zip_rel_path` / `zip_sha256`
* `included_file_count`
* `manifest_only_count`
* `audit.action_type = export.bundle.saved`

约束：

1. Bundle Export 不调用 MiniMax 或其他 LLM。
2. 不执行 PowerShell / cmd / Python 或任何主机命令。
3. 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
4. Raw Evidence 默认只进入 manifest，不复制进 ZIP。
5. 打包前执行 credential hygiene gate，禁止将 `config/`、`.env`、API key、token、password、private key 等系统凭据或配置误打进证据包。
6. Initial Full-Access Prototype 仍不做默认脱敏；hygiene gate 只防止交付包误纳入系统凭据。

## 14. P1 实现补充：Investigation Review Export v1

P1 提供 `POST /api/cases/{case_id}/reports/review`，将当前案件已有 Graph、Timeline、Traceability 相关读模型、Evidence、Task、Command、Audit 和 case-local artifacts 聚合成 deterministic investigation review artifact。

保存位置：

* `cases/<case_id>/reports/reviews/`

输出：

* JSON：机器可读复盘数据；
* Markdown：人可读调查复盘；
* SHA256、当前运行时绝对路径和相对 `TRACEUSB_HOME` 路径；
* `audit.action_type = report.review.saved`。

Review 内容包括：

* `trace_paths`：从已有 Graph edge deterministic 聚合的 trace path data；
* `timeline_highlights`：从 Investigation Timeline 中提取的 bounded highlights；
* `confirmed_facts`：只包含带 Evidence ID 的事实；
* `hypotheses`：Graph hypothesis / question、无 Evidence ID edge、open blocker / task 和 advisory finding；
* `artifact_refs`：Final Report、Progress Note、Request Pack、AI Context、Blocker Recovery、derived analysis 和 Evidence Bundle manifest 等 case-local artifact metadata。

约束：

1. Investigation Review 不调用 MiniMax 或其他 LLM。
2. 不执行 PowerShell / cmd / Python 或任何主机命令。
3. 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
4. v1 明确不做 graph image rendering、browser capture、Playwright、canvas screenshot 或 report visual export。
5. Confirmed Facts 必须 Evidence ID backed；Hypotheses / blockers / advisory findings 必须保持 `confirmed_fact=false`。
6. Review artifact 不默认脱敏普通证据内容，但不得读取或写入 `MiniMax_API_KEY`、`.env`、`config/local.env` 或 credential-looking assignment。

## 15. P1 实现补充：Advanced Report Template / Polish v1

P1 提供 deterministic Final Report Draft `full` / `brief` variants。该能力增强 report metadata、front matter、Executive Summary、Evidence Appendix 和 Markdown / DOCX / PDF 表格可读性。

接口：

* `POST /api/cases/{case_id}/reports/final-draft?variant=full|brief`
* `POST /api/cases/{case_id}/reports/final-draft/docx?variant=full|brief`
* `POST /api/cases/{case_id}/reports/final-draft/pdf?variant=full|brief`

返回增强字段：

* `schema_version = traceusb.final_report.v2`
* `report_id = RPT-...`
* `variant = full | brief`
* `side_effects`

约束：

1. 不调用 MiniMax 或其他 LLM。
2. 不执行命令。
3. 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
4. 不生成 graph image、browser capture、Playwright screenshot、logo、封面美术或出版级模板。
5. Confirmed Facts 必须 Evidence ID backed。
6. `brief` / `full` 是固定 deterministic variants，不是用户自定义模板引擎。
7. Markdown / DOCX / PDF 继续来自同一个 report model。

## 16. Codex Runtime verified Claim → Report adapter

Runtime migration 的报告入口只接受 `VerifiedClaimProjection`，并必须在每次渲染时经 `report_confirmed_inputs()` 重新验证 durable ToolCall、ToolOutcome、Claim projection、Evidence Gate 和 `agent.claim.proposed` Audit authority chain。

Final Report API 未显式传入 Claim 列表时，必须从当前 Case 的 durable ToolCalls 自动发现全部有效 confirmed Claims；调用方不能依靠前端 narrative 注入 confirmed section。

约束：

1. raw `ClaimProjection`、Agent narrative、advisory / hypothesis、伪造 wrapper 和 cross-Case / cross-Run / cross-`TRACEUSB_HOME` Claim 不得进入 `Confirmed Facts`。
2. Evidence 或 Audit 在 Claim 接受后被删除、替换或篡改时，旧 wrapper 必须立即失效。
3. accepted confirmed Claim 以 Claim ID、原文、Evidence IDs 和 Audit ID 写入 Markdown / DOCX / PDF 共用 report model。
4. Claim 输入按 Claim ID deterministic 排序并去重；冲突 Claim ID fail closed。
5. 该 adapter 只读，不自动把 Agent narrative 升级为事实，不写 Graph / Task / Evidence / Command。

## 17. Runtime Case Evidence Bundle delivery Tool v1

`case_evidence_bundle_generate` 让 AI 主控在调查交付阶段直接生成 current Case 的 deterministic Evidence Bundle snapshot。它复用第 13 节 exporter，不新增第二套报告或打包实现。

成功 ToolOutcome：

* `content_type = case_evidence_bundle`
* `schema_version = traceusb.case_evidence_bundle.v1`
* server-issued `bundle_id`
* exact 3 ArtifactRefs：manifest JSON、manifest Markdown、ZIP
* `evidence_refs = []`
* 既有 `export.bundle.saved` Audit ref
* `confirmed_fact = false`

`evidence_refs=[]` 表示本 Tool 不创建或重新声明 Evidence authority；Raw Evidence ID、source_type、filename、path、size 与 SHA256 仍保留在 manifest artifact。新 ToolCall 创建新 snapshot，completed exact replay 返回 original，不重复写文件或 Audit。

## 18. Case Evidence Bundle History Inspector v1

Bundle History 是既有 Evidence Bundle 交付 artifact 的只读 inspector，不是第二套 exporter。它通过：

* `GET /api/cases/{case_id}/exports/bundles`
* `GET /api/cases/{case_id}/exports/bundles/{bundle_id}/download`

发现追加式 snapshots，并提供 `manifest_json / manifest_md / zip` 下载。List 使用 `traceusb.case_evidence_bundle.list.v1`，只返回 portable relative paths、hash authority metadata、counts、status 与 warnings；不内联 manifest items 或 Raw Evidence 内容。

`ready` 需要 manifest identity、固定 artifact paths、counts 与唯一 `export.bundle.saved` Audit metadata 一致；它不表示 list 已重新散列 ZIP。所有正式下载必须在响应前重新计算当前 artifact SHA256，并与 Audit expected hash exact match。损坏或缺失 snapshot 只降级该 item；正式下载 fail closed，diagnostic manifest preview 仍可经既有 Artifact Viewer 单独检查。

History read 不写文件或 case.db，不新增 Audit，不调用 MiniMax，不执行 Command；它自身不改变 model-visible Tool boundary。该切片完成时边界为exact 18 tools，后续七个typed analyzer将边界增至exact 25，Customer-authorized MiniMax Evidence Egress将边界增至exact 26，Runtime Final Report Export将边界增至exact 27，Runtime Evidence Timeline Read将边界增至exact 28，Runtime Evidence Traceability Read增至exact 29，Runtime Native EVTX Parse增至exact 30，Runtime Customer Request Pack Generate增至exact 31，Runtime IOC Candidate Promotion再将当前正式边界增至exact 32。

## 19. Runtime Final Report Export Tool v1

`final_report_export`让AI主控在交付阶段直接生成current Case的deterministic
DOCX或PDF Final Report artifact。输入只允许：

* `variant = full | brief`
* `format = docx | pdf`

Tool复用既有`save_final_report_draft_docx_artifact()`与
`save_final_report_draft_pdf_artifact()`，不新增第二套report model、writer或
HTTP endpoint。成功只返回exact一个report ArtifactRef、既有report Audit ref和
bounded metadata；`evidence_refs=[]`表示本Tool不创建或重新声明Evidence authority。

Confirmed Facts仍必须在每次渲染时通过verified Claim → Report adapter重新验证。
Tool不调用LLM、不执行Command、不写Graph/Task/Evidence/Command/Claim/confirmed
fact。completed replay不得重复生成文件或Audit；post-write completion uncertainty
使用`outcome_unknown`并禁止自动重试。完整契约见
`40_RUNTIME_FINAL_REPORT_EXPORT_TOOL_V1.md`。

---
