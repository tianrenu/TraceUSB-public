# Evidence Traceability Workbench Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a deterministic read-only Evidence Traceability Workbench for Graph edge and Evidence anchors.

**Architecture:** Add a backend traceability service that joins existing case read models in memory and exposes two read-only FastAPI endpoints. Add a Case Graph Drawer that opens from a selected Graph edge and shows Evidence, Command, Task, Audit, Confirmed Facts, Hypotheses, and a deterministic explanation.

**Tech Stack:** Python + FastAPI + SQLModel read models, React + TypeScript + Ant Design + React Flow, existing portable smoke harness.

---

## File Structure

- Create: `backend/app/services/traceability.py`
  - Responsibility: Build read-only traceability payloads from existing Graph, Evidence, Command, Task, and Audit records.
- Create: `backend/app/api/traceability.py`
  - Responsibility: Expose edge and Evidence traceability endpoints and map missing resources to 404.
- Create: `backend/tests/test_traceability.py`
  - Responsibility: TDD coverage for service behavior, API behavior, read-only guarantees, confirmed/hypothesis separation, and secret non-exposure.
- Modify: `backend/app/main.py`
  - Responsibility: Register the traceability router.
- Modify: `frontend/src/api/client.ts`
  - Responsibility: Add traceability TypeScript contracts and API functions.
- Modify: `frontend/src/components/InvestigationGraph.tsx`
  - Responsibility: Support edge selection callback and make correlation edges visibly clickable.
- Modify: `frontend/src/pages/CaseGraph.tsx`
  - Responsibility: Open the Traceability Drawer and render traceability sections.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Responsibility: Add source-level UI contract tests for traceability client, Drawer labels, and graph edge click wiring.
- Modify: `scripts/smoke_portable.py`
  - Responsibility: Call edge traceability on a committed `EDGE-CORR-*` edge and assert stable key counts.
- Modify: `docs/design/04_CASE_GRAPH_MODEL.md`
  - Responsibility: Document edge-level traceability as P0 Graph behavior.
- Modify: `docs/design/10_UI_WORKFLOW.md`
  - Responsibility: Document Traceability Drawer in Investigation Graph.
- Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
  - Responsibility: Add evidence-chain drill-down acceptance.
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - Responsibility: Add traceability endpoint contracts.

---

### Task 0: Workspace Checkpoint

**Files:**
- Read-only check only.

- [ ] **Step 1: Confirm this workspace is not a Git repository**

Run:

```powershell
git rev-parse --is-inside-work-tree
```

Expected:

```text
fatal: not a git repository (or any of the parent directories): .git
```

- [ ] **Step 2: Use test/build checkpoints instead of commits**

Record this rule for execution:

```text
This workspace has no .git directory, so plan commit steps are replaced by test checkpoints and explicit changed-file summaries.
```

---

### Task 1: Backend Service RED Tests

**Files:**
- Create: `backend/tests/test_traceability.py`
- Read: `backend/app/services/case_read.py`
- Read: `backend/tests/test_triage_correlation.py`

- [ ] **Step 1: Write failing tests for edge traceability**

Create `backend/tests/test_traceability.py` with this initial content:

```python
import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import (
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    TaskRecord,
)
from app.db.session import create_session
from app.main import app
from app.services.scenarios import load_builtin_scenario
from app.services.traceability import (
    TraceabilityNotFound,
    build_edge_traceability,
    build_evidence_traceability,
)
from app.services.triage_correlation import correlate_triage


SCENARIO_DIR = (
    Path(__file__).resolve().parents[2] / "samples" / "scenarios" / "multi-hop-trace-001"
)


def _load_correlated_case(tmp_path, case_id="CASE-20260628-trace"):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(
        runtime,
        "multi-hop-trace-001",
        SCENARIO_DIR,
        case_id=case_id,
    )
    result = correlate_triage(runtime, case_id, commit=True)
    edge_id = next(
        edge_id
        for edge_id in result["created_edge_ids"]
        if edge_id.startswith("EDGE-CORR-HOST-IOC")
    )
    return runtime, scenario, result, edge_id


def _row_counts(case_dir: Path) -> dict[str, int]:
    with create_session(case_dir / "case.db") as session:
        return {
            "nodes": len(session.exec(select(GraphNodeRecord)).all()),
            "edges": len(session.exec(select(GraphEdgeRecord)).all()),
            "evidence": len(session.exec(select(EvidenceRecord)).all()),
            "commands": len(session.exec(select(CommandRecord)).all()),
            "tasks": len(session.exec(select(TaskRecord)).all()),
            "audit": len(session.exec(select(AuditEventRecord)).all()),
        }


def test_edge_traceability_returns_supporting_chain_and_explanation(tmp_path):
    runtime, scenario, _, edge_id = _load_correlated_case(tmp_path)

    trace = build_edge_traceability(runtime, scenario["case"]["case_id"], edge_id)

    assert trace["case_id"] == scenario["case"]["case_id"]
    assert trace["anchor"] == {"type": "edge", "id": edge_id}
    assert trace["edge"]["edge_id"] == edge_id
    assert trace["source_node"]["node_id"] == trace["edge"]["source_node_id"]
    assert trace["target_node"]["node_id"] == trace["edge"]["target_node_id"]
    assert trace["supporting_evidence"]
    assert all(item["evidence_id"] for item in trace["supporting_evidence"])
    assert all(item["sha256"] for item in trace["supporting_evidence"])
    assert all(item["stored_rel_path"] for item in trace["supporting_evidence"])
    assert any(item["evidence_id"] == "EV-20260628-0007" for item in trace["supporting_evidence"])
    assert any(event["action_type"] == "triage_correlation.committed" for event in trace["audit_events"])
    assert trace["confirmed_facts"]
    assert trace["hypotheses"] == []
    assert edge_id in trace["deterministic_explanation"]
    assert "Evidence" in trace["deterministic_explanation"]


def test_evidence_traceability_returns_related_edges_and_audit(tmp_path):
    runtime, scenario, _, _ = _load_correlated_case(tmp_path)

    trace = build_evidence_traceability(
        runtime,
        scenario["case"]["case_id"],
        "EV-20260628-0007",
    )

    assert trace["anchor"] == {"type": "evidence", "id": "EV-20260628-0007"}
    assert trace["evidence"]["evidence_id"] == "EV-20260628-0007"
    assert any(edge["edge_id"].startswith("EDGE-CORR-") for edge in trace["related_edges"])
    assert any(event["action_type"] == "triage_correlation.committed" for event in trace["audit_events"])
    assert trace["confirmed_facts"]
    assert isinstance(trace["hypotheses"], list)
    assert "EV-20260628-0007" in trace["deterministic_explanation"]
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_traceability.py -q
Pop-Location
```

Expected:

```text
ModuleNotFoundError: No module named 'app.services.traceability'
```

---

### Task 2: Backend Service GREEN Implementation

**Files:**
- Create: `backend/app/services/traceability.py`
- Test: `backend/tests/test_traceability.py`

- [ ] **Step 1: Implement read-only traceability service**

Create `backend/app/services/traceability.py` with these public functions and helpers:

```python
from __future__ import annotations

from typing import Any

from app.core.paths import RuntimePaths
from app.services.case_read import (
    CaseReadNotFound,
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)


class TraceabilityNotFound(FileNotFoundError):
    """Raised when a traceability anchor cannot be found."""


def build_edge_traceability(runtime: RuntimePaths, case_id: str, edge_id: str) -> dict[str, Any]:
    context = _load_context(runtime, case_id)
    edge = context["edges_by_id"].get(edge_id)
    if edge is None:
        raise TraceabilityNotFound(f"Graph edge not found: {edge_id}")

    source_node = context["nodes_by_id"].get(edge["source_node_id"])
    target_node = context["nodes_by_id"].get(edge["target_node_id"])
    evidence_ids = _edge_supporting_evidence_ids(edge, source_node, target_node, context["audit_events"])
    supporting_evidence = _records_for_ids(context["evidence_by_id"], evidence_ids)
    related_commands = _related_commands(context["commands"], supporting_evidence, evidence_ids)
    related_tasks = _related_tasks(context["tasks"], supporting_evidence, related_commands, evidence_ids)
    audit_events = _audit_for_anchor(context["audit_events"], edge_id, evidence_ids)
    hypotheses = _hypotheses_for_edge(edge, source_node, target_node)

    return {
        "case_id": case_id,
        "anchor": {"type": "edge", "id": edge_id},
        "edge": edge,
        "source_node": source_node or {},
        "target_node": target_node or {},
        "supporting_evidence": supporting_evidence,
        "related_commands": related_commands,
        "related_tasks": related_tasks,
        "audit_events": audit_events,
        "confirmed_facts": _confirmed_facts_for_edge(edge, source_node, target_node, supporting_evidence, related_commands, audit_events),
        "hypotheses": hypotheses,
        "deterministic_explanation": _edge_explanation(edge, source_node, target_node, supporting_evidence),
    }


def build_evidence_traceability(runtime: RuntimePaths, case_id: str, evidence_id: str) -> dict[str, Any]:
    context = _load_context(runtime, case_id)
    evidence = context["evidence_by_id"].get(evidence_id)
    if evidence is None:
        raise TraceabilityNotFound(f"Evidence not found: {evidence_id}")

    related_edges = [
        edge for edge in context["edges"] if _edge_mentions_evidence(edge, evidence_id, context["nodes_by_id"])
    ]
    related_node_ids = _ordered_unique(
        node_id
        for edge in related_edges
        for node_id in (edge["source_node_id"], edge["target_node_id"])
    )
    related_nodes = _records_for_ids(context["nodes_by_id"], related_node_ids)
    related_commands = [
        command
        for command in context["commands"]
        if command.get("evidence_id") == evidence_id
        or evidence.get("related_command_id") == command.get("command_id")
    ]
    related_tasks = [
        task
        for task in context["tasks"]
        if task.get("related_evidence_id") == evidence_id
        or evidence.get("related_task_id") == task.get("task_id")
        or any(command.get("task_id") == task.get("task_id") for command in related_commands)
    ]
    audit_events = _audit_for_anchor(context["audit_events"], evidence_id, [evidence_id])

    return {
        "case_id": case_id,
        "anchor": {"type": "evidence", "id": evidence_id},
        "evidence": evidence,
        "related_edges": related_edges,
        "related_nodes": related_nodes,
        "related_commands": related_commands,
        "related_tasks": related_tasks,
        "audit_events": audit_events,
        "confirmed_facts": _confirmed_facts_for_evidence(evidence, related_edges, related_commands, audit_events),
        "hypotheses": _hypotheses_for_evidence(related_edges, related_nodes),
        "deterministic_explanation": _evidence_explanation(evidence, related_edges),
    }
```

Implement the helpers in the same file with these exact names:

```python
def _load_context(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    try:
        graph = read_graph(runtime, case_id)
        evidence = list_evidence(runtime, case_id)
        commands = list_commands(runtime, case_id)
        tasks = list_tasks(runtime, case_id)
        audit_events = list_audit_events(runtime, case_id)
    except CaseReadNotFound as exc:
        raise TraceabilityNotFound(str(exc)) from exc
    nodes = graph["nodes"]
    edges = graph["edges"]
    return {
        "nodes": nodes,
        "edges": edges,
        "evidence": evidence,
        "commands": commands,
        "tasks": tasks,
        "audit_events": audit_events,
        "nodes_by_id": {node["node_id"]: node for node in nodes},
        "edges_by_id": {edge["edge_id"]: edge for edge in edges},
        "evidence_by_id": {item["evidence_id"]: item for item in evidence},
    }
```

The helper implementations must:

- Deduplicate IDs using `_ordered_unique`.
- Collect evidence from `edge.evidence_id`, node `properties.evidence_ids`, audit `details.evidence_id`, audit `details.evidence_refs`, and audit `details.matches[].supporting_evidence_ids`.
- Treat an edge without `evidence_id` as hypothesis, not confirmed fact.
- Never call MiniMax, command execution, append audit, or database write helpers.
- Never include environment variable names or secret values in response text.

- [ ] **Step 2: Run service tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_traceability.py -q
Pop-Location
```

Expected:

```text
2 passed
```

---

### Task 3: Backend Edge Cases and API

**Files:**
- Modify: `backend/tests/test_traceability.py`
- Create: `backend/app/api/traceability.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Add failing service/API tests**

