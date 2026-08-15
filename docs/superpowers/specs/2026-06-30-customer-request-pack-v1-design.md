# Customer Request / Interview Pack v1 Design

## 1. Background

TraceUSB P0 and P1 now cover the core investigation loop:

* Evidence import, IOC extraction, NAT Trace, Windows Quick Triage, task advancement, blockers, AI recommendations, Agent Loop context, Investigation Notebook, and Artifact Viewer are implemented.
* Investigation Notebook answers "where are we now" and shows current blockers, recent AI context, Timeline highlights, Evidence, Commands, and Advisory Task Drafts.
* Artifact Viewer lets the operator inspect raw Evidence and command outputs in place.

The remaining workflow gap is blocker recovery. TraceUSB can create `waiting_customer` tasks and show blockers, but the operator still has to manually write the actual customer-facing request list. In real incident response, converting blockers into a clear "please provide/confirm these items" pack is a repeated operational task.

Customer Request / Interview Pack v1 closes that gap with a deterministic artifact generated from the current case state.

## 2. Claude External Review Summary

Claude recommended Candidate 1: `Customer Request / Interview Pack v1`.

Key points:

1. It closes the only remaining demo-mainline step that still depends on manual writing: `asset unclear -> customer request -> supplemental evidence -> task recovery`.
2. It can reuse existing Case Status blockers, `waiting_customer` tasks, NAT ambiguity semantics, report artifact persistence, SHA256, relative paths, and audit logging.
3. It is narrower and more verifiable than Local RAG, Web Log Analysis, Linux Quick Triage, report polish, or richer mapping wizard work.
4. v1 should be deterministic, no LLM, no email sending, no reply state machine, and no confirmed fact creation.

Codex agrees. This slice should be a small, auditable artifact generator rather than a customer communication platform.

Ranked next-slice order:

1. Customer Request / Interview Pack v1
2. Local RAG / Case Knowledge Retrieval v1
3. Web Log Analysis v1
4. Advanced Report Template / Branding v1
5. Richer Mapping Wizard / Vendor Templates v2
6. Linux Quick Triage v1

## 3. Goal

Customer Request / Interview Pack v1 generates a case-local request pack for the customer or 现场人员.

The pack should answer:

* 当前哪些 blocker 需要客户补充资料？
* 哪些 `waiting_customer` / `waiting_authorization` / `blocked` Task 需要客户动作？
* NAT Trace 是否因为多个 downstream host candidates、缺少 NAT / DHCP / firewall Evidence 或时间不确定而阻塞？
* 每个 request item 的来源是什么，如何追溯到 Task、blocker、Evidence ID 或 audit event？

The output is:

* human-readable Markdown;
* machine-readable JSON;
* both saved under the current case workspace;
* both returned with current absolute paths, `TRACEUSB_HOME` relative paths, SHA256, size, and audit metadata.

## 4. Non-Goals

This slice does not implement:

* email, IM, ticket, CRM, or customer portal sending;
* customer reply tracking or a communication state machine;
* rich text editing or human-written notes;
* LLM wording, MiniMax calls, or AI rewriting;
* automatic Task transition after generating the pack;
* automatic Graph / Task / Evidence / Command writes except the artifact save audit;
* confirmed fact creation;
* default redaction or masking;
* command restrictions, dangerous-command blockers, or approval gates;
* Web Log Analysis, Local RAG, Linux Quick Triage, report branding, or Mapping Wizard v2.

Customer answers should continue to enter TraceUSB through existing Evidence import paths, such as pasted `customer_note`, uploaded files, ZIP bundles, or later field-specific import flows.

## 5. Backend Design

### 5.1 Service

Create:

`backend/app/services/request_pack.py`

Core public functions:

* `build_customer_request_pack(runtime: RuntimePaths, case_id: str) -> dict[str, Any]`
* `save_customer_request_pack_artifact(runtime: RuntimePaths, case_id: str) -> dict[str, Any]`

`build_customer_request_pack` is deterministic and read-only. It composes existing case read services:

* `build_case_status(runtime, case_id)` for blockers, task groups, case metadata, and summary counts;
* `list_tasks(runtime, case_id)` if more task detail is needed;
* `list_audit_events(runtime, case_id)` for historical `.blocked` events and NAT Trace blocker details already surfaced by Case Status;
* `read_graph(runtime, case_id)` only for `QuestionNode` context if useful and low-cost.

v1 should not call `run_nat_trace` during pack generation, because request pack generation must not mutate or re-run analysis. It should only restate current case records.

### 5.2 Request Item Model

Each request item should be structured as:

