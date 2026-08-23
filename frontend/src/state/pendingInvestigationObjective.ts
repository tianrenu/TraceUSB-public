export interface PendingInvestigationObjective {
  caseId: string;
  objective: string;
}

export function createPendingInvestigationObjective(
  activeCaseId: string,
  targetCaseId: string,
  objective: string
): PendingInvestigationObjective | null {
  const normalizedActiveCaseId = activeCaseId.trim();
  const normalizedTargetCaseId = targetCaseId.trim();
  const normalizedObjective = objective.trim();
  if (
    !normalizedActiveCaseId ||
    normalizedActiveCaseId !== normalizedTargetCaseId ||
    !normalizedObjective
  ) {
    return null;
  }
  return {
    caseId: normalizedTargetCaseId,
    objective: normalizedObjective
  };
}
