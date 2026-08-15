# Customer Reply Import / Blocker Recovery v1 Design

## 1. Background

TraceUSB P1 has already verified Customer Request / Interview Pack v1. That slice converts current blockers and waiting Tasks into Markdown / JSON request artifacts, but deliberately stops before tracking replies or changing Task state.

The remaining workflow gap is the reply side of blocker recovery:

1. Operator generates a Request Pack.
2. Customer provides logs, screenshots, topology notes, authorization text, or other supplemental information.
3. Operator imports that reply as Evidence through existing TraceUSB import paths.
4. TraceUSB should let the operator explicitly link that Evidence to the blocker Task / request item.
5. TraceUSB should show a deterministic resume hint.
6. Operator explicitly resumes the Task through the existing Task transition API.

This slice closes that loop without creating a customer communication platform.

## 2. Claude External Review Summary

Claude recommended `Customer Reply Import / Blocker Recovery v1` as the next P1 slice after Request Pack.

Key points:

1. Request Pack created the "ask customer" half of blocker recovery, while reply import and blocker resume remain loose.
2. This slice is higher value than Local RAG, Web Log Analysis, report polish, or Linux Quick Triage because it closes an already-started workflow.
3. v1 should reuse existing Evidence import and Task transition paths.
4. v1 should add only a lightweight explicit association between reply Evidence and blocker Task / request item.
5. The operator, not the system, should explicitly link the reply and explicitly resume the Task.
6. v1 must not add email, IM, ticket tracking, automatic matching, automatic resume, LLM calls, command restrictions, approval gates, default redaction, or confirmed fact creation.

Codex agrees. The correct P1 move is to close the blocker recovery loop before opening broader analysis surfaces.

## 3. Goal

Customer Reply Import / Blocker Recovery v1 provides an auditable bridge from customer reply Evidence to an existing blocker.

It should answer:

* Which reply Evidence was provided by the customer or field operator?
* Which blocker Task or Request Pack item does it address?
* Is the related Task still in a resumable blocking state?
* What exact existing Task transition should the operator call next?
* Where is the link artifact stored, and which audit event proves the association?

The feature is deterministic and manual-explicit:

* reply import uses existing Evidence import endpoints;
* link creation is a new explicit user action;
* Task resume still uses `POST /api/cases/{case_id}/tasks/{task_id}/transition`;
* no automatic status mutation happens during linking.

## 4. Non-Goals

This slice does not implement:

* email, IM, ticket, CRM, or customer portal sending;
* customer communication state such as sent / replied / overdue;
* automatic matching between reply text and request items;
* automatic Task transition or blocker clearing during link creation;
* LLM analysis, MiniMax calls, RAG indexing, or semantic matching;
* new command restrictions, dangerous-command blockers, approval gates, or default redaction;
* new Graph writes, confirmed facts, or EvidenceRecord mutation during link creation;
* report polish, Web Log Analysis, Local RAG, Linux Quick Triage, or rich request editing.

Customer replies are Evidence. They are not conclusions. Any later fact still needs normal Evidence ID backed analysis.

## 5. Approaches Considered

### Approach A: Store Link Only In Task Metadata

This would set `Task.related_evidence_id` and maybe update `source_ref`.

Pros:

* very small implementation;
* Task transition already accepts `new_evidence_id`;
* Case Status can show the related Evidence naturally.

Cons:

* `related_evidence_id` is a single field and may already point to the blocker source Evidence;
* overwriting it would lose context;
* linking would mutate Task before the operator has chosen to resume it;
* it does not preserve Request Pack item context.

### Approach B: Add A New Database Table

This would create a durable `blocker_recovery_links` table.

Pros:

* clean query model;
* supports multiple links per Task;
* easy future UI history.

Cons:

* heavier migration surface for a P1 slice;
* premature if v1 only needs link evidence and resume hint;
* increases schema complexity before real operator feedback.

### Approach C: Save Link Artifact + Audit Event

This writes a JSON artifact under the case workspace and appends `blocker.recovery.linked` audit.

Pros:

* preserves full link context without changing existing Task/Evidence schema;
* supports multiple links per Task;
* portable and traceable through absolute + `TRACEUSB_HOME` relative paths;
* consistent with AI context, Request Pack, report, and audit export patterns;
* Task state remains unchanged until explicit transition.

Cons:

* later UI history needs to read artifacts or audit details;
* not as query-friendly as a dedicated table.

Recommendation: use Approach C for v1. During explicit resume, the existing Task transition may receive `new_evidence_id`, allowing the resumed Task to record the reply Evidence when appropriate.

## 6. Backend Design

### 6.1 Service

Create:

`backend/app/services/blocker_recovery.py`

Public function:

```python
def link_reply_evidence_to_blocker(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
    task_id: str,
    request_pack_rel_path: str = "",
    request_item_id: str = "",
    request_item_source_ref: str = "",
    operator_note: str = "",
) -> dict[str, Any]:
    ...
```

