# AI Investigation Console v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 TraceUSB 默认产品入口改为 `AI Investigation Console`，让用户一句话触发 AI plan、多个后端 tool calls、Evidence / artifact / blocker / next suggestions 展示。

**Architecture:** 后端新增 `Agent Coordinator` 和窄 `Tool Registry`，只复用既有 deterministic service/API，不做前端 UI macro。Phase 1 使用 deterministic planner 生成受控 tool calls，响应契约按 `traceusb.agent_chat.v1` 返回，并保存 `cases/<case_id>/ai/agent/AGTURN-*.json` 与 audit；后续再接 MiniMax tool planning。

**Tech Stack:** Python + FastAPI + Pydantic + SQLite case workspace；React + Vite + TypeScript + Ant Design；现有 portable smoke helper 与 docs governance。

---

## Files

- Create: `backend/app/services/agent_tools.py`：声明 tool metadata、side effects、参数校验和 handler。
- Create: `backend/app/services/agent_coordinator.py`：组织 plan、调用多个 tool、汇总 response、保存 turn artifact 和 audit。
- Create: `backend/app/api/agent.py`：暴露 `POST /api/agent/chat`。
- Modify: `backend/app/main.py`：注册 agent router。
- Create: `backend/tests/test_agent_tools.py`：Tool Registry focused tests。
- Create: `backend/tests/test_agent_coordinator.py`：Agent turn focused tests。
- Create: `backend/tests/test_api_agent.py`：API contract and error tests。
- Modify: `backend/tests/test_smoke_portable_helpers.py`：新增 smoke key source checks。
- Modify: `scripts/smoke_portable.py`：调用 `/api/agent/chat` 并输出 Agent smoke keys。
- Modify: `frontend/src/api/client.ts`：新增 Agent chat request/response types and client function。
- Create: `frontend/src/pages/AIInvestigationConsole.tsx`：默认对话主控页面。
- Modify: `frontend/src/components/AppLayout.tsx`：导航第一项改为 Console，品牌副标题调整为 AI command center。
- Modify: `frontend/src/App.tsx`：Console 作为第一屏 section，保留原页面为 inspector / viewer / settings。
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`：新增 API contract、Console mount、Console UI source checks。
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`、`docs/dev/CURRENT_STATE.md`、`docs/dev/ROADMAP.md`：记录 focused verified 状态，不宣称 release checkpoint。

---

### Task 1: Agent Tool Registry

**Files:**
- Create: `backend/tests/test_agent_tools.py`
- Create: `backend/app/services/agent_tools.py`

- [ ] **Step 1: Write the failing tests**

Add tests that assert:

```python
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.agent_tools import (
    AGENT_PHASE1_TOOL_NAMES,
    get_agent_tool_registry,
    run_agent_tool,
)
from app.services.cases import create_case_workspace


def test_phase1_registry_declares_expected_tools_and_no_command_execution():
    registry = get_agent_tool_registry()

    assert [tool.tool_name for tool in registry] == [
        "case_status_read",
        "scenario_load",
        "evidence_search",
        "notebook_summary",
        "investigation_review_generate",
        "final_report_draft_generate",
    ]
    assert AGENT_PHASE1_TOOL_NAMES == [tool.tool_name for tool in registry]
    assert all(not tool.side_effects.get("executes_commands") for tool in registry)
    assert all(not tool.requires_confirmation for tool in registry)


def test_case_status_tool_returns_bounded_summary(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, "CASE-20260704-agent", "Agent Case", "TraceUSB Lab")

    result = run_agent_tool(runtime, "CASE-20260704-agent", "case_status_read", {})

    assert result.tool_name == "case_status_read"
    assert result.status == "completed"
    assert result.evidence_refs == []
    assert result.artifact_refs == []
    assert result.result["summary_counts"]["evidence"] == 0
```

- [ ] **Step 2: Run RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_agent_tools.py -q
Pop-Location
```

Expected: FAIL because `app.services.agent_tools` does not exist.

- [ ] **Step 3: Implement minimal registry**

Implement:

```python
@dataclass(frozen=True)
class AgentTool:
    tool_name: str
    description: str
    json_schema: dict[str, Any]
    category: str
    side_effects: dict[str, bool]
    requires_confirmation: bool
    evidence_policy: str
    audit_policy: str
    handler: Callable[[RuntimePaths, str, dict[str, Any]], AgentToolResult]

@dataclass(frozen=True)
class AgentToolResult:
    tool_name: str
    status: str
    result_summary: str
    result: dict[str, Any]
    evidence_refs: list[str]
    artifact_refs: list[dict[str, Any]]
    audit_refs: list[str]
    blockers: list[dict[str, Any]]
    side_effects: dict[str, bool]
