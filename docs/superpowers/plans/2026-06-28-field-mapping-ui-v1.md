# Field Mapping UI v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose the existing backend Vendor Field Mapping Profile v1 through a minimal Log Import UI, backed by a backend canonical schema endpoint.

**Architecture:** Keep the backend mapping behavior deterministic and unchanged except for a read-only schema endpoint. Add typed frontend client functions, mount a focused `FieldMappingPanel` inside `LogImport.tsx`, and preserve derived artifact semantics by displaying normalized CSV as a derived file sourced from the original Evidence ID.

**Tech Stack:** Python + FastAPI + pytest; React + Vite + TypeScript + Ant Design; source-inspection UI-state tests; existing portable smoke script.

---

## Scope Check

This plan implements one bounded slice:

- `GET /api/imports/mapping/schema`
- frontend mapping client functions
- minimal Field Mapping UI in Log Import
- UI-state tests, focused backend tests, docs, portable smoke key

It does not add auto vendor detection, AI mapping, templates, batch mapping, complex transforms, EvidenceRecord creation for normalized artifacts, command restrictions, approval gates, default redaction, or MiniMax calls.

`D:\Projects\TraceUSB` is currently not a Git repository. Any "commit" step is replaced by a status note in the final handoff; do not run fake commit commands.

## File Structure

- Modify `backend/app/api/mapping.py`
  - Add aggregate router shape so existing case-scoped preview/apply endpoints remain unchanged.
  - Add global read-only schema endpoint under `/api/imports/mapping/schema`.

- Modify `backend/tests/test_field_mapping.py`
  - Add focused API test proving schema endpoint serializes `NAT_SOURCE_SCHEMAS`, is case-independent, and does not expose MiniMax secret names or values.

- Modify `frontend/src/api/client.ts`
  - Add mapping schema, preview, and apply TypeScript interfaces.
  - Add `getMappingSchema()`, `previewFieldMapping()`, and `applyFieldMapping()`.

- Create `frontend/src/components/FieldMappingPanel.tsx`
  - Encapsulate Evidence selection, canonical field mapping form, preview, apply, validation summary, and apply result display.

- Modify `frontend/src/pages/LogImport.tsx`
  - Import and mount `FieldMappingPanel` as the third tab: `字段映射 / Field Mapping`.

- Modify `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Add source-inspection tests for API client contract and Log Import Field Mapping UI semantics.

- Modify `scripts/smoke_portable.py`
  - Call `/api/imports/mapping/schema`.
  - Print and enforce `mapping_schema_status=200`.

- Modify docs:
  - `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  - `docs/design/10_UI_WORKFLOW.md`
  - `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - `docs/design/21_PORTABLE_PACKAGING.md`
  - `docs/design/22_P0_STATUS_MATRIX.md`

---

### Task 1: Backend Mapping Schema Endpoint

**Files:**
- Modify: `backend/app/api/mapping.py`
- Test: `backend/tests/test_field_mapping.py`

- [ ] **Step 1: Add the failing backend API test**

Append this test to `backend/tests/test_field_mapping.py`:

```python
def test_api_mapping_schema_serializes_nat_schema_without_case_or_secret(tmp_path, monkeypatch):
    secret_key = "mapping-schema-secret-value-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)

    response = client.get("/api/imports/mapping/schema")

    assert response.status_code == 200
    payload = response.json()
    assert payload["canonical_schema_version"] == "v1"
    assert set(payload["source_types"]) == {"firewall_log", "router_nat", "dhcp_inventory"}

    firewall = payload["source_types"]["firewall_log"]
    assert firewall["source_type"] == "firewall_log"
    assert firewall["required_for_import"] == [
        "event_time",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "protocol",
    ]
    assert firewall["normalized_csv_fields"] == [
        "event_time",
        "timezone",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "nat_src_ip",
        "protocol",
    ]
    assert "timezone" in firewall["optional"]

    router_nat = payload["source_types"]["router_nat"]
    assert "inside_local_ip" in router_nat["required_for_import"]
    assert "inside_global_port" in router_nat["normalized_csv_fields"]

    dhcp = payload["source_types"]["dhcp_inventory"]
    assert dhcp["required_for_import"] == ["ip"]
    assert "asset_owner" in dhcp["normalized_csv_fields"]

    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
    assert not (tmp_path / "cases").exists()
```

- [ ] **Step 2: Run the focused failing test**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py::test_api_mapping_schema_serializes_nat_schema_without_case_or_secret -q
Pop-Location
```

Expected result: FAIL with `404 Not Found` for `/api/imports/mapping/schema`.

- [ ] **Step 3: Implement the schema endpoint**

Replace `backend/app/api/mapping.py` with:

```python
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.settings import resolve_runtime_paths
from app.services.field_mapping import (
    FieldMappingRequest,
    apply_field_mapping,
    preview_field_mapping,
)
from app.services.nat_schema import NAT_SOURCE_SCHEMAS, NatSourceSchema


router = APIRouter(tags=["imports"])
case_router = APIRouter(prefix="/api/cases/{case_id}/imports/mapping")
schema_router = APIRouter(prefix="/api/imports/mapping")


class MappingRequest(BaseModel):
    evidence_id: str
    target_source_type: str
    column_map: dict[str, str]
    constants: dict[str, str] = Field(default_factory=dict)
    time_format: str | None = None
    preview_limit: int = Field(default=20, ge=0, le=100)


@schema_router.get("/schema")
def mapping_schema():
    return {
        "canonical_schema_version": "v1",
        "source_types": {
            source_type: _serialize_schema(schema)
            for source_type, schema in NAT_SOURCE_SCHEMAS.items()
        },
    }


@case_router.post("/preview")
def preview_mapping(case_id: str, request: MappingRequest):
    try:
        return preview_field_mapping(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            request=_to_service_request(request),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@case_router.post("/apply")
def apply_mapping(case_id: str, request: MappingRequest):
    try:
        return apply_field_mapping(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            request=_to_service_request(request),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _serialize_schema(schema: NatSourceSchema) -> dict[str, object]:
    return {
        "source_type": schema.source_type,
        "required_for_import": list(schema.required_for_import),
        "consumed_by_nat_trace": list(schema.consumed_by_nat_trace),
        "optional": list(schema.optional),
        "normalized_csv_fields": list(schema.normalized_csv_fields),
    }


def _to_service_request(request: MappingRequest) -> FieldMappingRequest:
    return FieldMappingRequest(
        evidence_id=request.evidence_id,
        target_source_type=request.target_source_type,
        column_map=request.column_map,
        constants=request.constants,
        time_format=request.time_format,
        preview_limit=request.preview_limit,
    )


router.include_router(schema_router)
router.include_router(case_router)
```

- [ ] **Step 4: Run the focused backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py::test_api_mapping_schema_serializes_nat_schema_without_case_or_secret tests/test_field_mapping.py::test_api_preview_and_apply_happy_path_and_errors -q
Pop-Location
```

Expected result: PASS.

---

### Task 2: Frontend API Client Contract

**Files:**
- Modify: `frontend/src/api/client.ts`
- Test: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing source-inspection test for mapping API client**

Append this test to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes Field Mapping schema preview and apply contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export type MappingSourceType/);
  assert.match(source, /export interface MappingSourceSchema/);
  assert.match(source, /export interface MappingSchemaResponse/);
  assert.match(source, /export interface MappingRequest/);
  assert.match(source, /export interface MappingPreviewResponse/);
  assert.match(source, /export interface MappingApplyResponse/);
  assert.match(source, /export async function getMappingSchema/);
  assert.match(source, /\/api\/imports\/mapping\/schema/);
  assert.match(source, /export async function previewFieldMapping/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/imports\/mapping\/preview/);
  assert.match(source, /export async function applyFieldMapping/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/imports\/mapping\/apply/);
});
```

- [ ] **Step 2: Run the failing frontend UI-state test**

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "API client exposes Field Mapping"
Pop-Location
```

Expected result: FAIL because the mapping client symbols do not exist.

- [ ] **Step 3: Add mapping types to `client.ts`**

Insert this block after `ImportSourceTypesResponse` in `frontend/src/api/client.ts`:

```ts
export type MappingSourceType = "firewall_log" | "router_nat" | "dhcp_inventory";

export interface MappingSourceSchema {
  source_type: MappingSourceType;
  required_for_import: string[];
  consumed_by_nat_trace: string[];
  optional: string[];
  normalized_csv_fields: string[];
}

export interface MappingSchemaResponse {
  canonical_schema_version: string;
  source_types: Record<MappingSourceType, MappingSourceSchema>;
}

export interface MappingRequest {
  evidence_id: string;
  target_source_type: MappingSourceType;
  column_map: Record<string, string>;
  constants: Record<string, string>;
  time_format?: string;
  preview_limit: number;
}

export interface MappingTimeParseWarning {
  line_number?: number;
  value?: string;
  time_format?: string;
  error?: string;
  [key: string]: unknown;
}

export interface MappingPreviewResponse {
  case_id: string;
  source_evidence_id: string;
  target_source_type: MappingSourceType;
  preview_rows: Record<string, unknown>[];
  missing_required_fields: string[];
  unknown_canonical_fields: string[];
  missing_source_columns: string[];
  unmapped_source_columns: string[];
  time_parse_warnings: MappingTimeParseWarning[];
  row_count_total: number;
  row_count_previewed: number;
  source_sha256?: string;
}

export interface MappingApplyResponse extends MappingPreviewResponse {
  profile_id: string;
  normalized_abs_path: string;
  normalized_rel_path: string;
  normalized_sha256: string;
  profile_abs_path: string;
  profile_rel_path: string;
  profile_sha256: string;
  row_count: number;
  lineage: {
    kind: string;
    source_evidence_id: string;
  };
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}
```

- [ ] **Step 4: Add mapping client functions**

Insert these functions after `listImportSourceTypes()` in `frontend/src/api/client.ts`:

```ts
export async function getMappingSchema(): Promise<MappingSchemaResponse> {
  const response = await fetch("/api/imports/mapping/schema");
  return readJsonOrThrow<MappingSchemaResponse>(response, "mapping schema");
}

export async function previewFieldMapping(
  caseId: string,
  request: MappingRequest
): Promise<MappingPreviewResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/imports/mapping/preview`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<MappingPreviewResponse>(response, "mapping preview");
}

export async function applyFieldMapping(
  caseId: string,
  request: MappingRequest
): Promise<MappingApplyResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/imports/mapping/apply`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<MappingApplyResponse>(response, "mapping apply");
}
```

- [ ] **Step 5: Run the API client UI-state test**

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "API client exposes Field Mapping"
Pop-Location
```

