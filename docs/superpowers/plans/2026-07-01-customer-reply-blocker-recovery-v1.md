# Customer Reply Import / Blocker Recovery v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the Request Pack reply loop by linking imported customer reply Evidence to a blocker Task / request item and returning an explicit resume hint without auto-resuming the Task.

**Architecture:** Reuse existing Evidence import and Task transition endpoints. Add a focused backend `blocker_recovery` service that validates Evidence, Task, and optional Request Pack item, saves a case-local JSON link artifact, appends `blocker.recovery.linked` audit, and returns a deterministic `resume_hint`. Add a minimal FastAPI route, Notebook UI panel, portable smoke checks, and design/status documentation.

**Tech Stack:** Python/FastAPI, existing SQLite case services, existing audit/artifact path helpers, React/Vite/TypeScript/Ant Design, existing portable smoke harness.

---

## File Structure

Create:

* `backend/app/services/blocker_recovery.py` - blocker recovery link validation, artifact save, resume hint, and audit.
* `backend/app/api/blocker_recovery.py` - `POST /api/cases/{case_id}/blocker-recovery/link`.
* `backend/tests/test_blocker_recovery.py` - service and API tests.

Modify:

* `backend/app/main.py` - include the new router.
* `backend/tests/test_smoke_portable_helpers.py` - require blocker recovery smoke keys.
* `scripts/smoke_portable.py` - import a reply, link it, verify no auto-resume, then explicitly resume.
* `frontend/src/api/client.ts` - blocker recovery request/response types and API client.
* `frontend/src/pages/InvestigationNotebook.tsx` - compact Blocker Recovery Link panel.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - source contract tests.
* `docs/design/05_TASK_SCHEDULER.md` - reply link and explicit resume semantics.
* `docs/design/09_AI_ORCHESTRATOR.md` - blocker recovery link artifact as deterministic context.
* `docs/design/10_UI_WORKFLOW.md` - Notebook Blocker Recovery UI.
* `docs/design/11_REPORT_GENERATOR.md` - recovery link artifact note.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - customer reply recovery scenario and smoke keys.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - endpoint contract.
* `docs/design/22_P0_STATUS_MATRIX.md` - verification evidence after tests/smoke pass.

Repo note: this workspace is not a git repository, so commit steps are replaced by checkpoint artifacts and SHA256 hashes.

---

### Task 1: Backend Blocker Recovery Service

**Files:**

* Create: `backend/tests/test_blocker_recovery.py`
* Create: `backend/app/services/blocker_recovery.py`

- [ ] **Step 1: Write failing service tests**

Create `backend/tests/test_blocker_recovery.py` with the following tests:

```python
import json
from copy import deepcopy
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services.blocker_recovery import (
    BlockerRecoveryValidationError,
    link_reply_evidence_to_blocker,
)
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.cases import create_case_workspace
from app.services.log_import import import_pasted_text
from app.services.request_pack import save_customer_request_pack_artifact
from app.services.tasks import create_task, transition_task


def _seed_blocker_recovery_case(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260701-REPLY",
        "Reply Recovery Case",
        "Synthetic Lab",
    )
    task = create_task(
        workspace.case_dir_abs,
        workspace.case_id,
        "恢复 NAT Trace blocker",
        status="waiting_customer",
        priority=90,
        blocker_reason="NAT Trace 缺少客户补充 router NAT 日志。",
        source="nat_trace",
    )
    reply = import_pasted_text(
        runtime,
        workspace.case_id,
        "客户回复：已提供 2026-06-24 02:00-03:00 router NAT 导出方式和日志附件说明。",
        "customer_supplement",
        filename="customer-reply.txt",
    )
    pack = save_customer_request_pack_artifact(runtime, workspace.case_id)
    item = pack["pack"]["items"][0]
    return runtime, workspace, task, reply, pack, item


def test_link_reply_evidence_to_waiting_task_writes_artifact_audit_and_resume_hint(
    tmp_path,
):
    runtime, workspace, task, reply, pack, item = _seed_blocker_recovery_case(tmp_path)
    graph_before = deepcopy(read_graph(runtime, workspace.case_id))
    tasks_before = deepcopy(list_tasks(runtime, workspace.case_id))
    commands_before = deepcopy(list_commands(runtime, workspace.case_id))
    evidence_before = deepcopy(list_evidence(runtime, workspace.case_id))

    result = link_reply_evidence_to_blocker(
        runtime=runtime,
        case_id=workspace.case_id,
        evidence_id=reply.evidence_id,
        task_id=task["task_id"],
        request_pack_rel_path=pack["json_rel_path"],
        request_item_id=item["item_id"],
        request_item_source_ref=item["source_ref"],
        operator_note="客户已补充 NAT 导出方式。",
    )

    assert result["case_id"] == workspace.case_id
    assert result["rel_path"].startswith(
        f"cases/{workspace.case_id}/recovery/blocker-links/"
    )
    assert Path(result["abs_path"]).is_file()
    assert len(result["sha256"]) == 64
    assert result["audit"]["action_type"] == "blocker.recovery.linked"
    link = result["link"]
    assert link["schema_version"] == "traceusb.blocker_recovery_link.v1"
    assert link["reply_evidence"]["evidence_id"] == reply.evidence_id
    assert link["reply_evidence"]["source_type"] == "customer_supplement"
    assert link["target"]["task_id"] == task["task_id"]
    assert link["target"]["task_status"] == "waiting_customer"
    assert link["target"]["request_item_id"] == item["item_id"]
    assert link["advisory"] is True
    assert link["confirmed_fact"] is False
    assert link["resume_hint"]["can_resume"] is True
    assert link["resume_hint"]["recommended_payload"] == {
        "to_status": "ready",
        "new_evidence_id": reply.evidence_id,
        "note": "客户回复 Evidence 已关联，恢复 blocker Task。",
    }
    assert link["side_effects"]["auto_resumes_task"] is False

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    assert list_evidence(runtime, workspace.case_id) == evidence_before
    audits = list_audit_events(runtime, workspace.case_id)
    linked = [event for event in audits if event["action_type"] == "blocker.recovery.linked"]
    assert len(linked) == 1
    assert linked[0]["details"]["artifact_rel_path"] == result["rel_path"]


def test_link_then_explicit_transition_clears_blocker(tmp_path):
    runtime, workspace, task, reply, pack, item = _seed_blocker_recovery_case(tmp_path)

    link_reply_evidence_to_blocker(
        runtime=runtime,
        case_id=workspace.case_id,
        evidence_id=reply.evidence_id,
        task_id=task["task_id"],
        request_pack_rel_path=pack["json_rel_path"],
        request_item_id=item["item_id"],
    )
    still_blocked = [
        current for current in list_tasks(runtime, workspace.case_id)
        if current["task_id"] == task["task_id"]
    ][0]
    assert still_blocked["status"] == "waiting_customer"

    resumed = transition_task(
        case_dir=workspace.case_dir_abs,
        case_id=workspace.case_id,
        task_id=task["task_id"],
        to_status="ready",
        note="客户已补充资料",
        new_evidence_id=reply.evidence_id,
    )

    assert resumed["task"]["status"] == "ready"
    assert resumed["task"]["blocker_reason"] == ""
    assert resumed["task"]["related_evidence_id"] == reply.evidence_id


def test_link_rejects_mismatched_request_pack_item(tmp_path):
    runtime, workspace, task, reply, pack, _ = _seed_blocker_recovery_case(tmp_path)

    with pytest.raises(BlockerRecoveryValidationError, match="Request item not found"):
        link_reply_evidence_to_blocker(
            runtime=runtime,
            case_id=workspace.case_id,
            evidence_id=reply.evidence_id,
            task_id=task["task_id"],
            request_pack_rel_path=pack["json_rel_path"],
            request_item_id="REQ-999",
        )


def test_link_rejects_request_pack_path_traversal(tmp_path):
    runtime, workspace, task, reply, _, _ = _seed_blocker_recovery_case(tmp_path)

    with pytest.raises(BlockerRecoveryValidationError, match="case-local"):
        link_reply_evidence_to_blocker(
            runtime=runtime,
            case_id=workspace.case_id,
            evidence_id=reply.evidence_id,
            task_id=task["task_id"],
            request_pack_rel_path=f"cases/{workspace.case_id}/../outside.json",
            request_item_id="REQ-001",
        )


def test_link_does_not_expose_minimax_secret(tmp_path, monkeypatch):
    secret = "blocker-recovery-secret-value"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime, workspace, task, reply, pack, item = _seed_blocker_recovery_case(tmp_path)

    result = link_reply_evidence_to_blocker(
        runtime=runtime,
        case_id=workspace.case_id,
        evidence_id=reply.evidence_id,
        task_id=task["task_id"],
        request_pack_rel_path=pack["json_rel_path"],
        request_item_id=item["item_id"],
    )

    combined = json.dumps(result, ensure_ascii=False) + Path(result["abs_path"]).read_text(
        encoding="utf-8"
    )
    assert "MiniMax_API_KEY" not in combined
    assert secret not in combined
```

