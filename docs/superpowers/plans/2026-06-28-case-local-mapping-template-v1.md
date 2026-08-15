# Case-Local Mapping Template v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add case-local user-saved Field Mapping templates that can be saved, listed, fetched, and used to prefill the existing Field Mapping UI without bypassing Preview / Apply Mapping.

**Architecture:** Extend the existing `field_mapping.py` service with a template layer stored under `cases/<case_id>/config/mappings/templates/`. Add case-scoped FastAPI endpoints and frontend client/UI controls. Templates are reusable mapping rules only; they do not bind to `source_evidence_id`, do not create EvidenceRecord rows, do not write Graph/Task/Command, and do not bypass the existing preview/apply path.

**Tech Stack:** Python, FastAPI, Pydantic, SQLModel, pytest, React, Vite, TypeScript, Ant Design, Node UI-state tests, portable smoke.

---

## File Structure

- Modify: `backend/app/services/field_mapping.py`
  - Add `FieldMappingTemplateRequest`.
  - Add `save_mapping_template`, `list_mapping_templates`, `get_mapping_template`.
  - Add template JSON validation and safe path helpers.
- Modify: `backend/app/api/mapping.py`
  - Add Pydantic request model and template endpoints under `/api/cases/{case_id}/imports/mapping/templates`.
- Modify: `backend/tests/test_field_mapping.py`
  - Add service and API tests for save/list/get, audit, malformed template handling, case isolation, schema mismatch, and secret boundary.
- Modify: `frontend/src/api/client.ts`
  - Add template types and `saveMappingTemplate`, `listMappingTemplates`, `getMappingTemplate`.
- Modify: `frontend/src/components/FieldMappingPanel.tsx`
  - Add template loading, saving, applying-as-prefill, and state reset on Active Case changes.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Add source-level UI-state tests for template controls and guardrails.
- Modify: `scripts/smoke_portable.py`
  - Add template save/list/get calls after mapping apply.
  - Add smoke result keys and failure gates.
- Modify: `backend/tests/test_smoke_portable_helpers.py`
  - Add helper tests only if a new helper is introduced.
- Modify: docs:
  - `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  - `docs/design/10_UI_WORKFLOW.md`
  - `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - `docs/design/21_PORTABLE_PACKAGING.md`
  - `docs/design/22_P0_STATUS_MATRIX.md`

This workspace is not a Git repo, so plan steps use verification checkpoints instead of `git commit`.

---

### Task 1: Backend Template Service Tests

**Files:**
- Modify: `backend/tests/test_field_mapping.py`

- [ ] **Step 1: Add failing service tests**

Append tests after current mapping service tests:

```python
def test_save_mapping_template_writes_case_local_json_hash_and_audit(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260628-template")
    request = _mapping_request(imported.evidence_id)

    result = save_mapping_template(
        runtime,
        case.case_id,
        FieldMappingTemplateRequest(
            name="Firewall CN headers",
            target_source_type=request.target_source_type,
            column_map=request.column_map,
            constants=request.constants,
            time_format=request.time_format,
        ),
    )

    assert result["template_id"].startswith("MAPT-firewall_log-")
    assert result["template_rel_path"].startswith(
        f"cases/{case.case_id}/config/mappings/templates/"
    )
    assert len(result["template_sha256"]) == 64
    assert result["audit"]["action_type"] == "mapping.template.saved"
    template = json.loads(Path(result["template_abs_path"]).read_text(encoding="utf-8"))
    assert template["name"] == "Firewall CN headers"
    assert template["target_source_type"] == "firewall_log"
    assert template["column_map"] == request.column_map
    assert template["constants"] == {"timezone": "+08:00"}
    assert template["canonical_schema_version"] == "v1"
    forbidden = json.dumps(template, ensure_ascii=False)
    assert "source_evidence_id" not in forbidden
    assert "normalized_rel_path" not in forbidden
    assert imported.sha256 not in forbidden

    with create_session(case.case_dir_abs / "case.db") as session:
        audit = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "mapping.template.saved"
            )
        ).one()
        details = json.loads(audit.details_json)
        assert details["template_id"] == result["template_id"]
        assert details["template_rel_path"] == result["template_rel_path"]
```

