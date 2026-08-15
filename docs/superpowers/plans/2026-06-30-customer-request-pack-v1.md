# Customer Request / Interview Pack v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a deterministic Customer Request Pack generator that turns current blockers and waiting tasks into Markdown + JSON artifacts for customer follow-up.

**Architecture:** Add a focused backend `request_pack` service that composes existing Case Status / Task / Graph reads, renders advisory request items, and saves artifacts under `cases/<case_id>/reports/request-packs/` with audit. Expose `POST /api/cases/{case_id}/reports/request-pack`, add a compact Investigation Notebook panel, extend portable smoke, and document the slice.

**Tech Stack:** Python/FastAPI, existing SQLite case services, React/Vite/TypeScript/Ant Design, existing portable smoke harness.

---

## File Structure

Create:

* `backend/app/services/request_pack.py` - deterministic request pack builder and artifact saver.
* `backend/tests/test_request_pack.py` - service and API tests.

Modify:

* `backend/app/api/reports.py` - add `POST /request-pack`.
* `backend/tests/test_smoke_portable_helpers.py` - source contract test for smoke keys.
* `frontend/src/api/client.ts` - request pack types and API client.
* `frontend/src/pages/InvestigationNotebook.tsx` - request pack panel/action.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - source contract tests.
* `scripts/smoke_portable.py` - portable request pack smoke.
* `docs/design/05_TASK_SCHEDULER.md` - blocker recovery request pack note.
* `docs/design/09_AI_ORCHESTRATOR.md` - customer request pack as deterministic context artifact.
* `docs/design/10_UI_WORKFLOW.md` - Notebook request pack workflow.
* `docs/design/11_REPORT_GENERATOR.md` - request pack artifact type.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - request pack scenario and smoke keys.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - endpoint contract.
* `docs/design/22_P0_STATUS_MATRIX.md` - verification evidence after tests/smoke pass.

Repo note: this workspace is not a git repository, so commit steps are intentionally omitted.

---

### Task 1: Backend Request Pack Service

**Files:**

* Create: `backend/tests/test_request_pack.py`
* Create: `backend/app/services/request_pack.py`

- [ ] **Step 1: Write failing service tests**

Create `backend/tests/test_request_pack.py` with tests that seed a case, create blocking tasks, and assert deterministic request pack semantics:

```python
from copy import deepcopy
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.case_read import list_audit_events, list_commands, list_tasks, read_graph
from app.services.cases import create_case_workspace
from app.services.request_pack import (
    build_customer_request_pack,
    save_customer_request_pack_artifact,
)
from app.services.tasks import create_task


def _seed_request_pack_case(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-REQUEST",
        "Request Pack Case",
        "Synthetic Lab",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "补充或确认 NAT Trace 所需证据",
        status="waiting_customer",
        priority=90,
        blocker_reason=(
            "NAT Trace 得到多个 downstream host candidates，需要客户补充 DHCP、"
            "路由器会话明细或候选主机取证结果。"
        ),
        source="nat_trace",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "等待客户授权执行 Windows Quick Triage",
        status="waiting_authorization",
        priority=70,
        blocker_reason="需要客户授权在 WIN-FIN-023 上执行 Windows Quick Triage。",
        source="manual",
    )
    create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "Review firewall Evidence and continue investigation",
        status="ready",
        priority=50,
        source="manual",
    )
    return runtime, workspace


def test_build_customer_request_pack_extracts_advisory_items_from_blockers(tmp_path):
    runtime, workspace = _seed_request_pack_case(tmp_path)

    payload = build_customer_request_pack(runtime, workspace.case_id)

    assert payload["schema_version"] == "traceusb.customer_request_pack.v1"
    assert payload["case_id"] == workspace.case_id
    assert payload["summary_counts"]["tasks"] == 3
    assert len(payload["items"]) == 2
    assert [item["item_id"] for item in payload["items"]] == ["REQ-001", "REQ-002"]
    assert payload["items"][0]["category"] == "nat_trace"
    assert "请" in payload["items"][0]["question"]
    assert payload["items"][0]["source_ref"].startswith("TASK-")
    assert payload["items"][0]["advisory"] is True
    assert payload["items"][0]["confirmed_fact"] is False
    assert payload["items"][1]["category"] == "authorization"
    assert all(item["source_ref"] for item in payload["items"])
    assert payload["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
        "writes_graph": False,
        "writes_tasks": False,
        "creates_confirmed_fact": False,
    }


def test_build_customer_request_pack_handles_case_without_blockers(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260630-REQUEST-EMPTY",
        "Request Empty",
        "Synthetic Lab",
    )

    payload = build_customer_request_pack(runtime, workspace.case_id)

    assert payload["items"] == []
    assert payload["warnings"] == ["当前没有需要客户补充的 blocker。"]


def test_save_customer_request_pack_writes_markdown_json_audit_and_no_graph_task_side_effect(
    tmp_path,
):
    runtime, workspace = _seed_request_pack_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    commands_before = deepcopy(list_commands(runtime, workspace.case_id))

    result = save_customer_request_pack_artifact(runtime, workspace.case_id)

    assert result["case_id"] == workspace.case_id
    assert result["markdown"].startswith("# 客户询问清单 / Customer Request Pack")
    assert result["pack"]["items"]
    assert result["md_rel_path"].startswith(
        f"cases/{workspace.case_id}/reports/request-packs/"
    )
    assert result["json_rel_path"].startswith(
        f"cases/{workspace.case_id}/reports/request-packs/"
    )
    assert Path(result["md_abs_path"]).read_text(encoding="utf-8") == result["markdown"]
    assert Path(result["json_abs_path"]).is_file()
    assert len(result["md_sha256"]) == 64
    assert len(result["json_sha256"]) == 64
    assert result["audit"]["action_type"] == "report.request_pack.saved"

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    audits = list_audit_events(runtime, workspace.case_id)
    saved = [event for event in audits if event["action_type"] == "report.request_pack.saved"]
    assert len(saved) == 1
    assert saved[0]["details"]["md_rel_path"] == result["md_rel_path"]
    assert saved[0]["details"]["json_rel_path"] == result["json_rel_path"]


def test_customer_request_pack_does_not_expose_minimax_secret(tmp_path, monkeypatch):
    secret = "request-pack-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime, workspace = _seed_request_pack_case(tmp_path)

    result = save_customer_request_pack_artifact(runtime, workspace.case_id)

    combined = (
        result["markdown"]
        + Path(result["json_abs_path"]).read_text(encoding="utf-8")
        + str(result)
    )
    assert "MiniMax_API_KEY" not in combined
    assert secret not in combined
```

- [ ] **Step 2: Run service tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_request_pack.py -q
Pop-Location
```

Expected: fail with `ModuleNotFoundError: No module named 'app.services.request_pack'`.

- [ ] **Step 3: Implement `backend/app/services/request_pack.py`**

Create a focused service with these public functions:

```python
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.case_read import list_tasks, read_graph
from app.services.case_status import build_case_status
from app.services.cases import safe_case_dir

SCHEMA_VERSION = "traceusb.customer_request_pack.v1"
BLOCKING_STATUSES = {"waiting_customer", "waiting_authorization", "blocked"}


def build_customer_request_pack(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_status = build_case_status(runtime, case_id)
    tasks = list_tasks(runtime, case_id)
    graph = read_graph(runtime, case_id)
    generated_at = datetime.now(timezone.utc).isoformat()
    items = _build_items(case_status, tasks, graph)
    warnings = [] if items else ["当前没有需要客户补充的 blocker。"]
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "generated_at": generated_at,
        "case": case_status["case"],
        "summary_counts": case_status["summary_counts"],
        "items": items,
        "operator_note": (
            "当前没有需要客户补充的 blocker。请继续 Review Evidence、Task 和 Command 输出。"
            if not items
            else "请将客户回复通过 Log Import / Browser Upload / Paste 导入为 Evidence。"
        ),
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
            "writes_graph": False,
            "writes_tasks": False,
            "creates_confirmed_fact": False,
        },
        "warnings": warnings,
    }


