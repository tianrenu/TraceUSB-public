# AI Investigation Console v1 设计

## 1. 背景

用户验收当前 P1 release-candidate 后确认：TraceUSB 不应该让操作员在多个页面中自行判断下一步点哪里，而应像 Codex 一样，通过 AI 对话主控完成调查推进。操作员输入目标，AI 自己整理上下文、制定计划、调用工具、执行动作、记录证据、说明阻塞和下一步。

当前产品已经具备大量后端能力和 UI 面板，但产品范式仍偏向 `Tool-first / 人工编排`。本设计将 TraceUSB 的下一阶段方向调整为 `Agent-first / AI 编排`：已有页面保留为 inspector / viewer / settings，默认入口改为 `AI Investigation Console`。

外部审查参考：

* `logs/claude_reviews/20260704-chat-first-agent-review-request.md`
* `logs/claude_reviews/20260704-chat-first-agent-review.md`

## 2. 用户目标

目标体验：

1. 用户在一个对话框里输入自然语言目标，例如“导入 multi-hop trace-002 并初步分析”。
2. AI 说明计划：准备调用哪些工具、为什么这样做、预期输出是什么。
3. AI 调用现有 TraceUSB 工具能力，例如 scenario load、Evidence Search、Notebook summary、NAT Trace preview、Investigation Review、Final Report Draft。
4. UI 展示每个 tool call 的参数、状态、结果、Evidence ID、artifact path、audit action 和下一步建议。
5. 用户可以点 Evidence / artifact chip 进入现有 viewer 或 inspector，但主流程不要求用户到处找页面点按钮。

## 3. 推荐方案

采用 `Chat-first Agent Shell over existing tools`。

不重写已有能力，也不把前端页面当成 UI macro。后端新增 Agent Coordinator 和 Tool Registry，AI 通过 typed tool 调用复用现有 service/API。前端新增 `AI Investigation Console` 作为默认入口，现有页面降级为：

* `Graph`：图谱和 traceability inspector。
* `Command Center`：命令历史、stdout/stderr 和 AI Direct Command 细节 inspector。
* `Investigation Notebook`：案件状态、AI context 和 deterministic review surface。
* `Log Import` / `NAT Trace` / `Reports`：可手工操作的专家工具，也可由 Agent 调用。
* `Settings`：runtime、MiniMax、Admin、handoff readiness 配置和检查入口。

## 4. Phase 1 范围

Phase 1 只证明“用户通过对话让 AI 串联多个工具完成调查推进”，不做全量通用 Agent。

### 4.1 后端范围

新增：

* `POST /api/agent/chat`
* `backend/app/services/agent_coordinator.py`
* `backend/app/services/agent_tools.py`

Phase 1 tool set：

| tool | 类型 | 作用 | side effect |
|---|---|---|---|
| `case_status_read` | read | 读取当前 Case Status | 无写入 |
| `scenario_load` | write | 导入内置 scenario 到当前 case | 写 Evidence / Graph / Task / Audit |
| `evidence_search` | read | 按 IOC / IP / 关键词检索 Evidence | 无写入 |
| `notebook_summary` | read | 读取 Investigation Notebook 聚合 | 无写入 |
| `investigation_review_generate` | write artifact | 生成 Investigation Review JSON / Markdown | 写 report artifact / audit |
| `final_report_draft_generate` | write artifact | 生成 Final Report Draft Markdown | 写 report artifact / audit |

Phase 1 暂不接入 AI Direct Command、NAT Trace commit、Task transition、Archive restore 等高影响动作。这些保留到 Phase 2 的 confirmation 设计中。

### 4.2 前端范围

新增默认页面 `AI Investigation Console`：

* 对话输入框。
* 用户消息与 AI 响应。
* AI plan 区块。
* Tool Call 卡片：tool name、status、参数摘要、结果摘要。
* Evidence chips：可打开现有 Evidence / Artifact Viewer。
* Artifact chips：显示 rel path、SHA256，可打开 viewer 或下载。
* Blocker / required inputs。
* Next suggestions：用户可以继续对话，也可跳转到 inspector。