Append these tests to `backend/tests/test_traceability.py`:

```python
def test_traceability_reads_do_not_write_case_db(tmp_path):
    runtime, scenario, _, edge_id = _load_correlated_case(tmp_path, "CASE-20260628-readonly")
    case_dir = Path(scenario["case"]["case_dir_abs"])
    before = _row_counts(case_dir)

    build_edge_traceability(runtime, scenario["case"]["case_id"], edge_id)
    build_evidence_traceability(runtime, scenario["case"]["case_id"], "EV-20260628-0007")

    assert _row_counts(case_dir) == before


def test_evidence_less_edge_is_hypothesis_not_confirmed_fact(tmp_path):
    runtime, scenario, _, _ = _load_correlated_case(tmp_path, "CASE-20260628-hypothesis")
    case_id = scenario["case"]["case_id"]
    case_dir = Path(scenario["case"]["case_dir_abs"])
    with create_session(case_dir / "case.db") as session:
        session.add(
            GraphEdgeRecord(
                edge_id="EDGE-HYPOTHESIS-NO-EVIDENCE",
                case_id=case_id,
                source_node_id="NODE-HOSTNAME",
                target_node_id="NODE-IOC-203-0-113-23",
                edge_type="hypothesis_requires_evidence",
                evidence_id=None,
            )
        )
        session.commit()

    trace = build_edge_traceability(runtime, case_id, "EDGE-HYPOTHESIS-NO-EVIDENCE")

    assert trace["supporting_evidence"]
    assert any(item["type"] == "edge_without_evidence" for item in trace["hypotheses"])
    assert not any(
        fact.get("type") == "edge_confirmed_by_evidence"
        for fact in trace["confirmed_facts"]
    )


def test_traceability_api_returns_404s_and_never_exposes_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", "traceability-secret-value")
    runtime, scenario, _, edge_id = _load_correlated_case(tmp_path, "CASE-20260628-api")
    client = TestClient(app)

    edge_response = client.get(f"/api/cases/{scenario['case']['case_id']}/traceability/edges/{edge_id}")
    missing_edge = client.get(f"/api/cases/{scenario['case']['case_id']}/traceability/edges/EDGE-MISSING")
    missing_evidence = client.get(f"/api/cases/{scenario['case']['case_id']}/traceability/evidence/EV-MISSING")

    assert edge_response.status_code == 200
    assert missing_edge.status_code == 404
    assert missing_evidence.status_code == 404
    assert "MiniMax_API_KEY" not in edge_response.text
    assert "traceability-secret-value" not in edge_response.text
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_traceability.py -q
Pop-Location
```

Expected:

```text
404 != 200
```

or:

```text
No route exists for /traceability/
```

- [ ] **Step 3: Add API router**

Create `backend/app/api/traceability.py`:

```python
from fastapi import APIRouter, HTTPException

from app.api.settings import resolve_runtime_paths
from app.services.traceability import (
    TraceabilityNotFound,
    build_edge_traceability,
    build_evidence_traceability,
)


router = APIRouter(prefix="/api", tags=["traceability"])


@router.get("/cases/{case_id}/traceability/edges/{edge_id}")
def get_edge_traceability(case_id: str, edge_id: str):
    try:
        return build_edge_traceability(resolve_runtime_paths(), case_id, edge_id)
    except TraceabilityNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/cases/{case_id}/traceability/evidence/{evidence_id}")
def get_evidence_traceability(case_id: str, evidence_id: str):
    try:
        return build_evidence_traceability(resolve_runtime_paths(), case_id, evidence_id)
    except TraceabilityNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 4: Register router**

Modify `backend/app/main.py`:

```python
from app.api.traceability import router as traceability_router
```

and include it after the triage correlation router:

```python
traceusb_app.include_router(traceability_router)
```

- [ ] **Step 5: Run traceability tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_traceability.py -q
Pop-Location
```

Expected:

```text
5 passed
```

---

### Task 4: Frontend API and Graph Drawer

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/components/InvestigationGraph.tsx`
- Modify: `frontend/src/pages/CaseGraph.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI contract tests**

