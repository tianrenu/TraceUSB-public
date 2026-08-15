# Agent Activity Conversation Surface v1

状态：`implemented-local-source`（2026-08-07）

## 目标

让 `AI Investigation Console` 以对话为主入口，使用类似 Codex 的渐进披露方式展示：

```text
User message → Assistant Markdown → compact Activity groups → Details Drawer
```

活动组只帮助操作员理解一个已经返回的 terminal Turn，不建立第二套执行事件权威。

## 权威边界

| 表面 | 唯一数据来源 | 语义边界 |
|---|---|---|
| User / Assistant | terminal `AgentChatResponse` | 只展示已通过 Run authority 的消息 |
| Plan / Tool / command-like summary | `AgentChatResponse.plan`、`tool_calls` | 保持服务端数组顺序；不宣称逐事件实时顺序 |
| Evidence / Artifact | Turn 的 refs 与 terminal/turn artifact | 关联引用；不在前端把它升级为 confirmed fact |
| Confirmation | current-Case server-authoritative `confirmations` + exact source refs | 仅展示 workflow decision 状态；不把历史 snapshot 当作当前 pending |
| High-risk Action Approval | current-Case server-authoritative `actionApprovals` + runtime/run/tool exact refs | 独立展示；approved 不等于 executed，consumed 不单独证明成功 |
| Active Run | `AgentRunStatus` | 只显示 Planning / Running / Waiting / Cancelling 等 Run 级状态，不猜测当前 Tool |

当前实现保持 Runtime Registry exact `42`、Evidence Gate、Audit、Claim authority、single-writer 和
Initial Full-Access Prototype 语义不变。

## 安全 Markdown 子集

`frontend/src/components/SafeMarkdown.tsx` 是唯一渲染入口，React 节点输出，不使用
`dangerouslySetInnerHTML`。支持 heading（1–3 级）、段落、粗体/斜体、inline code、fenced code、列表、引用、
表格和链接。未识别语法作为普通文本处理。

链接只允许 `http:`、`https:`、`mailto:`；`javascript:`、`data:`、`file:`、`vbscript:`、本地路径和无法解析的
URL 不生成锚点。禁止 raw HTML、脚本、图片、iframe、object、embed 和样式注入。代码块、表格和长 URL 只在消息
气泡内部滚动或换行。

## Activity 展示规则

`AgentActivityGroup` 是纯展示组件，不请求数据、不写状态：

Confirmation 必须同时匹配 `confirmation_id`、`source_run_id` 与 `source_tool_call_id`；缺少 `run_id` 或匹配失败时不得回退为 pending。Action Approval 只接受 `source_type=runtime` 且同时匹配当前 Run 与 ToolCall。

1. Investigation plan
2. Tools and commands（command-like 参数以 bounded code preview 展示）
3. Linked Evidence
4. Artifacts and delivery
5. Operator confirmations（仅消费 server-authoritative current-Case 状态；无法精确关联时显示状态不可用）
6. High-risk action approvals（与 Confirmation 分组；仅只读展示）
7. Investigation blockers

无数据的组不渲染；失败、blocked、`outcome_unknown` 使用 warning/error 语义；`outcome_unknown` 不自动重试。
审批/确认组不能执行写操作，只提示操作员打开既有审批表面。完整 arguments、Audit、专业 Tool result 仍由
`AgentTurnView` Details Drawer 承担。

## 非目标

- 不新增 Runtime Tool 43、LLM、DB schema 或 durable frontend event log。
- 不接入 SSE/WebSocket/App Server streaming；当前 polling 继续作为 transport。
- 不伪造活动时间戳、active Tool 名或命令实时 stdout/stderr。
- 不改审批/确认语义，不把 `approved` 当成 `executed`。
- 不声称 live MiniMax、真实客户、真实 SSD/physical cross-host、code signing 或 public binary 已验证。

## 验收标准

- zh-CN 默认、en-US 完整；1366×768 与 390×844 无页面横向溢出。
- 安全 Markdown fixture 覆盖正常 Markdown 与恶意 HTML/URL/图片输入。
- UI-state、Vite/build、bundle、治理检查和 `git diff --check` 通过。
- Browser QA 覆盖 terminal Turn、pending approval、failed/blocked、`outcome_unknown`、空态、双语言、键盘
  原生 `<details>`、Details Drawer 和 console error/warn。
- 若要扩大为 packaged/release-ready，必须另行重建 package 并执行 fresh portable、Agent Runtime、strict
  manifest 与 packaged Browser Gate。
