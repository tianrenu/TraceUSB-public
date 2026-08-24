export type BeginnerTurnTrust = "confirmed" | "advisory";

export type BeginnerTurnFollowUpKey =
  | "console.turnPresentation.followUp.missingMaterials"
  | "console.turnPresentation.followUp.knownUnknown"
  | "console.turnPresentation.followUp.explainEvidence"
  | "console.turnPresentation.followUp.nextPriority";

export type BeginnerBlockerTitleKey =
  | "console.turnPresentation.blocker.customerInput"
  | "console.turnPresentation.blocker.unknown";

export type BeginnerBlockerDescriptionKey =
  | "console.turnPresentation.blocker.customerInputDescription"
  | "console.turnPresentation.blocker.unknownDescription";

export interface BeginnerBlockerPresentation {
  sourceIndex: number;
  titleKey: BeginnerBlockerTitleKey;
  descriptionKey: BeginnerBlockerDescriptionKey;
  useSourceMessage: boolean;
}

export interface BeginnerTurnPresentation {
  trust: BeginnerTurnTrust;
  evidenceCount: number;
  blockerCount: number;
  blockers: BeginnerBlockerPresentation[];
  followUpKeys: BeginnerTurnFollowUpKey[];
  recordSaved: boolean;
}

export interface BeginnerTurnPresentationInput {
  confirmed_fact: boolean;
  evidence_refs: readonly unknown[];
  blockers: ReadonlyArray<{
    blocker_id?: string;
    title?: string;
  }>;
  terminal_artifact?: unknown;
  turn_artifact?: unknown;
}

function blockerPresentation(
  blocker: BeginnerTurnPresentationInput["blockers"][number],
  sourceIndex: number
): BeginnerBlockerPresentation {
  const closedCode = [blocker.blocker_id, blocker.title]
    .map((value) => value?.trim().toLowerCase())
    .find((value) => value === "customer_input_required");
  if (closedCode) {
    return {
      sourceIndex,
      titleKey: "console.turnPresentation.blocker.customerInput",
      descriptionKey: "console.turnPresentation.blocker.customerInputDescription",
      useSourceMessage: true
    };
  }
  return {
    sourceIndex,
    titleKey: "console.turnPresentation.blocker.unknown",
    descriptionKey: "console.turnPresentation.blocker.unknownDescription",
    useSourceMessage: false
  };
}

function followUpKeys(
  trust: BeginnerTurnTrust,
  evidenceCount: number,
  blockerCount: number
): BeginnerTurnFollowUpKey[] {
  if (blockerCount > 0 || evidenceCount === 0) {
    return [
      "console.turnPresentation.followUp.missingMaterials",
      "console.turnPresentation.followUp.knownUnknown"
    ];
  }
  if (trust === "confirmed") {
    return [
      "console.turnPresentation.followUp.explainEvidence",
      "console.turnPresentation.followUp.nextPriority"
    ];
  }
  return [
    "console.turnPresentation.followUp.knownUnknown",
    "console.turnPresentation.followUp.nextPriority"
  ];
}

export function deriveBeginnerTurnPresentation(
  input: BeginnerTurnPresentationInput
): BeginnerTurnPresentation {
  const evidenceCount = input.evidence_refs.length;
  const blockerCount = input.blockers.length;
  // Fail closed: a flag without any Evidence reference is not presented as a
  // beginner-facing confirmed conclusion. Technical details retain raw state.
  const trust: BeginnerTurnTrust =
    input.confirmed_fact && evidenceCount > 0 ? "confirmed" : "advisory";

  return {
    trust,
    evidenceCount,
    blockerCount,
    blockers: input.blockers.map(blockerPresentation),
    followUpKeys: followUpKeys(trust, evidenceCount, blockerCount),
    recordSaved: Boolean(input.terminal_artifact ?? input.turn_artifact)
  };
}
