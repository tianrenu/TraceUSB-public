# AI Direct Command Context / Review Workbench v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist every AI Direct Command Agent Loop as a deterministic context packet and expose it through read APIs, UI review controls, portable smoke, and status evidence.

**Architecture:** Add a focused `ai_context` backend service that writes deterministic JSON artifacts under `cases/<case_id>/ai/context/` and appends `ai.context.saved` audit. Integrate it into existing Agent Loop terminal paths without changing LLM decisions or command execution. Expose case-local read APIs and render a Command Center review workbench that treats AI rationale as advisory, not confirmed fact.

**Tech Stack:** Python/FastAPI/SQLModel, React/Vite/TypeScript/Ant Design, existing fake MiniMax response test path, existing portable smoke harness.

---

## File Structure

Create:

* `backend/app/services/ai_context.py` - deterministic context packet builder, writer, list/read helpers.
* `backend/tests/test_ai_context.py` - service and API tests for context artifacts.

Modify:

* `backend/app/services/orchestrator.py` - call context writer in all terminal Agent Loop paths and return `context_packet`.
* `backend/app/api/cases.py` or existing case route module - add `GET /api/cases/{case_id}/ai/contexts` and `GET /api/cases/{case_id}/ai/contexts/{context_id}`.
* `backend/tests/test_orchestrator.py` - assert loop responses include context packet in stopped / parse error / max steps paths.
* `backend/tests/test_api_p0.py` - API contract coverage if the case route module is not already covered by `test_ai_context.py`.
* `backend/tests/test_smoke_portable_helpers.py` - source checks for new smoke keys.
* `frontend/src/api/client.ts` - context packet/list/read types and API functions.
* `frontend/src/pages/CommandCenter.tsx` - render Context / Review Workbench and context list/read controls.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - source-based UI-state contract tests.
* `scripts/smoke_portable.py` - verify context packet, list/read API, audit and no Graph/Task side effects.
* `docs/design/09_AI_ORCHESTRATOR.md` - record P1 context packet behavior.
* `docs/design/10_UI_WORKFLOW.md` - record Command Center review workbench.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - add AI Direct Command context acceptance.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - add context APIs and response fields.
* `docs/design/22_P0_STATUS_MATRIX.md` - add verified P1 status after tests/smoke pass.

Repo note: this workspace is not a git repository, so commit steps are intentionally omitted. Preserve audit/checkpoint evidence instead.

---

### Task 1: Backend Context Service

**Files:**

* Create: `backend/app/services/ai_context.py`
* Create: `backend/tests/test_ai_context.py`

- [ ] **Step 1: Write failing service tests**

Add tests:

```python
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.ai_context import list_agent_loop_contexts, read_agent_loop_context, save_agent_loop_context
from app.services.audit import list_audit_events
from app.services.cases import create_case_workspace


def test_save_agent_loop_context_writes_json_sha256_and_audit(tmp_path):
    runtime = RuntimePaths(tmp_path)
    workspace = create_case_workspace(runtime, "CASE-20260630-AICTX", "AI Context", "Synthetic Lab")
    result = save_agent_loop_context(
        runtime,
        {
            "case_id": workspace.case_id,
            "objective": "检查网络连接",
            "status": "stopped",
            "max_steps": 2,
            "steps": [
                {
                    "step_index": 1,
                    "action": "run_command",
                    "command_id": "CMD-AI-CTX-0001",
                    "command_text": "echo ai-context",
                    "shell_type": "cmd",
                    "reason": "collect connection baseline",
                    "exit_code": 0,
                    "evidence_id": "EV-CMD-AI-CTX-0001",
                    "stdout_rel_path": f"cases/{workspace.case_id}/evidence/commands/CMD-AI-CTX-0001.stdout.txt",
                    "stderr_rel_path": f"cases/{workspace.case_id}/evidence/commands/CMD-AI-CTX-0001.stderr.txt",
                    "evidence_rel_path": f"cases/{workspace.case_id}/evidence/commands/CMD-AI-CTX-0001.evidence.json",
                    "output_sha256": "a" * 64,
                },
                {
                    "step_index": 2,
                    "action": "stop",
                    "summary": "采集完成",
                    "next_steps": ["Review EV-CMD-AI-CTX-0001"],
                },
            ],
            "summary": "采集完成",
            "progress_note": "# AI 阶段推进记录\n\n- EV-CMD-AI-CTX-0001\n",
            "evidence_ids": ["EV-CMD-AI-CTX-0001"],
        },
    )

    assert result["context_id"].startswith("AICTX-")
    assert result["rel_path"].startswith(f"cases/{workspace.case_id}/ai/context/")
    assert Path(result["abs_path"]).is_file()
    assert len(result["sha256"]) == 64
    assert result["audit"]["action_type"] == "ai.context.saved"

    packet = read_agent_loop_context(runtime, workspace.case_id, result["context_id"])
    assert packet["schema_version"] == "traceusb.ai_context.v1"
    assert packet["steps"][0]["ai_reason"] == "collect connection baseline"
    assert packet["steps"][0]["advisory_fields"] == ["ai_reason"]
    assert packet["steps"][1]["advisory_fields"] == ["summary", "next_steps"]
    assert packet["side_effects"]["writes_graph"] is False
    assert packet["side_effects"]["writes_task"] is False
    assert packet["side_effects"]["calls_llm"] is False
    assert packet["side_effects"]["executes_commands"] is False

    audits = list_audit_events(workspace.db_path)
    assert any(event["action_type"] == "ai.context.saved" for event in audits)
```

