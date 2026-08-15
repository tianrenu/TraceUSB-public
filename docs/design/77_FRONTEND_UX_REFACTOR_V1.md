# 77_FRONTEND_UX_REFACTOR_V1：现场调查工作台体验重构

状态：`implemented — Phase 1 + bounded Phase 2`（2026-08-04）

## 1. 重构结论

Claude Code 的只读审查确认，旧前端的主要问题不是颜色，而是信息架构：

* `App.tsx` 同时挂载多个 page，侧栏通过 `scrollIntoView` 假装导航；
* AI Console 的 Composer 被 Mission、Findings、Dossier、Review、Guidance、Report
  等重面板压到页面下方；
* 5700 行级别的 Console 与重复渐变/阴影让现场人员难以快速判断“当前案件、当前 Run、下一步”。

审查原文：`logs/claude_reviews/20260804-frontend-ux-refactor-review.md`。

本切片采用 Claude 建议的最高杠杆部分：

> 一个案件 = 一个工作台；AI Investigation Console 是主驾驶舱；其他能力是可切换的审查工作面。

## 2. 已实现范围

### 2.1 Workspace 主导航

* `frontend/src/state/WorkspaceContext.tsx` 定义 typed `WorkspaceId` 和唯一
  `getAvailableWorkspaceIds()` policy。
* `frontend/src/App.tsx` 只挂载当前 active workspace；Case 切换使用
  `key={caseId}`，阻止 Composer、Run、Evidence 状态跨 Case 串线。
* `frontend/src/components/AppLayout.tsx` 使用真实 workspace 切换，不再维护
  scroll-spy、activation line 或跨页面 `scrollIntoView`。
* First-Run、Notebook、Command Center 和 Situation Bar 的跨页面入口统一调用
  `openWorkspace()`；未知 Notebook target fail closed 并禁用入口。
* 未完成 bootstrap 的 Case 只暴露 Console/Scenario/Log Import/Settings；完整
  bootstrap 后才开放全部检查工作面。

### 2.2 Console 首屏层级

桌面首屏顺序固定为：

1. compact Case-bound hero/context；
2. Composer（调查目标、示例、发送按钮）；
3. Run Stream + Action Rail；
4. Agent-first 说明与一行 `CaseSituationBar`；
5. Supporting Inspectors。

Composer 是主驾驶入口，不再被六个平级 authority 面板遮挡。`CaseSituationBar` 只
消费已有 Mission、Findings、Dossier projection，展示 Phase、Confirmed、Advisory、
Blocker、Pending 和 Delivery Readiness；它是只读聚合，不新增 API、Tool、Claim 或
第二套 authority。Blocker/Pending 属于当前 Console 的状态 tile，不渲染无效的同页导航
箭头；其他 tile 才切换到对应 workspace。

### 2.3 Supporting Inspectors

Mission、Findings、Dossier、Review、Response Guidance、Final Report 保留原有
fetch、refresh、Evidence Gate 和错误语义，但降为原生 `<details>/<summary>` 按需展开。
本轮不宣称 lazy mount；展开只是 presentation disclosure，不改变 authority 生命周期。

### 2.4 Composer 草稿边界

`frontend/src/state/ComposerDraftStore.ts` 使用按 Case key 的进程内 bounded `Map`：

* 最多保留 32 个 Case；单条最多 16,000 字符，与 Backend message contract 对齐；
* 不写 `localStorage`、`sessionStorage`、cookie 或 IndexedDB；
* workspace 切换恢复同 Case 草稿，Case A/B 隔离，reload 后自然清空；
* 失败和用户继续编辑时保留输入，发送成功后的清理遵循现有 Console 语义。

## 3. 未改变的边界

本切片只改前端呈现和导航，不改：

* Backend API、Runtime Registry exact `42`、Tool、Command、Audit、single-writer；
* Evidence ID Gate、Claim/Dossier authority、Case generation guard；
* Initial Full-Access Prototype、commercial 5A、MiniMax secret boundary；
* Handoff、Report、Review、Response Guidance 的 producer 或持久化状态。

不把 `ready`、advisory、hypothesis、negative observation 或 workflow state 显示成
confirmed fact；不新增 UI macro、第二导入器或前端事实源。

## 4. 设计取舍与后续阶段

* 本轮使用轻量 state，不引入 `react-router`，避免新增依赖和 release/public-readiness
  审计面；URL/back-forward 属于后续产品化议题。
* 本轮保留 `AIInvestigationConsole.tsx` 内部实现，不进行 5700 行文件的机械拆分，先
  通过 workspace、首屏层级和 disclosure 解决最大现场痛点。
* `CaseSituationBar` 有意放在 Run/Action workbench 之后：这是 Composer-first 的取舍，
  由 Hero 的待处理计数和常驻 Action Rail 提供首屏提示，完整态势条的一分钟可读性不在本轮
  机械验收声明内，留给 Phase 4 的现场人工验收（截图 + 操作员核对）。
* Phase 3 planned：抽出 Composer/Run Stream/Action Rail/Tool Result 组件，收敛 CSS
  token，降低重复渐变、阴影和 page-specific overrides。
* Phase 4 planned：合并 Evidence + Log Import、Graph + NAT Trace、Command + Run
  History、Report + Handoff workspace，并补 URL/history 与一分钟态势可读性人工验收。

## 5. 验收标准与当前证据

1. 任一主导航只显示一个 workspace，主区不再纵向挂载 12 个 page。
2. 1366×768 及相近桌面视口首屏可见 Composer 和发送按钮；窄屏无页面级横向溢出。
3. Case/workspace 切换不取消 Run、不显示 stale Case 数据、不混用草稿。
4. zh-CN 默认、en-US 切换/刷新、loading/empty/error/degraded/approval 保持双语。
5. native details 可键盘展开；Supporting Inspector 不再依赖 AntD `Collapse`。
6. UI-state、TypeScript/Vite build、bundle、compileall、docs governance、Browser QA
   和 packaged smoke 不回归。

代码契约测试位于 `frontend/src/pages/__tests__/ui-state.test.mjs`，覆盖 workspace
policy、单挂载、Composer hierarchy、Case draft bound/storage boundary、双语和
Supporting Inspector 数量。最终 source/packaged/Browser 证据：UI-state=`153 passed`、
Vite/build/bundle、compileall、docs governance、portable smoke=`exit 0`、Agent Runtime
smoke=`pass`、clean manifest=`5068/0/0/0`；Browser QA 摘要位于
`build/release-hardening/frontend-ux-refactor-v1-20260804-final/browser-qa.json`。
这些证据只支持 local/source/packaged synthetic，不替代外部主机、真实客户或 live provider。

## 6. 不在本切片完成声明内

真实客户、live MiniMax、Windows 10 外部主机、真实 SSD/physical cross-host、code
signing、public binary、GitHub remote/push/visibility 仍是独立 Gate；本地 synthetic
Browser/packaged 证据不能替代这些外部验证。
