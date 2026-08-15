# Header Auto Detection / Mapping Preview Assist v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic, read-only Header Assist for CSV Field Mapping so operators can prefill mapping forms from Evidence headers without LLM guessing or automatic Apply.

**Architecture:** Add a small backend suggestion service separate from `field_mapping.py`, backed by a deterministic alias table and existing NAT schema. Expose it through the existing mapping API router, then wire the frontend Field Mapping panel to call it and prefill the same form path used by templates. Preserve Preview -> Apply as the only write path.

**Tech Stack:** Python/FastAPI/SQLModel, React/Vite/TypeScript/Ant Design, existing portable smoke scripts.

**Repo note:** `D:\Projects\TraceUSB` is not currently a git repository. Replace commit steps with validation evidence and status-matrix updates.

---

## File Structure

- Create: `backend/app/services/mapping_header_aliases.py`
  - Header normalization and deterministic alias definitions.
- Create: `backend/app/services/mapping_suggest.py`
  - Read-only Evidence loading, CSV header extraction, scoring, and suggestion response.
- Create: `backend/tests/test_mapping_suggest.py`
  - Focused service/API tests and no-side-effect checks.
- Modify: `backend/app/api/mapping.py`
  - Add request model and `POST /api/cases/{case_id}/imports/mapping/suggest`.
- Modify: `frontend/src/api/client.ts`
  - Add request/response types and `suggestFieldMapping`.
- Modify: `frontend/src/components/FieldMappingPanel.tsx`
  - Add Header Assist state, button, handler, and result panel.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Add static UI/client contract assertions.
- Modify: `scripts/smoke_portable.py`
  - Add portable smoke call and keys for mapping suggestion.
- Modify docs:
  - `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  - `docs/design/10_UI_WORKFLOW.md`
  - `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - `docs/design/22_P0_STATUS_MATRIX.md`

---

### Task 1: Backend RED Tests For Mapping Suggest

**Files:**
- Create: `backend/tests/test_mapping_suggest.py`

- [ ] **Step 1: Add failing backend tests**

Create `backend/tests/test_mapping_suggest.py` with tests that import the not-yet-existing `suggest_field_mapping`.

Key test bodies:

```python
def test_suggest_firewall_headers_high_confidence_without_writes(tmp_path):
    runtime, case, imported = _import_csv(
        tmp_path,
        "CASE-20260630-suggest-firewall",
        "事件时间,协议,源地址,源端口,目的地址,目的端口,NAT后地址\n"
        "2026/06/24 02:14:31,TCP,10.10.0.1,49812,203.0.113.23,443,203.0.113.10\n",
    )

    result = suggest_field_mapping(runtime, case.case_id, imported.evidence_id)

    assert result["suggested_target_source_type"] == "firewall_log"
    assert result["suggested_confidence"] == "high"
    assert result["column_map"]["event_time"] == "事件时间"
    assert result["column_map"]["src_ip"] == "源地址"
    assert result["constants"] == {"timezone": "+08:00"}
    assert any("not verified vendor support" in item for item in result["warnings"])
    assert result["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
    }
    _assert_no_suggest_side_effects(case.case_dir_abs)
```

Also add tests for router NAT, DHCP inventory, unknown headers, non-CSV rejection, stale abs path recovery from rel path, and API secret boundary.

- [ ] **Step 2: Run focused tests and confirm RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_mapping_suggest.py -q
Pop-Location
```

Expected: FAIL because `app.services.mapping_suggest` does not exist.

---

### Task 2: Implement Header Alias Table

**Files:**
- Create: `backend/app/services/mapping_header_aliases.py`

- [ ] **Step 1: Add deterministic alias module**

Implement:

```python
from __future__ import annotations

import re

