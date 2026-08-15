# Rich Field Mapping Wizard v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic per-field transforms and preview diff to the existing Field Mapping workflow without claiming vendor-certified support.

**Architecture:** Extend the current mapping request/profile/template model with optional `transforms`, normalize rows through a small deterministic transform engine, and expose bounded transform preview details for operator review. Keep existing `column_map/constants/preview/apply` semantics backward compatible and update the current `FieldMappingPanel` instead of creating a parallel mapping page.

**Tech Stack:** Python/FastAPI/pytest, SQLite case services, React/Vite/TypeScript/Ant Design, existing portable smoke harness.

---

## File Structure

Modify:

* `backend/app/services/field_mapping.py` - transform schema parsing, validation, normalized value generation, profile/template/audit persistence.
* `backend/app/api/mapping.py` - API request models accept optional transforms.
* `backend/tests/test_field_mapping.py` - service/API/template transform tests.
* `backend/tests/test_smoke_portable_helpers.py` - source-level smoke key test.
* `frontend/src/api/client.ts` - transform request/response TypeScript contract.
* `frontend/src/components/FieldMappingPanel.tsx` - Generic Mapping Wizard copy, transform controls, preview diff rendering.
* `frontend/src/pages/__tests__/ui-state.test.mjs` - UI contract tests.
* `scripts/smoke_portable.py` - transform smoke flow and gates.
* `docs/design/08_LOG_IMPORT_AND_PARSING.md` - design update.
* `docs/design/10_UI_WORKFLOW.md` - UI workflow update.
* `docs/design/14_ACCEPTANCE_CRITERIA.md` - acceptance update.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` - endpoint contract update.
* `docs/design/21_PORTABLE_PACKAGING.md` - smoke key update.
* `docs/design/22_P0_STATUS_MATRIX.md` - status/checkpoint evidence after verification.

Create:

* `logs/release_checkpoints/<UTC>-p1-rich-field-mapping-wizard/checkpoint.json`
* `logs/release_checkpoints/<UTC>-p1-rich-field-mapping-wizard/checkpoint.md`

---

### Task 1: Backend Transform Tests

**Files:**

* Modify: `backend/tests/test_field_mapping.py`

- [ ] **Step 1: Add failing service tests for deterministic transforms**

Append tests that create a messy CSV with fields such as `SRC=10.10.0.1`, `DST=203.0.113.23:443`, split protocol/action columns, and action values `允许/拒绝`.

Required assertions:

```python
request = FieldMappingRequest(
    evidence_id=imported.evidence_id,
    target_source_type="firewall_log",
    column_map={"event_time": "事件时间", "src_port": "源端口"},
    constants={"timezone": "+08:00"},
    time_format="%Y/%m/%d %H:%M:%S",
    transforms={
        "src_ip": {
            "type": "regex_extract",
            "source_column": "源地址",
            "pattern": r"SRC=(\\d+\\.\\d+\\.\\d+\\.\\d+)",
            "group": 1,
        },
        "dst_ip": {
            "type": "split_part",
            "source_column": "目的",
            "separator": ":",
            "index": 0,
        },
        "dst_port": {
            "type": "split_part",
            "source_column": "目的",
            "separator": ":",
            "index": 1,
        },
        "protocol": {
            "type": "value_map",
            "source_column": "协议动作",
            "mapping": {"TCP/允许": "TCP", "UDP/允许": "UDP"},
            "default": "UNKNOWN",
        },
        "nat_src_ip": {
            "type": "merge",
            "source_columns": ["NAT前缀", "NAT后缀"],
            "separator": ".",
        },
    },
    preview_limit=2,
)
preview = preview_field_mapping(runtime, case.case_id, request)
assert preview["preview_rows"][0]["src_ip"] == "10.10.0.1"
assert preview["preview_rows"][0]["dst_ip"] == "203.0.113.23"
assert preview["preview_rows"][0]["dst_port"] == "443"
assert preview["preview_rows"][0]["protocol"] == "TCP"
assert preview["preview_rows"][0]["nat_src_ip"] == "203.0.113.10"
assert len(preview["transform_preview"]) >= 5
assert preview["transform_warnings"] == []
assert not (case.case_dir_abs / "derived").exists()
```

- [ ] **Step 2: Add failing tests for transform warnings and write blocking**

Add tests for:

* regex no-match and split out-of-range return `transform_warnings`;
* a missing transform source column appears in `missing_source_columns`;
* Apply raises `ValueError` and writes no derived/config/audit artifacts when transform source columns are missing.

- [ ] **Step 3: Add failing tests for persistence and backward compatibility**

Add tests proving:

* Apply response/profile/audit include `transforms`;
* case-local Mapping Template save/list/get includes `transforms` but still excludes `source_evidence_id`;
* old `_mapping_request(imported.evidence_id)` without transforms still returns the same normalized first row.

- [ ] **Step 4: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py -q
Pop-Location
```

