export type ActionPolicyPresentationKind =
  | "direct_system_actions"
  | "confirm_high_risk_actions"
  | "unknown";

export interface ActionPolicyPresentation {
  kind: ActionPolicyPresentationKind;
  labelKey:
    | "console.policy.directSystemActions"
    | "console.policy.confirmHighRiskActions"
    | "console.policy.needsReview";
  descriptionKey:
    | "console.policy.directSystemActionsDescription"
    | "console.policy.confirmHighRiskActionsDescription"
    | "console.policy.needsReviewDescription";
  tone: "warning" | "controlled" | "unknown";
}

export function deriveActionPolicyPresentation(
  profile: string
): ActionPolicyPresentation {
  if (profile === "prototype_full_access") {
    return {
      kind: "direct_system_actions",
      labelKey: "console.policy.directSystemActions",
      descriptionKey: "console.policy.directSystemActionsDescription",
      tone: "warning"
    };
  }
  if (profile === "commercial_5a") {
    return {
      kind: "confirm_high_risk_actions",
      labelKey: "console.policy.confirmHighRiskActions",
      descriptionKey: "console.policy.confirmHighRiskActionsDescription",
      tone: "controlled"
    };
  }
  return {
    kind: "unknown",
    labelKey: "console.policy.needsReview",
    descriptionKey: "console.policy.needsReviewDescription",
    tone: "unknown"
  };
}
