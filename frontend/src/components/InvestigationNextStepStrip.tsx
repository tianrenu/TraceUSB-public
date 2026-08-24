import {
  CompassOutlined,
  LoadingOutlined,
  WarningOutlined
} from "@ant-design/icons";
import { Button, Typography } from "antd";
import { useRef } from "react";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";
import type {
  InvestigationNextStepAction,
  InvestigationNextStepModel,
  InvestigationNextStepState,
  InvestigationPhase
} from "./investigationNextStep";

interface InvestigationNextStepStripProps {
  model: InvestigationNextStepModel;
  onAction: (action: InvestigationNextStepAction) => void;
  hideAction?: boolean;
}

const PHASE_KEYS: Record<InvestigationPhase, I18nKey> = {
  intake: "console.nextStep.phase.intake",
  collection: "console.nextStep.phase.collection",
  correlation: "console.nextStep.phase.correlation",
  conclusion: "console.nextStep.phase.conclusion",
  delivery: "console.nextStep.phase.delivery",
  loading: "console.nextStep.phase.loading",
  unavailable: "console.nextStep.phase.unavailable"
};

const STATE_KEYS: Record<InvestigationNextStepState, I18nKey> = {
  loading: "console.nextStep.state.loading",
  projection_unavailable: "console.nextStep.state.projectionUnavailable",
  authority_review: "console.nextStep.state.authorityReview",
  outcome_review: "console.nextStep.state.outcomeReview",
  operator_decision: "console.nextStep.state.operatorDecision",
  run_active: "console.nextStep.state.runActive",
  material_processing: "console.nextStep.state.materialProcessing",
  add_materials: "console.nextStep.state.addMaterials",
  start_with_materials: "console.nextStep.state.startWithMaterials",
  select_case_material: "console.nextStep.state.selectCaseMaterial",
  start_with_evidence: "console.nextStep.state.startWithEvidence",
  verify_pending_findings: "console.nextStep.state.verifyPendingFindings",
  continue_with_materials: "console.nextStep.state.continueWithMaterials",
  blocked: "console.nextStep.state.blocked",
  delivery_review: "console.nextStep.state.deliveryReview",
  continue_investigation: "console.nextStep.state.continueInvestigation"
};

const ACTION_KEYS: Record<Exclude<InvestigationNextStepAction["kind"], "none">, I18nKey> = {
  refresh: "console.nextStep.action.refresh",
  open_details: "console.nextStep.action.openDetails",
  open_run: "console.nextStep.action.openRun",
  add_materials: "console.nextStep.action.addMaterials",
  focus_composer: "console.nextStep.action.focusComposer"
};

const DETAILS_ACTION_KEYS: Record<
  Extract<InvestigationNextStepAction, { kind: "open_details" }>["target"],
  I18nKey
> = {
  overview: "console.nextStep.action.openDetails",
  authority: "console.nextStep.action.openAuthority",
  decision: "console.nextStep.action.openDecision",
  blocker: "console.nextStep.action.openBlocker",
  materials: "console.nextStep.action.openMaterials",
  delivery: "console.nextStep.action.openDelivery"
};

function actionLabelKey(
  action: Exclude<InvestigationNextStepAction, { kind: "none" }>
): I18nKey {
  return action.kind === "open_details"
    ? DETAILS_ACTION_KEYS[action.target]
    : ACTION_KEYS[action.kind];
}

function StatusIcon({ model }: { model: InvestigationNextStepModel }) {
  if (model.state === "loading") {
    return <LoadingOutlined spin />;
  }
  if (model.tone === "warning") {
    return <WarningOutlined />;
  }
  return <CompassOutlined />;
}

export default function InvestigationNextStepStrip({
  model,
  onAction,
  hideAction = false
}: InvestigationNextStepStripProps) {
  const { t } = useI18n();
  const statusRef = useRef<HTMLDivElement>(null);

  return (
    <section
      className="console-next-step-strip"
      data-tone={model.tone}
      data-state={model.state}
      aria-label={t("console.nextStep.regionLabel")}
    >
      <div className="console-next-step-icon" aria-hidden="true">
        <StatusIcon model={model} />
      </div>
      <div
        ref={statusRef}
        className="console-next-step-copy"
        role="status"
        aria-live="polite"
        aria-atomic="true"
        tabIndex={-1}
      >
        <Typography.Text className="console-next-step-phase">
          {t("console.nextStep.phaseLabel", {
            phase: t(PHASE_KEYS[model.phase])
          })}
        </Typography.Text>
        <Typography.Text strong>{t("console.nextStep.title")}</Typography.Text>
        <Typography.Paragraph>{t(STATE_KEYS[model.state])}</Typography.Paragraph>
      </div>
      {!hideAction && model.action.kind !== "none" ? (
        <Button
          className="console-next-step-action"
          type="primary"
          size="small"
          onClick={() => {
            if (model.action.kind === "refresh") {
              statusRef.current?.focus({ preventScroll: true });
            }
            onAction(model.action);
          }}
        >
          {t(actionLabelKey(model.action))}
        </Button>
      ) : null}
    </section>
  );
}
