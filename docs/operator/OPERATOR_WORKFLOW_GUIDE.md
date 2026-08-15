# TraceUSB 操作员工作流指南

本文档用于把 TraceUSB 已实现能力串成现场操作顺序，帮助操作员和后续 Codex 明确“先做什么、下一步看哪里、遇到 blocker 怎么继续”。它不是验收矩阵；已实现能力和证据仍以 `docs/design/22_P0_STATUS_MATRIX.md` 为准。

## 1. 当前适用阶段

TraceUSB 当前是 P1 feature-rich release-candidate。已具备本机 tests / build / portable smoke / relocation smoke / simulated media verification 证据，但真实 SSD / 跨主机 handoff evidence 仍需操作员在真实移动硬盘和目标 Windows 主机上执行并保存输出。

## 2. First-Run Readiness

首次运行 release 包后，先进入 Settings 检查：

* `TRACEUSB_HOME` 是否为当前移动硬盘上的 TraceUSB 根目录。
* `cases_root` 是否为当前 `TRACEUSB_HOME/cases`。
* Runtime 是否为 embedded Python。
* Package Manifest 是否 verified。
* `config` 是否只包含允许的本地配置文件。
* MiniMax 只显示 configured / not configured，不能显示 API Key 明文。
* 当前是否管理员权限；普通权限不阻断，但 Windows triage 和命令执行能力可能受限。
* `Operator Guidance` 是否给出下一步处理建议，包括 Package Manifest、embedded runtime、config hygiene、MiniMax 配置、管理员权限、真实 SSD handoff evidence 和下一步 Notebook workflow。

真实交接验证仍按 `docs/operator/TRACEUSB_RELEASE_HANDOFF.md` 执行；逐项现场 evidence 保存要求见 `docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md`。

## 3. 案件启动

1. 在 Case 页面创建或选择 Active Case。
2. 导入内置 scenario 或真实客户资料。
3. 在 Case Status 和 Investigation Notebook 中确认 Evidence / Task / Command / IOC / Graph / Audit 计数。
4. 如果使用内置复杂样例，优先运行 Scenario Validation Workbench，确认 golden assertions 没有污染 Active Case。

## 4. Evidence 导入与归一化

推荐顺序：

1. 用 Log Import / Browser Upload / ZIP Bundle Import 导入原始日志或客户资料。
2. 对 CSV Evidence 使用 Header Assist 或 Built-in Generic Template 预填 mapping。
3. 运行 Field Mapping Preview，检查 missing fields、Transform Preview Diff 和 warnings。
4. 人工确认后 Apply Mapping，生成 Derived normalized CSV 和 Mapping Profile。
5. 通过 Evidence Search 或 Artifact Viewer 查看原始 Evidence，确认 Evidence ID、SHA256 和路径。

边界：

* Header Assist 和 Mapping Wizard 是 deterministic 辅助，不代表 vendor-certified support。
* 导入、mapping 和 preview 不自动写 Graph / Task / confirmed fact。
* 原始 Evidence 不默认脱敏，但不得显示或记录 MiniMax API Key。

## 5. 初步分析与图谱推进

推荐顺序：

1. 对 firewall / NAT / DHCP Evidence 运行 NAT Trace preview。
2. 只有高可信唯一匹配时才写入 Graph；多候选或缺资料时保持 blocker / `waiting_customer`。
3. 对 Windows Quick Triage Evidence 运行 Triage Correlation 和 Persistence Analysis。
4. 对 Web / Auth Evidence 运行 Web Log Analysis Preview，必要时再 Commit derived artifact。
5. 对 Linux Evidence 运行 Linux Quick Triage Analysis Preview，必要时再 Commit derived artifact。
6. 通过 Traceability Drawer 回看每个 edge / finding / hypothesis 的 Evidence ID 和 artifact。

边界：

* Deterministic confirmed fact 必须有 Evidence ID。
* `advisory / not confirmed`、heuristic finding、AI rationale 和 blocker context 不能被写成 confirmed fact。
* Linux Quick Triage 当前是 offline parser，不是 SSH / live collector。

## 6. AI Direct Command 与 AI Context

AI Direct Command 用于在授权 Windows 主机上直接生成并执行命令。当前 Initial Full-Access Prototype 不做命令白名单、审批 gate 或默认脱敏。

操作建议：