Expected result: PASS.

---

### Task 3: Field Mapping Panel UI-State Tests

**Files:**
- Create: `frontend/src/components/FieldMappingPanel.tsx`
- Modify: `frontend/src/pages/LogImport.tsx`
- Test: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests for Log Import Field Mapping**

Append these tests to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("LogImport mounts minimal Field Mapping panel", () => {
  const source = readPageSource("LogImport.tsx");

  assert.match(source, /import FieldMappingPanel from "\.\.\/components\/FieldMappingPanel"/);
  assert.match(source, /字段映射 \/ Field Mapping/);
  assert.match(source, /<FieldMappingPanel \/>/);
});

test("FieldMappingPanel exposes mapping workflow and derived artifact semantics", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  assert.match(source, /getMappingSchema/);
  assert.match(source, /getCaseEvidence/);
  assert.match(source, /previewFieldMapping/);
  assert.match(source, /applyFieldMapping/);
  assert.match(source, /Target Source Type/);
  assert.match(source, /源 Evidence/);
  assert.match(source, /timezone/);
  assert.match(source, /time_format/);
  assert.match(source, /Preview/);
  assert.match(source, /Apply Mapping/);
  assert.match(source, /missing_required_fields/);
  assert.match(source, /missing_source_columns/);
  assert.match(source, /Derived normalized CSV/);
  assert.match(source, /Mapping Profile/);
  assert.match(source, /Audit ID/);
  assert.match(source, /不会创建新的 EvidenceRecord/);
});

test("FieldMappingPanel clears mapping state when Active Case changes", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  const effectSource =
    source.match(/useEffect\(\(\) => \{[\s\S]*?void loadEvidenceForCase\(caseId\);[\s\S]*?\}, \[caseId, form, loadEvidenceForCase\]\);/)?.[0] ?? "";

  assert.match(effectSource, /form\.resetFields\(\)/);
  assert.match(effectSource, /setPreviewResult\(null\)/);
  assert.match(effectSource, /setApplyResult\(null\)/);
  assert.match(effectSource, /setMappingError\(null\)/);
  assert.match(effectSource, /setEvidenceRows\(\[\]\)/);
});

test("FieldMappingPanel disables apply for missing required or source columns", () => {
  const source = readSource("components/FieldMappingPanel.tsx");

  assert.match(source, /const applyDisabled =/);
  assert.match(source, /previewResult\.missing_required_fields\.length > 0/);
  assert.match(source, /previewResult\.missing_source_columns\.length > 0/);
  assert.match(source, /disabled=\{applyDisabled\}/);
});

test("FieldMappingPanel displays portable rel paths before abs paths", () => {
  const source = readSource("components/FieldMappingPanel.tsx");
  const applyResultSource =
    source.match(/function MappingApplyResultView\([\s\S]*?\n}\n\nfunction MappingValidationSummary/)?.[0] ?? "";

  const normalizedRelIndex = applyResultSource.indexOf("Normalized Rel Path");
  const profileRelIndex = applyResultSource.indexOf("Profile Rel Path");
  const normalizedAbsIndex = applyResultSource.indexOf("Normalized Abs Path");
  const profileAbsIndex = applyResultSource.indexOf("Profile Abs Path");

  assert.ok(normalizedRelIndex > -1);
  assert.ok(profileRelIndex > normalizedRelIndex);
  assert.ok(normalizedAbsIndex > profileRelIndex);
  assert.ok(profileAbsIndex > normalizedAbsIndex);
});
```

- [ ] **Step 2: Run the failing UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "FieldMappingPanel|LogImport mounts minimal Field Mapping"
Pop-Location
```

Expected result: FAIL because `FieldMappingPanel.tsx` and Log Import mounting do not exist.

---

### Task 4: Implement FieldMappingPanel Component

**Files:**
- Create: `frontend/src/components/FieldMappingPanel.tsx`

- [ ] **Step 1: Create `FieldMappingPanel.tsx` with the complete component**

Create `frontend/src/components/FieldMappingPanel.tsx` with:

```tsx
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Descriptions,
  Empty,
  Form,
  Input,
  Select,
  Skeleton,
  Space,
  Table,
  Tag,
  Typography,
  message
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { ApiOutlined, SaveOutlined } from "@ant-design/icons";
import {
  applyFieldMapping,
  getCaseEvidence,
  getMappingSchema,
  previewFieldMapping,
  type LoadedScenarioEvidence,
  type MappingApplyResponse,
  type MappingPreviewResponse,
  type MappingRequest,
  type MappingSchemaResponse,
  type MappingSourceSchema,
  type MappingSourceType
} from "../api/client";
import { useCaseContext } from "../state/CaseContext";

interface FieldMappingFormValues {
  evidence_id?: string;
  target_source_type?: MappingSourceType;
  timezone?: string;
  time_format?: string;
  column_map?: Record<string, string>;
}

interface CanonicalFieldRow {
  field: string;
  required: boolean;
  optional: boolean;
}

const targetSourceOptions: { value: MappingSourceType; label: string }[] = [
  { value: "firewall_log", label: "firewall_log" },
  { value: "router_nat", label: "router_nat" },
  { value: "dhcp_inventory", label: "dhcp_inventory" }
];

const natControlledTypes = new Set<string>([
  "firewall_log",
  "router_nat",
  "dhcp_inventory"
]);

function FieldMappingPanel() {
  const { caseId } = useCaseContext();
  const [form] = Form.useForm<FieldMappingFormValues>();
  const selectedTarget = Form.useWatch("target_source_type", form);
  const [mappingSchema, setMappingSchema] = useState<MappingSchemaResponse | null>(null);
  const [evidenceRows, setEvidenceRows] = useState<LoadedScenarioEvidence[]>([]);
  const [schemaLoading, setSchemaLoading] = useState(false);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [applyLoading, setApplyLoading] = useState(false);
  const [previewResult, setPreviewResult] = useState<MappingPreviewResponse | null>(null);
  const [applyResult, setApplyResult] = useState<MappingApplyResponse | null>(null);
  const [mappingError, setMappingError] = useState<string | null>(null);

  const loadMappingSchema = useCallback(async () => {
    setSchemaLoading(true);
    try {
      const payload = await getMappingSchema();
      setMappingSchema(payload);
      if (!form.getFieldValue("target_source_type")) {
        form.setFieldsValue({ target_source_type: "firewall_log", timezone: "+08:00" });
      }
    } catch (currentError) {
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping schema request failed"
      );
    } finally {
      setSchemaLoading(false);
    }
  }, [form]);

  const loadEvidenceForCase = useCallback(async (currentCaseId: string) => {
    setEvidenceLoading(true);
    try {
      const payload = await getCaseEvidence(currentCaseId);
      setEvidenceRows(sortEvidenceForMapping(payload.evidence));
    } catch (currentError) {
      setMappingError(
        currentError instanceof Error ? currentError.message : "case evidence request failed"
      );
    } finally {
      setEvidenceLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMappingSchema();
  }, [loadMappingSchema]);

  useEffect(() => {
    form.resetFields();
    form.setFieldsValue({ target_source_type: "firewall_log", timezone: "+08:00" });
    setPreviewResult(null);
    setApplyResult(null);
    setMappingError(null);
    setEvidenceRows([]);
    void loadEvidenceForCase(caseId);
  }, [caseId, form, loadEvidenceForCase]);

  const selectedSchema = selectedTarget && mappingSchema
    ? mappingSchema.source_types[selectedTarget]
    : null;

  const fieldRows = useMemo(
    () => buildCanonicalFieldRows(selectedSchema),
    [selectedSchema]
  );

  const evidenceOptions = useMemo(
    () =>
      evidenceRows.map((item) => ({
        value: item.evidence_id,
        label: (
          <Space direction="vertical" size={0}>
            <Space wrap>
              <Typography.Text strong>{item.evidence_id}</Typography.Text>
              <Tag>{item.source_type}</Tag>
              {natControlledTypes.has(item.source_type) ? <Tag color="gold">controlled</Tag> : null}
            </Space>
            <Typography.Text type="secondary" className="path-text">
              {item.original_filename} · {item.stored_rel_path}
            </Typography.Text>
          </Space>
        )
      })),
    [evidenceRows]
  );

  const applyDisabled =
    !previewResult ||
    previewResult.missing_required_fields.length > 0 ||
    previewResult.missing_source_columns.length > 0 ||
    previewResult.unknown_canonical_fields.length > 0 ||
    applyLoading;

  const clearResultsAfterEdit = () => {
    setPreviewResult(null);
    setApplyResult(null);
    setMappingError(null);
  };

  const runPreview = async () => {
    setPreviewLoading(true);
    setMappingError(null);
    setApplyResult(null);
    try {
      const values = await form.validateFields();
      const requestPayload = buildMappingRequest(values);
      const payload = await previewFieldMapping(caseId, requestPayload);
      setPreviewResult(payload);
      message.success("Mapping Preview 已完成");
    } catch (currentError) {
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping preview failed"
      );
    } finally {
      setPreviewLoading(false);
    }
  };

  const runApply = async () => {
    if (applyDisabled) {
      return;
    }
    setApplyLoading(true);
    setMappingError(null);
    try {
      const values = await form.validateFields();
      const requestPayload = buildMappingRequest(values);
      const payload = await applyFieldMapping(caseId, requestPayload);
      setApplyResult(payload);
      message.success(`${payload.profile_id} 已写入 Mapping Profile`);
    } catch (currentError) {
      setMappingError(
        currentError instanceof Error ? currentError.message : "mapping apply failed"
      );
    } finally {
      setApplyLoading(false);
    }
  };

  if (schemaLoading && !mappingSchema) {
    return (
      <div className="panel log-import-result-panel">
        <Skeleton active paragraph={{ rows: 8 }} />
      </div>
    );
  }

  return (
    <Space direction="vertical" size={16} className="full-width">
      <Alert
        type="info"
        showIcon
        message="Field Mapping"
        description="把已导入的厂商 CSV Evidence 映射为 NAT Trace 可消费的 Derived normalized CSV。不会创建新的 EvidenceRecord。"
      />

      {mappingError && (
        <Alert
          type="warning"
          showIcon
          message="Field Mapping 执行失败"
          description={mappingError}
        />
      )}

      <Form
        form={form}
        layout="vertical"
        onValuesChange={clearResultsAfterEdit}
        initialValues={{
          target_source_type: "firewall_log",
          timezone: "+08:00"
        }}
      >
        <Space direction="vertical" size={16} className="full-width">
          <Descriptions bordered column={1} size="small" className="path-table">
            <Descriptions.Item label="Active Case">
              <Typography.Text copyable>{caseId}</Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label="Schema Version">
              {mappingSchema?.canonical_schema_version ?? "unloaded"}
            </Descriptions.Item>
          </Descriptions>

          <Form.Item
            label="源 Evidence"
            name="evidence_id"
            rules={[{ required: true, message: "请选择源 Evidence" }]}
          >
            <Select
              showSearch
              loading={evidenceLoading}
              options={evidenceOptions}
              optionFilterProp="label"
              placeholder="选择当前案件中的 CSV Evidence"
              notFoundContent="当前案件暂无可映射 Evidence。"
            />
          </Form.Item>

          <Form.Item
            label="Target Source Type"
            name="target_source_type"
            rules={[{ required: true, message: "请选择 Target Source Type" }]}
          >
            <Select options={targetSourceOptions} />
          </Form.Item>

          <Form.Item label="timezone" name="timezone">
            <Input placeholder="+08:00" />
          </Form.Item>

          <Form.Item label="time_format" name="time_format">
            <Input placeholder="%Y/%m/%d %H:%M:%S" />
          </Form.Item>

          <CanonicalFieldTable rows={fieldRows} />

          <Space wrap>
            <Button
              type="primary"
              icon={<ApiOutlined />}
              loading={previewLoading}
              onClick={runPreview}
            >
              Preview
            </Button>
            <Button
              icon={<SaveOutlined />}
              loading={applyLoading}
              disabled={applyDisabled}
              onClick={runApply}
            >
              Apply Mapping
            </Button>
          </Space>
        </Space>
      </Form>

      <MappingValidationSummary result={previewResult} />
      <MappingPreviewTable result={previewResult} />
      {applyResult ? <MappingApplyResultView result={applyResult} /> : null}
    </Space>
  );
}

function CanonicalFieldTable({ rows }: { rows: CanonicalFieldRow[] }) {
  const columns: ColumnsType<CanonicalFieldRow> = [
    {
      title: "Canonical Field",
      dataIndex: "field",
      key: "field",
      width: 220,
      render: (value: string, record) => (
        <Space wrap>
          <Typography.Text code>{value}</Typography.Text>
          {record.required ? <Tag color="red">required</Tag> : <Tag>optional</Tag>}
        </Space>
      )
    },
    {
      title: "Source CSV Column",
      dataIndex: "field",
      key: "source_column",
      render: (value: string) => (
        <Form.Item name={["column_map", value]} noStyle>
          <Input placeholder={`source column for ${value}`} />
        </Form.Item>
      )
    }
  ];

  if (rows.length === 0) {
    return <Empty description="Mapping Schema 未加载" />;
  }

  return (
    <Table
      size="small"
      rowKey="field"
      columns={columns}
      dataSource={rows}
      pagination={false}
      scroll={{ x: 640 }}
    />
  );
}

function MappingApplyResultView({ result }: { result: MappingApplyResponse }) {
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Mapping Apply Result</Typography.Title>
        <Space wrap>
          <Tag color="green">{result.profile_id}</Tag>
          <Tag>{result.row_count} rows</Tag>
          <Tag>{result.audit.action_type}</Tag>
        </Space>
      </div>
      <Alert
        type="success"
        showIcon
        className="workbench-alert"
        message="Derived normalized CSV"
        description="Normalized CSV 是派生数据，源自原始 Evidence，不会创建新的 EvidenceRecord。NAT Trace 结论仍应回溯到源 Evidence ID。"
      />
      <Descriptions bordered column={1} size="small" className="path-table">
        <Descriptions.Item label="源 Evidence ID">
          <Typography.Text copyable>{result.lineage.source_evidence_id}</Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Normalized Rel Path">
          <Typography.Text copyable className="path-text">
            {result.normalized_rel_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Profile Rel Path">
          <Typography.Text copyable className="path-text">
            {result.profile_rel_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Normalized Abs Path">
          <Typography.Text copyable className="path-text">
            {result.normalized_abs_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Profile Abs Path">
          <Typography.Text copyable className="path-text">
            {result.profile_abs_path}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Normalized SHA256">
          <Typography.Text copyable className="hash-text">
            {result.normalized_sha256}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Profile SHA256">
          <Typography.Text copyable className="hash-text">
            {result.profile_sha256}
          </Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Audit ID">
          <Typography.Text copyable>{result.audit.audit_id ?? "-"}</Typography.Text>
        </Descriptions.Item>
      </Descriptions>
      <Typography.Text type="secondary">
        可切换到 NAT Trace 回溯，使用该 Mapping Profile 参与匹配。
      </Typography.Text>
    </div>
  );
}

function MappingValidationSummary({ result }: { result: MappingPreviewResponse | null }) {
  if (!result) {
    return (
      <div className="panel">
        <Empty description="填写字段映射后先运行 Preview。" />
      </div>
    );
  }

  const hasBlockingIssues =
    result.missing_required_fields.length > 0 ||
    result.missing_source_columns.length > 0 ||
    result.unknown_canonical_fields.length > 0;

  return (
    <Space direction="vertical" size={12} className="full-width">
      <Alert
        type={hasBlockingIssues ? "warning" : "success"}
        showIcon
        message="Mapping Preview Summary"
        description={`${result.row_count_previewed}/${result.row_count_total} rows previewed`}
      />
      <ValidationTags label="missing_required_fields" values={result.missing_required_fields} color="red" />
      <ValidationTags label="missing_source_columns" values={result.missing_source_columns} color="orange" />
      <ValidationTags label="unknown_canonical_fields" values={result.unknown_canonical_fields} color="red" />
      <ValidationTags label="unmapped_source_columns" values={result.unmapped_source_columns} color="blue" />
      {result.time_parse_warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message="time_parse_warnings"
          description={
            <pre className="markdown-preview log-preview">
              {JSON.stringify(result.time_parse_warnings, null, 2)}
            </pre>
          }
        />
      )}
    </Space>
  );
}

function ValidationTags({
  label,
  values,
  color
}: {
  label: string;
  values: string[];
  color: string;
}) {
  if (values.length === 0) {
    return null;
  }

  return (
    <Alert
      type={color === "red" || color === "orange" ? "warning" : "info"}
      showIcon
      message={label}
      description={
        <Space wrap>
          {values.map((value) => (
            <Tag key={value} color={color}>
              {value}
            </Tag>
          ))}
        </Space>
      }
    />
  );
}

function MappingPreviewTable({ result }: { result: MappingPreviewResponse | null }) {
  if (!result) {
    return null;
  }

  const rows = result.preview_rows;
  if (rows.length === 0) {
    return (
      <div className="panel">
        <Empty description="Preview 未返回 normalized rows" />
      </div>
    );
  }

  const keys = Array.from(
    rows.reduce<Set<string>>((current, row) => {
      Object.keys(row).forEach((key) => current.add(key));
      return current;
    }, new Set<string>())
  );
  const columns: ColumnsType<Record<string, unknown>> = keys.map((key) => ({
    title: key,
    dataIndex: key,
    key,
    render: (value: unknown) => (
      <Typography.Text className="path-text">
        {value === null || value === undefined ? "" : String(value)}
      </Typography.Text>
    )
  }));

  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Normalized Preview Rows</Typography.Title>
        <Tag>{result.target_source_type}</Tag>
      </div>
      <Table
        size="small"
        columns={columns}
        dataSource={rows}
        rowKey={(_, index) => String(index)}
        pagination={false}
        scroll={{ x: Math.max(keys.length * 180, 720) }}
      />
    </div>
  );
}

function buildCanonicalFieldRows(schema: MappingSourceSchema | null): CanonicalFieldRow[] {
  if (!schema) {
    return [];
  }

  return schema.normalized_csv_fields.map((field) => ({
    field,
    required: schema.required_for_import.includes(field),
    optional: schema.optional.includes(field)
  }));
}

function buildMappingRequest(values: FieldMappingFormValues): MappingRequest {
  const evidenceId = values.evidence_id?.trim();
  const targetSourceType = values.target_source_type;
  if (!evidenceId || !targetSourceType) {
    throw new Error("请选择源 Evidence 和 Target Source Type");
  }

  const columnMap = Object.fromEntries(
    Object.entries(values.column_map ?? {})
      .map(([field, sourceColumn]) => [field, sourceColumn.trim()])
      .filter(([, sourceColumn]) => sourceColumn.length > 0)
  );
  const constants: Record<string, string> = {};
  const timezone = values.timezone?.trim();
  if (timezone) {
    constants.timezone = timezone;
  }

  const timeFormat = values.time_format?.trim();
  return {
    evidence_id: evidenceId,
    target_source_type: targetSourceType,
    column_map: columnMap,
    constants,
    time_format: timeFormat || undefined,
    preview_limit: 20
  };
}

function sortEvidenceForMapping(rows: LoadedScenarioEvidence[]): LoadedScenarioEvidence[] {
  return [...rows].sort((left, right) => {
    const leftControlled = natControlledTypes.has(left.source_type) ? 1 : 0;
    const rightControlled = natControlledTypes.has(right.source_type) ? 1 : 0;
    if (leftControlled !== rightControlled) {
      return leftControlled - rightControlled;
    }
    return left.evidence_id.localeCompare(right.evidence_id);
  });
}

export default FieldMappingPanel;
```