- [ ] **Step 2: Run service tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_blocker_recovery.py -q
Pop-Location
```

Expected: fail with `ModuleNotFoundError: No module named 'app.services.blocker_recovery'`.

- [ ] **Step 3: Implement `backend/app/services/blocker_recovery.py`**

Create the service:

```python
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord, TaskRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.cases import safe_case_dir
from app.services.tasks import BLOCKING_STATUSES, ensure_task_schema_compatibility


SCHEMA_VERSION = "traceusb.blocker_recovery_link.v1"
REQUEST_PACK_SCHEMA_VERSION = "traceusb.customer_request_pack.v1"


class BlockerRecoveryNotFoundError(FileNotFoundError):
    """Raised when Evidence, Task, or Case cannot be found."""


class BlockerRecoveryValidationError(ValueError):
    """Raised when a blocker recovery link request is invalid."""


def link_reply_evidence_to_blocker(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
    task_id: str,
    request_pack_rel_path: str = "",
    request_item_id: str = "",
    request_item_source_ref: str = "",
    operator_note: str = "",
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise BlockerRecoveryNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise BlockerRecoveryNotFoundError(f"Case database not found: {case_id}")
    ensure_task_schema_compatibility(db_path)

    with create_session(db_path) as session:
        evidence = session.get(EvidenceRecord, evidence_id)
        if evidence is None or evidence.case_id != case_id:
            raise BlockerRecoveryNotFoundError(f"Evidence not found in case: {evidence_id}")
        task = session.get(TaskRecord, task_id)
        if task is None or task.case_id != case_id:
            raise BlockerRecoveryNotFoundError(f"Task not found in case: {task_id}")

    request_item = _load_request_item(
        runtime=runtime,
        case_id=case_id,
        request_pack_rel_path=request_pack_rel_path,
        request_item_id=request_item_id,
    )
    timestamp = datetime.now(timezone.utc)
    link_id = f"BRLINK-{timestamp.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8].upper()}"
    link = _build_link_payload(
        runtime=runtime,
        case_id=case_id,
        link_id=link_id,
        created_at=timestamp.isoformat(),
        evidence=evidence,
        task=task,
        request_pack_rel_path=request_pack_rel_path.strip(),
        request_item_id=request_item_id.strip(),
        request_item_source_ref=request_item_source_ref.strip(),
        request_item=request_item,
        operator_note=operator_note.strip(),
    )
    output_dir = case_dir / "recovery" / "blocker-links"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"blocker-recovery-link-{timestamp.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}.json"
    output_path.write_text(
        json.dumps(link, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    artifact_sha = _sha256_file(output_path)
    artifact_abs = str(output_path.resolve())
    artifact_rel = runtime.rel_to_home(output_path).as_posix()
    audit_id = append_audit_event(
        case_dir,
        "blocker.recovery.linked",
        {
            "case_id": case_id,
            "link_id": link_id,
            "evidence_id": evidence_id,
            "task_id": task_id,
            "task_status": task.status,
            "request_pack_rel_path": link["target"]["request_pack_rel_path"],
            "request_item_id": link["target"]["request_item_id"],
            "request_item_source_ref": link["target"]["request_item_source_ref"],
            "artifact_abs_path": artifact_abs,
            "artifact_rel_path": artifact_rel,
            "artifact_sha256": artifact_sha,
            "resume_can_resume": link["resume_hint"]["can_resume"],
            "source": "deterministic_blocker_recovery_link",
        },
    )
    return {
        "case_id": case_id,
        "link": link,
        "abs_path": artifact_abs,
        "rel_path": artifact_rel,
        "sha256": artifact_sha,
        "audit": {
            "action_type": "blocker.recovery.linked",
            "audit_id": audit_id,
        },
    }
```

Add helper functions in the same file:

```python
def _build_link_payload(
    *,
    runtime: RuntimePaths,
    case_id: str,
    link_id: str,
    created_at: str,
    evidence: EvidenceRecord,
    task: TaskRecord,
    request_pack_rel_path: str,
    request_item_id: str,
    request_item_source_ref: str,
    request_item: dict[str, Any] | None,
    operator_note: str,
) -> dict[str, Any]:
    category = ""
    if request_item:
        category = str(request_item.get("category") or "")
        request_item_source_ref = request_item_source_ref or str(request_item.get("source_ref") or "")
    resume_hint = _build_resume_hint(case_id, task, evidence.evidence_id)
    return {
        "schema_version": SCHEMA_VERSION,
        "link_id": link_id,
        "case_id": case_id,
        "created_at": created_at,
        "reply_evidence": {
            "evidence_id": evidence.evidence_id,
            "source_type": evidence.source_type,
            "stored_rel_path": evidence.stored_rel_path,
            "sha256": evidence.sha256,
        },
        "target": {
            "task_id": task.task_id,
            "task_status": task.status,
            "blocker_reason": task.blocker_reason,
            "request_pack_rel_path": request_pack_rel_path,
            "request_item_id": request_item_id,
            "request_item_source_ref": request_item_source_ref,
            "request_item_category": category,
        },
        "resume_hint": resume_hint,
        "operator_note": operator_note,
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": {
            "writes_files": True,
            "writes_audit": True,
            "writes_task": False,
            "writes_graph": False,
            "writes_evidence_record": False,
            "writes_command": False,
            "creates_confirmed_fact": False,
            "calls_llm": False,
            "executes_commands": False,
            "auto_resumes_task": False,
        },
        "warnings": [],
    }


def _build_resume_hint(case_id: str, task: TaskRecord, evidence_id: str) -> dict[str, Any]:
    endpoint = f"/api/cases/{case_id}/tasks/{task.task_id}/transition"
    if task.status in BLOCKING_STATUSES:
        return {
            "can_resume": True,
            "reason": (
                f"Task 当前为 {task.status}，客户回复 Evidence 已关联，"
                "可由操作员显式 transition 到 ready。"
            ),
            "transition_endpoint": endpoint,
            "recommended_payload": {
                "to_status": "ready",
                "new_evidence_id": evidence_id,
                "note": "客户回复 Evidence 已关联，恢复 blocker Task。",
            },
        }
    return {
        "can_resume": False,
        "reason": f"Task 当前为 {task.status}，link 不会自动改变 Task 状态。",
        "transition_endpoint": endpoint,
        "recommended_payload": {},
    }


def _load_request_item(
    *,
    runtime: RuntimePaths,
    case_id: str,
    request_pack_rel_path: str,
    request_item_id: str,
) -> dict[str, Any] | None:
    rel = request_pack_rel_path.strip()
    if not rel:
        return None
    path = _resolve_case_local_rel_path(runtime, case_id, rel)
    if path.suffix.lower() != ".json":
        raise BlockerRecoveryValidationError("Request Pack path must point to a JSON artifact.")
    if not path.is_file():
        raise BlockerRecoveryNotFoundError(f"Request Pack artifact not found: {rel}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BlockerRecoveryValidationError("Request Pack JSON is invalid.") from exc
    if payload.get("schema_version") != REQUEST_PACK_SCHEMA_VERSION:
        raise BlockerRecoveryValidationError("Request Pack schema_version is invalid.")
    if payload.get("case_id") != case_id:
        raise BlockerRecoveryValidationError("Request Pack case_id does not match current case.")
    normalized_item_id = request_item_id.strip()
    if not normalized_item_id:
        return None
    for item in payload.get("items", []):
        if isinstance(item, dict) and item.get("item_id") == normalized_item_id:
            return item
    raise BlockerRecoveryValidationError(f"Request item not found: {normalized_item_id}")


def _resolve_case_local_rel_path(runtime: RuntimePaths, case_id: str, rel_path: str) -> Path:
    if Path(rel_path).is_absolute() or ":" in Path(rel_path).parts[0] or rel_path.startswith("\\\\"):
        raise BlockerRecoveryValidationError("Request Pack path must be case-local.")
    try:
        resolved = runtime.abs_from_rel(rel_path).resolve()
    except ValueError as exc:
        raise BlockerRecoveryValidationError("Request Pack path must be case-local.") from exc
    case_root = (runtime.cases_root / case_id).resolve()
    try:
        resolved.relative_to(case_root)
    except ValueError as exc:
        raise BlockerRecoveryValidationError("Request Pack path must be case-local.") from exc
    return resolved


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
```

- [ ] **Step 4: Run service tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_blocker_recovery.py -q
Pop-Location
```

Expected: all service tests pass.

---

### Task 2: FastAPI Route And Error Mapping

**Files:**

* Modify: `backend/tests/test_blocker_recovery.py`
* Create: `backend/app/api/blocker_recovery.py`
* Modify: `backend/app/main.py`

- [ ] **Step 1: Add failing API tests**

Append these tests to `backend/tests/test_blocker_recovery.py`:

```python
from fastapi.testclient import TestClient

from app.main import app


def test_blocker_recovery_link_api_returns_artifact_and_resume_hint(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, workspace, task, reply, pack, item = _seed_blocker_recovery_case(tmp_path)
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{workspace.case_id}/blocker-recovery/link",
        json={
            "evidence_id": reply.evidence_id,
            "task_id": task["task_id"],
            "request_pack_rel_path": pack["json_rel_path"],
            "request_item_id": item["item_id"],
            "request_item_source_ref": item["source_ref"],
            "operator_note": "客户已补充资料。",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["link"]["reply_evidence"]["evidence_id"] == reply.evidence_id
    assert payload["link"]["target"]["task_id"] == task["task_id"]
    assert payload["link"]["resume_hint"]["can_resume"] is True
    assert payload["link"]["side_effects"]["auto_resumes_task"] is False
    assert payload["audit"]["action_type"] == "blocker.recovery.linked"


def test_blocker_recovery_link_api_missing_evidence_returns_404(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, task, _, _, _ = _seed_blocker_recovery_case(tmp_path)
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{workspace.case_id}/blocker-recovery/link",
        json={"evidence_id": "EV-20260701-9999", "task_id": task["task_id"]},
    )

    assert response.status_code == 404


def test_blocker_recovery_link_api_invalid_request_pack_item_returns_400(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _, workspace, task, reply, pack, _ = _seed_blocker_recovery_case(tmp_path)
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{workspace.case_id}/blocker-recovery/link",
        json={
            "evidence_id": reply.evidence_id,
            "task_id": task["task_id"],
            "request_pack_rel_path": pack["json_rel_path"],
            "request_item_id": "REQ-999",
        },
    )

    assert response.status_code == 400
```

- [ ] **Step 2: Run API tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_blocker_recovery.py -q
Pop-Location
```

Expected: API test fails with 404 because the route is not registered.

- [ ] **Step 3: Add route file**

Create `backend/app/api/blocker_recovery.py`:

```python
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.api.settings import resolve_runtime_paths
from app.services.blocker_recovery import (
    BlockerRecoveryNotFoundError,
    BlockerRecoveryValidationError,
    link_reply_evidence_to_blocker,
)


router = APIRouter(
    prefix="/api/cases/{case_id}/blocker-recovery",
    tags=["blocker-recovery"],
)


class BlockerRecoveryLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str
    task_id: str
    request_pack_rel_path: str = ""
    request_item_id: str = ""
    request_item_source_ref: str = ""
    operator_note: str = ""


@router.post("/link")
def link_blocker_recovery_reply(case_id: str, request: BlockerRecoveryLinkRequest):
    try:
        return link_reply_evidence_to_blocker(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            evidence_id=request.evidence_id,
            task_id=request.task_id,
            request_pack_rel_path=request.request_pack_rel_path,
            request_item_id=request.request_item_id,
            request_item_source_ref=request.request_item_source_ref,
            operator_note=request.operator_note,
        )
    except BlockerRecoveryNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except BlockerRecoveryValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 4: Register router**

In `backend/app/main.py`, add import:

```python
from app.api.blocker_recovery import router as blocker_recovery_router
```

Add before reports/health routers:

```python
traceusb_app.include_router(blocker_recovery_router)
```

- [ ] **Step 5: Run focused backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_blocker_recovery.py tests/test_request_pack.py tests/test_api_task_advancement.py -q
Pop-Location
```

Expected: all pass with only existing warnings if any.

---

### Task 3: Frontend API And Notebook Panel

**Files:**

* Modify: `frontend/src/api/client.ts`
* Modify: `frontend/src/pages/InvestigationNotebook.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Append to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes Blocker Recovery Link contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface BlockerRecoveryLinkRequest/);
  assert.match(source, /export interface BlockerRecoveryLinkResponse/);
  assert.match(source, /auto_resumes_task/);
  assert.match(source, /export async function linkBlockerRecoveryReply/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/blocker-recovery\/link/);
});

