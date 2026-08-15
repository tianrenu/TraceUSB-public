# Deterministic Timeline Builder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a read-only record-level Investigation Timeline over Evidence, Command, and Audit records.

**Architecture:** Add a focused `timeline` service that reuses `case_read` read APIs, normalizes events in memory, and exposes `GET /api/cases/{case_id}/timeline`. Add a Dashboard timeline panel and portable smoke checks. Do not add a persisted timeline table or parse raw log event times.

**Tech Stack:** Python + FastAPI + SQLModel read helpers, React + TypeScript + Ant Design, existing portable smoke harness.

---

## File Structure

- Create: `backend/app/services/timeline.py`
  - Build deterministic timeline events from Evidence, Command, and Audit records.
- Create: `backend/app/api/timeline.py`
  - Expose `GET /api/cases/{case_id}/timeline`.
- Create: `backend/tests/test_timeline.py`
  - Cover sorting, filters, limits, read-only behavior, analyzer audit events, newly created case audit, 404, and key non-exposure.
- Modify: `backend/app/main.py`
  - Register timeline router.
- Modify: `frontend/src/api/client.ts`
  - Add timeline interfaces and `getCaseTimeline`.
- Modify: `frontend/src/pages/Dashboard.tsx`
  - Add `Investigation Timeline` panel with Evidence / Command / Audit filters.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Add source-level frontend contract tests.
- Modify: `scripts/smoke_portable.py`
  - Assert timeline endpoint, sorting, analyzer audit events, repeated count stability, and Evidence ID presence.
- Modify design docs:
  - `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  - `docs/design/10_UI_WORKFLOW.md`
  - `docs/design/11_REPORT_GENERATOR.md`
  - `docs/design/14_ACCEPTANCE_CRITERIA.md`
  - `docs/design/20_P0_FASTAPI_ENDPOINTS.md`

---

### Task 0: Workspace Checkpoint

**Files:**
- Read-only check only.

- [ ] **Step 1: Confirm no Git repository**

Run:

```powershell
git rev-parse --is-inside-work-tree
```

Expected:

```text
fatal: not a git repository (or any of the parent directories): .git
```

- [ ] **Step 2: Use verification checkpoints instead of commits**

Execution note:

```text
This workspace has no .git directory. Replace commit checkpoints with explicit test/build/smoke evidence and changed-file summaries.
```

---

### Task 1: Backend Timeline RED Tests

**Files:**
- Create: `backend/tests/test_timeline.py`

- [ ] **Step 1: Write backend tests before implementation**

Create tests with these behaviors:

```python
from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.db.models import CommandRecord
from app.db.session import create_session
from app.main import app
from app.services.case_status import build_case_status
from app.services.cases import create_case_workspace
from app.services.persistence_analysis import analyze_persistence
from app.services.scenarios import load_builtin_scenario
from app.services.timeline import build_case_timeline
from app.services.triage_correlation import correlate_triage


def _load_scenario(runtime: RuntimePaths, case_id: str = "CASE-20260628-timeline"):
    return load_builtin_scenario(
        runtime=runtime,
        scenario_id="multi-hop-trace-001",
        case_id=case_id,
        case_name="Timeline Demo",
        customer_name="Synthetic Lab",
    )