- [ ] **Step 2: Run TypeScript build to catch component errors**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected result before Log Import mounting: build may fail only if the new component has TypeScript errors. Fix any TypeScript error by adjusting the component code, not by loosening types to `any`.

---

### Task 5: Mount FieldMappingPanel in LogImport

**Files:**
- Modify: `frontend/src/pages/LogImport.tsx`

- [ ] **Step 1: Add the import**

Add this import near the existing imports in `frontend/src/pages/LogImport.tsx`:

```ts
import FieldMappingPanel from "../components/FieldMappingPanel";
```

- [ ] **Step 2: Add the third tab**

In the `Tabs` `items` array, after the `paste` tab object, add:

```tsx
{
  key: "mapping",
  label: "字段映射 / Field Mapping",
  children: <FieldMappingPanel />
}
```

The surrounding `Tabs` items array should now contain `path`, `paste`, and `mapping`.

- [ ] **Step 3: Run Field Mapping UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "FieldMappingPanel|LogImport mounts minimal Field Mapping|API client exposes Field Mapping"
Pop-Location
```

Expected result: PASS.

- [ ] **Step 4: Run full frontend UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected result: PASS.

---

### Task 6: Portable Smoke Mapping Schema Key

**Files:**
- Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add schema request before mapping preview/apply**

In `scripts/smoke_portable.py`, after the `mapping_import` JSON is decoded and before `mapping_request` is created, add:

```python
        mapping_schema_status, _, mapping_schema_body = request(
            "GET",
            f"{BASE_URL}/api/imports/mapping/schema",
        )
        mapping_schema = json.loads(mapping_schema_body.decode("utf-8"))
