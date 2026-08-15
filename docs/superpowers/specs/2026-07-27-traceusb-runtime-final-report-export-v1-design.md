# TraceUSB Runtime Final Report Export v1 - Implementation Spec

## Goal

Expose the existing deterministic DOCX/PDF Final Report services through one
strict current-Case Runtime Tool so the AI-first workflow can produce a formal
delivery artifact without a UI macro.

## Frozen decisions

* Tool: `final_report_export`
* Input: `variant=full|brief`, `format=docx|pdf`
* Existing Markdown Tool remains unchanged.
* Existing report model, verified Claim adapter, writers and Audit actions are
  reused.
* Success returns one report ArtifactRef, one Audit ref and no new Evidence refs.
* New ToolCall means a new snapshot; completed replay never repeats the write.
* Exact Tool count becomes 27; Turn budget remains 10.

## Implementation slices

### Slice 1 - Registry contract

1. Add `FinalReportExportInput`.
2. Add exact Tool definition and dispatcher branch.
3. Import the existing DOCX/PDF service functions.
4. Return bounded metadata only.
5. Update Runtime allowlist/order and MCP bookkeeping contracts.

### Slice 2 - Deterministic verification

1. Validate exact 27 manifest and strict enums.
2. Generate DOCX/PDF for both variants.
3. Verify magic, size, SHA256, portable path and Audit action.
4. Verify no Graph/Task/Evidence/Command side effects.
5. Reuse generic write-artifact completed replay and uncertainty coverage;
   add a report-specific durable replay assertion if current tests do not prove
   the exact path.

### Slice 3 - Packaged Gate

1. Extend the packaged deterministic probe or add a bounded report-export probe.
2. Verify actual structured ToolOutcome, exact ArtifactRef and file hash.
3. Run embedded portable full smoke and strict manifest.
4. Confirm Case/config/port/bytecode/secret hygiene.

### Slice 4 - Governance

Update:

* `docs/design/00_MAIN.md`
* `docs/design/11_REPORT_GENERATOR.md`
* `docs/design/20_P0_FASTAPI_ENDPOINTS.md` only if the Runtime contract needs an
  endpoint note; no new HTTP endpoint is planned
* `docs/design/21_PORTABLE_PACKAGING.md`
* `docs/design/22_P0_STATUS_MATRIX.md`
* `docs/design/25_AGENT_ARCHITECTURE.md`
* `docs/dev/CURRENT_STATE.md`
* `docs/dev/ROADMAP.md`
* `docs/dev/TASK_PROGRESS.md`

## Non-goals

No new writer, template engine, LLM call, command execution, report approval,
external delivery, authenticated operator, redaction, signing, or physical
cross-host claim.
