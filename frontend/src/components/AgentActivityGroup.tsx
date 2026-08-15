import { Space, Tag, Typography } from "antd";
import type { ReactNode } from "react";
import type {
  ActionApproval,
  AgentArtifactRef,
  AgentChatResponse,
  AgentConfirmation,
  AgentToolCall
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";

interface AgentActivityGroupProps {
  turn: AgentChatResponse;
  /**
   * Current-case server authority.  Do not derive pending state from the
   * terminal turn projection: that projection is intentionally immutable.
   */
  confirmations: AgentConfirmation[];
  actionApprovals: ActionApproval[];
  confirmationAuthorityState: "loading" | "available" | "degraded";
  actionApprovalAuthorityState: "loading" | "available" | "degraded";
}

function activityStatusColor(status: string): string {
  if (status === "completed" || status === "success") {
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

function commandPreview(call: AgentToolCall): string | null {
  const candidates = ["command_text", "command", "cmd", "command_preview"];
  for (const key of candidates) {
    const value = call.arguments_summary[key];
    if (typeof value === "string" && value.trim()) {
      return value.trim().slice(0, 1200);
    }
  }
  return null;
}

function boundedArguments(call: AgentToolCall): string | null {
  const entries = Object.entries(call.arguments_summary).filter(
    ([key]) => !/(secret|token|password|api[_-]?key|credential)/i.test(key)
  );
  if (entries.length === 0) {
    return null;
  }
  try {
    return JSON.stringify(Object.fromEntries(entries), null, 2).slice(0, 1600);
  } catch {
    return null;
  }
}

function confirmationStatusColor(status: AgentConfirmation["status"]): string {
  if (status === "approved") {
    return "green";
  }
  if (status === "rejected" || status === "orphaned") {
    return "red";
  }
  return "gold";
}

function approvalStatusColor(status: ActionApproval["status"]): string {
  if (status === "approved" || status === "consumed") {
    return "green";
  }
  if (status === "rejected" || status === "expired" || status === "orphaned") {
    return "red";
  }
  return "gold";
}

function confirmationForCall(
  call: AgentToolCall,
  turn: AgentChatResponse,
  confirmations: AgentConfirmation[]
): AgentConfirmation | undefined {
  const runId = turn.runtime_context?.run_id;
  const requestId = call.confirmation_request?.confirmation_id;
  if (!runId || !requestId) {
    return undefined;
  }
  return confirmations.find(
    (item) =>
      item.confirmation_id === requestId &&
      item.source_run_id === runId &&
      item.source_tool_call_id === call.tool_call_id
  );
}

function uniqueArtifacts(turn: AgentChatResponse): AgentArtifactRef[] {
  const refs = [
    ...turn.artifact_refs,
    ...(turn.terminal_artifact ? [turn.terminal_artifact] : []),
    ...(turn.turn_artifact ? [turn.turn_artifact] : [])
  ];
  const unique = new Map<string, AgentArtifactRef>();
  for (const ref of refs) {
    if (!unique.has(`${ref.kind}:${ref.rel_path}:${ref.sha256}`)) {
      unique.set(`${ref.kind}:${ref.rel_path}:${ref.sha256}`, ref);
    }
  }
  return Array.from(unique.values());
}

function ActivityDetails({
  className,
  summary,
  count,
  children,
  open = false,
  tone = "neutral"
}: {
  className: string;
  summary: string;
  count?: number;
  children: ReactNode;
  open?: boolean;
  tone?: "neutral" | "warning" | "success";
}) {
  return (
    <details className={`console-turn-activity-group ${className} is-${tone}`} open={open}>
      <summary>
        <span className="console-turn-activity-summary-label">{summary}</span>
        {typeof count === "number" && <Tag>{count}</Tag>}
      </summary>
      <div className="console-turn-activity-body">{children}</div>
    </details>
  );
}

function ToolActivityRow({
  call,
  confirmation
}: {
  call: AgentToolCall;
  confirmation?: AgentConfirmation;
}) {
  const { t } = useI18n();
  const command = commandPreview(call);
  const args = command ? null : boundedArguments(call);
  const hasEvidence = call.evidence_refs.length > 0;
  const hasArtifacts = call.artifact_refs.length > 0;
  return (
    <div className="console-turn-activity-row">
      <Space wrap size={[6, 4]}>
        <Tag color={activityStatusColor(call.status)}>{call.status}</Tag>
        <Typography.Text strong className="console-turn-activity-tool-name">
          {call.tool_name}
        </Typography.Text>
        {command && <Tag color="geekblue">{t("console.timeline.activity.command")}</Tag>}
        {call.confirmation_request && (
          <Tag color={confirmation ? confirmationStatusColor(confirmation.status) : "default"}>
            {confirmation
              ? `${t("console.timeline.activity.confirmation")}: ${confirmation.status}`
              : t("console.timeline.activity.confirmationUnavailable")}
          </Tag>
        )}
      </Space>
      {command ? (
        <pre className="console-turn-activity-command"><code>{command}</code></pre>
      ) : args ? (
        <pre className="console-turn-activity-arguments"><code>{args}</code></pre>
      ) : null}
      {call.result_summary && (
        <Typography.Text type="secondary" className="console-turn-activity-result">
          {call.result_summary.slice(0, 1200)}
        </Typography.Text>
      )}
      {(hasEvidence || hasArtifacts) && (
        <Space wrap size={[4, 4]}>
          {call.evidence_refs.map((ref) => <Tag color="cyan" key={`evidence-${ref}`}>{ref}</Tag>)}
          {call.artifact_refs.map((ref) => (
            <Tag color="purple" key={`artifact-${ref.kind}-${ref.rel_path}`}>
              {ref.kind}: {ref.rel_path}
            </Tag>
          ))}
        </Space>
      )}
    </div>
  );
}

export default function AgentActivityGroup({
  turn,
  confirmations,
  actionApprovals,
  confirmationAuthorityState,
  actionApprovalAuthorityState
}: AgentActivityGroupProps) {
  const { t } = useI18n();
  const artifacts = uniqueArtifacts(turn);
  const confirmationsByCall = new Map(
    turn.tool_calls.map((call) => [
      call.tool_call_id,
      confirmationForCall(call, turn, confirmations)
    ])
  );
  const unavailableConfirmationCalls = turn.tool_calls.filter(
    (call) => Boolean(call.confirmation_request) && !confirmationsByCall.get(call.tool_call_id)
  );
  const runId = turn.runtime_context?.run_id;
  const toolCallIds = new Set(turn.tool_calls.map((call) => call.tool_call_id));
  const currentConfirmations = Array.from(confirmationsByCall.values()).filter(
    (item): item is AgentConfirmation => Boolean(item)
  );
  const currentActionApprovals = runId
    ? actionApprovals.filter(
        (item) =>
          item.source_type === "runtime" &&
          item.source_run_id === runId &&
          Boolean(item.source_tool_call_id && toolCallIds.has(item.source_tool_call_id))
      )
    : [];
  const pendingConfirmations = currentConfirmations.filter((item) => item.status === "pending");
  const pendingActionApprovals = currentActionApprovals.filter((item) => item.status === "pending");
  const hasTruncated = Boolean(
    turn.truncated_counts && Object.values(turn.truncated_counts).some((value) => Boolean(value))
  );
  const failedActivityCount = turn.tool_calls.filter((call) =>
    ["failed", "blocked", "invalid", "outcome_unknown"].includes(call.status)
  ).length;

  return (
    <div className="console-turn-activity" aria-label={t("console.timeline.activity.label")}>
      {turn.plan.length > 0 && (
        <ActivityDetails
          className="console-turn-activity-plan"
          summary={t("console.timeline.activity.plan")}
          count={turn.plan.length}
        >
          <div className="console-turn-activity-plan-list">
            {turn.plan.map((step, index) => (
              <div className="console-turn-activity-plan-row" key={`${step.step}-${index}`}>
                <Tag color={activityStatusColor(step.status)}>{step.status}</Tag>
                <Typography.Text>{step.step}</Typography.Text>
                <Typography.Text type="secondary">{step.tool_name}</Typography.Text>
              </div>
            ))}
          </div>
        </ActivityDetails>
      )}

      {turn.tool_calls.length > 0 && (
        <ActivityDetails
          className="console-turn-activity-tools"
          summary={t("console.timeline.activity.tools")}
          count={turn.tool_calls.length}
          tone={failedActivityCount > 0 ? "warning" : "neutral"}
        >
          <div className="console-turn-activity-list">
            {turn.tool_calls.map((call) => (
                <ToolActivityRow
                  key={call.tool_call_id}
                  call={call}
                  confirmation={confirmationsByCall.get(call.tool_call_id)}
                />
            ))}
          </div>
        </ActivityDetails>
      )}

      {turn.evidence_refs.length > 0 && (
        <ActivityDetails
          className="console-turn-activity-evidence"
          summary={t("console.timeline.activity.evidence")}
          count={turn.evidence_refs.length}
        >
          <Space wrap size={[4, 4]}>
            {turn.evidence_refs.map((ref) => <Tag color="cyan" key={ref}>{ref}</Tag>)}
          </Space>
        </ActivityDetails>
      )}

      {artifacts.length > 0 && (
        <ActivityDetails
          className="console-turn-activity-artifacts"
          summary={t("console.timeline.activity.artifacts")}
          count={artifacts.length}
        >
          <Space direction="vertical" size={4} className="full-width">
            {artifacts.map((ref) => (
              <Space wrap size={[4, 4]} key={`${ref.kind}:${ref.rel_path}:${ref.sha256}`}>
                <Tag color="purple">{ref.kind}</Tag>
                <Typography.Text code className="console-turn-activity-path">
                  {ref.rel_path}
                </Typography.Text>
              </Space>
            ))}
          </Space>
        </ActivityDetails>
      )}

      {(currentConfirmations.length > 0 || unavailableConfirmationCalls.length > 0) && (
        <ActivityDetails
          className="console-turn-activity-confirmations"
          summary={t("console.timeline.activity.confirmations")}
          count={currentConfirmations.length + unavailableConfirmationCalls.length}
          open={pendingConfirmations.length > 0 || unavailableConfirmationCalls.length > 0}
          tone={pendingConfirmations.length > 0 ? "warning" : "neutral"}
        >
          <Typography.Text type="secondary">
            {t("console.timeline.activity.confirmationsDescription")}
          </Typography.Text>
          <Space wrap size={[4, 4]}>
            {confirmationAuthorityState !== "available" && (
              <Tag color="default">
                {t(
                  confirmationAuthorityState === "loading"
                    ? "console.timeline.activity.confirmationLoading"
                    : "console.timeline.activity.confirmationDegraded"
                )}
              </Tag>
            )}
            {currentConfirmations.map((item) => (
              <Tag color={confirmationStatusColor(item.status)} key={item.confirmation_id}>
                {item.confirmation_id}: {item.status}
              </Tag>
            ))}
            {unavailableConfirmationCalls.map((call) => (
              <Tag color="default" key={call.tool_call_id}>
                {call.confirmation_request?.confirmation_id ?? call.tool_call_id}: {t(
                  confirmationAuthorityState === "loading"
                    ? "console.timeline.activity.confirmationLoading"
                    : confirmationAuthorityState === "degraded"
                      ? "console.timeline.activity.confirmationDegraded"
                      : "console.timeline.activity.confirmationUnavailable"
                )}
              </Tag>
            ))}
          </Space>
        </ActivityDetails>
      )}

      {currentActionApprovals.length > 0 && (
        <ActivityDetails
          className="console-turn-activity-action-approvals"
          summary={t("console.timeline.activity.actionApprovals")}
          count={currentActionApprovals.length}
          open={pendingActionApprovals.length > 0}
          tone={pendingActionApprovals.length > 0 ? "warning" : "neutral"}
        >
          <Typography.Text type="secondary">
            {t("console.timeline.activity.actionApprovalsDescription")}
          </Typography.Text>
          <Space wrap size={[4, 4]}>
            {actionApprovalAuthorityState !== "available" && (
              <Tag color="default">
                {t(
                  actionApprovalAuthorityState === "loading"
                    ? "console.timeline.activity.actionApprovalsLoading"
                    : "console.timeline.activity.actionApprovalsDegraded"
                )}
              </Tag>
            )}
            {currentActionApprovals.map((item) => (
              <Tag color={approvalStatusColor(item.status)} key={item.approval_id}>
                {item.approval_id}: {item.status}
              </Tag>
            ))}
          </Space>
        </ActivityDetails>
      )}

      {turn.blockers.length > 0 && (
        <ActivityDetails
          className="console-turn-activity-blockers"
          summary={t("console.timeline.activity.blockers")}
          count={turn.blockers.length}
          tone="warning"
        >
          <Space direction="vertical" size={6} className="full-width">
            {turn.blockers.map((blocker) => (
              <div className="console-turn-activity-blocker" key={blocker.blocker_id ?? blocker.title}>
                <Typography.Text strong>{blocker.title}</Typography.Text>
                <Typography.Text type="secondary">{blocker.message}</Typography.Text>
              </div>
            ))}
          </Space>
        </ActivityDetails>
      )}

      {hasTruncated && (
        <div className="console-turn-activity-truncated">
          <Tag color="orange">{t("console.timeline.activity.truncated")}</Tag>
          <Typography.Text type="secondary">
            {t("console.timeline.activity.truncatedDescription")}
          </Typography.Text>
        </div>
      )}
    </div>
  );
}
