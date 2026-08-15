# AI Direct Command Context / Review Workbench v1 Design

## 1. 背景

TraceUSB P0 已经支持 AI Direct Command Agent Loop：MiniMax 生成 `run_command` / `stop` JSON，后端最多连续执行 10 步，每步 Command 输出完整落盘并生成 Evidence ID。

P1 已连续补强 import / mapping / scenario validation。现在应回到 TraceUSB 的差异化核心：让 AI Direct Command 不只是“能执行”，还要让操作员和后续 AI 能理解、审计和接续上下文。

当前 `POST /api/ai/direct-command-loop` response 已包含：

* `objective`
* `status`
* `max_steps`
* `steps`
* `summary`
* `progress_note`
* `evidence_ids`

其中 run-command step 已有 `reason`、`command_id`、`command_text`、`shell_type`、`exit_code`、`evidence_id`、stdout/stderr/evidence 相对路径和 output snippets。缺口是：这些内容只随本次 API response 返回，没有形成可重读的 deterministic context artifact，也没有专门的 review/read API。

## 2. Claude 外部审查摘要

Claude 建议下一切片选择 `AI Direct Command Context / Review Workbench v1`，优先级高于继续做 scenario variant、mapping wizard 或 report polish。

关键理由：

1. TraceUSB 的差异化核心是 AI Direct Command + Evidence-driven investigation，而不是普通日志 ETL。
2. 过去多个 P1 切片都在增强 import/mapping/scenario 周边能力，AI Direct Command 自 P0 后没有深化。
3. 当前 Agent Loop 容易被看成黑盒；下一步应让每步 objective、rationale、Evidence ID、artifact paths 和 stop reason 可理解、可审计、可接续。
4. v1 必须严格收窄为只读可视化 + deterministic context artifact，不改 orchestration 决策，不实现 resume 执行，不加入审批或命令限制。

Codex 综合判断：采纳方向，但把 v1 scope 进一步约束为“Agent Loop 结束时保存一个 deterministic context packet + list/read API + Command Center review UI”。不实现真正续跑，不改变 LLM prompt 决策逻辑。

## 3. 目标

1. 每次 AI Direct Command Agent Loop 结束后保存一个 deterministic context packet artifact。
2. Context packet 位于 `cases/<case_id>/ai/context/`，返回当前运行时绝对路径、相对 `TRACEUSB_HOME` 路径、SHA256 和 audit ID。
3. Context packet 聚合本次 loop 的 objective、status、max_steps、summary、steps、Evidence IDs、Progress Note 和 review notes。
4. 每个 step 明确区分：
   * Command / Evidence 等已落盘事实。
   * `reason` / `summary` / `next_steps` 等 AI advisory 内容。
5. 提供只读 API 列出和读取当前 case 的 context packets。
6. Command Center UI 展示 Context / Review Workbench：context artifact 路径、step breakdown、AI rationale advisory 提示、stop reason 和 Evidence chips。
7. Portable smoke 验证 context packet、audit、read API 和 UI/source contract。

## 4. 非目标

本切片不做：

* 不改变 AI Direct Command 决策逻辑。
* 不改变 MiniMax prompt contract。
* 不新增命令白名单、危险操作拦截、审批阻断或默认脱敏。
* 不实现真正的 Agent Loop resume / continue execution。
* 不把 AI `reason`、`summary` 或 `next_steps` 写成 confirmed fact。
* 不把 context packet 做成正式客户报告。
* 不调用额外 LLM 生成 context。
* 不做复杂审计查询 UI 或跨 case context 管理。

## 5. 后端设计

### 5.1 Context Packet Service

新增：

`backend/app/services/ai_context.py`

核心函数：

```python
def save_agent_loop_context(
    runtime: RuntimePaths,
    loop_result: dict[str, Any],
) -> dict[str, Any]:
    ...
```

输入为 `run_ai_direct_command_loop(...)` 的 deterministic result。函数负责：

1. 生成 `context_id`，建议格式：`AICTX-<UTC>-<shortid>`。
2. 构造 context packet：