```json
{
  "item_id": "REQ-001",
  "category": "nat_trace",
  "priority": 90,
  "question": "请客户补充通报时间段的路由器 NAT 日志，或确认多个 downstream host candidates 中哪台主机实际通信。",
  "why_needed": "NAT Trace 当前无法得到 high-confidence unique downstream host。",
  "source_type": "task_blocker",
  "source_ref": "TASK-NAT-TRACE-BLOCKED",
  "task_id": "TASK-NAT-TRACE-BLOCKED",
  "evidence_ids": [],
  "advisory": true,
  "confirmed_fact": false
}
```

Fields:

* `item_id`: stable within one generated pack, ordered by priority and source.
* `category`: one of `nat_trace`, `customer_info`, `authorization`, `missing_evidence`, `host_triage`, `other`.
* `priority`: derived from source task priority when available; otherwise deterministic defaults.
* `question`: customer-facing request text using "请提供 / 请确认 / 请授权" wording.
* `why_needed`: short investigation reason, not a conclusion.
* `source_type`: `task_blocker`, `audit_blocker`, `question_node`, or `case_gap`.
* `source_ref`: task ID, audit ID, graph node ID, or deterministic gap key.
* `task_id`: optional related task.
* `evidence_ids`: source Evidence IDs when available.
* `advisory=true`: request items are advisory workflow items.
* `confirmed_fact=false`: request items must never become confirmed facts.

### 5.3 Deterministic Item Extraction

v1 should extract request items from:

1. Current blockers from `build_case_status()["blockers"]`.
2. Tasks in `waiting_customer`, `waiting_authorization`, or `blocked`.
3. Audit blocker details already represented as current blockers, especially `nat_trace.blocked`.
4. `QuestionNode` records whose status is `waiting_customer`.

Rules:

* If a blocker has `type=task_blocker` and a `task_id`, generate one request item tied to that task.
* If the blocker message or title contains NAT Trace signals such as `NAT Trace`, `downstream host`, `router_nat`, `dhcp_inventory`, `firewall_log`, `ambiguous_downstream_hosts`, or `多个 downstream host candidates`, classify as `nat_trace`.
* If status is `waiting_authorization`, classify as `authorization`.
* If the message mentions missing Evidence source types, classify as `missing_evidence`.
* Otherwise classify as `customer_info` or `other`.
* Deduplicate by `(category, source_ref, normalized question)`.

If no requestable blockers exist, return a valid pack with an empty `items` list and an operator note:

```text
当前没有需要客户补充的 blocker。请继续 Review Evidence、Task 和 Command 输出。
```

### 5.4 Markdown Artifact

Markdown title:

```markdown
# 客户询问清单 / Customer Request Pack
```

Required sections:

1. `Case Summary`
   * Case ID
   * Case Name
   * Customer
   * Generated At UTC
   * Evidence / Task / Command / Blocker counts
2. `Request Items`
   * ordered list of questions;
   * each item shows category, priority, source ref, task ID, Evidence IDs, and why needed.
3. `Context for Customer`
   * short deterministic paragraph explaining that these are missing inputs needed to continue investigation.
4. `How to Respond`
   * ask customer to provide files/logs as attachments or text;
   * tell operator to import responses into TraceUSB as `customer_note`, `customer_supplement`, or relevant log source type.
5. `Traceability`
   * compact table: item ID, source type, source ref, task ID, Evidence IDs.

Markdown must use escaping similar to report generation helpers to avoid broken tables or multiline injection. Initial Full-Access Prototype means no default data redaction, but the pack must not read or include `MiniMax_API_KEY`, `.env`, config files, or environment variable values.

### 5.5 JSON Artifact

JSON shape:

```json
{
  "schema_version": "traceusb.customer_request_pack.v1",
  "case_id": "CASE-20260630-REQUEST",
  "generated_at": "2026-06-30T00:00:00+00:00",
  "summary_counts": {},
  "items": [],
  "side_effects": {
    "writes_case_db": false,
    "writes_files": true,
    "writes_audit": true,
    "calls_llm": false,
    "executes_commands": false,
    "writes_graph": false,
    "writes_tasks": false,
    "creates_confirmed_fact": false
  },
  "warnings": []
}
```

The JSON artifact is for AI recovery, future RAG, and regression tests.

### 5.6 Save Semantics

`save_customer_request_pack_artifact` writes both artifacts to:

```text
cases/<case_id>/reports/request-packs/
```

Files:

```text
customer-request-pack-<UTC>-<suffix>.md
customer-request-pack-<UTC>-<suffix>.json
```

It appends audit:

```text
report.request_pack.saved
```