```

Handlers must call existing services:

- `case_status_read` -> `build_case_status`
- `scenario_load` -> `load_builtin_scenario`
- `evidence_search` -> `search_evidence`
- `notebook_summary` -> `build_case_notebook`
- `investigation_review_generate` -> `save_investigation_review_artifact`
- `final_report_draft_generate` -> `save_final_report_draft_artifact`

- [ ] **Step 4: Run GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_agent_tools.py -q
Pop-Location
```

Expected: PASS.

---

### Task 2: Agent Coordinator

**Files:**
- Create: `backend/tests/test_agent_coordinator.py`
- Create: `backend/app/services/agent_coordinator.py`

- [ ] **Step 1: Write the failing tests**

Add tests that assert one message produces a multi-tool turn:

```python
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.agent_coordinator import run_agent_chat_turn


def test_agent_chat_turn_loads_trace002_and_writes_turn_artifact(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)

    response = run_agent_chat_turn(
        runtime,
        case_id="CASE-20260704-agent",
        user_message="导入 multi-hop-trace-002 并初步分析",
    )

    assert response["schema_version"] == "traceusb.agent_chat.v1"
    assert response["turn_id"].startswith("AGTURN-")
    assert response["plan"]
    assert len(response["tool_calls"]) >= 3
    assert "scenario_load" in [item["tool_name"] for item in response["tool_calls"]]
    assert "notebook_summary" in [item["tool_name"] for item in response["tool_calls"]]
    assert response["evidence_refs"]
    assert response["artifact_refs"]
    assert response["advisory"] is True
    assert response["confirmed_fact"] is False
    assert response["side_effects"]["executes_commands"] is False

    turn_path = tmp_path / response["turn_artifact"]["rel_path"]
    assert turn_path.is_file()
    assert response["turn_artifact"]["sha256"]
```

- [ ] **Step 2: Run RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_agent_coordinator.py -q
Pop-Location
```

Expected: FAIL because `agent_coordinator` does not exist.

- [ ] **Step 3: Implement deterministic Phase 1 coordinator**

Implement `run_agent_chat_turn(runtime, case_id, user_message, conversation_context=None)`:

- Generate `turn_id = AGTURN-<UTC timestamp>-<8 hex>`.
- Build a deterministic plan from user message:
  - If message contains `trace-002` or `multi-hop-trace-002`, call `case_status_read`, `scenario_load`, `evidence_search`, `notebook_summary`, `investigation_review_generate`, `final_report_draft_generate`.
  - Otherwise call `case_status_read`, `notebook_summary`, and `evidence_search` with a bounded query extracted from the message or `203.0.113.23`.
- Continue after individual tool failures; failed tool becomes a `tool_call` with `status="failed"` and a blocker.
- Save full turn JSON under `cases/<case_id>/ai/agent/`.
- Append `agent.chat.turn` audit with `turn_id`, `tool_call_count`, `artifact_rel_path`, and `executes_commands=False`.
- Sanitize `MiniMax_API_KEY` and the actual env value from response/artifact.

- [ ] **Step 4: Run GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_agent_coordinator.py -q
Pop-Location
```

Expected: PASS.

---

### Task 3: Agent Chat API

**Files:**
- Create: `backend/tests/test_api_agent.py`
- Create: `backend/app/api/agent.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Write the failing tests**

Add tests:

```python
from fastapi.testclient import TestClient

from app.main import app


