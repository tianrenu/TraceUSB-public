# Case-Aware AI Recommendations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add read-only Case-aware AI Recommendations that generate, display, persist, and audit MiniMax advisory output without auto-writing Graph or Task records.

**Architecture:** Add a focused backend service that reuses `build_case_status(runtime, case_id)` as the context builder, calls MiniMax once, discards LLM-authored `confirmed_facts`, filters all LLM `evidence_refs` against real case Evidence IDs, and writes JSON/Markdown artifacts under the case workspace. Expose it through `POST /api/ai/recommendations`, then add a Chinese UI + English security terms page to generate and inspect the advisory result.

**Tech Stack:** Python, FastAPI, Pydantic, pytest, SQLite via existing case services, MiniMax Anthropic-compatible API, React, Vite, TypeScript, Ant Design.

---

## Required Reading

- `AGENTS.md`
- `docs/design/00_MAIN.md`
- `docs/design/09_AI_ORCHESTRATOR.md`
- `docs/design/10_UI_WORKFLOW.md`
- `docs/design/13_MVP_SCOPE.md`
- `docs/design/15_CODEX_DEVELOPMENT_RULES.md`
- `docs/design/16_CONFIRMED_DECISIONS.md`
- `docs/design/17_TECH_STACK_AND_RUNTIME.md`
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- `docs/design/21_PORTABLE_PACKAGING.md`
- `logs/claude_reviews/20260625-next-p0-after-log-import-review-retry-1200.md`

## Current Workspace Constraint

`D:\Projects\TraceUSB` is not currently a git repository. `superpowers:using-git-worktrees` isolation and commit steps cannot be applied here. Work in the current workspace, do not run destructive git commands, and skip commit steps unless git is initialized later.

## Target File Structure

```text
backend/
  app/
    api/ai.py                         # Add POST /api/ai/recommendations
    services/recommendations.py       # New recommendation service, prompt, parsing, persistence
  tests/
    test_recommendations.py           # New service tests
    test_api_p0.py                    # Add API tests
frontend/
  src/
    api/client.ts                     # Add request/response types and fetch helper
    App.tsx                           # Mount AI Recommendations page
    components/AppLayout.tsx          # Add navigation item
    pages/AiRecommendations.tsx       # New page
    styles.css                        # Small recommendation layout helpers only
scripts/smoke_portable.py             # Add fake MiniMax recommendations smoke before command loop
docs/design/
  09_AI_ORCHESTRATOR.md
  10_UI_WORKFLOW.md
  13_MVP_SCOPE.md
  20_P0_FASTAPI_ENDPOINTS.md
  21_PORTABLE_PACKAGING.md
```

## Shared Acceptance Rules

- Do not add command restrictions, dangerous command blocking, approval gates, or default redaction.
- Never expose `MiniMax_API_KEY`, API keys, tokens, passwords, `.env` contents, or credential values in responses, logs, UI, docs, or generated artifacts.
- `confirmed_facts` must be backend deterministic only. Ignore any `confirmed_facts` returned by the LLM.
- LLM `evidence_refs` must be filtered to known case Evidence IDs. Invalid refs go to `warnings`.
- Recommendations are read-only advisory in P0: persist JSON/Markdown and audit only; do not auto-write Graph or Task.
- Artifact paths must record absolute paths and relative paths under current `TRACEUSB_HOME`.
- JSON parsing failure returns deterministic `confirmed_facts` plus warnings instead of raising HTTP 500.
- Keep `build_case_status()` signature and response unchanged.

---

### Task 1: Backend Recommendations Service

**Files:**
- Create: `backend/app/services/recommendations.py`
- Create: `backend/tests/test_recommendations.py`

- [ ] **Step 1: Write failing tests for deterministic facts and no LLM dependency**

Create `backend/tests/test_recommendations.py` with this first test:

```python
import asyncio

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.recommendations import generate_case_recommendations


def load_demo_case(tmp_path, case_id="CASE-20260625-ai-rec"):
    client = TestClient(app)
    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": case_id,
            "case_name": "AI Recommendations Demo",
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200
    return RuntimePaths.from_home(tmp_path), case_id


def test_recommendations_use_backend_confirmed_facts_without_trusting_llm(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path)

    async def fake_llm(_prompt: str, max_tokens: int = 1200, **_kwargs) -> str:
        assert max_tokens == 1800
        return """
        {
          "confirmed_facts": ["LLM fake fact must be ignored"],
          "high_confidence_judgments": ["边界日志与 NAT/DHCP 链路支持优先调查 WIN-FIN-023。"],
          "hypotheses": ["WIN-FIN-023 可能存在异常进程，需要继续采集。"],
          "missing_info": ["需要补充主机登录用户和启动项证据。"],
          "recommended_tasks": ["执行 Windows Quick Triage。"],
          "recommended_commands": ["tasklist /svc"],
          "evidence_refs": ["EV-20260625-0002", "EV-HALLUCINATED-9999"]
        }
        """

    result = asyncio.run(
        generate_case_recommendations(
            runtime=runtime,
            case_id=case_id,
            focus="定位涉事主机",
            llm_create_message=fake_llm,
        )
    )

    assert result["case_id"] == case_id
    assert result["status"] == "generated"
    assert result["confirmed_facts"]
    assert "LLM fake fact must be ignored" not in result["confirmed_facts"]
    assert result["high_confidence_judgments"] == [
        "边界日志与 NAT/DHCP 链路支持优先调查 WIN-FIN-023。"
    ]
    assert result["evidence_refs"] == ["EV-20260625-0002"]
    assert any("EV-HALLUCINATED-9999" in warning for warning in result["warnings"])
```

- [ ] **Step 2: Run the targeted test to verify RED**

Run:

```powershell
python -m pytest backend/tests/test_recommendations.py::test_recommendations_use_backend_confirmed_facts_without_trusting_llm -q
```

Expected: FAIL because `app.services.recommendations` does not exist.

- [ ] **Step 3: Implement minimal service model, prompt, JSON parsing, and filtering**

Create `backend/app/services/recommendations.py` with:

```python
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.case_status import _fact_lines_from_graph, _ordered_unique, build_case_status
from app.services.cases import safe_case_dir
from app.services.minimax_client import create_message

LlmCreateMessage = Callable[..., Awaitable[str]]


async def generate_case_recommendations(
    *,
    runtime: RuntimePaths,
    case_id: str,
    focus: str = "",
    llm_create_message: LlmCreateMessage = create_message,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")

    status = build_case_status(runtime, case_id)
    known_evidence_ids = _known_evidence_ids(status)
    confirmed_facts = _backend_confirmed_facts(status)
    prompt = _build_prompt(status, focus)
    warnings: list[str] = []
    raw_text = await llm_create_message(prompt, max_tokens=1800, config_dir=runtime.config_dir)
    parsed = _parse_json_object(raw_text, warnings)
    filtered_refs, ref_warnings = _filter_evidence_refs(parsed.get("evidence_refs", []), known_evidence_ids)
    warnings.extend(ref_warnings)

    result = {
        "case_id": case_id,
        "status": "generated",
        "focus": focus,
        "confirmed_facts": confirmed_facts,
        "high_confidence_judgments": _string_list(parsed.get("high_confidence_judgments")),
        "hypotheses": _string_list(parsed.get("hypotheses")),
        "missing_info": _string_list(parsed.get("missing_info")),
        "recommended_tasks": _string_list(parsed.get("recommended_tasks")),
        "recommended_commands": _string_list(parsed.get("recommended_commands")),
        "evidence_refs": filtered_refs,
        "warnings": warnings,
    }
    paths = _persist_recommendation(runtime, case_dir, result)
    result.update(paths)
    append_audit_event(
        case_dir,
        "ai.recommendation.generated",
        {
            "case_id": case_id,
            "json_abs_path": result["json_abs_path"],
            "json_rel_path": result["json_rel_path"],
            "markdown_abs_path": result["markdown_abs_path"],
            "markdown_rel_path": result["markdown_rel_path"],
            "evidence_refs": result["evidence_refs"],
            "warnings": result["warnings"],
        },
    )
    return result
```

The same file must also define helpers:

```python
def _known_evidence_ids(status: dict[str, Any]) -> set[str]:
    refs = {item["evidence_id"] for item in status["recent_evidence"] if item.get("evidence_id")}
    for group in status["task_groups"]:
        for task in group["tasks"]:
            if task.get("related_evidence_id"):
                refs.add(task["related_evidence_id"])
    for command in status["recent_commands"]:
        if command.get("evidence_id"):
            refs.add(command["evidence_id"])
    return refs


def _backend_confirmed_facts(status: dict[str, Any]) -> list[str]:
    graph = {"nodes": [], "edges": []}
    # `build_case_status` does not expose full graph, so fall back to its deterministic progress note lines.
    facts: list[str] = []
    in_facts = False
    for line in status["progress_note_markdown"].splitlines():
        if line.startswith("## 已证实事实"):
            in_facts = True
            continue
        if in_facts and line.startswith("## "):
            break
        if in_facts and line.startswith("- ") and line != "- 暂无":
            facts.append(line[2:])
    return facts


def _build_prompt(status: dict[str, Any], focus: str) -> str:
    payload = {
        "focus": focus,
        "case": status["case"],
        "summary_counts": status["summary_counts"],
        "blockers": status["blockers"],
        "top_recommended_tasks": status["top_recommended_tasks"],
        "recent_evidence": status["recent_evidence"],
        "recent_commands": status["recent_commands"],
        "recent_audits": status["recent_audits"],
        "progress_note_markdown": status["progress_note_markdown"],
    }
    return (
        "你是 TraceUSB 的 Case-aware AI Recommendations advisor。"
        "只返回 JSON object，不要返回 Markdown。"
        "不要输出 confirmed_facts；该字段即使输出也会被后端丢弃。"
        "字段必须包含 high_confidence_judgments, hypotheses, missing_info, "
        "recommended_tasks, recommended_commands, evidence_refs。"
        "所有 evidence_refs 必须来自给定 case context。\n\n"
        + json.dumps(payload, ensure_ascii=False, default=str)
    )
```

If implementation chooses to fetch the full graph separately and call `_fact_lines_from_graph()`, keep the public behavior unchanged and test it.

- [ ] **Step 4: Add parsing, markdown persistence, and path helpers**

In `backend/app/services/recommendations.py`, add:

```python
def _parse_json_object(raw_text: str, warnings: list[str]) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:].strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        warnings.append("LLM returned invalid JSON; advisory fields were left empty.")
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _filter_evidence_refs(values: Any, known_evidence_ids: set[str]) -> tuple[list[str], list[str]]:
    valid: list[str] = []
    invalid: list[str] = []
    for item in _string_list(values):
        if item in known_evidence_ids:
            valid.append(item)
        else:
            invalid.append(item)
    warnings = [f"LLM evidence_ref ignored because it is not in this case: {item}" for item in invalid]
    return _ordered_unique(valid), warnings


def _persist_recommendation(runtime: RuntimePaths, case_dir: Path, result: dict[str, Any]) -> dict[str, str]:
    output_dir = case_dir / "ai" / "recommendations"
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_path = output_dir / f"{timestamp}-recommendations.json"
    markdown_path = output_dir / f"{timestamp}-recommendations.md"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(_render_markdown(result), encoding="utf-8")
    return {
        "json_abs_path": str(json_path.resolve()),
        "json_rel_path": runtime.rel_to_home(json_path).as_posix(),
        "markdown_abs_path": str(markdown_path.resolve()),
        "markdown_rel_path": runtime.rel_to_home(markdown_path).as_posix(),
    }


def _render_markdown(result: dict[str, Any]) -> str:
    return "\n\n".join(
        [
            "# AI 建议 / Case-aware Recommendations",
            f"- case_id: {result['case_id']}",
            f"- focus: {result.get('focus') or '未指定'}",
            _section("已证实事实", result["confirmed_facts"]),
            _section("High Confidence Judgments", result["high_confidence_judgments"]),
            _section("待验证假设", result["hypotheses"]),
            _section("待补充资料", result["missing_info"]),
            _section("Recommended Tasks", result["recommended_tasks"]),
            _section("Recommended Commands", result["recommended_commands"]),
            _section("Evidence Refs", result["evidence_refs"]),
            _section("Warnings", result["warnings"]),
        ]
    ) + "\n"


def _section(title: str, items: list[str]) -> str:
    body = "\n".join(f"- {item}" for item in items) if items else "- 暂无"
    return f"## {title}\n\n{body}"
```

- [ ] **Step 5: Run the targeted test to verify GREEN**

Run:

```powershell
python -m pytest backend/tests/test_recommendations.py::test_recommendations_use_backend_confirmed_facts_without_trusting_llm -q
```

Expected: PASS.