左侧导航保留现有页面，但默认路由进入 Console。

### 4.3 Agent 响应契约

`POST /api/agent/chat` 返回：

```json
{
  "schema_version": "traceusb.agent_chat.v1",
  "case_id": "CASE-...",
  "turn_id": "AGTURN-...",
  "user_message": "...",
  "assistant_message": "...",
  "plan": [
    {"step": "导入样例", "status": "completed"}
  ],
  "tool_calls": [
    {
      "tool_call_id": "AGTC-...",
      "tool_name": "scenario_load",
      "status": "completed",
      "arguments_summary": {},
      "result_summary": "...",
      "evidence_refs": ["EV-..."],
      "artifact_refs": [],
      "audit_refs": []
    }
  ],
  "evidence_refs": [],
  "artifact_refs": [],
  "blockers": [],
  "next_suggestions": [],
  "advisory": true,
  "confirmed_fact": false,
  "side_effects": {
    "writes_case_db": true,
    "writes_files": true,
    "writes_audit": true,
    "calls_llm": true,
    "executes_commands": false
  }
}
```

## 5. 不做事项

Phase 1 不做：

* 不做完整多轮持久化 Agent Run。
* 不做后台长任务队列。
* 不做通用任意 tool 调用。
* 不接入 AI Direct Command 自动执行。
* 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
* 不把 AI rationale 或自然语言总结升级为 confirmed fact。
* 不替代真实 SSD / 跨主机 handoff verification。

## 6. 数据流

1. 前端发送 `case_id`、`message` 和可选 `conversation_context`。
2. Agent Coordinator 构造当前 Case context，包括 Case Status、Notebook summary 和可用 Tool Registry。
3. MiniMax 生成 plan 和 tool calls。
4. Agent Coordinator 校验 tool name、参数 schema、case boundary 和 tool budget。
5. Tool handler 调用现有 service/API。
6. Coordinator 汇总结果，提取 Evidence ID、artifact refs、audit refs 和 blockers。
7. 写入 `agent.chat.turn` audit 和可选 `cases/<case_id>/ai/agent/AGTURN-*.json` context artifact。
8. 前端以对话和 tool call 卡片展示结果。

## 7. 错误处理

* MiniMax 未配置：返回 `requires_configuration`，提示配置 `MiniMax_API_KEY`，不显示密钥值。
* LLM 返回非法 tool：拒绝执行，返回 warning。
* 参数不符合 schema：拒绝执行该 tool call，保留错误卡片。
* 工具执行失败：继续返回已完成 tool calls，并把失败项放入 blockers。
* Evidence ID 不存在：不得写 confirmed fact，返回 warning。
* tool budget 用尽：停止后续调用，返回阶段性总结。

## 8. 验收标准

Phase 1 完成后必须证明：

1. 默认入口是 `AI Investigation Console`。
2. 用户可以输入“导入 multi-hop trace-002 并初步分析”。
3. 后端至少串联两个工具调用，而不是简单命令别名。
4. UI 展示 tool calls、Evidence refs、artifact refs、blockers 和 next suggestions。
5. Tool call 结果写入 audit 或复用既有 tool audit。
6. Agent 输出保持 `advisory=true`、`confirmed_fact=false`，confirmed facts 仍由 deterministic service 产生并带 Evidence ID。
7. Agent 不泄露 `MiniMax_API_KEY`。
8. Phase 1 不执行 AI Direct Command，不新增命令限制或审批 gate。
9. Backend focused tests、frontend UI-state tests、frontend build 和 portable smoke agent keys 通过。

## 9. 后续阶段

Phase 2：

* 扩展 Tool Registry 到 NAT Trace preview/commit、Web Log Analysis、Linux Triage、Request Pack、Blocker Recovery、Task transition。
* 为写图谱、任务状态变更、命令执行和归档恢复增加 conversational confirmation。
* 增加 Agent run history。

Phase 3：

* 持久化多轮 Agent Run。
* 支持中断、恢复和跨主机继续调查。
* 将 Notebook / Operator Checklist 降级为 Agent 内部 guidance 和审查面板。
