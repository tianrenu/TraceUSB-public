import { Alert, Button, Skeleton, Space, Tag, Typography } from "antd";
import { ReloadOutlined, RightOutlined } from "@ant-design/icons";
import type {
  CaseDeliveryReadinessAction,
  CaseDeliveryReadinessStage,
  CaseDossierResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";

type DeliveryStatus = "ready" | "review_required" | "unavailable";

const STAGE_LABELS: Record<string, I18nKey> = {
  run: "console.dossier.readiness.stage.run",
  review: "console.dossier.readiness.stage.review",
  report: "console.dossier.readiness.stage.report",
  response_guidance: "console.dossier.readiness.stage.responseGuidance",
  handoff: "console.dossier.readiness.stage.handoff"
};

const STATUS_LABELS: Record<DeliveryStatus, I18nKey> = {
  ready: "console.dossier.readiness.ready",
  review_required: "console.dossier.readiness.reviewRequired",
  unavailable: "console.dossier.readiness.unavailable"
};

const ACTION_LABELS: Record<string, I18nKey> = {
  investigation_review_generate: "console.dossier.readiness.action.review",
  final_report_draft_generate: "console.dossier.readiness.action.reportDraft",
  final_report_export: "console.dossier.readiness.action.reportExport",
  export_investigation_handoff: "console.dossier.readiness.action.handoffExport",
  operator_review_delivery: "console.dossier.readiness.action.operatorReview",
  resolve_run_uncertainty: "console.dossier.readiness.action.resolveRun"
};

interface CaseDeliveryReadinessPanelProps {
  caseId: string;
  dossier: CaseDossierResponse | null;
  loading: boolean;
  error: string | null;
  actionLoading?: string | null;
  onRefresh: () => void;
  onAction: (action: CaseDeliveryReadinessAction) => void;
}

function normalizeStatus(value: string): DeliveryStatus {
  if (value === "ready" || value === "review_required") return value;
  return "unavailable";
}

function statusColor(status: DeliveryStatus): string {
  if (status === "ready") return "green";
  if (status === "review_required") return "gold";
  return "red";
}

function stageLabel(stageId: string, t: (key: I18nKey, values?: Record<string, string | number>) => string) {
  const key = STAGE_LABELS[stageId];
  return key ? t(key) : t("console.dossier.readiness.stage.unknown", { stageId });
}

function actionLabel(actionCode: string, t: (key: I18nKey, values?: Record<string, string | number>) => string) {
  const key = ACTION_LABELS[actionCode];
  return key ? t(key) : t("console.dossier.readiness.action.unknown", { actionCode });
}

function ActionButton({
  action,
  actionLoading,
  onAction,
  t
}: {
  action: CaseDeliveryReadinessAction;
  actionLoading: string | null;
  onAction: (action: CaseDeliveryReadinessAction) => void;
  t: (key: I18nKey, values?: Record<string, string | number>) => string;
}) {
  const loading = actionLoading === action.action_code;
  return (
    <Button
      size="small"
      type={action.owner === "operator" ? "default" : "link"}
      icon={action.owner === "operator" ? undefined : <RightOutlined />}
      loading={loading}
      onClick={() => onAction(action)}
    >
      {actionLabel(action.action_code, t)}
    </Button>
  );
}

function StageCard({
  stage,
  actionLoading,
  onAction,
  t
}: {
  stage: CaseDeliveryReadinessStage;
  actionLoading: string | null;
  onAction: (action: CaseDeliveryReadinessAction) => void;
  t: (key: I18nKey, values?: Record<string, string | number>) => string;
}) {
  const status = normalizeStatus(stage.status);
  const primaryAction = stage.next_actions[0];
  return (
    <article className={`case-delivery-stage is-${status}`}>
      <div className="case-delivery-stage-heading">
        <Typography.Text strong>{stageLabel(stage.stage_id, t)}</Typography.Text>
        <Tag color={statusColor(status)}>{t(STATUS_LABELS[status])}</Tag>
      </div>
      {stage.reason_codes.length > 0 && (
        <Typography.Text type="secondary" className="case-delivery-stage-reason">
          {t("console.dossier.readiness.reviewReasons", {
            count: stage.reason_codes.length
          })}
        </Typography.Text>
      )}
      {primaryAction && (
        <ActionButton
          action={primaryAction}
          actionLoading={actionLoading}
          onAction={onAction}
          t={t}
        />
      )}
    </article>
  );
}

export default function CaseDeliveryReadinessPanel({
  caseId,
  dossier,
  loading,
  error,
  actionLoading = null,
  onRefresh,
  onAction
}: CaseDeliveryReadinessPanelProps) {
  const { t } = useI18n();
  const readiness = dossier?.delivery_readiness;
  const authorityValid = Boolean(
    dossier &&
      readiness &&
      dossier.case_id === caseId &&
      readiness.case_id === caseId &&
      Array.isArray(readiness.stages) &&
      Array.isArray(readiness.next_actions)
  );

  if (!authorityValid) {
    return (
      <section className="panel case-delivery-readiness is-loading" aria-live="polite">
        <div className="case-delivery-heading">
          <div>
            <Typography.Text className="case-delivery-eyebrow">
              {t("report.delivery.eyebrow")}
            </Typography.Text>
            <Typography.Title level={4}>
              {loading ? t("report.delivery.loading") : t("report.delivery.unavailable")}
            </Typography.Title>
          </div>
          <Button
            type="text"
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
            aria-label={t("report.delivery.refresh")}
          />
        </div>
        {loading ? (
          <Skeleton active paragraph={{ rows: 3 }} />
        ) : (
          <Alert
            type="error"
            showIcon
            message={error ?? t("report.delivery.authorityMismatch")}
            description={t("report.delivery.boundary", { caseId })}
          />
        )}
      </section>
    );
  }

  const safeReadiness = readiness!;
  const status = normalizeStatus(safeReadiness.status);
  const primaryAction = safeReadiness.next_actions[0];
  const stageActions = safeReadiness.stages.flatMap((stage) => stage.next_actions);
  const hasOperatorAction = Boolean(
    [...safeReadiness.next_actions, ...stageActions].find(
      (action) => action.owner === "operator"
    )
  );

  return (
    <section className={`panel case-delivery-readiness is-${status}`} aria-live="polite">
      <div className="case-delivery-heading">
        <div className="case-delivery-title-block">
          <Typography.Text className="case-delivery-eyebrow">
            {t("report.delivery.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("report.delivery.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("report.delivery.subtitle")}
          </Typography.Text>
        </div>
        <Space wrap>
          <Tag color={statusColor(status)}>{t(STATUS_LABELS[status])}</Tag>
          <Button
            type="text"
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
            aria-label={t("report.delivery.refresh")}
          />
        </Space>
      </div>

      <Alert
        type={status === "ready" ? "success" : status === "review_required" ? "warning" : "error"}
        showIcon
        message={t("report.delivery.nextStep")}
        description={
          primaryAction
            ? actionLabel(primaryAction.action_code, t)
            : t("report.delivery.noAction")
        }
        action={
          primaryAction ? (
            <ActionButton
              action={primaryAction}
              actionLoading={actionLoading}
              onAction={onAction}
              t={t}
            />
          ) : undefined
        }
      />

      <div className="case-delivery-stage-grid">
        {safeReadiness.stages.map((stage) => (
          <StageCard
            key={stage.stage_id}
            stage={stage}
            actionLoading={actionLoading}
            onAction={onAction}
            t={t}
          />
        ))}
      </div>

      {hasOperatorAction && (
        <Alert
          type="info"
          showIcon
          className="case-delivery-operator-note"
          message={t("report.delivery.operatorReview")}
          description={t("report.delivery.operatorReviewDescription")}
        />
      )}

      <Typography.Text type="secondary" className="case-delivery-boundary">
        {t("report.delivery.boundary", { caseId })}
      </Typography.Text>
    </section>
  );
}
