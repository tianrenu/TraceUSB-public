import type { CaseDossierResponse } from "../api/client";

/**
 * A response identity mismatch is a protocol/authority failure, not a
 * transient network error.  Callers must clear the projection and avoid
 * success toasts or mutation callbacks when this error is raised.
 */
export class CaseIdentityMismatchError extends Error {
  readonly expectedCaseId: string;
  readonly actualCaseId: string;

  constructor(expectedCaseId: string, actualCaseId: unknown) {
    super("Case authority does not match the Active Case.");
    this.name = "CaseIdentityMismatchError";
    this.expectedCaseId = expectedCaseId;
    this.actualCaseId = typeof actualCaseId === "string" ? actualCaseId : "";
  }
}

export function assertCaseIdentity<T extends { case_id?: unknown }>(
  payload: T,
  expectedCaseId: string
): T {
  if (payload?.case_id !== expectedCaseId) {
    throw new CaseIdentityMismatchError(expectedCaseId, payload?.case_id);
  }
  return payload;
}

export function assertNestedCaseIdentity<T extends { case?: { case_id?: unknown } }>(
  payload: T,
  expectedCaseId: string
): T {
  if (payload?.case?.case_id !== expectedCaseId) {
    throw new CaseIdentityMismatchError(expectedCaseId, payload?.case?.case_id);
  }
  return payload;
}

export interface AsyncReadFence {
  caseId: string;
  lifecycleGeneration: number;
  readGeneration: number;
}

/**
 * Async read consumers must re-check both the Case lifecycle and the
 * per-projection read epoch immediately before committing errors or loading
 * state. A helper can be current when it rejects and still become stale before
 * an outer aggregate/finally callback runs.
 */
export function isCurrentReadFence(
  fence: AsyncReadFence,
  activeCaseId: string,
  lifecycleGeneration: number,
  readGeneration: number
): boolean {
  return (
    activeCaseId === fence.caseId &&
    lifecycleGeneration === fence.lifecycleGeneration &&
    readGeneration === fence.readGeneration
  );
}

const TRUSTED_TERMINAL_RUN_STATES = new Set([
  "completed",
  "cancelled",
  "completed_race",
  "outcome_unknown"
]);

const TRUSTED_RUN_AUTHORITY = "runtime_run_endpoint";
const RUN_AUTHORITY_WARNING_CODES = new Set([
  "dossier.run_history_unavailable",
  "dossier.run_history_degraded",
  "run_authority_unavailable",
  "run_authority_degraded"
]);

export type HandoffGateReason =
  | "ready"
  | "loading"
  | "error"
  | "case_mismatch"
  | "active_run"
  | "unknown_authority";

export interface HandoffGate {
  enabled: boolean;
  reason: HandoffGateReason;
}

/**
 * Handoff is enabled only when the current Case Dossier has a trusted Run
 * projection.  Unknown, stale, loading, and authority-degraded states must
 * remain disabled rather than being treated as an empty/terminal case.
 */
export function resolveHandoffGate(
  dossier: CaseDossierResponse | null,
  targetCaseId: string,
  loading: boolean,
  error: string | null
): HandoffGate {
  if (loading) return { enabled: false, reason: "loading" };
  if (error) return { enabled: false, reason: "error" };
  if (!dossier || dossier.case_id !== targetCaseId) {
    return { enabled: false, reason: "case_mismatch" };
  }

  // The latest_run projection is not sufficient evidence by itself.  The
  // Dossier and its Delivery Readiness composition must both identify the
  // same Runtime Run authority, and neither may report a degraded history
  // read.  Otherwise an unavailable history can look like a legitimate
  // empty Case and accidentally enable an export side effect.
  if (dossier.authority?.run !== TRUSTED_RUN_AUTHORITY) {
    return { enabled: false, reason: "unknown_authority" };
  }
  const runStages = dossier.delivery_readiness?.stages?.filter(
    (stage) => stage.stage_id === "run"
  );
  if (
    !runStages ||
    runStages.length !== 1 ||
    runStages[0].authority !== TRUSTED_RUN_AUTHORITY
  ) {
    return { enabled: false, reason: "unknown_authority" };
  }
  const runWarningCodes = new Set([
    ...(dossier.warnings ?? []),
    ...(dossier.delivery_readiness?.reason_codes ?? []),
    ...(runStages[0].reason_codes ?? [])
  ]);
  if ([...runWarningCodes].some((code) => RUN_AUTHORITY_WARNING_CODES.has(code))) {
    return { enabled: false, reason: "unknown_authority" };
  }

  const run = dossier.latest_run;
  if (!run || run.authority !== TRUSTED_RUN_AUTHORITY) {
    return { enabled: false, reason: "unknown_authority" };
  }
  if (run.state === "none") {
    return run.terminal === false
      ? { enabled: true, reason: "ready" }
      : { enabled: false, reason: "unknown_authority" };
  }
  if (!run.terminal) {
    return { enabled: false, reason: "active_run" };
  }
  if (!TRUSTED_TERMINAL_RUN_STATES.has(run.state)) {
    return { enabled: false, reason: "unknown_authority" };
  }
  return { enabled: true, reason: "ready" };
}