test("InvestigationNotebook renders Blocker Recovery Link panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");

  assert.match(source, /linkBlockerRecoveryReply/);
  assert.match(source, /Blocker Recovery/);
  assert.match(source, /关联回复 Evidence/);
  assert.match(source, /客户回复必须先导入为 Evidence/);
  assert.match(source, /不会自动恢复 Task/);
  assert.match(source, /Task transition/);
  assert.match(source, /blockerRecoveryResult/);
});
```

- [ ] **Step 2: Run UI-state tests and verify RED**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fail because the client and Notebook panel are missing.

- [ ] **Step 3: Add client types and function**

In `frontend/src/api/client.ts`, add near the Customer Request Pack types:

```typescript
export interface BlockerRecoveryLinkRequest {
  evidence_id: string;
  task_id: string;
  request_pack_rel_path?: string;
  request_item_id?: string;
  request_item_source_ref?: string;
  operator_note?: string;
}

export interface BlockerRecoveryResumeHint {
  can_resume: boolean;
  reason: string;
  transition_endpoint: string;
  recommended_payload: {
    to_status?: string;
    new_evidence_id?: string;
    note?: string;
  };
}

export interface BlockerRecoveryLinkResponse {
  case_id: string;
  link: {
    schema_version: string;
    link_id: string;
    case_id: string;
    created_at: string;
    reply_evidence: {
      evidence_id: string;
      source_type: string;
      stored_rel_path: string;
      sha256: string;
    };
    target: {
      task_id: string;
      task_status: string;
      blocker_reason: string;
      request_pack_rel_path: string;
      request_item_id: string;
      request_item_source_ref: string;
      request_item_category: string;
    };
    resume_hint: BlockerRecoveryResumeHint;
    operator_note: string;
    advisory: boolean;
    confirmed_fact: boolean;
    side_effects: Record<string, boolean>;
    warnings: string[];
  };
  abs_path: string;
  rel_path: string;
  sha256: string;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}
