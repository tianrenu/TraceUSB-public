# TraceUSB Runtime Investigation Tools v1 设计

## 1. 目标

把 `evidence_search`、`notebook_summary`、`investigation_review_generate`、`final_report_draft_generate` 从既有 durable `InvestigationToolRegistry` 正式暴露给 Codex CLI-derived Runtime，形成“检索 Evidence → 理解调查状态 → 生成 Review/Report artifact”的 AI 主控纵向闭环。

本切片不实现 Task/Blocker/Import 等 `write_case` 工具；它们依赖后续 conversational confirmation 与专用 unknown-outcome policy。M5 rollback、single-writer、Evidence Gate、10-step、portable path 和 secret 边界保持不变。

## 2. Codex 基线与 Claude 事后审查

Codex 推荐四工具同一设计、分 read 与 write-artifact 两阶段实现。Claude 事后审查支持该方向。

接受：Notebook 显式 advisory 标记；Evidence Search 0 命中语义；read tools 计入 10-step；write-artifact partial side effect 进入 `outcome_unknown` 且不自动重放；deterministic 四工具全链为 blocking Gate。

修正：只返回既有权威 lineage（`related_command_id`、`related_task_id`、`source_type`、SHA256），不发明 `imported_by` 或可信度等级。

拒绝：Review 不调用 LLM、没有 `investigation_reviews` table；Final Report 不强制依赖先生成 Review。两者继续直接复用现有 deterministic service。

## 3. Tool details contract

### 3.1 `evidence_search`

`details` 必须包含：

- `content_type=evidence_search_results`
- `search_scope=current_case`
- query/source filter、`total_matched_evidence`、`returned_result_count`、`truncated`
- bounded results：Evidence ID、source type、filename、SHA256、related Task/Command、matched fields、最多 2 条且每条最多 500 字符的 raw snippet
- 0 命中是 completed + empty results，不是错误

不返回 absolute path。模型投影最多 8 条结果；底层 search 的完整行为不改变。

### 3.2 `notebook_summary`

`details` 必须包含：

- `content_type=advisory_investigation_summary`
- `advisory_only=true`、`confirmed_fact=false`
- investigation state、summary counts
- bounded blockers、recommended next actions、required inputs、recent Evidence/Command

Tool description 必须提示 confirmed Claim 仍需 `claim_propose` 与明确 Evidence refs。

### 3.3 write-artifact tools

现有 service 生成 artifact/audit；ToolOutcome 返回经 Case path、文件存在和 SHA256 校验的 artifact refs 与 audit refs。completed durable call exact replay 不再执行 handler。若 handler 可能已产生文件/audit但 completion 未持久化，settlement 为 `outcome_unknown`，session revoke，禁止自动重放。

## 4. Runtime boundary

四工具加入 runtime wire identity、MCP session allowlist、composition grant、materialized config 与 strict probe manifest。Bookkeeping tools 不计领域 Step；全部七个 domain tools 均计入最多 10 Steps。

UI 继续使用 generic Tool cards，不新增 UI macro 或专用路由。

## 5. 验收

- exact 7-tool manifest/schema，无 client-controlled Case/Run/path/capability 字段。
- read details bounded、useful、secret-safe、无副作用；0 result 明确。
- write-artifact portable SHA256/Audit refs 与 completed replay/unknown-outcome 通过。
- 第 11 个 read ToolCall 在 handler 前被拒绝。
- deterministic pinned Runtime 四工具全链与 terminal artifact 通过。
- live MiniMax 至少完成 read + write-artifact；若模型选择不稳定，记录 observational failure，不能削弱 deterministic Gate。
- focused/full、docs、compile/parser/diff/secret 与后续 portable smoke 通过。
