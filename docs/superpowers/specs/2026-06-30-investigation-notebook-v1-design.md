# Investigation Notebook v1 Design

## 1. 背景

TraceUSB P0 和 P1 已经完成多个底座能力：

* Evidence 导入、IOC 提取、Evidence Search。
* Task Board、阻塞恢复、Case Status。
* Investigation Timeline。
* AI Recommendations。
* AI Direct Command Agent Loop。
* AI Direct Command Context / Review Workbench v1。
* Windows Quick Triage、Triage Correlation、Persistence Analysis。
* Progress Note、Final Report Draft、DOCX/PDF/Audit Export。

这些能力已经能独立运行，但目前仍分散在多个页面。操作员和后续 AI 想知道“现在调查到哪一步、有哪些关键证据、AI 上一步做了什么、下一步该做什么”时，需要在 Dashboard、Evidence Search、Command Center、AI Progress、Graph、Settings 等页面之间切换。

P1 下一步应补一个连接层，而不是继续做孤立功能。

## 2. Claude 外部审查摘要

Claude 建议下一切片选择 `Case Review / Investigation Notebook v1`，优先级高于独立 Task Drafting、Command Output Viewer、Scenario Narrative 或 Report Traceability 深化。

关键理由：

1. 当前真正瓶颈不是缺少单点能力，而是缺少一个把 Evidence / Timeline / AI Context / Tasks / Progress Note 串成调查推进流的 surface。
2. Notebook 是连接层，直接回答“现在到哪了、有什么证据、AI 上一步做了什么、下一步做什么”。
3. Task Drafting 是 Notebook 的自然组成，但不应单独做成大模块；v1 可只做 review-first Task Draft / Create。
4. Command Output Viewer、Scenario Narrative、Report Traceability 都是后续钻取或 polish，不是当前最大瓶颈。

Codex 综合判断：采纳 Notebook 方向，但严格收窄为 deterministic read-only aggregation surface。v1 不做富文本 notebook、不新建持久化 notebook 表、不调用 LLM、不自动写 Graph / Task / confirmed fact。唯一允许的写操作是用户在 Notebook 中显式 review 后调用既有 Task create API 创建 Task。

## 3. 目标

Investigation Notebook v1 目标是提供一个案件级聚合工作台，让操作员和 AI 快速读取当前调查状态。

核心问题：

1. 当前 case 的调查状态是什么。
2. 现有 Evidence、Command、Timeline、Task 和 Audit 中哪些最值得看。
3. 最近一次 AI Direct Command Agent Loop 做了什么。
4. 目前有哪些 blocker / next tasks。
5. 哪些 AI advisory 可以转成人工 review-first Task。

## 4. 非目标

本切片不做：

* 不做富文本编辑器、手写笔记、协作笔记或 notebook 持久化模型。
* 不新增 notebook database table。
* 不调用 MiniMax 或其他 LLM 生成叙事。
* 不自动创建 Task。
* 不自动写 Graph。
* 不创建 EvidenceRecord。
* 不把 AI rationale、summary、next_steps 或 recommendations 写成 confirmed fact。
* 不做独立 Command Output 全文 viewer。
* 不做 scenario narrative / demo story polish。
* 不做 report branding 或 layout polish。
* 不新增命令白名单、危险命令拦截、审批阻断或默认脱敏。

## 5. 后端设计

### 5.1 Notebook Aggregation Service

新增：

`backend/app/services/notebook.py`

核心函数：

```python
def build_case_notebook(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    ...
```

该函数只聚合现有只读来源：

* `build_case_status(runtime, case_id)`
* `build_case_timeline(runtime, case_id)` 或现有 Timeline read service
* `list_agent_loop_contexts(runtime, case_id)`
* `read_agent_loop_context(runtime, case_id, context_id)` 读取最近 context detail
* `list_evidence(runtime, case_id)`
* `list_tasks(runtime, case_id)`
* `list_commands(runtime, case_id)`

不得直接重写 confirmed fact 逻辑。Notebook 中的 confirmed / advisory / blocker 分类必须来自现有 service 输出，不重新推断事实。

### 5.2 Notebook Response Shape

`GET /api/cases/{case_id}/notebook` 返回：