- [ ] **Step 6: Add tests for invalid JSON and artifact/audit persistence**

Append tests:

```python
from app.services.case_read import list_audit_events


def test_recommendations_invalid_json_degrades_without_500(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-invalid")

    async def fake_llm(*_args, **_kwargs) -> str:
        return "not json"

    result = asyncio.run(
        generate_case_recommendations(runtime=runtime, case_id=case_id, llm_create_message=fake_llm)
    )

    assert result["status"] == "generated"
    assert result["confirmed_facts"]
    assert result["high_confidence_judgments"] == []
    assert any("invalid JSON" in warning for warning in result["warnings"])


def test_recommendations_persist_artifacts_and_audit_paths_under_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-audit")

    async def fake_llm(*_args, **_kwargs) -> str:
        return '{"recommended_tasks":["补充客户资料"],"evidence_refs":["EV-20260625-0001"]}'

    result = asyncio.run(
        generate_case_recommendations(runtime=runtime, case_id=case_id, llm_create_message=fake_llm)
    )

    assert result["json_rel_path"].startswith(f"cases/{case_id}/ai/recommendations/")
    assert result["markdown_rel_path"].startswith(f"cases/{case_id}/ai/recommendations/")
    assert result["json_abs_path"].startswith(str(tmp_path.resolve()))
    assert result["markdown_abs_path"].startswith(str(tmp_path.resolve()))
    assert Path(result["json_abs_path"]).is_file()
    assert Path(result["markdown_abs_path"]).is_file()
    audits = list_audit_events(runtime, case_id)
    generated = [item for item in audits if item["action_type"] == "ai.recommendation.generated"]
    assert generated
    assert generated[-1]["details"]["json_rel_path"] == result["json_rel_path"]
```

- [ ] **Step 7: Run all recommendation tests**

Run:

```powershell
python -m pytest backend/tests/test_recommendations.py -q
```

Expected: all tests in that file PASS.

---

### Task 2: API Endpoint

**Files:**
- Modify: `backend/app/api/ai.py`
- Modify: `backend/tests/test_api_p0.py`

- [ ] **Step 1: Write failing API tests**

Append to `backend/tests/test_api_p0.py`:

```python
def test_ai_recommendations_endpoint_returns_service_result(monkeypatch):
    async def fake_recommendations(**kwargs):
        assert kwargs["case_id"] == "CASE-20260625-ai"
        assert kwargs["focus"] == "推进 NAT 后续调查"
        return {
            "case_id": kwargs["case_id"],
            "status": "generated",
            "focus": kwargs["focus"],
            "confirmed_facts": ["EV-1 已作为 Evidence 落盘。"],
            "high_confidence_judgments": ["优先调查 WIN-FIN-023。"],
            "hypotheses": [],
            "missing_info": [],
            "recommended_tasks": ["执行 Windows Quick Triage。"],
            "recommended_commands": ["tasklist /svc"],
            "evidence_refs": ["EV-1"],
            "warnings": [],
            "json_abs_path": "D:/TraceUSB/cases/CASE-20260625-ai/ai/recommendations/a.json",
            "json_rel_path": "cases/CASE-20260625-ai/ai/recommendations/a.json",
            "markdown_abs_path": "D:/TraceUSB/cases/CASE-20260625-ai/ai/recommendations/a.md",
            "markdown_rel_path": "cases/CASE-20260625-ai/ai/recommendations/a.md",
        }

    monkeypatch.setattr("app.api.ai.generate_case_recommendations", fake_recommendations)

    response = TestClient(app).post(
        "/api/ai/recommendations",
        json={"case_id": "CASE-20260625-ai", "focus": "推进 NAT 后续调查"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "generated"
    assert payload["recommended_commands"] == ["tasklist /svc"]
    assert payload["evidence_refs"] == ["EV-1"]


def test_ai_recommendations_endpoint_handles_minimax_not_configured_without_key(monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"

    async def fake_recommendations(**_kwargs):
        raise MiniMaxNotConfigured(f"MiniMax_API_KEY missing: {secret_key}")

    monkeypatch.setattr("app.api.ai.generate_case_recommendations", fake_recommendations)

    response = TestClient(app, raise_server_exceptions=False).post(
        "/api/ai/recommendations",
        json={"case_id": "CASE-20260625-ai"},
    )

    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "minimax_not_configured"
    assert "MiniMax_API_KEY" not in response.text
    assert secret_key not in response.text
```

