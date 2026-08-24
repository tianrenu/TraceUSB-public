export type InvestigationPhase =
  | "intake"
  | "collection"
  | "correlation"
  | "conclusion"
  | "delivery"
  | "loading"
  | "unavailable";

export type InvestigationNextStepAction =
  | { kind: "none" }
  | { kind: "refresh" }
  | {
      kind: "open_details";
      target:
        | "overview"
        | "authority"
        | "decision"
        | "blocker"
        | "materials"
        | "delivery";
    }
  | { kind: "open_run"; runId: string }
  | { kind: "add_materials" }
  | { kind: "focus_composer" };

export type InvestigationNextStepState =
  | "loading"
  | "projection_unavailable"
  | "authority_review"
  | "outcome_review"
  | "operator_decision"
  | "run_active"
  | "material_processing"
  | "add_materials"
  | "start_with_materials"
  | "select_case_material"
  | "start_with_evidence"
  | "verify_pending_findings"
  | "continue_with_materials"
  | "blocked"
  | "delivery_review"
  | "continue_investigation";

export interface InvestigationNextStepModel {
  phase: InvestigationPhase;
  state: InvestigationNextStepState;
  tone: "neutral" | "info" | "warning";
  action: InvestigationNextStepAction;
}

interface NextStepRunProjection {
  case_id: string;
  run_id: string;
  status?: string;
  terminal: boolean;
  result_status?: string;
}

interface NextStepHistoryProjection {
  case_id: string;
  total: number;
  history_integrity_status: string;
  invalid_count: number;
  runs: NextStepRunProjection[];
}

interface NextStepMissionProjection {
  case_id: string;
  phase: string;
  status: string;
  run_summary: {
    active_count: number;
    outcome_unknown_count: number;
    history_integrity_status: string;
    invalid_count: number;
  };
  coverage: {
    evidence_count: number;
    blocker_count: number;
  };
  blockers: Array<{
    type: string;
    severity: string;
    task_id: string;
    title: string;
    message: string;
    evidence_ids: string[];
    run_id?: string;
  }>;
  pending_confirmations: {
    count: number;
    invalid_count: number;
  };
  pending_approvals: {
    count: number;
    invalid_count: number;
    orphaned_count: number;
  };
  next_actions: Array<{
    action_type: string;
  }>;
  warnings: string[];
}

interface NextStepAttachmentProjection {
  case_id: string;
  status: string;
  evidence_id: string;
}

export interface InvestigationNextStepInput {
  caseId: string;
  refreshing: boolean;
  mission: NextStepMissionProjection | null;
  missionLoading: boolean;
  missionError: boolean;
  history: NextStepHistoryProjection | null;
  historyLoading: boolean;
  historyError: boolean;
  historyReady: boolean;
  activeRun: NextStepRunProjection | null;
  attachments: NextStepAttachmentProjection[];
  attachmentLoading: boolean;
  attachmentError: boolean;
  attachmentIntakePending: boolean;
  findingsLoading: boolean;
  findingsError: boolean;
  hasSameRunAdvisoryFinding: boolean;
  selectedTurnMaterialCount: number;
  pendingConfirmationCount: number;
  confirmationAuthorityState: "loading" | "available" | "degraded";
  pendingApprovalCount: number;
  approvalAuthorityState: "loading" | "available" | "degraded";
}

const TRUSTED_PHASES = new Set<InvestigationPhase>([
  "intake",
  "collection",
  "correlation",
  "conclusion",
  "delivery"
]);

function missionPhase(mission: NextStepMissionProjection | null): InvestigationPhase {
  return mission && TRUSTED_PHASES.has(mission.phase as InvestigationPhase)
    ? (mission.phase as InvestigationPhase)
    : "unavailable";
}

function nextStep(
  phase: InvestigationPhase,
  state: InvestigationNextStepState,
  tone: InvestigationNextStepModel["tone"],
  action: InvestigationNextStepAction
): InvestigationNextStepModel {
  return { phase, state, tone, action };
}