def test_agent_chat_api_returns_contract(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))

    response = TestClient(app).post(
        "/api/agent/chat",
        json={
            "case_id": "CASE-20260704-agent-api",
            "message": "导入 multi-hop-trace-002 并初步分析",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["schema_version"] == "traceusb.agent_chat.v1"
    assert payload["case_id"] == "CASE-20260704-agent-api"
    assert len(payload["tool_calls"]) >= 3
    assert payload["side_effects"]["executes_commands"] is False


def test_agent_chat_api_does_not_leak_minimax_key(tmp_path, monkeypatch):
    secret = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret)

    response = TestClient(app).post(
        "/api/agent/chat",
        json={"case_id": "CASE-20260704-agent-api", "message": f"请分析 {secret}"},
    )

    assert response.status_code == 200
    assert secret not in response.text
    assert "MiniMax_API_KEY" not in response.text
```

- [ ] **Step 2: Run RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_agent.py -q
Pop-Location
```

Expected: FAIL with 404 or missing router.

- [ ] **Step 3: Implement API route**

Use `APIRouter(prefix="/api/agent", tags=["agent"])`.

Request:

```python
class AgentChatRequest(BaseModel):
    case_id: str
    message: str
    conversation_context: list[dict[str, Any]] | None = None
```

Endpoint:

```python
@router.post("/chat")
def chat(request: AgentChatRequest):
    try:
        return run_agent_chat_turn(...)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
```

Register `agent_router` in `backend/app/main.py`.

- [ ] **Step 4: Run GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_agent.py -q
Pop-Location
```

Expected: PASS.

---

### Task 4: Frontend Console

**Files:**
- Modify: `frontend/src/api/client.ts`
- Create: `frontend/src/pages/AIInvestigationConsole.tsx`
- Modify: `frontend/src/components/AppLayout.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Write UI-state RED tests**

Add tests asserting:

```javascript
test("API client exposes Agent Chat contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface AgentChatRequest/);
  assert.match(source, /export interface AgentChatResponse/);
  assert.match(source, /tool_calls:\s*AgentToolCall\[\]/);
  assert.match(source, /export async function sendAgentChat/);
  assert.match(source, /\/api\/agent\/chat/);
});

test("App mounts AI Investigation Console as first section", () => {
  const source = readSource("App.tsx");
  const consoleIndex = source.indexOf("<AIInvestigationConsole />");
  const dashboardIndex = source.indexOf("<Dashboard />");

  assert.match(source, /import AIInvestigationConsole from "\.\/pages\/AIInvestigationConsole"/);
  assert.ok(consoleIndex > -1);
  assert.ok(consoleIndex < dashboardIndex);
});

test("AI Investigation Console renders chat plan tool calls and chips", () => {
  const source = readPageSource("AIInvestigationConsole.tsx");

  assert.match(source, /sendAgentChat/);
  assert.match(source, /AI Investigation Console/);
  assert.match(source, /Tool Call/);
  assert.match(source, /Evidence/);
  assert.match(source, /Artifact/);
  assert.match(source, /Blocker/);
  assert.match(source, /Next suggestions/);
  assert.match(source, /advisory \/ not confirmed/);
});
```

- [ ] **Step 2: Run RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL for missing client contract / page / mount.

- [ ] **Step 3: Implement client and page**

Add `AgentChatRequest`, `AgentToolCall`, `AgentChatResponse`, `AgentArtifactRef`, and `sendAgentChat`.

Create `AIInvestigationConsole.tsx` with:

- compact chat composer
- default text `导入 multi-hop-trace-002 并初步分析`
- message history
- plan list
- Tool Call cards
- Evidence tags
- Artifact tags
- Blocker alerts
- Next suggestion buttons that set the input
- explicit `advisory / not confirmed` copy
- no `MiniMax_API_KEY` text

Modify `AppLayout` nav first item:

```tsx
{ key: "ai-investigation-console", icon: <RobotOutlined />, label: "AI Console" }
```

Modify `App.tsx` so Console section appears before dashboard.

- [ ] **Step 4: Run GREEN**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: PASS.

---

### Task 5: Smoke Keys and Docs

**Files:**
- Modify: `backend/tests/test_smoke_portable_helpers.py`
- Modify: `scripts/smoke_portable.py`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
- Modify: `docs/dev/CURRENT_STATE.md`
- Modify: `docs/dev/ROADMAP.md`

- [ ] **Step 1: Write RED smoke helper test**

Add:

```python
def test_smoke_portable_exposes_agent_chat_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "agent_chat_status",
        "agent_chat_turn_id_present",
        "agent_chat_plan_present",
        "agent_chat_tool_call_count",
        "agent_chat_scenario_load_called",
        "agent_chat_notebook_summary_called",
        "agent_chat_evidence_refs_present",
        "agent_chat_artifact_refs_bounded",
        "agent_chat_advisory_not_confirmed",
        "agent_chat_no_key_leak",
        "agent_chat_no_command_execution",
        "agent_chat_audit_present",
    ]
    for key in expected:
        assert key in source
```

- [ ] **Step 2: Run RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_agent_chat_keys -q
Pop-Location
```

Expected: FAIL because smoke keys are absent.

- [ ] **Step 3: Add smoke call and output keys**

In `scripts/smoke_portable.py`, after notebook/report setup is available, call:

```python
agent_chat_status, _, agent_chat_body = request(
    "POST",
    f"{BASE_URL}/api/agent/chat",
    {"case_id": args.case_id, "message": "导入 multi-hop-trace-002 并初步分析"},
)
```

Parse JSON and print keys listed above. Verify no secret value nor `MiniMax_API_KEY` appears in body text.

- [ ] **Step 4: Update docs**

Record as focused verified after tests only:

- `docs/dev/CURRENT_STATE.md`: latest product slice `AI Investigation Console v1 implementation` and verification commands.
- `docs/dev/ROADMAP.md`: mark `AI Investigation Console v1` and `Agent Tool Registry v1` according to actual verification.
- `docs/design/22_P0_STATUS_MATRIX.md`: add P1 incremental row and smoke key list without claiming release checkpoint.

- [ ] **Step 5: Final verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_agent_tools.py tests/test_agent_coordinator.py tests/test_api_agent.py tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_agent_chat_keys -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

python scripts/check_docs_governance.py
git diff --check
```

Expected: all exit code `0`; frontend build may keep existing Vite chunk-size warning only.

