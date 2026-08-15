# Deterministic Persistence Analyzer Design

## 1. Goal

Build the next P0 slice: a deterministic Persistence Analyzer that turns existing Windows Quick Triage persistence Evidence into structured signals, separates confirmed facts from hypotheses, and writes only high-confidence IOC-backed persistence findings into Graph.

This slice follows:

- Deterministic Triage Correlation
- Evidence Traceability Workbench

The product gap is now clear: Quick Triage already collects persistence-related raw outputs, but TraceUSB does not parse or reason over them.

## 2. External Review Summary

Claude external review recommended **Deterministic Persistence Analyzer over existing Quick Triage evidence**, not a new Persistence Playbook.

Codex agrees after repo verification:

- `windows_quick_triage.py` already collects:
  - `services`
  - `startup-commands`
  - `run-keys`
  - `scheduled-tasks`
- Each Quick Triage step is executed through the existing command executor and creates Evidence.
- Current deterministic correlation only consumes connection/process Evidence and does not analyze persistence outputs.
- The built-in scenario currently lacks persistence fixture files, so portable smoke needs deterministic fixture Evidence instead of depending on the host machine.

## 3. Current Repo Reality

Existing Quick Triage steps:

- `services`: PowerShell `Get-CimInstance Win32_Service | Select-Object Name,DisplayName,State,StartMode,PathName,StartName | ConvertTo-Json`
- `startup-commands`: PowerShell `Get-CimInstance Win32_StartupCommand | Select-Object Name,Command,Location,User | ConvertTo-Json`
- `run-keys`: cmd `reg query` over HKLM/HKCU Run and RunOnce keys
- `scheduled-tasks`: cmd `schtasks /query /fo CSV /v`

Existing architecture to reuse:

- `app.services.case_read` for read-only case records
- `app.services.case_graph.upsert_graph_records` for deterministic Graph writes
- `app.services.audit.append_audit_event` for commit audit
- `app.api.triage_correlation` contract style
- `frontend/src/pages/CaseGraph.tsx` preview/commit pattern
- Traceability Drawer for inspecting committed Graph edges

## 4. Scope

In scope:

- Add deterministic parsers for Quick Triage persistence outputs.
- Add read/preview analyzer service.
- Add `commit=true` path that writes only high-confidence IOC-backed persistence findings.
- Add API endpoint:
  - `POST /api/cases/{case_id}/persistence-analysis`
- Add scenario persistence fixture Evidence for deterministic smoke.
- Add Case Graph UI controls and preview panel for Persistence Analysis.
- Extend portable smoke to verify preview, commit, idempotency, hypothesis separation, and traceability.
- Update design docs.

Out of scope:

- No new command execution path.
- No new Persistence Playbook endpoint.
- No LLM / MiniMax call.
- No Timeline reconstruction.
- No Report Draft.
- No broad forensic parser suite.
- No default redaction, command restriction, or approval gate.
- No confirmed malicious conclusion from heuristic-only signals.

## 5. Analyzer Contract

`POST /api/cases/{case_id}/persistence-analysis`

Request:

```json
{
  "commit": false
}
```

Response:

```json
{
  "case_id": "CASE-20260628-demo",
  "matches": [],
  "hypotheses": [],
  "blockers": [],
  "committed": false,
  "created_node_ids": [],
  "created_edge_ids": [],
  "audit_id": null
}
```

`commit=false`:

- Performs read-only parsing and analysis.
- Returns confirmed matches, hypotheses, and blockers.
- Writes nothing.

`commit=true`:

- Writes only high-confidence deterministic matches to Graph and Audit.
- Does not write heuristic-only suspicious items as confirmed Graph facts.
- Is idempotent: repeated commits produce the same Graph edge set.

## 6. Input Evidence Selection

The analyzer consumes current-case Evidence and Commands.

Preferred sources:

- Quick Triage command records where `generated_by == "windows_quick_triage"` and command ID / step name indicates:
  - `services`
  - `startup-commands`
  - `run-keys`
  - `scheduled-tasks`
- Fixture Evidence imported into the built-in scenario with source types:
  - `windows_services`
  - `windows_startup_commands`
  - `windows_run_keys`
  - `windows_scheduled_tasks`

The analyzer must support both command stdout Evidence and scenario fixture Evidence so tests and portable smoke are deterministic.

## 7. Parser Design

Create `backend/app/services/parsers/persistence.py`.

Parser functions:

- `parse_services_json(text, evidence_id)`
- `parse_startup_commands_json(text, evidence_id)`
- `parse_run_keys_text(text, evidence_id)`
- `parse_scheduled_tasks_csv(text, evidence_id)`

Output records share a normalized shape:

```python
{
    "kind": "service|startup_command|run_key|scheduled_task",
    "name": "...",
    "command": "...",
    "path": "...",
    "user": "...",
    "location": "...",
    "source": "...",
    "evidence_id": "EV-...",
    "raw": {}
}
```

Parser behavior:

- JSON parsers accept both object and array payloads.
- `scheduled-tasks` parser uses CSV parsing, not ad hoc comma splitting.
- `run-keys` parser supports the fixed `reg query` output shape generated by TraceUSB.
- Empty output produces no records plus an informational blocker.
- Malformed JSON/CSV/text produces a blocker, not HTTP 500.

## 8. Confirmed Facts vs Hypotheses

Confirmed matches require a deterministic link to an existing Graph `ClueNode`.

Confirmed match examples:

- Persistence command contains a known IOC IP/domain already present as Graph `ClueNode`.
- Persistence command references a known suspicious process label already present in Graph as a `ProcessNode` that has Evidence.
- Persistence command references a known hash already present as Graph `ClueNode`.

