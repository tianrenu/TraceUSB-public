/**
 * Keeps unsent Composer text alive while the operator switches workspaces.
 *
 * This is intentionally process-local: investigation text must not be written
 * to localStorage, cookies, or any other durable browser store by the shell.
 */
const MAX_DRAFTS = 32;
export const MAX_COMPOSER_DRAFT_LENGTH = 16_000;
const drafts = new Map<string, string>();

function normalizeCaseId(caseId: string): string {
  return caseId.trim();
}

export function getComposerDraft(caseId: string): string {
  const normalizedCaseId = normalizeCaseId(caseId);
  return normalizedCaseId ? drafts.get(normalizedCaseId) ?? "" : "";
}

export function setComposerDraft(caseId: string, value: string): void {
  const normalizedCaseId = normalizeCaseId(caseId);
  if (!normalizedCaseId) {
    return;
  }
  const nextValue = value.slice(0, MAX_COMPOSER_DRAFT_LENGTH);
  drafts.delete(normalizedCaseId);
  if (nextValue.length > 0) {
    drafts.set(normalizedCaseId, nextValue);
  }
  while (drafts.size > MAX_DRAFTS) {
    const oldestCaseId = drafts.keys().next().value;
    if (typeof oldestCaseId !== "string") {
      break;
    }
    drafts.delete(oldestCaseId);
  }
}

export function clearComposerDraft(caseId: string): void {
  const normalizedCaseId = normalizeCaseId(caseId);
  if (normalizedCaseId) {
    drafts.delete(normalizedCaseId);
  }
}