```

- [ ] **Step 2: Add smoke check output keys**

In the `checks = { ... }` dictionary, near the existing mapping keys, add:

```python
            "mapping_schema_status": mapping_schema_status,
            "mapping_schema_version": mapping_schema.get("canonical_schema_version", ""),
            "mapping_schema_has_firewall_log": "firewall_log" in mapping_schema.get("source_types", {}),
```

- [ ] **Step 3: Add HTTP status enforcement**

In the long HTTP status failure condition, add:

```python
            or mapping_schema_status != 200
```

Place it next to `mapping_import_status`, `mapping_preview_status`, and `mapping_apply_status`.

- [ ] **Step 4: Add semantic enforcement**

In the semantic failure condition, add:

```python
            or mapping_schema.get("canonical_schema_version") != "v1"
            or "firewall_log" not in mapping_schema.get("source_types", {})
```

Place it next to the existing mapping semantic checks.

- [ ] **Step 5: Run the smoke helper tests that cover smoke script behavior**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected result: PASS. If these tests do not inspect the full script body, the final portable smoke run remains the authoritative check for `mapping_schema_status=200`.

---

### Task 7: Documentation Updates

**Files:**
- Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update log import design**

In `docs/design/08_LOG_IMPORT_AND_PARSING.md`, replace the P0 current subset line:

```markdown
* 浏览器 UploadFile、EVTX、ZIP 和完整字段映射 UI 延后到 P1
```

with:

```markdown
* 浏览器 UploadFile、EVTX、ZIP、自动厂商识别、模板库和复杂字段转换延后到 P1
* P0 已提供最小 Field Mapping UI，用于对已导入 CSV Evidence 执行手动 `column_map + constants + preview + apply`
```

Then add this paragraph at the end of section `4.1 P0 实现补充：Vendor Field Mapping Profile v1`:

```markdown
P0 Field Mapping UI v1 位于日志导入页面，使用 `GET /api/imports/mapping/schema` 从后端读取 canonical schema，避免前后端字段契约漂移。UI 支持选择当前 Active Case 的源 Evidence、选择 Target Source Type、填写源 CSV 列名、设置 `timezone` 和可选 `time_format`、执行 Preview、再 Apply 写入 derived artifact。UI 必须标注 normalized CSV 为 Derived normalized CSV，源自原始 Evidence ID，不创建新的 EvidenceRecord。
```

- [ ] **Step 2: Update UI workflow design**

In `docs/design/10_UI_WORKFLOW.md`, replace this P0 current implementation bullet:

```markdown
* 完整字段映射 UI、EVTX / ZIP 和时间线归一化延后。
```

with:

```markdown
* P0 已提供最小 Field Mapping UI：在 Log Import 页面选择源 CSV Evidence、Target Source Type，填写 manual `column_map`、`timezone` 和可选 `time_format`，先 Preview 再 Apply。
* Rich mapping wizard、自动厂商识别、模板库、复杂 transform、EVTX / ZIP 和完整时间线归一化延后。
```

Add this bullet to the module acceptance list:

```markdown
17. UI 可以在日志导入页面对已导入 CSV Evidence 执行 Field Mapping preview/apply，展示 missing fields、Derived normalized CSV、Mapping Profile、源 Evidence ID、SHA256 和 Audit ID，并在 Active Case 切换时清空 mapping 状态。
```

- [ ] **Step 3: Update FastAPI endpoints design**

In `docs/design/20_P0_FASTAPI_ENDPOINTS.md`, immediately before `POST /api/cases/{case_id}/imports/mapping/preview`, add:

```markdown
`GET /api/imports/mapping/schema`