```

Add API function near report/task functions:

```typescript
export async function linkBlockerRecoveryReply(
  caseId: string,
  request: BlockerRecoveryLinkRequest
): Promise<BlockerRecoveryLinkResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/blocker-recovery/link`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<BlockerRecoveryLinkResponse>(
    response,
    "blocker recovery link"
  );
}
```

- [ ] **Step 4: Add Notebook state and panel**

In `frontend/src/pages/InvestigationNotebook.tsx`, extend imports:

```tsx
import {
  createTask,
  getCaseNotebook,
  linkBlockerRecoveryReply,
  saveCustomerRequestPack,
  type ArtifactViewRequest,
  type AdvisoryTaskDraft,
  type BlockerRecoveryLinkResponse,
  type CaseNotebookResponse,
  type CaseTimelineEvent,
  type CommandResult,
  type CustomerRequestPackResponse,
  type LoadedScenarioEvidence
} from "../api/client";
```

Add state in `NotebookBody`:

```tsx
const [blockerTaskId, setBlockerTaskId] = useState("");
const [replyEvidenceId, setReplyEvidenceId] = useState("");
const [blockerRecoverySaving, setBlockerRecoverySaving] = useState(false);
const [blockerRecoveryResult, setBlockerRecoveryResult] =
  useState<BlockerRecoveryLinkResponse | null>(null);
```

