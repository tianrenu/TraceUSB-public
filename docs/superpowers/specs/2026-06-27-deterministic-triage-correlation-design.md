# Deterministic Triage Correlation Design

## 1. Goal

Build the next narrow P0 slice: deterministic correlation between Windows triage evidence and the existing incident graph.

This slice closes the current demo gap:

1. NAT Trace identifies the downstream host.
2. Windows Quick Triage or imported Windows triage CSV produces connection and process evidence.
3. TraceUSB deterministically links an observed host connection and process to known IOC / downstream host context.
4. The resulting graph edges and audit event carry Evidence ID references.

The feature must make TraceUSB feel like an investigation agent, not only a command execution workbench.

## 2. Current Context

The repository already has:

- Scenario import for `samples/scenarios/multi-hop-trace-001`.
- Evidence import, SHA256, raw storage paths, and IOC extraction.
- NAT Trace preview / commit and graph writes.
- Windows Quick Triage playbook.
- Case Read APIs for graph, evidence, task, command, audit, and status.
- Dashboard, Case Graph, AI Progress, AI Recommendations, and Settings UI.
- Deterministic Progress Note artifact saving.
- Portable build and smoke validation.

The current gap is that Windows triage outputs are collected and saved, but the system does not yet deterministically connect:

- known foreign IOC, such as `203.0.113.23`;
- NAT downstream host, such as `192.168.50.23 / WIN-FIN-023`;
- Windows network connection evidence;
- Windows process evidence;
- graph conclusions.

Claude Code external review recommended this slice first, with Option B Evidence Traceability after it. Codex verified the parser risk is acceptable because Quick Triage already uses JSON-producing PowerShell commands for TCP connections and process lists, and the built-in scenario has normalized CSV fixtures.

## 3. Scope

Implement a deterministic correlation pass for a single case.

In scope:

- A backend service that reads existing case evidence, command outputs, graph nodes, and graph edges.
- Parser support for:
  - built-in CSV evidence with `source_type=windows_netstat`;
  - built-in CSV evidence with `source_type=windows_process` or `windows_processes`;
  - Windows Quick Triage `tcp-connections` command stdout JSON;
  - Windows Quick Triage `processes` command stdout JSON.
- A new explicit API endpoint to preview or commit correlation.
- Deterministic matching rules:
  - match connection remote IP to known IOC Graph `ClueNode` / extracted IOC values;
  - match connection local IP / hostname to known NAT downstream host / hostname graph context when present;
  - join process details by PID / OwningProcess.
- Commit high-confidence unique matches into Graph nodes and edges.
- Write a `triage_correlation.committed` audit event on commit.
- Return blockers / hypotheses when evidence is missing, parsing fails, or a match is ambiguous.
- Minimal UI hook to run the correlation pass and show the resulting graph edges through the existing Case Graph page.
- Minimal documentation sync for stale P0 workspace wording.

## 4. Out Of Scope

This slice does not implement:

- A generic log parsing framework.
- LLM-based correlation.
- Threat intelligence lookup or reputation scoring.
- Final report generation.
- A full Evidence detail or Traceability Workbench.
- Graph editing UX.
- Timeline reconstruction.
- Process tree visualization.
- Cross-case correlation.
- Command restrictions, command approval, default redaction, or dangerous-operation blocking.
- Automatic execution of correlation immediately after every Quick Triage run.

## 5. Recommended Approach

Use an explicit correlation endpoint:

`POST /api/cases/{case_id}/triage-correlation`

Request:

```json
{
  "commit": false
}
```

Response:

```json
{
  "case_id": "CASE-20260627-demo",
  "matches": [
    {
      "match_id": "CORR-203-0-113-23-4104",
      "confidence": "high",
      "host_ip": "192.168.50.23",
      "hostname": "WIN-FIN-023",
      "remote_ip": "203.0.113.23",
      "remote_port": "443",
      "process_id": "4104",
      "process_name": "svhost.exe",
      "process_path": "C:\\Users\\finance01\\AppData\\Roaming\\svhost\\svhost.exe",
      "connection_evidence_id": "EV-20260624-0007",
      "process_evidence_id": "EV-20260624-0008",
      "supporting_evidence_ids": ["EV-20260624-0001", "EV-20260624-0007", "EV-20260624-0008"],
      "graph_node_ids": ["NODE-HOSTNAME", "NODE-FOREIGN-IOC", "NODE-PROCESS-SVHOST-4104"],
      "graph_edge_ids": ["EDGE-CORR-HOST-IOC-203-0-113-23", "EDGE-CORR-PROCESS-IOC-203-0-113-23"]
    }
  ],
  "blockers": [],
  "hypotheses": [],
  "committed": false,
  "created_node_ids": [],
  "created_edge_ids": [],
  "audit_id": null
}
```