Add list/read coverage:

```python
def test_list_agent_loop_contexts_returns_summary_and_bounds_broken_json(tmp_path):
    runtime = RuntimePaths(tmp_path)
    workspace = create_case_workspace(runtime, "CASE-20260630-AICTX-LIST", "AI Context", "Synthetic Lab")
    saved = save_agent_loop_context(
        runtime,
        {
            "case_id": workspace.case_id,
            "objective": "检查服务",
            "status": "max_steps_reached",
            "max_steps": 1,
            "steps": [],
            "summary": "AI Direct Command Agent Loop reached max steps (1) and stopped.",
            "progress_note": "# AI 阶段推进记录\n",
            "evidence_ids": [],
        },
    )
    broken_path = runtime.case_dir(workspace.case_id) / "ai" / "context" / "AICTX-broken.json"
    broken_path.write_text("{not-json", encoding="utf-8")

    listing = list_agent_loop_contexts(runtime, workspace.case_id)

    assert listing["case_id"] == workspace.case_id
    assert [item["context_id"] for item in listing["contexts"]] == [saved["context_id"]]
    assert listing["contexts"][0]["objective"] == "检查服务"
    assert listing["contexts"][0]["status"] == "max_steps_reached"
    assert listing["warnings"]
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_ai_context.py -q
Pop-Location
```

Expected: fails with `ModuleNotFoundError: No module named 'app.services.ai_context'`.

- [ ] **Step 3: Implement `ai_context.py`**

Implement these functions:

```python
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.cases import get_case_workspace

SCHEMA_VERSION = "traceusb.ai_context.v1"
CONTEXT_ID_RE = re.compile(r"^AICTX-[0-9TZa-fA-F-]+$")


def save_agent_loop_context(runtime: RuntimePaths, loop_result: dict[str, Any]) -> dict[str, Any]:
    case_id = str(loop_result.get("case_id", "")).strip()
    workspace = get_case_workspace(runtime, case_id)
    context_dir = workspace.case_dir / "ai" / "context"
    context_dir.mkdir(parents=True, exist_ok=True)
    context_id = _new_context_id()
    packet = _build_packet(context_id, loop_result)
    abs_path = context_dir / f"{context_id}.json"
    _write_json(abs_path, packet)
    sha256 = _sha256_file(abs_path)
    rel_path = runtime.relative_to_home(abs_path)
    audit = append_audit_event(
        workspace.db_path,
        action_type="ai.context.saved",
        actor="system",
        target_id=context_id,
        details={
            "context_id": context_id,
            "rel_path": rel_path,
            "sha256": sha256,
            "objective": packet["objective"],
            "status": packet["status"],
            "step_count": len(packet["steps"]),
            "evidence_ids": packet["evidence_ids"],
        },
    )
    return {
        "context_id": context_id,
        "abs_path": str(abs_path),
        "rel_path": rel_path,
        "sha256": sha256,
        "audit": audit,
    }


def list_agent_loop_contexts(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    workspace = get_case_workspace(runtime, case_id)
    context_dir = workspace.case_dir / "ai" / "context"
    contexts: list[dict[str, Any]] = []
    warnings: list[str] = []
    if context_dir.exists():
        for path in sorted(context_dir.glob("AICTX-*.json")):
            try:
                packet = _read_json(path)
                contexts.append(_summary_from_packet(runtime, path, packet))
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                warnings.append(f"{path.name}: {exc}")
    contexts.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    return {"case_id": workspace.case_id, "contexts": contexts, "warnings": warnings}


def read_agent_loop_context(runtime: RuntimePaths, case_id: str, context_id: str) -> dict[str, Any]:
    workspace = get_case_workspace(runtime, case_id)
    safe_context_id = _validate_context_id(context_id)
    path = workspace.case_dir / "ai" / "context" / f"{safe_context_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"AI context not found: {safe_context_id}")
    return _read_json(path)
```

