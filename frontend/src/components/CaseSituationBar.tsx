import { ArrowRightOutlined, CompassOutlined } from "@ant-design/icons";
import { Alert, Button, Skeleton, Space, Tag, Typography } from "antd";
import type {
  CaseDossierResponse,
  CaseFindingsResponse,
  CaseMissionResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";
import { useWorkspaceNavigation, type WorkspaceId } from "../state/WorkspaceContext";

interface CaseSituationBarProps {
  mission: CaseMissionResponse | null;
  missionLoading: boolean;
  missionError: string | null;
  findings: CaseFindingsResponse | null;
  findingsLoading: boolean;
  findingsError: string | null;
  dossier: CaseDossierResponse | null;
  dossierLoading: boolean;
  dossierError: string | null;
}

const phaseKeys: Record<string, I18nKey> = {
  intake: "console.mission.phase.intake",
  collection: "console.mission.phase.collection",
  correlation: "console.mission.phase.correlation",
  conclusion: "console.mission.phase.conclusion",
  delivery: "console.mission.phase.delivery"
};

const missionStatusKeys: Record<string, I18nKey> = {
  idle: "console.mission.status.idle",
  running: "console.mission.status.running",
  waiting_input: "console.mission.status.waitingInput",
  blocked: "console.mission.status.blocked",
  completed: "console.mission.status.completed",
  degraded: "console.mission.status.degraded"
};

function statusColor(status: string): string {
  if (status === "ready" || status === "completed") {
    return "green";
  }
  if (status === "review_required" || status === "waiting_input" || status === "blocked") {
    return "gold";
  }
  if (status === "unavailable" || status === "degraded") {
    return "red";
  }
  if (status === "running") {
    return "blue";
  }
  return "default";
}

function CaseSituationBar({
  mission,
  missionLoading,
  missionError,
  findings,
  findingsLoading,
  findingsError,
  dossier,
  dossierLoading,
  dossierError
}: CaseSituationBarProps) {
  const { t } = useI18n();
  const { openWorkspace } = useWorkspaceNavigation();
  const hasData = Boolean(mission || findings || dossier);
  const loading = missionLoading || findingsLoading || dossierLoading;
  const unavailable = !hasData && Boolean(missionError || findingsError || dossierError);
  const phase = mission?.phase ?? "unknown";
  const missionStatus = mission?.status ?? "unknown";
  const deliveryStatus = dossier?.delivery_readiness.status ?? "unavailable";
  const confirmed =
    findings?.summary.confirmed_count ?? dossier?.summary.confirmed_count ?? null;
  const advisory =
    findings?.summary.advisory_count ?? dossier?.summary.advisory_count ?? null;
  const blockers =
    mission?.coverage.blocker_count ?? dossier?.summary.blocker_count ?? null;
  const pending = mission
    ? mission.pending_confirmations.count + mission.pending_approvals.count
    : null;
  const unavailableLabel = t("console.situation.unavailable");

  if (loading && !hasData) {
    return (
      <section className="case-situation-bar panel" aria-busy="true">
        <div className="case-situation-heading">
          <Typography.Text className="section-kicker">
            {t("console.situation.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.situation.title")}</Typography.Title>
        </div>
        <Skeleton active paragraph={{ rows: 1 }} />
      </section>
    );
  }

  if (unavailable) {
    return (
      <section className="case-situation-bar panel">
        <Alert
          type="warning"
          showIcon
          icon={<CompassOutlined />}
          message={t("console.situation.unavailable")}
          description={missionError || findingsError || dossierError}
        />
      </section>
    );
  }

  const phaseLabel = phaseKeys[phase]
    ? t(phaseKeys[phase])
    : t("console.mission.phase.unknown");
  const missionStatusLabel = missionStatusKeys[missionStatus]
    ? t(missionStatusKeys[missionStatus])
    : t("console.mission.status.unknown");
  const deliveryLabel =
    deliveryStatus === "ready"
      ? t("console.dossier.readiness.ready")
      : deliveryStatus === "review_required"
        ? t("console.dossier.readiness.reviewRequired")
        : deliveryStatus === "unavailable"
          ? t("console.dossier.readiness.unavailable")
          : t("console.dossier.readiness.unknown", { status: deliveryStatus });

  const items: Array<{
    key: string;
    label: string;
    value: string | number;
    color: string;
    workspace: WorkspaceId;
  }> = [
    {
      key: "phase",
      label: t("console.situation.phase"),
      value: `${phaseLabel} · ${missionStatusLabel}`,
      color: statusColor(missionStatus),
      workspace: "dashboard"
    },
    {
      key: "confirmed",
      label: t("console.situation.confirmed"),
      value: confirmed ?? unavailableLabel,
      color: confirmed === null ? "default" : "green",
      workspace: "investigation-notebook"
    },
    {
      key: "advisory",
      label: t("console.situation.advisory"),
      value: advisory ?? unavailableLabel,
      color: advisory === null ? "default" : "purple",
      workspace: "investigation-notebook"
    },
    {
      key: "blockers",
      label: t("console.situation.blockers"),
      value: blockers ?? unavailableLabel,
      color: blockers === null ? "default" : blockers > 0 ? "gold" : "default",
      workspace: "ai-investigation-console"
    },
    {
      key: "pending",
      label: t("console.situation.pending"),
      value: pending ?? unavailableLabel,
      color: pending === null ? "default" : pending > 0 ? "gold" : "default",
      workspace: "ai-investigation-console"
    },
    {
      key: "delivery",
      label: t("console.situation.delivery"),
      value: dossier ? deliveryLabel : unavailableLabel,
      color: dossier ? statusColor(deliveryStatus) : "default",
      workspace: "ai-progress"
    }
  ];

  return (
    <section className="case-situation-bar panel" aria-label={t("console.situation.title")}>
      <div className="case-situation-heading">
        <div>
          <Typography.Text className="section-kicker">
            {t("console.situation.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.situation.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("console.situation.description")}
          </Typography.Text>
        </div>
        <Typography.Text type="secondary" className="case-situation-hint">
          {t("console.situation.refreshHint")}
        </Typography.Text>
      </div>
      <div className="case-situation-grid">
        {items.map((item) => {
          const isCurrentWorkspace = item.workspace === "ai-investigation-console";
          const content = (
            <>
              <span className="case-situation-item-label">{item.label}</span>
              <span className="case-situation-item-value">
                <Tag color={item.color}>{item.value}</Tag>
                {!isCurrentWorkspace && <ArrowRightOutlined aria-hidden="true" />}
              </span>
            </>
          );
          return isCurrentWorkspace ? (
            <div
              key={item.key}
              className="case-situation-item case-situation-item-static"
              aria-label={`${item.label}: ${item.value}`}
            >
              {content}
            </div>
          ) : (
            <Button
              key={item.key}
              type="text"
              className="case-situation-item"
              onClick={() => openWorkspace(item.workspace)}
              aria-label={`${item.label}: ${item.value}`}
            >
              {content}
            </Button>
          );
        })}
      </div>
      {(missionError || findingsError || dossierError) && (
        <Typography.Text type="warning" className="case-situation-warning">
          {t("console.situation.unavailable")}
        </Typography.Text>
      )}
    </section>
  );
}

export default CaseSituationBar;