def save_customer_request_pack_artifact(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    pack = build_customer_request_pack(runtime, case_id)
    markdown = render_customer_request_pack_markdown(pack)
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")
    output_dir = case_dir / "reports" / "request-packs"
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = uuid4().hex[:8]
    md_path = output_dir / f"customer-request-pack-{timestamp}-{suffix}.md"
    json_path = output_dir / f"customer-request-pack-{timestamp}-{suffix}.json"
    md_path.write_text(markdown, encoding="utf-8")
    json_path.write_text(
        json.dumps(pack, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    md_sha = _sha256_file(md_path)
    json_sha = _sha256_file(json_path)
    md_abs = str(md_path.resolve())
    json_abs = str(json_path.resolve())
    md_rel = runtime.rel_to_home(md_path).as_posix()
    json_rel = runtime.rel_to_home(json_path).as_posix()
    audit_id = append_audit_event(
        case_dir,
        "report.request_pack.saved",
        {
            "case_id": case_id,
            "md_abs_path": md_abs,
            "md_rel_path": md_rel,
            "md_sha256": md_sha,
            "json_abs_path": json_abs,
            "json_rel_path": json_rel,
            "json_sha256": json_sha,
            "item_count": len(pack["items"]),
            "source": "deterministic_customer_request_pack",
        },
    )
    saved_pack = {
        **pack,
        "side_effects": {
            **pack["side_effects"],
            "writes_files": True,
            "writes_audit": True,
        },
    }
    return {
        "case_id": case_id,
        "markdown": markdown,
        "pack": saved_pack,
        "md_abs_path": md_abs,
        "md_rel_path": md_rel,
        "md_sha256": md_sha,
        "json_abs_path": json_abs,
        "json_rel_path": json_rel,
        "json_sha256": json_sha,
        "audit": {
            "action_type": "report.request_pack.saved",
            "audit_id": audit_id,
        },
    }
```

Add helper functions in the same file:

```python
def _build_items(
    case_status: dict[str, Any],
    tasks: list[dict[str, Any]],
    graph: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    task_by_id = {task["task_id"]: task for task in tasks if task.get("task_id")}
    raw_items: list[dict[str, Any]] = []
    for blocker in case_status.get("blockers", []):
        task = task_by_id.get(blocker.get("task_id", ""))
        raw_items.append(_item_from_blocker(blocker, task))
    for task in tasks:
        if task.get("status") in BLOCKING_STATUSES and not any(
            item.get("task_id") == task.get("task_id") for item in raw_items
        ):
            raw_items.append(_item_from_task(task))
    for node in graph.get("nodes", []):
        if node.get("node_type") == "QuestionNode" and node.get("status") == "waiting_customer":
            raw_items.append(_item_from_question_node(node))
    deduped = _dedupe_items(raw_items)
    ordered = sorted(deduped, key=lambda item: (-int(item["priority"]), item["category"], item["source_ref"]))
    return [{**item, "item_id": f"REQ-{index:03d}"} for index, item in enumerate(ordered, start=1)]


def _item_from_blocker(blocker: dict[str, Any], task: dict[str, Any] | None) -> dict[str, Any]:
    message = str(blocker.get("message") or blocker.get("title") or "需要客户补充资料。")
    category = _classify(message, blocker.get("severity"), task)
    task_id = str(blocker.get("task_id") or "")
    return _base_item(
        category=category,
        priority=int(task.get("priority") or _default_priority(category)) if task else _default_priority(category),
        question=_question_for(category, message),
        why_needed=_why_for(category, message),
        source_type=str(blocker.get("type") or "task_blocker"),
        source_ref=task_id or str(blocker.get("title") or category),
        task_id=task_id,
        evidence_ids=blocker.get("evidence_ids") or [],
    )


def _item_from_task(task: dict[str, Any]) -> dict[str, Any]:
    message = str(task.get("blocker_reason") or task.get("title") or "需要客户补充资料。")
    category = _classify(message, task.get("status"), task)
    return _base_item(
        category=category,
        priority=int(task.get("priority") or _default_priority(category)),
        question=_question_for(category, message),
        why_needed=_why_for(category, message),
        source_type="task_blocker",
        source_ref=str(task.get("task_id") or category),
        task_id=str(task.get("task_id") or ""),
        evidence_ids=[task.get("related_evidence_id")] if task.get("related_evidence_id") else [],
    )


def _item_from_question_node(node: dict[str, Any]) -> dict[str, Any]:
    properties = node.get("properties") if isinstance(node.get("properties"), dict) else {}
    evidence_ids = properties.get("evidence_ids") if isinstance(properties.get("evidence_ids"), list) else []
    label = str(node.get("label") or "需要客户补充资料。")
    category = _classify(label, node.get("status"), None)
    return _base_item(
        category=category,
        priority=_default_priority(category),
        question=_question_for(category, label),
        why_needed=_why_for(category, label),
        source_type="question_node",
        source_ref=str(node.get("node_id") or label),
        task_id="",
        evidence_ids=evidence_ids,
    )


def _base_item(
    *,
    category: str,
    priority: int,
    question: str,
    why_needed: str,
    source_type: str,
    source_ref: str,
    task_id: str,
    evidence_ids: list[Any],
) -> dict[str, Any]:
    return {
        "item_id": "",
        "category": category,
        "priority": priority,
        "question": question,
        "why_needed": why_needed,
        "source_type": source_type,
        "source_ref": source_ref,
        "task_id": task_id,
        "evidence_ids": _ordered_unique(str(item) for item in evidence_ids if item),
        "advisory": True,
        "confirmed_fact": False,
    }
```

And rendering/utility helpers:

```python
def render_customer_request_pack_markdown(pack: dict[str, Any]) -> str:
    case = pack["case"]
    counts = pack["summary_counts"]
    lines = [
        "# 客户询问清单 / Customer Request Pack",
        "",
        "## Case Summary",
        "",
        f"- Case ID: `{_inline(pack['case_id'])}`",
        f"- Case Name: {_inline(case.get('name') or '未填写')}",
        f"- Customer: {_inline(case.get('customer_name') or '未填写')}",
        f"- Generated At UTC: `{_inline(pack['generated_at'])}`",
        (
            f"- Current Records: {counts.get('evidence', 0)} Evidence, "
            f"{counts.get('tasks', 0)} Tasks, {counts.get('commands', 0)} Commands, "
            f"{counts.get('blockers', 0)} Blockers"
        ),
        "",
        "## Request Items",
        "",
    ]
    if pack["items"]:
        for item in pack["items"]:
            evidence = ", ".join(item["evidence_ids"]) if item["evidence_ids"] else "none"
            lines.extend(
                [
                    f"### {item['item_id']} {item['category']}",
                    "",
                    f"- Priority: {item['priority']}",
                    f"- Question: {_inline(item['question'])}",
                    f"- Why Needed: {_inline(item['why_needed'])}",
                    f"- Source: `{_inline(item['source_type'])}` / `{_inline(item['source_ref'])}`",
                    f"- Task ID: `{_inline(item['task_id'] or 'none')}`",
                    f"- Evidence IDs: `{_inline(evidence)}`",
                    "- Advisory: true; Confirmed Fact: false",
                    "",
                ]
            )
    else:
        lines.extend(["- 当前没有需要客户补充的 blocker。", ""])
    lines.extend(
        [
            "## Context for Customer",
            "",
            "以下问题用于补齐当前调查证据缺口，便于 TraceUSB 继续恢复 blocker task 和证据链分析。",
            "",
            "## How to Respond",
            "",
            "- 请提供相关日志、截图、资产信息或授权确认。",
            "- 客户回复后，请通过 Log Import / Browser Upload / Paste 导入为 Evidence。",
            "- 该 Request Pack 是 advisory，不会写 Graph / Task / confirmed fact。",
            "",
            "## Traceability",
            "",
            "| Item ID | Source Type | Source Ref | Task ID | Evidence IDs |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    if pack["items"]:
        for item in pack["items"]:
            lines.append(
                "| "
                f"{_cell(item['item_id'])} | "
                f"{_cell(item['source_type'])} | "
                f"{_cell(item['source_ref'])} | "
                f"{_cell(item['task_id'])} | "
                f"{_cell(', '.join(item['evidence_ids']) or 'none')} |"
            )
    else:
        lines.append("| none | none | none | none | none |")
    lines.extend(["", "<!-- end-of-customer-request-pack -->", ""])
    return "\n".join(lines)


def _classify(message: str, severity: Any, task: dict[str, Any] | None) -> str:
    haystack = " ".join(
        str(value or "")
        for value in (message, severity, task.get("title") if task else "", task.get("source") if task else "")
    ).lower()
    if any(token in haystack for token in ("nat trace", "downstream", "router_nat", "dhcp", "firewall_log", "候选", "路由器")):
        return "nat_trace"
    if "authorization" in haystack or "授权" in haystack:
        return "authorization"
    if any(token in haystack for token in ("missing", "缺少", "日志", "evidence")):
        return "missing_evidence"
    if any(token in haystack for token in ("triage", "主机", "host")):
        return "host_triage"
    return "customer_info"


def _question_for(category: str, message: str) -> str:
    text = _inline(message)
    if category == "authorization":
        return f"请客户确认授权事项：{text}"
    if category == "nat_trace":
        return f"请客户补充或确认 NAT Trace 所需资料：{text}"
    if category == "missing_evidence":
        return f"请客户提供缺失证据或日志：{text}"
    if category == "host_triage":
        return f"请客户确认主机取证条件或补充主机资料：{text}"
    return f"请客户确认或补充资料：{text}"


def _why_for(category: str, message: str) -> str:
    if category == "nat_trace":
        return "当前证据不足以确认唯一 downstream host，需要客户补充资料后恢复 NAT Trace。"
    if category == "authorization":
        return "当前任务需要客户授权后才能继续推进。"
    if category == "missing_evidence":
        return "当前调查缺少必要 Evidence，无法继续形成可追溯判断。"
    if category == "host_triage":
        return "当前需要主机侧资料或取证条件来验证后续假设。"
    return f"当前 blocker 需要客户补充信息：{_inline(message)}"


def _default_priority(category: str) -> int:
    return {
        "nat_trace": 90,
        "authorization": 80,
        "missing_evidence": 75,
        "host_triage": 70,
        "customer_info": 60,
    }.get(category, 50)


def _dedupe_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        key = (item["category"], item["source_ref"], item["question"].lower())
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _cell(value: Any) -> str:
    return _inline(value).replace("|", "\\|")


def _inline(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\r", " ").replace("\n", " ").strip()


def _ordered_unique(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result
```

- [ ] **Step 4: Run service tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_request_pack.py -q
Pop-Location
```

Expected: service tests pass.

---

### Task 2: Request Pack API Route

**Files:**

* Modify: `backend/tests/test_request_pack.py`
* Modify: `backend/app/api/reports.py`

- [ ] **Step 1: Add failing API tests**

Append to `backend/tests/test_request_pack.py`:

```python
from fastapi.testclient import TestClient

from app.main import app


def test_request_pack_api_returns_artifacts_and_does_not_expose_secret(tmp_path, monkeypatch):
    secret = "request-pack-api-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime, workspace = _seed_request_pack_case(tmp_path)
    client = TestClient(app)

    response = client.post(f"/api/cases/{workspace.case_id}/reports/request-pack")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["pack"]["items"]
    assert payload["pack"]["items"][0]["advisory"] is True
    assert payload["pack"]["items"][0]["confirmed_fact"] is False
    assert payload["md_rel_path"].startswith(
        f"cases/{workspace.case_id}/reports/request-packs/"
    )
    assert payload["json_rel_path"].startswith(
        f"cases/{workspace.case_id}/reports/request-packs/"
    )
    assert payload["audit"]["action_type"] == "report.request_pack.saved"
    assert "MiniMax_API_KEY" not in response.text
    assert secret not in response.text


def test_request_pack_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post(
        "/api/cases/CASE-20260630-REQUEST-MISSING/reports/request-pack"
    )

    assert response.status_code == 404
```

- [ ] **Step 2: Run API tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_request_pack.py -q
Pop-Location
```

Expected: route test fails with 404 because `/reports/request-pack` does not exist.

- [ ] **Step 3: Add API route**

In `backend/app/api/reports.py`, import:

```python
from app.services.request_pack import save_customer_request_pack_artifact
```

Add route:

```python
@router.post("/request-pack")
def save_case_customer_request_pack(case_id: str):
    try:
        return save_customer_request_pack_artifact(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 4: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_request_pack.py tests/test_reports.py tests/test_api_p0.py -q
Pop-Location
```

Expected: pass with only existing warning if warning appears.

---

### Task 3: Frontend API and Investigation Notebook Panel

**Files:**

* Modify: `frontend/src/api/client.ts`
* Modify: `frontend/src/pages/InvestigationNotebook.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Append to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes Customer Request Pack contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface CustomerRequestPackItem/);
  assert.match(source, /confirmed_fact:\s*boolean/);
  assert.match(source, /export interface CustomerRequestPackResponse/);
  assert.match(source, /export async function saveCustomerRequestPack/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/reports\/request-pack/);
});

test("InvestigationNotebook renders Customer Request Pack panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");

  assert.match(source, /saveCustomerRequestPack/);
  assert.match(source, /Customer Request Pack/);
  assert.match(source, /生成客户询问清单/);
  assert.match(source, /advisory/);
  assert.match(source, /不会写 Graph \/ Task \/ confirmed fact/);
  assert.match(source, /客户回复后/);
  assert.match(source, /requestPackResult/);
});
```

- [ ] **Step 2: Run UI-state tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fail because client/page changes are missing.

- [ ] **Step 3: Add client types and API function**

In `frontend/src/api/client.ts`, add near report response interfaces:

```typescript
export interface CustomerRequestPackItem {
  item_id: string;
  category: string;
  priority: number;
  question: string;
  why_needed: string;
  source_type: string;
  source_ref: string;
  task_id: string;
  evidence_ids: string[];
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface CustomerRequestPackResponse {
  case_id: string;
  markdown: string;
  pack: {
    schema_version: string;
    case_id: string;
    generated_at: string;
    summary_counts: CaseStatusCounts;
    items: CustomerRequestPackItem[];
    operator_note: string;
    side_effects: Record<string, boolean>;
    warnings: string[];
  };
  md_abs_path: string;
  md_rel_path: string;
  md_sha256: string;
  json_abs_path: string;
  json_rel_path: string;
  json_sha256: string;
  audit: {
    action_type: string;
    audit_id: string;
  };
}
```

Add near report artifact functions:

```typescript
export async function saveCustomerRequestPack(
  caseId: string
): Promise<CustomerRequestPackResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/reports/request-pack`,
    { method: "POST" }
  );
  return readJsonOrThrow<CustomerRequestPackResponse>(response, "customer request pack");
}
```

- [ ] **Step 4: Add Notebook panel**

In `frontend/src/pages/InvestigationNotebook.tsx`, import `saveCustomerRequestPack` and `type CustomerRequestPackResponse`.

Add state inside `NotebookBody`:

```tsx
const [requestPackSaving, setRequestPackSaving] = useState(false);
const [requestPackResult, setRequestPackResult] =
  useState<CustomerRequestPackResponse | null>(null);

const generateRequestPack = async () => {
  setRequestPackSaving(true);
  try {
    const payload = await saveCustomerRequestPack(notebook.case_id);
    setRequestPackResult(payload);
    message.success("Customer Request Pack 已生成");
  } catch (error) {
    message.error(error instanceof Error ? error.message : "Customer Request Pack 生成失败");
  } finally {
    setRequestPackSaving(false);
  }
};
```

Render after the Current State / Recent AI Context row:

```tsx
<CustomerRequestPackPanel
  blockerCount={counts.blockers}
  loading={requestPackSaving}
  result={requestPackResult}
  onGenerate={() => void generateRequestPack()}
/>
```

Add component:

```tsx
function CustomerRequestPackPanel({
  blockerCount,
  loading,
  result,
  onGenerate
}: {
  blockerCount: number;
  loading: boolean;
  result: CustomerRequestPackResponse | null;
  onGenerate: () => void;
}) {
  const preview = result?.markdown.split("\n").slice(0, 18).join("\n") ?? "";
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Customer Request Pack</Typography.Title>
        <Tag color={blockerCount > 0 ? "orange" : "green"}>{blockerCount} blockers</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message="Request Pack 是 advisory"
        description="用于向客户索取缺失资料；不会写 Graph / Task / confirmed fact。客户回复后，请通过 Log Import / Browser Upload / Paste 导入为 Evidence。"
      />
      <Button type="primary" loading={loading} onClick={onGenerate}>
        生成客户询问清单
      </Button>
      {result && (
        <Space direction="vertical" size={8} className="full-width">
          <Space wrap>
            <Tag color="blue">{result.pack.items.length} items</Tag>
            <Tag>{result.audit.action_type}</Tag>
          </Space>
          <Typography.Text copyable className="path-text">
            Markdown: {result.md_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            JSON: {result.json_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            SHA256: {result.md_sha256}
          </Typography.Text>
          <pre className="artifact-content">{preview}</pre>
        </Space>
      )}
    </div>
  );
}
```

- [ ] **Step 5: Run frontend tests and build**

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
* Modify: design docs listed in File Structure.

- [ ] **Step 1: Add failing smoke helper source test**

Append to `backend/tests/test_smoke_portable_helpers.py`:

```python
def test_smoke_portable_exposes_customer_request_pack_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "request_pack_status",
        "request_pack_md_exists",
        "request_pack_json_exists",
        "request_pack_has_blocker_item",
        "request_pack_items_have_source_ref",
        "request_pack_audit_present",
        "request_pack_no_llm_call",
        "request_pack_advisory_not_confirmed",
        "request_pack_no_graph_task_side_effect",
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

Expected: fail because request pack smoke keys are missing.

- [ ] **Step 3: Extend `scripts/smoke_portable.py`**

Add request pack calls after the case has current blockers and before cleanup:

```python
request_pack_pre_graph_status, _, request_pack_pre_graph_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
)
request_pack_pre_tasks_status, _, request_pack_pre_tasks_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
)
request_pack_pre_commands_status, _, request_pack_pre_commands_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
)
request_pack_status, _, request_pack_body = request(
    "POST", f"{BASE_URL}/api/cases/{args.case_id}/reports/request-pack"
)
request_pack_post_graph_status, _, request_pack_post_graph_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
)
request_pack_post_tasks_status, _, request_pack_post_tasks_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
)
request_pack_post_commands_status, _, request_pack_post_commands_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
)
```

Parse:

```python
request_pack_payload = json.loads(request_pack_body.decode("utf-8"))
request_pack_pre_graph = json.loads(request_pack_pre_graph_body.decode("utf-8"))
request_pack_pre_tasks = json.loads(request_pack_pre_tasks_body.decode("utf-8"))
request_pack_pre_commands = json.loads(request_pack_pre_commands_body.decode("utf-8"))
request_pack_post_graph = json.loads(request_pack_post_graph_body.decode("utf-8"))
request_pack_post_tasks = json.loads(request_pack_post_tasks_body.decode("utf-8"))
request_pack_post_commands = json.loads(request_pack_post_commands_body.decode("utf-8"))
```

Compute checks:

```python
request_pack_items = request_pack_payload.get("pack", {}).get("items", [])
request_pack_md_path = home / request_pack_payload.get("md_rel_path", "")
request_pack_json_path = home / request_pack_payload.get("json_rel_path", "")
request_pack_md_exists = request_pack_md_path.is_file()
request_pack_json_exists = request_pack_json_path.is_file()
request_pack_has_blocker_item = bool(request_pack_items)
request_pack_items_have_source_ref = bool(request_pack_items) and all(
    item.get("source_ref") for item in request_pack_items
)
request_pack_audit_present = any(
    event.get("action_type") == "report.request_pack.saved"
    for event in json.loads(request("GET", f"{BASE_URL}/api/cases/{args.case_id}/audit")[2].decode("utf-8"))
)
request_pack_no_llm_call = (
    request_pack_payload.get("pack", {}).get("side_effects", {}).get("calls_llm") is False
)
request_pack_advisory_not_confirmed = bool(request_pack_items) and all(
    item.get("advisory") is True and item.get("confirmed_fact") is False
    for item in request_pack_items
)
request_pack_no_graph_task_side_effect = (
    request_pack_pre_graph_status == 200
    and request_pack_pre_tasks_status == 200
    and request_pack_pre_commands_status == 200
    and request_pack_post_graph_status == 200
    and request_pack_post_tasks_status == 200
    and request_pack_post_commands_status == 200
    and request_pack_pre_graph == request_pack_post_graph
    and request_pack_pre_tasks == request_pack_post_tasks
    and request_pack_pre_commands == request_pack_post_commands
)
```

Add the keys to `checks` and failure gates, following the existing pattern.

- [ ] **Step 4: Update docs**

Add concise sections:

* `05_TASK_SCHEDULER.md`: request pack converts current blockers/waiting tasks into customer questions, without changing task state.
* `09_AI_ORCHESTRATOR.md`: request pack JSON is deterministic context for later AI/RAG recovery, not an LLM output.
* `10_UI_WORKFLOW.md`: Notebook panel and advisory semantics.
* `11_REPORT_GENERATOR.md`: new request pack artifact type.
* `14_ACCEPTANCE_CRITERIA.md`: new test scenario with smoke keys.
* `20_P0_FASTAPI_ENDPOINTS.md`: `POST /api/cases/{case_id}/reports/request-pack`.
* `22_P0_STATUS_MATRIX.md`: update after verification and smoke, not before.

- [ ] **Step 5: Run focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_request_pack.py tests/test_reports.py tests/test_api_p0.py tests/test_smoke_portable_helpers.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: all pass; existing warnings are acceptable only if exit code is 0.

---

### Task 5: Full Regression, Portable Smoke, and Checkpoint

**Files:**

* Modify: `docs/design/22_P0_STATUS_MATRIX.md`
* Create: `logs/release_checkpoints/<UTC>-p1-customer-request-pack/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-customer-request-pack/checkpoint.md`

- [ ] **Step 1: Run full backend regression**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: all tests pass with only known warning if it appears.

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
  --case-id CASE-20260630-REQUEST-SMOKE
```