Append these tests to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes Evidence Traceability contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface EdgeTraceabilityResponse/);
  assert.match(source, /export interface EvidenceTraceabilityResponse/);
  assert.match(source, /export async function getEdgeTraceability/);
  assert.match(source, /export async function getEvidenceTraceability/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/traceability\/edges\/\$\{encodeURIComponent\(edgeId\)\}/);
});

test("InvestigationGraph exposes edge click traceability callback", () => {
  const source = readSource("components/InvestigationGraph.tsx");

  assert.match(source, /onEdgeTraceability\?: \(edgeId: string\) => void/);
  assert.match(source, /onEdgeClick=\{\(_, edge\) => onEdgeTraceability\?\.\(edge\.id\)\}/);
  assert.match(source, /edge\.edge_id\.startsWith\("EDGE-CORR-"\)/);
});

test("CaseGraph renders Traceability Drawer sections", () => {
  const source = readPageSource("CaseGraph.tsx");

  assert.match(source, /getEdgeTraceability/);
  assert.match(source, /Traceability Drawer/);
  assert.match(source, /Confirmed Facts/);
  assert.match(source, /Hypotheses/);
  assert.match(source, /Deterministic Explanation/);
  assert.match(source, /Evidence ID/);
});
```

- [ ] **Step 2: Run UI tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: the new traceability tests fail because functions and Drawer text do not exist.

- [ ] **Step 3: Add frontend traceability client contract**

In `frontend/src/api/client.ts`, add interfaces near the existing case read interfaces:

```typescript
export interface TraceabilityFact {
  type: string;
  title: string;
  evidence_ids: string[];
  details?: Record<string, unknown>;
}

export interface TraceabilityHypothesis {
  type: string;
  title: string;
  evidence_ids: string[];
  details?: Record<string, unknown>;
}

export interface EdgeTraceabilityResponse {
  case_id: string;
  anchor: { type: "edge"; id: string };
  edge: LoadedScenarioGraphEdge;
  source_node: LoadedScenarioGraphNode | Record<string, never>;
  target_node: LoadedScenarioGraphNode | Record<string, never>;
  supporting_evidence: LoadedScenarioEvidence[];
  related_commands: CommandResult[];
  related_tasks: LoadedScenarioTask[];
  audit_events: CaseAuditEvent[];
  confirmed_facts: TraceabilityFact[];
  hypotheses: TraceabilityHypothesis[];
  deterministic_explanation: string;
}

