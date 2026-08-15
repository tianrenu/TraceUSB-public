# Local RAG / Evidence Pack Context Retrieval v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic case-local Evidence Pack retrieval and optional AI prompt injection for Recommendations and Direct Command, without embeddings, vector DB, new dependencies, command restrictions, approval gates, or default redaction.

**Architecture:** Add a focused backend `evidence_pack` service that builds a bounded lexical corpus from current case Evidence, Commands, AI context packets and known case-local artifacts. Expose it through a read-only case endpoint, then make AI Recommendations and Direct Command optionally include a compact Evidence Pack section in their prompts. Frontend pages add retrieval and opt-in context controls while keeping advisory / not confirmed semantics visible.

**Tech Stack:** Python/FastAPI/SQLite service layer, stdlib lexical scoring and file IO, existing RuntimePaths and case read helpers, React/Vite/TypeScript/Ant Design UI, existing portable smoke and release checkpoint workflow.

---

## File Structure

Create:

* `backend/app/services/evidence_pack.py` - deterministic lexical retrieval, corpus building, credential hygiene and bounded result formatting.
* `backend/tests/test_evidence_pack.py` - service, API, hygiene, determinism, no-side-effect and AI injection tests.

Modify:

* `backend/app/api/case_read.py` - add `POST /api/cases/{case_id}/evidence-pack/retrieve`.
* `backend/app/api/ai.py` - add optional request fields for Evidence Pack injection.
* `backend/app/services/recommendations.py` - accept optional Evidence Pack and include it in prompt/result metadata.
* `backend/app/services/orchestrator.py` - accept optional Evidence Pack and include it in Direct Command prompts/result metadata.
* `backend/tests/test_recommendations.py` - verify optional injection and unchanged default behavior.
* `backend/tests/test_orchestrator.py` - verify optional injection and unchanged default behavior.
* `backend/tests/test_smoke_portable_helpers.py` - add required smoke keys.
* `scripts/smoke_portable.py` - exercise retrieval and AI injection with fake MiniMax responses.
* `frontend/src/api/client.ts` - request/response types and `retrieveEvidencePack`.
* `frontend/src/pages/InvestigationNotebook.tsx` - Evidence Pack query panel.
* `frontend/src/pages/AiRecommendations.tsx` - opt-in Evidence Pack context controls.
* `frontend/src/pages/CommandCenter.tsx` - opt-in Evidence Pack context controls.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - UI source contract tests.
* `docs/design/09_AI_ORCHESTRATOR.md` - document deterministic Local RAG v1.
* `docs/design/10_UI_WORKFLOW.md` - document UI controls.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - add acceptance keys.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - add API contract.
* `docs/design/22_P0_STATUS_MATRIX.md` - update after final verification.

Repo note: this workspace is not a Git repository. Use checkpoint artifacts instead of git commits.

---

### Task 1: Backend Evidence Pack Service TDD

**Files:**

* Create: `backend/tests/test_evidence_pack.py`
* Create: `backend/app/services/evidence_pack.py`

- [ ] **Step 1: Write failing service tests**

Create tests covering the first service behaviors:

```python
def test_evidence_pack_retrieves_ioc_with_evidence_ref_and_is_deterministic(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    load_builtin_scenario(
        runtime=runtime,
        scenario_id="multi-hop-trace-001",
        scenario_dir=SCENARIO_DIR,
        case_id="CASE-20260701-epack",
        case_name="Evidence Pack Scenario",
        customer_name="Synthetic Lab",
    )

    first = retrieve_evidence_pack(runtime, "CASE-20260701-epack", "203.0.113.23", limit=4)
    second = retrieve_evidence_pack(runtime, "CASE-20260701-epack", "203.0.113.23", limit=4)

    assert first == second
    assert first["schema_version"] == "traceusb.evidence_pack.v1"
    assert first["results"]
    assert len(first["results"]) <= 4
    top = first["results"][0]
    assert top["source_ref"].startswith("EV-")
    assert top["evidence_ids"]
    assert top["rel_path"].startswith("cases/CASE-20260701-epack/")
    assert "203.0.113.23" in top["snippet"]
    assert top["advisory"] is True
    assert top["confirmed_fact"] is False
```

