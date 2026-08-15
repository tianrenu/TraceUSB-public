# Investigation Notebook v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a case-level Investigation Notebook that deterministically aggregates Case Status, Timeline, recent AI Context, Evidence, Commands, blockers, and review-first Task drafts.

**Architecture:** Add a read-only backend `notebook` service that composes existing services instead of re-querying facts or creating a new persistence layer. Expose `GET /api/cases/{case_id}/notebook`, add a React page that renders the aggregation and lets the user explicitly create a Task from an advisory draft through the existing Task API.

**Tech Stack:** Python/FastAPI, existing SQLite case services, React/Vite/TypeScript/Ant Design, existing portable smoke harness.

---

## File Structure

Create:

* `backend/app/services/notebook.py` - read-only aggregation service.
* `backend/tests/test_notebook.py` - service and API tests.
* `frontend/src/pages/InvestigationNotebook.tsx` - notebook review surface.

Modify:

* `backend/app/api/case_read.py` - add notebook route.
* `backend/tests/test_smoke_portable_helpers.py` - source checks for notebook smoke keys.
* `frontend/src/api/client.ts` - notebook types and `getCaseNotebook`.
* `frontend/src/App.tsx` - mount notebook page.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - source contract tests.
* `scripts/smoke_portable.py` - notebook API smoke and no-side-effect checks.
* `docs/design/10_UI_WORKFLOW.md` - UI workflow.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - acceptance criteria.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - endpoint contract.
* `docs/design/22_P0_STATUS_MATRIX.md` - verification evidence after tests/smoke pass.

Repo note: this workspace is not a git repository, so commit steps are intentionally omitted.

---

### Task 1: Backend Notebook Service

**Files:**

* Create: `backend/tests/test_notebook.py`
* Create: `backend/app/services/notebook.py`

- [ ] **Step 1: Write failing service tests**

Create `backend/tests/test_notebook.py` with:

```python
from copy import deepcopy

from app.core.paths import RuntimePaths
from app.services.ai_context import save_agent_loop_context
from app.services.case_read import list_audit_events, list_tasks, read_graph
from app.services.cases import create_case_workspace
from app.services.notebook import build_case_notebook
from app.services.tasks import create_task


def _seed_notebook_case(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-NOTEBOOK",
        "Notebook Case",
        "Synthetic Lab",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "Review firewall Evidence and confirm downstream owner",
        status="ready",
        priority=80,
        source="manual",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "等待客户补充 NAT 日志",
        status="waiting_customer",
        priority=90,
        blocker_reason="缺少路由器 NAT 导出",
        source="manual",
    )
    saved_context = save_agent_loop_context(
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
                    "command_id": "CMD-NOTEBOOK-0001",
                    "command_text": "echo notebook",
                    "shell_type": "cmd",
                    "reason": "collect notebook baseline",
                    "exit_code": 0,
                    "evidence_id": "EV-NOTEBOOK-0001",
                    "stdout_rel_path": f"cases/{workspace.case_id}/evidence/commands/CMD-NOTEBOOK-0001.stdout.txt",
                    "stderr_rel_path": f"cases/{workspace.case_id}/evidence/commands/CMD-NOTEBOOK-0001.stderr.txt",
                    "evidence_rel_path": f"cases/{workspace.case_id}/evidence/commands/CMD-NOTEBOOK-0001.evidence.json",
                    "output_sha256": "b" * 64,
                },
                {
                    "step_index": 2,
                    "action": "stop",
                    "summary": "Notebook baseline collected.",
                    "next_steps": [
                        "Review EV-NOTEBOOK-0001 and decide whether to run Quick Triage"
                    ],
                },
            ],
            "summary": "Notebook baseline collected.",
            "progress_note": "# AI 阶段推进记录\n\n- EV-NOTEBOOK-0001\n",
            "evidence_ids": ["EV-NOTEBOOK-0001"],
        },
    )
    return runtime, workspace, saved_context


def test_build_case_notebook_aggregates_status_ai_context_and_advisory_task_drafts(tmp_path):
    runtime, workspace, saved_context = _seed_notebook_case(tmp_path)

    payload = build_case_notebook(runtime, workspace.case_id)

    assert payload["case_id"] == workspace.case_id
    assert payload["case"]["case_id"] == workspace.case_id
    assert payload["summary_counts"]["tasks"] == 2
    assert payload["investigation_state"]["has_blockers"] is True
    assert payload["investigation_state"]["has_recent_ai_context"] is True
    assert payload["recent_ai_context"]["context_id"] == saved_context["context_id"]
    assert payload["recent_ai_context"]["rel_path"] == saved_context["rel_path"]
    assert payload["recent_ai_context"]["advisory_fields"] == [
        "ai_reason",
        "summary",
        "next_steps",
    ]
    assert payload["blockers"][0]["message"] == "缺少路由器 NAT 导出"
    assert payload["top_recommended_tasks"][0]["title"] == (
        "Review firewall Evidence and confirm downstream owner"
    )
    assert payload["advisory_task_drafts"]
    draft = payload["advisory_task_drafts"][0]
    assert draft["source"] == "ai_context"
    assert draft["source_ref"] == saved_context["context_id"]
    assert draft["advisory"] is True
    assert draft["requires_explicit_create"] is True
    assert draft["create_payload"]["source"] == "ai_recommendation"
    assert draft["create_payload"]["source_ref"] == saved_context["context_id"]
    assert draft["create_payload"]["related_evidence_id"] is None
    assert payload["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }


def test_build_case_notebook_is_read_only(tmp_path):
    runtime, workspace, _ = _seed_notebook_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    audit_before = deepcopy(list_audit_events(runtime, workspace.case_id))

    build_case_notebook(runtime, workspace.case_id)

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_audit_events(runtime, workspace.case_id) == audit_before


def test_build_case_notebook_handles_case_without_ai_context(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-NOTEBOOK-EMPTY",
        "Notebook Empty",
        "Synthetic Lab",
    )

    payload = build_case_notebook(runtime, workspace.case_id)

    assert payload["case_id"] == workspace.case_id
    assert payload["recent_ai_context"] is None
    assert payload["advisory_task_drafts"] == []
    assert payload["investigation_state"]["current_phase"] == "empty"
```