Add handler:

```tsx
const linkReplyEvidence = async () => {
  const normalizedTaskId = blockerTaskId.trim();
  const normalizedEvidenceId = replyEvidenceId.trim();
  if (!normalizedTaskId || !normalizedEvidenceId) {
    message.warning("请填写 Task ID 和 Evidence ID");
    return;
  }
  const matchingItem = requestPackResult?.pack.items.find(
    (item) => item.task_id === normalizedTaskId || item.source_ref === normalizedTaskId
  );
  setBlockerRecoverySaving(true);
  try {
    const payload = await linkBlockerRecoveryReply(notebook.case_id, {
      task_id: normalizedTaskId,
      evidence_id: normalizedEvidenceId,
      request_pack_rel_path: requestPackResult?.json_rel_path,
      request_item_id: matchingItem?.item_id,
      request_item_source_ref: matchingItem?.source_ref,
      operator_note: "Notebook 手动关联客户回复 Evidence。"
    });
    setBlockerRecoveryResult(payload);
    message.success("Blocker Recovery Link 已保存");
  } catch (error) {
    message.error(error instanceof Error ? error.message : "Blocker Recovery Link 保存失败");
  } finally {
    setBlockerRecoverySaving(false);
  }
};
```

Render after `CustomerRequestPackPanel`:

```tsx
<BlockerRecoveryPanel
  blockers={notebook.blockers}
  taskId={blockerTaskId}
  evidenceId={replyEvidenceId}
  loading={blockerRecoverySaving}
  result={blockerRecoveryResult}
  onTaskIdChange={setBlockerTaskId}
  onEvidenceIdChange={setReplyEvidenceId}
  onLink={() => void linkReplyEvidence()}
/>
```

Add imports from Ant Design if missing:

```tsx
Input,
```

Add component:

```tsx
function BlockerRecoveryPanel({
  blockers,
  taskId,
  evidenceId,
  loading,
  result,
  onTaskIdChange,
  onEvidenceIdChange,
  onLink
}: {
  blockers: CaseNotebookResponse["blockers"];
  taskId: string;
  evidenceId: string;
  loading: boolean;
  result: BlockerRecoveryLinkResponse | null;
  onTaskIdChange: (value: string) => void;
  onEvidenceIdChange: (value: string) => void;
  onLink: () => void;
}) {
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Blocker Recovery</Typography.Title>
        <Tag>{blockers.length} blockers</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message="客户回复必须先导入为 Evidence"
        description="Blocker Recovery Link 是 advisory，不会自动恢复 Task，也不会写 confirmed fact。恢复任务请使用现有 Task transition。"
      />
      <Space direction="vertical" size={8} className="full-width">
        <Space wrap>
          <Input
            placeholder="Task ID，例如 TASK-..."
            value={taskId}
            onChange={(event) => onTaskIdChange(event.target.value)}
            style={{ width: 280 }}
          />
          <Input
            placeholder="Reply Evidence ID，例如 EV-..."
            value={evidenceId}
            onChange={(event) => onEvidenceIdChange(event.target.value)}
            style={{ width: 280 }}
          />
          <Button type="primary" loading={loading} onClick={onLink}>
            关联回复 Evidence
          </Button>
        </Space>
        {blockers.length > 0 && (
          <Space wrap>
            {blockers.map((blocker) => (
              <Tag
                key={`${blocker.task_id}-${blocker.message}`}
                color="orange"
                onClick={() => blocker.task_id && onTaskIdChange(blocker.task_id)}
              >
                {blocker.task_id || blocker.type}
              </Tag>
            ))}
          </Space>
        )}
        {result && (
          <Space direction="vertical" size={8} className="full-width">
            <Space wrap>
              <Tag color="blue">{result.link.link_id}</Tag>
              <Tag>{result.audit.action_type}</Tag>
              <Tag color={result.link.resume_hint.can_resume ? "green" : "default"}>
                resume={String(result.link.resume_hint.can_resume)}
              </Tag>
            </Space>
            <Typography.Text copyable className="path-text">
              Link: {result.rel_path}
            </Typography.Text>
            <Typography.Text copyable className="path-text">
              SHA256: {result.sha256}
            </Typography.Text>
            <Typography.Text>{result.link.resume_hint.reason}</Typography.Text>
            <pre className="command-text-block artifact-content-block">
              {JSON.stringify(result.link.resume_hint.recommended_payload, null, 2)}
            </pre>
          </Space>
        )}
      </Space>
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

### Task 4: Portable Smoke Coverage

**Files:**

* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add failing smoke helper test**

Append to `backend/tests/test_smoke_portable_helpers.py`:

```python
def test_smoke_portable_exposes_blocker_recovery_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "reply_import_status",
        "reply_evidence_id_present",
        "blocker_link_status",
        "blocker_link_artifact_exists",
        "blocker_link_audit_present",
        "blocker_link_resume_hint_present",
        "blocker_recovery_resume_then_blocker_cleared",
        "reply_not_auto_resumed",
        "reply_advisory_not_confirmed",
        "blocker_link_no_graph_command_side_effect",
    ]
    for key in expected:
        assert key in source
