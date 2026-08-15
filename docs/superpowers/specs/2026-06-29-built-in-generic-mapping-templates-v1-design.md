# Built-in Generic Mapping Templates v1 Design

## 1. Decision Summary

Next TraceUSB slice: **Built-in Generic Mapping Templates v1**.

Claude external review recommended Option A, but narrowed the scope away from a real vendor template library. Codex agrees. P0 is already a release-candidate with embedded runtime, relocation smoke, release distribution, and simulated media verification complete. The next highest-value P1 slice is to reduce the operator's friction when importing CSV logs with alternate headers.

This slice adds read-only built-in **generic/sample** mapping templates that prefill the existing Field Mapping UI. These templates are not vendor-certified, do not carry real vendor names, and do not bypass Preview or Apply Mapping. They are deterministic shortcuts for the sample-backed CSV shapes already present in the repository.

## 2. Goals

1. Add a built-in template registry for sample-backed generic CSV mapping rules.
2. Reuse the existing mapping request/template shape where possible.
3. Expose built-in templates through a read-only API.
4. Show built-in templates in the Field Mapping UI separately from case-local templates.
5. Applying a built-in template only pre-fills the form.
6. Preview and Apply Mapping remain explicit, mandatory actions.
7. Label every built-in template as `builtin_generic` and `verified_vendor=false`.
8. Keep templates out of case evidence, graph, task, command, and confirmed fact flows.
9. Verify the behavior with backend tests, frontend UI-state tests, portable smoke keys, and docs/status updates.

## 3. Non-Goals

This slice does not implement:

* Real vendor-certified templates.
* Vendor names such as Cisco, Huawei, Fortinet, Sangfor, or H3C.
* Header auto detection.
* AI column guessing.
* Automatic template selection.
* Direct Apply Mapping from a template.
* Regex, split, merge, calculated fields, or value transforms.
* Batch mapping.
* Cross-case template management.
* Editing built-in templates from UI.
* Writing built-in templates into a case workspace by default.
* New EvidenceRecord rows, Graph writes, Task writes, Command writes, or confirmed facts.
* MiniMax calls, command execution, approval gates, command restrictions, or default redaction.

## 4. Product Semantics

Built-in templates are operator convenience presets.

The expected workflow:

1. User imports a CSV Evidence, usually as `generic_log`.
2. User opens `日志导入 / Field Mapping`.
3. User selects a built-in generic template.
4. UI pre-fills `Target Source Type`, `column_map`, `constants`, and `time_format`.
5. User selects the source Evidence if not already selected.
6. User runs Preview.
7. User reviews normalized rows and validation warnings.
8. User explicitly runs Apply Mapping.
9. Existing mapping profile and normalized CSV artifacts are written by the current backend apply path.

Template use saves typing. It does not create trust, evidence, or facts.

UI wording must use:

```text
内置通用模板 / Built-in Generic Template
非厂商认证 / not verified vendor support
模板只会预填字段映射，仍需运行 Preview 后再 Apply Mapping。
```

## 5. Built-in Template Scope

v1 includes only sample-backed generic templates:

| Template ID | Target Source Type | Basis | Label |
|---|---|---|---|
| `BMAPT-firewall_log-boundary-cn-alt-v1` | `firewall_log` | `samples/scenarios/multi-hop-trace-001/15_boundary_firewall_vendor_alt.csv` | Boundary firewall CN alternate headers |
| `BMAPT-router_nat-generic-v1` | `router_nat` | `samples/scenarios/multi-hop-trace-001/05_router_nat.csv` | Generic router NAT canonical CSV |
| `BMAPT-dhcp-inventory-generic-v1` | `dhcp_inventory` | `samples/scenarios/multi-hop-trace-001/06_dhcp_inventory.csv` | Generic DHCP inventory canonical CSV |

The router NAT and DHCP templates may map canonical columns to same-name canonical sample headers. They are still useful as guided presets and as a stable framework for future sample-backed alternate headers.

Every template must include:

* `template_id`
* `name`
* `description`
* `source = builtin`
* `kind = builtin_generic`
* `verified_vendor = false`
* `target_source_type`
* `column_map`
* `constants`
* `time_format`
* `canonical_schema_version`
* `sample_basis`
* `warnings`

## 6. Storage and Resource Model

Built-in template resources live in the repository and portable package:

```text
templates/mapping/builtin/
  BMAPT-firewall_log-boundary-cn-alt-v1.json
  BMAPT-router_nat-generic-v1.json
  BMAPT-dhcp-inventory-generic-v1.json
```

They are read-only product resources. They are not copied into:

```text
cases/<case_id>/config/mappings/templates/
```

unless a future explicit "save as case-local template" feature is designed. v1 does not add that action.

