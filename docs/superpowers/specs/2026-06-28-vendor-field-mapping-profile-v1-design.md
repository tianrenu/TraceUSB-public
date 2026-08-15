# Vendor Field Mapping Profile v1 Design

## 1. Decision Summary

Next TraceUSB slice: **Vendor Field Mapping Profile v1 (backend-first)**.

External Claude review recommended this slice after DOCX export because it closes a practical MVP gap at the ingest boundary: current NAT Trace works only when `firewall_log`, `router_nat`, and `dhcp_inventory` CSV files already use TraceUSB's fixed internal column names. Real firewall, router, and DHCP exports often use vendor-specific or localized headers, so the current flow is still too brittle for field work.

Codex agrees with the direction, with one repo-grounded correction: Claude's first draft used `timestamp`, but the current code uses `event_time`. The implementation must make the current contract explicit before adding mapping, rather than inventing a new schema.

This slice should not change NAT Trace's matching algorithm. It should add a deterministic mapping layer that converts alternate-header CSV Evidence into canonical normalized CSV derived artifacts, then lets existing NAT Trace consume those normalized artifacts while preserving lineage back to original Evidence IDs.

## 2. Goals

1. Make NAT Trace's implicit column contract explicit in one canonical schema module.
2. Add backend mapping preview for alternate-header CSV Evidence.
3. Add backend mapping apply that writes a normalized derived CSV artifact and mapping profile JSON.
4. Preserve source Evidence ID lineage from normalized artifacts back to original raw Evidence.
5. Let NAT Trace use normalized artifacts without treating them as new raw customer Evidence.
6. Prove mapped alternate-header logs produce the same deterministic NAT Trace result as the fixed-header scenario.
7. Add focused tests, portable smoke keys, and design/status documentation.

## 3. Non-Goals

This slice does not implement:

* Rich frontend mapping wizard.
* Built-in vendor template library.
* Automatic vendor detection.
* Regex extraction, split/merge fields, calculated fields, or value-mapping tables.
* Cross-case reusable mapping profile library.
* Native `.evtx` parsing.
* New confirmed facts, Graph writes, or Task writes during mapping.
* A full time normalization engine.

Mapping is deterministic import preparation only. It must not create confirmed investigative conclusions.

## 4. Product Boundary

Users can import a vendor CSV as `generic_log` or another non-NAT source type, preview a mapping from source columns to a NAT Trace source type, apply the mapping, and then run NAT Trace using the normalized artifact.

The original Evidence stays immutable. The normalized artifact is a derived artifact, not a replacement for raw Evidence. Any later NAT Trace confirmed relation must still be traceable to the original source Evidence ID.

## 5. Canonical NAT Schema

Create a single source of truth for NAT Trace CSV contracts. The schema should distinguish:

* `required_for_import`: current fixed-header source type validator requirements.
* `consumed_by_nat_trace`: fields actually read by NAT Trace matching and enrichment.
* `optional`: fields accepted when present.

Current repo-grounded schema:

### firewall_log

`required_for_import`:

* `event_time`
* `src_ip`
* `src_port`
* `dst_ip`
* `dst_port`
* `protocol`

`consumed_by_nat_trace`:

* `event_time`
* `timezone`
* `src_ip`
* `src_port`
* `dst_ip`
* `dst_port`
* `nat_src_ip`
* `protocol`

`optional`:

* `timezone`
* `nat_src_ip`

### router_nat

`required_for_import`:

* `event_time`
* `inside_local_ip`
* `inside_local_port`
* `inside_global_ip`
* `inside_global_port`
* `outside_global_ip`
* `outside_global_port`
* `protocol`

`consumed_by_nat_trace`:

* `event_time`
* `timezone`
* `inside_local_ip`
* `inside_global_ip`
* `inside_global_port`
* `outside_global_ip`
* `outside_global_port`
* `protocol`

`optional`:

* `timezone`

### dhcp_inventory

`required_for_import`:

* `ip`

`consumed_by_nat_trace`:

* `ip`
* `hostname`
* `mac`
* `user`
* `department`
* `asset_owner`

`optional`:

* `hostname`
* `mac`
* `user`
* `department`
* `asset_owner`

The first implementation should move the existing `REQUIRED_COLUMNS_BY_SOURCE_TYPE` contract out of `log_import.py` or re-export it from the new schema module so future mapping and import validation cannot drift.

## 6. Mapping Profile Shape

Mapping request:

```json
{
  "evidence_id": "EV-20260628-0014",
  "target_source_type": "firewall_log",
  "column_map": {
    "event_time": "事件时间",
    "src_ip": "源地址",
    "src_port": "源端口",
    "dst_ip": "目的地址",
    "dst_port": "目的端口",
    "protocol": "协议",
    "nat_src_ip": "NAT后地址"
  },
  "constants": {
    "timezone": "+08:00"
  },
  "time_format": "%Y/%m/%d %H:%M:%S"
}
```

Rules:

* `column_map` maps canonical field name to source CSV column name.
* `constants` fills canonical fields that are absent from the source CSV.
* `time_format` is declarative metadata for v1 time handling. If `time_format` is supplied for an `event_time` mapping, v1 parses that field and writes ISO 8601 text into the normalized CSV. If `constants.timezone` is supplied and the parsed value is timezone-naive, v1 applies that timezone before writing ISO 8601. If parsing fails, v1 records `time_parse_warnings` and preserves the original value; NAT Trace will then surface existing `uncertain_time` behavior rather than guessing.
* `target_source_type` must be one of `firewall_log`, `router_nat`, or `dhcp_inventory`.
* All `required_for_import` fields must be provided by `column_map` or `constants` before apply can write artifacts.

Persisted profile JSON:

```json
{
  "profile_id": "MAP-firewall_log-abcdef12",
  "case_id": "CASE-20260628-demo",
  "source_evidence_id": "EV-20260628-0014",
  "target_source_type": "firewall_log",
  "column_map": {},
  "constants": {},
  "time_format": "%Y/%m/%d %H:%M:%S",
  "canonical_schema_version": "v1",
  "created_at": "2026-06-28T08:00:00Z",
  "normalized_rel_path": "cases/CASE-20260628-demo/derived/normalized/EV-20260628-0014.firewall_log.normalized.csv",
  "normalized_sha256": "...",
  "source_sha256": "...",
  "row_count": 1200
}
```

## 7. API Design

### Preview

`POST /api/cases/{case_id}/imports/mapping/preview`

Behavior:

* Reads the selected Evidence's stored raw file.
* Requires CSV input.
* Applies `column_map` and `constants`.
* Returns bounded normalized preview rows and validation details.
* Does not write files, database rows, Graph, Task, Command, or Audit.

Response shape:

```json
{
  "case_id": "CASE-...",
  "source_evidence_id": "EV-...",
  "target_source_type": "firewall_log",
  "preview_rows": [],
  "missing_required_fields": [],
  "unknown_canonical_fields": [],
  "missing_source_columns": [],
  "unmapped_source_columns": [],
  "time_parse_warnings": [],
  "row_count_total": 1200,
  "row_count_previewed": 20
}
```

### Apply

`POST /api/cases/{case_id}/imports/mapping/apply`

Behavior:

* Performs the same validation as preview.
* Fails with 400 if any required canonical field is missing.
* Writes normalized CSV and profile JSON.
* Writes `import.mapping.applied` audit.
* Does not write Graph / Task / Command.

Response shape:

```json
{
  "case_id": "CASE-...",
  "source_evidence_id": "EV-...",
  "target_source_type": "firewall_log",
  "profile_id": "MAP-firewall_log-abcdef12",
  "normalized_abs_path": "D:\\TraceUSB\\cases\\...\\derived\\normalized\\...",
  "normalized_rel_path": "cases/.../derived/normalized/...",
  "normalized_sha256": "...",
  "profile_abs_path": "D:\\TraceUSB\\cases\\...\\config\\mappings\\...",
  "profile_rel_path": "cases/.../config/mappings/...",
  "profile_sha256": "...",
  "row_count": 1200,
  "lineage": {
    "kind": "derived_normalized_csv",
    "source_evidence_id": "EV-..."
  },
  "audit": {
    "action_type": "import.mapping.applied",
    "audit_id": "..."
  }
}
```

## 8. Artifact Storage

Normalized CSV:

```text
cases/<case_id>/derived/normalized/<source_evidence_id>.<target_source_type>.normalized.csv
```

Mapping profile:

```text
cases/<case_id>/config/mappings/<profile_id>.json
```

Both paths must be returned as current absolute path and relative `TRACEUSB_HOME` path.

Normalized CSV column order should follow the canonical schema order for the target source type. Extra source columns are not copied into the normalized CSV in v1; they remain available in the original Evidence.

## 9. NAT Trace Integration

The smallest safe integration is to let NAT Trace read normalized artifacts in addition to raw Evidence records, without registering normalized files as ordinary raw Evidence.

Recommended v1 behavior:

* `run_nat_trace` continues to load existing `firewall_log`, `router_nat`, and `dhcp_inventory` Evidence records.
* It also loads mapping profile JSON files under `cases/<case_id>/config/mappings/`.
* For each profile, it loads the corresponding normalized CSV as the profile's `target_source_type`.
* The `EvidenceRows.evidence_id` used for rows from normalized artifacts remains the original `source_evidence_id`.
* Result `evidence_refs` therefore point to raw source Evidence IDs.
* Existing fixed-header scenario behavior remains unchanged.

This avoids creating new EvidenceRecord rows while preserving end-to-end traceability.

## 10. Audit

Use one audit action in v1:

* `import.mapping.applied`

Audit details:

* `case_id`
* `source_evidence_id`
* `target_source_type`
* `profile_id`
* `column_map`
* `constants`
* `time_format`
* `normalized_abs_path`
* `normalized_rel_path`
* `normalized_sha256`
* `profile_abs_path`
* `profile_rel_path`
* `profile_sha256`
* `row_count`
* `source_sha256`