The service must:

1. validate the case exists through the current `safe_case_dir` / case DB pattern;
2. validate `evidence_id` exists in the same case;
3. validate `task_id` exists in the same case;
4. if `request_pack_rel_path` is provided, validate it is a case-local Request Pack JSON file and, when `request_item_id` is provided, that the item exists in that pack;
5. build a deterministic resume hint;
6. save a link artifact;
7. append `blocker.recovery.linked` audit;
8. return artifact paths, SHA256, audit metadata, and side-effect flags.

The service must not call MiniMax, execute commands, write Graph, create Task, create Evidence, mutate Task status, or create confirmed facts.

### 6.2 Link Artifact

Save JSON artifacts to:

```text
cases/<case_id>/recovery/blocker-links/
```

Filename:

```text
blocker-recovery-link-<UTC>-<suffix>.json
```

Schema:

```json
{
  "schema_version": "traceusb.blocker_recovery_link.v1",
  "link_id": "BRLINK-20260701T000000Z-12345678",
  "case_id": "CASE-20260701-REPLY",
  "created_at": "2026-07-01T00:00:00+00:00",
  "reply_evidence": {
    "evidence_id": "EV-20260701-0009",
    "source_type": "customer_supplement",
    "stored_rel_path": "cases/CASE-20260701-REPLY/evidence/raw/EV-20260701-0009.txt",
    "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
  },
  "target": {
    "task_id": "TASK-ABC123",
    "task_status": "waiting_customer",
    "blocker_reason": "缺少 NAT Trace 所需 router NAT 日志。",
    "request_pack_rel_path": "cases/CASE-20260701-REPLY/reports/request-packs/customer-request-pack-20260701T000000Z-12345678.json",
    "request_item_id": "REQ-001",
    "request_item_source_ref": "TASK-ABC123",
    "request_item_category": "nat_trace"
  },
  "resume_hint": {
    "can_resume": true,
    "reason": "Task 当前为 waiting_customer，客户回复 Evidence 已关联，可由操作员显式 transition 到 ready。",
    "transition_endpoint": "/api/cases/CASE-20260701-REPLY/tasks/TASK-ABC123/transition",
    "recommended_payload": {
      "to_status": "ready",
      "new_evidence_id": "EV-20260701-0009",
      "note": "客户回复 Evidence 已关联，恢复 blocker Task。"
    }
  },
  "operator_note": "",
  "advisory": true,
  "confirmed_fact": false,
  "side_effects": {
    "writes_files": true,
    "writes_audit": true,
    "writes_task": false,
    "writes_graph": false,
    "writes_evidence_record": false,
    "writes_command": false,
    "creates_confirmed_fact": false,
    "calls_llm": false,
    "executes_commands": false,
    "auto_resumes_task": false
  },
  "warnings": []
}
```

`resume_hint.can_resume` should be true only when the Task status is `waiting_customer`, `waiting_authorization`, or `blocked`. For `ready`, `in_progress`, `completed`, `excluded`, or `failed`, return a hint that no automatic or recommended resume transition is needed.

### 6.3 Request Pack Validation

When `request_pack_rel_path` is provided:

* it must be relative to `TRACEUSB_HOME`;
* it must resolve inside `cases/<case_id>/`;
* it should end with `.json`;
* it must parse as JSON;
* `schema_version` must be `traceusb.customer_request_pack.v1`;
* `case_id` must match the route case;
* `request_item_id`, when supplied, must match an item in `items`.

When no Request Pack path is provided, the link still succeeds as Evidence-to-Task recovery. This keeps v1 usable when operators import customer replies before generating a pack.

### 6.4 Audit

Append:

```text
blocker.recovery.linked
```

Audit details include:

* `case_id`
* `link_id`
* `evidence_id`
* `task_id`
* `task_status`
* `request_pack_rel_path`
* `request_item_id`
* `request_item_source_ref`
* `artifact_abs_path`
* `artifact_rel_path`
* `artifact_sha256`
* `resume_can_resume`
* `source = deterministic_blocker_recovery_link`

The audit event is the durable case-history record that a reply was associated with a blocker.

## 7. API Design

Create:

`backend/app/api/blocker_recovery.py`

Router:

```text
POST /api/cases/{case_id}/blocker-recovery/link
```

Request:

```json
{
  "evidence_id": "EV-20260701-0009",
  "task_id": "TASK-ABC123",
  "request_pack_rel_path": "cases/CASE-20260701-REPLY/reports/request-packs/customer-request-pack-20260701T000000Z-12345678.json",
  "request_item_id": "REQ-001",
  "request_item_source_ref": "TASK-ABC123",
  "operator_note": "客户已补充 NAT 日志导出说明。"
}
```

