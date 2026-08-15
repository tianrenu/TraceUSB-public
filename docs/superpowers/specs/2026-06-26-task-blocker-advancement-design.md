# Task / Blocker Advancement Design

Date: 2026-06-26

Status: user-approved design direction; pending written-spec review

Claude review references:

- `logs/claude_reviews/20260626-task-blocker-advancement-followup-request.md`
- `logs/claude_reviews/20260626-task-blocker-advancement-followup-review.md`
- `logs/claude_reviews/20260626-task-blocker-spec-review-request.md`
- `logs/claude_reviews/20260626-task-blocker-spec-review-review.md`

## 1. Goal

This slice completes the P0 Task / Blocker advancement loop needed by the TraceUSB demo path:

`生成客户询问任务 -> 导入补充资料 -> 恢复 Task -> 继续定位主机 -> 生成 AI 阶段推进记录`

The feature must let a human create Tasks, transition blocked or waiting Tasks back into executable states, edit non-status metadata, and save a deterministic Progress Note artifact. It must preserve the Initial Full-Access Prototype boundary: no command whitelists, no default redaction, no approval blockers, and no automatic AI writes.

## 2. Scope

In scope:

- `POST /api/cases/{case_id}/tasks` for Task creation.
- `POST /api/cases/{case_id}/tasks/{task_id}/transition` as the only status mutation path.
- `PATCH /api/cases/{case_id}/tasks/{task_id}/metadata` for non-status metadata updates only.
- `POST /api/cases/{case_id}/reports/progress-note` for deterministic Progress Note artifact saving.
- `TaskRecord.source` and `TaskRecord.source_ref` fields.
- A minimal idempotent SQLite compatibility check for existing `tasks` tables that lack `source` / `source_ref`.
- Status transition validation and `409 Conflict` responses for invalid transitions.
- Current blocker aggregation fix in `build_case_status`.
- Frontend actions for explicit human Task creation and Task transition.
- Audit events for all write actions.

Out of scope:

- Generic arbitrary-field `PATCH`.
- Multi-Evidence Task references or association tables.
- AI automatically creating Tasks, Graph nodes, or Commands.
- Task dependencies, subtasks, assignee, SLA, due dates, or priority automation.
- Reopening `completed` or `excluded` Tasks.
- LLM-enhanced Progress Note generation, template editing, Word/PDF export.
- Task delete or soft-delete.
- Modifying, deleting, or compressing existing audit events.

## 3. Architecture

Add a dedicated backend Task service instead of extending `upsert_task_records` for partial updates. Existing `upsert_task_records` is suitable for sample/import upserts, but it overwrites `title` and can clear `blocker_reason` when fields are omitted. The new service owns human-facing Task mutation semantics.

`update_task_metadata(...)` must use `session.get(TaskRecord, task_id)` and assign only fields that were explicitly supplied by the request. It must not call `upsert_task_records` or any helper that rewrites omitted fields.

Recommended backend shape:

- `backend/app/services/tasks.py`
  - `create_task(...)`
  - `transition_task(...)`
  - `update_task_metadata(...)`
  - `ensure_task_schema_compatibility(...)`
  - transition matrix constants and domain exceptions
- `backend/app/api/tasks.py`
  - FastAPI request/response models
  - HTTP translation for 400 / 404 / 409
- `backend/app/services/reports.py`
  - `save_progress_note_artifact(...)`
- `backend/app/api/reports.py`
  - deterministic report artifact endpoint

`backend/app/main.py` must include the new routers.

## 4. Database Changes

Extend `TaskRecord`:

```python
source: str = "manual"
source_ref: str = ""
```

Allowed `source` values for P0:

- `manual`
- `ai_recommendation`
- `graph_node`
- `nat_trace`

`related_evidence_id` remains a single optional string for P0. API responses can continue exposing it as a single field; blocker objects may keep `evidence_ids` arrays by wrapping the single value. Multi-Evidence references are a later schema change.

Migration expectation:

- New case databases should create the new columns through SQLModel metadata.
- `samples/scenarios/multi-hop-trace-001/` does not contain a committed `case.db`; it is generated at load time, so sample source files do not require migration.
- Existing runtime case databases under `cases/` may already contain a `tasks` table without the new columns. `SQLModel.metadata.create_all()` will not add columns to an existing table.
- Implement a minimal idempotent compatibility helper for this slice only:
  - inspect `PRAGMA table_info(tasks)`;
  - if `source` is missing, run `ALTER TABLE tasks ADD COLUMN source TEXT NOT NULL DEFAULT 'manual'`;
  - if `source_ref` is missing, run `ALTER TABLE tasks ADD COLUMN source_ref TEXT NOT NULL DEFAULT ''`;
  - call this helper before any TaskRecord read/write path that may touch an existing case database, including `list_tasks(...)`, `build_case_status(...)` through its existing read path, and the new Task service.
- Do not build a general migration framework in this slice.

P0 assumes single-user, mostly serial writes to one case database. Do not add broad SQLite write-lock orchestration or retry infrastructure in this slice.

## 5. API Contracts

### 5.1 Create Task

`POST /api/cases/{case_id}/tasks`

Request:

```json
{
  "title": "确认路由器 NAT 日志导出方式",
  "status": "ready",
  "priority": 50,
  "blocker_reason": "",
  "related_evidence_id": "EV-20260624-0001",
  "source": "manual",
  "source_ref": ""
}
```

Rules:

- `title` is required and must be nonempty after trimming.
- `task_id` is always backend-generated and the request body must not accept `task_id`.
- Human-created Task IDs use an unambiguous non-upsert format such as `TASK-{uuid4().hex[:12]}`. The implementation may include a narrower internal test seam, but public API callers cannot provide IDs.
- `status` defaults to `ready`.
- If `status` is `waiting_customer`, `waiting_authorization`, or `blocked`, `blocker_reason` is required.
- `related_evidence_id`, when provided, must exist in the same case.
- `source` defaults to `manual` and must be one of the allowed P0 values.
- If `source == "ai_recommendation"`, `status` must be `ready`; the endpoint must reject attempts to create an AI-sourced blocked/completed fact.
- If `source == "ai_recommendation"`, `related_evidence_id` must be empty at creation time. Evidence association for AI-sourced Tasks requires a later explicit human metadata update or transition with `new_evidence_id`.
- `source_ref` may hold a recommendation artifact relative path or other stable source reference.

Response:

```json
{
  "task": {
    "task_id": "TASK-...",
    "case_id": "CASE-...",
    "title": "...",
    "status": "ready",
    "priority": 50,
    "blocker_reason": "",
    "related_evidence_id": "EV-...",
    "source": "manual",
    "source_ref": "",
    "created_at": "...",
    "updated_at": "..."
  },
  "audit": {
    "action_type": "task.created"
  }
}
```

Audit:

- `task.created`
- Details include `case_id`, `task_id`, `title`, `status`, `priority`, `blocker_reason`, `related_evidence_id`, `source`, and `source_ref`.

### 5.2 Transition Task

`POST /api/cases/{case_id}/tasks/{task_id}/transition`

Request:

```json
{
  "to_status": "ready",
  "blocker_reason": "",
  "note": "客户已补充 NAT 日志导出方式",
  "new_evidence_id": "EV-20260624-0012"
}
```

Rules:

- This is the only endpoint that may change `status`.
- Same-status transitions are rejected with `409 Conflict`.
- Invalid transitions are rejected with `409 Conflict`.
- The error detail includes `allowed_to_status`.
- Entering `waiting_customer`, `waiting_authorization`, or `blocked` requires a nonempty `blocker_reason`. The request value wins; if absent, existing `task.blocker_reason` may satisfy the requirement.
- Leaving `waiting_customer`, `waiting_authorization`, or `blocked` clears `blocker_reason`.
- `new_evidence_id`, when present, must exist in the same case.
- `new_evidence_id` write semantics:
  - if the Task currently has no `related_evidence_id`, set `related_evidence_id = new_evidence_id`;
  - if the Task already has `related_evidence_id`, preserve the existing value and record `new_evidence_id` only in `task.transitioned` audit details;
  - this avoids losing the original Evidence association while still making resume evidence traceable.
