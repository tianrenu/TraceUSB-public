import assert from "node:assert/strict";
import { test } from "node:test";
import {
  assertCaseIdentity,
  assertNestedCaseIdentity,
  CaseIdentityMismatchError,
  resolveHandoffGate
} from "../caseFencing.ts";

function dossier(caseId, run = {}) {
  return {
    case_id: caseId,
    latest_run: {
      run_id: run.run_id ?? "",
      status: run.status ?? "",
      state: run.state ?? "none",
      terminal: run.terminal ?? false,
      result_status: run.result_status ?? "",
      updated_at: "2026-08-09T00:00:00Z",
      cancellation_phase: "",
      poll_url: "",
      authority: run.authority ?? "runtime_run_endpoint",
      advisory: true,
      confirmed_fact: false
    },
    authority: {
      run: run.dossierAuthority ?? "runtime_run_endpoint"
    },
    warnings: run.warnings ?? [],
    delivery_readiness: {
      stages: [
        {
          stage_id: "run",
          authority: run.stageAuthority ?? "runtime_run_endpoint",
          reason_codes: run.stageReasons ?? []
        }
      ],
      reason_codes: run.readinessReasons ?? []
    }
  };
}

test("case fencing rejects a wrong top-level response identity", () => {
  assert.throws(
    () => assertCaseIdentity({ case_id: "CASE-B" }, "CASE-A"),
    (error) =>
      error instanceof CaseIdentityMismatchError &&
      error.expectedCaseId === "CASE-A" &&
      error.actualCaseId === "CASE-B"
  );
  assert.deepEqual(assertCaseIdentity({ case_id: "CASE-A", value: 1 }, "CASE-A"), {
    case_id: "CASE-A",
    value: 1
  });
});

test("case fencing validates nested Case status authority", () => {
  assert.throws(
    () => assertNestedCaseIdentity({ case: { case_id: "CASE-B" } }, "CASE-A"),
    CaseIdentityMismatchError
  );
  assert.doesNotThrow(() =>
    assertNestedCaseIdentity({ case: { case_id: "CASE-A" } }, "CASE-A")
  );
});

test("handoff gate fails closed while dossier authority is unknown", () => {
  assert.deepEqual(resolveHandoffGate(null, "CASE-A", true, null), {
    enabled: false,
    reason: "loading"
  });
  assert.deepEqual(resolveHandoffGate(null, "CASE-A", false, "read failed"), {
    enabled: false,
    reason: "error"
  });
  assert.deepEqual(
    resolveHandoffGate(dossier("CASE-B"), "CASE-A", false, null),
    { enabled: false, reason: "case_mismatch" }
  );
  assert.deepEqual(
    resolveHandoffGate(dossier("CASE-A", { state: "authority_degraded", terminal: true }), "CASE-A", false, null),
    { enabled: false, reason: "unknown_authority" }
  );
  assert.deepEqual(
    resolveHandoffGate(
      dossier("CASE-A", { warnings: ["dossier.run_history_unavailable"] }),
      "CASE-A",
      false,
      null
    ),
    { enabled: false, reason: "unknown_authority" }
  );
  assert.deepEqual(
    resolveHandoffGate(
      dossier("CASE-A", { stageReasons: ["run_authority_degraded"] }),
      "CASE-A",
      false,
      null
    ),
    { enabled: false, reason: "unknown_authority" }
  );
  assert.deepEqual(
    resolveHandoffGate(
      dossier("CASE-A", { dossierAuthority: "legacy_dossier" }),
      "CASE-A",
      false,
      null
    ),
    { enabled: false, reason: "unknown_authority" }
  );
  assert.deepEqual(
    resolveHandoffGate(
      dossier("CASE-A", { stageAuthority: "legacy_run_projection" }),
      "CASE-A",
      false,
      null
    ),
    { enabled: false, reason: "unknown_authority" }
  );
});

test("handoff gate enables only no-run or trusted terminal Run projections", () => {
  assert.deepEqual(
    resolveHandoffGate(dossier("CASE-A"), "CASE-A", false, null),
    { enabled: true, reason: "ready" }
  );
  assert.deepEqual(
    resolveHandoffGate(dossier("CASE-A", { state: "active", terminal: false }), "CASE-A", false, null),
    { enabled: false, reason: "active_run" }
  );
  assert.deepEqual(
    resolveHandoffGate(dossier("CASE-A", { state: "completed", terminal: true }), "CASE-A", false, null),
    { enabled: true, reason: "ready" }
  );
  assert.deepEqual(
    resolveHandoffGate(dossier("CASE-A", { state: "future_state", terminal: true }), "CASE-A", false, null),
    { enabled: false, reason: "unknown_authority" }
  );
});
