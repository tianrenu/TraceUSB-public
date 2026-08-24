const MAX_BLOCKER_TASK_ID_LENGTH = 128;
const MAX_BLOCKER_TITLE_LENGTH = 240;
const MAX_BLOCKER_MESSAGE_LENGTH = 1200;

export interface BeginnerBlockerContinuationInput {
  type?: unknown;
  severity?: unknown;
  task_id?: unknown;
  title?: unknown;
  message?: unknown;
}

export interface BeginnerBlockerContinuation {
  taskId: string;
  title: string;
  message: string;
}

export interface BoundedComposerInstructionResult {
  status: "appended" | "duplicate" | "full";
  value: string;
}

export type BeginnerBlockerMaterialMode = "collect" | "selected_unverified";

function boundedPlainText(value: unknown, maxLength: number): string {
  if (typeof value !== "string") {
    return "";
  }
  return value
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, maxLength);
}

/**
 * Only a durable Mission Task explicitly waiting on the customer is allowed to
 * use the beginner material-continuation actions. Free-form title/message text
 * is display context, never action authority.
 */
export function deriveBeginnerBlockerContinuation(
  blocker: BeginnerBlockerContinuationInput | null | undefined
): BeginnerBlockerContinuation | null {
  if (
    blocker?.type !== "task_blocker" ||
    blocker.severity !== "waiting_customer"
  ) {
    return null;
  }
  const taskId = boundedPlainText(blocker.task_id, MAX_BLOCKER_TASK_ID_LENGTH);
  if (!taskId) {
    return null;
  }
  return {
    taskId,
    title: boundedPlainText(blocker.title, MAX_BLOCKER_TITLE_LENGTH),
    message: boundedPlainText(blocker.message, MAX_BLOCKER_MESSAGE_LENGTH)
  };
}

/**
 * A positive integer only means that material is queued for the current
 * outgoing message. It never means that the blocker is resolved or that the
 * selected material has been verified.
 */
export function deriveBeginnerBlockerMaterialMode(
  selectedTurnMaterialCount: unknown
): BeginnerBlockerMaterialMode {
  return Number.isInteger(selectedTurnMaterialCount) &&
    Number(selectedTurnMaterialCount) > 0
    ? "selected_unverified"
    : "collect";
}

export function appendBoundedComposerInstruction(
  current: string,
  instruction: string,
  equivalentInstructions: readonly string[],
  maxLength: number
): BoundedComposerInstructionResult {
  const variants = [instruction, ...equivalentInstructions].filter(Boolean);
  if (variants.some((variant) => current.includes(variant))) {
    return { status: "duplicate", value: current };
  }
  if (!instruction || !Number.isInteger(maxLength) || maxLength < 0) {
    return { status: "full", value: current };
  }
  const separator = current.trim() ? "\n" : "";
  const value = `${current}${separator}${instruction}`;
  if (value.length > maxLength) {
    return { status: "full", value: current };
  }
  return { status: "appended", value };
}
