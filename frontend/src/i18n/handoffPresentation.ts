import type { I18nKey } from "./catalog";

export type HandoffTranslator = (
  key: I18nKey,
  values?: Record<string, string | number>
) => string;

export const HANDOFF_READINESS_STATUS_KEYS: Record<string, I18nKey> = {
  ready: "handoff.readiness.ready",
  review_required: "handoff.readiness.reviewRequired",
  unavailable: "handoff.readiness.unavailable"
};

export const HANDOFF_READINESS_REASON_KEYS: Record<string, I18nKey> = {
  integrity_verification_deferred: "handoff.readiness.reason.integrityDeferred",
  no_handoff: "handoff.readiness.reason.noHandoff",
  no_verified_claims: "handoff.readiness.reason.noVerifiedClaims",
  advisory_findings_present: "handoff.readiness.reason.advisoryFindings",
  open_hypotheses: "handoff.readiness.reason.openHypotheses",
  open_blockers: "handoff.readiness.reason.openBlockers",
  snapshot_warnings_present: "handoff.readiness.reason.snapshotWarnings",
  review_warnings_present: "handoff.readiness.reason.reviewWarnings",
  run_history_truncated: "handoff.readiness.reason.runHistoryTruncated",
  invalid_claim_authority: "handoff.readiness.reason.invalidClaimAuthority",
  artifact_status_incomplete: "handoff.readiness.reason.artifactUnavailable",
  artifact_status_invalid_manifest: "handoff.readiness.reason.artifactUnavailable",
  artifact_status_unverified_audit: "handoff.readiness.reason.artifactUnavailable",
  artifact_status_integrity_metadata_mismatch:
    "handoff.readiness.reason.artifactUnavailable",
  artifact_status_invalid_path: "handoff.readiness.reason.artifactUnavailable",
  snapshot_unavailable: "handoff.readiness.reason.artifactUnavailable"
};

export const HANDOFF_READINESS_ACTION_KEYS: Record<string, I18nKey> = {
  export_investigation_handoff: "handoff.readiness.action.export",
  continue_with_same_version_traceusb: "handoff.readiness.action.continue",
  verify_handoff_integrity_before_use: "handoff.readiness.action.verifyIntegrity",
  collect_or_verify_evidence_backed_claim:
    "handoff.readiness.action.collectClaim",
  review_advisory_findings: "handoff.readiness.action.reviewAdvisory",
  review_open_hypotheses: "handoff.readiness.action.reviewHypotheses",
  resolve_open_blockers: "handoff.readiness.action.resolveBlockers",
  review_handoff_warnings: "handoff.readiness.action.reviewWarnings",
  review_invalid_claim_authority:
    "handoff.readiness.action.reviewInvalidAuthority",
  restore_case_archive_for_complete_history:
    "handoff.readiness.action.restoreArchive",
  repair_or_reexport_handoff: "handoff.readiness.action.reexport",
  reexport_handoff: "handoff.readiness.action.reexport"
};

export function localizeHandoffReadiness(
  t: HandoffTranslator,
  status: string
): string {
  return t(
    HANDOFF_READINESS_STATUS_KEYS[status] ?? "handoff.readiness.unknown",
    { status }
  );
}

export function localizeHandoffReason(
  t: HandoffTranslator,
  code: string
): string {
  return t(
    HANDOFF_READINESS_REASON_KEYS[code] ?? "handoff.readiness.reason.unknown",
    { code }
  );
}

export function localizeHandoffAction(
  t: HandoffTranslator,
  code: string
): string {
  return t(
    HANDOFF_READINESS_ACTION_KEYS[code] ?? "handoff.readiness.action.unknown",
    { code }
  );
}
