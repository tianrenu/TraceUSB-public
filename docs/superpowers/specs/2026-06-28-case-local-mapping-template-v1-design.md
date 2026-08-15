# Case-Local Mapping Template v1 Design

## 1. Decision Summary

Next TraceUSB slice: **Case-Local Mapping Template v1**.

Claude external review recommended a narrower version of the previously listed “Rich field mapping wizard and vendor template library” gap. Codex agrees with the correction: implement only **case-local user-saved mapping templates**, not a built-in vendor matrix, automatic header detection, or transformation platform.

This slice makes the already verified Field Mapping UI faster to reuse inside one case. An operator can save a known-good manual mapping as a template after preview/apply, then apply that template to another CSV Evidence in the same case. Applying a template means pre-filling the form; the user must still run Preview and then Apply Mapping. The template never bypasses Evidence review or confirmed-fact gating.

## 2. Goals

1. Let users save `target_source_type + column_map + constants + time_format` as a case-local mapping template.
2. Store templates under the current case workspace with absolute and relative paths.
3. List and fetch templates for the current case.
4. Add UI controls to save the current mapping as a template and apply a saved template as a form prefill.
5. Keep template use deterministic and auditable.
6. Preserve case isolation: templates from one case must not appear in another case.
7. Keep existing mapping preview/apply semantics unchanged.
8. Add tests, portable smoke keys, and docs/status updates.

## 3. Non-Goals

This slice does not implement:

* Built-in vendor template library.
* Header auto detection or confidence scoring.
* AI column guessing.
* Cross-case or global template management.
* Template editing; saving an updated mapping creates a new template.
* Regex extraction, split/merge fields, calculated fields, or value mapping.
* Batch apply to many Evidence files.
* Direct Apply Mapping from a template without Preview.
* New EvidenceRecord rows, Graph writes, Task writes, Command writes, or confirmed facts.
* MiniMax calls, command execution, approval gates, command restrictions, or default redaction.

## 4. Product Semantics

Templates are operator-created shortcuts, not vendor intelligence.

The expected workflow:

1. User imports a vendor CSV Evidence.
2. User manually fills Field Mapping.
3. User runs Preview.
4. User runs Apply Mapping.
5. User optionally saves the mapping as a case-local template.
6. For another CSV Evidence in the same case, user selects the template.
7. The UI pre-fills `Target Source Type`, canonical column mapping, constants, and time format.
8. User still runs Preview and Apply Mapping.

This keeps templates as “省打字” only. They do not replace user validation.

## 5. Storage Model

Template directory:

```text
cases/<case_id>/config/mappings/templates/
```

Template file:

```text
cases/<case_id>/config/mappings/templates/<template_id>.json
```

Template JSON:

```json
{
  "template_id": "MAPT-firewall_log-abcdef123456",
  "case_id": "CASE-20260628-demo",
  "name": "Firewall CSV CN headers",
  "target_source_type": "firewall_log",
  "column_map": {
    "event_time": "事件时间",
    "src_ip": "源地址"
  },
  "constants": {
    "timezone": "+08:00"
  },
  "time_format": "%Y/%m/%d %H:%M:%S",
  "canonical_schema_version": "v1",
  "created_at": "2026-06-28T12:00:00+00:00"
}
```

Template metadata returned by API also includes:

* `template_abs_path`
* `template_rel_path`
* `template_sha256`
* `audit.action_type`
* `audit.audit_id`

The template must not contain:

* `source_evidence_id`
* source Evidence path
* source SHA256
* normalized artifact path
* normalized artifact SHA256
* API keys, tokens, passwords, `.env` content, or command output

## 6. Backend API

Add endpoints under existing case mapping API:

### Save Template

`POST /api/cases/{case_id}/imports/mapping/templates`

Request:

```json
{
  "name": "Firewall CSV CN headers",
  "target_source_type": "firewall_log",
  "column_map": {},
  "constants": {},
  "time_format": "%Y/%m/%d %H:%M:%S"
}
```

Behavior:

* Validate case directory and case database.
* Validate `target_source_type` using existing NAT schema.
* Validate `column_map` and `constants` contain only accepted canonical fields.
* Write the template JSON under `config/mappings/templates/`.
* Compute `template_sha256`.
* Write `mapping.template.saved` audit.
* Return template metadata and audit info.

