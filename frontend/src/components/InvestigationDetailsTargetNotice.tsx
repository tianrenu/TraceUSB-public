import { Alert, Button, Tag, Typography } from "antd";
import type { MissionBlocker } from "../api/client";
import { useI18n } from "../i18n/I18nContext";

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
}

export default function InvestigationDetailsTargetNotice({
  target,
  blockers,
  onRefresh,
  refreshing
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
    return (
      <section className="console-current-blocker" aria-label={t("console.detailsTarget.blockerLabel")}>
        <div className="console-current-blocker-heading">
          <div>
            <Typography.Text className="section-kicker">
              {t("console.detailsTarget.blockerEyebrow")}
            </Typography.Text>
            <Typography.Title level={5}>
              {blocker.title || t("console.detailsTarget.blockerFallbackTitle")}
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
        <Typography.Paragraph>
          {blocker.message || t("console.detailsTarget.blockerFallbackDescription")}
        </Typography.Paragraph>
        <Typography.Text type="secondary">
          {t("console.detailsTarget.blockerBoundary")}
        </Typography.Text>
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
