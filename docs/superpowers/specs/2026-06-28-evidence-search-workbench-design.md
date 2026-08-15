# Evidence Search Workbench Design

## 1. Goal

Build a case-level Evidence Search Workbench for TraceUSB.

The workbench helps an operator answer:

- 某个 IP / domain / hostname / filename / hash 出现在哪些 Evidence 中？
- 命中是在 Evidence metadata、IOC summary，还是 raw Evidence 内容里？
- 哪个 Evidence ID、source_type、stored path、SHA256 对应这次命中？
- 当前搜索是否因为文件过大、文件缺失或非文本内容而不完整？

This is a navigation feature, not an attribution feature. Search hits must never become confirmed facts by themselves.

## 2. Strategic Review Summary

Claude external review agreed with Codex's recommendation: implement **Option B: Bounded File Content Evidence Search** first.

Reasoning:

1. Metadata-only search is too weak for incident response because operators frequently need to find raw log lines containing an IOC.
2. SQLite FTS5 is premature because it adds schema and mutation paths before the product has validated real search behavior.
3. Bounded per-request scan has low blast radius: no new schema, no writes, no LLM call, and it can be upgraded to FTS5 later if real cases require it.

Codex agrees. This slice should search Evidence metadata, Evidence notes / IOC summary, and bounded raw Evidence file content. Command stdout/stderr and Audit details are deferred.

## 3. Current Repo Reality

Existing backend:

- `backend/app/services/case_read.py`
  - `list_evidence(runtime, case_id)` returns Evidence metadata.
  - `_evidence_response()` already recovers `stored_abs_path` from `stored_rel_path` when possible.
- `backend/app/api/case_read.py`
  - `GET /api/cases/{case_id}/evidence` returns the full Evidence list.
- `backend/app/services/log_import.py` and `backend/app/services/evidence.py`
  - Evidence import preserves raw files, SHA256, source_type, notes, and paths.
- `backend/app/services/traceability.py`
  - Evidence traceability exists, but it is anchored by a known edge or Evidence ID.

Existing frontend:

- `frontend/src/pages/LogImport.tsx` shows the latest import result with raw preview and IOC summary.
- `frontend/src/pages/CaseGraph.tsx` shows an Evidence Snapshot table but no search.
- `frontend/src/api/client.ts` has `getCaseEvidence()` and traceability clients but no search client.

Current P0 status:

- `docs/design/22_P0_STATUS_MATRIX.md` lists “案件级 Evidence 搜索工作台” as future.

## 4. Scope

In scope:

- Read-only backend Evidence search service.
- `GET /api/cases/{case_id}/evidence/search`.
- Search over:
  - Evidence metadata: `evidence_id`, `source_type`, `original_filename`, `stored_rel_path`, `sha256`, related IDs.
  - Evidence `notes`, including imported IOC summary JSON.
  - Bounded raw Evidence file content for text-like Evidence.
- Line-level snippets for raw content matches.
- Explicit `skipped_reason`, `scan_summary`, and `truncated` output.
- Dedicated frontend Evidence Search section/page.
- Link each result to existing Evidence Traceability where possible.
- Portable smoke extension using `multi-hop-trace-001` to verify metadata + IOC + raw content search.
- Design / endpoint / status matrix documentation updates during implementation.

Out of scope:

- SQLite FTS5 or persistent index tables.
- Cross-case search.
- Command stdout/stderr search.
- Audit details search.
- Browser file upload.
- Automatic Graph node creation, IOC promotion, Task creation, or AI recommendations from search hits.
- LLM / MiniMax calls.
- Any command execution.
- Default redaction, approval gates, or command restrictions.

## 5. Product Semantics

Evidence Search is a read-only navigation layer.

Search results use terms like `match`, `matched_fields`, `snippet`, and `raw_content`. They must not use terms such as `confirmed`, `malicious`, `attributed`, or `compromised`.

A search hit means only: “this text or metadata appeared in this Evidence.” It does not mean the Evidence proves a conclusion.

Confirmed facts remain gated by Evidence-backed Graph, deterministic analyzers, Traceability, Timeline, and reports.

## 6. Backend API

### 6.1 Endpoint

`GET /api/cases/{case_id}/evidence/search`

Query parameters:

- `q`: required search text, trimmed, minimum 1 character.
- `source_type`: optional exact source_type filter.
- `limit`: optional integer, default 50, minimum 1, maximum 100.

P0 does case-insensitive substring search. Regex is out of scope.

### 6.2 Response Shape

