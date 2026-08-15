# Durable Conversation Timeline v1

状态：`done-local-source-packaged-synthetic`

更新时间：2026-08-05

## 1. 目的

TraceUSB 的 Runtime Run history 已经是当前 Case 的 durable authority，但 Console 之前只把选中的最新 Turn 当作默认对话内容。现场操作员刷新页面或返回案件后只能看到一轮结果，容易误以为调查上下文丢失，也会把历史选择器误解为对话本身。

本切片把最近的 durable terminal conversation 以轻量 ChatGPT-like 时间线呈现在默认 Console 中，同时继续把完整 Plan、Tool Calls、Evidence、Artifact、Audit 和 Run 诊断放在既有 Investigation Details Drawer。它是展示层 read projection，不新增会话数据库、Runtime Tool、Agent Loop 或第二套 authority。

## 2. 权威与顺序

* 只消费 `GET /api/agent/runs` 返回的 current-Case `result_status=available` terminal result。
* 后端 history 与 `turns` 状态保持 newest-first；发送上下文仍只提交 `turns.slice(0, 3)` 的唯一 `turn_id`，由服务端重新复核并按 oldest-to-newest 注入 Runtime。
* UI 仅在渲染时复制并反转为 oldest-to-newest，最多展示最近 20 个有效 terminal Turn；不原地 `reverse()`，不改变 context 顺序。
* `invalid`、`outcome_unknown`、`not_terminal` 和 active Run 没有可验证 terminal result，必须显示为独立状态卡，不能伪造 assistant 气泡。
* 只有最新有效 Turn 的 `next_suggestions` 可以填入 Composer；历史 Turn 的建议是只读历史提示，不能冒充当前行动。

## 3. 默认体验

默认面顺序为：

1. 当前 Case、动作策略和单一详情入口；
2. 需要确认/批准的 inline pending alert；
3. 最近 durable conversation timeline，最旧在上、最新在下；
4. 当前 active / failed / outcome-unknown 状态；
5. Composer 与附件。

Timeline 每个有效 Turn 只挂载用户消息、assistant 摘要、Evidence-backed / advisory trust label、Evidence/tool 数量和最新 Turn 的 blocker/suggestion。完整详情点击 Turn 后在 Drawer 中定位，不替换整条时间线。

历史恢复、读取失败、降级和截断必须诚实显示：已有合法气泡不得因 history error 被清空，也不得在 loading 期间显示“新案件”空态；`truncated` 显示当前最近数量与服务端 total。

## 4. Case 与恢复边界

Case generation guard 继续由 `AIInvestigationConsole` 负责。Case 切换先清空旧时间线并进入 loading，旧请求不能写回新 Case。刷新、same-version Handoff restore 和新的 terminal Run 都通过同一 `/api/agent/runs` authority 恢复；不从 `localStorage`、Composer draft、Run goal 或 raw narrative 重建 assistant 消息。

首次恢复或新 terminal Turn 可以滚动到最新消息；操作员已经向上阅读旧消息时不得强制抢滚动。当前切片不实现 streaming/SSE、无限历史、分页、summary compaction、长期记忆、跨 Case 对话或 active Run 的持久 user-message preview。

## 5. 不变量与验收

* Runtime Registry 保持 exact `42`；不新增 Tool、DB schema、Coordinator 或 authority。
* Evidence ID Gate、Claim/Dossier、Audit、审批、5A 和 Initial Full-Access Prototype 语义不变。
* UI timeline 展示 20 个 Turn 不等于模型收到 20 轮上下文；模型仍只收到 server-resolved recent 3。
* 需要通过 UI-state、Vite build/bundle、相关 backend history/context tests、compileall、docs governance、diff check 及 fresh packaged synthetic/Browser QA；未通过的 external Gate 不得写成完成。

## 6. 本轮验证结果

本轮从当前源码重新构建并验证了 packaged synthetic 路径，证据位于
`build/release-hardening/durable-conversation-timeline-v1-current/`：

* `frontend/npm run test:ui-state`：`156 passed / 0 failed`；相关 Backend history/context
  focused：`58 passed / 1 warning`。
* Vite TypeScript/build 与 bundle check 通过，最大 chunk=`498237 bytes`；源码与 package 的
  `app-investigation-console-DVAvuqmw.js` SHA256 均为
  `1B71720ADCAFD8D5E32D72B753FDE7CCA1B30060CC6A858097002EB209692CBF`（`460925` bytes）。
* `python -B -m compileall -q backend scripts`、docs governance 与 `git diff --check` 通过。
* `dist/TraceUSB-durable-conversation-timeline-v1-current` fresh package：严格 manifest
  `5071 / 0 / 0 / 0`；portable smoke exit=`0`；default Agent Runtime async probe
  `status=pass`，长命令 exactly-once、terminal Artifact SHA256 与 active 状态观察通过；
  probe 与 Browser fixture Case、导出物已清理，最终 manifest 仍为 `5071 / 0 / 0 / 0`。
* packaged Browser QA：`browser-qa/browser-qa.json` 覆盖真实打包启动后的当前 Case history、
  中文/英文切换、Investigation Details Drawer、Advanced Workbench Drawer、`1366×768` 与
  `390×844`；两种视口均无横向溢出，console warning/error=`0/0`。PNG 证据同目录保存。
* Backend 全量回归本轮仍是 `incomplete/timeout`（旧完整运行约到 `53%` 后超时，
  `backend-full-regression.log` 无失败摘要）；不得将其写成 full pass。

上述结果只支持 local/source/packaged synthetic，不扩大为 live MiniMax、真实客户数据、
Windows 10 外部主机、真实 SSD/physical cross-host、code signing 或 public binary。
