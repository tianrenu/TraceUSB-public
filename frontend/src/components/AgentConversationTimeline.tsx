import {
  Alert,
  Button,
  Empty,
  List,
  Space,
  Tag,
  Typography
} from "antd";
import type { ReactNode } from "react";
import type {
  ActionApproval,
  AgentChatResponse,
  AgentConfirmation,
  AgentFailureGuidance,
  AgentRunAccepted,
  AgentRunHistoryResponse,
  AgentRunStatus,
  CaseFindingsResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";
import AgentActivityGroup from "./AgentActivityGroup";
import RuntimeFailureGuidance from "./RuntimeFailureGuidance";
import SafeReadErrorNotice from "./SafeReadErrorNotice";
import SafeMarkdown from "./SafeMarkdown";
import { deriveBeginnerTurnPresentation } from "./beginnerTurnPresentation";
import BeginnerEvidenceResultSummary from "./BeginnerEvidenceResultSummary";
import {
  deriveBeginnerEvidenceResult,
  type BeginnerEvidenceMetadata
} from "./beginnerEvidenceResult";

type ActiveRun = AgentRunAccepted | AgentRunStatus;

interface AgentConversationTimelineProps {
  turns: AgentChatResponse[];
  confirmations: AgentConfirmation[];
  actionApprovals: ActionApproval[];
  confirmationAuthorityState: "loading" | "available" | "degraded";
  actionApprovalAuthorityState: "loading" | "available" | "degraded";
  caseId: string;
  findings: CaseFindingsResponse | null;
  evidenceMetadata: BeginnerEvidenceMetadata[];
  latestTurnId: string | null;
  activeRun: ActiveRun | null;
  historySummary: AgentRunHistoryResponse | null;
  historyLoading: boolean;
  historyError: string | null;
  historyRetrying: boolean;
  onRetryHistory: () => void;
  onSelectTurn: (turnId: string) => void;
  onOpenEvidence: (evidenceId: string) => void;
  onSuggestion: (suggestion: string) => void;
  emptyContent: ReactNode;
}

function statusColor(status: string): string {
  if (status === "completed") {
    return "green";
  }
  if (status === "failed" || status === "blocked" || status === "invalid") {
    return "red";
  }
  if (status === "running" || status === "planned" || status === "planning") {
    return "blue";
  }
  if (status === "interrupted" || status === "cancelled" || status === "outcome_unknown") {
    return "orange";
  }
  return "default";
}

function timelineStatusLabel(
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
    cancelled: "console.mission.runStatus.cancelled",
    invalid: "console.timeline.status.invalid",
    outcome_unknown: "console.timeline.status.outcomeUnknown",
    not_terminal: "console.timeline.status.active"
  };
  return t(keys[status] ?? "console.mission.runStatus.unknown");
}

function TimelineStatusCard({
  kind,
  title,
  description,
  status,
  translateStatus,
  failureGuidance
}: {
  kind: "active" | "invalid" | "outcome-unknown";
  title: string;
  description: string;
  status: string;
  translateStatus: (status: string) => string;
  failureGuidance?: AgentFailureGuidance;
}) {
  const tone = kind === "active" ? "info" : "warning";
  return (
    <Alert
      type={tone}
      showIcon
      className={`console-timeline-status-card is-${kind}`}
      message={
        <Space wrap size={6}>
          <span>{title}</span>
          <Tag color={statusColor(status)}>{translateStatus(status)}</Tag>
        </Space>
      }
      description={
        <Space direction="vertical" size={6} className="full-width">
          <Typography.Text>{description}</Typography.Text>
          {failureGuidance && <RuntimeFailureGuidance guidance={failureGuidance} compact />}
        </Space>
      }
    />
  );
}