export interface EvidenceTraceabilityResponse {
  case_id: string;
  anchor: { type: "evidence"; id: string };
  evidence: LoadedScenarioEvidence;
  related_edges: LoadedScenarioGraphEdge[];
  related_nodes: LoadedScenarioGraphNode[];
  related_commands: CommandResult[];
  related_tasks: LoadedScenarioTask[];
  audit_events: CaseAuditEvent[];
  confirmed_facts: TraceabilityFact[];
  hypotheses: TraceabilityHypothesis[];
  deterministic_explanation: string;
}
```

Add functions after `getCaseStatus`:

```typescript
export async function getEdgeTraceability(
  caseId: string,
  edgeId: string
): Promise<EdgeTraceabilityResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/traceability/edges/${encodeURIComponent(edgeId)}`
  );
  return readJsonOrThrow<EdgeTraceabilityResponse>(response, "edge traceability");
}

export async function getEvidenceTraceability(
  caseId: string,
  evidenceId: string
): Promise<EvidenceTraceabilityResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/traceability/evidence/${encodeURIComponent(evidenceId)}`
  );
  return readJsonOrThrow<EvidenceTraceabilityResponse>(response, "evidence traceability");
}
```

- [ ] **Step 4: Add edge click callback to InvestigationGraph**

In `frontend/src/components/InvestigationGraph.tsx`, update props:

```typescript
interface InvestigationGraphProps {
  nodes: LoadedScenarioGraphNode[];
  edges: LoadedScenarioGraphEdge[];
  onEdgeTraceability?: (edgeId: string) => void;
}
```

Change `buildFlowEdges` style to highlight correlation edges:

```typescript
const isCorrelationEdge = edge.edge_id.startsWith("EDGE-CORR-");
```

Use it for `animated`, `style`, and `data`:

```typescript
animated: isCorrelationEdge || edge.edge_type.includes("nat") || edge.edge_type.includes("maps"),
data: {
  evidenceId: edge.evidence_id,
  traceable: isCorrelationEdge
},
style: {
  stroke: isCorrelationEdge ? "#1677ff" : "#1f6feb",
  strokeWidth: isCorrelationEdge ? 3 : 2,
  cursor: "pointer"
},
```

Update component signature and React Flow:

```typescript
function InvestigationGraph({ nodes, edges, onEdgeTraceability }: InvestigationGraphProps) {
```

```tsx
onEdgeClick={(_, edge) => onEdgeTraceability?.(edge.id)}
```

- [ ] **Step 5: Add CaseGraph Traceability Drawer**

In `frontend/src/pages/CaseGraph.tsx`, import Drawer and Divider:

```typescript
import { Alert, Button, Col, Descriptions, Divider, Drawer, Empty, Form, Input, List, Row, Skeleton, Space, Table, Tag, Typography } from "antd";
```

Import traceability client/types:

```typescript
getEdgeTraceability,
type EdgeTraceabilityResponse,
type TraceabilityFact,
type TraceabilityHypothesis,
```

Add state in `CaseGraphResult`:

```typescript
const [traceability, setTraceability] = useState<EdgeTraceabilityResponse | null>(null);
const [traceabilityOpen, setTraceabilityOpen] = useState(false);
const [traceabilityLoading, setTraceabilityLoading] = useState(false);
const [traceabilityError, setTraceabilityError] = useState<string | null>(null);
```

Add loader:

```typescript
const openEdgeTraceability = async (edgeId: string) => {
  setTraceabilityOpen(true);
  setTraceabilityLoading(true);
  setTraceabilityError(null);
  try {
    const result = await getEdgeTraceability(state.caseInfo.case_id, edgeId);
    setTraceability(result);
  } catch (currentError) {
    setTraceability(null);
    setTraceabilityError(
      currentError instanceof Error ? currentError.message : "edge traceability request failed"
    );
  } finally {
    setTraceabilityLoading(false);
  }
};
```

Pass callback:

```tsx
<InvestigationGraph
  nodes={state.graph.nodes}
  edges={state.graph.edges}
  onEdgeTraceability={(edgeId) => void openEdgeTraceability(edgeId)}
/>
```

Add Drawer at the end of `CaseGraphResult`:

```tsx
<Drawer
  title="Traceability Drawer"
  width={720}
  open={traceabilityOpen}
  onClose={() => setTraceabilityOpen(false)}
>
  {traceabilityLoading ? (
    <Skeleton active paragraph={{ rows: 10 }} />
  ) : traceabilityError ? (
    <Alert type="warning" showIcon message="Traceability failed" description={traceabilityError} />
  ) : traceability ? (
    <TraceabilityDrawerContent traceability={traceability} />
  ) : (
    <Empty description="请选择 Graph edge 查看证据链" />
  )}
</Drawer>
```

Add helper components below `CaseGraphResult`:

```tsx
function TraceabilityDrawerContent({ traceability }: { traceability: EdgeTraceabilityResponse }) {
  return (
    <Space direction="vertical" size={16} className="full-width">
      <Descriptions column={1} size="small" className="path-table">
        <Descriptions.Item label="Anchor">{traceability.anchor.id}</Descriptions.Item>
        <Descriptions.Item label="Edge Type">{traceability.edge.edge_type}</Descriptions.Item>
        <Descriptions.Item label="Source">{traceability.source_node.label ?? traceability.edge.source_node_id}</Descriptions.Item>
        <Descriptions.Item label="Target">{traceability.target_node.label ?? traceability.edge.target_node_id}</Descriptions.Item>
      </Descriptions>
      <TraceabilityEvidenceList evidence={traceability.supporting_evidence} />
      <TraceabilityFactList title="Confirmed Facts" items={traceability.confirmed_facts} color="green" />
      <TraceabilityFactList title="Hypotheses" items={traceability.hypotheses} color="gold" />
      <Divider />
      <Typography.Title level={5}>Related Commands</Typography.Title>
      <List size="small" dataSource={traceability.related_commands} locale={{ emptyText: "暂无关联 Command" }} renderItem={(command) => (
        <List.Item>
          <Space direction="vertical" size={4} className="full-width">
            <Space wrap>
              <Tag>{command.command_id}</Tag>
              <Tag color="blue">{command.evidence_id}</Tag>
            </Space>
            <Typography.Text className="command-text-block">{command.command_text}</Typography.Text>
          </Space>
        </List.Item>
      )} />
      <Typography.Title level={5}>Audit Events</Typography.Title>
      <List size="small" dataSource={traceability.audit_events} locale={{ emptyText: "暂无关联 Audit" }} renderItem={(event) => (
        <List.Item>
          <Space wrap>
            <Tag>{event.action_type}</Tag>
            <Typography.Text>{event.audit_id}</Typography.Text>
          </Space>
        </List.Item>
      )} />
      <Typography.Title level={5}>Deterministic Explanation</Typography.Title>
      <Typography.Paragraph>{traceability.deterministic_explanation}</Typography.Paragraph>
    </Space>
  );
}
```

- [ ] **Step 6: Run UI tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected:

```text
13 existing tests plus 3 new tests pass
vite build exits 0
```

---

### Task 5: Portable Smoke and Docs

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `docs/design/04_CASE_GRAPH_MODEL.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`

- [ ] **Step 1: Extend portable smoke**

In `scripts/smoke_portable.py`, after `triage_correlation_repeat_status`, call traceability for the first created correlation edge:

```python
        traceability_edge_id = next(
            (
                edge_id
                for edge_id in json.loads(triage_correlation_body.decode("utf-8")).get("created_edge_ids", [])
                if edge_id.startswith("EDGE-CORR-")
            ),
            "",
        )
        traceability_status, _, traceability_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/traceability/edges/{traceability_edge_id}",
        )
        traceability_repeat_status, _, traceability_repeat_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/traceability/edges/{traceability_edge_id}",
        )