```json
{
  "schema_version": "traceusb.ai_context.v1",
  "context_id": "AICTX-20260629T190000Z-a1b2c3d4",
  "case_id": "CASE-...",
  "objective": "...",
  "status": "stopped",
  "max_steps": 2,
  "summary": "...",
  "evidence_ids": ["EV-..."],
  "steps": [
    {
      "step_index": 1,
      "action": "run_command",
      "command_id": "CMD-AI-...",
      "command_text": "...",
      "shell_type": "cmd",
      "exit_code": 0,
      "evidence_id": "EV-...",
      "stdout_rel_path": "cases/...stdout.txt",
      "stderr_rel_path": "cases/...stderr.txt",
      "evidence_rel_path": "cases/...evidence.json",
      "output_sha256": "64 hex",
      "ai_reason": "...",
      "advisory_fields": ["ai_reason"]
    },
    {
      "step_index": 2,
      "action": "stop",
      "summary": "...",
      "next_steps": ["..."],
      "advisory_fields": ["summary", "next_steps"]
    }
  ],
  "progress_note": "...",
  "review_notes": [
    "AI rationale and next_steps are advisory, not confirmed facts.",
    "Confirmed facts must be traced through Evidence IDs and Command records."
  ],
  "side_effects": {
    "writes_context_artifact": true,
    "writes_audit": true,
    "writes_graph": false,
    "writes_task": false,
    "calls_llm": false,
    "executes_commands": false
  }
}
```

3. 保存 JSON 到：

```text
cases/<case_id>/ai/context/<context_id>.json
```

4. 计算 SHA256。
5. 写入 audit：

```text
action_type = ai.context.saved
```

6. 返回：

```json
{
  "context_id": "...",
  "abs_path": "...",
  "rel_path": "cases/<case_id>/ai/context/...",
  "sha256": "...",
  "audit": {"action_type": "ai.context.saved", "audit_id": "..."}
}
```

### 5.2 Agent Loop Integration

修改：

`backend/app/services/orchestrator.py`

在所有 terminal paths 调用 `save_agent_loop_context(...)`：

* `status="stopped"`
* `status="llm_parse_error"`
* `status="max_steps_reached"`

返回的 loop response 增加：

```json
{
  "context_packet": {
    "context_id": "...",
    "abs_path": "...",
    "rel_path": "...",
    "sha256": "...",
    "audit": {...}
  }
}
```

只允许修改记录和 artifact 生成，不改变：

* LLM prompt decision contract。
* command execution path。
* max steps。
* command freedom。

### 5.3 Context Read APIs

新增到现有 AI 或 case API 路由：

`GET /api/cases/{case_id}/ai/contexts`

返回当前 case 的 context packet 列表：

```json
{
  "case_id": "...",
  "contexts": [
    {
      "context_id": "...",
      "rel_path": "...",
      "abs_path": "...",
      "sha256": "...",
      "objective": "...",
      "status": "stopped",
      "step_count": 2,
      "evidence_ids": ["EV-..."],
      "created_at": "..."
    }
  ],
  "warnings": []
}
```

`GET /api/cases/{case_id}/ai/contexts/{context_id}`

返回单个 context packet JSON。

约束：

* 只读。
* 不写 audit。
* 不调用 MiniMax。
* 不执行命令。
* 只能读取当前 case 的 `ai/context/` 目录。
* 损坏的 context 文件在 list API 中以 bounded warning 返回，不阻断有效文件。

## 6. 前端设计

修改：

* `frontend/src/api/client.ts`
* `frontend/src/pages/CommandCenter.tsx`

### 6.1 API Client

新增类型：

* `AgentLoopContextPacket`
* `AgentLoopContextSummary`
* `AgentLoopContextListResponse`
* `AgentLoopContextArtifact`

扩展 `DirectCommandLoopResponse`：

* `context_packet?: AgentLoopContextArtifact`

新增函数：

* `listAgentLoopContexts(caseId)`
* `getAgentLoopContext(caseId, contextId)`

### 6.2 Command Center UI

在 `AI Direct Command Loop` result panel 中新增 `Context / Review Workbench` 区块：

* 显示 `context_id`、`rel_path`、`sha256`、`audit_id`。
* 显示 advisory notice：

```text
AI rationale / next_steps 是 advisory，不是 confirmed fact；confirmed facts 必须回到 Evidence ID 和 Command record。
```

* 每个 run-command step 显示：
  * step index
  * command_id
  * command_text
  * shell_type
  * exit_code
  * evidence_id
  * ai_reason
  * stdout/stderr/evidence rel paths
  * output_sha256
