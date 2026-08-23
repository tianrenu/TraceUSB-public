# Beginner Guided Investigation Start v1

<!-- traceusb:beginner_guided_start objective_handoff=durable no_auto_send=true -->

## 1. 触发证据

2026-08-24 在 repository-owned synthetic `TRACEUSB_HOME` 中按完全不懂溯源的操作员路径执行真实 Browser
审计，发现两个直接阻断首次成功体验的问题：

1. First-Run 已保存调查目标并承诺预填 Console，但 Console mount 时先写入
   `pendingInvestigationObjective`，随后 Case 初始化 effect 又用空 process-local draft 覆盖；同时
   `objectivePrefillCaseRef` 已把该 Case 标为处理完成，durable bootstrap fallback 不再恢复目标。
2. 空对话只提供异常外联、PCAP 和主机取证包模板，假设操作员已经理解材料类型；sticky Composer 还会覆盖
   empty-state 下半部分，使完整起步提示无法在正常桌面视口中连续阅读。

修复前 Browser 观测：已保存的中文目标进入 Console 后 `Composer value=""`。这不是模型质量问题，而是
确定性的前端 effect ordering 缺陷。

## 2. 目标与非目标

### 目标

- First-Run 调查目标必须精确进入同 Case Composer，不自动发送。
- 已有 process-local Case draft 优先，不能被 bootstrap objective 覆盖。
- 无历史 Turn 时，默认面用三步人话引导完成“描述问题 → 添加手头材料 → 发送并跟随下一步”。
- 不认识 PCAP/EVTX/取证包的操作员也能从告警、截图、疑似账号失陷或电脑异常开始。
- 空对话时 Composer 不覆盖起步面板；已有对话后恢复既有 sticky Composer 行为。

### 非目标

- 不新增 wizard engine、workflow state、API、DB schema 或 Runtime Tool。
- 不自动发送 Agent Turn、执行命令、上传文件、创建 Evidence/Task/Claim 或确认事件事实。
- 不把 staged attachment 数量解释为 Evidence 数量或完整 Case material total。
- 不调用 MiniMax、Claude Code 或其他外部模型完成本地 UX 引导。

## 3. Objective continuity

Console objective prefill 必须先等待 current-Case Run History 初始化，再按以下顺序处理：

1. `ComposerDraftStore` 中已有当前 Case draft：保留用户草稿。
2. First-Run 传入 `pendingInvestigationObjective` 且输入为空：写入 Composer，然后清除 pending handoff。
3. 没有有效历史 Run、没有 draft/pending 时：从 current-Case completed bootstrap authority恢复 objective。
4. 已有有效 Run 或当前输入非空：不覆盖。

history read failure 仍保持既有 degraded/empty-context 恢复边界；pending handoff 只改变可编辑 Composer 文本，
不创建 Run。pending objective 使用 `{ caseId, objective }` 并在写入、消费与清除时重复校验 current Case；
First-Run bootstrap 提交期间禁用 Case 切换入口，晚到响应不能进入另一个 Case。Case identity 继续由
`CaseContext` 与现有 generation guards 约束。

## 4. 三步调查起步面板

空对话使用 lazy-loaded `BeginnerInvestigationStart`：

- 第一步展示 current-Case durable bootstrap objective，而不是从可编辑 input 反推 authority；
- 第二步综合 Mission Evidence count、同 Case 可用 attachment 与本次消息材料；loading/error、cross-Case、
  `outcome_unknown`、`invalid` 与 mixed concern 均不得伪装成绿色 ready；
- 没有材料时明确标为“可选”，操作员可以先发送事件描述，之后再补截图、日志或文件；
- 第三步解释发送后 AI 会规划、调用工具和解释结果；
- 三个普通语言模板覆盖“只有告警/截图”“疑似账号失陷”“电脑异常或异常外联”；
- 模板和“使用调查目标”只填入 Composer，不触发 `submit()`；移动端回填后把焦点和视口带回 Composer，
  并尊重 `prefers-reduced-motion`；
- 三步使用有序列表、`aria-current=step` 与可读的 ready/optional 状态；
- 始终显示 `advisory / not confirmed` 与 Evidence Gate 边界。

只有 current-Case History authority 完整、无有效 Turn、无 active/`outcome_unknown`/invalid Run 时才显示起步面板。
history read error 或 degraded authority 不得被解释为“第一次调查”。符合该条件时 Composer 使用 normal flow 而不是
sticky，避免遮挡起步面板；存在历史 Turn 或未解决 Run 时不改变既有 conversation-first 布局。

## 5. 双语、响应式与构建边界

- 全部用户文案复用 typed `zh-CN/en-US` catalog；用户填写的原始目标不随 locale 翻译或改写。
- 桌面三列步骤与模板在 `390px` 视口降为单列，页面不得水平溢出。
- 起步面板独立 lazy chunk，不能继续挤压已接近上限的 Console 主 chunk；500,000-byte bundle Gate 不放宽。

## 6. 验收证据

- First-Run direct handoff：exact marker objective 进入 Composer 和面板，Run total保持0，未自动发送。
- refresh fallback：completed bootstrap objective可恢复，未覆盖已有 draft。
- prompt click：只替换 Composer，Run total仍为0。
- `zh-CN/en-US`、`1280×720`、`390×844`、no horizontal overflow、empty Composer non-sticky。
- fresh final Browser tab console error/warning=`0/0`；不调用 provider、不执行命令、不上传文件。
- UI-state=`171 passed`、case-fencing=`4 passed`、TypeScript/Vite build与bundle Gate通过；Console=
  `497372 bytes`、largest vendor=`498237 bytes`、Beginner lazy chunk=`3933 bytes`。
- Backend bootstrap/Mission/staged attachment/Run focused regression=`43 passed / 1 warning`；compileall、docs governance
  与 `git diff --check` 通过。

ignored local Browser evidence：
- initial defect/remediation=`logs/browser_qa/beginner-first-use-20260824-010747/browser-qa.json`；
- final current-tree=`logs/browser_qa/beginner-hardening-final-20260824-022719/browser-qa.json`。

## 7. 后续 UX 入口

本切片只关闭首次目标交接和空态起步缺陷，不代表“完全不懂溯源也能完成所有调查”已经验证。Browser/代码
审计后的下一优先级为：

1. 把既有 Mission 的 current phase / single next action做成默认可见的人话步骤条；
2. 为 history/provider/authority failure提供普通语言摘要与安全恢复 CTA，技术错误默认折叠；
3. 对 `prototype_full_access`、Evidence、Claim、Artifact、Run等术语继续渐进披露。