```

Parse:

```python
        traceability = json.loads(traceability_body.decode("utf-8"))
        traceability_repeat = json.loads(traceability_repeat_body.decode("utf-8"))
```

Add checks:

```python
        traceability_supporting_evidence_complete = all(
            item.get("evidence_id") and item.get("sha256") and item.get("stored_rel_path")
            for item in traceability.get("supporting_evidence", [])
        )
        traceability_key_counts_stable = (
            len(traceability.get("supporting_evidence", []))
            == len(traceability_repeat.get("supporting_evidence", []))
            and len(traceability.get("confirmed_facts", []))
            == len(traceability_repeat.get("confirmed_facts", []))
            and len(traceability.get("hypotheses", []))
            == len(traceability_repeat.get("hypotheses", []))
        )
```

Print checks:

```python
            "traceability_status": traceability_status,
            "traceability_repeat_status": traceability_repeat_status,
            "traceability_anchor_id": traceability["anchor"]["id"],
            "traceability_supporting_evidence_count": len(traceability["supporting_evidence"]),
            "traceability_confirmed_fact_count": len(traceability["confirmed_facts"]),
            "traceability_hypotheses_count": len(traceability["hypotheses"]),
            "traceability_supporting_evidence_complete": traceability_supporting_evidence_complete,
            "traceability_key_counts_stable": traceability_key_counts_stable,
```

Add failure gates:

```python
            or traceability_status != 200
            or traceability_repeat_status != 200
```

and:

```python
            or traceability["anchor"]["id"] != traceability_edge_id
            or len(traceability["supporting_evidence"]) < 1
            or len(traceability["confirmed_facts"]) < 1
            or not isinstance(traceability.get("hypotheses"), list)
            or not traceability.get("deterministic_explanation")
            or not traceability_supporting_evidence_complete
            or not traceability_key_counts_stable