Add imports:

```python
from app.services.field_mapping import (
    FieldMappingRequest,
    FieldMappingTemplateRequest,
    apply_field_mapping,
    get_mapping_template,
    list_mapping_templates,
    load_normalized_mapping_rows,
    preview_field_mapping,
    save_mapping_template,
)
```

- [ ] **Step 2: Add list/get and validation tests**

Add tests:

```python
def test_list_and_get_mapping_templates_are_case_local_and_ignore_profiles(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260628-template-list")
    request = _mapping_request(imported.evidence_id)
    saved = save_mapping_template(
        runtime,
        case.case_id,
        FieldMappingTemplateRequest(
            name="Firewall CN headers",
            target_source_type=request.target_source_type,
            column_map=request.column_map,
            constants=request.constants,
            time_format=request.time_format,
        ),
    )
    apply_field_mapping(runtime, case.case_id, request)

    listed = list_mapping_templates(runtime, case.case_id)
    fetched = get_mapping_template(runtime, case.case_id, saved["template_id"])

    assert [item["template_id"] for item in listed["templates"]] == [saved["template_id"]]
    assert listed["warnings"] == []
    assert fetched["template_id"] == saved["template_id"]
    assert fetched["column_map"] == request.column_map
    assert fetched["constants"] == {"timezone": "+08:00"}
    assert fetched["time_format"] == "%Y/%m/%d %H:%M:%S"


def test_list_mapping_templates_reports_malformed_templates_without_failing_valid(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260628-template-bad")
    request = _mapping_request(imported.evidence_id)
    saved = save_mapping_template(
        runtime,
        case.case_id,
        FieldMappingTemplateRequest(
            name="Firewall CN headers",
            target_source_type=request.target_source_type,
            column_map=request.column_map,
            constants=request.constants,
            time_format=request.time_format,
        ),
    )
    bad_path = case.case_dir_abs / "config" / "mappings" / "templates" / "bad.json"
    bad_path.write_text("{bad json", encoding="utf-8")

    listed = list_mapping_templates(runtime, case.case_id)

    assert [item["template_id"] for item in listed["templates"]] == [saved["template_id"]]
    assert len(listed["warnings"]) == 1
    assert listed["warnings"][0]["type"] == "mapping_template_load_failed"
    assert "bad.json" in listed["warnings"][0]["template_path"]


def test_get_mapping_template_rejects_schema_mismatch(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260628-template-schema")
    request = _mapping_request(imported.evidence_id)
    saved = save_mapping_template(
        runtime,
        case.case_id,
        FieldMappingTemplateRequest(
            name="Firewall CN headers",
            target_source_type=request.target_source_type,
            column_map=request.column_map,
            constants=request.constants,
            time_format=request.time_format,
        ),
    )
    path = Path(saved["template_abs_path"])
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["canonical_schema_version"] = "v0"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match="canonical schema version"):
        get_mapping_template(runtime, case.case_id, saved["template_id"])
```

- [ ] **Step 3: Run tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py -q
Pop-Location
```

Expected: FAIL because `FieldMappingTemplateRequest`, `save_mapping_template`, `list_mapping_templates`, and `get_mapping_template` do not exist.

---

### Task 2: Backend Template Service Implementation

**Files:**
- Modify: `backend/app/services/field_mapping.py`

- [ ] **Step 1: Implement template dataclass and helpers**

Add near `FieldMappingRequest`:

```python
@dataclass(frozen=True)
class FieldMappingTemplateRequest:
    name: str
    target_source_type: str
    column_map: dict[str, str]
    constants: dict[str, str] | None = None
    time_format: str | None = None