Portable packaging must include `templates/mapping/builtin/` so the API can load templates relative to `TRACEUSB_HOME` after drive-letter changes.

## 7. Backend API

Add a global read-only endpoint under the existing mapping schema router:

### List Built-in Templates

`GET /api/imports/mapping/builtin-templates`

Behavior:

* Load JSON files from `TRACEUSB_HOME/templates/mapping/builtin/`.
* Validate each template against current `CANONICAL_SCHEMA_VERSION`.
* Validate target source type through `NAT_SOURCE_SCHEMAS`.
* Validate `column_map` and `constants` only use accepted canonical fields.
* Return valid templates sorted by target source type then name.
* Return malformed or incompatible template files as bounded warnings without failing valid templates.
* Do not read case.db.
* Do not write audit.
* Do not call MiniMax.
* Do not expose secrets.

Response:

```json
{
  "canonical_schema_version": "v1",
  "templates": [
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
        "protocol": "协议"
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
  ],
  "warnings": []
}
```

No per-template get endpoint is required in v1. The list payload is small and contains the full prefill data.

## 8. Backend Service Design

Create a focused service module:

```text
backend/app/services/builtin_mapping_templates.py
```

Responsibilities:

* Define `BuiltinMappingTemplate`.
* Define `list_builtin_mapping_templates(runtime)`.
* Resolve built-in template root from `runtime.home / "templates" / "mapping" / "builtin"`.
* Validate template IDs with a strict pattern: `BMAPT-[A-Za-z0-9_.-]+`.
* Validate `source == "builtin"`.
* Validate `kind == "builtin_generic"`.
* Validate `verified_vendor is false`.
* Validate `canonical_schema_version == CANONICAL_SCHEMA_VERSION`.
* Validate accepted canonical fields using the existing NAT schema.
* Return warning records for malformed templates.

This service must not depend on case workspace state.

## 9. Frontend API Contract

Extend `frontend/src/api/client.ts`:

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
  time_format?: string;
  canonical_schema_version: string;
  sample_basis: string;
  warnings: string[];
}

export interface BuiltinMappingTemplateListResponse {
  canonical_schema_version: string;
  templates: BuiltinMappingTemplateRecord[];
  warnings: Array<Record<string, unknown>>;
}

export async function listBuiltinMappingTemplates(): Promise<BuiltinMappingTemplateListResponse>
```

Endpoint used:

```text
GET /api/imports/mapping/builtin-templates
```

## 10. Frontend UI

Extend `frontend/src/components/FieldMappingPanel.tsx`.

UI changes:

* Load built-in templates on panel load.
* Add a second template selector labeled `内置通用模板 / Built-in Generic Template`.
* Keep the existing case-local selector labeled `当前案件模板 / Case-local Template`.
* Show built-in templates grouped separately from case-local templates.
* Selecting a built-in template pre-fills:
  * `target_source_type`
  * `timezone` from `constants.timezone`
  * `time_format`
  * `column_map`
* Selecting a built-in template clears Preview and Apply results.
* Selecting a built-in template does not call Preview or Apply Mapping.
* UI must display a warning/notice that built-in templates are not verified vendor support.
* UI should show `sample_basis` and `verified_vendor=false`.

Recommended copy:

```text
内置通用模板基于 TraceUSB synthetic samples 提供起步映射，不代表真实厂商认证。套用后仍需 Preview 验证字段和时间。
```

## 11. Audit and Evidence Boundary

Built-in template list and apply-to-form actions do not write audit because:

* The API list is read-only.
* The UI prefill is browser state only.
* Durable investigation state is created only when the operator later runs Apply Mapping.

The existing `import.mapping.applied` audit remains the durable record of the mapping that was actually applied.

Built-in templates must not appear as:

* Evidence ID
* Graph node
* Graph edge
* Task source
* Command source
* confirmed fact

## 12. Portable Packaging and Smoke

`scripts/build_portable.ps1` must copy:

```text
templates/mapping/builtin/
```

into:

```text
dist/TraceUSB-portable/templates/mapping/builtin/
```

Portable smoke should verify:

* `builtin_mapping_template_status=200`
* `builtin_mapping_template_count>=3`
* `builtin_mapping_template_has_firewall_generic=True`
* `builtin_mapping_template_labeled_generic=True`
* `builtin_mapping_template_verified_vendor_false=True`
* `builtin_mapping_template_has_sample_basis=True`
* `builtin_mapping_template_prefill_preview_status=200`
* `builtin_mapping_template_prefill_requires_manual_apply=True`

The smoke can use the built-in firewall template to build the same mapping request currently hardcoded for `15_boundary_firewall_vendor_alt.csv`, then run Preview. Apply remains a separate explicit API call in the smoke to confirm the existing mapping flow still works.

## 13. Documentation Updates

Update:

* `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  * Add Built-in Generic Mapping Templates v1.
  * Keep true vendor template library, header auto detection, AI guessing, batch mapping, transforms, and cross-case management as future.