Hypotheses:

- Command path under `AppData`, `%TEMP%`, `ProgramData`, user profile startup folders, or other user-writable persistence paths.
- Service path with suspicious quoting or executable under user profile.
- Scheduled task running as SYSTEM but pointing to a user-writable path.
- RunOnce entries.
- Unsigned-looking or typo-squatting names such as `svhost.exe`, unless already confirmed by a Graph clue.

Blockers:

- Required persistence Evidence missing.
- Quick Triage step failed or timed out.
- JSON parse failed.
- CSV parse failed.
- `reg query` output cannot be interpreted.

Hard rule:

- Heuristic suspicious signals never become confirmed Graph facts by themselves.
- Persistence evidence must not self-seed an IOC. Only existing Graph `ClueNode` / evidence-backed ProcessNode facts can produce confirmed matches.

## 9. Graph Commit Design

For each high-confidence match:

- Create or update `PersistenceNode`:
  - deterministic `node_id`: stable hash from `kind + location + name + command`
  - `label`: compact persistence item name
  - `status`: `active`
  - `properties.evidence_ids`: supporting Evidence IDs
  - `properties.persistence_analysis`: normalized match summary
- Create edge from host or process context to persistence node when a stable host/process node exists.
- Create edge from persistence node to IOC/Process clue:
  - `edge_type`: `persistence_references_ioc` or `persistence_references_suspicious_process`
  - `evidence_id`: source persistence Evidence ID

Audit:

- `action_type`: `persistence_analysis.committed`
- Details include:
  - match count
  - created node IDs
  - created edge IDs
  - supporting Evidence IDs
  - normalized match fields

## 10. UI Design

Modify Case Graph page minimally:

- Add `执行 Persistence Analysis` preview button near Triage Correlation controls.
- Add `写入 Persistence Graph` commit button.
- Display `Persistence Analysis Preview` panel:
  - Matches
  - Hypotheses
  - Blockers
  - Evidence ID chips
  - confidence/status tags
- After commit, reload current case state.
- Traceability Drawer remains the evidence-chain viewer for committed edges.

No separate Persistence page is needed for P0.

## 11. Scenario Fixtures

Add deterministic files to `samples/scenarios/multi-hop-trace-001/`:

- `10_windows_services.json`
- `11_windows_startup_commands.json`
- `12_windows_run_keys.txt`
- `13_windows_scheduled_tasks.csv`

Fixture intent:

- At least one exact confirmed match to existing IOC/process context.
- At least one heuristic suspicious persistence item that remains hypothesis.
- At least one benign-looking item that is parsed but not highlighted.

The scenario importer maps these files to controlled source types:

- `windows_services`
- `windows_startup_commands`
- `windows_run_keys`
- `windows_scheduled_tasks`

## 12. Portable Smoke

Extend smoke after scenario load and before/after correlation as appropriate:

1. Call `POST /api/cases/{case_id}/persistence-analysis` with `commit=false`.
2. Assert:
   - status 200
   - preview match count >= 1
   - hypothesis count >= 1
   - blockers array exists
3. Call with `commit=true`.
4. Read Graph and assert:
   - `EDGE-PERSIST-*` edge count >= 1
   - all created persistence edges have `evidence_id`
   - heuristic-only item did not become a confirmed edge
5. Call commit again and assert Graph edge set is stable.
6. Call traceability for a committed persistence edge and assert supporting Evidence exists.

## 13. Tests

Backend parser tests:

- Services JSON object/array parsing.
- Startup commands JSON parsing.
- Run keys text parsing.
- Scheduled tasks CSV parsing.
- Malformed JSON produces blocker through analyzer, not uncaught exception.

Backend analyzer tests:

- Scenario fixture preview returns confirmed matches and hypotheses.
- `commit=false` writes nothing.
- `commit=true` writes only confirmed Graph edges.
- Repeat commit is idempotent.
- Heuristic suspicious item remains hypothesis.
- Persistence evidence cannot self-seed known IOC.
- Missing input produces blocker.
- API missing case returns 404.
- API response does not expose cloud LLM key name or value.

Frontend tests:

- API client exposes persistence analysis contract.
- CaseGraph imports `runPersistenceAnalysis`.
- CaseGraph has preview and commit controls.
- CaseGraph renders Matches, Hypotheses, Blockers, and Evidence ID labels.

Smoke tests:

- Portable smoke verifies persistence analysis and traceability over a committed persistence edge.

## 14. Acceptance Criteria

This slice is complete when:

1. Operators can run Persistence Analysis from the existing Case Graph workflow.
2. Analyzer parses services, startup commands, run keys, and scheduled tasks from deterministic fixture Evidence and Quick Triage command stdout where available.
3. Preview separates matches, hypotheses, and blockers.
4. Commit writes only high-confidence IOC/process-backed persistence matches to Graph.
5. Heuristic-only suspicious persistence items remain hypotheses.
6. All committed Graph edges have Evidence ID.
7. Traceability works for committed persistence edges.
8. No LLM call, command execution, command restriction, approval gate, or default redaction is added.
9. Portable smoke passes.

## 15. Open Decisions

No user decision is required before implementation under the current instruction to continue with recommended defaults.

Defaults:

- Implement analyzer over existing/fixture Evidence.
- Do not add a new playbook endpoint.
- Treat exact Graph clue matches as confirmed.
- Treat heuristic suspicious findings as hypotheses.
- Keep UI in Case Graph and reuse Traceability Drawer.