Expected: fail with `TypeError: FieldMappingRequest.__init__() got an unexpected keyword argument 'transforms'` or missing response keys.

---

### Task 2: Backend Transform Implementation

**Files:**

* Modify: `backend/app/services/field_mapping.py`
* Modify: `backend/app/api/mapping.py`

- [ ] **Step 1: Extend dataclasses and API models**

Add `transforms: dict[str, dict[str, Any]] | None = None` to `FieldMappingRequest` and `FieldMappingTemplateRequest`.

Add `transforms: dict[str, dict[str, Any]] = Field(default_factory=dict)` to `MappingRequest` and `MappingTemplateRequest` in `backend/app/api/mapping.py`, and pass it through `_to_service_request` / `_to_template_service_request`.

- [ ] **Step 2: Add transform validation helpers**

Implement helpers in `field_mapping.py`:

```python
def _clean_transforms(value: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    ...

def _transform_source_columns(config: dict[str, Any]) -> list[str]:
    ...

def _apply_transform(source_row: dict[str, str], config: dict[str, Any], line_number: int, canonical_field: str) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
    ...
```

Required behavior:

* unknown transform type raises `ValueError`;
* invalid regex raises `ValueError`;
* missing `source_column` or `source_columns` raises `ValueError`;
* warning records are dictionaries with `line_number`, `canonical_field`, `transform_type`, and `message`;
* preview records include `line_number`, `canonical_field`, `transform_type`, `input`, and `output`.

- [ ] **Step 3: Integrate transforms into context building**

Update `_MappingContext` to include:

```python
transforms: dict[str, dict[str, Any]]
transform_preview: list[dict[str, Any]]
transform_warnings: list[dict[str, Any]]
```

Update unknown canonical field validation to include transform keys:

```python
unknown = sorted((set(column_map) | set(constants) | set(transforms)) - schema.accepted_fields)
```

Update missing source column calculation to include transform source columns.

Update `_missing_required_fields` so a required field is satisfied by a constant, valid transform source columns, or existing column map.

- [ ] **Step 4: Normalize rows with transform precedence**

Update `_normalize_rows` so each canonical field uses:

1. `constants`
2. `transforms`
3. `column_map`
4. empty string

Run time parsing after transform output is assigned.

- [ ] **Step 5: Persist transforms**

Include `transforms`, `transform_preview`, and `transform_warnings` in Preview/Apply responses where appropriate. Persist `transforms` in profile JSON and audit details. Include `transforms` in `_profile_id` and `_template_id` digest payloads.

- [ ] **Step 6: Run backend focused tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py tests/test_nat_trace.py -q
Pop-Location
```

Expected: pass.

---

### Task 3: Frontend Contract and Wizard UI

**Files:**

* Modify: `frontend/src/api/client.ts`
* Modify: `frontend/src/components/FieldMappingPanel.tsx`
* Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add failing UI-state tests**

Add source tests requiring:

* `MappingTransformConfig`
* `transforms: Record<string, MappingTransformConfig>`
* `transform_preview`
* `transform_warnings`
* `通用映射向导 / Generic Mapping Wizard`
* `not vendor-certified`
* `Transform Type`
* `regex_extract`
* `split_part`
* `merge`
* `value_map`
* `Transform Preview Diff`
* template save/apply carries `transforms` but does not call Preview/Apply.

Run:

```powershell
Push-Location frontend
npm run test:ui-state -- --test-name-pattern "Mapping Wizard|transform"
Pop-Location
```

Expected: fail because the symbols/copy do not exist.

- [ ] **Step 2: Extend TypeScript contracts**

Add:

```typescript
export type MappingTransformType = "regex_extract" | "split_part" | "merge" | "value_map";

export interface MappingTransformConfig {
  type: MappingTransformType;
  source_column?: string;
  source_columns?: string[];
  pattern?: string;
  group?: number;
  separator?: string;
  index?: number;
  mapping?: Record<string, string>;
  default?: string;
}