- [ ] **Step 2: Run service tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_notebook.py -q
Pop-Location
```

Expected: fail with `ModuleNotFoundError: No module named 'app.services.notebook'`.

- [ ] **Step 3: Implement `backend/app/services/notebook.py`**

Create `backend/app/services/notebook.py`:

```python
from __future__ import annotations

from typing import Any

from app.core.paths import RuntimePaths
from app.services.ai_context import list_agent_loop_contexts, read_agent_loop_context
from app.services.case_status import build_case_status
from app.services.timeline import build_case_timeline


def build_case_notebook(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    status = build_case_status(runtime, case_id)
    context_listing = list_agent_loop_contexts(runtime, case_id)
    recent_context = _recent_ai_context(runtime, case_id, context_listing)
    timeline = build_case_timeline(runtime, case_id)
    timeline_highlights = timeline.get("events", [])[-12:]
    drafts = _advisory_task_drafts(recent_context)

    return {
        "case_id": case_id,
        "case": status["case"],
        "summary_counts": status["summary_counts"],
        "investigation_state": _investigation_state(status, recent_context),
        "blockers": status["blockers"],
        "top_recommended_tasks": status["top_recommended_tasks"],
        "task_groups": status["task_groups"],
        "recent_evidence": status["recent_evidence"],
        "recent_commands": status["recent_commands"],
        "recent_ai_context": recent_context,
        "timeline_highlights": timeline_highlights,
        "progress_note_markdown": status["progress_note_markdown"],
        "advisory_task_drafts": drafts,
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
        "warnings": context_listing.get("warnings", []),
    }


def _recent_ai_context(
    runtime: RuntimePaths,
    case_id: str,
    context_listing: dict[str, Any],
) -> dict[str, Any] | None:
    contexts = context_listing.get("contexts") or []
    if not contexts:
        return None
    summary = contexts[0]
    detail = read_agent_loop_context(runtime, case_id, summary["context_id"])
    return {
        "context_id": summary["context_id"],
        "objective": summary.get("objective", ""),
        "status": summary.get("status", ""),
        "step_count": summary.get("step_count", 0),
        "evidence_ids": summary.get("evidence_ids", []),
        "rel_path": summary.get("rel_path", ""),
        "abs_path": summary.get("abs_path", ""),
        "sha256": summary.get("sha256", ""),
        "created_at": summary.get("created_at", ""),
        "advisory_fields": _context_advisory_fields(detail),
        "stop_summary": _latest_stop_summary(detail),
        "next_steps": _latest_next_steps(detail),
    }


def _context_advisory_fields(detail: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for step in detail.get("steps", []):
        if not isinstance(step, dict):
            continue
        for field in step.get("advisory_fields", []):
            if field not in result:
                result.append(str(field))
    return result


def _latest_stop_summary(detail: dict[str, Any]) -> str:
    for step in reversed(detail.get("steps", [])):
        if isinstance(step, dict) and step.get("action") == "stop":
            return str(step.get("summary") or "")
    return ""


def _latest_next_steps(detail: dict[str, Any]) -> list[str]:
    for step in reversed(detail.get("steps", [])):
        if isinstance(step, dict) and step.get("action") == "stop":
            values = step.get("next_steps")
            if isinstance(values, list):
                return [str(item) for item in values if str(item).strip()]
    return []


def _advisory_task_drafts(recent_context: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not recent_context:
        return []
    drafts: list[dict[str, Any]] = []
    for index, title in enumerate(recent_context.get("next_steps", [])[:5], start=1):
        context_id = recent_context["context_id"]
        draft_id = f"TASKDRAFT-{context_id}-{index:02d}"
        drafts.append(
            {
                "draft_id": draft_id,
                "title": title,
                "source": "ai_context",
                "source_ref": context_id,
                "evidence_ids": recent_context.get("evidence_ids", []),
                "advisory": True,
                "requires_explicit_create": True,
                "create_payload": {
                    "title": title,
                    "status": "ready",
                    "priority": 50,
                    "blocker_reason": "",
                    "related_evidence_id": None,
                    "source": "ai_recommendation",
                    "source_ref": context_id,
                },
            }
        )
    return drafts


def _investigation_state(
    status: dict[str, Any],
    recent_context: dict[str, Any] | None,
) -> dict[str, Any]:
    counts = status["summary_counts"]
    has_blockers = len(status.get("blockers", [])) > 0
    has_ready_work = len(status.get("top_recommended_tasks", [])) > 0
    if has_blockers and not has_ready_work:
        phase = "blocked"
    elif has_ready_work or counts.get("commands", 0) > 0:
        phase = "active_investigation"
    elif counts.get("evidence", 0) > 0:
        phase = "evidence_review"
    else:
        phase = "empty"
    return {
        "current_phase": phase,
        "has_blockers": has_blockers,
        "has_recent_ai_context": recent_context is not None,
        "has_progress_note": bool(str(status.get("progress_note_markdown", "")).strip()),
    }
```

- [ ] **Step 4: Run service tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_notebook.py -q
Pop-Location
```

Expected: `3 passed`.

---

### Task 2: Notebook API Route

**Files:**

* Modify: `backend/tests/test_notebook.py`
* Modify: `backend/app/api/case_read.py`

- [ ] **Step 1: Add failing API tests**

Append to `backend/tests/test_notebook.py`:

```python
from fastapi.testclient import TestClient

from app.main import app


def test_notebook_api_returns_aggregation(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, workspace, saved_context = _seed_notebook_case(tmp_path)
    client = TestClient(app)

    response = client.get(f"/api/cases/{workspace.case_id}/notebook")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["recent_ai_context"]["context_id"] == saved_context["context_id"]
    assert payload["side_effects"]["writes_case_db"] is False
    assert payload["advisory_task_drafts"][0]["requires_explicit_create"] is True


def test_notebook_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.get("/api/cases/CASE-20260630-NOTEBOOK-MISSING/notebook")

    assert response.status_code == 404
```

- [ ] **Step 2: Run API tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_notebook.py -q
Pop-Location
```

Expected: API test fails with 404 because `/notebook` route does not exist.

- [ ] **Step 3: Add route**

In `backend/app/api/case_read.py`, add import:

```python
from app.services.notebook import build_case_notebook
```

Add the route before `get_case_status`:

```python
@router.get("/cases/{case_id}/notebook")
def get_case_notebook(case_id: str):
    return _read_or_404(lambda: build_case_notebook(resolve_runtime_paths(), case_id))
```

- [ ] **Step 4: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_notebook.py tests/test_ai_context.py tests/test_api_p0.py -q
Pop-Location
```

Expected: pass.

---

### Task 3: Frontend API and Notebook UI

**Files:**

* Modify: `frontend/src/api/client.ts`
* Create: `frontend/src/pages/InvestigationNotebook.tsx`
* Modify: `frontend/src/App.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Append to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes Investigation Notebook contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface CaseNotebookResponse/);
  assert.match(source, /export interface AdvisoryTaskDraft/);
  assert.match(source, /requires_explicit_create:\s*boolean/);
  assert.match(source, /export async function getCaseNotebook/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/notebook/);
});

test("App mounts InvestigationNotebook section", () => {
  const source = readSource("App.tsx");

  assert.match(source, /import InvestigationNotebook from "\.\/pages\/InvestigationNotebook"/);
  assert.match(source, /<InvestigationNotebook \/>/);
});

test("InvestigationNotebook renders aggregation and review-first Task drafts", () => {
  const source = readPageSource("InvestigationNotebook.tsx");

  assert.match(source, /getCaseNotebook/);
  assert.match(source, /createTask/);
  assert.match(source, /Investigation Notebook/);
  assert.match(source, /Current State/);
  assert.match(source, /Recent AI Context/);
  assert.match(source, /Timeline Highlights/);
  assert.match(source, /Advisory Task Drafts/);
  assert.match(source, /AI rationale \/ next_steps 是 advisory/);
  assert.match(source, /requires_explicit_create/);
  assert.match(source, /只在点击后创建 Task/);
});
```

- [ ] **Step 2: Run UI-state tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fail because client/page/App changes do not exist.

- [ ] **Step 3: Add client types and API function**

In `frontend/src/api/client.ts`, add interfaces near case status/timeline types:

```typescript
export interface InvestigationState {
  current_phase: string;
  has_blockers: boolean;
  has_recent_ai_context: boolean;
  has_progress_note: boolean;
}

export interface RecentAiContextSummary {
  context_id: string;
  objective: string;
  status: LoopStatus | string;
  step_count: number;
  evidence_ids: string[];
  rel_path: string;
  abs_path: string;
  sha256: string;
  created_at: string;
  advisory_fields: string[];
  stop_summary: string;
  next_steps: string[];
}

export interface AdvisoryTaskDraft {
  draft_id: string;
  title: string;
  source: string;
  source_ref: string;
  evidence_ids: string[];
  advisory: boolean;
  requires_explicit_create: boolean;
  create_payload: CreateTaskRequest;
}

export interface CaseNotebookResponse {
  case_id: string;
  case: CaseStatusResponse["case"];
  summary_counts: CaseStatusCounts;
  investigation_state: InvestigationState;
  blockers: CaseStatusBlocker[];
  top_recommended_tasks: LoadedScenarioTask[];
  task_groups: CaseTaskGroup[];
  recent_evidence: LoadedScenarioEvidence[];
  recent_commands: CommandResult[];
  recent_ai_context: RecentAiContextSummary | null;
  timeline_highlights: CaseTimelineEvent[];
  progress_note_markdown: string;
  advisory_task_drafts: AdvisoryTaskDraft[];
  side_effects: Record<string, boolean>;
  warnings: string[];
}
```

Add function near `getCaseStatus`:

```typescript
export async function getCaseNotebook(caseId: string): Promise<CaseNotebookResponse> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/notebook`);
  return readJsonOrThrow<CaseNotebookResponse>(response, "case notebook");
}
```

- [ ] **Step 4: Create `InvestigationNotebook.tsx`**

Create `frontend/src/pages/InvestigationNotebook.tsx`:

```tsx
import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Col,
  Empty,
  List,
  Row,
  Skeleton,
  Space,
  Statistic,
  Tag,
  Typography,
  message
} from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import {
  createTask,
  getCaseNotebook,
  type AdvisoryTaskDraft,
  type CaseNotebookResponse,
  type CaseTimelineEvent
} from "../api/client";
import { useCaseContext } from "../state/CaseContext";