```json
{
  "case_id": "CASE-20260628-demo",
  "query": "203.0.113.23",
  "source_type": null,
  "limit": 50,
  "total_matched_evidence": 2,
  "truncated": false,
  "results": [
    {
      "evidence_id": "EV-20260628-0002",
      "source_type": "firewall_log",
      "original_filename": "02_boundary_firewall.csv",
      "stored_abs_path": "D:\\Projects\\TraceUSB\\cases\\...\\EV-20260628-0002-02_boundary_firewall.csv",
      "stored_rel_path": "cases/CASE-20260628-demo/evidence/raw/EV-20260628-0002-02_boundary_firewall.csv",
      "sha256": "...",
      "size": 660,
      "parser_status": "parsed",
      "related_task_id": null,
      "related_command_id": null,
      "matched_fields": ["metadata", "ioc_summary", "raw_content"],
      "snippets": [
        {
          "source": "raw_content",
          "line": 2,
          "text": "2026-06-28 09:20:00,+08:00,FW-EDGE-01,10.10.0.1,49812,203.0.113.23,443,TCP,allow,..."
        }
      ],
      "snippet_count": 1,
      "scanned": true,
      "skipped_reason": null
    }
  ],
  "scan_summary": {
    "evidence_considered": 13,
    "evidence_scanned": 13,
    "evidence_skipped": 0,
    "skipped_details": [],
    "max_file_bytes": 2097152,
    "max_snippets_per_evidence": 5
  }
}
```

### 6.3 Result Fields

`matched_fields` values:

- `metadata`
- `ioc_summary`
- `notes`
- `raw_content`

`skipped_reason` values:

- `file_too_large`
- `file_missing`
- `path_outside_home`
- `binary_or_unsupported`
- `read_error`

`snippets`:

- Only raw content matches produce line snippets in v1.
- Max snippets per Evidence defaults to 5.
- Snippet text is raw and not redacted.
- UI must render snippets as text, not HTML.

## 7. Search Bounds

Default backend constants:

- `DEFAULT_LIMIT = 50`
- `MAX_LIMIT = 100`
- `MAX_FILE_BYTES = 2 * 1024 * 1024`
- `MAX_SNIPPETS_PER_EVIDENCE = 5`
- `MAX_LINE_CHARS = 1000`

These are protective performance bounds, not security restrictions. They do not limit command execution or Evidence retention.

If a file exceeds `MAX_FILE_BYTES`, the response must mark it as skipped and include it in `scan_summary.skipped_details`.

## 8. Text Scan Policy

v1 scans raw files only when the Evidence source_type is text-like.

Initial text-like source types:

- `bulletin`
- `firewall_log`
- `router_nat`
- `dhcp_inventory`
- `asset_inventory`
- `customer_supplement`
- `customer_note`
- `generic_log`
- `web_log`
- `auth_log`
- `windows_netstat`
- `windows_process`
- `windows_services`
- `windows_startup_commands`
- `windows_run_keys`
- `windows_scheduled_tasks`
- `quick_triage_manifest`
- `command_output`

Although `command_output` Evidence metadata can be found, v1 does not scan separate command stdout/stderr files through `CommandRecord`. If the Evidence record points to a JSON command evidence file, it may be scanned as a normal Evidence file if under bounds.

Read behavior:

- Read bytes from the resolved `stored_rel_path`.
- Resolve absolute path from `stored_rel_path` relative to current `TRACEUSB_HOME`.
- If the resolved path escapes `TRACEUSB_HOME`, skip with `path_outside_home`.
- Decode with `utf-8-sig`, falling back to `utf-8` with replacement behavior.
- Binary-looking content is skipped if it contains NUL bytes in the inspected sample.

## 9. Ordering and Determinism

Results are deterministic:

1. Evidence is considered in `created_at`, then `evidence_id` order, matching existing list behavior.
2. Within each Evidence, matched fields are ordered `metadata`, `ioc_summary`, `notes`, `raw_content`.
3. Snippets are ordered by line number.
4. Results stop at `limit`; if more matches exist, `truncated=true`.

## 10. UI Design

Add a dedicated Evidence Search section/page in the existing single-page workbench.

UI structure:

- Header: `Evidence Search`
- Small explanatory text: `搜索命中用于定位原始 Evidence，不构成 confirmed fact。`
- Controls:
  - query input
  - source_type Select with `All` option
  - limit Select or InputNumber
  - Search button
  - Refresh source types if reusing import source type options
- Summary row:
  - matched Evidence count
  - scanned count
  - skipped count
  - truncated indicator
- Result list/table:
  - Evidence ID chip
  - source_type
  - original_filename
  - SHA256
  - stored_rel_path and stored_abs_path
  - matched_fields tags
  - raw snippets with line numbers
  - skipped_reason tag when applicable
  - action: open Evidence Traceability Drawer

