# Beginner Recovery and Trust Language v1

<!-- traceusb:beginner_recovery read_only=true progressive_disclosure=true no_auto_action=true -->

## 1. 触发证据

2026-08-24 在 repository-owned synthetic `TRACEUSB_HOME` 上执行真实 Browser 审计，确认下一步步骤条虽然已经
人话化，但新手默认首屏仍连续显示 `prototype_full_access`、`Evidence Gate`、`DURABLE CONVERSATION`、
`Run History` 与 `advisory / not confirmed`。停止本地 Backend 后刷新，First-Run 还直接显示 HTTP client
错误；恢复服务后案件仍在，但界面没有先解释“本次只是读取失败、资料未被删除”。

代码审计同时确认：Mission 有 blocker 时，步骤条只提供通用“查看详情”；Drawer 中 Mission 默认折叠，且
Mission 组件只显示 blocker 数量，不显示首项 title/message。因此完全不懂溯源的操作员无法判断缺少的是日志、
授权还是人工决定。

## 2. 目标

- 默认面使用普通语言表达信任边界：AI 建议需核实、已核实结论必须标明依据、系统操作会留痕。
- raw action-policy profile、Evidence/Artifact/Run/authority 等内部术语保留在高级详情，不作为首次理解前提。
- history/read failure 默认显示稳定说明、只读重试 CTA 与折叠的安全诊断标识，不直接回显 raw error。
- blocker 的 single CTA 使用严格枚举 target，打开 Drawer 后直接显示并聚焦首个 current-Case blocker；
  最多显示首项及剩余数量，不把 blocker 文本提升为 confirmed fact。

## 3. 安全与 authority 边界

- 只消费既有 current-Case Mission、History、Attachment、Confirmation 与 Approval projection；不新增 API、DB、
  workflow state 或第 43 个 Runtime Tool。
- CTA 只能重新读取、打开详情、聚焦现有区域；不得自动发送 Chat、调用 LLM、执行 Command、创建或修改
  Run/Task/Evidence/Claim/Artifact/Audit。
- Case fencing 与 latest-read epoch 保持；旧 Case、旧 lifecycle、旧 read 的成功或错误都不能进入当前 UI。
- 技术诊断只投影 closed local token / HTTP status，不显示 raw path、provider payload、secret 或任意异常文本。
- `prototype_full_access` 的权限语义不能被美化：默认文案必须明确 AI 可直接执行系统操作且操作会记录；
  本切片不改变实际 action policy。

## 4. 验收

- pure projector 覆盖 blocker/authority/decision/delivery detail target 与 action-policy presentation。
- UI-state 覆盖普通语言、技术词默认不在 beginner surfaces、history retry only-read 与 blocker targeted card。
- case-fencing 保持旧 Case / delayed read error 不污染当前状态。
- Browser 覆盖 zh-CN/en-US、1280×720/390×844、正常空态、Backend unavailable/recovery 与 synthetic blocker；
  单 CTA、无横向溢出、无 raw error、关键权限文案不截断、Run/Command/Evidence/Audit 不因恢复 CTA 增加。
- Case list读取失败时不能把未知状态写成“当前没有案件”；继续、创建、演示和恢复入口必须fail closed，
  成功重新读取后再恢复原Case和process-local草稿。
- TypeScript/Vite build、500000-byte bundle Gate、backend direct regression、compileall、docs governance、
  `git diff --check` 通过。

## 5. 非目标

不自动重试 provider，不隐藏必要风险，不重命名后端 schema，不重构 Notebook，不新增 onboarding wizard，
不把 synthetic blocker/failure 写成真实客户事件或完整产品验收。

## 6. 实现与验收结果

实现新增closed `safeReadDiagnostic()`、普通语言Action Policy projector与严格
`overview|authority|decision|blocker|delivery`详情target。`prototype_full_access`默认明确显示“AI可直接执行
系统操作、原型模式不逐项阻断、操作会记录”；raw profile只在折叠技术标识中展示。History恢复CTA只重新读取
current-Case Run History并恢复通过完整性校验的Turn，保留Case/lifecycle/latest-read fence，不调用Chat、provider、
Command或任何mutation。blocker CTA直接展示并聚焦首项title/message，技术工作台保持折叠；decision与delivery
target打开相应既有工作台，避免CTA只给说明却隐藏实际处理面板。

真实Browser继续发现并关闭两项缺陷：长Action Policy标签被Ant Design更高优先级`nowrap`截断；Backend停止后
First-Run hero把未知Case authority误写成“没有案件”，同时仍显示可操作的新建/演示/恢复入口。最终标签按
`console-chat-actions` specificity完整换行；Case authority失败时改为“不证明没有案件”，所有Case入口fail closed，
只保留只读重试。恢复后原`CASE-20260824-BEGINNER-HARDEN`与Composer草稿精确恢复。

current-tree Gate：frontend UI-state=`174 passed`、case-fencing=`6 passed`、TypeScript/Vite build与bundle Gate通过；
Console=`485634 bytes`、largest vendor=`498237 bytes`、Timeline lazy chunk=`14847 bytes`。backend Case bootstrap/
Mission/staged attachment/Agent Run直接回归=`43 passed / 1 warning`；compileall、docs governance与diff check通过。

Browser覆盖zh-CN/en-US、1280×720/390×844正常空态、Backend unavailable/recovery与synthetic blocker，均无横向
溢出。fresh正常/中断/恢复tab console=`0 error / 0 warning`；中断态只显示`read_failed_http_500` closed token，
不含`settings request failed`、`system readiness request failed`或raw `request failed: 500`，Case操作控件保持
disabled；恢复后Case与草稿不变。blocker CTA前后DB计数保持Audit=`3→3`、Run/Evidence/Command=`0→0/0→0/0→0`，
目标卡获得焦点，policy与完整技术详情均保持closed。
ignored local evidence：`build/browser-qa/beginner-recovery-trust-final-20260824-0950/browser-qa.json`。

本结果未调用MiniMax/provider、Claude Code，未执行Command、上传文件、创建Run/Evidence/Claim或push；只证明
source/local synthetic UX，不扩大为真实客户、physical cross-host、code signing、public binary或release acceptance。