返回后端 canonical NAT mapping schema，用于前端动态渲染 Field Mapping UI，避免前后端字段契约漂移。

返回：

* `canonical_schema_version`
* `source_types.firewall_log`
* `source_types.router_nat`
* `source_types.dhcp_inventory`
* 每个 source type 包含 `required_for_import`、`consumed_by_nat_trace`、`optional` 和 `normalized_csv_fields`

约束：

* 只读，不需要 `case_id`。
* 不读取或写入 case.db。
* 不写 audit。
* 不调用 MiniMax，不执行命令，不返回 `MiniMax_API_KEY` 明文或任何密钥值。
```

- [ ] **Step 4: Update portable packaging design**

In `docs/design/21_PORTABLE_PACKAGING.md`, in the smoke list item about mapping, update it to mention schema:

```markdown
10. 导入 `15_boundary_firewall_vendor_alt.csv` 为 `generic_log`，调用 `GET /api/imports/mapping/schema`、mapping preview/apply，确认 normalized CSV 位于 `cases/<case_id>/derived/normalized/`、profile JSON 位于 `cases/<case_id>/config/mappings/`，再运行 NAT Trace 确认 mapped Evidence ID 参与 `evidence_refs` 且定位 `192.168.50.23`。
```

In the module acceptance section, update item 16 to:

```markdown
16. 便携 smoke 能执行 Vendor Field Mapping Profile v1，并确认 `mapping_schema_status=200`、`mapping_preview_status=200`、`mapping_apply_status=200`、`mapping_normalized_has_source_lineage=True`、`nat_trace_on_mapped_log_matches_expected=True`。
```

- [ ] **Step 5: Update P0 status matrix**

In `docs/design/22_P0_STATUS_MATRIX.md`, after this row:

```markdown
| Vendor Field Mapping Profile v1 | `POST /api/cases/{case_id}/imports/mapping/preview`, `POST /api/cases/{case_id}/imports/mapping/apply` | `backend/tests/test_nat_schema.py`, `backend/tests/test_field_mapping.py`, `backend/tests/test_nat_trace.py`, portable smoke | `mapping_preview_status=200`, `mapping_apply_status=200`, `mapping_normalized_has_source_lineage=True`, `nat_trace_on_mapped_log_matches_expected=True` | verified |
```

add:

```markdown
| Minimal Field Mapping UI v1 | `GET /api/imports/mapping/schema`, `frontend/src/components/FieldMappingPanel.tsx`, `frontend/src/pages/LogImport.tsx` | `backend/tests/test_field_mapping.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, portable smoke | `mapping_schema_status=200`, `mapping_preview_status=200`, `mapping_apply_status=200`, `mapping_normalized_has_source_lineage=True` | verified |
```