Add helper functions for `_build_packet`, `_normalize_step`, `_summary_from_packet`, `_write_json`, `_read_json`, `_sha256_file`, `_new_context_id`, and `_validate_context_id`. `_normalize_step` must convert `reason` to `ai_reason` and add advisory markers.

- [ ] **Step 4: Run service tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_ai_context.py -q
Pop-Location
```

Expected: service tests pass.

---

### Task 2: Agent Loop Integration

**Files:**

* Modify: `backend/app/services/orchestrator.py`
* Modify: `backend/tests/test_orchestrator.py`

- [ ] **Step 1: Write failing orchestrator tests**

Add assertions to existing Agent Loop tests:

```python
def _assert_context_packet(result):
    context = result["context_packet"]
    assert context["context_id"].startswith("AICTX-")
    assert context["rel_path"].startswith(f"cases/{result['case_id']}/ai/context/")
    assert len(context["sha256"]) == 64
    assert context["audit"]["action_type"] == "ai.context.saved"
```

In stopped path test:

```python
_assert_context_packet(result)
packet = json.loads(Path(result["context_packet"]["abs_path"]).read_text(encoding="utf-8"))
assert packet["status"] == "stopped"
assert packet["steps"][0]["ai_reason"] == "collect process list"
assert packet["steps"][0]["advisory_fields"] == ["ai_reason"]
```

In parse error path:

```python
assert result["status"] == "llm_parse_error"
_assert_context_packet(result)
```

In max steps path:

```python
assert result["status"] == "max_steps_reached"
_assert_context_packet(result)
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_orchestrator.py -q
Pop-Location
```

Expected: fails because `context_packet` is missing.

- [ ] **Step 3: Integrate context writer**

In `backend/app/services/orchestrator.py`, import:

```python
from app.services.ai_context import save_agent_loop_context
```

Change `_loop_result` to accept `runtime: RuntimePaths | None = None` and save context when runtime is provided:

```python
def _loop_result(
    case_id: str,
    objective: str,
    status: str,
    max_steps: int,
    steps: list[dict[str, Any]],
    summary: str,
    progress_note: str,
    evidence_ids: list[str],
    runtime: RuntimePaths | None = None,
) -> dict[str, Any]:
    result = {
        "case_id": case_id,
        "objective": objective,
        "status": status,
        "max_steps": max_steps,
        "steps": steps,
        "summary": summary,
        "progress_note": progress_note,
        "evidence_ids": evidence_ids,
    }
    if runtime is not None:
        result["context_packet"] = save_agent_loop_context(runtime, result)
    return result
```

Update every `_loop_result` call in `run_ai_direct_command_loop` to pass `runtime=runtime`.

- [ ] **Step 4: Run orchestrator tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_orchestrator.py tests/test_ai_context.py -q
Pop-Location
```

Expected: pass.

---

### Task 3: Context Read APIs

**Files:**

* Modify: existing case API route module, likely `backend/app/api/cases.py`
* Modify: `backend/tests/test_ai_context.py`

- [ ] **Step 1: Write failing API tests**

Add tests:

```python
from fastapi.testclient import TestClient

from app.main import app
from app.api import settings as settings_api


def test_ai_context_list_and_read_api(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_api, "resolve_runtime_paths", lambda: RuntimePaths(tmp_path))
    runtime = RuntimePaths(tmp_path)
    workspace = create_case_workspace(runtime, "CASE-20260630-AICTX-API", "AI Context", "Synthetic Lab")
    saved = save_agent_loop_context(
        runtime,
        {
            "case_id": workspace.case_id,
            "objective": "检查网络连接",
            "status": "stopped",
            "max_steps": 1,
            "steps": [],
            "summary": "done",
            "progress_note": "# AI 阶段推进记录\n",
            "evidence_ids": [],
        },
    )

    client = TestClient(app)
    listing = client.get(f"/api/cases/{workspace.case_id}/ai/contexts")
    assert listing.status_code == 200
    assert listing.json()["contexts"][0]["context_id"] == saved["context_id"]

    detail = client.get(f"/api/cases/{workspace.case_id}/ai/contexts/{saved['context_id']}")
    assert detail.status_code == 200
    assert detail.json()["context_id"] == saved["context_id"]
    assert detail.json()["side_effects"]["writes_graph"] is False
```

Add missing context test:

```python
def test_ai_context_read_api_missing_context_returns_404(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_api, "resolve_runtime_paths", lambda: RuntimePaths(tmp_path))
    runtime = RuntimePaths(tmp_path)
    workspace = create_case_workspace(runtime, "CASE-20260630-AICTX-404", "AI Context", "Synthetic Lab")
    client = TestClient(app)
    response = client.get(f"/api/cases/{workspace.case_id}/ai/contexts/AICTX-20260630T000000Z-missing")
    assert response.status_code == 404
```

- [ ] **Step 2: Run API tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_ai_context.py -q
Pop-Location
```

Expected: fails with 404 because routes do not exist.

- [ ] **Step 3: Add routes**

In the case API route module, import:

```python
from app.services.ai_context import list_agent_loop_contexts, read_agent_loop_context
```

Add:

```python
@router.get("/{case_id}/ai/contexts")
def list_ai_contexts(case_id: str):
    try:
        return list_agent_loop_contexts(resolve_runtime_paths(), case_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{case_id}/ai/contexts/{context_id}")
def get_ai_context(case_id: str, context_id: str):
    try:
        return read_agent_loop_context(resolve_runtime_paths(), case_id, context_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 4: Run backend focused tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_ai_context.py tests/test_orchestrator.py tests/test_api_p0.py -q
Pop-Location
```

Expected: pass.

---

### Task 4: Frontend API Client and Command Center UI

**Files:**

* Modify: `frontend/src/api/client.ts`
* Modify: `frontend/src/pages/CommandCenter.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Write failing UI-state tests**

Add source tests:

```javascript
test("API client exposes Agent Loop context contract", () => {
  const source = readSource("src/api/client.ts");
  assert.match(source, /export interface AgentLoopContextArtifact/);
  assert.match(source, /export interface AgentLoopContextPacket/);
  assert.match(source, /export interface AgentLoopContextListResponse/);
  assert.match(source, /context_packet\\?: AgentLoopContextArtifact/);
  assert.match(source, /export async function listAgentLoopContexts/);
  assert.match(source, /export async function getAgentLoopContext/);
});

test("CommandCenter renders AI context review workbench", () => {
  const source = readSource("src/pages/CommandCenter.tsx");
  assert.match(source, /Context \\/ Review Workbench/);
  assert.match(source, /AI rationale \\/ next_steps 是 advisory/);
  assert.match(source, /ai\\.context\\.saved/);
  assert.match(source, /context_id/);
  assert.match(source, /stdout_rel_path/);
  assert.match(source, /stderr_rel_path/);
  assert.match(source, /listAgentLoopContexts/);
});
```

- [ ] **Step 2: Run UI-state tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fails because client types/functions and UI copy do not exist.

- [ ] **Step 3: Update API client**

In `frontend/src/api/client.ts`, add:

```typescript
export interface AgentLoopContextArtifact {
  context_id: string;
  abs_path: string;
  rel_path: string;
  sha256: string;
  audit?: {
    action_type: string;
    audit_id?: string;
  };
}

export interface AgentLoopContextSummary {
  context_id: string;
  rel_path: string;
  abs_path: string;
  sha256: string;
  objective: string;
  status: LoopStatus;
  step_count: number;
  evidence_ids: string[];
  created_at?: string;
}

export interface AgentLoopContextPacket {
  schema_version: string;
  context_id: string;
  case_id: string;
  objective: string;
  status: LoopStatus;
  max_steps: number;
  summary: string;
  evidence_ids: string[];
  steps: DirectCommandLoopStep[];
  progress_note: string;
  review_notes: string[];
  side_effects: Record<string, boolean>;
}

export interface AgentLoopContextListResponse {
  case_id: string;
  contexts: AgentLoopContextSummary[];
  warnings: string[];
}
```

Extend `DirectCommandLoopResponse`:

```typescript
context_packet?: AgentLoopContextArtifact;
```

Add functions:

```typescript
export async function listAgentLoopContexts(caseId: string): Promise<AgentLoopContextListResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/ai/contexts`);
  return readJsonOrThrow<AgentLoopContextListResponse>(response, "AI context list");
}

