import { Alert, Button, Tag, Typography } from "antd";
import type { MissionBlocker } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import {
  deriveBeginnerBlockerContinuation,
  deriveBeginnerBlockerMaterialMode
} from "./beginnerBlockerContinuation";

export type InvestigationDetailsTarget =
  | "overview"
  | "authority"
  | "decision"
  | "blocker"
  | "materials"
  | "delivery";

interface InvestigationDetailsTargetNoticeProps {
  target: InvestigationDetailsTarget;
  blockers: MissionBlocker[];
  onRefresh: () => void;
  refreshing: boolean;
  selectedTurnMaterialCount: number;
  onAddBlockerMaterials: (taskId: string) => void;
  onDeferBlockerMaterials: (taskId: string) => void;
  onFocusBlockerComposer: (taskId: string) => void;
}

export default function InvestigationDetailsTargetNotice({
  target,
  blockers,
  onRefresh,
  refreshing,
  selectedTurnMaterialCount,
  onAddBlockerMaterials,
  onDeferBlockerMaterials,
  onFocusBlockerComposer
}: InvestigationDetailsTargetNoticeProps) {
  const { t } = useI18n();
  if (target === "overview" || target === "materials") {
    return null;
  }
  if (target === "blocker") {
    const blocker = blockers[0];
    if (!blocker) {
      return (
        <Alert
          type="warning"
          showIcon
          message={t("console.detailsTarget.blockerUnavailableTitle")}
          description={t("console.detailsTarget.blockerUnavailableDescription")}
          action={
            <Button size="small" loading={refreshing} onClick={onRefresh}>
              {t("console.nextStep.action.refresh")}
            </Button>
          }
        />
      );
    }
    const continuation = deriveBeginnerBlockerContinuation(blocker);
    const materialMode = deriveBeginnerBlockerMaterialMode(
      selectedTurnMaterialCount
    );
    const blockerTitle = continuation
      ? continuation.title || t("console.detailsTarget.blockerFallbackTitle")
      : blocker.title || t("console.detailsTarget.blockerFallbackTitle");
    const blockerMessage = continuation
      ? continuation.message || t("console.detailsTarget.blockerFallbackDescription")
      : blocker.message || t("console.detailsTarget.blockerFallbackDescription");
    return (
      <section className="console-current-blocker" aria-label={t("console.detailsTarget.blockerLabel")}>
        <div className="console-current-blocker-heading">
          <div>
            <Typography.Text className="section-kicker">
              {t("console.detailsTarget.blockerEyebrow")}
            </Typography.Text>
            <Typography.Title level={5}>
              {blockerTitle}
            </Typography.Title>
          </div>
          {blockers.length > 1 ? (
            <Tag color="gold">
              {t("console.detailsTarget.blockerRemaining", {
                count: blockers.length - 1
              })}
            </Tag>
          ) : null}
        </div>
        <Typography.Paragraph>{blockerMessage}</Typography.Paragraph>
        <Typography.Text type="secondary">
          {t("console.detailsTarget.blockerBoundary")}
        </Typography.Text>
        {continuation ? (
          <div className="console-current-blocker-continuation">
            {materialMode === "selected_unverified" ? (
              <div
                className="console-current-blocker-material-ready"
                role="status"
                data-material-state="selected-unverified"
              >
                <Typography.Text strong>
                  {t("console.detailsTarget.blockerMaterialsReady")}
                </Typography.Text>
                <Typography.Text type="secondary">
                  {t("console.detailsTarget.blockerMaterialsReadyDescription")}
                </Typography.Text>
                <div className="console-current-blocker-actions">
                  <Button
                    type="primary"
                    onClick={() => onFocusBlockerComposer(continuation.taskId)}
                  >
                    {t("console.nextStep.action.focusComposer")}
                  </Button>
                </div>
              </div>
            ) : (
              <>
                <Typography.Text type="secondary">
                  {t("console.detailsTarget.blockerContinuationBoundary")}
                </Typography.Text>
                <div className="console-current-blocker-actions">
                  <Button
                    type="primary"
                    onClick={() => onAddBlockerMaterials(continuation.taskId)}
                  >
                    {t("console.detailsTarget.blockerAddMaterials")}
                  </Button>
                  <Button onClick={() => onDeferBlockerMaterials(continuation.taskId)}>
                    {t("console.detailsTarget.blockerDeferMaterials")}
                  </Button>
                </div>
              </>
            )}
          </div>
        ) : null}
      </section>
    );
  }
  const content = {
    authority: [
      "console.detailsTarget.authorityTitle",
      "console.detailsTarget.authorityDescription"
    ],
    decision: [
      "console.detailsTarget.decisionTitle",
      "console.detailsTarget.decisionDescription"
    ],
    delivery: [
      "console.detailsTarget.deliveryTitle",
      "console.detailsTarget.deliveryDescription"
    ]
  } as const;
  const [titleKey, descriptionKey] = content[target];
  return (
    <Alert
      type={target === "delivery" ? "info" : "warning"}
      showIcon
      message={t(titleKey)}
      description={t(descriptionKey)}
      action={
        target === "authority" ? (
          <Button size="small" loading={refreshing} onClick={onRefresh}>
            {t("console.nextStep.action.refresh")}
          </Button>
        ) : undefined
      }
    />
  );
}
