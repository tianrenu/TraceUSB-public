import { ReloadOutlined } from "@ant-design/icons";
import { Alert, Button, Space, Tag, Typography } from "antd";
import type { CaseMissionResponse } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";
import SafeReadErrorNotice from "./SafeReadErrorNotice";

interface MissionControlHeaderProps {
  mission: CaseMissionResponse | null;
  loading: boolean;
  error: string | null;
  onOpenRun: (runId: string) => void;
  onRefresh: () => void;
}

export default function MissionControlHeader({
  mission,
  loading,
  error,
  onOpenRun,
  onRefresh
}: MissionControlHeaderProps) {
  const { locale, t } = useI18n();
  if (!mission) {
    return (
      <div className="panel console-mission is-loading">
        <div className="console-mission-heading">
          <div>
            <Typography.Text className="console-mission-eyebrow">
              {t("console.mission.eyebrow")}
            </Typography.Text>
            <Typography.Title level={4}>
              {loading ? t("console.mission.loading") : t("console.mission.unavailable")}
            </Typography.Title>
          </div>
          <Button
            aria-label={t("console.mission.refresh")}
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
          />
        </div>
        {error && (
          <SafeReadErrorNotice
            title={t("console.mission.readFailureTitle")}
            description={t("console.mission.readFailureDescription")}
            rawError={error}
            technicalDetailsLabel={t("console.recovery.technicalDetails")}
            retryLabel={t("console.nextStep.action.refresh")}
            onRetry={onRefresh}
            retrying={loading}
          />
        )}
      </div>
    );
  }

  const coverage = mission.coverage;
  const firstAction = mission.next_actions[0];
  const latestRunRef = mission.run_summary.latest_run_ref;
  return (
    <div className="panel console-mission">
      <div className="console-mission-heading">
        <div className="console-mission-title-block">
          <Typography.Text className="console-mission-eyebrow">
            {t("console.mission.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.mission.title")}</Typography.Title>
          <Typography.Text type="secondary" className="console-mission-objective">
            {mission.objective || t("console.mission.objectivePending")}
          </Typography.Text>
        </div>
        <Space wrap className="console-mission-statuses">
          <Tag color="cyan">{missionPhaseLabel(mission.phase, t)}</Tag>
          <Tag color={missionStatusColor(mission.status)}>
            {missionStatusLabel(mission.status, t)}
          </Tag>
          <Button
            aria-label={t("console.mission.refresh")}
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
          />
        </Space>
      </div>

      <div className="console-mission-metrics">
        <MissionMetric label={t("console.mission.metric.evidence")} value={coverage.evidence_count} />
        <MissionMetric label={t("console.mission.metric.claims")} value={coverage.verified_claim_count} />
        <MissionMetric label={t("console.mission.metric.tasks")} value={coverage.task_count} />
        <MissionMetric label={t("console.mission.metric.commands")} value={coverage.command_count} />
        <MissionMetric label={t("console.mission.metric.runs")} value={mission.run_summary.total} />
        <MissionMetric
          label={t("console.mission.metric.blockers")}
          value={mission.blockers.length}
          tone={mission.blockers.length > 0 ? "warning" : undefined}
        />
      </div>

      {mission.blockers[0] && (
        <div className="console-mission-blocker-summary">
          <Typography.Text strong>{t("console.detailsTarget.blockerLabel")}</Typography.Text>
          <Typography.Text>
            {mission.blockers[0].title || t("console.detailsTarget.blockerFallbackTitle")}
          </Typography.Text>
          <Typography.Text type="secondary">
            {mission.blockers[0].message || t("console.detailsTarget.blockerFallbackDescription")}
          </Typography.Text>
          {mission.blockers.length > 1 && (
            <Tag color="gold">
              {t("console.detailsTarget.blockerRemaining", { count: mission.blockers.length - 1 })}
            </Tag>
          )}
        </div>
      )}

      <div className="console-mission-footer">
        <div className="console-mission-footer-copy">
          <Typography.Text strong>{t("console.mission.nextAction")}</Typography.Text>
          <Typography.Text type="secondary">
            {firstAction?.title ?? t("console.mission.noNextAction")}
          </Typography.Text>
        </div>
        <Space wrap size={6}>
          {firstAction?.requires_explicit_operator_action && (
            <Tag color="blue">{t("console.mission.operatorAction")}</Tag>
          )}
          {mission.pending_confirmations.count > 0 && (
            <Tag color="gold">
              {t("console.mission.pendingConfirmations", { count: mission.pending_confirmations.count })}
            </Tag>
          )}
          {mission.pending_approvals.count > 0 && (
            <Tag color="gold">
              {t("console.mission.pendingApprovals", { count: mission.pending_approvals.count })}
            </Tag>
          )}
          {mission.warnings.length > 0 && (
            <Tag color="orange">
              {t("console.mission.authorityWarnings", { count: mission.warnings.length })}
            </Tag>
          )}
        </Space>
      </div>

      {latestRunRef && (
        <div className="console-mission-run-ref">
          <Space wrap size={6}>
            <Typography.Text type="secondary">{t("console.mission.latestRun")}</Typography.Text>
            <Typography.Text code ellipsis={{ tooltip: latestRunRef.run_id }}>
              {latestRunRef.run_id}
            </Typography.Text>
            <Tag color={runStatusColor(latestRunRef.status)}>
              {runtimeRunStatusLabel(latestRunRef.status, t)}
            </Tag>
            <Typography.Text type="secondary" title={latestRunRef.updated_at}>
              {t("console.mission.latestRunUpdatedAt", {
                value: formatRuntimeRunUpdatedAt(latestRunRef.updated_at, locale)
              })}
            </Typography.Text>
            <Button type="link" size="small" onClick={() => onOpenRun(latestRunRef.run_id)}>
              {t("console.mission.openRun")}
            </Button>
          </Space>
        </div>
      )}

      {error ? (
        <SafeReadErrorNotice
          className="console-mission-warning"
          title={t("console.mission.readFailureTitle")}
          description={t("console.mission.readFailureDescription")}
          rawError={error}
          technicalDetailsLabel={t("console.recovery.technicalDetails")}
          retryLabel={t("console.nextStep.action.refresh")}
          onRetry={onRefresh}
          retrying={loading}
        />
      ) : mission.status === "degraded" ? (
        <Alert
          type="warning"
          showIcon
          className="console-mission-warning"
          message={t("console.mission.degraded")}
          description={t("console.mission.boundary")}
        />
      ) : null}
    </div>
  );
}

