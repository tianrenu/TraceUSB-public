# Conversation Surface v2

## 1. 目标

TraceUSB 的默认入口必须让现场新手只理解一件事：**描述目标、添加材料，然后与 AI 对话推进调查**。默认页面不要求操作员先理解 Run、Graph、Evidence、Report 或多个工作区。

本切片是在 `78_CONVERSATION_FIRST_UX_V1.md` 之上的展示层收敛，不改变调查内核。

## 2. 默认用户路径

```text
紧凑全局栏（TraceUSB / 当前 Case / Evidence Gate / 当前动作策略）
        ↓
空态 starter prompts 或对话消息
        ↓
必要时显示 pending / blocker / next suggestion / Evidence 摘要
        ↓
Composer（输入 + 添加材料 + 发送）
        ↓
需要深度核验时打开 Investigation Details
        ↓
需要其他工作面时打开 Advanced Workbench
```

默认面不显示长篇产品说明、Run Stream 工程标题、Case Situation 六格导航或六个 supporting inspector。

## 3. 保留与延迟披露

### 默认保留

* 当前 Case、Evidence Gate、action policy profile 和单一“待处理/调查详情”入口；
* starter prompts；
* 用户消息与 TraceUSB assistant 消息的对话气泡；
* assistant 的 Evidence 数量、调查步骤摘要、blocker 和 next suggestion；
* pending approval/confirmation 的非模态 inline Alert；
* attachment 的用户态“已添加 / 正在转为 Evidence / Evidence ready / 需核对 / 不可用”；内部仍精确映射
  `staged | importing | imported | outcome_unknown | invalid`。

### Investigation Details Drawer

既有 Drawer 继续作为唯一详情入口。Action Rail、Mission、Findings、Dossier、Review、Response Guidance、Final Report、Handoff 和 Cloud Evidence Egress 均可在其中按需查看；不新增第二套 authority 或重复挂载 workspace。Drawer 内保留既有 Case generation guard、Evidence Gate、Audit 和确认/审批语义。

### Advanced Workbench Drawer

继续只调用 `openWorkspace()` 切换既有 workspace，主区任意时刻只挂载一个 workspace。

## 4. 非目标

* 不实现完整 ChatGPT 多轮历史气泡时间线；当前仍展示 selected/latest durable Turn；
* 不拆分 `AIInvestigationConsole.tsx`；后续单独进行纯展示组件抽取；
* 不改变 Backend、Runtime Registry exact 42、Tool、Evidence Gate、Claim/Dossier、Audit、Command 或 Full-Access Prototype；
* 不实现 URL/router/history、First-Run 重构或 live provider / 外部主机验证。

2026-08-23 follow-up 只把附件 queue/ZIP intent 抽成小型 presentation component，并将材料控件与仅在
详情 Drawer 使用的 Cloud Evidence panel 按需加载以维持 500,000-byte bundle gate；这不构成 Backend、
Runtime 或 authority 重构，也不改变本节其余非目标。

## 5. 验收

* 空态首屏只需要理解 TraceUSB、当前 Case、输入框、添加材料和 starter prompts；
* 有 Turn 时默认面只显示用户消息、assistant 摘要、必要信号和 Composer；
* pending、blocker、outcome_unknown、degraded 不因抽屉或折叠而失去可见/可达路径；
* 详情和高级工作台仍可通过键盘、ESC 和按钮打开/关闭；
* zh-CN 默认、en-US 完整；390px、1366px、1440px 无横向溢出；
* UI-state、Vite/build/bundle、compileall、docs governance、`git diff --check` 和真实浏览器 QA 全部通过。

## 6. 产品语义边界

渐进披露只是认知负荷优化，不是权限控制。AI 仍按既有 Full-Access Prototype 运行；确认、审批、Evidence ID authority 和所有审计记录保持原有实现。