```

- [ ] **Step 2: Run helper test and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_blocker_recovery_keys -q
Pop-Location
```

Expected: fail because smoke keys are missing.

- [ ] **Step 3: Extend smoke flow**

In `scripts/smoke_portable.py`, after Request Pack smoke and before final cleanup, add:

```python
request_pack_items = request_pack_payload.get("pack", {}).get("items", [])
first_request_item = request_pack_items[0] if request_pack_items else {}
target_task_id = first_request_item.get("task_id") or first_request_item.get("source_ref") or ""
reply_status, _, reply_body = request(
    "POST",
    f"{BASE_URL}/api/imports/paste",
    json_body={
        "case_id": args.case_id,
        "text": "客户回复：已补充 NAT Trace 所需日志导出方式和候选主机确认材料。",
        "source_type": "customer_supplement",
        "filename": "customer-reply-smoke.txt",
    },
)
reply_payload = json.loads(reply_body.decode("utf-8")) if reply_body else {}
reply_evidence_id = reply_payload.get("evidence_id", "")
blocker_pre_tasks_status, _, blocker_pre_tasks_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
)
blocker_pre_graph_status, _, blocker_pre_graph_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
)
blocker_pre_commands_status, _, blocker_pre_commands_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
)
blocker_link_status, _, blocker_link_body = request(
    "POST",
    f"{BASE_URL}/api/cases/{args.case_id}/blocker-recovery/link",
    json_body={
        "evidence_id": reply_evidence_id,
        "task_id": target_task_id,
        "request_pack_rel_path": request_pack_payload.get("json_rel_path", ""),
        "request_item_id": first_request_item.get("item_id", ""),
        "request_item_source_ref": first_request_item.get("source_ref", ""),
        "operator_note": "portable smoke explicit blocker recovery link",
    },
)
blocker_link_payload = (
    json.loads(blocker_link_body.decode("utf-8")) if blocker_link_body else {}
)
blocker_post_link_tasks_status, _, blocker_post_link_tasks_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
)
blocker_post_link_graph_status, _, blocker_post_link_graph_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
)
blocker_post_link_commands_status, _, blocker_post_link_commands_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
)
resume_status, _, resume_body = request(
    "POST",
    f"{BASE_URL}/api/cases/{args.case_id}/tasks/{target_task_id}/transition",
    json_body={
        "to_status": "ready",
        "note": "portable smoke customer reply linked",
        "new_evidence_id": reply_evidence_id,
    },
)
status_after_resume_status, _, status_after_resume_body = request(
    "GET", f"{BASE_URL}/api/cases/{args.case_id}/status"
)
```

Compute checks:

```python
blocker_pre_tasks = json.loads(blocker_pre_tasks_body.decode("utf-8"))
blocker_pre_graph = json.loads(blocker_pre_graph_body.decode("utf-8"))
blocker_pre_commands = json.loads(blocker_pre_commands_body.decode("utf-8"))
blocker_post_link_tasks = json.loads(blocker_post_link_tasks_body.decode("utf-8"))
blocker_post_link_graph = json.loads(blocker_post_link_graph_body.decode("utf-8"))
blocker_post_link_commands = json.loads(blocker_post_link_commands_body.decode("utf-8"))
status_after_resume = json.loads(status_after_resume_body.decode("utf-8"))
blocker_link_rel_path = blocker_link_payload.get("rel_path", "")
blocker_link_artifact_exists = bool(blocker_link_rel_path) and (home / blocker_link_rel_path).is_file()
blocker_link_resume_hint_present = (
    blocker_link_payload.get("link", {})
    .get("resume_hint", {})
    .get("can_resume")
    is True
)
reply_not_auto_resumed = blocker_pre_tasks == blocker_post_link_tasks
reply_advisory_not_confirmed = (
    blocker_link_payload.get("link", {}).get("advisory") is True
    and blocker_link_payload.get("link", {}).get("confirmed_fact") is False
)
blocker_link_no_graph_command_side_effect = (
    blocker_pre_graph_status == 200
    and blocker_pre_commands_status == 200
    and blocker_post_link_graph_status == 200
    and blocker_post_link_commands_status == 200
    and blocker_pre_graph == blocker_post_link_graph
    and blocker_pre_commands == blocker_post_link_commands
)
target_task_after_resume = next(
    (
        task
        for group in status_after_resume.get("task_groups", [])
        for task in group.get("tasks", [])
        if task.get("task_id") == target_task_id
    ),
    {},
)
blocker_recovery_resume_then_blocker_cleared = (
    resume_status == 200
    and status_after_resume_status == 200
    and target_task_after_resume.get("status") == "ready"
    and not target_task_after_resume.get("blocker_reason")
)
blocker_link_audit_present = any(
    event.get("action_type") == "blocker.recovery.linked"
    for event in json.loads(
        request("GET", f"{BASE_URL}/api/cases/{args.case_id}/audit")[2].decode("utf-8")
    )
)
```

Add keys to `checks`:

```python
"reply_import_status": reply_status,
"reply_evidence_id_present": bool(reply_evidence_id),
"blocker_link_status": blocker_link_status,
"blocker_link_artifact_exists": blocker_link_artifact_exists,
"blocker_link_audit_present": blocker_link_audit_present,
"blocker_link_resume_hint_present": blocker_link_resume_hint_present,
"blocker_recovery_resume_then_blocker_cleared": blocker_recovery_resume_then_blocker_cleared,
"reply_not_auto_resumed": reply_not_auto_resumed,
"reply_advisory_not_confirmed": reply_advisory_not_confirmed,
"blocker_link_no_graph_command_side_effect": blocker_link_no_graph_command_side_effect,
```

Add all boolean keys to the smoke failure gate with the same pattern as recent P1 smoke checks.

- [ ] **Step 4: Run helper tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: pass.

---

### Task 5: Documentation Updates

**Files:**

* Modify: `docs/design/05_TASK_SCHEDULER.md`
* Modify: `docs/design/09_AI_ORCHESTRATOR.md`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/11_REPORT_GENERATOR.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update scheduler and AI docs**

Add to `docs/design/05_TASK_SCHEDULER.md` after the Customer Request Pack section:

```markdown
## 9. P1 实现补充：Customer Reply Import / Blocker Recovery

P1 Customer Reply Import / Blocker Recovery v1 将客户回复 Evidence 与当前 blocker Task / Request Pack item 显式关联，用于闭合 `request pack -> customer reply evidence -> explicit resume` 工作流。

该能力不自动恢复 Task，不自动匹配回复内容，不写 confirmed fact。关联动作只保存 case-local JSON artifact 到 `cases/<case_id>/recovery/blocker-links/`，并写入 `blocker.recovery.linked` audit。Task 恢复仍必须由用户显式调用既有 `POST /api/cases/{case_id}/tasks/{task_id}/transition`，可携带 `new_evidence_id` 记录客户回复 Evidence。
```

Add to `docs/design/09_AI_ORCHESTRATOR.md` after Request Pack context artifact:

```markdown
### 6.3 Blocker Recovery Link Context Artifact

P1 Customer Reply Import / Blocker Recovery v1 保存 deterministic blocker recovery link artifact，用于 AI 和人工恢复上下文。该 artifact 记录 reply Evidence、目标 blocker Task、可选 Request Pack item 和 resume hint。

该 artifact 不调用 MiniMax，不执行命令，不写 Graph / Task / EvidenceRecord / Command / confirmed fact。`resume_hint` 是 advisory，Task 状态变化必须通过既有 Task transition endpoint 显式完成。
```

- [ ] **Step 2: Update UI and report docs**

Add to `docs/design/10_UI_WORKFLOW.md` after Customer Request Pack Panel:

```markdown
### 2.3 P1 Blocker Recovery Link Panel

P1 Customer Reply Import / Blocker Recovery v1 在 Investigation Notebook 中提供 `Blocker Recovery` 面板。用户先通过 Log Import / Browser Upload / Paste 将客户回复导入为 Evidence，再在 Notebook 中填写或选择 blocker Task ID、reply Evidence ID，并点击 `关联回复 Evidence`。

UI 展示 link artifact 相对路径、SHA256、`blocker.recovery.linked` audit 和 `resume_hint`。UI 必须明确：Blocker Recovery Link 是 advisory，不会自动恢复 Task，不会写 confirmed fact。恢复 Task 仍通过现有 Task transition 显式执行。
```

Add to `docs/design/11_REPORT_GENERATOR.md` after Request Pack:

```markdown
## 12. P1 实现补充：Blocker Recovery Link Artifact

P1 提供 blocker recovery link JSON artifact，用于记录客户回复 Evidence 与 blocker Task / Request Pack item 的人工显式关联。

保存位置：

* `cases/<case_id>/recovery/blocker-links/`

该 artifact 不是客户正式报告，不调用 MiniMax，不新增事实判断，不自动恢复 Task，只提供 `resume_hint` 和可审计上下文。保存时写入 `blocker.recovery.linked` audit。
```

- [ ] **Step 3: Update acceptance and endpoint docs**

Add to `docs/design/14_ACCEPTANCE_CRITERIA.md` after Customer Request Pack scenario:

```markdown
## 18. 测试场景十七：Customer Reply Import / Blocker Recovery

输入：

* 已存在一个包含 `waiting_customer` blocker Task 的案件。
* 已生成 Customer Request Pack。
* 客户回复通过 Paste / Browser Upload / Log Import 导入为 `customer_supplement` Evidence。

预期：

1. `POST /api/cases/{case_id}/blocker-recovery/link` 返回 200。
2. 系统生成 blocker recovery link JSON artifact。
3. artifact 位于 `cases/<case_id>/recovery/blocker-links/`。
4. 返回 `resume_hint`，指向既有 Task transition endpoint。
5. link 创建后 Task 仍保持原状态，不自动恢复。
6. 用户显式 transition 后，原 blocker Task 可从 `waiting_customer` 变为 `ready`，并清空 blocker reason。

验收通过条件：

* `reply_import_status=200`
* `reply_evidence_id_present=True`
* `blocker_link_status=200`
* `blocker_link_artifact_exists=True`
* `blocker_link_audit_present=True`
* `blocker_link_resume_hint_present=True`
* `blocker_recovery_resume_then_blocker_cleared=True`
* `reply_not_auto_resumed=True`
* `reply_advisory_not_confirmed=True`
* `blocker_link_no_graph_command_side_effect=True`
```

Add to `docs/design/20_P0_FASTAPI_ENDPOINTS.md` near Request Pack:

```markdown
## 5.1b Customer Reply Import / Blocker Recovery v1

`POST /api/cases/{case_id}/blocker-recovery/link`

将已导入的客户回复 Evidence 显式关联到 blocker Task 和可选 Request Pack item，保存 JSON link artifact，并返回 resume hint。

请求字段：

* `evidence_id`
* `task_id`
* `request_pack_rel_path`：可选，必须是当前案件内 Request Pack JSON artifact。
* `request_item_id`：可选。
* `request_item_source_ref`：可选。
* `operator_note`：可选。

返回：

* `case_id`
* `link`
* `abs_path` / `rel_path` / `sha256`
* `audit.action_type = blocker.recovery.linked`

约束：

* 不自动 transition Task；resume 必须继续调用既有 Task transition endpoint。
* 不调用 MiniMax，不执行命令。
* 不写 Graph / Task / EvidenceRecord / Command / confirmed fact。
* 不新增命令白名单、危险命令阻断、审批 gate 或默认脱敏。
```

- [ ] **Step 4: Defer status matrix details until verification**

In `docs/design/22_P0_STATUS_MATRIX.md`, add only a short pending P1 capability row during implementation if useful. After full verification, replace it with a verified snapshot containing exact counts, checkpoint paths, and smoke keys.

---

### Task 6: Focused And Full Verification

**Files:**

* No source edits unless verification exposes failures.

- [ ] **Step 1: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_blocker_recovery.py tests/test_request_pack.py tests/test_api_task_advancement.py tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: all pass.

- [ ] **Step 2: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes and build exits 0. Existing Vite chunk-size warning is acceptable.

- [ ] **Step 3: Run full backend regression**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: all tests pass with only known warnings.

---

### Task 7: Portable Build, Smoke, Checkpoint, And Status Matrix

**Files:**

* Modify: `docs/design/22_P0_STATUS_MATRIX.md`
* Create: `logs/release_checkpoints/<UTC>-p1-blocker-recovery/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-blocker-recovery/checkpoint.md`

- [ ] **Step 1: Prepare embedded runtime and build portable package**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable-blocker-recovery.txt
```

Expected: exit code 0. Existing `websockets 16.0` vs `langgraph-sdk` resolver warning and Vite chunk-size warning are acceptable if exit code is 0.

- [ ] **Step 2: Run portable smoke**

Run via `cmd` redirection to avoid PowerShell `NativeCommandError` wrapping Uvicorn stderr:

```powershell
cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-BLOCKER-RECOVERY-SMOKE > logs\release_checkpoints\latest-inputs\portable-smoke-blocker-recovery.txt 2>&1"
```

Expected smoke keys:

```text
reply_import_status=200
reply_evidence_id_present=True
blocker_link_status=200
blocker_link_artifact_exists=True
blocker_link_audit_present=True
blocker_link_resume_hint_present=True
blocker_recovery_resume_then_blocker_cleared=True
reply_not_auto_resumed=True
reply_advisory_not_confirmed=True
blocker_link_no_graph_command_side_effect=True
```

- [ ] **Step 3: Run hygiene checks**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260701-BLOCKER-RECOVERY-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

* config contains only `local.env.example`;
* smoke case prints `False`;
* no `LISTENING` output for port `8765`.

- [ ] **Step 4: Create release checkpoint**

Use existing checkpoint style from recent P1 slices. Create:

* `logs/release_checkpoints/<UTC>-p1-blocker-recovery/checkpoint.json`
* `logs/release_checkpoints/<UTC>-p1-blocker-recovery/checkpoint.md`

Include:

* conclusion: `p1_blocker_recovery_verified`;
* backend focused result;
* backend full result;
* frontend UI-state result;
* frontend build result;
* embedded runtime prepare result;
* portable build result;
* portable smoke result;
* hygiene result;
* smoke keys listed above;
* boundary statement: no command restriction, default redaction, approval gate, LLM call, automatic matching, automatic resume, communication state machine, Graph write, Command write, EvidenceRecord write, or confirmed fact creation.

Compute hashes:

```powershell
Get-FileHash logs\release_checkpoints\<UTC>-p1-blocker-recovery\checkpoint.json -Algorithm SHA256
Get-FileHash logs\release_checkpoints\<UTC>-p1-blocker-recovery\checkpoint.md -Algorithm SHA256
```

- [ ] **Step 5: Update status matrix with verified evidence**

In `docs/design/22_P0_STATUS_MATRIX.md`, add:

* `## 2.11 P1 增量验证快照：Customer Reply Import / Blocker Recovery v1`
* checkpoint paths and SHA256 values;
* exact focused/full/frontend/build/runtime/smoke results;
* portable smoke key block;
* P1 capability matrix row:

```markdown
| Customer Reply Import / Blocker Recovery v1 | `POST /api/cases/{case_id}/blocker-recovery/link`, `backend/app/services/blocker_recovery.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_blocker_recovery.py`, `backend/tests/test_smoke_portable_helpers.py`, frontend UI-state, frontend build, backend full tests, embedded portable smoke | `reply_import_status=200`, `blocker_link_status=200`, `blocker_recovery_resume_then_blocker_cleared=True`, `reply_not_auto_resumed=True`, `reply_advisory_not_confirmed=True` | portable smoke verified; checkpoint `p1_blocker_recovery_verified` |
```

---

## Self-Review

Spec coverage:

* Existing reply import through Evidence paths: Task 4 smoke and Task 5 docs.
* Link endpoint: Tasks 1 and 2.
* Artifact + audit: Task 1 tests and implementation.
* Request Pack item validation: Task 1 tests and implementation.
* No auto-resume: Task 1 tests, Task 4 smoke, Task 5 docs.
* Explicit resume through existing transition: Task 1 and Task 4.
* Frontend Notebook surface: Task 3.
* Portable smoke and checkpoint: Tasks 4 and 7.
* Status matrix: Task 7.

Placeholder scan:

* No TODO / TBD placeholders should remain in this plan.
* No new database table is planned.
* No command restriction, approval gate, default redaction, LLM call, auto-match, or communication state machine is introduced.

Type consistency:

* Backend request uses `evidence_id`, `task_id`, `request_pack_rel_path`, `request_item_id`, `request_item_source_ref`, and `operator_note`.
* Frontend request uses the same snake_case fields because the existing API client sends backend-shaped JSON directly.
* Smoke keys match the spec and acceptance docs.