In the gap table, replace:

```markdown
| Rich field mapping wizard and vendor template library | future | Backend Vendor Field Mapping Profile v1 is implemented; UI wizard, reusable templates, auto detection, and complex transforms remain future. |
```

with:

```markdown
| Rich field mapping wizard and vendor template library | future | Backend Vendor Field Mapping Profile v1 and minimal Field Mapping UI v1 are implemented; reusable templates, auto detection, batch mapping, regex/split/merge transforms, and cross-case profile management remain future. |
```

---

### Task 8: Focused Verification

**Files:**
- Verification only

- [ ] **Step 1: Run focused backend mapping tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py tests/test_nat_trace.py -q
Pop-Location
```

Expected result: PASS. Existing warnings are acceptable only if they are already present and unrelated to this slice.

- [ ] **Step 2: Run full frontend UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected result: PASS.

- [ ] **Step 3: Run frontend build**

Run:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

Expected result: PASS. Existing Vite chunk-size warning is acceptable.

- [ ] **Step 4: Run targeted backend API smoke subset**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_p0.py tests/test_api_case_read.py tests/test_field_mapping.py -q
Pop-Location
```

Expected result: PASS.

---

### Task 9: Portable Smoke and Hygiene Verification

**Files:**
- Verification only

- [ ] **Step 1: Build portable package if needed**

If `dist\TraceUSB-portable` is missing or stale after frontend build, run:

```powershell
scripts\build_portable.ps1 -Clean
```

Expected result: `dist\TraceUSB-portable` exists and contains updated `frontend/dist`, backend source, scripts, samples, and `config/local.env.example`.

- [ ] **Step 2: Run portable smoke with a fresh case ID**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-MAPPING-UI-SMOKE
```

Expected key outputs include:

```text
mapping_schema_status=200
mapping_schema_version=v1
mapping_schema_has_firewall_log=True
mapping_preview_status=200
mapping_apply_status=200
mapping_normalized_has_source_lineage=True
nat_trace_on_mapped_log_matches_expected=True
mapping_does_not_create_evidence_record=True
```

- [ ] **Step 3: Check portable hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-MAPPING-UI-SMOKE
netstat -ano | Select-String ':8765'
```

Expected result:

```text
config contains local.env.example only
Test-Path returns False
no LISTENING process remains on 127.0.0.1:8765
```

- [ ] **Step 4: Run secret scan for this slice**

Run:

```powershell
rg -n "MiniMax_API_KEY|portable-secret-value|sk-[A-Za-z0-9]|api[_-]?key|token|password" backend frontend scripts docs config samples
```

Expected result:

- `MiniMax_API_KEY` may appear only in docs or code as the environment variable name.
- `portable-secret-value` may appear only in the known fake fixture `backend/tests/test_minimax_client.py`.
- No real API key, token, password, or `.env` value appears in modified files or generated package config.

---

## Final Verification Baseline

Before claiming the slice complete, run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py tests/test_nat_trace.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-MAPPING-UI-SMOKE
```

Record exact pass/fail results in the handoff.

## Plan Self-Review

- Spec coverage: backend schema endpoint is Task 1; frontend client is Task 2; Log Import UI is Tasks 3-5; case isolation, derived artifact labeling, validation display, and rel path order are covered by UI-state tests; smoke/docs/status matrix are Tasks 6-9.
- Placeholder scan: no planned file section uses deferred work, incomplete code, or unspecified behavior.
- Type consistency: `MappingSourceType`, `MappingSchemaResponse`, `MappingPreviewResponse`, `MappingApplyResponse`, `getMappingSchema`, `previewFieldMapping`, and `applyFieldMapping` are named consistently across tests, client, and UI.
- Boundary check: plan does not add command restrictions, approval gates, default redaction, MiniMax calls, EvidenceRecord creation for normalized artifacts, or Graph/Task/Command mutation outside existing backend apply audit.
