# Artifact / Command Output Viewer v1 Design

## 1. Background

TraceUSB P0 and P1 now have strong artifact production:

* Evidence import stores raw Evidence with `stored_rel_path`, `stored_abs_path`, SHA256, and audit.
* AI Direct Command and Windows Quick Triage store stdout, stderr, and command evidence JSON under `cases/<case_id>/evidence/commands/`.
* AI Recommendations, AI Context, Progress Notes, Final Reports, DOCX/PDF, Audit Export, Event Parser artifacts, Mapping profiles, and ZIP Bundle manifests are all saved under the case workspace.
* Investigation Notebook v1 now connects Case Status, Timeline, Evidence, Commands, recent AI Context, blockers, and Task Drafts into one surface.

The remaining workflow gap is that many UI surfaces show only snippets and `rel_path` / `abs_path`. Operators often need to inspect the full raw Evidence or command stdout/stderr from inside the browser. Today that requires leaving TraceUSB and browsing the case directory manually.

## 2. Claude External Review Summary

Claude recommended Option A: `Artifact / Command Output Viewer v1`.

Key points:

1. Notebook tells the operator which artifact matters; the viewer lets the operator inspect that artifact in place.
2. This directly fulfills the TraceUSB invariant that raw Evidence and command stdout/stderr are not only fully saved, but also fully visible to the operator.
3. The slice can stay narrow and low-risk because it is read-only, case-local, bounded, and requires no new dependency.
4. Rich report drilldown, customer request templates, and mapping wizard work remain useful but lower priority after several import/mapping slices and the new Notebook.

Claude recommended narrowing v1 to:

* typed references instead of arbitrary file browsing;
* bounded text reads with offset / limit;
* case-local path containment;
* binary files returning metadata rather than decoded content;
* no syntax highlighting, CSV table rendering, JSON formatting, editing, deleting, or file-manager behavior.

Codex agrees. This slice should be the next P1 increment.

## 3. Goal

Artifact / Command Output Viewer v1 provides a read-only browser drawer for case-local artifacts.

The operator should be able to open:

1. raw Evidence content by `evidence_id`;
2. command stdout / stderr / command evidence JSON by `command_id`;
3. known case-local artifact paths already returned by existing APIs, such as AI context, reports, audit exports, mapping profiles, or bundle manifests.

The viewer must preserve Initial Full-Access Prototype semantics: it shows raw content without default redaction, but it must not read outside the current case workspace or expose secrets from config / env / system locations.

## 4. Non-Goals

This slice does not implement:

* arbitrary filesystem browsing;
* file editing, deletion, renaming, moving, or upload;
* command execution;
* approval gates, command blockers, or dangerous-command policy;
* default redaction or masking;
* syntax highlighting;
* CSV table rendering;
* JSON pretty printing;
* binary inline rendering for PDF, DOCX, images, EVTX, ZIP, or executable files;
* cross-case artifact access;
* new EvidenceRecord creation;
* Graph / Task / Audit writes;
* MiniMax or any LLM call.

## 5. Backend Design

### 5.1 Service

Create:

`backend/app/services/artifact_view.py`

Core function:

```python
def read_case_artifact(
    runtime: RuntimePaths,
    case_id: str,
    ref_type: str,
    ref: str,
    artifact: str = "raw",
    offset: int = 0,
    limit: int = DEFAULT_LIMIT_BYTES,
) -> dict[str, Any]:
    ...
```

The service is read-only and composes existing case read helpers.

Supported references:

* `ref_type=evidence`, `ref=<evidence_id>`, `artifact=raw`
  * resolves to the Evidence `stored_rel_path`.
* `ref_type=command`, `ref=<command_id>`, `artifact=stdout`
  * resolves to `stdout_rel_path`.
* `ref_type=command`, `ref=<command_id>`, `artifact=stderr`
  * resolves to `stderr_rel_path`.
* `ref_type=command`, `ref=<command_id>`, `artifact=evidence`
  * resolves to command `evidence_rel_path`.
* `ref_type=rel_path`, `ref=cases/<case_id>/...`, `artifact=file`
  * resolves only if the path is relative to `TRACEUSB_HOME`, starts with the current case prefix, and remains inside `TRACEUSB_HOME/cases/<case_id>/` after resolution.

Invalid combinations return 400. Missing cases or missing artifacts return 404.

### 5.2 Path Safety

The service must use existing path primitives:

* `safe_case_dir(runtime, case_id)` to validate and locate the case.
* `RuntimePaths.abs_from_rel(rel_path)` to reject absolute paths, drive-qualified paths, rooted paths, and `..` escapes from `TRACEUSB_HOME`.

Then it must additionally enforce case containment:

```text
resolved_path.relative_to(case_dir)
```

This endpoint is allowed to restrict file reads to the current case workspace. That is evidence containment, not a command whitelist, not an approval gate, and not a Full-Access command restriction.

The service must reject:

* `../config/local.env`
* absolute paths such as `C:\...`
* drive-qualified paths such as `D:\...`
* UNC paths
* rel paths under a different case ID
* rel paths outside `cases/<case_id>/`

### 5.3 Bounded Text Read

Defaults:

```text
DEFAULT_LIMIT_BYTES = 65536
MAX_LIMIT_BYTES = 262144
```

Request semantics:

* `offset` is byte offset, default `0`, must be `>= 0`.
* `limit` is bytes to read, default `65536`, clamped or rejected above `262144`; v1 should reject invalid values with 400.
* The service reads at most `limit` bytes.
* Response includes `size`, `offset`, `limit`, `returned_bytes`, `next_offset`, and `truncated`.

Text decoding:

1. Detect likely binary using the first chunk: null bytes or high control-byte ratio.
2. If binary, return `is_binary=true`, metadata, and empty `content_text`.
3. If text, decode with `utf-8-sig`.
4. On decode failure, fallback to `gb18030`.
5. On second failure, fallback to UTF-8 with replacement and add a warning.

This keeps the prototype non-redacting while avoiding UI crashes on mixed encodings.

### 5.4 Response Shape

```json
{
  "case_id": "CASE-...",
  "ref_type": "command",
  "ref": "CMD-...",
  "artifact": "stdout",
  "rel_path": "cases/CASE-.../evidence/commands/CMD-....stdout.txt",
  "abs_path": "E:\\TraceUSB\\cases\\CASE-...\\evidence\\commands\\CMD-....stdout.txt",
  "filename": "CMD-....stdout.txt",
  "size": 12345,
  "sha256": "optional file hash",
  "offset": 0,
  "limit": 65536,
  "returned_bytes": 4096,
  "next_offset": 4096,
  "truncated": true,
  "is_binary": false,
  "encoding": "utf-8-sig",
  "content_text": "...",
  "warnings": [],
  "side_effects": {
    "writes_case_db": false,
    "writes_files": false,
    "writes_audit": false,
    "calls_llm": false,
    "executes_commands": false
  }
}
```

`sha256` may be computed from the whole artifact file using streaming read. For Evidence raw files, this should match the Evidence record SHA256.

## 6. API Design

Add:

`GET /api/cases/{case_id}/artifacts/view`

Query:

* `ref_type`: `evidence` / `command` / `rel_path`
* `ref`: Evidence ID, Command ID, or case-local rel path depending on `ref_type`
* `artifact`: `raw`, `stdout`, `stderr`, `evidence`, or `file`
* `offset`: optional integer
* `limit`: optional integer

Constraints:

* read-only;
* no audit write;
* no LLM call;
* no command execution;
* no Graph / Task / EvidenceRecord / Command writes;
* no default redaction;
* no arbitrary filesystem browsing.

## 7. Frontend Design

Create:

`frontend/src/components/ArtifactViewerDrawer.tsx`

Add client types and function in:

`frontend/src/api/client.ts`

```typescript
export interface ArtifactViewRequest {
  ref_type: "evidence" | "command" | "rel_path";
  ref: string;
  artifact: "raw" | "stdout" | "stderr" | "evidence" | "file";
  offset?: number;
  limit?: number;
}

export interface ArtifactViewResponse {
  case_id: string;
  ref_type: string;
  ref: string;
  artifact: string;
  rel_path: string;
  abs_path: string;
  filename: string;
  size: number;
  sha256: string;
  offset: number;
  limit: number;
  returned_bytes: number;
  next_offset: number | null;
  truncated: boolean;
  is_binary: boolean;
  encoding: string;
  content_text: string;
  warnings: string[];
  side_effects: Record<string, boolean>;
}
```

UI behavior:

* Drawer title: `Artifact Viewer`
* Shows ref metadata, rel path, abs path, SHA256, size, offset and truncation state.
* For text: shows raw `content_text` in a fixed-height preformatted panel.
* For binary: shows metadata and `Binary artifact - use filesystem/export path` message.
* Buttons:
  * `Open artifact`
  * `Load next chunk` when `truncated=true` and `next_offset` is present.
  * `Copy rel path`

Initial integration points:

* `CommandOutput.tsx`: buttons for stdout, stderr, and command evidence JSON.
* `CommandCenter.tsx` Agent Loop step: buttons for stdout / stderr / command evidence when rel paths are present.
* `EvidenceSearch.tsx`: button to open raw Evidence by evidence_id.
* `InvestigationNotebook.tsx`: buttons to open raw Evidence and command stdout/stderr from recent Evidence & Commands.

Optional if low-cost during implementation:

* Case Graph command/evidence lists may reuse the same drawer, but this is not required for v1 completion if it expands scope.

## 8. Testing Strategy

### 8.1 Backend Tests

Create:

`backend/tests/test_artifact_view.py`

Cover:

1. reading raw Evidence by `evidence_id`;
2. reading command stdout by `command_id`;
3. reading command stderr by `command_id`;
4. reading command evidence JSON by `command_id`;
5. offset / limit bounded chunk read;
6. large text returns `truncated=true` and `next_offset`;
7. binary file returns `is_binary=true` and empty `content_text`;
8. UTF-8 BOM and GB18030 fallback behavior;
9. missing case returns 404 through API;
10. missing ref returns 404 through API;
11. invalid ref_type / artifact combinations return 400;
12. path traversal and absolute path refs are rejected;
13. rel path for another case is rejected;
14. read before / after does not change Graph / Task / Audit.

### 8.2 Frontend UI-State Tests

Extend:

`frontend/src/pages/__tests__/ui-state.test.mjs`

Check:

* API client exposes `ArtifactViewRequest`, `ArtifactViewResponse`, and `getCaseArtifact`.
* `ArtifactViewerDrawer` renders `Artifact Viewer`, `Open artifact`, `Load next chunk`, `Binary artifact`, `content_text`, `side_effects`, `ref_type`, and `artifact`.
* `CommandOutput` exposes artifact viewer actions for stdout, stderr, and command evidence.
* `CommandCenter` exposes artifact viewer actions for Agent Loop stdout/stderr/evidence paths.
* `EvidenceSearch` exposes raw Evidence viewer action.
* `InvestigationNotebook` exposes raw Evidence and command stdout/stderr viewer actions.

### 8.3 Portable Smoke

Extend `scripts/smoke_portable.py` after Command execution and case read endpoints are available.

New keys:

```text
artifact_view_status=200
artifact_view_command_stdout_readable=True
artifact_view_command_stderr_readable=True
artifact_view_command_evidence_readable=True
artifact_view_evidence_readable=True
artifact_view_bounded_offset_works=True
artifact_view_path_traversal_rejected=True
artifact_view_binary_returns_metadata=True
artifact_view_no_side_effect=True
```

Smoke should:

1. Read the portable smoke command stdout via `ref_type=command&artifact=stdout`.
2. Read command stderr via `artifact=stderr`.
3. Read command evidence JSON via `artifact=evidence`.
4. Read a known raw Evidence via `ref_type=evidence&artifact=raw`.
5. Verify `offset` / `limit` by reading a small chunk and the next chunk.
6. Create or reuse a small binary case-local artifact and verify metadata-only response.
7. Attempt `ref_type=rel_path&ref=../config/local.env` and assert rejection.
8. Compare Graph / Task / Audit before and after viewer reads.

## 9. Documentation Updates

Update:

* `docs/design/10_UI_WORKFLOW.md`
* `docs/design/14_ACCEPTANCE_CRITERIA.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* `docs/design/22_P0_STATUS_MATRIX.md`

Record:

* Artifact Viewer v1 is P1 read-only case-local artifact viewing.
* It uses typed references and bounded reads.
* It is not a file manager and does not browse arbitrary filesystem paths.
* It does not call LLM, execute commands, write audit, write Graph / Task / confirmed fact, or redact content by default.

## 10. Acceptance Criteria

1. `GET /api/cases/{case_id}/artifacts/view` is available.
2. Evidence raw files are readable by `evidence_id`.
3. Command stdout, stderr, and command evidence JSON are readable by `command_id`.
4. Known case-local rel paths can be read only when they resolve inside the current case directory.
5. Path traversal, absolute paths, drive-qualified paths, UNC paths, and other-case rel paths are rejected.
6. Bounded offset / limit reads work and expose `truncated` plus `next_offset`.
7. Binary artifacts return metadata instead of decoded content.
8. Viewer read does not change Graph / Task / Audit.
9. UI exposes an `Artifact Viewer` drawer from CommandOutput, CommandCenter, EvidenceSearch, and InvestigationNotebook.
10. Backend focused tests pass.
11. Frontend UI-state tests pass.
12. Frontend build passes.
13. Embedded portable build passes.
14. Portable smoke outputs artifact viewer evidence keys.
15. Status matrix records new P1 verification evidence.

## 11. Risks

1. **Path traversal / case escape**: must enforce both `TRACEUSB_HOME` containment and current case directory containment.
2. **Accidental credential file read**: only case-local paths are allowed; config/env/system paths are rejected. This is not content redaction.
3. **Large file memory pressure**: read bounded chunks by offset / limit, not whole files for UI payload.
4. **Binary decode garbage**: return metadata-only for binary files.
5. **Scope creep into a file manager**: v1 has no directory listing, no arbitrary browse tree, and no write actions.
6. **UI duplication**: keep a reusable `ArtifactViewerDrawer` component and call it from multiple surfaces.

## 12. Self-Review Notes

* Scope is one bounded P1 slice.
* No command restriction, no approval gate, no default redaction.
* Path containment is a file-read safety requirement, not a command policy restriction.
* No LLM dependency.
* No new persistence table.
* Portable smoke keys are explicit.
