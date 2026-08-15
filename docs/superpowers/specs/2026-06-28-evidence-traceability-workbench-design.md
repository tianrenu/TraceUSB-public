# Evidence Traceability Workbench Design

## 1. Goal

Build the next P0 slice: a deterministic Evidence Traceability Workbench that lets an operator inspect why a Graph conclusion exists and which Evidence / Command / Audit records support it.

This slice follows the completed Deterministic Triage Correlation work. Correlation now creates Evidence ID-backed Graph edges, but the UI still lacks a direct answer to:

- 这条 Graph edge 凭什么成立？
- 哪条 Evidence / Command 支撑它？
- 原始文件路径、hash、命令输出在哪里？
- 哪些内容是 confirmed fact，哪些仍是 hypothesis / blocker？

The new workbench must make TraceUSB feel evidence-chain driven rather than merely graph visualized.

## 2. Strategic Review Summary

Claude external review recommended **Option A: Evidence Traceability Workbench** as the next P0 slice.

Codex agrees because:

1. It directly closes the gap created by the last slice: correlation writes Evidence-backed Graph edges, but operators cannot yet drill into the chain.
2. It is low-risk: no new database tables, no new command execution, no LLM call, and no new Graph mutation path.
3. It becomes the foundation for later Timeline and Report Draft work.

Recommended ordering from external review:

1. Evidence Traceability Workbench
2. Windows Persistence Triage
3. Timeline Reconstruction
4. Graph Interaction Polish
5. Report Draft

## 3. Current Repo Reality

Existing read APIs already expose most raw material:

- `GET /api/cases/{case_id}/graph`
  - Graph nodes with `properties.evidence_ids`
  - Graph edges with `evidence_id`
- `GET /api/cases/{case_id}/evidence`
  - Evidence metadata, absolute/relative stored path, SHA256, notes, related command/task IDs
- `GET /api/cases/{case_id}/commands`
  - command text, stdout/stderr/evidence paths, evidence_id, task_id
- `GET /api/cases/{case_id}/tasks`
  - task state, blocker reason, related evidence ID
- `GET /api/cases/{case_id}/audit`
  - action_type, target, details

Latest triage correlation stores:

- `GraphEdgeRecord.evidence_id`
- node `properties.triage_correlation` summary with remote IP, remote port, PID, confidence, source
- `triage_correlation.committed` audit details with match count, edge IDs, supporting evidence IDs, remote IP, process ID, process name

It does **not** currently persist a stable raw row ordinal or raw row content for each correlation match.

## 4. Scope

In scope:

- Read-only backend service to build traceability views from existing case records.
- Read-only API endpoints for:
  - trace by Graph edge ID
  - trace by Evidence ID
- Case Graph UI Drawer for edge-level traceability.
- Minimal correlation edge filter / quick action in Case Graph if needed for usability.
- Portable smoke extension that calls traceability on a committed `EDGE-CORR-*` edge.
- Documentation updates for API and UI behavior.

Out of scope:

- No new database tables.
- No Graph / Task / Evidence mutation.
- No LLM / MiniMax call.
- No command execution.
- No Timeline reconstruction.
- No formal report generation.
- No cross-case search.
- No full-text search.
- No guaranteed row-level traceability until match row details are explicitly persisted by upstream analyzers.
- No default redaction or command restriction changes.

## 5. Traceability Granularity

P0 will guarantee **Evidence file-level traceability** plus deterministic match fields.

For a correlation edge, the UI/API can show:

- edge ID and edge type
- source and target nodes
- edge-level Evidence ID
- supporting Evidence IDs from node properties and audit details
- Evidence stored absolute path and relative path
- Evidence SHA256
- related Command if the Evidence came from command execution
- relevant audit events, especially `triage_correlation.committed`
- deterministic explanation using edge type, node labels, remote IP, process ID, and Evidence IDs

P0 will not claim exact raw row number unless that row was already persisted. If raw preview exists in Evidence notes, the UI may display it as context, but it must be labeled as preview/context rather than exact row proof.

Future row-level traceability should be implemented by upstream analyzers writing stable match details into audit details or a future Evidence annotation model.

## 6. API Design

### 6.1 Edge Traceability

`GET /api/cases/{case_id}/traceability/edges/{edge_id}`

Response shape:

```json
{
  "case_id": "CASE-20260628-demo",
  "anchor": {
    "type": "edge",
    "id": "EDGE-CORR-HOST-IOC-WIN-FIN-023-203-0-113-23"
  },
  "edge": {
    "edge_id": "EDGE-CORR-HOST-IOC-WIN-FIN-023-203-0-113-23",
    "edge_type": "host_observed_connecting_to_ioc",
    "source_node_id": "NODE-HOSTNAME",
    "target_node_id": "NODE-FOREIGN-IOC",
    "evidence_id": "EV-20260628-0007"
  },
  "source_node": {},
  "target_node": {},
  "supporting_evidence": [],
  "related_commands": [],
  "related_tasks": [],
  "audit_events": [],
  "confirmed_facts": [],
  "hypotheses": [],
  "deterministic_explanation": "..."
}
```

### 6.2 Evidence Traceability

`GET /api/cases/{case_id}/traceability/evidence/{evidence_id}`

Response shape:

```json
{
  "case_id": "CASE-20260628-demo",
  "anchor": {
    "type": "evidence",
    "id": "EV-20260628-0007"
  },
  "evidence": {},
  "related_edges": [],
  "related_nodes": [],
  "related_commands": [],
  "related_tasks": [],
  "audit_events": [],
  "confirmed_facts": [],
  "hypotheses": [],
  "deterministic_explanation": "..."
}
```

### 6.3 Error Behavior

- Invalid `case_id`: 400.
- Missing case or case DB: 404.
- Missing `edge_id`: 404.
- Missing `evidence_id`: 404.
- No API response may expose cloud LLM API keys or secret environment values.

## 7. Backend Service Design

Create `backend/app/services/traceability.py`.

Core functions:

- `build_edge_traceability(runtime, case_id, edge_id)`
- `build_evidence_traceability(runtime, case_id, evidence_id)`

Implementation rules:

1. Load case records once per request:
   - graph
   - evidence
   - commands
   - tasks
   - audit events
2. Join in memory by:
   - `edge.evidence_id`
   - `node.properties.evidence_ids`
   - `command.evidence_id`
   - `command.task_id`
   - `evidence.related_command_id`
   - `evidence.related_task_id`
   - audit `target`
   - audit `details.evidence_id`, `details.evidence_refs`, `details.created_edge_ids`, `details.created_node_ids`
3. Deduplicate records by stable IDs.
4. Produce deterministic explanations from templates, not LLM.
5. Perform no writes.

## 8. Confirmed Facts vs Hypotheses

Confirmed facts:

- A Graph edge with non-empty `evidence_id`.
- A Graph node property fact that includes at least one Evidence ID.
- A Command record with `evidence_id`.
- An Audit event tied to the anchor via target or details.

Hypotheses / unverified:

- Graph nodes with type `HypothesisNode` or status containing `hypothesis`, `unverified`, `weak_supported`.
- QuestionNode / blocker context.
- Graph edge without `evidence_id`.
- Any inference text that cannot be tied to a current-case Evidence ID.

The API must keep these as separate arrays.

## 9. UI Design

Modify Case Graph page/components minimally:

- In Graph View, allow opening a `Traceability Drawer` for a selected edge.
- The Drawer should show:
  - Anchor summary
  - Edge / source node / target node
  - Evidence chips
  - Evidence details: source type, filename, SHA256, stored rel path, stored abs path
  - Related Command details if available
  - Audit events
  - Confirmed Facts
  - Hypotheses / Blockers
  - Deterministic Explanation
- Add a lightweight filter or action for `EDGE-CORR-*` edges if the graph becomes noisy.

P0 does not need a separate Evidence Workbench page. Evidence traceability can be displayed through the same Drawer or a compact panel.

## 10. Portable Smoke

Extend `scripts/smoke_portable.py` after triage correlation commit:

1. Pick one returned `EDGE-CORR-*` edge ID.
2. Call `GET /api/cases/{case_id}/traceability/edges/{edge_id}`.
3. Assert:
   - status 200
   - response anchor ID equals the edge ID
   - supporting evidence count >= 1
   - every supporting Evidence has `evidence_id`, `sha256`, and `stored_rel_path`
   - confirmed facts array exists and is non-empty
   - hypotheses array exists
   - deterministic explanation is non-empty
4. Call the same endpoint again and assert the result is stable for key counts.

## 11. Tests

Backend tests:

- Edge traceability for a committed `EDGE-CORR-*` returns source/target nodes, supporting Evidence, and deterministic explanation.
- Evidence traceability for `EV-...-0007` returns related correlation edges and related audit events.
- Missing edge returns 404 through API.
- Missing Evidence returns 404 through API.
- Traceability calls are read-only: counts of Graph/Evidence/Command/Audit rows do not change.
- Confirmed and hypotheses arrays are separate and evidence-less edges do not become confirmed facts.
- API response does not expose secret env var names or values.

Frontend tests:

- API client exposes `getEdgeTraceability` and `getEvidenceTraceability`.
- CaseGraph imports traceability client function.
- CaseGraph contains `Traceability Drawer`.
- Drawer renders `Confirmed Facts`, `Hypotheses`, Evidence ID chips, and deterministic explanation labels.

Portable smoke:

- Edge traceability endpoint passes on a committed `EDGE-CORR-*` edge.

## 12. Acceptance Criteria

This slice is done when:

1. Operators can open traceability for a correlation edge from Case Graph.
2. The traceability response links edge, nodes, Evidence, Command, Task, and Audit records where present.
3. Evidence path, relative path, and SHA256 are visible.
4. Confirmed facts and hypotheses are separated deterministically.
5. No LLM call is used.
6. No case database writes occur on traceability reads.
7. Portable smoke verifies traceability on `EDGE-CORR-*`.
8. Existing backend, frontend, build, and portable smoke checks remain passing.

## 13. Open Decisions

No user decision is required before implementation under the current “default to recommended option” instruction.

Defaults:

- Implement Evidence Traceability Workbench next.
- Make artifact export a later stretch, not part of required acceptance.
- Promise file-level traceability plus deterministic match fields, not row-level precision.
- Prefer Graph edge anchor first; Evidence anchor is backend/API required and UI secondary.