- `note` is audit-only metadata.
- `resume` is semantic behavior inside transition: a blocked/waiting Task moving to `ready` or `in_progress` with optional `new_evidence_id`.

Response:

```json
{
  "task": {
    "task_id": "TASK-...",
    "status": "ready",
    "blocker_reason": "",
    "related_evidence_id": "EV-..."
  },
  "from_status": "waiting_customer",
  "to_status": "ready",
  "allowed_next_status": ["in_progress", "blocked", "waiting_customer", "waiting_authorization", "excluded"],
  "audit": {
    "action_type": "task.transitioned"
  }
}
```

Audit:

- `task.transitioned`
- Details include `case_id`, `task_id`, `from_status`, `to_status`, `previous_blocker_reason`, `blocker_reason`, `note`, `new_evidence_id`, and `source`.

### 5.3 Metadata Update

`PATCH /api/cases/{case_id}/tasks/{task_id}/metadata`

Request fields:

```json
{
  "title": "新的 Task 标题",
  "priority": 80,
  "blocker_reason": "等待客户补充路由器登录方式",
  "related_evidence_id": "EV-20260624-0003",
  "source_ref": "cases/.../recommendations.md"
}
```

Rules:

- This endpoint must not accept or mutate `status`.
- All fields are optional, but the request must contain at least one supported metadata field.
- Omitted fields are preserved.
- Empty `title` is rejected.
- `priority` must be an integer from 0 to 100. This is display/sorting metadata only; it must not trigger scheduling automation.
- `related_evidence_id`, when provided, must exist in the same case.
- `blocker_reason` may be edited only while current status is `waiting_customer`, `waiting_authorization`, or `blocked`; for non-blocking statuses it must stay empty and cannot be set through metadata update.
- `source` should not be changed here in P0. Source is creation provenance, not mutable workflow metadata.

Audit:

- `task.updated`
- Details include `case_id`, `task_id`, changed fields, and before/after values for changed metadata.

### 5.4 Save Progress Note Artifact

`POST /api/cases/{case_id}/reports/progress-note`

Rules:

- Build current status with `build_case_status(runtime, case_id)`.
- Use `status["progress_note_markdown"]`.
- Do not call MiniMax or any cloud LLM.
- Save to `cases/<case_id>/reports/progress-notes/progress-note-<timestamp>.md`.
- Return both current absolute path and relative path to `TRACEUSB_HOME`.

Response:

```json
{
  "case_id": "CASE-...",
  "markdown": "# AI 阶段推进记录\n...",
  "abs_path": "E:\\TraceUSB\\cases\\CASE-...\\reports\\progress-notes\\progress-note-20260626T120000Z.md",
  "rel_path": "cases/CASE-.../reports/progress-notes/progress-note-20260626T120000Z.md",
  "audit": {
    "action_type": "report.progress_note.saved",
    "audit_id": "AUD-..."
  }
}
```

Audit:

- `report.progress_note.saved`
- Details include `case_id`, `abs_path`, `rel_path`, and a markdown SHA256 or file size if cheap to compute.

## 6. Status Transition Matrix

Allowed transitions:

| From | To |
| --- | --- |
| `ready` | `in_progress`, `blocked`, `waiting_customer`, `waiting_authorization`, `excluded` |
| `in_progress` | `completed`, `failed`, `blocked`, `waiting_customer`, `waiting_authorization` |
| `waiting_customer` | `ready`, `in_progress`, `excluded` |
| `waiting_authorization` | `ready`, `in_progress`, `excluded` |
| `blocked` | `ready`, `in_progress`, `excluded` |
| `failed` | `ready`, `in_progress` |
| `completed` | terminal in P0 |
| `excluded` | terminal in P0 |
| `other` | `ready`, `in_progress` |

Invalid transition behavior:

- Return `409 Conflict`.
- Response body uses FastAPI `HTTPException(detail={...})`, so the client receives the object under `detail`.
- `detail` includes:

```json
{
  "detail": {
    "error": "invalid_task_transition",
    "from_status": "completed",
    "to_status": "ready",
    "allowed_to_status": []
  }
}
```

Business validation errors, such as missing `blocker_reason` or nonexistent Evidence IDs, should return 400. Pydantic schema/type validation may remain FastAPI's default 422.

The transition matrix applies to the new human-facing `transition_task(...)` service and API. Existing system-internal deterministic flows such as NAT Trace sample/import helpers may be left as-is for P0 if they currently write task states directly; do not expand this slice into a NAT Trace refactor unless a failing test proves it is required.

## 7. Current Blocker Aggregation

`audit_events` are append-only history. Current blockers must be derived primarily from current Task state.

`case_status._build_blockers()` must be changed as follows:

1. Build a `task_by_id` map from current tasks.
2. Add `task_blocker` entries only for tasks whose status is one of:
   - `waiting_customer`
   - `waiting_authorization`
   - `blocked`
3. A task with a nonempty `blocker_reason` but non-blocking status should not be counted as a current blocker. The transition service clears blocker reasons when leaving blocker status; this rule prevents stale data from inflating blocker counts.
4. Track task IDs already represented by `task_blocker`.
5. For historical audit events whose `action_type` ends with `.blocked`:
   - If `details.task_id` matches a known current Task that is no longer blocked/waiting and has empty `blocker_reason`, skip it.
   - If `details.task_id` matches a known current blocked/waiting Task, skip it because the Task already produced the current blocker.
   - If `details.task_id` is missing, empty string, or references an unknown Task, keep it as `audit_blocker` because the current state cannot disprove it.
6. Do not delete or alter any audit events.

Implementation must use `task_id` as the dedupe key and maintain a `represented_task_ids` set for current task blockers. Add a regression test where the same Task has multiple historical `.blocked` audit events and is now resumed; current blocker count must be zero while audit history remains.

This fixes stale blocker display while preserving audit history.

## 8. Frontend Behavior

Dashboard / Task Board:

- Show transition actions on each Task based on current status.
- The first implementation may expose allowed actions as buttons or a compact status selector, but illegal status choices should be disabled before submission when allowed status data is available.
- User must provide `blocker_reason` before moving a Task into `waiting_customer`, `waiting_authorization`, or `blocked`.
- Entering a blocker/waiting status must use a confirmation modal or secondary form that collects `blocker_reason` before submitting. Do not use a bare immediate-submit dropdown for these statuses.
- After any create/update/transition, refetch `GET /api/cases/{case_id}/status`.
- Show backend `409` transition errors with `allowed_to_status` if returned.
- If multiple refetches overlap, the UI should keep the latest request result and avoid stale response overwrite.
- Keep Chinese UI with English security terms: Task, Blocker, Evidence ID, Progress Note.

AI Recommendations:

- Keep recommendations advisory by default.
- Add an explicit human action such as `创建 Task` beside a Recommended Task.
- Creating a Task from AI Recommendations sends `source = "ai_recommendation"` and `source_ref` pointing to the recommendation artifact relative path when available.
- The action must not auto-run recommended commands and must not auto-create Graph nodes.

Progress Note:

- Add an action in the report/progress-note UI to save the deterministic Progress Note artifact.
- Display returned `rel_path` and optionally `abs_path`.
- Do not send the Progress Note through MiniMax for this endpoint.

## 9. Error Handling

- Missing case or missing case database: 404.
- Missing task: 404.
- Invalid `case_id`: 400 using existing case validation.
- Business validation failures, including unsupported metadata fields: 400.
- Pydantic schema/type failures: FastAPI default 422.
- Invalid transition or same-status transition: 409 with `allowed_to_status`.
- Missing `blocker_reason` when entering blocker status: 400.
- Nonexistent `related_evidence_id` or `new_evidence_id`: 400.
- MiniMax configuration is irrelevant to this slice except AI Recommendations display; the Progress Note artifact endpoint must work without MiniMax.

