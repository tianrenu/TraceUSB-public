# Built-in Generic Mapping Templates v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add read-only sample-backed built-in generic Field Mapping templates that prefill the existing mapping UI without claiming real vendor support or bypassing Preview/Apply.

**Architecture:** Built-in templates are static product resources under `templates/mapping/builtin/`, loaded through a small backend service and exposed by a read-only global mapping API. The frontend lists them separately from case-local templates and applies them only as browser-side form prefill; durable case state remains the existing `import.mapping.applied` flow.

**Tech Stack:** Python + FastAPI backend, pytest, React + TypeScript + Ant Design frontend, Node UI-state tests, PowerShell portable build, Python portable smoke.

---

## File Structure

Create:

- `templates/mapping/builtin/BMAPT-firewall_log-boundary-cn-alt-v1.json`
- `templates/mapping/builtin/BMAPT-router_nat-generic-v1.json`
- `templates/mapping/builtin/BMAPT-dhcp-inventory-generic-v1.json`
- `backend/app/services/builtin_mapping_templates.py`
- `backend/tests/test_builtin_mapping_templates.py`

Modify:

- `backend/app/api/mapping.py`
- `backend/tests/test_launcher.py`
- `frontend/src/api/client.ts`
- `frontend/src/components/FieldMappingPanel.tsx`
- `frontend/src/pages/__tests__/ui-state.test.mjs`
- `scripts/build_portable.ps1`
- `scripts/smoke_portable.py`
- `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- `docs/design/10_UI_WORKFLOW.md`
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- `docs/design/21_PORTABLE_PACKAGING.md`
- `docs/design/22_P0_STATUS_MATRIX.md`

No git commits: this workspace is not a git repository. Use test output and plan checklist as the checkpoint record.

---

### Task 1: Backend Built-in Template Service and Resources

**Files:**

- Create: `templates/mapping/builtin/*.json`
- Create: `backend/app/services/builtin_mapping_templates.py`
- Create: `backend/tests/test_builtin_mapping_templates.py`

- [ ] **Step 1: Write failing backend service tests**

Create `backend/tests/test_builtin_mapping_templates.py` with tests covering valid built-ins, secret/case boundary, malformed warnings, schema mismatch warnings, and no case workspace writes.

Core test content:

```python
import json
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.builtin_mapping_templates import list_builtin_mapping_templates


def test_list_builtin_mapping_templates_returns_sample_backed_generic_templates():
    runtime = RuntimePaths.from_home(Path(__file__).resolve().parents[2])

    result = list_builtin_mapping_templates(runtime)

    ids = {item["template_id"] for item in result["templates"]}
    assert "BMAPT-firewall_log-boundary-cn-alt-v1" in ids
    assert "BMAPT-router_nat-generic-v1" in ids
    assert "BMAPT-dhcp-inventory-generic-v1" in ids
    assert result["canonical_schema_version"] == "v1"
    assert result["warnings"] == []
    for item in result["templates"]:
        assert item["source"] == "builtin"
        assert item["kind"] == "builtin_generic"
        assert item["verified_vendor"] is False
        assert item["canonical_schema_version"] == "v1"
        assert item["sample_basis"].startswith("samples/scenarios/")
        assert "not verified vendor support" in " ".join(item["warnings"])


def test_builtin_mapping_templates_do_not_contain_case_evidence_command_or_secret_data():
    runtime = RuntimePaths.from_home(Path(__file__).resolve().parents[2])

    result = list_builtin_mapping_templates(runtime)
    text = json.dumps(result, ensure_ascii=False)

    assert "case_id" not in text
    assert "source_evidence_id" not in text
    assert "normalized_rel_path" not in text
    assert "stored_abs_path" not in text
    assert "command_text" not in text
    assert "MiniMax_API_KEY" not in text
    assert "api_key" not in text.lower()


def test_builtin_mapping_templates_report_malformed_files_without_failing_valid(tmp_path):
    root = tmp_path
    builtin_dir = root / "templates" / "mapping" / "builtin"
    builtin_dir.mkdir(parents=True)
    (builtin_dir / "bad.json").write_text("{bad json", encoding="utf-8")
    (builtin_dir / "BMAPT-firewall_log-boundary-cn-alt-v1.json").write_text(
        (Path(__file__).resolve().parents[2] / "templates" / "mapping" / "builtin" / "BMAPT-firewall_log-boundary-cn-alt-v1.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = list_builtin_mapping_templates(RuntimePaths.from_home(root))

    assert [item["template_id"] for item in result["templates"]] == [
        "BMAPT-firewall_log-boundary-cn-alt-v1"
    ]
    assert len(result["warnings"]) == 1
    assert result["warnings"][0]["type"] == "builtin_mapping_template_load_failed"


def test_builtin_mapping_templates_report_schema_mismatch(tmp_path):
    root = tmp_path
    builtin_dir = root / "templates" / "mapping" / "builtin"
    builtin_dir.mkdir(parents=True)
    source = Path(__file__).resolve().parents[2] / "templates" / "mapping" / "builtin" / "BMAPT-firewall_log-boundary-cn-alt-v1.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload["canonical_schema_version"] = "v0"
    (builtin_dir / source.name).write_text(json.dumps(payload), encoding="utf-8")

    result = list_builtin_mapping_templates(RuntimePaths.from_home(root))

    assert result["templates"] == []
    assert result["warnings"][0]["type"] == "builtin_mapping_template_load_failed"
    assert "canonical schema version" in result["warnings"][0]["message"]
```

- [ ] **Step 2: Run focused test and confirm failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_builtin_mapping_templates.py -q
Pop-Location
```

Expected: FAIL because `app.services.builtin_mapping_templates` and template resources do not exist.

- [ ] **Step 3: Add template JSON resources**

Create the three JSON files under `templates/mapping/builtin/`.

Firewall alternate header template:

```json
{
  "template_id": "BMAPT-firewall_log-boundary-cn-alt-v1",
  "name": "Boundary Firewall CN Alternate Headers",
  "description": "Sample-backed generic mapping for TraceUSB synthetic boundary firewall alternate CSV.",
  "source": "builtin",
  "kind": "builtin_generic",
  "verified_vendor": false,
  "target_source_type": "firewall_log",
  "column_map": {
    "event_time": "事件时间",
    "protocol": "协议",
    "src_ip": "源地址",
    "src_port": "源端口",
    "dst_ip": "目的地址",
    "dst_port": "目的端口",
    "nat_src_ip": "NAT后地址"
  },
  "constants": {
    "timezone": "+08:00"
  },
  "time_format": "%Y/%m/%d %H:%M:%S",
  "canonical_schema_version": "v1",
  "sample_basis": "samples/scenarios/multi-hop-trace-001/15_boundary_firewall_vendor_alt.csv",
  "warnings": [
    "Generic sample template; not verified vendor support."
  ]
}
```

Router NAT generic template:

```json
{
  "template_id": "BMAPT-router_nat-generic-v1",
  "name": "Generic Router NAT Canonical CSV",
  "description": "Sample-backed generic mapping for TraceUSB synthetic router NAT canonical CSV.",
  "source": "builtin",
  "kind": "builtin_generic",
  "verified_vendor": false,
  "target_source_type": "router_nat",
  "column_map": {
    "event_time": "event_time",
    "inside_local_ip": "inside_local_ip",
    "inside_local_port": "inside_local_port",
    "inside_global_ip": "inside_global_ip",
    "inside_global_port": "inside_global_port",
    "outside_global_ip": "outside_global_ip",
    "outside_global_port": "outside_global_port",
    "protocol": "protocol"
  },
  "constants": {
    "timezone": "+08:00"
  },
  "time_format": "%Y-%m-%dT%H:%M:%S%z",
  "canonical_schema_version": "v1",
  "sample_basis": "samples/scenarios/multi-hop-trace-001/05_router_nat.csv",
  "warnings": [
    "Generic sample template; not verified vendor support."
  ]
}
```

DHCP inventory generic template:

```json
{
  "template_id": "BMAPT-dhcp-inventory-generic-v1",
  "name": "Generic DHCP Inventory Canonical CSV",
  "description": "Sample-backed generic mapping for TraceUSB synthetic DHCP inventory canonical CSV.",
  "source": "builtin",
  "kind": "builtin_generic",
  "verified_vendor": false,
  "target_source_type": "dhcp_inventory",
  "column_map": {
    "ip": "ip",
    "hostname": "hostname",
    "mac": "mac",
    "user": "user",
    "department": "department",
    "asset_owner": "asset_owner"
  },
  "constants": {},
  "time_format": null,
  "canonical_schema_version": "v1",
  "sample_basis": "samples/scenarios/multi-hop-trace-001/06_dhcp_inventory.csv",
  "warnings": [
    "Generic sample template; not verified vendor support."
  ]
}
```

- [ ] **Step 4: Implement backend service**

Create `backend/app/services/builtin_mapping_templates.py` with a dataclass-free dict-oriented service that returns API-ready dictionaries:

```python
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.field_mapping import CANONICAL_SCHEMA_VERSION
from app.services.nat_schema import get_nat_schema


BUILTIN_TEMPLATE_ID_RE = re.compile(r"^BMAPT-[A-Za-z0-9_.-]+$")


def list_builtin_mapping_templates(runtime: RuntimePaths) -> dict[str, Any]:
    template_dir = runtime.home / "templates" / "mapping" / "builtin"
    if not template_dir.is_dir():
        return {
            "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
            "templates": [],
            "warnings": [
                {
                    "type": "builtin_template_directory_missing",
                    "severity": "warning",
                    "message": f"Built-in mapping template directory not found: {template_dir}",
                }
            ],
        }

    templates: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for template_path in sorted(template_dir.glob("*.json")):
        try:
            templates.append(_load_builtin_template(template_path))
        except Exception as exc:
            warnings.append(
                {
                    "type": "builtin_mapping_template_load_failed",
                    "severity": "warning",
                    "message": str(exc),
                    "template_path": str(template_path),
                }
            )

    templates.sort(key=lambda item: (item["target_source_type"], item["name"]))
    return {
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "templates": templates,
        "warnings": warnings,
    }
```

The helper `_load_builtin_template` must:

- parse JSON object;
- require all fields from the spec;
- reject invalid `template_id`;
- reject `source != "builtin"`;
- reject `kind != "builtin_generic"`;
- reject `verified_vendor` other than `False`;
- reject schema mismatch;
- validate target source type and canonical fields;
- normalize `constants` and `column_map` to string dictionaries;
- normalize `time_format` to `None` or stripped string.

- [ ] **Step 5: Run focused backend service tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_builtin_mapping_templates.py -q
Pop-Location
```

Expected: PASS.

---

### Task 2: Backend API Endpoint

**Files:**

- Modify: `backend/app/api/mapping.py`
- Modify: `backend/tests/test_builtin_mapping_templates.py`

- [ ] **Step 1: Add failing API tests**

Append to `backend/tests/test_builtin_mapping_templates.py`:

```python
from fastapi.testclient import TestClient

from app.main import app


def test_api_lists_builtin_mapping_templates_without_case_or_secret(tmp_path, monkeypatch):
    secret_key = "builtin-template-secret-value-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(Path(__file__).resolve().parents[2]))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)

    response = client.get("/api/imports/mapping/builtin-templates")

    assert response.status_code == 200
    payload = response.json()
    assert payload["canonical_schema_version"] == "v1"
    assert len(payload["templates"]) >= 3
    assert any(
        item["template_id"] == "BMAPT-firewall_log-boundary-cn-alt-v1"
        for item in payload["templates"]
    )
    assert all(item["source"] == "builtin" for item in payload["templates"])
    assert all(item["kind"] == "builtin_generic" for item in payload["templates"])
    assert all(item["verified_vendor"] is False for item in payload["templates"])
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
    assert not (tmp_path / "cases").exists()
```

- [ ] **Step 2: Run API test and confirm failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_builtin_mapping_templates.py::test_api_lists_builtin_mapping_templates_without_case_or_secret -q
Pop-Location
```

Expected: FAIL with 404 for missing endpoint.

- [ ] **Step 3: Implement endpoint**

In `backend/app/api/mapping.py`:

- import `list_builtin_mapping_templates`;
- add `@schema_router.get("/builtin-templates")`;
- return `list_builtin_mapping_templates(resolve_runtime_paths())`;
- convert unexpected `ValueError` to HTTP 400 only if needed; the service should normally return warnings, not raise for bad individual templates.

Expected endpoint:

```python
@schema_router.get("/builtin-templates")
def builtin_mapping_templates():
    return list_builtin_mapping_templates(resolve_runtime_paths())
```

- [ ] **Step 4: Run focused backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_builtin_mapping_templates.py tests/test_field_mapping.py -q
Pop-Location
```

Expected: PASS.

---

### Task 3: Frontend API and UI Prefill

**Files:**

- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/components/FieldMappingPanel.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Append tests to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```js
test("API client exposes built-in generic mapping template contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface BuiltinMappingTemplateRecord/);
  assert.match(source, /source:\s*"builtin"/);
  assert.match(source, /kind:\s*"builtin_generic"/);
  assert.match(source, /verified_vendor:\s*false/);
  assert.match(source, /export async function listBuiltinMappingTemplates/);
  assert.match(source, /\/api\/imports\/mapping\/builtin-templates/);
});

test("FieldMappingPanel exposes built-in generic template controls and warning", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  assert.match(source, /listBuiltinMappingTemplates/);
  assert.match(source, /内置通用模板 \/ Built-in Generic Template/);
  assert.match(source, /非厂商认证|not verified vendor support/);
  assert.match(source, /builtinTemplateRows/);
  assert.match(source, /selectedBuiltinTemplateId/);
});

test("FieldMappingPanel applying built-in template only prefills and clears results", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const applyBuiltinSource =
    source.match(/const applySelectedBuiltinTemplate = \(\) => \{[\s\S]*?\n  \};/)?.[0] ?? "";

  assert.match(applyBuiltinSource, /form\.setFieldsValue/);
  assert.match(applyBuiltinSource, /setPreviewResult\(null\)/);
  assert.match(applyBuiltinSource, /setApplyResult\(null\)/);
  assert.doesNotMatch(applyBuiltinSource, /previewFieldMapping/);
  assert.doesNotMatch(applyBuiltinSource, /applyFieldMapping/);
});

test("FieldMappingPanel clears selected built-in template on Active Case change", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const effectSource =
    source.match(/useEffect\(\(\) => \{[\s\S]*?void loadEvidenceForCase\(caseId\);[\s\S]*?void loadTemplatesForCase\(caseId\);[\s\S]*?\}, \[caseId, form, loadEvidenceForCase, loadTemplatesForCase\]\);/)?.[0] ?? "";

  assert.match(effectSource, /setSelectedBuiltinTemplateId\(undefined\)/);
});
```

- [ ] **Step 2: Run UI-state tests and confirm failure**

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "built-in generic mapping template|FieldMappingPanel"
Pop-Location
```

Expected: FAIL because client types/functions and UI controls do not exist.

- [ ] **Step 3: Extend frontend client**

In `frontend/src/api/client.ts`, add:

```ts
export interface BuiltinMappingTemplateRecord {
  template_id: string;
  name: string;
  description: string;
  source: "builtin";
  kind: "builtin_generic";
  verified_vendor: false;
  target_source_type: MappingSourceType;
  column_map: Record<string, string>;
  constants: Record<string, string>;
  time_format?: string | null;
  canonical_schema_version: string;
  sample_basis: string;
  warnings: string[];
}

export interface BuiltinMappingTemplateListResponse {
  canonical_schema_version: string;
  templates: BuiltinMappingTemplateRecord[];
  warnings: Array<Record<string, unknown>>;
}

export async function listBuiltinMappingTemplates(): Promise<BuiltinMappingTemplateListResponse> {
  const response = await fetch("/api/imports/mapping/builtin-templates");
  return readJsonOrThrow<BuiltinMappingTemplateListResponse>(
    response,
    "built-in mapping templates"
  );
}
```

- [ ] **Step 4: Extend FieldMappingPanel state and loading**

In `frontend/src/components/FieldMappingPanel.tsx`:

- import `listBuiltinMappingTemplates` and `BuiltinMappingTemplateRecord`;
- add state:

```ts
const builtinTemplateRequestSeq = useRef(0);
const [builtinTemplateRows, setBuiltinTemplateRows] = useState<BuiltinMappingTemplateRecord[]>([]);
const [builtinTemplateLoading, setBuiltinTemplateLoading] = useState(false);
const [selectedBuiltinTemplateId, setSelectedBuiltinTemplateId] = useState<string | undefined>();
```

- add `loadBuiltinTemplates` using stale request guard;
- call `loadBuiltinTemplates` once in the same initial effect that loads mapping schema;
- on Active Case change, clear `selectedBuiltinTemplateId`, Preview, Apply, and errors, but do not clear `builtinTemplateRows`.

- [ ] **Step 5: Add built-in template selector and prefill function**

Add:

```ts
const applySelectedBuiltinTemplate = () => {
  if (!selectedBuiltinTemplateId) {
    setMappingError("请选择要套用的 Built-in Generic Template");
    return;
  }
  const payload = builtinTemplateRows.find(
    (item) => item.template_id === selectedBuiltinTemplateId
  );
  if (!payload) {
    setMappingError("Built-in Generic Template 不存在或尚未加载");
    return;
  }
  form.setFieldsValue({
    target_source_type: payload.target_source_type,
    timezone: payload.constants?.timezone ?? "",
    time_format: payload.time_format ?? "",
    column_map: payload.column_map
  });
  setTemplateName(payload.name);
  setPreviewResult(null);
  setApplyResult(null);
  setTemplateSaveResult(null);
  setMappingError(null);
  message.success(`${payload.template_id} 已套用为表单预填`);
};
```

Render before the case-local selector:

```tsx
<Alert
  type="warning"
  showIcon
  message="内置通用模板 / Built-in Generic Template"
  description="内置通用模板基于 TraceUSB synthetic samples 提供起步映射，不代表真实厂商认证 / not verified vendor support。套用后仍需 Preview 验证字段和时间。"
/>
```

Add a `Select` for built-in templates and an `Apply Built-in Template` button. The label should include `verified_vendor=false` and `sample_basis`.

- [ ] **Step 6: Run frontend focused tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "built-in generic mapping template|FieldMappingPanel"
Pop-Location
```

Expected: PASS.

---

### Task 4: Portable Packaging and Smoke Coverage

**Files:**

- Modify: `scripts/build_portable.ps1`
- Modify: `scripts/smoke_portable.py`
- Modify: `backend/tests/test_launcher.py`

- [ ] **Step 1: Add failing launcher contract tests**

Append to `backend/tests/test_launcher.py`:

```python
def test_build_portable_copies_builtin_mapping_templates():
    script = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")

    assert 'templates"\\) -Destination (Join-Path $outputRoot "templates"' in script or "templates" in script
    assert "mapping" in script
    assert "builtin" in script


def test_smoke_portable_checks_builtin_mapping_templates():
    script = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")

    assert "/api/imports/mapping/builtin-templates" in script
    assert "builtin_mapping_template_status" in script
    assert "builtin_mapping_template_verified_vendor_false" in script
    assert "builtin_mapping_template_prefill_preview_status" in script
```

- [ ] **Step 2: Run launcher focused tests and confirm failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py -q
Pop-Location
```

Expected: FAIL until build/smoke scripts are updated.

- [ ] **Step 3: Copy templates in portable build**

In `scripts/build_portable.ps1`, after copying `samples`, add:

```powershell
Copy-CleanDirectory -Source (Join-Path $repoRoot "templates") -Destination (Join-Path $outputRoot "templates") -OutputRoot $outputRoot
```

Update README smoke bullet list to mention:

```text
Built-in Generic Mapping Templates, Field Mapping Preview/Apply, and case-local Mapping Templates.
```

- [ ] **Step 4: Extend portable smoke API calls**

In `scripts/smoke_portable.py`, after `mapping_schema` is loaded:

```python
builtin_mapping_template_status, _, builtin_mapping_template_body = request(
    "GET",
    f"{BASE_URL}/api/imports/mapping/builtin-templates",
)
builtin_mapping_templates = json.loads(
    builtin_mapping_template_body.decode("utf-8")
)
firewall_builtin_template = next(
    (
        item
        for item in builtin_mapping_templates.get("templates", [])
        if item.get("template_id") == "BMAPT-firewall_log-boundary-cn-alt-v1"
    ),
    {},
)
```

Build `mapping_request` from the built-in template:

```python
mapping_request = {
    "evidence_id": mapping_import["evidence_id"],
    "target_source_type": firewall_builtin_template["target_source_type"],
    "column_map": firewall_builtin_template["column_map"],
    "constants": firewall_builtin_template["constants"],
    "time_format": firewall_builtin_template.get("time_format"),
    "preview_limit": 2,
}
```

Add a separate preview-only call before the existing preview/apply pair if needed:

```python
builtin_mapping_template_prefill_preview_status, _, builtin_mapping_template_prefill_preview_body = request(
    "POST",
    f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/preview",
    mapping_request,
)
builtin_mapping_template_prefill_preview = json.loads(
    builtin_mapping_template_prefill_preview_body.decode("utf-8")
)
```

Add checks:

```python
builtin_mapping_template_has_firewall_generic = bool(firewall_builtin_template)
builtin_mapping_template_labeled_generic = (
    firewall_builtin_template.get("source") == "builtin"
    and firewall_builtin_template.get("kind") == "builtin_generic"
)
builtin_mapping_template_verified_vendor_false = (
    firewall_builtin_template.get("verified_vendor") is False
)
builtin_mapping_template_has_sample_basis = bool(
    firewall_builtin_template.get("sample_basis")
)
builtin_mapping_template_prefill_requires_manual_apply = (
    builtin_mapping_template_prefill_preview_status == 200
    and not Path(home / "cases" / args.case_id / "config" / "mappings" / f"{firewall_builtin_template.get('template_id', '')}.json").exists()
)
```

Print new keys and include them in failure conditions.

- [ ] **Step 5: Run focused backend script tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py -q
Pop-Location
```

Expected: PASS.

---

### Task 5: Design Docs and Status Matrix

**Files:**

- Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update log import design**

In `docs/design/08_LOG_IMPORT_AND_PARSING.md`, after Case-Local Mapping Template v1, add a P1 subsection:

```markdown
### 4.3 P1 实现补充：Built-in Generic Mapping Template v1

P1 增加内置通用字段映射模板，用于对 sample-backed generic CSV 格式进行表单预填。

这些模板不是真实厂商认证模板，不挂厂商名，统一标记为 `builtin_generic` 和 `verified_vendor=false`。套用模板只预填 Field Mapping UI，仍必须 Preview 后再 Apply Mapping。
```

Keep real vendor templates, auto detection, AI guessing, batch mapping, transforms, and cross-case management as future.

- [ ] **Step 2: Update UI workflow**

In `docs/design/10_UI_WORKFLOW.md`, update the Log Import P0/P1 mapping paragraph to mention:

```text
P1 Built-in Generic Mapping Template v1 在 Field Mapping UI 中提供内置通用模板选择器。模板基于 TraceUSB synthetic samples，只做表单预填，不代表真实 vendor support。
```

- [ ] **Step 3: Update endpoint docs**

In `docs/design/20_P0_FASTAPI_ENDPOINTS.md`, add:

```markdown
`GET /api/imports/mapping/builtin-templates`

返回随包内置的通用 Field Mapping 模板。该 endpoint 只读，不需要 `case_id`，不读取或写入 case.db，不写 audit，不调用 MiniMax。模板必须标记 `source=builtin`、`kind=builtin_generic`、`verified_vendor=false`。
```

- [ ] **Step 4: Update packaging docs**

In `docs/design/21_PORTABLE_PACKAGING.md`, add `templates/mapping/builtin/` to portable layout and smoke keys:

```text
builtin_mapping_template_status=200
builtin_mapping_template_count>=3
builtin_mapping_template_verified_vendor_false=True
```

- [ ] **Step 5: Update status matrix as P1**

In `docs/design/22_P0_STATUS_MATRIX.md`:

- keep current P0 release-candidate snapshot intact;
- add a P1 note or row for `Built-in Generic Mapping Templates v1`;
- keep `true vendor template library`, auto detection, AI guessing, transforms, and cross-case management as future.

---

### Task 6: Verification

**Files:**

- All changed files.

- [ ] **Step 1: Run focused backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_builtin_mapping_templates.py tests/test_field_mapping.py tests/test_launcher.py -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 2: Run frontend UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: PASS.

- [ ] **Step 3: Run frontend build**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected: PASS, existing Vite chunk-size warning acceptable.

- [ ] **Step 4: Run backend full tests if focused suite passes**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Secret scan**

Run:

```powershell
rg -n "MiniMax_API_KEY=.+[A-Za-z0-9_-]{12,}" logs docs scripts backend config packaging launcher templates --glob "!frontend/node_modules/**" --glob "!build/**" --glob "!dist/**"
```

Expected: no real secret values. Example or test-only variable names are acceptable only if no key value is present.

---

## Self-Review

- Spec coverage: all requirements in `2026-06-29-built-in-generic-mapping-templates-v1-design.md` map to tasks above.
- No placeholders: this plan has concrete files, test commands, expected outcomes, endpoint names, smoke keys, and JSON shape.
- Type consistency: `BuiltinMappingTemplateRecord`, `BuiltinMappingTemplateListResponse`, `listBuiltinMappingTemplates`, and `/api/imports/mapping/builtin-templates` are named consistently across backend, frontend, smoke, and docs.
- Scope control: this plan does not add real vendor support, auto detection, AI guessing, transforms, command restrictions, approval gates, default redaction, or MiniMax dependency.