Why explicit endpoint:

- It keeps writes intentional and observable.
- It avoids hiding graph mutations inside Windows Quick Triage.
- It fits current P0 behavior where NAT Trace has preview and commit modes.
- It gives the UI and smoke test a deterministic point to verify.

## 6. Data Sources

### 6.1 Known IOC Inputs

Known IOC values come from:

1. Existing Graph `ClueNode` records where the label is an IPv4 address.
2. Evidence `notes.ioc_summary.ipv4` values from imported evidence.

The service should prefer Graph `ClueNode` when available because that indicates a human-promoted IOC or scenario graph node. Evidence IOC summaries can still be used as candidate known IOC values, but a committed confirmed edge requires a direct connection observation Evidence ID and a known IOC Evidence ID.

### 6.2 Known Host Inputs

Known host context comes from existing graph nodes:

- Asset nodes with labels matching IPv4 addresses, especially NAT downstream host nodes.
- Asset nodes with hostnames, especially nodes with properties such as `ip`, `role=hostname`, or NAT trace metadata.
- Existing NAT Trace edges:
  - `router_nat_maps_to_downstream_host`
  - `dhcp_maps_ip_to_hostname`

The service should not require all host context to exist. If local IP / hostname context is missing, a high-confidence IOC/process match can still be returned, but the committed graph should avoid claiming that a host identity is confirmed unless there is supporting evidence.

### 6.3 Windows Connection Inputs

Connection observations are normalized to:

```python
{
    "host_ip": "192.168.50.23",
    "hostname": "WIN-FIN-023",
    "local_address": "192.168.50.23",
    "local_port": "53544",
    "remote_address": "203.0.113.23",
    "remote_port": "443",
    "state": "ESTABLISHED",
    "pid": "4104",
    "process_name": "svhost.exe",
    "evidence_id": "EV-...",
    "source": "windows_netstat|quick_triage_tcp_connections"
}
```

Supported formats:

- CSV columns from `07_windows_netstat.csv`:
  - `hostname`
  - `local_address`
  - `local_port`
  - `foreign_address`
  - `foreign_port`
  - `state`
  - `pid`
  - `process_name`
- JSON from Quick Triage `Get-NetTCPConnection`:
  - `LocalAddress`
  - `LocalPort`
  - `RemoteAddress`
  - `RemotePort`
  - `State`
  - `OwningProcess`

For Quick Triage JSON, hostname can be empty unless it can be inferred from graph host context.

### 6.4 Windows Process Inputs

Process observations are normalized to:

```python
{
    "hostname": "WIN-FIN-023",
    "pid": "4104",
    "ppid": "1988",
    "process_name": "svhost.exe",
    "process_path": "C:\\Users\\finance01\\AppData\\Roaming\\svhost\\svhost.exe",
    "user": "WIN-FIN-023\\finance01",
    "command_line": "C:\\Users\\finance01\\AppData\\Roaming\\svhost\\svhost.exe --silent",
    "signature_status": "unsigned",
    "sha256": "7f4d...",
    "evidence_id": "EV-...",
    "source": "windows_process|windows_processes|quick_triage_processes"
}
```

Supported formats:

- CSV columns from `08_windows_processes.csv`.
- JSON from Quick Triage `Get-CimInstance Win32_Process`:
  - `ProcessId`
  - `ParentProcessId`
  - `Name`
  - `ExecutablePath`
  - `CommandLine`

## 7. Correlation Rules

### 7.1 High Confidence Match

A match is `high` when all are true:

1. A connection observation has a `remote_address` exactly equal to a known IOC IPv4.
2. The connection has a PID / OwningProcess.
3. A process observation with the same PID exists in the same case.
4. The connection Evidence ID and process Evidence ID are known.

If known host context exists and the connection local address matches the NAT downstream host, include host graph node references. If not, the match is still high for `process_observed_connecting_to_ioc`, but not for host identity.

