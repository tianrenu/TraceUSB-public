# Investigation Next Step Strip v1

<!-- traceusb:investigation_next_step_strip deterministic=true no_auto_action=true -->

## 1. 触发证据

Beginner Guided Investigation Start v1 解决了首次目标交接和空对话起步，但真实 Browser 路径仍有一个连续使用缺口：
Composer 上方只显示内部 Action Policy 和“调查详情”，当前 Mission phase、唯一下一步、未解决 Run、authority
failure、blocker 或待人工决定默认不可见。新手必须打开 Drawer 并理解 Run/Evidence 等术语，才能判断接下来做什么。

## 2. 目标

在 Console toolbar 与 Composer 之间始终显示一个紧凑、普通语言、双语的只读步骤条：

- 只显示 current phase、一个下一步说明和最多一个 CTA；
- 同时覆盖首次调查、已有 Evidence、active/unknown Run、待确认、blocker、交付和读取失败；
- `outcome_unknown`、invalid/degraded/cross-Case authority 一律 review-first；
- CTA 只允许 refresh read projections、打开既有详情/Run、打开 file picker 或聚焦 Composer；
- 不自动发送、不执行 Command、不创建 Run/Task/Evidence/Claim/Report，不调用 LLM。

## 3. Authority 与优先级

纯函数 `deriveInvestigationNextStep()` 按 first-match-wins 消费现有 Mission、Run History、active Run、attachments
与 Confirmation/Approval 状态，不新增 fetch 或持久化 authority。优先级：

1. Case identity mismatch；
2. loading / snapshot refresh；
3. projection error/null；
4. degraded/invalid authority；
5. `outcome_unknown`；
6. pending operator decision；
7. current-Case active Run；
8. client material intake 或 server-side importing；
9. blocker；
10. imported attachment与Mission Evidence count漂移；
11. staged material；
12. no Evidence；
13. Evidence存在但无Run；
14. delivery；
15. 其他 Mission continuation。

Mission、History、active Run 与每个 attachment 必须匹配 current Case。History error/degraded不能解释为`total=0`；
staged/importing不能解释为Evidence；bounded attachment/Run列表不能写成完整Case total。

## 4. CTA 边界

允许：

- `refresh`：重新读取已有 Mission/History/Attachments；
- `open_details`：打开现有 Investigation details Drawer；
- `open_run`：只打开 current-Case fenced Run；
- `add_materials`：打开现有 file picker；
- `focus_composer`：只聚焦/滚动，不覆盖草稿、不调用 `submit()`。

所有 CTA 在执行前再次检查 captured Case 与 active Case。未知 Mission action统一打开详情，不猜测自动动作。

## 5. UI 与验收

- phase与下一步使用 typed `zh-CN/en-US` catalog；不直接展示后端中文 action title；
- strip默认可见，位于 toolbar 后、Composer 前，不放在`<details>`或empty timeline中；
- `1280×720`与`390×844`无横向溢出，长文本可换行；
- 每个状态最多一个按钮，loading无按钮；
- pure projector表驱动覆盖Case mismatch、error/degraded、unknown、decision、active Run、materials、blocker、delivery；
- UI-state、case-fencing、build、bundle、Mission/Run/attachment回归、compileall、docs governance、diff check与Browser QA通过。

## 6. 非目标

不新增第43个 Runtime Tool、API、DB、workflow state、readiness调用、自动retry、审批Gate、Notebook重构或术语
全面重命名。本步骤条是workflow advisory，不是Evidence、Claim、confirmed fact或调查完成证明。

## 7. 实现与验收结果

实现采用纯projector与直接挂载的轻量view。最终审计关闭了terminal active Run的
`outcome_unknown/interrupted/invalid`、delivery提前掩盖材料/Evidence漂移、History nested Run/poll/decision与chat
response消费前Case fencing、决定完成后Mission pending count滞留，以及旧Case和同Case旧读取污染新authority。
五类read projection分别维护latest-read epoch；延迟aggregate error与loading finalizer必须通过exact
Case/lifecycle/read fence，resolve mutation失效旧list read后显式接管loading。CSS使用同等specificity固定
toolbar/strip/Composer/workbench为`1/2/3/4`，不依赖DOM source顺序假设。

本地current-tree Gate：frontend UI-state=`173 passed`、case-fencing=`6 passed`、TypeScript/Vite build与bundle
Gate通过，Console=`495901 bytes`、largest vendor=`498237 bytes`；backend Case bootstrap/Mission/staged
attachment/Agent Run直接回归=`43 passed / 1 warning`。within-slice full-flow Browser覆盖staged material→focus-only、
不改draft、不自动发送与Run total=`0→0`；最终current-tree Browser覆盖en-US/zh-CN、1280×720/390×844、
single CTA、computed相邻顺序、gap=`16/12px`、无横向溢出与console=`0 error / 0 warning`。compileall、docs
governance与diff check通过；Active Case保持`CASE-20260824-BEGINNER-HARDEN`，case count=`1`且无临时QA Case。
ignored local evidence：full-flow=`build/browser-qa/investigation-next-step-strip-final-20260824-031228/browser-qa.json`；
current-tree=`build/browser-qa/investigation-next-step-strip-current-final-20260823T195450Z/browser-qa.json`。

本结果不包含provider调用、Command执行、真实客户Evidence、physical cross-host、code signing、public binary、
remote CI、push、merge或release acceptance。