def test_timeline_merges_records_and_commit_audits(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = _load_scenario(runtime)
    analyze_persistence(runtime, scenario["case"]["case_id"], commit=True)
    correlate_triage(runtime, scenario["case"]["case_id"], commit=True)

    timeline = build_case_timeline(runtime, scenario["case"]["case_id"])

    assert timeline["case_id"] == scenario["case"]["case_id"]
    assert timeline["total_events"] == len(timeline["events"])
    assert {event["kind"] for event in timeline["events"]} >= {"evidence", "audit"}
    actions = {event["audit_action"] for event in timeline["events"]}
    assert "persistence_analysis.committed" in actions
    assert "triage_correlation.committed" in actions
    assert any(event["evidence_ids"] for event in timeline["events"])


def test_timeline_is_sorted_and_null_timestamps_sort_last(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = _load_scenario(runtime, "CASE-20260628-timeline-sort")
    case_id = scenario["case"]["case_id"]
    db_path = tmp_path / "cases" / case_id / "case.db"
    with create_session(db_path) as session:
        session.add(
            CommandRecord(
                command_id="CMD-TIMELINE-NULL",
                case_id=case_id,
                command_text="echo null-time",
                shell_type="cmd",
                started_at=None,
                finished_at=None,
                evidence_id="EV-NULL",
            )
        )
        session.commit()

    events = build_case_timeline(runtime, case_id)["events"]
    timestamped = [event["ts"] for event in events if event["ts"]]

    assert timestamped == sorted(timestamped)
    assert events[-1]["ref_id"] == "CMD-TIMELINE-NULL"


def test_timeline_filters_and_limits_after_sorting(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = _load_scenario(runtime, "CASE-20260628-timeline-filter")

    timeline = build_case_timeline(
        runtime,
        scenario["case"]["case_id"],
        source_types=["audit"],
        limit=2,
    )

    assert len(timeline["events"]) == 2
    assert timeline["source_types"] == ["audit"]
    assert {event["kind"] for event in timeline["events"]} == {"audit"}
    assert [event["sort_index"] for event in timeline["events"]] == [0, 1]


def test_timeline_call_is_read_only(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = _load_scenario(runtime, "CASE-20260628-timeline-readonly")
    before = build_case_status(runtime, scenario["case"]["case_id"])["summary_counts"]

    build_case_timeline(runtime, scenario["case"]["case_id"])

    after = build_case_status(runtime, scenario["case"]["case_id"])["summary_counts"]
    assert after == before


def test_case_created_audit_appears_for_new_case(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime=runtime,
        case_id="CASE-20260628-timeline-empty",
        name="Empty Timeline",
        customer_name="Synthetic Lab",
    )

    timeline = build_case_timeline(runtime, workspace.case_id)

    assert len(timeline["events"]) == 1
    assert timeline["events"][0]["kind"] == "audit"
    assert timeline["events"][0]["audit_action"] == "case.created"


def test_timeline_api_contract_and_errors(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": "CASE-20260628-timeline-api",
            "case_name": "Timeline API",
            "customer_name": "Synthetic Lab",
        },
    )

    response = client.get(
        "/api/cases/CASE-20260628-timeline-api/timeline",
        params={"source_types": "evidence,audit", "limit": 3},
    )
    missing = client.get("/api/cases/CASE-20260628-missing/timeline")
    invalid_filter = client.get(
        "/api/cases/CASE-20260628-timeline-api/timeline",
        params={"source_types": "evidence,unknown"},
    )

    assert response.status_code == 200
    assert len(response.json()["events"]) == 3
    assert {event["kind"] for event in response.json()["events"]}.issubset(
        {"evidence", "audit"}
    )
    assert missing.status_code == 404
    assert invalid_filter.status_code == 400


def test_timeline_api_does_not_expose_minimax_key(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": "CASE-20260628-timeline-nokey",
            "case_name": "Timeline No Key",
            "customer_name": "Synthetic Lab",
        },
    )

    response = client.get("/api/cases/CASE-20260628-timeline-nokey/timeline")

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_timeline.py -q
Pop-Location
```

Expected:

```text
ModuleNotFoundError: No module named 'app.services.timeline'
```

---

### Task 2: Backend Timeline GREEN

**Files:**
- Create: `backend/app/services/timeline.py`
- Create: `backend/app/api/timeline.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_timeline.py`

- [ ] **Step 1: Implement timeline service**

Create `build_case_timeline(runtime, case_id, source_types=None, limit=None)` with:

```python
ALLOWED_SOURCE_TYPES = ("evidence", "command", "audit")
KIND_ORDER = {"evidence": 0, "command": 1, "audit": 2}

def build_case_timeline(
    runtime: RuntimePaths,
    case_id: str,
    source_types: list[str] | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    selected_sources = _normalize_source_types(source_types)
    if limit is not None and limit < 1:
        raise ValueError("Timeline limit must be positive")
    events: list[dict[str, Any]] = []
    if "evidence" in selected_sources:
        events.extend(_event_from_evidence(item) for item in list_evidence(runtime, case_id))
    if "command" in selected_sources:
        events.extend(_event_from_command(item) for item in list_commands(runtime, case_id))
    if "audit" in selected_sources:
        events.extend(_event_from_audit(item) for item in list_audit_events(runtime, case_id))
    sorted_events = sorted(events, key=_event_sort_key)
    for index, event in enumerate(sorted_events):
        event["sort_index"] = index
    if limit is not None:
        sorted_events = sorted_events[:limit]
    return {
        "case_id": case_id,
        "events": sorted_events,
        "source_types": selected_sources,
        "total_events": len(sorted_events),
    }
```

Implementation rules:

- Validate `source_types` against `ALLOWED_SOURCE_TYPES`.
- Raise `ValueError("Unsupported timeline source type: <value>")` for invalid values.
- Raise `ValueError("Timeline limit must be positive")` for limit less than 1.
- Use `list_evidence`, `list_commands`, and `list_audit_events`.
- Map each source to a stable event dict with keys from the spec.
- Use command `started_at`, then `finished_at`, then `None`.
- Sort by parsed timestamp, null-last, then kind order, then ref ID.
- Add `sort_index` after sorting and before limit.
- Return `total_events` as the number of events after filtering and limiting.

- [ ] **Step 2: Implement API router**

Create `backend/app/api/timeline.py`:

```python
@router.get("/cases/{case_id}/timeline")
def get_case_timeline(
    case_id: str,
    source_types: str | None = Query(default=None),
    limit: int | None = Query(default=None),
):
    selected_source_types = (
        [item.strip() for item in source_types.split(",")]
        if source_types is not None
        else None
    )
    try:
        return build_case_timeline(
            resolve_runtime_paths(),
            case_id,
            source_types=selected_source_types,
            limit=limit,
        )
    except CaseReadNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

Error mapping:

- `CaseReadNotFound` -> 404
- `ValueError` -> 400

- [ ] **Step 3: Register router in main**

Import `timeline_router` and include it with other case routers.

- [ ] **Step 4: Run backend timeline tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_timeline.py -q
Pop-Location
```

Expected:

```text
7 passed
```

---

### Task 3: Frontend Timeline UI

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/Dashboard.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add frontend RED tests**

Add ui-state tests asserting:

- `CaseTimelineEvent`, `CaseTimelineResponse`, and `getCaseTimeline` exist.
- `Dashboard.tsx` imports `getCaseTimeline`.
- Dashboard renders `Investigation Timeline`.
- Dashboard includes filters for `Evidence`, `Command`, and `Audit`.
- Dashboard renders `Evidence ID`, `timelineLoading`, and `timelineError`.

- [ ] **Step 2: Run UI tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: new tests fail before frontend implementation.

- [ ] **Step 3: Implement API client types**

Add:

```typescript
export interface CaseTimelineEvent {
  ts: string | null;
  kind: "evidence" | "command" | "audit" | string;
  ref_id: string;
  title: string;
  summary: string;
  evidence_ids: string[];
  source_type: string;
  audit_action: string;
  command_id: string;
  task_id: string;
  rel_path: string;
  abs_path: string;
  severity: string;
  sort_index: number;
}

export interface CaseTimelineResponse {
  case_id: string;
  events: CaseTimelineEvent[];
  source_types: string[];
  total_events: number;
}

export async function getCaseTimeline(
  caseId: string,
  sourceTypes?: string[]
): Promise<CaseTimelineResponse> {
  const params = new URLSearchParams();
  if (sourceTypes && sourceTypes.length > 0) {
    params.set("source_types", sourceTypes.join(","));
  }
  const query = params.toString();
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/timeline${query ? `?${query}` : ""}`
  );
  return readJsonOrThrow<CaseTimelineResponse>(response, "case timeline");
}
```

- [ ] **Step 4: Implement Dashboard panel**

Add state:

```typescript
const [timeline, setTimeline] = useState<CaseTimelineResponse | null>(null);
const [timelineSourceTypes, setTimelineSourceTypes] = useState<string[]>([
  "evidence",
  "command",
  "audit"
]);
const [timelineLoading, setTimelineLoading] = useState(false);
const [timelineError, setTimelineError] = useState<string | null>(null);
```

Load timeline after status loads and when filters change. Render an `Investigation Timeline` panel with a compact `List`, kind tags, timestamp, title, reference ID, Evidence ID chips, and rel path.

- [ ] **Step 5: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected:

```text
ui-state tests pass
vite build exits 0
```

---

### Task 4: Smoke and Docs

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify design docs listed in File Structure

- [ ] **Step 1: Extend portable smoke**

After persistence and triage correlation commits, call:

```python
timeline_status, _, timeline_body = request(
    "GET",
    f"{BASE_URL}/api/cases/{args.case_id}/timeline",
)
timeline_repeat_status, _, timeline_repeat_body = request(
    "GET",
    f"{BASE_URL}/api/cases/{args.case_id}/timeline",
)
```

Assert:

- both status values are 200.
- `len(timeline["events"]) >= 1`.
- non-null timestamps are sorted.
- `persistence_analysis.committed` exists.
- `triage_correlation.committed` exists.
- at least one event has an Evidence ID.
- repeat count is stable.

- [ ] **Step 2: Update design docs**

Add concise P0 Timeline notes:

- `08_LOG_IMPORT_AND_PARSING.md`: P0 timeline does not parse raw event-level timestamps.
- `10_UI_WORKFLOW.md`: Dashboard includes Investigation Timeline.
- `11_REPORT_GENERATOR.md`: Final report draft remains future; Timeline is prerequisite.
- `14_ACCEPTANCE_CRITERIA.md`: Windows triage scenario includes timeline view.
- `20_P0_FASTAPI_ENDPOINTS.md`: Add `GET /api/cases/{case_id}/timeline` contract and constraints.

---

### Task 5: Full Verification

**Files:**
- Verification only.

- [ ] **Step 1: Run targeted backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_timeline.py tests/test_persistence_analysis.py tests/test_traceability.py tests/test_triage_correlation.py -q
Pop-Location
```

- [ ] **Step 2: Run full backend suite**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

- [ ] **Step 3: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

- [ ] **Step 4: Rebuild portable package**

Run:

```powershell
scripts\build_portable.ps1 -Clean -CreateVenvRuntime
```

- [ ] **Step 5: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-TIMELINE-SMOKE
```

Expected key output includes:

```text
timeline_status=200
timeline_repeat_status=200
timeline_event_count=<positive integer>
timeline_sorted=True
timeline_has_persistence_commit=True
timeline_has_triage_correlation_commit=True
timeline_has_evidence_refs=True
timeline_repeat_count_stable=True
```

- [ ] **Step 6: Post-smoke hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-TIMELINE-SMOKE
Get-NetTCPConnection -LocalPort 8765 -ErrorAction SilentlyContinue
```

Expected:

```text
Only local.env.example is present in config
Smoke case path returns False
No Listening connection remains on 8765
```

---

## Self-Review

**Spec coverage:** The plan covers service, API, frontend, smoke, docs, read-only behavior, null-safe sorting, filtering, limit, analyzer audit events, and full verification.

**Placeholder scan:** This plan contains no open placeholders. It intentionally replaces commit checkpoints because this workspace is not a Git repository.

**Type consistency:** Backend public function is `build_case_timeline`. API function is `get_case_timeline`. Frontend function is `getCaseTimeline`. Endpoint is `/api/cases/{case_id}/timeline`.