### 7.2 Medium Match

A match is `medium` when:

- remote IOC matches, but no process details can be joined by PID; or
- process details exist but host context is missing.

Medium matches may be returned in `matches`, but commit must not write Graph records for them in this slice. They stay as response-level hypotheses for the operator to inspect.

### 7.3 Ambiguous Match

A match is ambiguous when multiple process records have the same PID in incompatible host contexts, or multiple known hosts could map to the same local address without evidence.

Ambiguous results must not create confirmed Graph edges. They should return blockers / hypotheses and preserve Evidence IDs.

### 7.4 No Match

When no connection remote address matches a known IOC:

- return `matches=[]`;
- include a warning or blocker such as `no_ioc_connection_match`;
- do not write graph records on commit;
- write no audit event.

## 8. Graph Write Semantics

On `commit=false`, the service performs no writes to Graph, Task, Audit, or Evidence.

On `commit=true`, for each high-confidence match:

Create or update nodes:

- `AssetNode` for host IP when supported by host evidence.
- `AssetNode` for hostname when supported by DHCP / process / connection evidence.
- `ProcessNode` for the joined process.
- Reuse existing `ClueNode` for the IOC when present; otherwise create a `ClueNode` only if there is Evidence IOC support.

Create or update edges:

- `host_observed_connecting_to_ioc`
  - source: host node
  - target: IOC node
  - evidence_id: connection Evidence ID
- `process_observed_connecting_to_ioc`
  - source: process node
  - target: IOC node
  - evidence_id: connection Evidence ID
- `host_runs_process`
  - source: hostname or host IP node
  - target: process node
  - evidence_id: process Evidence ID

Node properties should include:

```json
{
  "evidence_ids": ["EV-..."],
  "triage_correlation": {
    "confidence": "high",
    "remote_ip": "203.0.113.23",
    "remote_port": "443",
    "pid": "4104",
    "source": "deterministic"
  }
}
```

Edge IDs and node IDs must be deterministic from stable values so repeated commits are idempotent.

Recommended IDs:

- `NODE-CORR-PROCESS-{safe_host_or_unknown}-{pid}-{safe_process_name}`
- `EDGE-CORR-HOST-IOC-{safe_host}-{safe_ioc}`
- `EDGE-CORR-PROCESS-IOC-{safe_host_or_unknown}-{pid}-{safe_ioc}`
- `EDGE-CORR-HOST-PROCESS-{safe_host_or_unknown}-{pid}`

## 9. API Contract

Add a new router:

`backend/app/api/triage_correlation.py`

Endpoint:

`POST /api/cases/{case_id}/triage-correlation`

Request model:

```python
class TriageCorrelationRequest(BaseModel):
    commit: bool = False
```

Response fields:

- `case_id`
- `matches`
- `blockers`
- `hypotheses`
- `committed`
- `created_node_ids`
- `created_edge_ids`
- `audit_id`

Errors:

- invalid `case_id`: 400
- missing case directory or `case.db`: 404
- unexpected parser failures should degrade into blockers in the response, not HTTP 500, unless the database cannot be read.

Security / prototype boundary:

- Do not expose API keys or environment variable values.
- Do not redact raw paths or Evidence IDs.
- Do not add command restrictions or approval gates.

## 10. UI Behavior

Keep UI changes minimal.

Case Graph page:

- Add a button: `执行 Triage Correlation`.
- Default mode should run `commit=false` first and show a preview summary.
- Provide a second button or confirm action: `写入 Graph`.
- After successful commit, reload Graph/Evidence/Task/Command state.
- Existing React Flow rendering can show new nodes and edges without a new graph component.

Dashboard may stay unchanged in this slice unless it needs a small recent audit display check.

No separate Evidence Workbench or final report UI is added in this slice.

## 11. Audit

On commit with at least one high-confidence graph write, append:

`triage_correlation.committed`

Audit details:

```json
{
  "case_id": "CASE-...",
  "match_count": 1,
  "created_node_ids": ["NODE-..."],
  "created_edge_ids": ["EDGE-..."],
  "evidence_refs": ["EV-..."],
  "matches": [
    {
      "remote_ip": "203.0.113.23",
      "process_id": "4104",
      "process_name": "svhost.exe",
      "supporting_evidence_ids": ["EV-...", "EV-..."]
    }
  ]
}
```