Add a no-side-effect count helper like existing tests and assert Evidence / Command / Task / Graph / Audit counts do not change after retrieval.

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_pack.py -q
Pop-Location
```

Expected RED: `ModuleNotFoundError: No module named 'app.services.evidence_pack'`.

- [ ] **Step 2: Implement minimal retrieval service**

Create `backend/app/services/evidence_pack.py` with:

```python
SCHEMA_VERSION = "traceusb.evidence_pack.v1"
DEFAULT_LIMIT = 8
MAX_LIMIT = 12
DEFAULT_SNIPPET_CHARS = 700
MAX_SNIPPET_CHARS = 1200

def retrieve_evidence_pack(
    runtime: RuntimePaths,
    case_id: str,
    query: str,
    limit: int = DEFAULT_LIMIT,
    snippet_chars: int = DEFAULT_SNIPPET_CHARS,
) -> dict[str, Any]:
    normalized_query = _normalize_query(query)
    case_dir = _existing_case_dir(runtime, case_id)
    corpus = _build_corpus(runtime, case_id, case_dir)
    ranked = _rank_corpus(corpus, normalized_query, limit, snippet_chars)
    return _response(case_id, normalized_query, limit, snippet_chars, ranked, corpus.warnings)
```

Implementation rules:

* validate non-empty query;
* call `safe_case_dir(runtime, case_id)` and require `case.db`;
* tokenize query deterministically;
* include Evidence results by calling `search_evidence(runtime, case_id, query, limit=MAX_LIMIT)`;
* include Command summary items from `list_commands(runtime, case_id)`;
* include AI context summary/packet items from `list_agent_loop_contexts` and `read_agent_loop_context`;
* include case-local artifacts from explicit globs:
  * `derived/**/*.json`
  * `reports/progress-notes/*.md`
  * `reports/final-drafts/*.md`
  * `reports/request-packs/*.md`
  * `reports/request-packs/*.json`
  * `ai/recommendations/*.md`
  * `ai/recommendations/*.json`
  * `recovery/blocker-links/*.json`
* score lexical matches with stable tie-breakers;
* return only top `limit`;
* include `side_effects` with all write / llm / command flags false.

- [ ] **Step 3: Verify service GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_pack.py -q
Pop-Location
```

Expected: service tests pass.

---

### Task 2: Credential Hygiene and API TDD

**Files:**

* Modify: `backend/tests/test_evidence_pack.py`
* Modify: `backend/app/services/evidence_pack.py`
* Modify: `backend/app/api/case_read.py`

- [ ] **Step 1: Add failing hygiene and API tests**

Add tests:

```python
def test_evidence_pack_skips_credential_artifact_without_echoing_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    create_case_workspace(runtime, "CASE-20260701-epack-secret", "Secret", "Synthetic Lab")
    secret_path = runtime.case_dir("CASE-20260701-epack-secret") / "derived" / "leaked-token.json"
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    secret_path.write_text('{"note":"MiniMax_API_KEY=should-not-return"}', encoding="utf-8")

    payload = retrieve_evidence_pack(runtime, "CASE-20260701-epack-secret", "should-not-return")
    serialized = json.dumps(payload, ensure_ascii=False)

    assert "should-not-return" not in serialized
    assert payload["results"] == []
    assert any("credential" in warning.lower() for warning in payload["warnings"])
```

Add API coverage:

```python
def test_evidence_pack_api_returns_results_and_missing_case_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = resolve_runtime_paths()
    _load_scenario(runtime, "CASE-20260701-epack-api")
    client = TestClient(app)

    response = client.post(
        "/api/cases/CASE-20260701-epack-api/evidence-pack/retrieve",
        json={"query": "203.0.113.23", "limit": 3, "snippet_chars": 500},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["results"]
    assert len(payload["results"]) <= 3

    missing = client.post(
        "/api/cases/CASE-20260701-missing/evidence-pack/retrieve",
        json={"query": "203.0.113.23"},
    )
    assert missing.status_code == 404
```

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_pack.py -q
Pop-Location
```

Expected RED: credential item is returned or route is missing.

- [ ] **Step 2: Implement hygiene and endpoint**

In service:

* add `_is_safe_case_rel_path(runtime, case_id, rel_path)`;
* skip paths with absolute/drive/UNC/traversal behavior;
* skip path segments `.env`, `config`, `local.env`, `secret`, `token`, `password`, `passwd`, `private-key`, `apikey`, `api_key`;
* scan candidate text for credential assignment regex and skip without echoing the value.

In `backend/app/api/case_read.py` add:

```python
class EvidencePackRequest(BaseModel):
    query: str
    limit: int = 8
    snippet_chars: int = 700

@router.post("/cases/{case_id}/evidence-pack/retrieve")
def retrieve_case_evidence_pack(case_id: str, request: EvidencePackRequest):
    return _read_or_404(
        lambda: retrieve_evidence_pack(
            resolve_runtime_paths(),
            case_id,
            request.query,
            limit=request.limit,
            snippet_chars=request.snippet_chars,
        )
    )
```

Add required imports for `BaseModel` and `retrieve_evidence_pack`.

- [ ] **Step 3: Verify API/hygiene GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_pack.py tests/test_evidence_search.py -q
Pop-Location
```

Expected: pass.

---

### Task 3: AI Recommendations Injection TDD

**Files:**

* Modify: `backend/tests/test_recommendations.py`
* Modify: `backend/app/services/recommendations.py`
* Modify: `backend/app/api/ai.py`

- [ ] **Step 1: Add failing tests for unchanged default and opt-in injection**

Add one default test asserting prompt does not include `evidence_pack` when omitted, and one opt-in test:

```python
def test_recommendations_optionally_injects_evidence_pack(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260701-rec-epack")
    prompts = []

    async def fake_llm(prompt: str, **_kwargs) -> str:
        prompts.append(prompt)
        return '{"recommended_tasks":["Review Evidence Pack"],"evidence_refs":["EV-20260625-0001"]}'

    result = asyncio.run(
        generate_case_recommendations(
            runtime=runtime,
            case_id=case_id,
            focus="203.0.113.23",
            use_evidence_pack=True,
            evidence_pack_query="203.0.113.23",
            llm_create_message=fake_llm,
        )
    )

    assert '"evidence_pack"' in prompts[0]
    assert result["evidence_pack"]["results"]
    assert result["evidence_pack"]["side_effects"]["writes_case_db"] is False
```

Run:

```powershell
Push-Location backend
python -m pytest tests/test_recommendations.py -q
Pop-Location
```

Expected RED: unexpected keyword argument `use_evidence_pack`.

- [ ] **Step 2: Implement optional injection**

Change `generate_case_recommendations` signature:

```python
async def generate_case_recommendations(
    runtime: RuntimePaths,
    case_id: str,
    focus: str = "",
    *,
    use_evidence_pack: bool = False,
    evidence_pack_query: str | None = None,
    llm_create_message: LlmCreateMessage = create_message,
) -> dict[str, Any]:
```

Build `evidence_pack = retrieve_evidence_pack(runtime, case_id, evidence_pack_query or focus or "case context")` only when `use_evidence_pack` is true. Add it to `_build_prompt(status, focus, evidence_pack=None)` payload as compact result fields. Add response metadata:

```python
"evidence_pack": _compact_evidence_pack(evidence_pack) if evidence_pack else None
```

Do not use Evidence Pack to create `confirmed_facts`.

In `api/ai.py`, extend `RecommendationsRequest` with `use_evidence_pack` and `evidence_pack_query`, then pass both to the service.

- [ ] **Step 3: Verify Recommendations GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_recommendations.py tests/test_api_p0.py -q
Pop-Location
```

Expected: pass.

---

### Task 4: AI Direct Command Injection TDD

**Files:**

* Modify: `backend/tests/test_orchestrator.py`
* Modify: `backend/app/services/orchestrator.py`
* Modify: `backend/app/api/ai.py`

- [ ] **Step 1: Add failing Direct Command injection test**

Add:

```python
def test_ai_direct_command_loop_optionally_injects_evidence_pack(tmp_path):
    runtime = _runtime_with_ai_case(tmp_path)
    prompts = []

    async def fake_llm(prompt: str, **_kwargs) -> str:
        prompts.append(prompt)
        return '{"action":"stop","summary":"review evidence pack","next_steps":[]}'

    result = asyncio.run(
        run_ai_direct_command_loop(
            runtime=runtime,
            case_id="CASE-20260624-ai",
            objective="检查 203.0.113.23",
            max_steps=1,
            use_evidence_pack=True,
            evidence_pack_query="203.0.113.23",
            llm_create_message=fake_llm,
        )
    )

    assert "evidence_pack" in prompts[0]
    assert result["evidence_pack"]["query"] == "203.0.113.23"
    assert result["evidence_pack"]["side_effects"]["executes_commands"] is False
```

Run:

```powershell
Push-Location backend
python -m pytest tests/test_orchestrator.py -q
Pop-Location
```

Expected RED: unexpected keyword argument `use_evidence_pack`.

- [ ] **Step 2: Implement Direct Command optional injection**

Change `run_ai_direct_command_loop` signature to include:

```python
use_evidence_pack: bool = False,
evidence_pack_query: str | None = None,
```

Retrieve Evidence Pack once before loop when enabled. Change `build_ai_command_loop_prompt` to accept `evidence_pack: dict[str, Any] | None = None` and include compact JSON when provided.

Add `evidence_pack` to `_loop_result` only when provided, and include it in context packet indirectly through the loop result only if this does not create new side effects. Keep command execution behavior unchanged.

Extend `DirectCommandLoopRequest` with the same optional fields and pass them through.

- [ ] **Step 3: Verify Direct Command GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_orchestrator.py tests/test_api_p0.py -q
Pop-Location
```

Expected: pass.

---

### Task 5: Frontend Controls and UI-State Tests

**Files:**

* Modify: `frontend/src/api/client.ts`
* Modify: `frontend/src/pages/InvestigationNotebook.tsx`
* Modify: `frontend/src/pages/AiRecommendations.tsx`
* Modify: `frontend/src/pages/CommandCenter.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Assert source includes:

* `retrieveEvidencePack`
* `/evidence-pack/retrieve`
* `Evidence Pack query`
* `检索 Evidence Pack`
* `使用 Evidence Pack context`
* `advisory / not confirmed`
* request fields `use_evidence_pack` and `evidence_pack_query`

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected RED: missing client function and UI strings.

- [ ] **Step 2: Implement frontend client and controls**

Add TypeScript interfaces:

```typescript
export interface EvidencePackRetrieveRequest {
  query: string;
  limit?: number;
  snippet_chars?: number;
}

export interface EvidencePackResult {
  rank: number;
  score: number;
  source_type: string;
  source_ref: string;
  title: string;
  rel_path: string;
  abs_path?: string;
  sha256?: string;
  evidence_ids: string[];
  matched_terms: string[];
  snippet: string;
  advisory: boolean;
  confirmed_fact: boolean;
}

export interface EvidencePackResponse {
  schema_version: string;
  case_id: string;
  query: string;
  limit: number;
  snippet_chars: number;
  results: EvidencePackResult[];
  side_effects: Record<string, boolean>;
  warnings: string[];
}
```

Add `retrieveEvidencePack(caseId, request)` using `POST /api/cases/${caseId}/evidence-pack/retrieve`.

Update AI request interfaces with:

```typescript
use_evidence_pack?: boolean;
evidence_pack_query?: string;
```

Notebook panel behavior:

* local query state defaults to empty;
* button disabled when query is blank;
* displays rank, score, source_ref, Evidence IDs, rel_path, snippet and advisory copy.

AI pages:

* checkbox toggles `use_evidence_pack`;
* optional query input;
* request sends query if non-empty, otherwise backend falls back to focus/objective.

- [ ] **Step 3: Verify frontend GREEN**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes and build exits 0. Existing Vite chunk-size warning is acceptable if exit code is 0.

---

### Task 6: Portable Smoke and Docs

**Files:**

* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `scripts/smoke_portable.py`
* Modify: `docs/design/09_AI_ORCHESTRATOR.md`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify after verification: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Add failing smoke helper keys**

Add required keys:

```text
evidence_pack_retrieve_status
evidence_pack_has_evidence_ref
evidence_pack_bounded
evidence_pack_no_credential_leak
evidence_pack_advisory_not_confirmed
evidence_pack_deterministic
evidence_pack_no_side_effect
evidence_pack_ai_recommendations_injected
evidence_pack_direct_command_injected
```

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected RED: missing smoke keys.

- [ ] **Step 2: Extend `scripts/smoke_portable.py`**

Add flow after scenario import and before AI recommendations:

* call Evidence Pack retrieval twice with query `203.0.113.23`;
* assert both responses have the same result source refs;
* assert results are bounded and advisory;
* create a credential-looking case artifact under a path that the retrieval allowlist would otherwise consider, then verify query for the secret value does not return it;
* call AI Recommendations with `use_evidence_pack=true`;
* call Direct Command Loop with `use_evidence_pack=true` using fake MiniMax responses;
* record smoke keys.

- [ ] **Step 3: Update docs**

Document:

* deterministic lexical Local RAG v1 in `09_AI_ORCHESTRATOR.md`;
* Notebook / AI / Command Center UI controls in `10_UI_WORKFLOW.md`;
* acceptance and smoke keys in `14_ACCEPTANCE_CRITERIA.md`;
* endpoint and AI request fields in `20_P0_FASTAPI_ENDPOINTS.md`;
* exact verification snapshot in `22_P0_STATUS_MATRIX.md` after all verification commands finish.

---

### Task 7: Verification and Checkpoint

**Files:**

* Create: `logs/release_checkpoints/<UTC>-p1-evidence-pack-retrieval/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-evidence-pack-retrieval/checkpoint.md`

- [ ] **Step 1: Focused backend and frontend verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_evidence_pack.py tests/test_recommendations.py tests/test_orchestrator.py tests/test_api_p0.py tests/test_smoke_portable_helpers.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

- [ ] **Step 2: Full backend regression**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

- [ ] **Step 3: Embedded portable build and smoke**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean `
  -EmbeddedZipPath build\downloads\python-3.12.10-embed-amd64.zip `
  -OutputDir build\embedded-python-runtime\python

scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable-evidence-pack.txt

cmd /c "python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-EVIDENCE-PACK-SMOKE > logs\release_checkpoints\latest-inputs\portable-smoke-evidence-pack.txt 2>&1"
```

- [ ] **Step 4: Hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260701-EVIDENCE-PACK-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

* `config` only contains `local.env.example`;
* smoke case path is `False`;
* no `LISTENING` output for port `8765`.

- [ ] **Step 5: Checkpoint**

Create checkpoint with:

* conclusion `p1_evidence_pack_retrieval_verified`;
* backend focused/full test evidence;
* frontend UI-state and build evidence;
* portable build and smoke evidence;
* hygiene evidence;
* smoke keys listed in Task 6;
* boundary statement: deterministic lexical retrieval, no embeddings/vector DB, no LLM in retrieval endpoint, optional AI injection only, no Graph/Task/Evidence/Command/Audit side effects from retrieval, no command restrictions, no approval gate, no default redaction.

---

## Self-Review

Spec coverage:

* deterministic retrieval service: Tasks 1 and 2
* API endpoint: Task 2
* AI optional injection: Tasks 3 and 4
* UI controls: Task 5
* portable smoke and docs: Task 6
* final verification and checkpoint: Task 7

Placeholder scan:

* The plan contains no open placeholders.
* All deferred features are explicit non-goals from the spec.

Type consistency:

* Service schema is `traceusb.evidence_pack.v1`.
* API endpoint is `/api/cases/{case_id}/evidence-pack/retrieve`.
* AI request fields are `use_evidence_pack` and `evidence_pack_query`.
* Smoke keys use `evidence_pack_*`.
