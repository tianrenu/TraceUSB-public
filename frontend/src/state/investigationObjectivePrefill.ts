import type { PendingInvestigationObjective } from "./pendingInvestigationObjective";

export interface InvestigationObjectivePrefillInput {
  caseId: string;
  currentInput: string;
  pendingObjective: PendingInvestigationObjective | null;
  bootstrapObjective: string;
  historyLoading: boolean;
  historyError: boolean;
  hasExistingRun: boolean;
  alreadyHandled: boolean;
}

export interface InvestigationObjectivePrefillDecision {
  nextInput: string | null;
  consumePending: boolean;
  markHandled: boolean;
}

const NO_OBJECTIVE_PREFILL: InvestigationObjectivePrefillDecision = {
  nextInput: null,
  consumePending: false,
  markHandled: false
};

export function deriveInvestigationObjectivePrefill({
  caseId,
  currentInput,
  pendingObjective,
  bootstrapObjective,
  historyLoading,
  historyError,
  hasExistingRun,
  alreadyHandled
}: InvestigationObjectivePrefillInput): InvestigationObjectivePrefillDecision {
  const normalizedCaseId = caseId.trim();
  if (!normalizedCaseId || historyLoading) {
    return NO_OBJECTIVE_PREFILL;
  }

  if (pendingObjective?.caseId === normalizedCaseId) {
    return {
      nextInput: currentInput.trim() ? null : pendingObjective.objective,
      consumePending: true,
      markHandled: true
    };
  }

  const normalizedBootstrapObjective = bootstrapObjective.trim();
  if (!normalizedBootstrapObjective || historyError || alreadyHandled) {
    return NO_OBJECTIVE_PREFILL;
  }
  if (hasExistingRun || currentInput.trim()) {
    return {
      nextInput: null,
      consumePending: false,
      markHandled: true
    };
  }
  return {
    nextInput: normalizedBootstrapObjective,
    consumePending: false,
    markHandled: true
  };
}
