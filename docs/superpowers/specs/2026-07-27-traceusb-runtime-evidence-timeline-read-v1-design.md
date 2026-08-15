# TraceUSB Runtime Evidence Timeline Read v1 Design

## Goal

Expose the existing deterministic Case Timeline to the default Codex-derived Runtime through
an explicit current-Case Evidence scope and a bounded, model-safe read projection.

## Frozen decisions

- Tool: `timeline_read`.
- Exact domain Tool boundary: 28; Turn step budget remains 10.
- Required: 1–20 unique Evidence IDs.
- Optional: existing Timeline source types, timezone-aware inclusive start/end, asc/desc,
  limit 1–100.
- Pre-execution current Case Evidence Gate.
- Only events intersecting requested Evidence are returned.
- No absolute path, raw Evidence bytes, full derived artifact or secret in ToolOutcome.
- Read-only handler: no file, domain DB, Audit, Graph, Task, Command, Claim or LLM
  side effect. The Runtime still persists its mandatory durable ToolCall envelope.
- Zero events is Coverage-bounded negative observation, never proof of absence.

## Implementation sequence

1. Add strict input and failing Registry tests.
2. Add deterministic projection helper over existing `build_case_timeline()`.
3. Wire Registry definition/dispatcher and exact-28 Runtime contracts.
4. Add Evidence Gate/tamper/window/order/limit/no-side-effect/replay tests.
5. Add packaged probe, update existing exact boundary probes and governance docs.
6. Run focused/full/UI/build/portable/manifest/hygiene Gates and commit locally.