Response:

```json
{
  "case_id": "CASE-...",
  "template_id": "MAPT-firewall_log-abcdef123456",
  "name": "Firewall CSV CN headers",
  "target_source_type": "firewall_log",
  "column_map": {},
  "constants": {},
  "time_format": "%Y/%m/%d %H:%M:%S",
  "canonical_schema_version": "v1",
  "created_at": "2026-06-28T12:00:00+00:00",
  "template_abs_path": "D:\\TraceUSB\\cases\\...\\config\\mappings\\templates\\...",
  "template_rel_path": "cases/.../config/mappings/templates/...",
  "template_sha256": "...",
  "audit": {
    "action_type": "mapping.template.saved",
    "audit_id": "..."
  }
}
```

### List Templates

`GET /api/cases/{case_id}/imports/mapping/templates`

Behavior:

* Validate case directory and case database.
* Read template JSON files under `config/mappings/templates/`.
* Return sorted templates.
* Invalid template files should be returned as bounded warning entries rather than breaking the whole list.
* This endpoint does not write audit.

Response:

```json
{
  "case_id": "CASE-...",
  "templates": [],
  "warnings": []
}
```

### Get Template

`GET /api/cases/{case_id}/imports/mapping/templates/{template_id}`

Behavior:

* Validate case directory and case database.
* Resolve only files under `config/mappings/templates/`.
* Validate `case_id` and `canonical_schema_version`.
* Return 404 when missing.
* Return 400 when malformed or schema-incompatible.
* This endpoint does not write audit.

## 7. Service Design

Extend `backend/app/services/field_mapping.py` with focused functions:

* `FieldMappingTemplateRequest`
* `save_mapping_template(runtime, case_id, request)`
* `list_mapping_templates(runtime, case_id)`
* `get_mapping_template(runtime, case_id, template_id)`

Template IDs:

```text
MAPT-<target_source_type>-<sha1 of case_id + name + target_source_type + column_map + constants + time_format + schema_version>
```

Repeated save of the same template payload overwrites the same deterministic file and writes a new audit event. This keeps the behavior idempotent for repeated demos while still auditable.

`list_mapping_templates` must ignore `config/mappings/*.json` profile files and only scan `config/mappings/templates/*.json`.

## 8. Frontend UI

Extend `frontend/src/components/FieldMappingPanel.tsx`.

New controls:

* Template selector: `套用模板 / Apply Template`
* Refresh templates button
* Template name input
* Save template button: `保存模板 / Save Template`

UI rules:

* Load templates for current Active Case.
* Clear template list, selected template, and template errors on Active Case change.
* Applying a template pre-fills:
  * `target_source_type`
  * `column_map`
  * `timezone` from `constants.timezone`
  * `time_format`
* Applying a template clears existing Preview and Apply result.
* Applying a template does not call Preview or Apply Mapping automatically.
* Save Template is available when the form has `target_source_type` and at least one `column_map` or constant.
* After a successful save, reload the template list.
* UI text must make clear:

```text
模板只会预填字段映射，仍需运行 Preview 后再 Apply Mapping。
```

Display template save result:

* `Template ID`
* `Template Rel Path`
* `Template SHA256`
* `Audit ID`

Rel path is shown before abs path if abs path is shown.

## 9. Audit

Add one audit action:

* `mapping.template.saved`

Audit details:

* `case_id`
* `template_id`
* `name`
* `target_source_type`
* `column_map`
* `constants`
* `time_format`
* `canonical_schema_version`
* `template_abs_path`
* `template_rel_path`
* `template_sha256`

Template list/get/read operations do not write audit.

No `mapping.template.applied` audit is required in v1 because applying a template is a frontend prefill action and does not mutate case state. The durable audit remains `mapping.template.saved` and the later `import.mapping.applied` if the user applies the mapping.

## 10. Error Handling

* Missing case directory or database: 404.
* Unknown `target_source_type`: 400.
* Unknown canonical field in `column_map` or `constants`: 400.
* Empty template name: 400.
* Template not found: 404.
* Template with different `case_id`: 400.
* Template with incompatible `canonical_schema_version`: 400.
* Malformed JSON in list endpoint: include bounded warning and continue.
* Malformed JSON in get endpoint: 400.