Expected smoke keys include:

```text
request_pack_status=200
request_pack_md_exists=True
request_pack_json_exists=True
request_pack_has_blocker_item=True
request_pack_items_have_source_ref=True
request_pack_audit_present=True
request_pack_no_llm_call=True
request_pack_advisory_not_confirmed=True
request_pack_no_graph_task_side_effect=True
```

- [ ] **Step 4: Run hygiene checks**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260630-REQUEST-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

* `config` only contains `local.env.example`.
* smoke case path prints `False`.
* `LISTENING` check prints nothing.

- [ ] **Step 5: Create checkpoint artifacts**

Create:

* `logs/release_checkpoints/<UTC>-p1-customer-request-pack/checkpoint.json`
* `logs/release_checkpoints/<UTC>-p1-customer-request-pack/checkpoint.md`

Include:

* conclusion: `p1_customer_request_pack_verified`
* backend focused result
* backend full result
* frontend UI-state result
* frontend build result
* embedded runtime prepare result
* portable build result
* portable smoke result
* request pack smoke keys
* hygiene result
* boundary statement: no command restriction, default redaction, approval gate, LLM-generated wording, email sending, reply state machine, automatic task transition, or confirmed fact creation.

Compute hashes:

```powershell
Get-FileHash logs\release_checkpoints\<UTC>-p1-customer-request-pack\checkpoint.json -Algorithm SHA256
Get-FileHash logs\release_checkpoints\<UTC>-p1-customer-request-pack\checkpoint.md -Algorithm SHA256
```

- [ ] **Step 6: Update status matrix**

In `docs/design/22_P0_STATUS_MATRIX.md`, add:

* P1 snapshot section `Customer Request / Interview Pack v1`
* checkpoint paths and SHA256
* verification commands/results
* smoke keys
* P1 capability matrix row

---

## Self-Review

Spec coverage:

* Deterministic builder: Task 1.
* Markdown + JSON artifact: Task 1 and Task 2.
* API route: Task 2.
* Notebook UI integration: Task 3.
* Smoke keys and no Graph / Task / Command side effects: Task 4 and Task 5.
* Docs/status/checkpoint: Task 4 and Task 5.

Boundary checks:

* No MiniMax / LLM call.
* No command execution.
* No command whitelist, dangerous-command blocker, approval gate, or default redaction.
* No email sending, customer portal, or reply state machine.
* No automatic Task transition.
* No Graph / Task / EvidenceRecord / Command writes.
* Request items remain advisory and `confirmed_fact=false`.