function MissionMetric({
  label,
  value,
  tone
}: {
  label: string;
  value: number;
  tone?: "warning";
}) {
  return (
    <div className={tone === "warning" ? "console-mission-metric is-warning" : "console-mission-metric"}>
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  );
}

function missionPhaseLabel(
  phase: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
): string {
  const keys: Record<string, I18nKey> = {
    intake: "console.mission.phase.intake",
    collection: "console.mission.phase.collection",
    correlation: "console.mission.phase.correlation",
    conclusion: "console.mission.phase.conclusion",
    delivery: "console.mission.phase.delivery"
  };
  return t(keys[phase] ?? "console.mission.phase.unknown");
}

function missionStatusLabel(
  status: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
): string {
  const keys: Record<string, I18nKey> = {
    idle: "console.mission.status.idle",
    running: "console.mission.status.running",
    waiting_input: "console.mission.status.waitingInput",
    blocked: "console.mission.status.blocked",
    completed: "console.mission.status.completed",
    degraded: "console.mission.status.degraded"
  };
  return t(keys[status] ?? "console.mission.status.unknown");
}

function missionStatusColor(status: string): string {
  if (status === "completed") return "green";
  if (status === "running") return "blue";
  if (status === "waiting_input") return "gold";
  if (status === "blocked" || status === "degraded") return "orange";
  return "default";
}

function runStatusColor(status: string): string {
  if (status === "completed") return "green";
  if (status === "failed" || status === "blocked" || status === "invalid") return "red";
  if (status === "running" || status === "planned" || status === "planning") return "blue";
  if (status === "interrupted" || status === "cancelled" || status === "outcome_unknown") return "orange";
  return "default";
}

function runtimeRunStatusLabel(
  status: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
): string {
  const keys: Record<string, I18nKey> = {
    created: "console.mission.runStatus.created",
    planning: "console.mission.runStatus.planning",
    running: "console.mission.runStatus.running",
    waiting_input: "console.mission.runStatus.waitingInput",
    interrupted: "console.mission.runStatus.interrupted",
    completed: "console.mission.runStatus.completed",
    planning_failed: "console.mission.runStatus.planningFailed",
    max_steps_reached: "console.mission.runStatus.maxStepsReached",
    failed: "console.mission.runStatus.failed",
    cancelled: "console.mission.runStatus.cancelled"
  };
  return t(keys[status] ?? "console.mission.runStatus.unknown");
}

function formatRuntimeRunUpdatedAt(updatedAt: string, locale: string): string {
  const parsed = new Date(updatedAt);
  if (!updatedAt || Number.isNaN(parsed.getTime())) return updatedAt || "—";
  try {
    return new Intl.DateTimeFormat(locale, {
      dateStyle: "short",
      timeStyle: "medium"
    }).format(parsed);
  } catch {
    return updatedAt;
  }
}