export default function AgentConversationTimeline({
  turns,
  confirmations,
  actionApprovals,
  confirmationAuthorityState,
  actionApprovalAuthorityState,
  caseId,
  findings,
  evidenceMetadata,
  latestTurnId,
  activeRun,
  historySummary,
  historyLoading,
  historyError,
  historyRetrying,
  onRetryHistory,
  onSelectTurn,
  onOpenEvidence,
  onSuggestion,
  emptyContent
}: AgentConversationTimelineProps) {
  const { t } = useI18n();
  const translateStatus = (status: string) => timelineStatusLabel(status, t);
  const chronologicalTurns = [...turns].reverse();
  const activeHistoryRuns =
    historySummary?.runs.filter((item) => !item.terminal && item.result_status === "not_terminal") ??
    [];
  const unresolvedHistoryRuns =
    historySummary?.runs.filter(
      (item) => item.terminal && (item.result_status === "outcome_unknown" || item.result_status === "invalid")
    ) ?? [];
  return (
    <section className="console-conversation-timeline" aria-label={t("console.timeline.title")}>
      <div className="console-timeline-heading">
        <div>
          <Typography.Text className="section-kicker">{t("console.timeline.eyebrow")}</Typography.Text>
          <Typography.Title level={4}>{t("console.timeline.title")}</Typography.Title>
          <Typography.Text type="secondary" className="console-timeline-description">
            {t("console.timeline.description")}
          </Typography.Text>
        </div>
        {historySummary && (
          <Tag color={historySummary.history_integrity_status === "degraded" ? "gold" : "blue"}>
            {t("console.timeline.count", {
              count: turns.length,
              total: historySummary.total
            })}
          </Tag>
        )}
      </div>

      {historyLoading && (
        <Alert
          type="info"
          showIcon
          className="console-timeline-history-alert"
          message={t("console.timeline.loading")}
          description={t("console.history.loading")}
        />
      )}
      {historyError && (
        <SafeReadErrorNotice
          className="console-timeline-history-alert"
          title={t("console.timeline.historyError")}
          description={t("console.timeline.historyErrorDescription")}
          rawError={historyError}
          technicalDetailsLabel={t("console.recovery.technicalDetails")}
          retryLabel={t("console.timeline.retryHistory")}
          onRetry={onRetryHistory}
          retrying={historyRetrying}
        />
      )}
      {historySummary?.history_integrity_status === "degraded" && (
        <Alert
          type="warning"
          showIcon
          className="console-timeline-history-alert"
          message={t("console.timeline.degradedTitle")}
          description={t("console.timeline.degradedDescription", {
            invalid: historySummary.invalid_count
          })}
        />
      )}
      {historySummary?.truncated && (
        <Alert
          type="info"
          showIcon
          className="console-timeline-history-alert"
          message={t("console.timeline.truncatedTitle")}
          description={t("console.timeline.truncatedDescription", {
            count: turns.length,
            total: historySummary.total
          })}
        />
      )}

      <div className="console-timeline-statuses" aria-live="polite">
        {!activeRun &&
          activeHistoryRuns.map((item) => (
            <TimelineStatusCard
              key={`active-${item.run_id}`}
              kind="active"
              title={t("console.timeline.activeTitle")}
              description={t("console.timeline.activeDescription")}
              status={item.status}
              translateStatus={translateStatus}
              failureGuidance={item.failure_guidance}
            />
          ))}
        {unresolvedHistoryRuns.map((item) => (
          <TimelineStatusCard
            key={`${item.result_status}-${item.run_id}`}
            kind={item.result_status === "invalid" ? "invalid" : "outcome-unknown"}
            title={
              item.result_status === "invalid"
                ? t("console.timeline.invalidTitle")
                : t("console.timeline.outcomeUnknownTitle")
            }
            description={
              item.result_status === "invalid"
                ? t("console.timeline.invalidDescription")
                : t("console.timeline.outcomeUnknownDescription")
            }
            status={item.result_status}
            translateStatus={translateStatus}
            failureGuidance={item.failure_guidance}
          />
        ))}
      </div>

      {chronologicalTurns.length > 0 ? (
        <div className="console-timeline-list">
          {chronologicalTurns.map((turn) => {
            const isLatest = turn.turn_id === latestTurnId;
            const presentation = deriveBeginnerTurnPresentation(turn);
            const evidenceResult = deriveBeginnerEvidenceResult({
              caseId,
              turnCaseId: turn.case_id,
              runId: turn.runtime_context?.run_id,
              findings,
              evidence: evidenceMetadata
            });
            const beginnerConfirmed = presentation.trust === "confirmed";
            return (
              <article
                className={`console-timeline-turn ${isLatest ? "is-latest" : ""}`}
                key={turn.turn_id}
              >
                <div className="console-user-message">
                  <Typography.Text className="console-message-label">
                    {t("console.turn.userMessage")}
                  </Typography.Text>
                  <Typography.Paragraph>{turn.user_message}</Typography.Paragraph>
                </div>
                <div
                  className={`console-assistant-message ${
                    beginnerConfirmed ? "semantic-confirmed" : "semantic-advisory"
                  }`}
                >
                  <Space wrap size={6} className="console-timeline-message-heading">
                    <Typography.Text className="console-message-label">
                      TraceUSB
                    </Typography.Text>
                    {isLatest && <Tag color="blue">{t("console.timeline.latest")}</Tag>}
                  </Space>
                  <SafeMarkdown value={turn.assistant_message} className="console-assistant-markdown" />
                  {turn.failure_guidance && (
                    <RuntimeFailureGuidance guidance={turn.failure_guidance} />
                  )}
                  {isLatest && (
                    <BeginnerEvidenceResultSummary
                      presentation={evidenceResult}
                      onOpenEvidence={onOpenEvidence}
                    />
                  )}
                  <AgentActivityGroup
                    turn={turn}
                    confirmations={confirmations}
                    actionApprovals={actionApprovals}
                    confirmationAuthorityState={confirmationAuthorityState}
                    actionApprovalAuthorityState={actionApprovalAuthorityState}
                  />
                  <Space wrap className="console-turn-summary">
                    <Tag
                      color={beginnerConfirmed ? "green" : "purple"}
                      className="console-turn-trust-label"
                    >
                      {beginnerConfirmed
                        ? t("console.chat.evidenceConfirmed")
                        : t("console.chat.advisory")}
                    </Tag>
                    <Tag color="cyan">
                      {t("console.chat.toolsSummary", { count: turn.tool_calls.length })}
                    </Tag>
                    <Tag color={presentation.evidenceCount > 0 ? "blue" : "default"}>
                      {presentation.evidenceCount > 0
                        ? t("console.turnPresentation.evidenceCount", {
                            count: presentation.evidenceCount
                          })
                        : t("console.turnPresentation.evidenceNone")}
                    </Tag>
                    {presentation.recordSaved && (
                      <Tag color="geekblue">{t("console.timeline.artifactReady")}</Tag>
                    )}
                    {presentation.blockerCount > 0 && (
                      <Tag color="gold">
                        {t("console.turnPresentation.blockerCount", {
                          count: presentation.blockerCount
                        })}
                      </Tag>
                    )}
                  </Space>

                  {isLatest && presentation.blockerCount > 0 && (
                    <div className="console-timeline-latest-guidance console-turn-blockers">
                      <Typography.Text strong>
                        {t("console.turnPresentation.blockersTitle")}
                      </Typography.Text>
                      <List
                        size="small"
                        dataSource={presentation.blockers}
                        renderItem={(item) => (
                          <List.Item key={`${item.titleKey}-${item.sourceIndex}`}>
                            <Alert
                              type="warning"
                              showIcon
                              className="full-width"
                              message={t(item.titleKey)}
                              description={
                                item.useSourceMessage &&
                                turn.blockers[item.sourceIndex]?.message.trim()
                                  ? turn.blockers[item.sourceIndex].message
                                  : t(item.descriptionKey)
                              }
                            />
                          </List.Item>
                        )}
                      />
                    </div>
                  )}
                  {isLatest && presentation.followUpKeys.length > 0 && (
                    <div className="console-timeline-latest-guidance console-turn-suggestions">
                      <Typography.Text strong>
                        {t("console.turnPresentation.followUpsTitle")}
                      </Typography.Text>
                      <Space wrap>
                        {presentation.followUpKeys.map((suggestionKey) => (
                          <Button
                            key={suggestionKey}
                            onClick={() => onSuggestion(t(suggestionKey))}
                          >
                            {t(suggestionKey)}
                          </Button>
                        ))}
                      </Space>
                    </div>
                  )}
                  <Button
                    size="small"
                    className="console-timeline-details-button"
                    onClick={() => onSelectTurn(turn.turn_id)}
                  >
                    {t("console.timeline.openDetails")}
                  </Button>
                </div>
              </article>
            );
          })}
        </div>
      ) : historyLoading ? null : (
        <div className="console-timeline-empty">{emptyContent || <Empty />}</div>
      )}
    </section>
  );
}