- [ ] **Step 2: Run API tests to verify RED**

Run:

```powershell
python -m pytest backend/tests/test_api_p0.py::test_ai_recommendations_endpoint_returns_service_result backend/tests/test_api_p0.py::test_ai_recommendations_endpoint_handles_minimax_not_configured_without_key -q
```

Expected: FAIL because `/api/ai/recommendations` does not exist or `generate_case_recommendations` is not imported.

- [ ] **Step 3: Add request model and endpoint**

Modify `backend/app/api/ai.py`:

```python
from app.services.recommendations import generate_case_recommendations


class RecommendationsRequest(BaseModel):
    case_id: str
    focus: str = ""


@router.post("/recommendations")
async def create_ai_recommendations(request: RecommendationsRequest):
    runtime = resolve_runtime_paths()
    try:
        return await generate_case_recommendations(
            runtime=runtime,
            case_id=request.case_id,
            focus=request.focus,
        )
    except MiniMaxNotConfigured as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "minimax_not_configured",
                "message": "MiniMax is not configured. Configure the API key before generating AI Recommendations.",
            },
        ) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, FileExistsError, NotADirectoryError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 4: Run targeted API tests to verify GREEN**

Run:

```powershell
python -m pytest backend/tests/test_api_p0.py::test_ai_recommendations_endpoint_returns_service_result backend/tests/test_api_p0.py::test_ai_recommendations_endpoint_handles_minimax_not_configured_without_key -q
```

Expected: PASS.

---

### Task 3: Frontend AI Recommendations Page

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/AppLayout.tsx`
- Create: `frontend/src/pages/AiRecommendations.tsx`
- Modify: `frontend/src/styles.css`

- [ ] **Step 1: Add API types and client helper**

Modify `frontend/src/api/client.ts`:

```ts
export interface AiRecommendationsRequest {
  case_id: string;
  focus?: string;
}

export interface AiRecommendationsResponse {
  case_id: string;
  status: string;
  focus: string;
  confirmed_facts: string[];
  high_confidence_judgments: string[];
  hypotheses: string[];
  missing_info: string[];
  recommended_tasks: string[];
  recommended_commands: string[];
  evidence_refs: string[];
  warnings: string[];
  json_abs_path: string;
  json_rel_path: string;
  markdown_abs_path: string;
  markdown_rel_path: string;
}

export async function generateAiRecommendations(
  request: AiRecommendationsRequest
): Promise<AiRecommendationsResponse> {
  const response = await fetch("/api/ai/recommendations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request)
  });
  return readJsonOrThrow<AiRecommendationsResponse>(response, "ai recommendations");
}
```

- [ ] **Step 2: Create page component**

Create `frontend/src/pages/AiRecommendations.tsx`:

```tsx
import { useState } from "react";
import { Alert, Button, Col, Empty, Input, List, Row, Space, Tag, Typography } from "antd";
import { BulbOutlined, ReloadOutlined } from "@ant-design/icons";
import { generateAiRecommendations, type AiRecommendationsResponse } from "../api/client";
import { useCaseContext } from "../state/CaseContext";

const { TextArea } = Input;

function AiRecommendations() {
  const { caseId } = useCaseContext();
  const [focus, setFocus] = useState("基于当前 Evidence、Graph、Task 和 Command，给出下一步应急溯源建议。");
  const [result, setResult] = useState<AiRecommendationsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await generateAiRecommendations({ case_id: caseId, focus });
      setResult(payload);
    } catch (currentError) {
      setError(currentError instanceof Error ? currentError.message : "AI recommendations request failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="page-section" id="ai-recommendations">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>AI 建议</Typography.Title>
          <Typography.Text type="secondary">
            Case-aware Recommendations 只读生成 advisory，不自动写入 Graph / Task。
          </Typography.Text>
        </div>
        <Button type="primary" icon={<BulbOutlined />} loading={loading} onClick={() => void run()}>
          生成 AI 建议
        </Button>
      </div>

      <Alert
        type="info"
        showIcon
        message="Confirmed facts are backend deterministic"
        description={`当前 case_id: ${caseId}。已证实事实由后端从 case.db 重建；AI 只生成 judgments、hypotheses、missing info、recommended tasks 和 commands。`}
        className="workbench-alert"
      />

      <div className="panel recommendation-control">
        <Typography.Text strong>Focus</Typography.Text>
        <TextArea value={focus} onChange={(event) => setFocus(event.target.value)} rows={3} />
        <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void run()}>
          刷新 Recommendations
        </Button>
      </div>

      {error && <Alert type="warning" showIcon message="AI 建议生成失败" description={error} className="workbench-alert" />}

      {result ? <RecommendationResult result={result} /> : (
        <div className="panel"><Empty description="尚未生成 AI Recommendations。" /></div>
      )}
    </section>
  );
}

function RecommendationResult({ result }: { result: AiRecommendationsResponse }) {
  return (
    <Space direction="vertical" size={16} className="full-width">
      <div className="panel">
        <Space wrap>
          <Tag color="blue">{result.status}</Tag>
          <Tag>{result.case_id}</Tag>
          <Tag>{result.json_rel_path}</Tag>
          <Tag>{result.markdown_rel_path}</Tag>
        </Space>
      </div>
      <Row gutter={[16, 16]}>
        <RecommendationList title="已证实事实" tone="green" items={result.confirmed_facts} />
        <RecommendationList title="High Confidence Judgments" tone="blue" items={result.high_confidence_judgments} />
        <RecommendationList title="待验证假设" tone="gold" items={result.hypotheses} />
        <RecommendationList title="待补充资料" tone="orange" items={result.missing_info} />
        <RecommendationList title="Recommended Tasks" tone="purple" items={result.recommended_tasks} />
        <RecommendationList title="Recommended Commands" tone="red" items={result.recommended_commands} code />
        <RecommendationList title="Evidence Refs" tone="cyan" items={result.evidence_refs} tags />
        <RecommendationList title="Warnings" tone="default" items={result.warnings} />
      </Row>
    </Space>
  );
}

function RecommendationList({
  title,
  items,
  tone,
  code = false,
  tags = false
}: {
  title: string;
  items: string[];
  tone: string;
  code?: boolean;
  tags?: boolean;
}) {
  return (
    <Col xs={24} xl={12}>
      <div className="panel recommendation-panel">
        <div className="panel-heading">
          <Typography.Title level={5}>{title}</Typography.Title>
          <Tag color={tone}>{items.length}</Tag>
        </div>
        {tags ? (
          <Space wrap>{items.map((item) => <Tag color="blue" key={item}>{item}</Tag>)}</Space>
        ) : (
          <List
            size="small"
            dataSource={items}
            locale={{ emptyText: "暂无" }}
            renderItem={(item) => (
              <List.Item>
                <Typography.Text code={code} className={code ? "command-text-block" : undefined}>{item}</Typography.Text>
              </List.Item>
            )}
          />
        )}
      </div>
    </Col>
  );
}

export default AiRecommendations;
```

- [ ] **Step 3: Wire page and navigation**

Modify `frontend/src/App.tsx` to import and render `<AiRecommendations />` before `<AiProgress />`.

Modify `frontend/src/components/AppLayout.tsx`:

```tsx
import { BulbOutlined } from "@ant-design/icons";
```

Add nav item:

```tsx
{ key: "ai-recommendations", icon: <BulbOutlined />, label: "AI 建议" },
```

- [ ] **Step 4: Add focused CSS helpers**

Append to `frontend/src/styles.css`:

```css
.recommendation-control {
  display: grid;
  gap: 10px;
  margin-bottom: 16px;
}

.recommendation-panel {
  height: 100%;
}
```

- [ ] **Step 5: Build frontend**

Run:

```powershell
npm run build
```

from `frontend/`.

Expected: build exits 0.

---

### Task 4: Portable Smoke and Design Docs

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `docs/design/09_AI_ORCHESTRATOR.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/13_MVP_SCOPE.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`

- [ ] **Step 1: Update portable fake MiniMax order**

In `scripts/smoke_portable.py`, change `TRACEUSB_FAKE_MINIMAX_RESPONSES` to put recommendations first, then Direct Command Loop responses:

```python
os.environ["TRACEUSB_FAKE_MINIMAX_RESPONSES"] = json.dumps(
    [
        {
            "high_confidence_judgments": ["Portable smoke recommends continuing host triage."],
            "hypotheses": ["WIN-FIN-023 requires deeper persistence review."],
            "missing_info": ["Need startup items and scheduled tasks."],
            "recommended_tasks": ["Run Windows Quick Triage."],
            "recommended_commands": ["tasklist /svc"],
            "evidence_refs": ["EV-20260625-0001"],
        },
        {
            "action": "run_command",
            "command_text": "echo TraceUSB agent loop smoke",
            "shell_type": "cmd",
            "reason": "portable smoke deterministic command",
        },
        {
            "action": "stop",
            "summary": "Portable smoke Agent Loop completed.",
            "next_steps": ["Review smoke Evidence ID."],
        },
    ],
    ensure_ascii=False,
)
```

- [ ] **Step 2: Add recommendations smoke call before direct command loop**

In `scripts/smoke_portable.py`, after `nat_trace_after_import_body` and before `/api/ai/direct-command-loop`, call:

```python
recommendations_status, _, recommendations_body = request(
    "POST",
    f"{BASE_URL}/api/ai/recommendations",
    {
        "case_id": args.case_id,
        "focus": "Portable smoke recommendations",
    },
)
```

Parse and add checks:

```python
recommendations = json.loads(recommendations_body.decode("utf-8"))
```

```python
"recommendations_status": recommendations_status,
"recommendations_result_status": recommendations["status"],
"recommendations_confirmed_facts_count": len(recommendations["confirmed_facts"]),
"recommendations_artifact_rel_path": recommendations["json_rel_path"],
"recommendations_evidence_refs": len(recommendations["evidence_refs"]),
```

Include `recommendations_status != 200` in the HTTP failure block and include these semantic failures:

```python
or recommendations["status"] != "generated"
or len(recommendations["confirmed_facts"]) < 1
or not recommendations["json_rel_path"].startswith(f"cases/{args.case_id}/ai/recommendations/")
```

- [ ] **Step 3: Update endpoint docs**

Add `POST /api/ai/recommendations` to `docs/design/20_P0_FASTAPI_ENDPOINTS.md` with:

- request fields: `case_id`, optional `focus`
- response fields: deterministic `confirmed_facts`, AI `high_confidence_judgments`, `hypotheses`, `missing_info`, `recommended_tasks`, `recommended_commands`, filtered `evidence_refs`, `warnings`, artifact paths
- constraints: no API key leakage, no auto Graph/Task writes, invalid JSON degrades, evidence_refs whitelist

- [ ] **Step 4: Update AI/UI/MVP/packaging docs**

Update docs with concise P0 current implementation notes:

- `09_AI_ORCHESTRATOR.md`: Case-aware Recommendations are single-call advisory and persisted under case workspace.
- `10_UI_WORKFLOW.md`: AI 建议 page now generates and displays structured recommendations.
- `13_MVP_SCOPE.md`: Mark AI 下一步建议 P0 subset implemented with read-only advisory boundary.
- `21_PORTABLE_PACKAGING.md`: Smoke now covers AI Recommendations before Direct Command Loop because fake MiniMax sequence is shared.

---

### Task 5: Full Verification

**Files:**
- No new files unless verification reveals fixes.

- [ ] **Step 1: Run backend tests**

Run:

```powershell
python -m pytest backend/tests -q
```

Expected: all tests pass.

- [ ] **Step 2: Build frontend**

Run from `frontend/`:

```powershell
npm run build
```

Expected: exit 0. Vite large chunk warnings are acceptable if no errors.

- [ ] **Step 3: Build portable package**

Run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_portable.ps1 -Clean -CreateVenvRuntime
```

Expected: exit 0 and `dist\TraceUSB-portable` exists.

- [ ] **Step 4: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable
```

Expected: exit 0 and output includes:

- `recommendations_status=200`
- `recommendations_result_status=generated`
- `recommendations_confirmed_facts_count=` with value >= 1
- `agent_loop_status=200`
- `agent_loop_result_status=stopped`
- `quick_triage_status=200`

## Self-Review Checklist

- Spec coverage: A. Case-aware AI Recommendations implemented as read-only advisory.
- Traceability: `confirmed_facts` backend-only; LLM evidence refs whitelist-filtered.
- Portable path coverage: JSON and Markdown artifacts store abs + rel path under `TRACEUSB_HOME`.
- Safety boundary: no command restrictions, no default redaction, no key leakage.
- Scope control: no automatic Graph/Task writes in this slice.
- Testing: backend service tests, API tests, frontend build, portable smoke.