Audit details include:

* `case_id`
* `md_abs_path`
* `md_rel_path`
* `md_sha256`
* `json_abs_path`
* `json_rel_path`
* `json_sha256`
* `item_count`
* `source = deterministic_customer_request_pack`

This is an expected write. It must not write Graph, Task, EvidenceRecord, Command, confirmed fact, or AI context.

## 6. API Design

Add to `backend/app/api/reports.py`:

```text
POST /api/cases/{case_id}/reports/request-pack
```

Response:

```json
{
  "case_id": "CASE-20260630-REQUEST",
  "markdown": "# 客户询问清单 / Customer Request Pack\n",
  "pack": {},
  "md_abs_path": "E:\\TraceUSB\\cases\\CASE-20260630-REQUEST\\reports\\request-packs\\customer-request-pack-20260630T000000Z-12345678.md",
  "md_rel_path": "cases/CASE-20260630-REQUEST/reports/request-packs/customer-request-pack-20260630T000000Z-12345678.md",
  "md_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "json_abs_path": "E:\\TraceUSB\\cases\\CASE-20260630-REQUEST\\reports\\request-packs\\customer-request-pack-20260630T000000Z-12345678.json",
  "json_rel_path": "cases/CASE-20260630-REQUEST/reports/request-packs/customer-request-pack-20260630T000000Z-12345678.json",
  "json_sha256": "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
  "audit": {
    "action_type": "report.request_pack.saved",
    "audit_id": "AUDIT-20260630T000000Z-12345678"
  }
}
```

Errors:

* missing case or case DB: 404;
* invalid case ID: 400 through existing path validation;
* write failures: 500 via normal FastAPI error behavior.

Constraints:

* deterministic;
* no MiniMax / LLM call;
* no command execution;
* no new command restrictions, default redaction, or approval gate;
* no Graph / Task / Evidence / Command writes;
* request items are advisory and not confirmed facts.

## 7. Frontend Design

Add client types and function in:

`frontend/src/api/client.ts`