1. 在 Command Center 明确目标 objective。
2. 如需上下文，显式启用 Evidence Pack context，并填写 query。
3. 执行 Agent Loop 后查看每一步 command、stdout / stderr snippet、exit code、Evidence ID 和完整输出路径。
4. 查看 Context / Review Workbench 中的 `context_id`、artifact rel path、SHA256 和 `ai.context.saved` audit。
5. 把 AI rationale / next_steps 视为 advisory，回到 Evidence / Command artifact 验证事实。

## 7. Blocker 与客户补充资料

当任务进入 `waiting_customer`、`waiting_authorization` 或 `blocked`：

1. 在 Task Board 或 Investigation Notebook 查看 blocker reason。
2. 在 Customer Request Pack 面板生成客户询问清单。
3. 客户回复后，通过 Log Import / Browser Upload / Paste 导入为 Evidence。
4. 在 Blocker Recovery 面板把 reply Evidence 关联到 blocker Task。
5. 人工确认后，通过现有 Task transition 恢复任务。

边界：

* Request Pack 是 advisory，不发送邮件、不跟踪客户回复。
* Blocker Recovery Link 是 advisory，不自动恢复 Task，不写 confirmed fact。

## 8. 复盘、报告与归档

推荐顺序：

1. 在 Investigation Notebook 查看 Current State、Timeline Highlights、Recent AI Context、Evidence & Commands 和 Advisory Task Drafts。
2. 生成 Investigation Review Export，用于内部复盘和 trace path 检查。
3. 生成 Final Report Draft，选择 `full` 或 `brief` variant。
4. 导出 DOCX / PDF 后检查 `DRAFT - 待人工复核`、Evidence ID 引用和 SHA256。
5. 生成 Case Evidence Bundle 或 Case Archive。
6. 在 Case Archive / Restore 面板查看 Archive 历史和 manifest，必要时下载 ZIP。

边界：

* Investigation Review 不是最终客户正式报告。
* Final Report Draft 不调用 LLM，不生成 graph image，不代表人工复核完成。
* Case Archive Restore 只恢复到当前 `TRACEUSB_HOME/cases`，目标 case 已存在时拒绝覆盖。

## 9. Notebook Workflow Guidance 与 Operator Checklist

Investigation Notebook 顶部现在提供两个只读工作流面板：

* `Workflow Guidance`：回答当前 phase、下一步建议、blocker 输入需求和相关 Task / Evidence / AI Context。
* `Operator Workflow Checklist`：把现场流程拆成 `done / active / pending / manual_check` 阶段，覆盖 First-Run Readiness、Case、Evidence、Analysis、Task / Blocker、AI Context、Review、Final Report 和 Archive / Handoff，并为每个阶段提供 `打开工作台` 导航按钮。

Checklist stage 顺序必须与 Notebook 后端返回的 `operator_checklist.stages[]` 保持一致：

<!-- traceusb:operator_checklist_order start -->
| 顺序 | stage_id | Operator Guide section |
|---|---|---|
| 1 | first_run_readiness | First-Run Readiness |
| 2 | case_started | 案件启动 |
| 3 | evidence_intake | Evidence 导入与归一化 |
| 4 | analysis_traceability | 初步分析与图谱推进 |
| 5 | task_and_blocker_control | Blocker 与客户补充资料 |
| 6 | customer_request_and_blocker_recovery | Blocker 与客户补充资料 |
| 7 | ai_context_and_command_review | AI Direct Command 与 AI Context |
| 8 | investigation_review | 复盘、报告与归档 |
| 9 | final_report_draft | 复盘、报告与归档 |
| 10 | archive_handoff | 复盘、报告与归档 |
<!-- traceusb:operator_checklist_order end -->

使用建议：

1. 先看 `Operator Workflow Checklist`，确认哪个阶段是 `active` 或 `manual_check`。
2. 对 `manual_check` 的 First-Run Readiness，仍要进入 Settings 手动确认，不要把 Notebook 当作系统 readiness 证明。
3. 使用 Checklist stage 的 `打开工作台` 按钮跳到 Settings、Log Import、Graph、Command 或 Notebook 内相关 panel。
4. 再看 `Workflow Guidance` 的 recommended next actions，决定下一步是导入 Evidence、推进 Task、生成 Request Pack、复核 AI Context，还是生成 Review / Report / Archive。
5. 所有 checklist 和 guidance 内容都只能作为 advisory；confirmed fact 仍必须回到 Evidence ID、Command artifact、Graph traceability 或报告 artifact 验证。

边界：

* 两个面板都不调用 LLM、不执行命令、不写 case.db、不写 audit。
* 不自动创建 Task、不自动恢复 blocker、不自动生成报告或归档。
* 不替代真实 SSD / 跨主机 handoff verification。