export interface MappingTransformPreviewItem {
  line_number: number;
  canonical_field: string;
  transform_type: MappingTransformType | string;
  input: Record<string, string>;
  output: string;
}
```

Extend `MappingRequest`, `MappingTemplateRequest`, `MappingPreviewResponse`, and `MappingApplyResponse`.

- [ ] **Step 3: Add UI transform controls**

Update `FieldMappingPanel.tsx`:

* add `transforms?: Record<string, MappingTransformFormValue>` to form values;
* add transform columns to `CanonicalFieldTable`;
* parse JSON `value_map`;
* build `request.transforms`;
* render `Transform Preview Diff` and warnings;
* keep Preview/Apply manual.

- [ ] **Step 4: Run frontend tests/build and verify GREEN**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes and build exits 0 with only existing Vite chunk-size warning.

---

### Task 4: Portable Smoke

**Files:**

* Modify: `backend/tests/test_smoke_portable_helpers.py`
* Modify: `scripts/smoke_portable.py`

- [ ] **Step 1: Add failing smoke helper source test**

Add a test requiring the smoke keys listed in the design acceptance section.

- [ ] **Step 2: Extend smoke mapping flow**

After the existing normal mapping preview/apply, create a second mapping request using transform-friendly source columns from the existing fixture or a small temporary CSV under the smoke case import path. It must exercise regex, split, merge, and value_map.

Smoke must compute:

```python
mapping_wizard_regex_extract_works = ...
mapping_wizard_split_part_works = ...
mapping_wizard_merge_works = ...
mapping_wizard_value_map_works = ...
mapping_wizard_transforms_in_profile = ...
mapping_wizard_transforms_in_audit = ...
mapping_wizard_no_graph_task_command_side_effect = ...
```

- [ ] **Step 3: Gate smoke failures**

Fail smoke if any new mapping wizard key is false or if transform preview/apply status is not 200.

- [ ] **Step 4: Run helper tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: pass.

---

### Task 5: Documentation

**Files:**

* Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
* Modify: `docs/design/10_UI_WORKFLOW.md`
* Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
* Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
* Modify: `docs/design/21_PORTABLE_PACKAGING.md`
* Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update design docs**

Add P1 Rich Field Mapping Wizard v1 sections that state:

* deterministic generic transforms only;
* not vendor-certified;
* no LLM;
* no automatic Preview/Apply;
* no Graph/Task/Command/EvidenceRecord/confirmed fact side effects;
* normalized artifacts keep `source_evidence_id`.

- [ ] **Step 2: Update endpoint docs**

Document the optional `transforms` request field and `transform_preview` / `transform_warnings` response fields under mapping preview/apply/template endpoints.

- [ ] **Step 3: Update portable docs and status matrix**

Add smoke keys and a P1 matrix row only after verification passes.

---

### Task 6: Full Verification and Checkpoint

**Files:**

* Create: `logs/release_checkpoints/<UTC>-p1-rich-field-mapping-wizard/checkpoint.json`
* Create: `logs/release_checkpoints/<UTC>-p1-rich-field-mapping-wizard/checkpoint.md`
* Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Run focused backend**

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py tests/test_nat_trace.py tests/test_smoke_portable_helpers.py -q
Pop-Location
```

- [ ] **Step 2: Run full backend**

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

- [ ] **Step 3: Run frontend**

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

- [ ] **Step 4: Build portable and smoke**

```powershell
scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime

python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260701-MAPPING-WIZARD-SMOKE
```

- [ ] **Step 5: Hygiene checks**

```powershell
Get-ChildItem dist\TraceUSB-portable\config
Test-Path dist\TraceUSB-portable\cases\CASE-20260701-MAPPING-WIZARD-SMOKE
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

* `config` only contains `local.env.example`;
* smoke case path is `False`;
* no `8765 LISTENING` line.

- [ ] **Step 6: Create checkpoint**

Create JSON and Markdown with:

* conclusion: `p1_rich_field_mapping_wizard_verified`;
* backend focused/full results;
* frontend UI-state/build results;
* portable build/smoke results;
* new mapping wizard smoke keys;
* hygiene result;
* boundary statement.

Compute SHA256 hashes and update `docs/design/22_P0_STATUS_MATRIX.md`.

---

## Self-Review

Spec coverage:

* Transform schema and precedence: Tasks 1-2.
* API and template compatibility: Tasks 1-2.
* UI wizard controls and copy: Task 3.
* Portable smoke and checkpoint: Tasks 4 and 6.
* Docs/status: Task 5 and Task 6.

Boundary check:

* No command restrictions.
* No approval gate.
* No default redaction.
* No LLM call.
* No vendor-certified claim.
* No automatic Preview/Apply.
* No Graph/Task/Command/EvidenceRecord/confirmed fact side effect.