HEADER_ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "firewall_log": {
        "event_time": ("event_time", "time", "timestamp", "date_time", "访问时间", "事件时间", "时间"),
        "src_ip": ("src_ip", "source_ip", "source address", "src", "源地址", "源IP"),
        "src_port": ("src_port", "source_port", "源端口"),
        "dst_ip": ("dst_ip", "destination_ip", "destination address", "dst", "目的地址", "目的IP"),
        "dst_port": ("dst_port", "destination_port", "目的端口"),
        "protocol": ("protocol", "proto", "协议"),
        "nat_src_ip": ("nat_src_ip", "translated_src_ip", "nat源地址", "NAT后地址", "转换后源地址"),
    },
    "router_nat": {
        "event_time": ("event_time", "time", "timestamp", "事件时间", "时间"),
        "inside_local_ip": ("inside_local_ip", "local_ip", "inside local", "内网IP", "内部本地地址"),
        "inside_local_port": ("inside_local_port", "local_port", "内网端口", "内部本地端口"),
        "inside_global_ip": ("inside_global_ip", "global_ip", "inside global", "公网IP", "转换后地址"),
        "inside_global_port": ("inside_global_port", "global_port", "公网端口", "转换后端口"),
        "outside_global_ip": ("outside_global_ip", "remote_ip", "外部地址", "对端地址"),
        "outside_global_port": ("outside_global_port", "remote_port", "外部端口", "对端端口"),
        "protocol": ("protocol", "proto", "协议"),
    },
    "dhcp_inventory": {
        "ip": ("ip", "ip_address", "host_ip", "地址", "主机IP"),
        "hostname": ("hostname", "host", "computer_name", "主机名", "资产名称"),
        "mac": ("mac", "mac_address", "物理地址", "MAC地址"),
        "user": ("user", "username", "owner_user", "用户", "使用人"),
        "department": ("department", "dept", "部门"),
        "asset_owner": ("asset_owner", "owner", "负责人", "资产负责人"),
    },
}


def normalize_header(value: str) -> str:
    stripped = str(value or "").replace("\ufeff", "").strip().lower()
    return re.sub(r"[\s_\-:：/\\()\[\]{}.,，。]+", "", stripped)


def aliases_for_source_type(source_type: str) -> dict[str, tuple[str, ...]]:
    return HEADER_ALIASES.get(source_type, {})
```

- [ ] **Step 2: Run alias-adjacent focused tests**

Run the same focused backend test command. Expected: still FAIL because `mapping_suggest.py` is missing.

---

### Task 3: Implement Read-Only Suggest Service

**Files:**
- Create: `backend/app/services/mapping_suggest.py`

- [ ] **Step 1: Add service implementation**

Implement a service that:

- loads the case DB read-only through existing session usage;
- resolves Evidence path by `stored_rel_path` first, then `stored_abs_path`;
- rejects non-CSV using existing `detect_format`;
- reads headers with `csv.DictReader`;
- scores candidates from `NAT_SOURCE_SCHEMAS`;
- returns side-effect flags.

Important functions:

```python
def suggest_field_mapping(runtime: RuntimePaths, case_id: str, evidence_id: str) -> dict[str, Any]:
    ...

def _candidate_for_schema(schema: NatSourceSchema, source_headers: list[str]) -> dict[str, Any]:
    ...

def _confidence_for_counts(matched_required_count: int, required_count: int) -> str:
    ...
```

Keep the response shape aligned with the spec:

```python
"warnings": [
    "Generic sample-backed suggestion only; not verified vendor support.",
    "Header Assist only prefills the form; review Preview before Apply Mapping.",
]
```

- [ ] **Step 2: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_mapping_suggest.py -q
Pop-Location
```

Expected: service-level tests pass, API tests still fail until Task 4.

---

### Task 4: Expose Suggest API

**Files:**
- Modify: `backend/app/api/mapping.py`

- [ ] **Step 1: Add request model and endpoint**

Add:

```python
from app.services.mapping_suggest import suggest_field_mapping


class MappingSuggestRequest(BaseModel):
    evidence_id: str
    preview_limit: int = Field(default=20, ge=0, le=100)
```

Add under the case router:

```python
@case_router.post("/suggest")
def suggest_mapping(case_id: str, request: MappingSuggestRequest):
    try:
        return suggest_field_mapping(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            evidence_id=request.evidence_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 2: Run backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_mapping_suggest.py tests/test_field_mapping.py tests/test_builtin_mapping_templates.py -q
Pop-Location
```

Expected: PASS.

---

### Task 5: Frontend Client And UI-State RED/GREEN

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state assertions**

Add assertions for:

- `MappingSuggestRequest`
- `MappingSuggestResponse`
- `suggestFieldMapping`
- `/imports/mapping/suggest`
- `Header Assist`
- assist handler uses `form.setFieldsValue`
- assist handler does not call `previewFieldMapping` or `applyFieldMapping`.

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "Header Assist|mapping suggest"
Pop-Location
```

Expected: FAIL before client/component edits.

- [ ] **Step 2: Add client contract**

In `client.ts`, add the mapping suggest interfaces and:

```ts
export async function suggestFieldMapping(
  caseId: string,
  request: MappingSuggestRequest
): Promise<MappingSuggestResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/imports/mapping/suggest`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<MappingSuggestResponse>(response, "mapping suggest");
}
```

Run the same UI-state command. Expected: component assertions still fail.

---

### Task 6: Frontend Header Assist UI

**Files:**
- Modify: `frontend/src/components/FieldMappingPanel.tsx`

- [ ] **Step 1: Add state and handler**

Add imports/types:

```ts
suggestFieldMapping,
type MappingSuggestResponse
```

Add state:

```ts
const suggestRequestSeq = useRef(0);
const [suggestLoading, setSuggestLoading] = useState(false);
const [suggestResult, setSuggestResult] = useState<MappingSuggestResponse | null>(null);
```

Add handler:

```ts
const runHeaderAssist = async () => {
  const selectedEvidenceId = form.getFieldValue("evidence_id")?.trim();
  if (!selectedEvidenceId) {
    setMappingError("请选择源 Evidence 后再运行 Header Assist");
    return;
  }
  const requestSeq = suggestRequestSeq.current + 1;
  suggestRequestSeq.current = requestSeq;
  const requestCaseId = caseId;
  setSuggestLoading(true);
  setMappingError(null);
  try {
    const payload = await suggestFieldMapping(requestCaseId, {
      evidence_id: selectedEvidenceId,
      preview_limit: 20
    });
    if (suggestRequestSeq.current !== requestSeq || activeCaseRef.current !== requestCaseId) {
      return;
    }
    form.setFieldsValue({
      target_source_type: payload.suggested_target_source_type ?? "firewall_log",
      timezone: payload.constants?.timezone ?? "",
      time_format: payload.time_format ?? "",
      column_map: payload.column_map
    });
    setSuggestResult(payload);
    setPreviewResult(null);
    setApplyResult(null);
    setTemplateSaveResult(null);
    message.success("Header Assist 已预填表单，请运行 Preview 验证");
  } catch (currentError) {
    if (suggestRequestSeq.current !== requestSeq || activeCaseRef.current !== requestCaseId) {
      return;
    }
    setMappingError(currentError instanceof Error ? currentError.message : "mapping suggest failed");
  } finally {
    if (suggestRequestSeq.current === requestSeq && activeCaseRef.current === requestCaseId) {
      setSuggestLoading(false);
    }
  }
};
```

Ensure the handler does not call `previewFieldMapping` or `applyFieldMapping`.

- [ ] **Step 2: Add button and result panel**

Place a `Header Assist` button near `源 Evidence`, and render `HeaderAssistResultView` in the right column. The result view should display confidence, warnings, field suggestions, and the copy `Generic sample-backed; verified_vendor=false; not vendor-certified`.