```typescript
export interface CustomerRequestPackItem {
  item_id: string;
  category: string;
  priority: number;
  question: string;
  why_needed: string;
  source_type: string;
  source_ref: string;
  task_id: string;
  evidence_ids: string[];
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface CustomerRequestPackResponse {
  case_id: string;
  markdown: string;
  pack: {
    schema_version: string;
    case_id: string;
    generated_at: string;
    summary_counts: CaseStatusCounts;
    items: CustomerRequestPackItem[];
    side_effects: Record<string, boolean>;
    warnings: string[];
  };
  md_abs_path: string;
  md_rel_path: string;
  md_sha256: string;
  json_abs_path: string;
  json_rel_path: string;
  json_sha256: string;
  audit: {
    action_type: string;
    audit_id: string;
  };
}

export async function saveCustomerRequestPack(caseId: string): Promise<CustomerRequestPackResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/request-pack`,
    { method: "POST" }
  );
  return readJsonOrThrow<CustomerRequestPackResponse>(response, "customer request pack");
}
```

UI integration:

1. `InvestigationNotebook.tsx`
   * Add a `Customer Request Pack` panel or action near `Current State` / blockers.
   * Button: `生成客户询问清单`.
   * Show item count, Markdown rel path, JSON rel path, SHA256, and a bounded preview of Markdown returned by the API.
2. Optional if low-cost:
   * Dashboard blocker panel can expose the same action.

UI copy:

* "Request Pack 是 advisory，用于向客户索取缺失资料；不会写 Graph / Task / confirmed fact。"
* "客户回复后，请通过 Log Import / Browser Upload / Paste 导入为 Evidence。"

No email sending and no customer-response state machine in v1.

## 8. Testing Strategy

### 8.1 Backend Tests

Create:

`backend/tests/test_request_pack.py`

Cover:

1. `build_customer_request_pack` creates request items from `waiting_customer` tasks.
2. NAT Trace blocker task such as `TASK-NAT-TRACE-BLOCKED` is classified as `nat_trace`.
3. `waiting_authorization` tasks are classified as `authorization`.
4. Items include `source_ref`, `task_id`, `evidence_ids`, `advisory=true`, and `confirmed_fact=false`.
5. Empty case returns a valid pack with `items=[]` and a warning/note, not an exception.
6. Markdown includes required sections and does not claim missing information as confirmed fact.
7. JSON and Markdown artifact save returns paths, SHA256, and writes `report.request_pack.saved` audit.
8. Save does not write Graph / Task / EvidenceRecord / Command.
9. API returns 200 for valid case and 404 for missing case.
10. Response and artifact content do not contain `MiniMax_API_KEY` or any env key value used in the test.

### 8.2 Frontend UI-State Tests

Extend:

`frontend/src/pages/__tests__/ui-state.test.mjs`

Check:

* API client exposes `CustomerRequestPackResponse`.
* API client exposes `saveCustomerRequestPack`.
* endpoint path is `/api/cases/${encodeURIComponent(caseId)}/reports/request-pack`.
* Investigation Notebook renders `Customer Request Pack`, `生成客户询问清单`, `advisory`, `不会写 Graph / Task / confirmed fact`, and `客户回复后`.

### 8.3 Portable Smoke

Extend `scripts/smoke_portable.py` after scenario load or after NAT Trace blocker commit is available.

New smoke keys:

```text
request_pack_status=200
request_pack_md_exists=True
request_pack_json_exists=True
request_pack_has_blocker_item=True
request_pack_items_have_source_ref=True
request_pack_audit_present=True
request_pack_no_llm_call=True
request_pack_advisory_not_confirmed=True
request_pack_no_graph_task_side_effect=True
```

Smoke should:

1. Ensure the smoke case has at least one current blocker or `waiting_customer` task.
2. Capture Graph / Task / Command counts before request pack generation.
3. Call `POST /api/cases/{case_id}/reports/request-pack`.
4. Verify Markdown and JSON artifacts exist under `cases/<case_id>/reports/request-packs/`.
5. Verify at least one item has `source_ref`.
6. Verify all items have `advisory=true` and `confirmed_fact=false`.
7. Verify audit contains `report.request_pack.saved`.
8. Verify no Graph / Task / Command side effects other than audit and artifact writes.
9. Verify no LLM call occurred. In smoke, this can be asserted by response side effects and by not depending on MiniMax availability.

## 9. Documentation Updates

Update:

* `docs/design/05_TASK_SCHEDULER.md`
* `docs/design/09_AI_ORCHESTRATOR.md`
* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/11_REPORT_GENERATOR.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

Record:

* Customer Request Pack v1 is deterministic and case-local.
* It generates Markdown + JSON artifacts.
* It converts current blockers / waiting tasks into customer questions.
* It does not send messages, track replies, call LLM, create confirmed facts, or transition tasks.
* It keeps Full-Access Prototype boundaries unchanged.

## 10. Acceptance Criteria

1. `POST /api/cases/{case_id}/reports/request-pack` is available.
2. Request pack includes current blocker / waiting task items.
3. NAT Trace blocker items are categorized as `nat_trace`.
4. Every request item includes source traceability.
5. Every request item is advisory and not a confirmed fact.
6. Markdown and JSON artifacts are saved under `cases/<case_id>/reports/request-packs/`.
7. Response includes abs paths, rel paths, SHA256, and audit metadata.
8. `report.request_pack.saved` audit is written.
9. Generation does not call MiniMax or execute commands.
10. Generation does not write Graph, Task, EvidenceRecord, Command, or confirmed fact.
11. Empty/no-blocker cases return a valid pack.
12. Frontend exposes request pack generation from Investigation Notebook.
13. Backend focused tests pass.
14. Frontend UI-state tests pass.
15. Frontend build passes.
16. Backend full tests pass.
17. Embedded portable build passes.
18. Portable smoke outputs request pack evidence keys.
19. Status matrix records the verified P1 slice and checkpoint.

## 11. Risks

1. **Scope creep into customer communication system**: v1 only generates artifacts; no sending, reply tracking, CRM, or workflow state machine.
2. **Advisory text mistaken for confirmed fact**: every item has `advisory=true` and `confirmed_fact=false`; UI copy must reinforce this.
3. **Weak missing-evidence inference**: v1 only uses deterministic current blockers/tasks and does not invent missing source types when the case has no explicit blocker.
4. **Duplicate request items**: deduplicate by source and normalized question.
5. **Markdown formatting breakage**: escape tables and normalize multiline content.
6. **Secret exposure**: do not read env/config files or include key values; tests should set a fake env value and assert it does not appear.
7. **Audit side-effect ambiguity**: generation intentionally writes artifact files and audit, but must not mutate Graph / Task / Command / Evidence.

## 12. Self-Review Notes

* Scope is a single P1 workflow slice.
* It strengthens blocker recovery without adding safety restrictions.
* It is deterministic and does not depend on MiniMax.
* It does not create a new persistence table.
* It reuses existing reports and audit patterns.
* It preserves Evidence ID / Task / blocker traceability.
* It has explicit backend, frontend, smoke, docs, and checkpoint requirements.