```json
{
  "case_id": "CASE-...",
  "case": {
    "case_id": "CASE-...",
    "name": "...",
    "customer_name": "...",
    "status": "active"
  },
  "summary_counts": {
    "evidence": 33,
    "tasks": 4,
    "commands": 12,
    "graph_nodes": 10,
    "graph_edges": 11,
    "blockers": 1
  },
  "investigation_state": {
    "current_phase": "active_investigation",
    "has_blockers": true,
    "has_recent_ai_context": true,
    "has_progress_note": true
  },
  "blockers": [],
  "top_recommended_tasks": [],
  "task_groups": [],
  "recent_evidence": [],
  "recent_commands": [],
  "recent_ai_context": {
    "context_id": "AICTX-...",
    "objective": "...",
    "status": "stopped",
    "step_count": 2,
    "evidence_ids": ["EV-..."],
    "rel_path": "cases/.../ai/context/AICTX-....json",
    "advisory_fields": ["ai_reason", "summary", "next_steps"]
  },
  "timeline_highlights": [],
  "progress_note_markdown": "...",
  "advisory_task_drafts": [
    {
      "draft_id": "TASKDRAFT-AI-...",
      "title": "...",
      "source": "ai_context",
      "source_ref": "AICTX-...",
      "related_evidence_id": "EV-...",
      "advisory": true,
      "requires_explicit_create": true
    }
  ],
  "side_effects": {
    "writes_case_db": false,
    "writes_files": false,
    "writes_audit": false,
    "calls_llm": false,
    "executes_commands": false
  },
  "warnings": []
}
```

### 5.3 Investigation State

`investigation_state` 是 deterministic summary，不是 AI 判断。

建议规则：

* `has_blockers = len(blockers) > 0`
* `has_recent_ai_context = recent_ai_context is not None`
* `has_progress_note = bool(progress_note_markdown.strip())`
* `current_phase`：
  * `blocked`：存在 blocker 且没有 ready / in_progress task。
  * `active_investigation`：存在 ready / in_progress task 或 recent command。
  * `evidence_review`：有 Evidence 但没有 ready task。
  * `empty`：Evidence / Task / Command 基本为空。

这些标签只用于 UI navigation，不作为 confirmed fact。

### 5.4 Advisory Task Drafts

Notebook v1 可以从最近 AI context 或 Case Status 中生成 task draft，但必须是 deterministic projection，不调用 LLM。

允许来源：

* recent AI context 的 stop step `next_steps`
* Case Status 的 `top_recommended_tasks`
* AI Recommendations artifact 若已有现成 recommended tasks，可只读取最近 artifact metadata；v1 可先不接入该来源，避免扩大范围。

Task draft 约束：

* 只在 response 中返回，不落盘。
* `advisory=true`
* `requires_explicit_create=true`
* 用户点击创建时才调用既有 `POST /api/cases/{case_id}/tasks`
* 创建 Task 时复用既有 `source=ai_recommendation`，`source_ref` 记录 `AICTX-...` 或 draft ID
* 遵守现有 Task service 约束：`source=ai_recommendation` 创建时必须是 `ready`，且不设置 `related_evidence_id`
* Draft 可展示 `evidence_ids` 作为 advisory refs，但创建 Task 时不能伪造或自动绑定 Evidence ID

## 6. API 设计

新增：

`GET /api/cases/{case_id}/notebook`

约束：

* 只读。
* 不写 audit。
* 不调用 MiniMax。
* 不执行命令。
* 不写 Graph / Task / Evidence / Command / confirmed fact。
* case 不存在返回 404。
* 非法 `case_id` 返回 400。
* 所有 artifact 路径优先使用相对 `TRACEUSB_HOME` 路径恢复当前绝对路径。

写 Task 不新增专用 endpoint。前端复用现有：

`POST /api/cases/{case_id}/tasks`

Notebook UI 只负责预填 title / source / source_ref / related_evidence_id，并要求用户显式点击创建。

## 7. 前端设计

新增页面：

`frontend/src/pages/InvestigationNotebook.tsx`

修改：

* `frontend/src/api/client.ts`
* `frontend/src/App.tsx`
* 必要时复用现有 Traceability Drawer / Task create helpers。

### 7.1 UI Sections

Notebook 页面分区：

1. `Investigation Notebook`
   * case id / name / customer
   * summary counts
   * phase tags：`active_investigation`、`blocked`、`evidence_review`、`empty`

2. `当前状态 / Current State`
   * blockers
   * top recommended tasks
   * task group counts

3. `Recent AI Context`
   * context_id
   * objective
   * status
   * evidence IDs
   * context rel path
   * advisory notice：`AI rationale / next_steps 是 advisory`

4. `Timeline Highlights`
   * recent timeline events
   * kind / ref_id / Evidence IDs
   * no confirmed fact inference beyond existing timeline

5. `Evidence & Commands`
   * recent evidence
   * recent commands
   * rel paths and Evidence IDs