The page should be dense and operational, not a landing page.

## 11. Traceability Integration

For each result, the UI should call existing:

`GET /api/cases/{case_id}/traceability/evidence/{evidence_id}`

and render a Drawer similar to the existing Graph Traceability Drawer.

The Drawer is read-only and must keep Confirmed Facts and Hypotheses separated.

Search itself does not call Graph mutation or IOC promotion endpoints.

## 12. Error Handling

Backend:

- Missing case: 404.
- Invalid case_id: 400.
- Empty query: 422 or 400 with a clear message.
- Invalid limit: FastAPI validation error or 400.
- Missing files, oversized files, decode problems, and path problems are per-result skipped states, not request-level 500s.

Frontend:

- Show request errors with Ant Design `Alert`.
- Show empty state when no results match.
- Show skipped summary as a warning when `evidence_skipped > 0`.
- Keep previous results visible until a new successful search replaces them.

## 13. Testing Strategy

Backend tests:

- Metadata match by Evidence ID, filename, source_type, SHA256.
- IOC summary match from Evidence notes.
- Raw content match returns line number and snippet.
- `source_type` filter narrows results.
- `limit` truncates results and sets `truncated=true`.
- Oversized file is skipped with `file_too_large`.
- Missing file is skipped with `file_missing`, not HTTP 500.
- Read-only invariant: Graph/Evidence/Command/Audit/Task row counts unchanged after search.
- Secret boundary: response does not expose `MiniMax_API_KEY` value.
- Unknown case returns 404.

Frontend tests:

- API client exposes `searchEvidence` and response interfaces.
- Evidence Search page imports `searchEvidence`.
- Evidence Search page renders query input, source_type filter, matched fields, snippets, skipped summary, and Evidence Traceability Drawer labels.

Portable smoke:

- Load `multi-hop-trace-001`.
- Search known IOC `203.0.113.23`.
- Assert `evidence_search_status=200`.
- Assert raw firewall Evidence appears with `raw_content` in `matched_fields`.
- Assert at least one snippet is returned.
- Search a metadata term such as `firewall_log` or known filename.
- Assert search is deterministic across two identical calls for key counts.

## 14. Documentation Updates

During implementation update:

- `docs/design/10_UI_WORKFLOW.md`
  - Add Evidence Search page/section.
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - Add `GET /api/cases/{case_id}/evidence/search`.
- `docs/design/22_P0_STATUS_MATRIX.md`
  - Move “案件级 Evidence 搜索工作台” from future to verified only after tests and smoke pass.
- `docs/design/14_ACCEPTANCE_CRITERIA.md`
  - Add or extend acceptance criteria for case-level Evidence search if implementation includes portable smoke evidence.

## 15. Acceptance Criteria

This slice is complete when:

1. `GET /api/cases/{case_id}/evidence/search` returns deterministic metadata, IOC summary, and bounded raw content matches.
2. Search is read-only and does not mutate case.db.
3. Search results include Evidence ID, source_type, filename, SHA256, rel path, abs path, matched_fields, snippets, and scan summary.
4. Oversized, missing, non-text, or unsafe-path files are explicitly skipped with reasons.
5. Frontend has a dedicated Evidence Search section with query/filter controls, match results, snippets, scan summary, and Evidence Traceability Drawer integration.
6. UI labels make clear search hits are matches, not confirmed facts.
7. No LLM call is used.
8. No command execution is introduced.
9. No default redaction, approval gate, or command restriction is added.
10. Focused backend/frontend tests pass.
11. Full backend tests, frontend UI-state tests, frontend build, and portable smoke remain passing.

## 16. Open Decisions

Default decisions for implementation:

- Implement bounded per-request scan first.
- Do not add FTS5 or persistent indexing in this slice.
- Do not scan Command stdout/stderr through `CommandRecord` in v1.
- Do not search Audit details in v1.
- Do not write audit events for read-only search in v1.
- Use source_type whitelist for raw text scanning.
- Use read-only Traceability Drawer as the primary result action.

No additional user decision is required under the current instruction to choose the next best slice and continue unless a real product direction or external resource decision is required.

## 17. Self-Review Notes

- Scope is narrow enough for one implementation plan.
- The design does not add schema, command restrictions, redaction, approval gates, or LLM dependencies.
- Search is explicitly framed as navigation, not evidence judgment.
- The design preserves Evidence ID discipline and existing path recovery behavior.
- Future FTS5 can reuse the same API shape and UI contract.
