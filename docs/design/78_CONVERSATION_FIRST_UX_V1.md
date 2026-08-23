# TraceUSB Conversation-first UX v1

状态：`implemented — Phase 1 + P1 remediation`

## 1. 背景

`frontend-ux-refactor-v1` 已经把 TraceUSB 收敛为单 active workspace，但默认 Console 仍同时呈现较多工程化入口。现场应急人员或经验不足的技术工程师应像使用 ChatGPT 一样先描述目标，由 Agent 规划调查、调用工具并解释结果，而不是先学习 Evidence、Graph、NAT、Command、Report 等页面。

## 2. 本切片目标

* 默认入口是单列对话工作区：案件上下文、自然语言消息、AI 进度/结果、附件上传和发送。
* Action Rail 不再占据首屏，移入显式打开的待处理/详情 Drawer；等待操作员处理的 approval、confirmation 保持可见且可操作。
* 高级 workspace 导航从常驻侧栏移入 `AppLayout` 的 Advanced Workbench Drawer；它只负责调用 `openWorkspace()`，不在 Drawer 中重复挂载页面。
* Tool、Run、Evidence 和审计元数据在对话回复中默认折叠，Evidence refs 仍可展开追溯。
* 保留现有后端 API、Runtime Registry exact 42、Evidence Gate、Claim/Dossier/Report/Handoff authority、Audit、Case 隔离与 Full-Access Prototype 行为。

## 3. 信息架构

```text
默认：AI 对话
  ├─ compact Case bar + 待处理数量
  ├─ 单列 assistant/user conversation
  ├─ 添加材料 + Composer
  └─ 回复内：人类可读摘要，调查细节原生 details 折叠

按需：待处理/详情 Drawer
  ├─ Approval / Confirmation
  ├─ staged Attachment 状态
  ├─ Turn history / Run recovery
  ├─ Handoff / Cloud Evidence egress
  └─ 取消、重试、人工决策

按需：Advanced Workbench Drawer
  └─ 现有 workspace launcher；主区任何时候仍只 mount 一个 workspace
```

Drawer 是渐进披露而不是权限边界。`prototype_full_access` 的能力保持可达，审批、确认和 Evidence 语义不改变。

### 3.1 2026-08-23 Attachment Intake follow-up

默认对话入口现已实现 ChatGPT-like 材料接入：paste screenshot/file、Drag & Drop、multi-file picker、
bounded upload queue、ZIP intent 与双语恢复反馈。成功文件显示为用户可理解的 Case 材料状态，而不是
直接暴露 `staged` 枚举；内部仍保留 opaque handle、SHA256、Audit、Evidence import 与 Case fencing。
文件上传本身不启动 Agent Run，也不把 bytes 直接发送给 MiniMax。

## 4. 采用的取舍

* 采用“单对话页 + 按需 Drawer”，不新增 Conversation/Workbench 双模式，避免增加模式选择。
* 不在本切片把 supporting inspectors 改为 Drawer 或懒加载，保持既有 fetch 生命周期；它们仍是 Console 底部的原生 `<details>`。
* 不简化 First-Run 授权表单；授权和环境检查是安全/案件入口，后续另立切片。
* 不拆分 5700+ 行的 Console 文件；先用布局重排和渐进披露降低回归面。
* 待处理计数只统计 pending Action Approval 与 pending Confirmation；附件、历史、Handoff 和 Egress 不伪装成审批待办。

## 5. Claude 最终审查与修复

2026-08-05 的最终只读审查记录见
`logs/claude_reviews/20260805-conversation-first-ux-final-review.md`。审查结论为
`CONDITIONAL PASS`，指出两个直接影响新手“按 AI 下一步推进”的 P1：

* `blockers` 与 `next_suggestions` 不应藏在技术详情折叠面内；现已移动到 assistant 摘要后，
  仅在有内容时显示，按钮可直接把建议填入 Composer。
* 空对话必须提供 starter prompts；现已接入三条双语示例问题，点击即填入 Composer，仍由
  操作员决定是否发送。

同时完成低风险体验修正：单一 Header 详情入口、Enter 发送 / Shift+Enter 换行（中文输入法
组合态不误发送）、移动端 Drawer 宽度约束、pending Alert 使用完整标题。技术 metadata、
Plan、Tool Calls、Evidence、Artifacts 仍默认折叠；Confirmation 仍会自动展开。

Claude 复审后应继续核对 starter prompts、guidance 可见性、双语和 Drawer 行为；不得把这些
展示层调整解释为新的权限或审批边界。

## 6. 验收

* 完成 bootstrap 后默认可见的操作入口不超过对话、待处理/详情、高级工作台和语言/案件上下文。
* 1366×768 首屏显示单列对话和 Composer，不显示双列 Action Rail。
* 上传入口位于 Composer；`staged`、`importing`、`imported`、`outcome_unknown` 语义保留。
* pending approval/confirmation 不自动弹窗、不因折叠丢失；Drawer 与回复内均可到达。
* Advanced Drawer 只通过 `openWorkspace()` 切换 active workspace；不重复挂载旧页面。
* zh-CN 默认、en-US 切换及 390×844 无横向溢出；Drawer 可通过键盘/ESC 关闭。
* 运行现有 UI-state、Vite build/bundle、compileall、docs governance、portable synthetic 和 Browser QA；不宣称 live MiniMax、真实物理主机或 public binary。

## 7. 后续明确延期

后续延期：First-Run 简化、对话历史多轮气泡化、Tool/Evidence 视觉组件拆分、URL/history、完整 Phase 3/4 视觉系统和真实现场一分钟态势人工验收。