## 10. Testing and Acceptance

Backend service tests:

- Create manual Task writes `TaskRecord` and `task.created` audit.
- Public create requests cannot provide `task_id`; generated IDs use the `TASK-...` format and do not overwrite existing Tasks.
- Create AI Recommendation Task stores `source` and `source_ref`, forces or validates `ready`, and writes provenance in audit.
- Create AI Recommendation Task rejects nonempty `related_evidence_id`.
- Create Task rejects nonexistent `related_evidence_id`.
- Existing case databases whose `tasks` table lacks `source` / `source_ref` are upgraded by the minimal compatibility helper before Task reads/writes.
- Transition `waiting_customer -> ready` clears `blocker_reason`, preserves audit history, and writes `task.transitioned`.
- Transition with `new_evidence_id` writes it to `related_evidence_id` only when the Task does not already have an Evidence association; otherwise it preserves the original field and records the new ID in audit.
- Transition `ready -> waiting_customer` requires `blocker_reason`.
- Transition `completed -> ready` returns/reports invalid transition and leaves DB unchanged.
- Same-status transition is rejected.
- Metadata update preserves omitted fields and never mutates `status`.
- Metadata update does not reuse `upsert_task_records` in a way that clears missing fields.
- Current blocker aggregation suppresses stale `.blocked` audit after the matching Task is resumed.
- Current blocker aggregation suppresses multiple historical `.blocked` audit events for the same resumed Task.
- Unknown-task `.blocked` audit remains as `audit_blocker`.
- Progress Note artifact endpoint saves a Markdown file, returns abs/rel paths, writes `report.progress_note.saved`, and performs no LLM call.

API tests:

- Task create happy path.
- Task transition happy path.
- Metadata update happy path.
- Invalid transition returns 409 and `detail.allowed_to_status`.
- Missing case/task returns 404.
- Progress Note artifact response includes `markdown`, `abs_path`, `rel_path`, and audit metadata.

Frontend checks:

- Dashboard Task mutation refetches Case Status.
- UI opens a confirmation modal or secondary form to collect blocker reason before blocker transitions.
- AI Recommendations only creates Task after explicit click.
- Recommended Commands remain read-only and are not auto-run.
- Saved Progress Note path is visible.

Portable smoke:

- Load `samples/scenarios/multi-hop-trace-001`.
- Create a new manual Task.
- Move a Task to `waiting_customer`.
- Resume it to `ready` with a new Evidence ID.
- Confirm Dashboard blocker count drops.
- Save deterministic Progress Note and confirm file exists under the case directory.

## 11. Pre-Implementation Verification

Before writing the implementation plan, Codex should confirm:

- Whether any existing runtime `case.db` files in `cases/` lack `tasks.source` / `tasks.source_ref`; current workspace evidence shows `cases/CASE-20260624-demo/case.db` exists and its `tasks` table lacks both columns.
- The sample scenario directory `samples/scenarios/multi-hop-trace-001/` contains source files only and no committed `case.db`, so sample load creates the database at runtime.
- Evidence existence checks validate both primary key existence and same-case ownership.
- New routers should follow the existing `backend/app/main.py` `include_router(...)` pattern.
- NAT Trace internal task completion is not refactored unless a focused test proves it is required for this slice.

## 12. Documentation Updates During Implementation

When implementation lands, update these project docs if behavior differs or is now implemented:

- `docs/design/05_TASK_SCHEDULER.md`
- `docs/design/10_UI_WORKFLOW.md`
- `docs/design/11_REPORT_GENERATOR.md`
- `docs/design/18_P0_DATABASE_SCHEMA.md`
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`

Do not document API keys, secrets, `.env` contents, or credential-bearing logs.

## 13. Codex Recommendation

Proceed with this slice exactly as:

`create + transition + metadata-update + deterministic Progress Note artifact`

Do not implement a generic Task PATCH. The transition endpoint is the single status mutation gate, and current blocker truth comes from current Task state, not historical audit events.