function InvestigationNotebook() {
  const { caseId, setCaseId } = useCaseContext();
  const [notebook, setNotebook] = useState<CaseNotebookResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestRef = useRef(0);

  const loadNotebook = async (targetCaseId = caseId) => {
    const normalizedCaseId = targetCaseId.trim();
    if (!normalizedCaseId) {
      setError("请输入 case_id");
      return;
    }
    const requestId = ++requestRef.current;
    setLoading(true);
    setError(null);
    try {
      const payload = await getCaseNotebook(normalizedCaseId);
      if (requestRef.current === requestId) {
        setNotebook(payload);
        setCaseId(normalizedCaseId);
      }
    } catch (currentError) {
      if (requestRef.current === requestId) {
        setNotebook(null);
        setError(
          currentError instanceof Error
            ? currentError.message
            : "case notebook request failed"
        );
      }
    } finally {
      if (requestRef.current === requestId) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    void loadNotebook(caseId);
  }, [caseId]);

  return (
    <section className="page-section" id="investigation-notebook">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>Investigation Notebook</Typography.Title>
          <Typography.Text type="secondary">
            案件级只读聚合：Current State、Evidence、Timeline、AI Context 和 Task Drafts。
          </Typography.Text>
        </div>
        <Button
          icon={<ReloadOutlined />}
          loading={loading}
          onClick={() => void loadNotebook(caseId)}
        >
          刷新 Notebook
        </Button>
      </div>

      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message="Read-only aggregation surface"
        description="Notebook 读取既有 case.db、Timeline 和 AI Context；不调用 LLM、不自动写 Graph / Task / confirmed fact。"
      />

      {error && (
        <Alert
          type="warning"
          showIcon
          className="workbench-alert"
          message="无法读取 Investigation Notebook"
          description={error}
        />
      )}

      {loading ? (
        <div className="panel">
          <Skeleton active paragraph={{ rows: 8 }} />
        </div>
      ) : notebook ? (
        <NotebookBody notebook={notebook} onChanged={() => void loadNotebook(caseId)} />
      ) : (
        <div className="panel">
          <Empty description="暂无 Notebook，请先选择或导入一个 Case。" />
        </div>
      )}
    </section>
  );
}