* `docs/design/10_UI_WORKFLOW.md`
  * Add built-in generic template selector and warning copy.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  * Add `GET /api/imports/mapping/builtin-templates`.
* `docs/design/21_PORTABLE_PACKAGING.md`
  * Add built-in template resource copy and smoke keys.
* `docs/design/22_P0_STATUS_MATRIX.md`
  * Add a P1 progress entry for Built-in Generic Mapping Templates v1 after verification.
  * Preserve P0 `release_candidate` status.

## 14. Testing Strategy

Backend tests:

1. Built-in endpoint returns `canonical_schema_version=v1`.
2. Built-in endpoint returns at least the three v1 template IDs.
3. Each template has `source=builtin`, `kind=builtin_generic`, and `verified_vendor=false`.
4. Templates validate canonical fields against NAT schema.
5. Templates do not include `case_id`, `source_evidence_id`, Evidence paths, Evidence SHA256, normalized paths, command output, or secrets.
6. Malformed template file returns a bounded warning without failing valid templates.
7. Schema version mismatch returns a bounded warning.
8. The endpoint does not create a case directory or audit record.
9. API responses do not expose `MiniMax_API_KEY` or secret values.

Frontend UI-state tests:

1. API client exposes built-in template types and list function.
2. `FieldMappingPanel` imports and calls `listBuiltinMappingTemplates`.
3. UI renders `内置通用模板 / Built-in Generic Template`.
4. UI renders copy containing `not verified vendor support` or `非厂商认证`.
5. Applying a built-in template calls `form.setFieldsValue`.
6. Applying a built-in template clears Preview and Apply result state.
7. Applying a built-in template does not call `previewFieldMapping` or `applyFieldMapping`.
8. Built-in and case-local template selectors are visibly distinct.
9. Active Case change does not clear the loaded built-in template list unnecessarily, but still clears selected built-in template and preview/apply state.

Portable smoke:

* Verify built-in template endpoint.
* Use built-in firewall template payload for mapping preview against imported sample alternate CSV.
* Confirm label and `verified_vendor=false`.
* Confirm manual Preview and Apply semantics still hold through existing mapping keys.

## 15. Error Handling

* Missing built-in template directory: return 200 with `templates=[]` and a warning `builtin_template_directory_missing`.
* Malformed JSON: include warning with template path and bounded error message.
* Invalid target source type: include warning and skip template.
* Unknown canonical field: include warning and skip template.
* Wrong schema version: include warning and skip template.
* API response must remain successful if at least one valid built-in template is available.

## 16. Risks

### R1: Overclaiming vendor support

Mitigation: no vendor names, `kind=builtin_generic`, `verified_vendor=false`, explicit UI warning.

### R2: Wrong mapping produces misleading NAT Trace

Mitigation: template only pre-fills; Preview and Apply remain explicit. Existing missing-field validation blocks Apply.

### R3: UI clutter

Mitigation: v1 includes only three templates and separates built-in from case-local templates.

### R4: Schema drift

Mitigation: template carries `canonical_schema_version`, backend validates against current schema.

### R5: Portable resource path failure

Mitigation: load from `TRACEUSB_HOME/templates/mapping/builtin/` and verify in portable smoke.

## 17. Acceptance Criteria

This slice is complete when:

1. Built-in generic template JSON resources exist under `templates/mapping/builtin/`.
2. Backend can list valid built-in templates through `GET /api/imports/mapping/builtin-templates`.
3. Backend returns warnings for malformed or incompatible built-in templates without failing valid ones.
4. Built-in templates are labeled `builtin_generic` and `verified_vendor=false`.
5. Built-in templates contain no case-specific Evidence, path, command, or secret data.
6. Frontend can load and display built-in templates separately from case-local templates.
7. Applying a built-in template only pre-fills the form.
8. Applying a built-in template does not automatically call Preview or Apply Mapping.
9. Existing mapping Preview and Apply behavior remains unchanged.
10. Portable build includes built-in template resources.
11. Portable smoke verifies built-in template endpoint and label semantics.
12. Focused backend tests pass.
13. Frontend UI-state tests pass.
14. Frontend build passes.
15. Relevant design docs and status matrix are updated.
16. No MiniMax secret is exposed.
17. No command restriction, approval gate, default redaction, or LLM dependency is introduced.

## 18. Self-Review Notes

* No placeholders remain.
* The scope is one implementation slice.
* The feature is marked P1 and does not reopen P0 release-candidate status.
* The design explicitly avoids real vendor support claims.
* Built-in templates are deterministic, read-only resources.
* Preview/Apply remains mandatory.
* Evidence ID-gated conclusion policy remains unchanged.