- [ ] **Step 3: Run UI-state and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "Header Assist|mapping suggest"
npm run build
Pop-Location
```

Expected: PASS; build may retain existing Vite chunk-size warning only.

---

### Task 7: Portable Smoke Coverage

**Files:**
- Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add smoke call**

After existing mapping template smoke creates/imports a mappable CSV Evidence, call:

```python
mapping_suggest_response = requests.post(
    f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/suggest",
    json={"evidence_id": mapping_source_evidence_id, "preview_limit": 20},
    timeout=REQUEST_TIMEOUT_SECONDS,
)
record("mapping_suggest_status", mapping_suggest_response.status_code)
mapping_suggest = mapping_suggest_response.json()
record("mapping_suggest_has_source_type", bool(mapping_suggest.get("suggested_target_source_type")))
record("mapping_suggest_confidence_present", bool(mapping_suggest.get("suggested_confidence")))
record("mapping_suggest_column_map_present", bool(mapping_suggest.get("column_map")))
record("mapping_suggest_non_vendor_warning", "not verified vendor support" in " ".join(mapping_suggest.get("warnings", [])))
record("mapping_suggest_preview_apply_gate", "Preview before Apply" in " ".join(mapping_suggest.get("warnings", [])))
record("mapping_suggest_no_side_effect", mapping_suggest.get("side_effects", {}).get("writes_files") is False)
```

Use the script's existing helper names rather than inventing new HTTP or record helpers if they differ.

- [ ] **Step 2: Run smoke helper tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: PASS.

---

### Task 8: Documentation And Status Matrix

**Files:**
- Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update design docs**

Add P1 Header Assist v1 sections stating:

- deterministic read-only assist;
- no LLM;
- no automatic Preview/Apply;
- no verified vendor support;
- no Evidence/Graph/Task/Command/confirmed fact/audit side effects.

- [ ] **Step 2: Update status matrix after verification**

Add a new P1 incremental snapshot only after tests/smoke pass. Include backend focused tests, backend full tests if run, frontend UI-state, frontend build, portable build/smoke, and new smoke keys.

---

### Task 9: Full Verification

**Files:** no code edits unless failures reveal issues.

- [ ] **Step 1: Backend focused and full tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_mapping_suggest.py tests/test_field_mapping.py tests/test_builtin_mapping_templates.py -q
python -m pytest -q
Pop-Location
```

Expected: focused PASS and full backend PASS.

- [ ] **Step 2: Frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state PASS and build PASS with only existing Vite chunk-size warning.

- [ ] **Step 3: Embedded portable verification**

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
  --case-id CASE-20260630-SUGGEST-SMOKE
```

Expected: PASS and smoke keys include:

```text
mapping_suggest_status=200
mapping_suggest_has_source_type=True
mapping_suggest_confidence_present=True
mapping_suggest_column_map_present=True
mapping_suggest_no_side_effect=True
mapping_suggest_non_vendor_warning=True
mapping_suggest_preview_apply_gate=True
```

- [ ] **Step 4: Hygiene checks**

Run:

```powershell
Test-Path dist\TraceUSB-portable\cases\CASE-20260630-SUGGEST-SMOKE
Get-ChildItem dist\TraceUSB-portable\config
netstat -ano | Select-String ':8765.*LISTENING'
```

Expected:

- smoke case path is `False`;
- `config` only contains `local.env.example`;
- no `8765 LISTENING` process remains.

---

## Self-Review

- Spec coverage: covers service, API, UI, tests, smoke, docs, status matrix, no-side-effect boundaries.
- Placeholder scan: no TBD/TODO steps.
- Type consistency: backend uses `suggest_field_mapping`; frontend uses `suggestFieldMapping`; endpoint is `/api/cases/{case_id}/imports/mapping/suggest`.
- Scope check: one bounded P1 slice; no vendor library, no AI guessing, no auto-apply.