export async function getAgentLoopContext(
  caseId: string,
  contextId: string
): Promise<AgentLoopContextPacket> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/ai/contexts/${encodeURIComponent(contextId)}`
  );
  return readJsonOrThrow<AgentLoopContextPacket>(response, "AI context detail");
}
```

- [ ] **Step 4: Update Command Center UI**

Import new client functions/types. Add state:

```typescript
const [contextList, setContextList] = useState<AgentLoopContextSummary[]>([]);
const [contextListError, setContextListError] = useState<string | null>(null);
```

After Agent Loop completes, call context list refresh:

```typescript
await refreshContextList(normalizedCaseId);
```

Add helper:

```typescript
const refreshContextList = async (targetCaseId = caseId) => {
  try {
    const payload = await listAgentLoopContexts(targetCaseId);
    setContextList(payload.contexts);
    setContextListError(payload.warnings.join("; ") || null);
  } catch (currentError) {
    setContextListError(currentError instanceof Error ? currentError.message : "AI context list failed");
  }
};
```

Render in `LoopResultPanel`:

```tsx
{result.context_packet && (
  <Alert
    type="info"
    showIcon
    message="Context / Review Workbench"
    description="AI rationale / next_steps 是 advisory，不是 confirmed fact；confirmed facts 必须回到 Evidence ID 和 Command record。"
  />
)}
{result.context_packet && (
  <Space direction="vertical" size={6} className="full-width">
    <Typography.Text copyable>context_id: {result.context_packet.context_id}</Typography.Text>
    <Typography.Text copyable className="path-text">context: {result.context_packet.rel_path}</Typography.Text>
    <Typography.Text copyable className="hash-text">context_sha256: {result.context_packet.sha256}</Typography.Text>
    <Typography.Text type="secondary">
      audit: {result.context_packet.audit?.action_type || "ai.context.saved"}
    </Typography.Text>
  </Space>
)}
```

Extend `LoopStepItem` to render `stdout_rel_path`, `stderr_rel_path`, `evidence_rel_path`, and label `reason` as `AI rationale advisory`.

- [ ] **Step 5: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes and build exits 0 with existing Vite chunk-size warning only.

---

### Task 5: Portable Smoke and Docs

**Files:**

* Modify: `scripts/smoke_portable.py`
* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `docs/design/09_AI_ORCHESTRATOR.md`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Write failing smoke helper source test**

Add expected keys to `backend/tests/test_smoke_portable_helpers.py`:

```python
expected = [
    "ai_context_packet_exists",
    "ai_context_rel_under_cases",
    "ai_context_sha256_len",
    "ai_context_audit_present",
    "ai_context_step_breakdown_present",
    "ai_context_reason_advisory",
    "ai_context_list_status",
    "ai_context_read_status",
    "ai_context_no_graph_task_side_effect",
]
for key in expected:
    assert key in source
```

- [ ] **Step 2: Run helper test and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: fails because smoke keys are missing.

- [ ] **Step 3: Extend smoke**

After existing `loop_result` is created, add:

```python
context_packet = loop_result.get("context_packet") or {}
context_rel = str(context_packet.get("rel_path", ""))
context_abs = home / Path(context_rel) if context_rel else Path(str(context_packet.get("abs_path", "")))
context_json = _load_json_file(context_abs) if context_abs.is_file() else {}
context_list = _request_json("GET", f"{BASE_URL}/api/cases/{case_id}/ai/contexts")
context_detail = _request_json(
    "GET",
    f"{BASE_URL}/api/cases/{case_id}/ai/contexts/{context_packet.get('context_id')}",
) if context_packet.get("context_id") else {}
```

Capture graph/task counts before and after context list/read to prove read APIs are side-effect free:

```python
graph_before_context = _request_json("GET", f"{BASE_URL}/api/cases/{case_id}/graph")
tasks_before_context = _request_json("GET", f"{BASE_URL}/api/cases/{case_id}/tasks")
context_list_status, context_list = _request_json("GET", f"{BASE_URL}/api/cases/{case_id}/ai/contexts")
context_read_status, context_detail = (
    _request_json("GET", f"{BASE_URL}/api/cases/{case_id}/ai/contexts/{context_packet.get('context_id')}")
    if context_packet.get("context_id")
    else (0, {})
)
graph_after_context = _request_json("GET", f"{BASE_URL}/api/cases/{case_id}/graph")
tasks_after_context = _request_json("GET", f"{BASE_URL}/api/cases/{case_id}/tasks")
```

Print keys:

```python
"ai_context_packet_exists": bool(context_packet),
"ai_context_rel_under_cases": context_rel.startswith(f"cases/{case_id}/ai/context/"),
"ai_context_sha256_len": len(str(context_packet.get("sha256", ""))),
"ai_context_audit_present": context_packet.get("audit", {}).get("action_type") == "ai.context.saved",
"ai_context_step_breakdown_present": bool(context_json.get("steps")),
"ai_context_reason_advisory": "ai_reason" in (context_json.get("steps") or [{}])[0].get("advisory_fields", []),
"ai_context_list_status": context_list_status,
"ai_context_read_status": context_read_status,
"ai_context_no_graph_task_side_effect": graph_before_context == graph_after_context and tasks_before_context == tasks_after_context,
```

- [ ] **Step 4: Update docs**

Add concise sections:

* `09_AI_ORCHESTRATOR.md`: Agent Loop now saves deterministic context packet under `cases/<case_id>/ai/context/`; AI rationale remains advisory.
* `10_UI_WORKFLOW.md`: Command Center includes Context / Review Workbench.
* `14_ACCEPTANCE_CRITERIA.md`: AI Direct Command context packet acceptance.
* `20_P0_FASTAPI_ENDPOINTS.md`: response field and context APIs.
* `22_P0_STATUS_MATRIX.md`: do not mark verified until tests and smoke pass.

- [ ] **Step 5: Run focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_ai_context.py tests/test_orchestrator.py tests/test_api_p0.py tests/test_smoke_portable_helpers.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: all pass; Vite chunk-size warning is acceptable.

- [ ] **Step 6: Run embedded portable build and smoke**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime

python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-20260630-AICTX-SMOKE
```

Expected smoke keys include:

```text
ai_context_packet_exists=True
ai_context_rel_under_cases=True
ai_context_sha256_len=64
ai_context_audit_present=True
ai_context_step_breakdown_present=True
ai_context_reason_advisory=True
ai_context_list_status=200
ai_context_read_status=200
ai_context_no_graph_task_side_effect=True
```

- [ ] **Step 7: Run hygiene checks**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260630-AICTX-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

* `config` only contains `local.env.example`.
* smoke case path prints `False`.
* `LISTENING` check prints nothing.

---

## Self-Review

Spec coverage:

* Deterministic context packet: Task 1 and Task 2.
* All terminal Agent Loop paths: Task 2.
* List/read API: Task 3.
* UI review workbench: Task 4.
* Smoke/docs/status: Task 5.
* Full-Access boundary preserved: Task 1 packet side effects, Task 2 non-decision integration, Task 5 docs.

No planned task adds command restrictions, default redaction, approval gates, or MiniMax key exposure.
