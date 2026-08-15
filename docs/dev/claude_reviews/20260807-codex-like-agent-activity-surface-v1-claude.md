我已完成对仓库的只读审查。以下为结论，按事实 / 推断 / 建议分层，均附文件证据。

# TraceUSB 会话面 v1 重构审查

## 一、关键事实（已在代码中验证）

- **assistant_message 当前是纯文本**：`AgentConversationTimeline.tsx:246` 与 `AIInvestigationConsole.tsx:2533` 均用 `<Typography.Paragraph>{turn.assistant_message}</Typography.Paragraph>` 直出，无 Markdown 解析。
- **payload 已足够丰富，无需后端改动**：`AgentChatResponse`（`client.ts:1357`）已含 `plan`、`tool_calls`、`evidence_refs`、`artifact_refs`、`blockers`、`next_suggestions`、`side_effects`、`truncated_counts`。`AgentToolCall`（`client.ts:744`）含 `arguments_summary`、`result_summary`、`evidence_refs`、`artifact_refs`、`blockers`、`confirmation_request`——这就是 Codex 里 "command-like" 活动项的天然数据源。
- **深度视图已存在**：抽屉里的 `AgentTurnView`（`AIInvestigationConsole.tsx:2478`）已完整渲染 Plan / ToolCall / Evidence / Artifact，且用 `<details className="console-turn-details">` 折叠。默认时间线目前只给 Tag 汇总（`:247-270`）再跳抽屉。
- **无 Markdown 依赖**：`package.json` 无 `react-markdown`/`marked`；全仓唯一 markdown 展示是 `AiProgress.tsx:303` 的 `<pre className="markdown-preview">` 原样输出。
- **打包有硬约束**：`check-bundle.mjs:9` 单 chunk < 500KB，且强制 6 组 vendor chunk 存在。引入重型 MD+sanitizer 需评估分包。
- **测试是"源码正则"而非 DOM 渲染**：`ui-state.test.mjs` 全部用 `assert.match(source, /.../)` 匹配 JSX 字符串、className 和 catalog 键（如 `:2694`、`:2780-2788`）。**新增能力必须落成可被正则锚定的稳定 className 与 catalog key**，否则无法加回归。
- **响应式基线已在**：`styles.css:2883/3007/3535` 有 `@media` 断点；时间线气泡 `:3419-3432` 已做 `min-width:0 / overflow-wrap:anywhere` 防溢出。

## 二、推断（依据现状 + Codex/ChatGPT 会话范式）

- Codex App 的会话面本质是 **Thread → Turn → Item** 流：assistant 文本用 Markdown 渲染，下方挂**紧凑可折叠的活动块**（计划、命令+结果、读写文件），默认收起、点开看细节。TraceUSB 的 `plan`/`tool_calls`/`artifact_refs` 与该模型一一对应，无需新增运行时工具。
- 当前"汇总 Tag + 跳抽屉"割裂了叙事：用户要理解一个 Turn 需离开对话流。这正是 brief 说的"scattered capability surfaces"。
- 富文本渲染的真实风险是 **XSS**（assistant_message 虽由本地 LLM 生成，但可能回显证据内文本/攻击者可控字符串），必须在渲染层根除，不能靠信任来源。

## 三、建议（最小安全实现）

### 1. 安全 Markdown：自建受限子集渲染器，不引第三方重型库

推荐**在 `frontend/src/components/` 新增一个 ~150 行的 `SafeMarkdown.tsx`**，只支持确定安全的子集，全部输出 React 元素，**绝不用 `dangerouslySetInnerHTML`**：

- 支持：段落、`#/##/###` 标题、`**粗体**`、`` `行内代码` ``、``` ```代码块``` ```、有序/无序列表、`> 引用`、`[text](url)` 链接。
- 链接强制 `rel="noopener noreferrer"`，仅放行 `https:`/`http:`/`mailto:` 协议，其余降级为纯文本（挡 `javascript:`）。
- 未识别语法一律作为纯文本转义输出——**默认拒绝**。

理由：`react-markdown + rehype-sanitize` 会新增可观体积并触碰 `check-bundle.mjs` 的分包契约；而 IR 场景的 assistant 文本结构简单，受限子集足够，且把 XSS 面收敛到一个可单测的纯函数里，符合"最小安全"。若 Codex 决定用库，则必须搭配 sanitizer 白名单并新增 vendor chunk 分组——成本更高，非本切片首选。

（同一 `SafeMarkdown` 可顺带替换 `AiProgress.tsx:303` 的 `<pre>`，但**本切片不做**，避免扩面。）

### 2. 活动分组：在气泡内内联"紧凑可折叠组"，复用 `<details>`

在 `AgentConversationTimeline` 的 assistant 气泡内，`SafeMarkdown` 之下、现有汇总 Tag 之上，新增一个 `console-turn-activity` 区，把 Turn 数据映射为**默认收起**的分组（每组一个 `<details>`，摘要行显示计数/状态图标）：