function NotebookBody({
  notebook,
  onChanged
}: {
  notebook: CaseNotebookResponse;
  onChanged: () => void;
}) {
  const counts = notebook.summary_counts;
  return (
    <Space direction="vertical" size={16} className="full-width">
      <div className="panel">
        <Space direction="vertical" size={8} className="full-width">
          <Space wrap>
            <Tag color="blue">{notebook.case_id}</Tag>
            <Tag>{notebook.investigation_state.current_phase}</Tag>
            <Tag color={notebook.investigation_state.has_blockers ? "orange" : "green"}>
              {counts.blockers} blockers
            </Tag>
          </Space>
          <Typography.Title level={5}>{notebook.case.name}</Typography.Title>
          <Typography.Text type="secondary">
            {notebook.case.customer_name || "未填写客户名称"}
          </Typography.Text>
        </Space>
      </div>

      <Row gutter={[16, 16]} className="overview-grid">
        <NotebookMetric title="Evidence" value={counts.evidence} />
        <NotebookMetric title="Tasks" value={counts.tasks} />
        <NotebookMetric title="Commands" value={counts.commands} />
        <NotebookMetric title="Graph" value={counts.graph_nodes + counts.graph_edges} />
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={10}>
          <CurrentStatePanel notebook={notebook} />
        </Col>
        <Col xs={24} xl={14}>
          <RecentAiContextPanel notebook={notebook} />
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={12}>
          <TimelineHighlightsPanel events={notebook.timeline_highlights} />
        </Col>
        <Col xs={24} xl={12}>
          <AdvisoryTaskDraftPanel
            caseId={notebook.case_id}
            drafts={notebook.advisory_task_drafts}
            onChanged={onChanged}
          />
        </Col>
      </Row>
    </Space>
  );
}

