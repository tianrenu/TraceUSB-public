# TraceUSB Runtime Evidence Traceability Read v1 Design

## Goal

Expose the existing deterministic Evidence Traceability aggregation to the default
Codex-derived Runtime through current-Case Evidence anchors and a bounded, model-safe
linkage projection.

## Frozen decisions

- Tool: `traceability_read`.
- Exact domain Tool boundary: 29; Turn step budget remains 10.
- Required: 1–10 unique current-Case Evidence IDs.
- Optional: `limit_per_relation`, 1–25, default 10.
- Pre-execution current Case Evidence integrity Gate.
- Evidence-only authority anchors; no arbitrary edge/node/audit traversal.
- Reuse `build_evidence_traceability()`; do not create another store or change HTTP/UI.
- Project only bounded Evidence metadata and Graph/Command/Task/Audit linkage refs/counts.
- Exclude absolute paths, Command text/output, Raw Evidence/notes, Audit details, Graph
  properties, free-form Task text and HTTP traceability fact/hypothesis narratives.
- Linkage and zero-linkage are current-store observations, never incident attribution
  or proof of absence.
- Read-only handler; Runtime still persists its mandatory durable ToolCall envelope.

## Implementation sequence

1. Add strict input and failing projection/Registry tests.
2. Add deterministic bounded adapter over existing Evidence Traceability service.
3. Wire Registry definition/dispatcher and exact-29 Runtime contracts.
4. Add Evidence Gate/tamper/no-side-effect/completed replay tests.
5. Add packaged probe and update exact-boundary regression probes/governance docs.
6. Run focused/full/UI/build/pinned/portable/manifest/hygiene Gates and commit locally.