Preview should not write audit in v1.

## 11. Error Handling

* Missing case or database: 404.
* Unknown `target_source_type`: 400.
* Evidence not found in the case: 404.
* Non-CSV source Evidence: 400.
* Unknown canonical field in `column_map` or `constants`: 400.
* Missing source column referenced by `column_map`: 400 for apply; preview returns `missing_source_columns`.
* Missing `required_for_import` fields: 400 for apply; preview returns `missing_required_fields`.
* Time parse failures: preview/apply return `time_parse_warnings`; v1 must not invent a timestamp. Failed rows preserve the original `event_time` value and rely on existing NAT Trace `uncertain_time` blocker if unparseable.

## 12. Testing Plan

Write tests before implementation.

Focused backend tests:

1. Canonical schema matches current `REQUIRED_COLUMNS_BY_SOURCE_TYPE` requirements.
2. Preview maps alternate source columns into canonical preview rows.
3. Preview reports missing required fields without writing files or audit.
4. Preview supports constants such as `timezone`.
5. Apply fails on missing required fields and does not write artifacts or audit.
6. Apply writes normalized CSV, profile JSON, SHA256 values, relative paths, and `import.mapping.applied` audit.
7. Apply preserves lineage to original `source_evidence_id`.
8. NAT Trace loads normalized mapped artifacts and returns the expected downstream host.
9. NAT Trace evidence refs for normalized rows point to original source Evidence IDs.
10. Generic raw Evidence remains unchanged and normalized artifacts do not become new raw Evidence records.
11. API 404/400 behavior for missing case, missing Evidence, invalid target source type, and non-CSV Evidence.

Portable smoke additions:

* `mapping_preview_status=200`
* `mapping_preview_missing_required_empty=True`
* `mapping_apply_status=200`
* `mapping_normalized_artifact_exists=True`
* `mapping_normalized_rel_under_derived=True`
* `mapping_profile_rel_under_config=True`
* `mapping_normalized_has_source_lineage=True`
* `nat_trace_on_mapped_log_matches_expected=True`
* `mapping_audit_present=True`
* `mapping_does_not_create_evidence_record=True`

## 13. Sample Data

Add alternate-header CSV fixtures under the existing multi-hop scenario or a new small mapping fixture directory.

Recommended v1 fixture:

* One alternate-header firewall CSV imported as `generic_log`.
* It contains the same flow as `02_boundary_firewall.csv`, but with localized or vendor-style column names and shuffled order.
* Existing fixed-header `router_nat` and `dhcp_inventory` Evidence can remain unchanged for the first backend slice.

Alternate-header router NAT and DHCP fixtures are deferred to later mapping coverage. v1 acceptance requires one alternate-header firewall CSV in a case where NAT Trace uses the normalized firewall artifact plus canonical router NAT and DHCP Evidence to produce the expected downstream host.

## 14. Documentation Updates

Update:

* `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  * Add mapping profile v1, canonical NAT schema, derived normalized storage.
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  * Add preview/apply endpoints.
* `docs/design/21_PORTABLE_PACKAGING.md`
  * Add mapping smoke step and keys.
* `docs/design/22_P0_STATUS_MATRIX.md`
  * After verification, add Vendor Field Mapping Profile v1 as verified.
  * Keep rich UI wizard, vendor templates, and complex transforms as future.

## 15. Risks

### R1: Time parsing scope creep

Vendor timestamps are messy. v1 must avoid becoming a time normalization engine. It should preserve values, surface warnings, and rely on existing NAT Trace blockers when parsing fails.

### R2: Wrong mapping creates wrong high-confidence result

Mapping is a manual assertion by the operator. Preview must show sample normalized rows, and apply audit must record the full mapping.

### R3: Evidence lineage breaks at normalized artifact

Normalized artifacts must point back to source Evidence. NAT Trace evidence refs must remain original Evidence IDs.

### R4: Source contract drift

Canonical schema, import validation, mapping validation, and NAT Trace tests must share one schema source.

### R5: Scope expands into UI wizard

This slice is backend-first. UI wizard should be a later slice after backend behavior and smoke are stable.

## 16. Acceptance Criteria

This slice is complete when:

1. Alternate-header CSV Evidence can be preview-mapped to a NAT Trace target source type.
2. Apply writes normalized CSV and profile JSON under the case workspace with SHA256 and portable paths.
3. Apply writes `import.mapping.applied` audit.
4. Existing raw Evidence is unchanged.
5. Normalized artifacts do not create new raw Evidence records.
6. NAT Trace can consume normalized mapped artifacts.
7. NAT Trace results preserve original source Evidence IDs in evidence refs.
8. Focused tests pass.
9. Portable smoke includes mapping keys and passes.
10. Full backend regression, frontend checks if touched, package manifest, hygiene, and secret scan remain green.
