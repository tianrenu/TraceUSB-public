# Rich Field Mapping Wizard v1 Design

## 1. Goal

Rich Field Mapping Wizard v1 turns the existing Field Mapping surface into a more practical deterministic import-preparation workflow for messy customer CSV logs.

The slice adds bounded per-field transforms and preview diff evidence to the existing mapping pipeline. It does not claim vendor-certified support, does not call an LLM, does not create confirmed facts, and does not bypass the existing Preview then Apply workflow.

## 2. External Review Summary

`strategic-claude-review` recommended this as the next P1 slice after Complex Synthetic Lab Pack v1 because synthetic verification is now strong, and the next practical gap is getting real customer CSV logs into TraceUSB with less manual friction.

Claude's key constraints are adopted:

* use deterministic generic mapping, not vendor-certified support;
* keep transforms small and auditable;
* require preview diff before apply;
* persist transform configuration in profile and audit;
* preserve source Evidence lineage;
* keep Linux live collection and release refresh out of this feature slice.

## 3. Current Baseline

Existing implemented pieces:

* `GET /api/imports/mapping/schema`
* `POST /api/cases/{case_id}/imports/mapping/suggest`
* `POST /api/cases/{case_id}/imports/mapping/preview`
* `POST /api/cases/{case_id}/imports/mapping/apply`
* case-local Mapping Templates
* Built-in Generic Mapping Templates marked `verified_vendor=false`
* `frontend/src/components/FieldMappingPanel.tsx`
* portable smoke keys for schema, suggest, preview, apply, template, lineage, NAT Trace consumption

## 4. Scope

### In Scope

1. Add optional `transforms` to mapping request, mapping templates, mapping profiles, and audit details.
2. Support four deterministic transform types:
   * `regex_extract`
   * `split_part`
   * `merge`
   * `value_map`
3. Return bounded `transform_preview` and `transform_warnings` from Preview and Apply responses.
4. Treat transform source columns as source dependencies for missing-source validation.
5. Treat a configured transform as satisfying required-field mapping when its source columns exist.
6. Include transforms in profile/template hashes so changed transforms produce different IDs.
7. Add UI controls in `FieldMappingPanel.tsx` for transform type and parameters.
8. Add UI copy naming this a generic deterministic mapping wizard, not vendor-certified support.
9. Extend portable smoke and status matrix with deterministic transform keys.

### Out of Scope

* true vendor-certified template library;
* AI column guessing;
* arbitrary Python/JavaScript expressions;
* conditional logic, loops, custom scripts, or a general ETL engine;
* batch multi-file mapping;
* cross-case template governance;
* automatic Preview or Apply;
* creating EvidenceRecord, Graph, Task, Command, or confirmed fact from a transform.

## 5. API Contract

`MappingRequest` gains:

```json
{
  "transforms": {
    "src_ip": {
      "type": "regex_extract",
      "source_column": "源地址",
      "pattern": "^SRC=(\\d+\\.\\d+\\.\\d+\\.\\d+)$",
      "group": 1
    }
  }
}
```

`transforms` is optional and defaults to `{}`. Existing callers that only send `column_map`, `constants`, and `time_format` keep working.

### Transform Types

`regex_extract`

* Required: `source_column`, `pattern`
* Optional: `group`, default `1`
* Output: matching group text
* No match: output `""` and add transform warning

`split_part`

* Required: `source_column`, `separator`, `index`
* `index` is zero-based
* Output: `value.split(separator)[index].strip()`
* Out-of-range: output `""` and add transform warning

`merge`

* Required: `source_columns`
* Optional: `separator`, default `""`
* Output: joined source values in declared order

`value_map`

* Required: `source_column`, `mapping`
* Optional: `default`
* Output: `mapping[source_value]` if present, else `default` if present, else original source value

### Precedence

For each canonical field:

1. `constants[field]`
2. `transforms[field]`
3. `column_map[field]`
4. `""`

Constants remain the static-value mechanism.

## 6. Preview Diff

Preview and Apply return:

```json
{
  "transform_preview": [
    {
      "line_number": 2,
      "canonical_field": "src_ip",
      "transform_type": "regex_extract",
      "input": {"源地址": "SRC=10.10.0.1"},
      "output": "10.10.0.1"
    }
  ],
  "transform_warnings": []
}
```

`transform_preview` is bounded by `preview_limit`. It is an operator review surface, not a confirmed fact.

## 7. Persistence

Apply writes transforms into:

* mapping profile JSON;
* `import.mapping.applied` audit details;
* response payload.

Template save/list/get writes transforms into case-local template JSON. Templates still do not store `source_evidence_id`, evidence path, normalized path, command output, or secrets.

## 8. UI Design

`FieldMappingPanel.tsx` remains the single mapping component. The P1 wizard enhancement adds:

* copy: `通用映射向导 / Generic Mapping Wizard`;
* warning: `not vendor-certified`;
* per-field transform controls:
  * Transform Type
  * Transform Source Column(s)
  * Pattern / Separator / Index
  * Value Map JSON / Default
* preview diff panel: `Transform Preview Diff`;
* transform warnings panel;
* apply remains disabled until Preview succeeds without missing required fields or missing source columns.

No landing page or marketing copy is added.

## 9. Invariants

* No command whitelist, command blocking, approval gate, or default redaction is added.
* No LLM call is added.
* No host command is executed.
* No secrets are returned, logged, or written.
* Normalized CSV remains a derived artifact, not a new EvidenceRecord.
* Evidence lineage remains `source_evidence_id`.
* AI inference and transform output do not become confirmed facts.

## 10. Acceptance

Backend focused tests must prove:

* each supported transform produces expected normalized values and preview diff;
* regex no-match and split out-of-range produce warnings, not crashes;
* missing transform source columns block Apply without writes;
* transforms persist in profile, template, and audit details;
* old requests without transforms remain accepted and unchanged;
* API responses do not leak MiniMax or secret values.

Frontend UI-state tests must prove:

* API client exposes transform types and response fields;
* Field Mapping Panel exposes Generic Mapping Wizard copy and not-vendor-certified warning;
* transform controls exist;
* preview diff and warnings are rendered;
* template save/apply preserves transforms without auto Preview/Apply.

Portable smoke must include:

```text
mapping_wizard_transform_preview_status=200
mapping_wizard_regex_extract_works=True
mapping_wizard_split_part_works=True
mapping_wizard_merge_works=True
mapping_wizard_value_map_works=True
mapping_wizard_transform_preview_present=True
mapping_wizard_transform_warnings_present=True
mapping_wizard_apply_status=200
mapping_wizard_transforms_in_profile=True
mapping_wizard_transforms_in_audit=True
mapping_wizard_normalized_source_lineage=True
mapping_wizard_not_vendor_certified=True
mapping_wizard_no_graph_task_command_side_effect=True
```