function hasAuthorityWarning(mission: NextStepMissionProjection): boolean {
  return mission.warnings.some(
    (warning) => warning && warning !== "mission.bootstrap_pending"
  );
}

function missionContinuationAction(
  mission: NextStepMissionProjection,
  hasStagedMaterial: boolean
): InvestigationNextStepAction {
  const actionType = mission.next_actions[0]?.action_type ?? "";
  if (actionType === "evidence_import") {
    return hasStagedMaterial ? { kind: "focus_composer" } : { kind: "add_materials" };
  }
  if (actionType === "blocker_recovery" || actionType === "review_or_archive") {
    return {
      kind: "open_details",
      target:
        actionType === "blocker_recovery" && mission.blockers.length > 0
          ? "blocker"
          : "overview"
    };
  }
  return { kind: "open_details", target: "overview" };
}

export function deriveInvestigationNextStep({
  caseId,
  refreshing,
  mission,
  missionLoading,
  missionError,
  history,
  historyLoading,
  historyError,
  historyReady,
  activeRun,
  attachments,
  attachmentLoading,
  attachmentError,
  attachmentIntakePending,
  findingsLoading,
  findingsError,
  hasSameRunAdvisoryFinding,
  selectedTurnMaterialCount,
  pendingConfirmationCount,
  confirmationAuthorityState,
  pendingApprovalCount,
  approvalAuthorityState
}: InvestigationNextStepInput): InvestigationNextStepModel {
  const normalizedCaseId = caseId.trim();
  const identityMismatch =
    !normalizedCaseId ||
    (mission !== null && mission.case_id !== normalizedCaseId) ||
    (history !== null && history.case_id !== normalizedCaseId) ||
    (activeRun !== null && activeRun.case_id !== normalizedCaseId) ||
    attachments.some((attachment) => attachment.case_id !== normalizedCaseId) ||
    (history?.runs ?? []).some((run) => run.case_id !== normalizedCaseId);
  if (identityMismatch) {
    return nextStep(
      "unavailable",
      "projection_unavailable",
      "warning",
      { kind: "refresh" }
    );
  }

  if (
    refreshing ||
    missionLoading ||
    historyLoading ||
    attachmentLoading ||
    findingsLoading ||
    !historyReady ||
    confirmationAuthorityState === "loading" ||
    approvalAuthorityState === "loading"
  ) {
    return nextStep("loading", "loading", "neutral", { kind: "none" });
  }

  if (
    missionError ||
    historyError ||
    attachmentError ||
    findingsError ||
    !mission ||
    !history
  ) {
    return nextStep(
      "unavailable",
      "projection_unavailable",
      "warning",
      { kind: "refresh" }
    );
  }

  const phase = missionPhase(mission);
  const invalidMaterial = attachments.some(
    (attachment) => attachment.status === "invalid"
  );
  const degradedAuthority =
    phase === "unavailable" ||
    mission.status === "degraded" ||
    mission.run_summary.history_integrity_status !== "pass" ||
    mission.run_summary.invalid_count > 0 ||
    history.history_integrity_status !== "pass" ||
    history.invalid_count > 0 ||
    mission.pending_confirmations.invalid_count > 0 ||
    mission.pending_approvals.invalid_count > 0 ||
    mission.pending_approvals.orphaned_count > 0 ||
    confirmationAuthorityState === "degraded" ||
    approvalAuthorityState === "degraded" ||
    activeRun?.result_status === "invalid" ||
    history.runs.some((run) => run.result_status === "invalid") ||
    invalidMaterial ||
    hasAuthorityWarning(mission);
  if (degradedAuthority) {
    return nextStep(phase, "authority_review", "warning", {
      kind: "open_details",
      target: "authority"
    });
  }

  const unknownRun = history.runs.find(
    (run) =>
      run.result_status === "outcome_unknown" || run.status === "interrupted"
  );
  const activeUnknownRun =
    activeRun &&
    (activeRun.result_status === "outcome_unknown" ||
      activeRun.status === "interrupted")
      ? activeRun
      : null;
  const unknownMaterial = attachments.some(
    (attachment) => attachment.status === "outcome_unknown"
  );
  if (
    activeUnknownRun ||
    unknownRun ||
    mission.run_summary.outcome_unknown_count > 0 ||
    unknownMaterial
  ) {
    const exactUnknownRun = activeUnknownRun ?? unknownRun;
    return nextStep(
      phase,
      "outcome_review",
      "warning",
      exactUnknownRun
        ? { kind: "open_run", runId: exactUnknownRun.run_id }
        : { kind: "open_details", target: "authority" }
    );
  }

  if (
    pendingConfirmationCount > 0 ||
    pendingApprovalCount > 0 ||
    mission.pending_confirmations.count > 0 ||
    mission.pending_approvals.count > 0
  ) {
    return nextStep(phase, "operator_decision", "warning", {
      kind: "open_details",
      target: "decision"
    });
  }

  const currentActiveRun =
    activeRun && !activeRun.terminal
      ? activeRun
      : history.runs.find(
          (run) => !run.terminal || run.result_status === "not_terminal"
        );
  if (currentActiveRun) {
    return nextStep(phase, "run_active", "info", {
      kind: "open_run",
      runId: currentActiveRun.run_id
    });
  }
  if (mission.run_summary.active_count > 0) {
    return nextStep(phase, "authority_review", "warning", {
      kind: "open_details",
      target: "authority"
    });
  }

  if (
    attachmentIntakePending ||
    attachments.some((attachment) => attachment.status === "importing")
  ) {
    return nextStep(phase, "material_processing", "info", { kind: "none" });
  }

  if (
    mission.status === "blocked" ||
    mission.status === "waiting_input" ||
    mission.coverage.blocker_count > 0 ||
    mission.blockers.length > 0
  ) {
    return nextStep(phase, "blocked", "warning", {
      kind: "open_details",
      target: mission.blockers.length > 0 ? "blocker" : "authority"
    });
  }

  if (
    typeof hasSameRunAdvisoryFinding !== "boolean" ||
    !Number.isInteger(selectedTurnMaterialCount) ||
    selectedTurnMaterialCount < 0 ||
    selectedTurnMaterialCount > 8
  ) {
    return nextStep(
      "unavailable",
      "projection_unavailable",
      "warning",
      { kind: "refresh" }
    );
  }

  const evidenceCount = Math.max(0, mission.coverage.evidence_count);
  const hasImportedEvidence = attachments.some(
    (attachment) =>
      attachment.status === "imported" && Boolean(attachment.evidence_id)
  );
  if (evidenceCount === 0 && hasImportedEvidence) {
    return nextStep(
      "unavailable",
      "projection_unavailable",
      "warning",
      { kind: "refresh" }
    );
  }

  const hasStagedMaterial = attachments.some(
    (attachment) => attachment.status === "staged"
  );
  if (selectedTurnMaterialCount > 0 && hasSameRunAdvisoryFinding) {
    return nextStep(phase, "continue_with_materials", "info", {
      kind: "focus_composer"
    });
  }

  if (selectedTurnMaterialCount > 0) {
    return nextStep(phase, "start_with_materials", "info", {
      kind: "focus_composer"
    });
  }

  if (hasStagedMaterial) {
    return nextStep(phase, "select_case_material", "info", {
      kind: "open_details",
      target: "materials"
    });
  }

  if (hasSameRunAdvisoryFinding) {
    return nextStep(phase, "verify_pending_findings", "info", {
      kind: "add_materials"
    });
  }

  if (evidenceCount === 0) {
    return nextStep(phase, "add_materials", "info", {
      kind: "add_materials"
    });
  }

  if (history.total === 0) {
    return nextStep(phase, "start_with_evidence", "info", {
      kind: "focus_composer"
    });
  }

  if (phase === "delivery" || mission.status === "completed") {
    return nextStep(phase, "delivery_review", "info", {
      kind: "open_details",
      target: "delivery"
    });
  }

  return nextStep(
    phase,
    "continue_investigation",
    "info",
    missionContinuationAction(mission, hasStagedMaterial)
  );
}