Response:

```json
{
  "case_id": "CASE-20260701-REPLY",
  "link": {},
  "abs_path": "E:\\TraceUSB\\cases\\CASE-20260701-REPLY\\recovery\\blocker-links\\blocker-recovery-link-20260701T000000Z-12345678.json",
  "rel_path": "cases/CASE-20260701-REPLY/recovery/blocker-links/blocker-recovery-link-20260701T000000Z-12345678.json",
  "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "audit": {
    "action_type": "blocker.recovery.linked",
    "audit_id": "AUD-123"
  }
}
```

Errors:

* missing case or case DB: 404;
* missing Evidence or Task: 404;
* request pack path outside current case: 400;
* invalid Request Pack JSON or mismatched item ID: 400;
* invalid case ID: 400 through existing validation.

Do not add a generic PATCH endpoint. Resume remains:

```text
POST /api/cases/{case_id}/tasks/{task_id}/transition
```

with `to_status=ready` or `in_progress` and `new_evidence_id=<reply evidence>`.

## 8. Frontend Design

Update:

* `frontend/src/api/client.ts`
* `frontend/src/pages/InvestigationNotebook.tsx`
* `frontend/src/pages/__tests__/ui-state.test.mjs`

### 8.1 API Client

Add types and function:

```typescript
export interface BlockerRecoveryLinkRequest {
  evidence_id: string;
  task_id: string;
  request_pack_rel_path?: string;
  request_item_id?: string;
  request_item_source_ref?: string;
  operator_note?: string;
}

export interface BlockerRecoveryLinkResponse {
  case_id: string;
  link: {
    schema_version: string;
    link_id: string;
    reply_evidence: { evidence_id: string; source_type: string; stored_rel_path: string; sha256: string };
    target: { task_id: string; task_status: string; blocker_reason: string; request_item_id: string };
    resume_hint: {
      can_resume: boolean;
      reason: string;
      transition_endpoint: string;
      recommended_payload: { to_status: string; new_evidence_id: string; note: string };
    };
    advisory: boolean;
    confirmed_fact: boolean;
    side_effects: Record<string, boolean>;
    warnings: string[];
  };
  abs_path: string;
  rel_path: string;
  sha256: string;
  audit: { action_type: string; audit_id: string };
}

export async function linkBlockerRecoveryReply(
  caseId: string,
  request: BlockerRecoveryLinkRequest
): Promise<BlockerRecoveryLinkResponse> {
  ...
}
```

### 8.2 Investigation Notebook UI

Add a compact `Blocker Recovery` area near the existing Customer Request Pack panel.

The v1 UI should support:

* selecting a current blocking Task;
* entering a reply `Evidence ID` imported through Log Import / Browser Upload / Paste;
* optionally auto-filling `request_pack_rel_path`, `request_item_id`, and `request_item_source_ref` from the last generated Request Pack response in the current browser session;
* clicking `关联回复 Evidence`;
* showing link artifact rel path, SHA256, audit action, and resume hint;
* if `resume_hint.can_resume=true`, showing the recommended transition payload and a clear note that resume is explicit.

UI copy:

* `客户回复必须先导入为 Evidence。`
* `Blocker Recovery Link 是 advisory，不会自动恢复 Task，也不会写 confirmed fact。`
* `恢复任务请使用现有 Task transition；建议 payload 已在下方列出。`

v1 does not need a full file picker inside Notebook because Browser Upload and Paste already exist on Log Import.

## 9. Testing Strategy

### 9.1 Backend Tests

Create:

`backend/tests/test_blocker_recovery.py`

Cover:

1. linking customer reply Evidence to a `waiting_customer` Task returns HTTP/service success.
2. link artifact exists under `cases/<case_id>/recovery/blocker-links/`.
3. link artifact includes `schema_version=traceusb.blocker_recovery_link.v1`.
4. link artifact includes reply Evidence ID, Task ID, blocker reason, advisory true, confirmed_fact false.
5. `resume_hint.can_resume=true` for `waiting_customer`, `waiting_authorization`, and `blocked`.
6. link creation appends `blocker.recovery.linked` audit.
7. link creation does not mutate Task status.
8. link creation does not write Graph, Command, EvidenceRecord, or confirmed fact.
9. explicit Task transition with `new_evidence_id` after linking clears the current blocker.
10. missing Evidence returns 404 through API.
11. missing Task returns 404 through API.
12. request pack path traversal or other-case path is rejected.
13. mismatched `request_item_id` is rejected when a Request Pack path is supplied.
14. response and artifact do not contain `MiniMax_API_KEY` or any env key value used by tests.

### 9.2 Frontend UI-State Tests

Extend:

`frontend/src/pages/__tests__/ui-state.test.mjs`

Check:

* API client exposes `BlockerRecoveryLinkRequest`.
* API client exposes `linkBlockerRecoveryReply`.
* API path includes `/api/cases/${encodeURIComponent(caseId)}/blocker-recovery/link`.
* Investigation Notebook renders `Blocker Recovery`, `关联回复 Evidence`, `不会自动恢复 Task`, `confirmed fact`, and `Task transition`.

### 9.3 Portable Smoke

Extend:

`scripts/smoke_portable.py`

Smoke flow:

1. Load scenario with a `waiting_customer` blocker.
2. Generate Request Pack.
3. Import a customer reply via existing paste import using `source_type=customer_supplement`.
4. Link imported reply Evidence to the blocker Task and Request Pack item.
5. Verify link artifact, audit, and resume hint.
6. Verify the Task was not auto-resumed.
7. Explicitly resume the Task through existing transition API with `new_evidence_id`.
8. Verify blocker count decreases or the target Task no longer appears as a current blocker.
9. Verify reply Evidence is not a confirmed fact and no LLM call is required.

New smoke keys:

```text
reply_import_status=200
reply_evidence_id_present=True
blocker_link_status=200
blocker_link_artifact_exists=True
blocker_link_audit_present=True
blocker_link_resume_hint_present=True
blocker_recovery_resume_then_blocker_cleared=True
reply_not_auto_resumed=True
reply_advisory_not_confirmed=True
blocker_link_no_graph_command_side_effect=True
```

## 10. Documentation Updates

Update:

* `docs/design/05_TASK_SCHEDULER.md`
* `docs/design/09_AI_ORCHESTRATOR.md`
* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/11_REPORT_GENERATOR.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

Record:

* Customer replies are imported through existing Evidence import paths.
* The new link endpoint creates a case-local recovery link artifact and audit event.
* Link creation does not auto-resume Tasks.
* Resume uses the existing Task transition endpoint.
* Reply Evidence and link artifacts are advisory and not confirmed facts.
* The feature does not add command restrictions, approval gates, default redaction, LLM calls, or communication-state tracking.

## 11. Acceptance Criteria

1. Existing Evidence import supports customer reply input through `customer_supplement` or `customer_note`.
2. `POST /api/cases/{case_id}/blocker-recovery/link` is available.
3. The endpoint validates Evidence and Task belong to the current case.
4. The endpoint optionally validates Request Pack JSON and request item ID.
5. The endpoint saves a JSON link artifact under `cases/<case_id>/recovery/blocker-links/`.
6. The response includes current absolute path, `TRACEUSB_HOME` relative path, SHA256, and audit metadata.
7. `blocker.recovery.linked` audit is written.
8. The returned `resume_hint` gives the existing Task transition endpoint and payload.
9. Link creation does not transition Task status.
10. Explicit transition after linking can move `waiting_customer` to `ready` and clear current blocker.
11. Reply Evidence and link artifact keep `advisory=true` and `confirmed_fact=false`.
12. No MiniMax / LLM call occurs.
13. No PowerShell / cmd / Python host command is executed by link creation.
14. No Graph, Command, EvidenceRecord, or confirmed fact is written by link creation.
15. Frontend exposes the link action from Investigation Notebook with Chinese UI + English security terms.
16. Backend focused tests pass.
17. Frontend UI-state tests pass.
18. Frontend build passes.
19. Backend full tests pass.
20. Embedded portable build passes.
21. Portable smoke outputs blocker recovery evidence keys.
22. Status matrix records the verified P1 slice and checkpoint.

## 12. Risks

1. **Scope creep into communication tracking**: v1 only links already imported Evidence to an existing blocker.
2. **Accidental auto-resume**: link creation must not call `transition_task`; smoke must prove `reply_not_auto_resumed=True`.
3. **Overwriting Task Evidence context**: link creation must not overwrite `Task.related_evidence_id`; the later explicit transition can attach `new_evidence_id`.
4. **Request item instability**: `REQ-001` is stable only within a generated Request Pack. v1 stores both `request_pack_rel_path` and `request_item_id`.
5. **Path traversal**: Request Pack path validation must keep reads inside `cases/<case_id>/`.
6. **Advisory mistaken for confirmed fact**: response and UI must mark link and reply context as advisory.
7. **Secret exposure**: service must not read `.env`, config files, or environment variable values.
8. **Status matrix overclaiming**: only mark this slice verified after focused tests, full tests, frontend build, portable build, smoke, hygiene, and checkpoint pass.

## 13. Self-Review Notes

* The scope is one P1 workflow slice.
* It closes the Request Pack reply loop without opening RAG or communication workflow scope.
* It reuses existing Evidence import and Task transition endpoints.
* It adds no new database table.
* It preserves Initial Full-Access Prototype boundaries.
* It keeps confirmed facts Evidence ID gated and does not promote reply text to fact.
* It includes backend, frontend, smoke, docs, and checkpoint acceptance.