```

- [ ] **Step 2: Update design docs**

Add to `docs/design/04_CASE_GRAPH_MODEL.md` section 5:

```markdown
P0 Evidence Traceability Workbench 起，Graph edge 可以作为证据链入口。对带 `evidence_id` 的 confirmed edge，系统必须能只读回溯 source node、target node、supporting Evidence、related Command、related Task、Audit event、Confirmed Facts、Hypotheses 和 deterministic explanation。没有 `evidence_id` 的 edge 不得进入 Confirmed Facts，只能作为 Hypothesis / unverified context 展示。
```

Add to `docs/design/10_UI_WORKFLOW.md` page four:

```markdown
P0 Evidence Traceability Workbench 起，调查图谱支持点击 Graph edge 打开 `Traceability Drawer`。Drawer 显示 Evidence ID、SHA256、stored_abs_path、stored_rel_path、related Command、Audit Events、Confirmed Facts、Hypotheses 和 Deterministic Explanation。该 Drawer 只读，不执行命令，不调用 LLM，不写入 Graph / Task / Audit。
```

Add to `docs/design/14_ACCEPTANCE_CRITERIA.md` scenario four acceptance:

```markdown
* 用户可以从 correlation Graph edge 打开证据链，看到 supporting Evidence 的 Evidence ID、SHA256、相对路径和绝对路径
* Confirmed Facts 与 Hypotheses 分开展示，缺少 Evidence ID 的 edge 不得被展示为 confirmed fact
```

Add to `docs/design/20_P0_FASTAPI_ENDPOINTS.md` after section 3.2:

```markdown
## 3.3 Evidence Traceability

`GET /api/cases/{case_id}/traceability/edges/{edge_id}`

返回以 Graph edge 为 anchor 的只读证据链，包含 edge、source_node、target_node、supporting_evidence、related_commands、related_tasks、audit_events、confirmed_facts、hypotheses 和 deterministic_explanation。

`GET /api/cases/{case_id}/traceability/evidence/{evidence_id}`

返回以 Evidence 为 anchor 的只读证据链，包含 evidence、related_edges、related_nodes、related_commands、related_tasks、audit_events、confirmed_facts、hypotheses 和 deterministic_explanation。

约束：

* 不调用 MiniMax 或其他 LLM。
* 不执行命令。
* 不写 Graph、Evidence、Task、Command 或 Audit。
* confirmed_facts 只能来自当前案件中能追溯到 Evidence ID 的记录。
* 没有 Evidence ID 的 edge、HypothesisNode、QuestionNode、blocker context 只能进入 hypotheses。
* 不得返回 `MiniMax_API_KEY` 明文或任何密钥值。
```

---

### Task 6: Full Verification

**Files:**
- Verification only.

- [ ] **Step 1: Run targeted backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_traceability.py tests/test_triage_correlation.py -q
Pop-Location
```

Expected:

```text
all selected tests pass
```

- [ ] **Step 2: Run full backend suite**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected:

```text
all backend tests pass
```

- [ ] **Step 3: Run frontend tests and build**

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

- [ ] **Step 4: Rebuild portable package**

Run:

```powershell
scripts\build_portable.ps1 -Clean -CreateVenvRuntime
```

Expected:

```text
dist\TraceUSB-portable\TraceUSB.exe exists
dist\TraceUSB-portable\frontend\dist\index.html exists
dist\TraceUSB-portable\runtime\python\Scripts\python.exe exists
```

- [ ] **Step 5: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-TRACEABILITY-SMOKE
```

Expected key output:

```text
traceability_status=200
traceability_repeat_status=200
traceability_supporting_evidence_count=...
traceability_confirmed_fact_count=...
traceability_supporting_evidence_complete=True
traceability_key_counts_stable=True
```

- [ ] **Step 6: Post-smoke hygiene checks**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-TRACEABILITY-SMOKE
Get-NetTCPConnection -LocalPort 8765 -ErrorAction SilentlyContinue
```

Expected:

```text
Only local.env.example is present in config
Smoke case path returns False
No listener remains on 8765
```

---

## Self-Review

**Spec coverage:** The plan covers read-only backend service, edge and Evidence APIs, Case Graph Drawer, smoke verification, docs, confirmed facts versus hypotheses, no LLM, no writes, and no row-level traceability claim.

**Placeholder scan:** This plan contains no open placeholders. Every task has exact files, concrete commands, and expected outcomes.

**Type consistency:** Backend function names are `build_edge_traceability` and `build_evidence_traceability`. Frontend functions are `getEdgeTraceability` and `getEvidenceTraceability`. Response names are `EdgeTraceabilityResponse` and `EvidenceTraceabilityResponse`.