When `commit=false`, no audit event is written.

When `commit=true` but there are no committable high-confidence matches, return blockers and leave audit unchanged. This keeps audit reserved for actual investigation mutations.

## 12. Parser Failure Handling

Parsers must be tolerant:

- If a CSV evidence file is missing, return `missing_evidence_file` blocker with Evidence ID.
- If a CSV parse fails, return `csv_parse_failed` blocker.
- If JSON stdout is invalid, return `json_parse_failed` blocker with command/evidence reference.
- If JSON is valid but not a list, normalize a single object into a one-item list when possible.
- Ignore rows without remote IP or PID.
- Do not raise HTTP 500 for malformed evidence content.

Malformed evidence should not prevent other valid evidence from correlating.

## 13. Tests

Backend tests:

1. Parser unit tests:
   - CSV netstat sample parses expected connection.
   - CSV process sample parses expected process.
   - Quick Triage TCP JSON parses `RemoteAddress` and `OwningProcess`.
   - Quick Triage process JSON parses `ProcessId`, `Name`, `ExecutablePath`, and `CommandLine`.
   - Invalid JSON returns a blocker, not an exception.

2. Correlation service tests:
   - Built-in scenario evidence produces one high-confidence match for `203.0.113.23` and `svhost.exe`.
   - `commit=false` produces no Graph / Audit changes.
   - `commit=true` creates deterministic Graph nodes / edges with Evidence IDs.
   - Repeating `commit=true` is idempotent and does not duplicate graph records.
   - No IOC match returns blockers / empty matches and does not write confirmed graph edges.
   - Process join missing returns medium match or hypothesis, not confirmed process edge.

3. API tests:
   - Preview endpoint returns 200 and no key leakage.
   - Commit endpoint returns created edge IDs and `audit_id`.
   - Missing case returns 404.

Frontend tests:

- Extend `ui-state.test.mjs` to cover the new API client method and Case Graph preview / commit state transitions. If React Flow mounting remains outside the current lightweight test harness, test the page state by mocking the graph component and asserting that commit success triggers a graph reload call.

Portable smoke:

- After scenario load and Windows Quick Triage, call `POST /api/cases/{case_id}/triage-correlation` with `commit=true`.
- Assert at least one correlation edge exists.
- Assert edge evidence ID is present.
- Assert repeat commit does not increase edge count.

## 14. Documentation Sync

This slice should also do minimal documentation cleanup for current P0 behavior:

- `docs/design/02_SYSTEM_ARCHITECTURE.md`: replace stale wording that P0 UI reserves workspace directory selection with current behavior: fixed `TRACEUSB_HOME/cases`; Settings persists Active Case only.
- `docs/design/14_ACCEPTANCE_CRITERIA.md`: replace scenario 10 expectation "用户可以选择其他工作区目录" with "Settings can select and persist Active Case under current TRACEUSB_HOME/cases".
- `docs/design/16_CONFIRMED_DECISIONS.md`: clarify that external workspace selection is a future productization topic, not P0 runtime behavior.
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`: add the new triage correlation endpoint.
- `docs/design/10_UI_WORKFLOW.md`: add the minimal Case Graph correlation action.

No full P0 status matrix is required in this slice.

## 15. Acceptance Criteria

The slice is done when:

1. The backend can preview correlation without writing Graph or Audit.
2. The backend can commit high-confidence deterministic correlation from built-in Windows triage sample evidence.
3. The committed graph includes Evidence ID-backed edges connecting host/process observations to known IOC context.
4. Repeated commit is idempotent.
5. Parser failures degrade into blockers without corrupting the case.
6. No LLM call is used for correlation.
7. UI can trigger preview and commit from Case Graph and reload graph state.
8. Portable smoke verifies the correlation edge and idempotency.
9. Updated design docs no longer contradict the fixed P0 workspace strategy.
10. Existing P0 tests remain passing.

## 16. Open Decisions

No user decision is required before implementation. The recommended defaults are:

- explicit endpoint;
- preview before commit in UI;
- commit only high-confidence deterministic matches;
- no LLM;
- no generic parser expansion;
- minimal workspace documentation cleanup.

Because the current workspace is not a Git repository, the spec commit step is skipped until a Git repository is initialized.