* stop step 显示 summary、next_steps 和 stop reason。
* 可刷新当前 Active Case 的 context list。

UI 文案使用中文 UI + English security terms。

## 7. Side Effects 与证据边界

本切片新增的 side effect 只有：

1. 写 context JSON artifact。
2. 写 `ai.context.saved` audit。

不写：

* Graph
* Task
* EvidenceRecord
* Command
* confirmed fact

Context packet 中出现的 `reason`、`summary`、`next_steps` 必须标记为 advisory。它们可以帮助人和后续 AI 理解，但不能直接作为 confirmed fact。

## 8. 测试策略

### 8.1 Backend

新增或扩展：

* `backend/tests/test_ai_context.py`
* `backend/tests/test_orchestrator.py`
* `backend/tests/test_api_p0.py`
* `backend/tests/test_smoke_portable_helpers.py`

覆盖：

1. `save_agent_loop_context` 写入 JSON、SHA256 和 `ai.context.saved` audit。
2. `run_ai_direct_command_loop` stopped path 返回 `context_packet`。
3. `llm_parse_error` path 也保存 context packet。
4. `max_steps_reached` path 也保存 context packet。
5. Context packet 包含 command step、AI reason、Evidence ID 和 rel paths。
6. Advisory fields 不写 Graph / Task / confirmed fact。
7. List/read API 只读返回 context packet。
8. 损坏 context JSON 在 list API 中返回 warning。
9. API response 不包含 MiniMax key 或 `.env` 内容。

### 8.2 Frontend

扩展：

`frontend/src/pages/__tests__/ui-state.test.mjs`

覆盖：

* API client exposes context packet/list/read contract。
* `CommandCenter` renders `Context / Review Workbench`。
* UI contains advisory copy。
* UI renders `context_id`、`ai.context.saved`、`Evidence ID`、`stdout_rel_path` / `stderr_rel_path`。

### 8.3 Portable Smoke

扩展 `scripts/smoke_portable.py`，在 existing fake MiniMax Agent Loop 后验证：

```text
ai_context_packet_exists=True
ai_context_rel_under_cases=True
ai_context_sha256_len=64
ai_context_audit_present=True
ai_context_step_breakdown_present=True
ai_context_reason_advisory=True
ai_context_list_status=200
ai_context_read_status=200
ai_context_no_graph_task_side_effect=True
```

## 9. 文档更新

更新：

* `docs/design/09_AI_ORCHESTRATOR.md`
* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

记录：

* AI Direct Command Context / Review Workbench v1 是 P1 能力。
* Context packet 是 deterministic artifact，不是 LLM 生成报告。
* AI rationale / next_steps 是 advisory，不是 confirmed fact。
* Full-Access Prototype 不变，不增加审批/限制/脱敏。

## 10. Acceptance Criteria

本切片完成条件：

1. Agent Loop stopped / parse error / max steps 三种 terminal path 都能保存 context packet。
2. Context packet 有 abs path、rel path、SHA256 和 audit ID。
3. Context packet 位于 `cases/<case_id>/ai/context/`。
4. Context packet 包含 objective、status、steps、AI reason、Evidence IDs、artifact paths 和 Progress Note。
5. List/read API 可读取 context packet。
6. Context APIs 只读，不调用 MiniMax，不执行命令。
7. UI 显示 Context / Review Workbench、context artifact、step breakdown 和 advisory notice。
8. Backend focused tests 通过。
9. Frontend UI-state tests 通过。
10. Frontend build 通过。
11. Portable smoke 输出 context evidence keys。
12. 状态矩阵记录新 P1 增量验证证据。

## 11. Fallback

如果实现中发现现有 Agent Loop 数据不足：

1. 允许补充“记录字段”，例如把已有 `reason`、rel paths、status 和 stop summary 写入 context packet。
2. 不允许改动 LLM 决策逻辑或加入审批 gate。
3. 若 UI 时间不足，优先完成 backend artifact + API + smoke，状态矩阵标记 UI pending；但首选仍是完整 v1。

## 12. Self-Review Notes

* Scope 已收窄为 deterministic context artifact + review UI。
* 没有新增命令限制、脱敏或审批。
* Context packet 不调用 LLM，不生成 confirmed fact。
* API list/read 是只读。
* Portable smoke 有明确 keys。
* 当前仓库不是 git repository，因此不包含 commit 步骤。
