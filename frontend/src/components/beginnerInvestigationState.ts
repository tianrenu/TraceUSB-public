export type BeginnerStartMode =
  | { kind: "hidden" }
  | { kind: "start" }
  | {
      kind: "review_required";
      reason: "active_run" | "outcome_unknown" | "invalid_authority";
    };

interface BeginnerRunProjection {
  case_id: string;
  terminal: boolean;
  result_status: string;
}

export interface BeginnerStartModeInput {
  caseId: string;
  historyReady: boolean;
  historyError: boolean;
  turnCount: number;
  activeRunCaseId: string | null;
  historyCaseId: string | null;
  historyIntegrityStatus: string | null;
  runs: BeginnerRunProjection[];
}

export function deriveBeginnerStartMode({
  caseId,
  historyReady,
  historyError,
  turnCount,
  activeRunCaseId,
  historyCaseId,
  historyIntegrityStatus,
  runs
}: BeginnerStartModeInput): BeginnerStartMode {
  if (!historyReady || turnCount > 0) {
    return { kind: "hidden" };
  }
  if (
    historyError ||
    (historyCaseId && historyCaseId !== caseId) ||
    (activeRunCaseId && activeRunCaseId !== caseId) ||
    runs.some((run) => run.case_id !== caseId)
  ) {
    return { kind: "review_required", reason: "invalid_authority" };
  }
  if (
    activeRunCaseId ||
    runs.some((run) => !run.terminal || run.result_status === "not_terminal")
  ) {
    return { kind: "review_required", reason: "active_run" };
  }
  if (runs.some((run) => run.result_status === "outcome_unknown")) {
    return { kind: "review_required", reason: "outcome_unknown" };
  }
  if (
    historyIntegrityStatus === "degraded" ||
    runs.some((run) => run.result_status === "invalid")
  ) {
    return { kind: "review_required", reason: "invalid_authority" };
  }
  return { kind: "start" };
}

const BEGINNER_START_NEXT_STEP_STATES = new Set([
  "add_materials",
  "select_case_material",
  "start_with_materials",
  "start_with_evidence"
]);

export function shouldShowBeginnerStart(
  mode: BeginnerStartMode,
  nextStepState: string
): boolean {
  return (
    mode.kind === "start" &&
    BEGINNER_START_NEXT_STEP_STATES.has(nextStepState)
  );
}

export type BeginnerMaterialState =
  | { kind: "loading" }
  | {
      kind: "ready";
      concern: "none" | "outcome_unknown" | "invalid";
    }
  | {
      kind: "not_ready";
      reason: "empty" | "authority_unavailable" | "outcome_unknown" | "invalid";
    };

interface BeginnerMissionProjection {
  case_id: string;
  coverage: {
    evidence_count: number;
  };
}

interface BeginnerAttachmentProjection {
  case_id: string;
  status: string;
}

interface BeginnerTurnMaterialProjection {
  status: string;
}

export interface BeginnerMaterialStateInput {
  caseId: string;
  mission: BeginnerMissionProjection | null;
  missionLoading: boolean;
  missionError: boolean;
  attachments: BeginnerAttachmentProjection[];
  attachmentLoading: boolean;
  attachmentError: boolean;
  attachmentIntakePending: boolean;
  turnMaterials: BeginnerTurnMaterialProjection[];
}

const USABLE_MATERIAL_STATUSES = new Set([
  "evidence",
  "staged",
  "importing",
  "imported"
]);

export function deriveBeginnerMaterialState({
  caseId,
  mission,
  missionLoading,
  missionError,
  attachments,
  attachmentLoading,
  attachmentError,
  attachmentIntakePending,
  turnMaterials
}: BeginnerMaterialStateInput): BeginnerMaterialState {
  if (missionLoading || attachmentLoading || attachmentIntakePending) {
    return { kind: "loading" };
  }
  if (
    !mission ||
    missionError ||
    attachmentError ||
    mission.case_id !== caseId ||
    attachments.some((attachment) => attachment.case_id !== caseId)
  ) {
    return { kind: "not_ready", reason: "authority_unavailable" };
  }

  const hasUsableMaterial =
    Math.max(0, mission.coverage.evidence_count) > 0 ||
    attachments.some((attachment) =>
      USABLE_MATERIAL_STATUSES.has(attachment.status)
    ) ||
    turnMaterials.some((material) =>
      USABLE_MATERIAL_STATUSES.has(material.status)
    );
  const hasOutcomeUnknown =
    attachments.some((attachment) => attachment.status === "outcome_unknown") ||
    turnMaterials.some((material) => material.status === "outcome_unknown");
  const hasInvalid =
    attachments.some((attachment) => attachment.status === "invalid") ||
    turnMaterials.some((material) => material.status === "invalid");

  if (hasUsableMaterial) {
    return {
      kind: "ready",
      concern: hasOutcomeUnknown ? "outcome_unknown" : hasInvalid ? "invalid" : "none"
    };
  }
  if (hasOutcomeUnknown) {
    return { kind: "not_ready", reason: "outcome_unknown" };
  }
  if (hasInvalid) {
    return { kind: "not_ready", reason: "invalid" };
  }
  return { kind: "not_ready", reason: "empty" };
}
