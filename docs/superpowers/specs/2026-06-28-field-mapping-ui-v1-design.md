# Field Mapping UI v1 Design

## 1. Goal

Build the minimal usable UI for the already implemented Vendor Field Mapping Profile v1 backend.

This slice lets an operator take an already imported CSV Evidence, manually map vendor or Chinese column names to TraceUSB canonical NAT Trace fields, preview normalized rows, apply the mapping, and then run NAT Trace using the derived normalized artifact.

The goal is to close the import workflow loop. This is not a general data integration platform.

## 2. Strategic Review Summary

Claude external review recommended **Minimal Vendor Field Mapping UI v1** as the next slice after backend field mapping.

Key points from the review:

- The backend mapping capability is verified but not reachable from the Web UI.
- The highest ROI next step is to expose manual `column_map + constants + preview + apply`.
- Do not expand into auto vendor detection, reusable template libraries, regex transforms, batch mapping, or cross-case profile reuse.
- Add a small backend `GET /api/imports/mapping/schema` endpoint so the frontend renders canonical fields from the backend schema instead of hardcoding a second schema copy.
- Preserve derived artifact semantics: normalized CSV is not a new EvidenceRecord and must be shown as a derived artifact sourced from the original Evidence ID.
- Clear mapping UI state when Active Case changes.

Codex agrees with this recommendation. It matches the current repo state: `backend/app/api/mapping.py` already exposes preview/apply, `backend/app/services/nat_schema.py` owns canonical NAT schemas, and `frontend/src/api/client.ts` plus `frontend/src/pages/LogImport.tsx` do not yet expose mapping functions or UI.

## 3. Scope

In scope:

- Add a read-only backend mapping schema endpoint.
- Add frontend mapping request/response types and API client functions.
- Add a Field Mapping panel inside `LogImport.tsx`.
- Let the operator select a CSV Evidence from the current Active Case.
- Let the operator choose target source type:
  - `firewall_log`
  - `router_nat`
  - `dhcp_inventory`
- Render canonical fields from backend schema.
- Accept manual `column_map`, `constants.timezone`, and optional `time_format`.
- Run mapping preview.
- Display normalized preview rows, missing required fields, missing source columns, unmapped source columns, and time parse warnings.
- Disable or clearly block apply when preview indicates missing required fields or missing source columns.
- Run mapping apply.
- Display normalized CSV rel path, profile rel path, SHA256 values, source Evidence ID, and audit ID.
- Label normalized output as derived data, not raw Evidence.
- Clear mapping state when Active Case changes.
- Update design docs and status matrix during implementation.
- Add focused backend and frontend tests plus a portable smoke key for `mapping_schema_status=200`.

Out of scope:

- Automatic vendor detection.
- AI column guessing.
- Reusable vendor template library.
- Cross-case mapping profile reuse.
- UI management or editing of saved profiles.
- Regex extraction, split fields, merge fields, calculated fields, or value mapping.
- Batch mapping.
- Drag-and-drop visual mapping.
- Browser file upload.
- Creating EvidenceRecord rows for normalized artifacts.
- Graph, Task, Command, or confirmed fact mutation during preview/apply beyond the backend's existing `import.mapping.applied` audit on apply.
- Default redaction, approval gates, command restrictions, or MiniMax calls.

## 4. Product Semantics

Field Mapping UI is part of Log Import.

The operator first imports a vendor CSV as `generic_log` or another non-NAT source type. Then the operator maps that raw Evidence into a NAT Trace target source type. The original raw Evidence remains immutable and remains the source of truth.

The apply result is a derived normalized CSV plus a mapping profile JSON:

- normalized CSV: `cases/<case_id>/derived/normalized/<source_evidence_id>.<target_source_type>.normalized.csv`
- mapping profile: `cases/<case_id>/config/mappings/<profile_id>.json`

The UI must describe these files as:

- `Derived normalized CSV`
- `Mapping Profile`
- `源 Evidence ID`

It must not present the normalized CSV as a new Evidence ID.

## 5. Backend Schema Endpoint

Add:

`GET /api/imports/mapping/schema`

This endpoint is global and read-only because it only returns canonical schema metadata. It does not require a `case_id`.

Response shape:

```json
{
  "canonical_schema_version": "v1",
  "source_types": {
    "firewall_log": {
      "source_type": "firewall_log",
      "required_for_import": [
        "event_time",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "protocol"
      ],
      "consumed_by_nat_trace": [
        "event_time",
        "timezone",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "nat_src_ip",
        "protocol"
      ],
      "optional": ["timezone", "nat_src_ip"],
      "normalized_csv_fields": [
        "event_time",
        "timezone",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "nat_src_ip",
        "protocol"
      ]
    }
  }
}
```

Implementation should serialize `backend/app/services/nat_schema.py::NAT_SOURCE_SCHEMAS`.

Endpoint constraints:

- No MiniMax call.
- No case.db read or write.
- No audit write.
- No command execution.
- No secret exposure.
- Stable key order is preferred for deterministic frontend rendering and tests.

## 6. Frontend API Contract

Add to `frontend/src/api/client.ts`:

- `MappingSourceType = "firewall_log" | "router_nat" | "dhcp_inventory"`
- `MappingSourceSchema`
- `MappingSchemaResponse`
- `MappingRequest`
- `MappingPreviewResponse`
- `MappingApplyResponse`
- `getMappingSchema()`
- `previewFieldMapping(caseId, request)`
- `applyFieldMapping(caseId, request)`

Request shape:

```ts
export interface MappingRequest {
  evidence_id: string;
  target_source_type: MappingSourceType;
  column_map: Record<string, string>;
  constants: Record<string, string>;
  time_format?: string;
  preview_limit: number;
}
```

Preview response must include:

- `case_id`
- `source_evidence_id`
- `target_source_type`
- `preview_rows`
- `missing_required_fields`
- `unknown_canonical_fields`
- `missing_source_columns`
- `unmapped_source_columns`
- `time_parse_warnings`
- `row_count_total`
- `row_count_previewed`
- `source_sha256`

Apply response must include:

- `profile_id`
- `normalized_abs_path`
- `normalized_rel_path`
- `normalized_sha256`
- `profile_abs_path`
- `profile_rel_path`
- `profile_sha256`
- `row_count`
- `lineage.source_evidence_id`
- `audit.action_type`
- `audit.audit_id`
- `time_parse_warnings`

The frontend should display rel paths first. Abs paths may be displayed as copyable secondary detail, but must not be recomputed or concatenated in frontend code.

## 7. Log Import UI Design

Do not add a new top-level page. Add a third tab or adjacent panel in `LogImport.tsx` named:

- `字段映射 / Field Mapping`

Recommended UI layout:

- Left control panel:
  - Active `case_id`, read from `useCaseContext()`
  - Evidence selector populated from `GET /api/cases/{case_id}/evidence`
  - Target Source Type select
  - Constants:
    - `timezone`
  - Optional `time_format`
  - Canonical field mapping table
  - Preview button
  - Apply button
- Right result panel:
  - Preview validation summary
  - Preview normalized rows table
  - Apply result cards
  - Derived artifact and lineage notice

Evidence selector:

- Source list comes from current case Evidence.
- Show `evidence_id`, `source_type`, `original_filename`, and `stored_rel_path`.
- Prefer non-NAT imported CSV Evidence in the visual ordering.
- Do not hard block selecting controlled NAT source types. Backend validation remains authoritative, but UI should explain that mapping is usually for vendor CSV imported as `generic_log`.

Canonical mapping table:

- Rows are `normalized_csv_fields` from selected target schema.
- Columns:
  - Canonical Field
  - Required
  - Source CSV Column
  - Constant
- `Required` is true when field is in `required_for_import`.
- `Constant` is only needed for fields like `timezone`; v1 can implement constants as a small key/value area rather than a per-row editor.
- The form stores only non-empty source column mappings in `column_map`.
- The form stores only non-empty constants in `constants`.

UI text must follow TraceUSB language policy: Chinese UI with English security terms. Examples:

- `源 Evidence`
- `Target Source Type`
- `Preview`
- `Apply Mapping`
- `Derived normalized CSV`
- `Mapping Profile`
- `Audit ID`
- `time_parse_warnings`

## 8. Data Flow

Initial load:

1. `LogImport.tsx` loads import source types as it does today.
2. Field Mapping panel additionally loads:
   - `GET /api/imports/mapping/schema`
   - `GET /api/cases/{case_id}/evidence`

Preview:

1. Operator selects source Evidence.
2. Operator selects target source type.
3. UI renders canonical fields from schema.
4. Operator fills source column names and constants.
5. UI calls `POST /api/cases/{case_id}/imports/mapping/preview`.
6. UI displays preview rows and validation details.
7. Preview remains read-only and must not show an audit ID.

Apply:

1. Apply is enabled only after a successful preview that does not report missing required fields or missing source columns.
2. UI calls `POST /api/cases/{case_id}/imports/mapping/apply` using the same mapping payload.
3. UI displays derived artifact paths, SHA256 values, lineage, row count, and audit ID.
4. UI shows a short next-action hint: `可切换到 NAT Trace 回溯，使用该 Mapping Profile 参与匹配。`

NAT Trace integration:

- No direct new NAT Trace API parameter is needed.
- Existing NAT Trace backend already reads mapping profiles under the case workspace.
- UI does not create a new Evidence record for the normalized artifact.

## 9. State Management and Case Isolation

Field Mapping state must be bound to current Active Case.

When `caseId` from `useCaseContext()` changes, the panel must clear:

- selected Evidence ID
- selected target source type if schema is unavailable
- column map form values
- constants
- time format
- preview response
- apply response
- mapping error messages

It must then reload the Evidence list for the new case.

This prevents applying a mapping from one case to another and follows the existing workspace runtime control principle.

## 10. Validation and Error Handling

Preview validation display:

- `missing_required_fields`: warning or error alert.
- `missing_source_columns`: warning or error alert.
- `unknown_canonical_fields`: error alert, should not normally happen if schema is backend-driven.
- `unmapped_source_columns`: info alert or small tag list.
- `time_parse_warnings`: warning list with line number, value, time format, and error.

Apply guard:

- Disable Apply until a preview has succeeded.
- Disable Apply if `missing_required_fields.length > 0`.
- Disable Apply if `missing_source_columns.length > 0`.
- If backend still returns 400, display the backend detail and keep the preview visible.

Request errors:

- Missing case or Evidence: show an Ant Design `Alert`.
- Non-CSV Evidence: show backend message and keep selected Evidence visible.
- Network or server failure: show concise error and do not clear previous successful preview.

Empty states:

- No Evidence in case: `当前案件暂无可映射 Evidence。`
- No preview yet: `填写字段映射后先运行 Preview。`
- Apply not run yet: no placeholder card unless preview is successful.

## 11. Evidence Lineage and Audit Presentation

Apply result must show:

- `源 Evidence ID`: `lineage.source_evidence_id`
- `Derived normalized CSV Rel Path`
- `Mapping Profile Rel Path`
- `Normalized SHA256`
- `Profile SHA256`
- `Row Count`
- `Audit ID`

The UI should use a clear notice:

`Normalized CSV 是派生数据，源自原始 Evidence，不会创建新的 EvidenceRecord。NAT Trace 结论仍应回溯到源 Evidence ID。`

Preview must not show audit fields and must not imply persistence.

Apply result must not duplicate or fabricate audit events. It only displays the backend returned `import.mapping.applied` audit.

## 12. Path Policy

Display order:

1. `normalized_rel_path`
2. `profile_rel_path`
3. `normalized_abs_path`
4. `profile_abs_path`

Rel paths are the primary portable reference. Abs paths are current-runtime details only.

Frontend must not derive abs paths from rel paths because the mobile drive letter can change.

## 13. Testing Strategy

Backend tests:

- `GET /api/imports/mapping/schema` returns `canonical_schema_version=v1`.
- Response contains `firewall_log`, `router_nat`, and `dhcp_inventory`.
- Response serializes required, consumed, optional, and normalized fields from `NAT_SOURCE_SCHEMAS`.
- Response does not include `MiniMax_API_KEY` or any secret value.
- Schema endpoint is read-only and does not require a case.

Frontend API tests:

- `client.ts` exposes mapping schema, preview, and apply interfaces.
- `client.ts` uses:
  - `GET /api/imports/mapping/schema`
  - `POST /api/cases/${encodeURIComponent(caseId)}/imports/mapping/preview`
  - `POST /api/cases/${encodeURIComponent(caseId)}/imports/mapping/apply`

Frontend UI-state tests:

- `LogImport.tsx` renders `字段映射 / Field Mapping`.
- LogImport imports `getCaseEvidence`, `getMappingSchema`, `previewFieldMapping`, and `applyFieldMapping`.
- Mapping panel renders source Evidence selector, Target Source Type selector, timezone, time_format, Preview, and Apply controls.
- Apply is disabled when preview reports missing required fields.
- Apply is disabled when preview reports missing source columns.
- Apply result renders derived normalized CSV, mapping profile, source Evidence ID, SHA256, and audit ID labels.
- Mapping state is cleared in a `useEffect` when `caseId` changes.
- UI text labels normalized CSV as derived data and does not present it as a new EvidenceRecord.

Focused manual/browser QA after implementation:

- Load `multi-hop-trace-001`.
- Import `15_boundary_firewall_vendor_alt.csv` as `generic_log`.
- Open Log Import Field Mapping.
- Select the vendor CSV Evidence.
- Choose `firewall_log`.
- Fill Chinese source column mappings and `timezone=+08:00`.
- Preview shows normalized rows.
- Apply writes derived artifact.
- NAT Trace preview still identifies the expected downstream host.

Portable smoke:

- Add `mapping_schema_status=200`.
- Existing mapping smoke keys must remain passing:
  - `mapping_preview_status=200`
  - `mapping_apply_status=200`
  - `mapping_normalized_has_source_lineage=True`
  - `nat_trace_on_mapped_log_matches_expected=True`
  - `mapping_does_not_create_evidence_record=True`

## 14. Documentation Updates

During implementation update:

- `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  - Mark minimal Field Mapping UI v1 as implemented after verification.
- `docs/design/10_UI_WORKFLOW.md`
  - Update Log Import section with Field Mapping panel workflow.
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - Add `GET /api/imports/mapping/schema`.
- `docs/design/21_PORTABLE_PACKAGING.md`
  - Add `mapping_schema_status=200` smoke key if implemented in smoke.
- `docs/design/22_P0_STATUS_MATRIX.md`
  - Split backend Vendor Field Mapping Profile and minimal Field Mapping UI if needed.
  - Keep rich wizard, template library, auto detection, and complex transforms as future.

## 15. Acceptance Criteria

This slice is complete when:

1. Frontend can fetch canonical mapping schema from backend.
2. Frontend can preview mapping for an existing CSV Evidence in the current Active Case.
3. Preview shows normalized rows and validation details.
4. Apply is blocked in UI when required fields or source columns are missing.
5. Apply writes backend derived artifacts and displays rel paths, SHA256 values, row count, source Evidence ID, and audit ID.
6. UI explicitly labels normalized CSV as derived data and not a new EvidenceRecord.
7. Case change clears mapping UI state and reloads the Evidence list.
8. Frontend displays rel paths first and does not recompute abs paths.
9. Backend schema endpoint tests pass.
10. Frontend UI-state tests pass.
11. Frontend build passes.
12. Existing backend mapping and NAT Trace tests remain passing.
13. Portable smoke keeps existing mapping keys passing and includes `mapping_schema_status=200` if the smoke script is updated in this slice.
14. No MiniMax secret is exposed.
15. No command restriction, approval gate, default redaction, or LLM dependency is introduced.

## 16. Risks

### R1: Scope creep into a template platform

Mitigation: v1 only supports manual one-Evidence mapping. Saved profiles are backend artifacts from apply, not a UI-managed template library.

### R2: Frontend schema drift

Mitigation: frontend renders canonical fields from `GET /api/imports/mapping/schema`.

### R3: Operator creates a wrong mapping

Mitigation: preview normalized rows before apply and audit the full mapping on apply. The UI cannot guarantee semantic correctness.

### R4: Derived artifact mistaken as raw Evidence

Mitigation: UI labels normalized CSV as derived data and shows source Evidence ID prominently.

### R5: Cross-case state contamination

Mitigation: clear mapping state on Active Case change and reload Evidence from the new case.

### R6: Portable path confusion

Mitigation: display rel paths first and treat abs paths as current-runtime details only.

## 17. Self-Review Notes

- No placeholders or open implementation decisions remain.
- The scope is narrow enough for one implementation plan.
- The design preserves Initial Full-Access Prototype boundaries.
- The design adds no command whitelist, dangerous-operation blocker, approval gate, default redaction, or MiniMax call.
- Evidence lineage stays anchored to original Evidence IDs.
- The backend schema endpoint prevents frontend/backend canonical field drift.
- Rich wizard, vendor templates, auto detection, and complex transforms remain explicitly future work.