6. `Advisory Task Drafts`
   * draft title
   * source
   * source_ref
   * Evidence ID if available
   * button: `创建 Task`
   * explicit warning：`只在点击后创建 Task，不自动写入`

### 7.2 UI Boundaries

Notebook 是 review surface，不是 gate。

* 不阻止用户执行 AI Direct Command。
* 不要求审批才能运行命令。
* 不隐藏原始 Evidence 或 command output。
* 不把 advisory task draft 当成 Task，只有点击创建后才成为 Task。

## 8. Testing Strategy

### 8.1 Backend Tests

新增：

`backend/tests/test_notebook.py`

覆盖：

1. `GET /api/cases/{case_id}/notebook` 返回 200 和基本字段。
2. Notebook 聚合 `summary_counts`、`blockers`、`top_recommended_tasks`、`recent_evidence`、`recent_commands`。
3. 有 AI context 时返回 `recent_ai_context`。
4. 没有 AI context 时返回 `recent_ai_context=null`，不 500。
5. `advisory_task_drafts` 来自 context `next_steps`，但不写 Task。
6. 调用 notebook 前后 tasks / graph / audit 数量不变。
7. 404 case 返回 404。
8. advisory fields 不进入 confirmed facts。

### 8.2 Frontend UI-State Tests

扩展：

`frontend/src/pages/__tests__/ui-state.test.mjs`

检查：

* API client exposes `CaseNotebookResponse`。
* API client exposes `getCaseNotebook`。
* `App.tsx` mounts `InvestigationNotebook`。
* `InvestigationNotebook.tsx` renders:
  * `Investigation Notebook`
  * `Current State`
  * `Recent AI Context`
  * `Timeline Highlights`
  * `Advisory Task Drafts`
  * `AI rationale / next_steps 是 advisory`
  * `requires_explicit_create`
  * `createTask`

### 8.3 Portable Smoke

扩展 `scripts/smoke_portable.py`，在 Agent Loop context 和 Case Status 之后调用 notebook endpoint。

新增 keys：

```text
notebook_status=200
notebook_has_status_summary=True
notebook_has_recent_ai_context=True
notebook_has_next_tasks=True
notebook_has_timeline_highlights=True
notebook_task_draft_requires_explicit_create=True
notebook_advisory_not_confirmed=True
notebook_no_side_effect_on_read=True
```

Side-effect 验证：

1. notebook read 前读取 Graph / Tasks / Audit。
2. 调用 notebook。
3. notebook read 后再次读取 Graph / Tasks / Audit。
4. 比较 counts 和 IDs 不变。

## 9. 文档更新

更新：

* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

记录：

* Investigation Notebook v1 是 P1 read-only aggregation surface。
* Task Drafts 只在 response 中存在，必须人工显式创建。
* 不新增 notebook 持久层。
* 不调用 LLM。
* 不写 Graph / Task / confirmed fact，除用户显式点击创建 Task。

## 10. Acceptance Criteria

1. `GET /api/cases/{case_id}/notebook` 可用。
2. Notebook response 聚合 case status、blockers、tasks、recent evidence、recent commands、timeline highlights 和 recent AI context。
3. Notebook read 不改变 Graph / Task / Audit。
4. AI context 缺失时仍返回 200。
5. Advisory task drafts 不落盘，必须 `requires_explicit_create=true`。
6. UI 展示 Investigation Notebook 页面和关键分区。
7. UI 显示 advisory 边界和 explicit create 语义。
8. Backend focused tests 通过。
9. Frontend UI-state tests 通过。
10. Frontend build 通过。
11. Portable smoke 输出 notebook evidence keys。
12. 状态矩阵记录新 P1 增量验证证据。

## 11. Risks

1. **过度产品化成富文本 notebook**：v1 只做只读聚合，不做编辑器。
2. **AI advisory 被误读为 confirmed fact**：UI 和 API 都必须明确 advisory。
3. **Task draft 变成自动创建**：只允许用户显式点击走既有 Task create。
4. **重复实现 Case Status / Timeline 逻辑**：Notebook service 必须复用现有 service。
5. **聚合端点过重**：v1 使用 bounded recent lists 和 timeline highlights，不拉取无限 raw content。
6. **被误解为审批 gate**：Notebook 是 review surface，不阻断 command execution。

## 12. Self-Review Notes

* Scope 聚焦为 read-only aggregation surface。
* 唯一写操作复用 existing Task create，且必须显式点击。
* 没有新增命令限制、默认脱敏或审批阻断。
* 没有新增 LLM 调用。
* Portable smoke keys 明确。
* 当前仓库不是 git repository，因此不包含 commit 步骤。
