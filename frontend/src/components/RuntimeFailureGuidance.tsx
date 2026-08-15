import { Alert, Space, Tag, Typography } from "antd";
import type { AgentFailureGuidance } from "../api/client";
import { useI18n } from "../i18n/I18nContext";

interface RuntimeFailureGuidanceProps {
  guidance: AgentFailureGuidance;
  compact?: boolean;
}

const FAILURE_GUIDANCE_SCHEMA_VERSION = "traceusb.agent_run_failure_guidance.v1";

function nextActionKey(action: string):
  | "console.failureGuidance.next.reviewUnknown"
  | "console.failureGuidance.next.reviewRuntime"
  | "console.failureGuidance.next.startNewTurn" {
  if (action === "review_unknown_outcome") {
    return "console.failureGuidance.next.reviewUnknown";
  }
  if (action === "start_new_turn_after_review") {
    return "console.failureGuidance.next.startNewTurn";
  }
  return "console.failureGuidance.next.reviewRuntime";
}

export default function RuntimeFailureGuidance({
  guidance,
  compact = false
}: RuntimeFailureGuidanceProps) {
  const { t } = useI18n();
  const unknownOutcome = guidance.outcome_unknown_tool_call_count > 0;
  const title = unknownOutcome
    ? t("console.failureGuidance.outcomeUnknownTitle")
    : t("console.failureGuidance.noVerifiedResultTitle");
  const description = unknownOutcome
    ? t("console.failureGuidance.outcomeUnknownDescription")
    : t("console.failureGuidance.noVerifiedResultDescription");

  return (
    <Alert
      type="warning"
      showIcon
      className={`console-runtime-failure-guidance ${compact ? "is-compact" : ""}`}
      message={
        <Space wrap size={6}>
          <span>{title}</span>
              <Tag
                color="orange"
                data-automatic-retry={guidance.automatic_retry ? "true" : "false"}
              >
                {t("console.failureGuidance.noAutomaticRetry")}
              </Tag>
        </Space>
      }
      description={
        <Space direction="vertical" size={6} className="full-width">
          <Typography.Text>{description}</Typography.Text>
          <Typography.Text strong>
            {t(nextActionKey(guidance.operator_next_action))}
          </Typography.Text>
          <details className="console-runtime-failure-guidance-details">
            <summary>{t("console.failureGuidance.details")}</summary>
            <Space wrap size={6}>
              <Tag>{guidance.schema_version || FAILURE_GUIDANCE_SCHEMA_VERSION}</Tag>
              <Tag>{t("console.failureGuidance.code")}: {guidance.code}</Tag>
              <Tag>{t("console.failureGuidance.category")}: {guidance.category}</Tag>
              <Tag>{t("console.failureGuidance.phase")}: {guidance.phase}</Tag>
              <Tag>
                {t("console.failureGuidance.counts", {
                  total: guidance.durable_tool_call_count,
                  completed: guidance.completed_tool_call_count,
                  unknown: guidance.outcome_unknown_tool_call_count,
                  failed: guidance.failed_tool_call_count
                })}
              </Tag>
            </Space>
          </details>
        </Space>
      }
    />
  );
}