## 11. Testing Strategy

Backend tests:

1. Saving a template writes JSON under `cases/<case_id>/config/mappings/templates/`.
2. Save response includes rel path, abs path, SHA256, schema version, and `mapping.template.saved` audit.
3. Template JSON does not contain `source_evidence_id`, normalized paths, or Evidence SHA256.
4. List templates returns only current case templates and ignores mapping profile JSON files.
5. Get template returns reusable mapping fields.
6. Unknown canonical fields and unknown target source type return 400 through API.
7. Missing template returns 404.
8. Schema mismatch returns 400.
9. Malformed template in list returns warning without failing valid templates.
10. Template save/list/get responses do not expose `MiniMax_API_KEY` or secret values.

Frontend UI-state tests:

1. API client exposes mapping template request/response types and `save/list/get` functions.
2. `FieldMappingPanel` imports the new API functions.
3. UI renders Apply Template selector, Save Template button, and template name input.
4. Applying a template calls `form.setFieldsValue` and clears preview/apply state.
5. Applying a template does not call `previewFieldMapping` or `applyFieldMapping` automatically.
6. Active Case change clears template list/result/error state and reloads templates.
7. UI displays template rel path, SHA256, and Audit ID after save.
8. UI states that templates only prefill mapping and still require Preview.

Portable smoke:

* `mapping_template_save_status=200`
* `mapping_template_list_status=200`
* `mapping_template_list_has_saved=True`
* `mapping_template_get_status=200`
* `mapping_template_has_no_source_evidence=True`
* `mapping_template_audit_present=True`

Existing mapping smoke keys must remain passing.

## 12. Documentation Updates

Update:

* `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  * Add Case-Local Mapping Template v1 workflow and boundary.
* `docs/design/10_UI_WORKFLOW.md`
  * Add Field Mapping template save/apply controls.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  * Add mapping template endpoints.
* `docs/design/21_PORTABLE_PACKAGING.md`
  * Add template smoke keys.
* `docs/design/22_P0_STATUS_MATRIX.md`
  * Add Case-Local Mapping Template v1 after verification.
  * Keep built-in vendor library, auto detection, transforms, batch mapping, and cross-case management as future.

## 13. Risks

### R1: Scope creeps into vendor matrix

Mitigation: v1 stores only operator-created case-local templates. No built-in templates, no vendor names, no auto detection.

### R2: Template bypasses validation

Mitigation: applying a template only pre-fills the form. Preview and Apply Mapping remain separate explicit actions.

### R3: Wrong template applied to different CSV shape

Mitigation: Preview surfaces missing source columns and missing required fields before Apply Mapping can run.

### R4: Template schema drift

Mitigation: store `canonical_schema_version` and reject incompatible templates on get/apply-to-form.

### R5: Case isolation failure

Mitigation: templates are stored under the case directory, APIs are case-scoped, and UI clears template state on Active Case change.

## 14. Acceptance Criteria

This slice is complete when:

1. Backend can save, list, and fetch case-local mapping templates.
2. Template files are stored under current case `config/mappings/templates/`.
3. Save writes `mapping.template.saved` audit.
4. Template JSON contains reusable mapping rules and does not bind to a source Evidence.
5. UI can save the current mapping as a template.
6. UI can apply a saved template as a form prefill.
7. Template apply does not automatically call Preview or Apply Mapping.
8. Active Case changes clear template state.
9. Focused backend tests pass.
10. Frontend UI-state tests pass.
11. Frontend build passes.
12. Portable smoke includes template keys and passes.
13. Design docs and status matrix are updated after verification.
14. No MiniMax secret is exposed.
15. No command restriction, approval gate, default redaction, or LLM dependency is introduced.

## 15. Self-Review Notes

* No placeholders remain.
* The scope is one implementation slice.
* Template semantics are case-local and deterministic.
* The design explicitly rejects built-in vendor matrix, auto detection, transforms, batch mapping, and cross-case template management.
* The template never bypasses Preview or Evidence ID-gated conclusions.
* Existing Field Mapping Profile and NAT Trace behavior remain unchanged.