```

Add public functions:

```python
def save_mapping_template(runtime: RuntimePaths, case_id: str, request: FieldMappingTemplateRequest) -> dict[str, Any]:
    ...

def list_mapping_templates(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    ...

def get_mapping_template(runtime: RuntimePaths, case_id: str, template_id: str) -> dict[str, Any]:
    ...
```

Implementation requirements:

- Use `_require_case_db(runtime, case_id)`.
- Use `get_nat_schema(request.target_source_type)`.
- Reuse unknown canonical field validation from `_build_mapping_context`.
- Generate deterministic `template_id` with prefix `MAPT-`.
- Write JSON to `case_dir / "config" / "mappings" / "templates" / f"{template_id}.json"`.
- Return `template_abs_path`, `template_rel_path`, `template_sha256`.
- Write `mapping.template.saved` audit.
- Never include source Evidence fields.

- [ ] **Step 2: Run backend field mapping tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py -q
Pop-Location
```

Expected: PASS for service tests or fail only on API tests not yet added.

---

### Task 3: Backend Template API

**Files:**
- Modify: `backend/app/api/mapping.py`
- Modify: `backend/tests/test_field_mapping.py`

- [ ] **Step 1: Add failing API tests**

Add to `backend/tests/test_field_mapping.py`:

```python
def test_api_mapping_template_save_list_get_and_secret_boundary(tmp_path, monkeypatch):
    secret_key = "mapping-template-secret-value-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260628-template-api",
            "name": "Mapping Template API Case",
            "customer_name": "Synthetic Lab",
        },
    )

    request = {
        "name": "Firewall CN headers",
        "target_source_type": "firewall_log",
        "column_map": {
            "event_time": "事件时间",
            "protocol": "协议",
            "src_ip": "源地址",
            "src_port": "源端口",
            "dst_ip": "目的地址",
            "dst_port": "目的端口",
            "nat_src_ip": "NAT后地址",
        },
        "constants": {"timezone": "+08:00"},
        "time_format": "%Y/%m/%d %H:%M:%S",
    }

    saved = client.post(
        "/api/cases/CASE-20260628-template-api/imports/mapping/templates",
        json=request,
    )
    assert saved.status_code == 200
    saved_payload = saved.json()
    assert saved_payload["template_id"].startswith("MAPT-firewall_log-")
    assert saved_payload["template_rel_path"].startswith(
        "cases/CASE-20260628-template-api/config/mappings/templates/"
    )
    assert saved_payload["audit"]["action_type"] == "mapping.template.saved"
    assert secret_key not in saved.text
    assert "MiniMax_API_KEY" not in saved.text

    listed = client.get(
        "/api/cases/CASE-20260628-template-api/imports/mapping/templates"
    )
    assert listed.status_code == 200
    assert listed.json()["templates"][0]["template_id"] == saved_payload["template_id"]
    assert listed.json()["warnings"] == []

    fetched = client.get(
        f"/api/cases/CASE-20260628-template-api/imports/mapping/templates/{saved_payload['template_id']}"
    )
    assert fetched.status_code == 200
    assert fetched.json()["column_map"]["event_time"] == "事件时间"
    assert secret_key not in fetched.text
    assert "MiniMax_API_KEY" not in fetched.text
```

- [ ] **Step 2: Verify API tests fail**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py::test_api_mapping_template_save_list_get_and_secret_boundary -q
Pop-Location
```

Expected: FAIL with 404 for missing endpoint or import error.

- [ ] **Step 3: Implement API endpoints**

In `backend/app/api/mapping.py`:

- Add `MappingTemplateRequest` Pydantic model.
- Import service functions.
- Add:
  - `@case_router.post("/templates")`
  - `@case_router.get("/templates")`
  - `@case_router.get("/templates/{template_id}")`
- Map `FileNotFoundError` to 404 and `ValueError` to 400.

- [ ] **Step 4: Run focused backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py tests/test_nat_trace.py -q
Pop-Location
```

Expected: PASS.

---

### Task 4: Frontend API and UI-State Tests

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/components/FieldMappingPanel.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Add tests to `ui-state.test.mjs`:

```javascript
test("API client exposes Field Mapping template contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface MappingTemplateRequest/);
  assert.match(source, /export interface MappingTemplateRecord/);
  assert.match(source, /export interface MappingTemplateListResponse/);
  assert.match(source, /export async function saveMappingTemplate/);
  assert.match(source, /export async function listMappingTemplates/);
  assert.match(source, /export async function getMappingTemplate/);
  assert.match(source, /imports\/mapping\/templates/);
});

test("FieldMappingPanel exposes case-local template save and apply controls", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  assert.match(source, /saveMappingTemplate/);
  assert.match(source, /listMappingTemplates/);
  assert.match(source, /getMappingTemplate/);
  assert.match(source, /套用模板 \/ Apply Template/);
  assert.match(source, /保存模板 \/ Save Template/);
  assert.match(source, /Template Rel Path/);
  assert.match(source, /Template SHA256/);
  assert.match(source, /模板只会预填字段映射/);
});

test("FieldMappingPanel applying template only prefills and clears results", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const applyTemplateSource =
    source.match(/const applySelectedTemplate = async \(\) => \{[\s\S]*?\n  \};/)?.[0] ?? "";

  assert.match(applyTemplateSource, /getMappingTemplate/);
  assert.match(applyTemplateSource, /form\.setFieldsValue/);
  assert.match(applyTemplateSource, /setPreviewResult\(null\)/);
  assert.match(applyTemplateSource, /setApplyResult\(null\)/);
  assert.doesNotMatch(applyTemplateSource, /previewFieldMapping/);
  assert.doesNotMatch(applyTemplateSource, /applyFieldMapping/);
});
```

- [ ] **Step 2: Verify UI-state tests fail**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL because template API/UI controls do not exist.

---

### Task 5: Frontend Implementation

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/components/FieldMappingPanel.tsx`

- [ ] **Step 1: Add client types and API functions**

In `client.ts`, add:

```ts
export interface MappingTemplateRequest {
  name: string;
  target_source_type: MappingSourceType;
  column_map: Record<string, string>;
  constants: Record<string, string>;
  time_format?: string;
}

export interface MappingTemplateRecord extends MappingTemplateRequest {
  case_id: string;
  template_id: string;
  canonical_schema_version: string;
  created_at: string;
  template_abs_path: string;
  template_rel_path: string;
  template_sha256: string;
  audit?: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface MappingTemplateListResponse {
  case_id: string;
  templates: MappingTemplateRecord[];
  warnings: Array<Record<string, unknown>>;
}
```

Add:

```ts
export async function saveMappingTemplate(
  caseId: string,
  request: MappingTemplateRequest
): Promise<MappingTemplateRecord> { ... }

export async function listMappingTemplates(caseId: string): Promise<MappingTemplateListResponse> { ... }

export async function getMappingTemplate(caseId: string, templateId: string): Promise<MappingTemplateRecord> { ... }
```

- [ ] **Step 2: Add FieldMappingPanel state and controls**

Add imports:

```ts
saveMappingTemplate,
listMappingTemplates,
getMappingTemplate,
type MappingTemplateRecord,
type MappingTemplateListResponse,
type MappingTemplateRequest
```

Add state:

```ts
const [templateRows, setTemplateRows] = useState<MappingTemplateRecord[]>([]);
const [templateLoading, setTemplateLoading] = useState(false);
const [templateSaving, setTemplateSaving] = useState(false);
const [templateName, setTemplateName] = useState("");
const [selectedTemplateId, setSelectedTemplateId] = useState<string | undefined>();
const [templateSaveResult, setTemplateSaveResult] = useState<MappingTemplateRecord | null>(null);
```

Add `loadTemplatesForCase`, `saveCurrentTemplate`, and `applySelectedTemplate`.

Template save builds from current form with `buildMappingRequest(values)` then strips `evidence_id` and `preview_limit`.

Template apply calls `getMappingTemplate`, then:

```ts
form.setFieldsValue({
  target_source_type: payload.target_source_type,
  timezone: payload.constants?.timezone ?? "",
  time_format: payload.time_format ?? "",
  column_map: payload.column_map
});
setPreviewResult(null);
setApplyResult(null);
setMappingError(null);
```

It must not call `previewFieldMapping` or `applyFieldMapping`.

- [ ] **Step 3: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state tests pass and build succeeds. Existing Vite chunk-size warning is acceptable.

---

### Task 6: Portable Smoke

**Files:**
- Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add template smoke calls**

After existing `mapping_apply_status`, call:

```python
mapping_template_request = {
    "name": "Smoke firewall CN template",
    "target_source_type": "firewall_log",
    "column_map": mapping_request["column_map"],
    "constants": mapping_request["constants"],
    "time_format": mapping_request["time_format"],
}
mapping_template_save_status, _, mapping_template_save_body = request(...)
mapping_template_list_status, _, mapping_template_list_body = request(...)
mapping_template_get_status, _, mapping_template_get_body = request(...)
```

Parse response bodies and compute:

- `mapping_template_list_has_saved`
- `mapping_template_has_no_source_evidence`
- `mapping_template_audit_present`

- [ ] **Step 2: Add result keys and failure gates**

Add keys:

```python
"mapping_template_save_status": mapping_template_save_status,
"mapping_template_list_status": mapping_template_list_status,
"mapping_template_list_has_saved": mapping_template_list_has_saved,
"mapping_template_get_status": mapping_template_get_status,
"mapping_template_has_no_source_evidence": mapping_template_has_no_source_evidence,
"mapping_template_audit_present": mapping_template_audit_present,
```

Gate failure when any are false or non-200.

- [ ] **Step 3: Run smoke helper tests if helper changed**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: PASS.

---

### Task 7: Documentation and Status Matrix

**Files:**
- Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update design docs**

Add Case-Local Mapping Template v1 to:

- log import/mapping workflow
- UI Field Mapping section
- FastAPI endpoint list
- portable smoke list

- [ ] **Step 2: Update status matrix after verification only**

Add verified row only after tests/smoke pass:

```markdown
| Case-Local Mapping Template v1 | `POST/GET /api/cases/{case_id}/imports/mapping/templates...` | `backend/tests/test_field_mapping.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, portable smoke | `mapping_template_save_status=200`, `mapping_template_list_has_saved=True`, `mapping_template_has_no_source_evidence=True`, `mapping_template_audit_present=True` | verified |
```

Keep future gap wording:

```text
Built-in vendor template library, auto detection, batch mapping, regex/split/merge transforms, and cross-case profile management remain future.
```

---

### Task 8: Final Verification

**Files:**
- No code edits unless verification fails.

- [ ] **Step 1: Backend focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py tests/test_nat_trace.py tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 2: Frontend focused tests/build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: PASS. Existing chunk-size warning is acceptable.

- [ ] **Step 3: Backend full regression**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 4: Build portable package**

Run:

```powershell
scripts\build_portable.ps1 -Clean
```

Expected: exit 0.

- [ ] **Step 5: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-MAPT-SMOKE
```

Expected: PASS with mapping template keys.

- [ ] **Step 6: Hygiene checks**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-MAPT-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

- `config` only contains `local.env.example`.
- Smoke case path returns `False`.
- No `8765` LISTENING output.

- [ ] **Step 7: Secret scan**

Run:

```powershell
rg -n "MiniMax_API_KEY=|sk-[A-Za-z0-9_-]{20,}|api[_-]?key\\s*[:=]\\s*[^\\s]+" . -g "!frontend/node_modules/**" -g "!frontend/dist/**" -g "!dist/**" -g "!backend/**/__pycache__/**"
```

Expected: no real secret values. Fake test values may appear and must be confirmed synthetic.