| 组 | 数据源 | 摘要行 | 展开内容 |
|---|---|---|---|
| Plan | `turn.plan` | 步骤数 + 整体状态 | 步骤列表（`step` + `tool_name` + 状态 Tag） |
| Activity（工具/命令） | `turn.tool_calls` | 工具数 + 失败/blocker 数 | 每项：`tool_name` + 状态 + `arguments_summary`（命令用 `Typography.Text code`）+ `result_summary` + evidence/artifact chip |
| Evidence | `turn.evidence_refs` | 证据数 | Evidence ID chip（点开走现有 `ArtifactViewerDrawer`） |
| Artifact | `turn.artifact_refs` / `terminal_artifact` | 产物数 | rel_path + "打开"按钮（复用 `openArtifact`） |
| Blocker | `turn.blockers` | blocker 数（醒目） | 现有 warning Alert 样式 |
| Confirmation/Approval | `tool_calls[].confirmation_request` | 待处理徽标 | **仅指向**现有确认/审批卡片，**不在时间线内做审批动作** |

关键边界：**审批/确认的写操作仍只在现有 rail/Modal 里发生**（`resolveAgentConfirmation`/`resolveActionApproval` 不动），时间线内只做只读展示与"跳转处理"。这样不新增审批门、不碰单写者语义。

复用要点：`<details>` 已是既有模式（`:2603`、测试 `:2717` 已在数其数量），CSS 折叠无需 JS 状态，Tag 颜色沿用 `statusColor`（`:34`）。深度诊断继续留在抽屉 `AgentTurnView`——**不搬运，只在时间线做"够用"的紧凑镜像**。

### 3. 视觉层级

- Markdown 正文为主视觉，活动组用低对比"次级卡"（可复用 `:3442` 非最新气泡的浅底思路），摘要行左图标+右计数。
- 有 blocker/待确认的组用暖色（gold/orange，沿用现有 `statusColor` 语义），其余中性，避免每个 Turn 都"报警"。
- `advisory` vs `confirmed_fact` 信任标签保持现位（`:249`），不被活动组稀释——这是 Claim 真值边界，不能弱化。

### 4. 状态设计（empty / loading / error / cancel / outcome_unknown）

- **组级 empty**：某组计数为 0 时**不渲染该 `<details>`**（保持气泡干净），而非显示空态。
- **loading**：活动组只在 Turn terminal 且 `result` 可用后渲染；进行中的 Run 仍由 `RuntimeRunPanel`（`:3618`）承载，二者不重叠。
- **outcome_unknown / invalid**：沿用 `TimelineStatusCard`（`:72`）已有的 orange 卡；活动组不臆造内容。
- **cancel / 终态失败**：`RuntimeRunPanel` 已覆盖（`:3646` `terminalFailure`、`:3638` `outcomeUnknown`），活动组不重复渲染取消态。
- **truncated**：`turn.truncated_counts`（`client.ts:1376`）有值时，在对应组摘要行加一个 "已截断" Tag，提示去抽屉看全量。

### 5. 响应式与双语

- 复用 `:3419-3424` 的 `min-width:0 / overflow-wrap:anywhere`；活动组在 `@media (max-width:760px)`（`:3535`）下摘要行换行、代码块 `overflow-x:auto`。
- 所有新文案进 `i18n/catalog.ts`，**zh-CN 默认 + en-US 完整**；安全术语（advisory/confirmed_fact/blocker/approval）保留英文。新增建议键前缀：`console.timeline.activity.*`。

### 6. 验收标准（可回归、贴合现有测试范式）

新增源码正则断言到 `ui-state.test.mjs`：

- `SafeMarkdown` 存在且**无** `dangerouslySetInnerHTML`（`assert.doesNotMatch`），链接含 `rel="noopener noreferrer"` 且有协议白名单分支。
- `AgentConversationTimeline` 引用 `SafeMarkdown` 渲染 `assistant_message`（替换掉 `<Typography.Paragraph>{turn.assistant_message}`）。
- 出现 `console-turn-activity` 及各组 className；`<details>` 默认收起（无 `open`，除非有待确认）。
- catalog 同时含新键的 zh-CN 与 en-US（比照 `:2778-2779` 双语断言模式）。
- styles.css 含活动组样式与 760px 断点规则。
- 保留既有断言不破（`console-assistant-message`、抽屉 `AgentTurnView`、Runtime 诊断）。
- 命令行 Gate：`npm run test:ui-state`、`npm run build`、`npm run check:bundle` 全绿 + 人工 Browser QA（brief 要求）。

## 四、明确不做（守住边界）

- 不加 Runtime Tool 43、不发 LLM、不改 DB schema、不加审批门、不迁 SSE/App Server（polling 不动）。
- 不复制闭源 App 的具体视觉资产；只借鉴 Thread/Turn/Item 交互范式。
- 不把时间线活动组变成可写操作入口；审批/确认写路径与真值边界保持现状。

## 五、落地顺序建议（给 Codex）

1. `SafeMarkdown.tsx` + 纯函数单测锚点（最高风险，先隔离）。
2. 时间线气泡接入 `SafeMarkdown` + 活动组（先 Plan/Activity/Evidence/Artifact 只读映射）。
3. Blocker/Confirmation 组做"只读 + 跳转"。
4. catalog 双语 + styles + 响应式。
5. 补 `ui-state` 断言，跑三件套 Gate + Browser QA。

一个不确定点需 Codex 定夺：**Markdown 走自建受限子集（我推荐）还是引库**。前者体积/安全可控但语法有限；后者语法全但需处理 `check-bundle.mjs` 分包契约与 sanitizer 白名单。建议本切片先自建，语法需求增长后再评估换库。

---
是否需要我把 `SafeMarkdown` 的受限语法白名单和对应 `ui-state` 断言草案进一步细化到可直接实现的粒度？