function NotebookMetric({ title, value }: { title: string; value: number }) {
  return (
    <Col xs={24} sm={12} xl={6}>
      <div className="metric-card">
        <Statistic title={title} value={value} />
      </div>
    </Col>
  );
}

function CurrentStatePanel({ notebook }: { notebook: CaseNotebookResponse }) {
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Current State</Typography.Title>
        <Badge status="processing" text={`${notebook.top_recommended_tasks.length} next tasks`} />
      </div>
      <List
        size="small"
        dataSource={notebook.blockers}
        locale={{ emptyText: "当前没有 blocker" }}
        renderItem={(blocker) => (
          <List.Item>
            <Space direction="vertical" size={4} className="full-width">
              <Tag color="orange">{blocker.severity}</Tag>
              <Typography.Text>{blocker.message}</Typography.Text>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

function RecentAiContextPanel({ notebook }: { notebook: CaseNotebookResponse }) {
  const context = notebook.recent_ai_context;
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Recent AI Context</Typography.Title>
        {context && <Tag>{context.status}</Tag>}
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message="AI rationale / next_steps 是 advisory"
        description="Confirmed facts 必须回到 Evidence ID、Command record 和 Traceability。"
      />
      {context ? (
        <Space direction="vertical" size={6} className="full-width">
          <Typography.Text copyable>{context.context_id}</Typography.Text>
          <Typography.Text>{context.objective}</Typography.Text>
          <Typography.Text copyable className="path-text">
            {context.rel_path}
          </Typography.Text>
          <Space wrap>
            {context.evidence_ids.map((evidenceId) => (
              <Tag color="blue" key={evidenceId}>
                {evidenceId}
              </Tag>
            ))}
          </Space>
        </Space>
      ) : (
        <Empty description="暂无 AI Context" />
      )}
    </div>
  );
}

function TimelineHighlightsPanel({ events }: { events: CaseTimelineEvent[] }) {
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Timeline Highlights</Typography.Title>
        <Tag>{events.length}</Tag>
      </div>
      <List
        size="small"
        dataSource={events}
        locale={{ emptyText: "暂无 Timeline highlights" }}
        renderItem={(event) => (
          <List.Item>
            <Space direction="vertical" size={4} className="full-width">
              <Space wrap>
                <Tag>{event.kind}</Tag>
                <Typography.Text strong>{event.ref_id}</Typography.Text>
              </Space>
              <Typography.Text>{event.title}</Typography.Text>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

function AdvisoryTaskDraftPanel({
  caseId,
  drafts,
  onChanged
}: {
  caseId: string;
  drafts: AdvisoryTaskDraft[];
  onChanged: () => void;
}) {
  const [creatingDraftId, setCreatingDraftId] = useState<string | null>(null);

  const submitDraft = async (draft: AdvisoryTaskDraft) => {
    setCreatingDraftId(draft.draft_id);
    try {
      await createTask(caseId, draft.create_payload);
      message.success("Task 已创建");
      onChanged();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Task 创建失败");
    } finally {
      setCreatingDraftId(null);
    }
  };

  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Advisory Task Drafts</Typography.Title>
        <Tag>{drafts.length}</Tag>
      </div>
      <Alert
        type="warning"
        showIcon
        className="workbench-alert"
        message="只在点击后创建 Task"
        description="requires_explicit_create=true；draft 不会自动写入 case.db。"
      />
      <List
        size="small"
        dataSource={drafts}
        locale={{ emptyText: "暂无 Advisory Task Draft" }}
        renderItem={(draft) => (
          <List.Item
            actions={[
              <Button
                key="create"
                size="small"
                type="primary"
                loading={creatingDraftId === draft.draft_id}
                onClick={() => void submitDraft(draft)}
              >
                创建 Task
              </Button>
            ]}
          >
            <Space direction="vertical" size={4} className="full-width">
              <Typography.Text strong>{draft.title}</Typography.Text>
              <Space wrap>
                <Tag>{draft.source}</Tag>
                <Tag>{draft.source_ref}</Tag>
                <Tag>{String(draft.requires_explicit_create)}</Tag>
              </Space>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

export default InvestigationNotebook;
```

- [ ] **Step 5: Mount the page**

In `frontend/src/App.tsx`, import and render after `Dashboard`:

```tsx
import InvestigationNotebook from "./pages/InvestigationNotebook";
```

```tsx
<Dashboard />
<InvestigationNotebook />
<ScenarioImport />
```

- [ ] **Step 6: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes; build exits 0 with existing Vite chunk-size warning only.

---

### Task 4: Portable Smoke and Documentation

**Files:**

* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `scripts/smoke_portable.py`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Add failing smoke helper source test**

Append to `backend/tests/test_smoke_portable_helpers.py`:

```python
def test_smoke_portable_exposes_investigation_notebook_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "notebook_status",
        "notebook_has_status_summary",
        "notebook_has_recent_ai_context",
        "notebook_has_next_tasks",
        "notebook_has_timeline_highlights",
        "notebook_task_draft_requires_explicit_create",
        "notebook_advisory_not_confirmed",
        "notebook_no_side_effect_on_read",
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

Expected: fail because notebook smoke keys are missing.

- [ ] **Step 3: Extend `scripts/smoke_portable.py`**

After the AI context list/read no-side-effect block, before Quick Triage mutates the case further, add:

```python
        notebook_pre_graph_status, _, notebook_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        notebook_pre_tasks_status, _, notebook_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        notebook_pre_audit_status, _, notebook_pre_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        notebook_status, _, notebook_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/notebook"
        )
        notebook_post_graph_status, _, notebook_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        notebook_post_tasks_status, _, notebook_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        notebook_post_audit_status, _, notebook_post_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
```

Parse bodies with the other JSON payloads:

```python
        notebook = json.loads(notebook_body.decode("utf-8"))
        notebook_pre_graph = json.loads(notebook_pre_graph_body.decode("utf-8"))
        notebook_pre_tasks = json.loads(notebook_pre_tasks_body.decode("utf-8"))
        notebook_pre_audit = json.loads(notebook_pre_audit_body.decode("utf-8"))
        notebook_post_graph = json.loads(notebook_post_graph_body.decode("utf-8"))
        notebook_post_tasks = json.loads(notebook_post_tasks_body.decode("utf-8"))
        notebook_post_audit = json.loads(notebook_post_audit_body.decode("utf-8"))
```

Compute checks before the `checks` dict:

```python
        notebook_drafts = notebook.get("advisory_task_drafts", [])
        notebook_has_status_summary = bool(notebook.get("summary_counts"))
        notebook_has_recent_ai_context = bool(notebook.get("recent_ai_context"))
        notebook_has_next_tasks = bool(
            notebook.get("top_recommended_tasks") or notebook_drafts
        )
        notebook_has_timeline_highlights = bool(notebook.get("timeline_highlights"))
        notebook_task_draft_requires_explicit_create = bool(notebook_drafts) and all(
            item.get("requires_explicit_create") is True
            and item.get("create_payload", {}).get("source") == "ai_recommendation"
            and item.get("create_payload", {}).get("related_evidence_id") is None
            for item in notebook_drafts
        )
        notebook_advisory_not_confirmed = all(
            item.get("advisory") is True for item in notebook_drafts
        )
        notebook_no_side_effect_on_read = (
            notebook_pre_graph_status == 200
            and notebook_pre_tasks_status == 200
            and notebook_pre_audit_status == 200
            and notebook_post_graph_status == 200
            and notebook_post_tasks_status == 200
            and notebook_post_audit_status == 200
            and notebook_pre_graph == notebook_post_graph
            and notebook_pre_tasks == notebook_post_tasks
            and notebook_pre_audit == notebook_post_audit
        )
```

Add to `checks`:

```python
            "notebook_status": notebook_status,
            "notebook_has_status_summary": notebook_has_status_summary,
            "notebook_has_recent_ai_context": notebook_has_recent_ai_context,
            "notebook_has_next_tasks": notebook_has_next_tasks,
            "notebook_has_timeline_highlights": notebook_has_timeline_highlights,
            "notebook_task_draft_requires_explicit_create": notebook_task_draft_requires_explicit_create,
            "notebook_advisory_not_confirmed": notebook_advisory_not_confirmed,
            "notebook_no_side_effect_on_read": notebook_no_side_effect_on_read,
```

Add failure gates:

```python
            or notebook_status != 200
            or notebook_pre_graph_status != 200
            or notebook_pre_tasks_status != 200
            or notebook_pre_audit_status != 200
            or notebook_post_graph_status != 200
            or notebook_post_tasks_status != 200
            or notebook_post_audit_status != 200
```

and semantic gates:

```python
            or not notebook_has_status_summary
            or not notebook_has_recent_ai_context
            or not notebook_has_next_tasks
            or not notebook_has_timeline_highlights
            or not notebook_task_draft_requires_explicit_create
            or not notebook_advisory_not_confirmed
            or not notebook_no_side_effect_on_read
```

- [ ] **Step 4: Update docs**

Add concise sections:

* `docs/design/10_UI_WORKFLOW.md`: Investigation Notebook page; read-only aggregation; review-first Task drafts.
* `docs/design/14_ACCEPTANCE_CRITERIA.md`: Notebook acceptance keys and no-side-effect behavior.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`: `GET /api/cases/{case_id}/notebook` contract.
* `docs/design/22_P0_STATUS_MATRIX.md`: add P1 section after verification, not before smoke passes.

- [ ] **Step 5: Run focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_notebook.py tests/test_ai_context.py tests/test_api_p0.py tests/test_smoke_portable_helpers.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: all pass; existing warning is acceptable.

---

### Task 5: Embedded Portable Build, Smoke, and Checkpoint

**Files:**

* Modify: `docs/design/22_P0_STATUS_MATRIX.md`
* Create: `logs/release_checkpoints/<UTC>-p1-investigation-notebook/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-investigation-notebook/checkpoint.md`

- [ ] **Step 1: Run full backend regression**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: all tests pass with only the existing StarletteDeprecationWarning.

- [ ] **Step 2: Run embedded runtime prepare and portable build**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime
```

Expected: embedded runtime imports ok; portable build exits 0. Existing `websockets 16.0` vs `langgraph-sdk` dependency warning and Vite chunk-size warning are acceptable if exit code is 0.

- [ ] **Step 3: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-20260630-NOTEBOOK-SMOKE
```

Expected smoke keys include:

```text
notebook_status=200
notebook_has_status_summary=True
notebook_has_recent_ai_context=True
notebook_has_next_tasks=True
notebook_has_timeline_highlights=True
notebook_task_draft_requires_explicit_create=True
notebook_advisory_not_confirmed=True
notebook_no_side_effect_on_read=True
```

- [ ] **Step 4: Run hygiene checks**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260630-NOTEBOOK-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

* `config` only contains `local.env.example`.
* smoke case path prints `False`.
* `LISTENING` check prints nothing.

- [ ] **Step 5: Create checkpoint artifacts**

Create:

* `logs/release_checkpoints/<UTC>-p1-investigation-notebook/checkpoint.json`
* `logs/release_checkpoints/<UTC>-p1-investigation-notebook/checkpoint.md`

Include:

* conclusion: `p1_investigation_notebook_verified`
* backend focused result
* backend full result
* frontend UI-state result
* frontend build result
* embedded runtime prepare result
* portable build result
* portable smoke result
* notebook smoke keys
* hygiene result
* boundary statement: no new command restriction, default redaction, approval gate, LLM-generated fact, or notebook persistence table

Compute hashes:

```powershell
Get-FileHash logs\release_checkpoints\<UTC>-p1-investigation-notebook\checkpoint.json -Algorithm SHA256
Get-FileHash logs\release_checkpoints\<UTC>-p1-investigation-notebook\checkpoint.md -Algorithm SHA256
```

- [ ] **Step 6: Update status matrix**

In `docs/design/22_P0_STATUS_MATRIX.md`, add:

* P1 snapshot section `Investigation Notebook v1`
* checkpoint paths and SHA256
* verification commands/results
* smoke keys
* P1 capability matrix row

---

## Self-Review

Spec coverage:

* Read-only notebook endpoint: Task 1 and Task 2.
* Current state, recent AI context, timeline highlights, evidence/commands, blockers: Task 1.
* Advisory Task Drafts and explicit create semantics: Task 1 and Task 3.
* UI notebook page: Task 3.
* Portable smoke and no-side-effect evidence: Task 4 and Task 5.
* Docs/status/checkpoint: Task 4 and Task 5.

Boundary checks:

* No notebook persistence table.
* No LLM call.
* No command restriction.
* No default redaction.
* No approval gate.
* No automatic Task creation.
* No AI advisory upgraded to confirmed fact.
