import { useEffect, useRef, useState } from "react";
import { Alert, Button, Space, Tag, Typography } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import {
  getCaseResponseGuidance,
  type ResponseGuidanceResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";
import { assertCaseIdentity, CaseIdentityMismatchError } from "../security/caseFencing";

type ResponseGuidancePanelStatus =
  | "loading"
  | "ready"
  | "review_required"
  | "degraded"
  | "error"
  | "stale";

const ACTION_PRESENTATION: Record<string, { title: I18nKey; summary: I18nKey }> = {
  preserve_and_contain_review: {
    title: "console.responseGuidance.action.preserveAndContainReview.title",
    summary: "console.responseGuidance.action.preserveAndContainReview.summary"
  },
  close_attribution_evidence_gap: {
    title: "console.responseGuidance.action.closeAttributionEvidenceGap.title",
    summary: "console.responseGuidance.action.closeAttributionEvidenceGap.summary"
  },
  document_exclusion_and_monitor: {
    title: "console.responseGuidance.action.documentExclusionAndMonitor.title",
    summary: "console.responseGuidance.action.documentExclusionAndMonitor.summary"
  },
  remediation_review: {
    title: "console.responseGuidance.action.remediationReview.title",
    summary: "console.responseGuidance.action.remediationReview.summary"
  },
  collect_confirmatory_evidence: {
    title: "console.responseGuidance.action.collectConfirmatoryEvidence.title",
    summary: "console.responseGuidance.action.collectConfirmatoryEvidence.summary"
  },
  retain_negative_observation_scope: {
    title: "console.responseGuidance.action.retainNegativeObservationScope.title",
    summary: "console.responseGuidance.action.retainNegativeObservationScope.summary"
  },
  retain_control_validation: {
    title: "console.responseGuidance.action.retainControlValidation.title",
    summary: "console.responseGuidance.action.retainControlValidation.summary"
  },
  remediate_control_gap: {
    title: "console.responseGuidance.action.remediateControlGap.title",
    summary: "console.responseGuidance.action.remediateControlGap.summary"
  },
  repeat_control_validation: {
    title: "console.responseGuidance.action.repeatControlValidation.title",
    summary: "console.responseGuidance.action.repeatControlValidation.summary"
  }
};

const PRIORITY_PRESENTATION: Record<string, I18nKey> = {
  high: "console.responseGuidance.priority.high",
  normal: "console.responseGuidance.priority.normal",
  low: "console.responseGuidance.priority.low"
};

const PRECONDITION_PRESENTATION: Record<string, I18nKey> = {
  "Human authorization and host-impact review are required.":
    "console.responseGuidance.precondition.authorization",
  "Do not treat the attribution as confirmed until the listed limitations are addressed.":
    "console.responseGuidance.precondition.attributionGap",
  "Retain the Evidence references and the exclusion rationale.":
    "console.responseGuidance.precondition.exclusion",
  "Any isolation, blocking, termination or cleanup requires a separate human decision.":
    "console.responseGuidance.precondition.hostStateDecision",
  "Use the existing Evidence and operator workflow; do not infer a command from this item.":
    "console.responseGuidance.precondition.noCommandInference",
  "A no-hit observation does not prove historical absence or host safety.":
    "console.responseGuidance.precondition.negativeObservation",
  "Effectiveness is limited to the stated test window and coverage.":
    "console.responseGuidance.precondition.testWindow",
  "Any configuration change requires operator authorization and a rollback plan.":
    "console.responseGuidance.precondition.rollbackPlan",
  "Do not label the control effective or ineffective without a bounded result.":
    "console.responseGuidance.precondition.boundedResult"
};

const REVIEW_REASON_PRESENTATION: Record<string, I18nKey> = {
  cross_case_or_invalid_authority:
    "console.responseGuidance.reason.crossCaseOrInvalidAuthority",
  unconfirmed_or_non_semantic:
    "console.responseGuidance.reason.unconfirmedOrNonSemantic",
  invalid_finding_authority: "console.responseGuidance.reason.invalidFindingAuthority",
  unsupported_semantics: "console.responseGuidance.reason.unsupportedSemantics"
};

function resolveGuidanceStatus(value: string): ResponseGuidancePanelStatus {
  switch (value) {
    case "ready":
    case "review_required":
    case "degraded":
      return value;
    default:
      return "degraded";
  }
}

export default function ResponseGuidancePanel({
  caseId,
  refreshToken = 0
}: {
  caseId: string;
  refreshToken?: number;
}) {
  const { t } = useI18n();
  const [status, setStatus] = useState<ResponseGuidancePanelStatus>("loading");
  const [projection, setProjection] = useState<ResponseGuidanceResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const requestGeneration = useRef(0);
  const previousCaseRef = useRef<string | null>(null);

  useEffect(() => {
    const requestId = ++requestGeneration.current;
    const caseChanged = previousCaseRef.current !== caseId;
    previousCaseRef.current = caseId;
    if (caseChanged) {
      setProjection(null);
    }
    setStatus("loading");
    setError(null);
    let cancelled = false;

    void getCaseResponseGuidance(caseId)
      .then((payload) => {
        if (cancelled || requestGeneration.current !== requestId) return;
        try {
          assertCaseIdentity(payload, caseId);
        } catch (currentError) {
          if (currentError instanceof CaseIdentityMismatchError) {
            setProjection(null);
            setError(new Error(t("report.delivery.authorityMismatch")));
            setStatus("error");
            return;
          }
          throw currentError;
        }
        setProjection(payload);
        setStatus(resolveGuidanceStatus(payload.status));
        setError(null);
      })
      .catch((currentError: unknown) => {
        if (cancelled || requestGeneration.current !== requestId) return;
        setError(currentError);
        setStatus(projection && !caseChanged ? "stale" : "error");
      });

    return () => {
      cancelled = true;
      requestGeneration.current += 1;
    };
  }, [caseId, refreshToken, reloadToken]);

  const titleKey = {
    loading: "console.responseGuidance.loading",
    ready: "console.responseGuidance.ready",
    review_required: "console.responseGuidance.reviewRequired",
    degraded: "console.responseGuidance.degraded",
    error: "console.responseGuidance.error",
    stale: "console.responseGuidance.stale"
  } as const;
  const descriptionKey = {
    loading: "console.responseGuidance.loadingDescription",
    ready: "console.responseGuidance.readyDescription",
    review_required: "console.responseGuidance.reviewRequiredDescription",
    degraded: "console.responseGuidance.degradedDescription",
    error: "console.responseGuidance.errorDescription",
    stale: "console.responseGuidance.staleDescription"
  } as const;
  const statusColor =
    status === "ready"
      ? "green"
      : status === "review_required"
        ? "gold"
        : status === "degraded" || status === "stale"
          ? "orange"
          : status === "error"
            ? "red"
            : "blue";
  const summary = projection?.summary;

  return (
    <section
      className={`panel response-guidance-panel is-${status}`}
      aria-live="polite"
      aria-label={t("console.responseGuidance.title")}
    >
      <div className="response-guidance-heading">
        <div className="response-guidance-title-block">
          <Typography.Text className="response-guidance-eyebrow">
            {t("console.responseGuidance.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.responseGuidance.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("console.responseGuidance.description")}
          </Typography.Text>
        </div>
        <Space wrap>
          <Tag color={statusColor}>{t(titleKey[status])}</Tag>
          <Button
            aria-label={t("console.responseGuidance.refresh")}
            icon={<ReloadOutlined />}
            loading={status === "loading"}
            onClick={() => setReloadToken((value) => value + 1)}
          />
        </Space>
      </div>

      <Alert
        type={
          status === "ready"
            ? "success"
            : status === "review_required" || status === "stale"
              ? "warning"
              : status === "degraded" || status === "error"
                ? "error"
                : "info"
        }
        showIcon
        message={t(titleKey[status])}
        description={t(descriptionKey[status])}
      />

      {projection?.case_id === caseId &&
        summary &&
        status !== "error" &&
        status !== "stale" && (
        <>
          <div className="response-guidance-summary">
            <Tag color="blue">
              {t("console.responseGuidance.summary", {
                guidance: summary.guidance_count,
                manual: summary.manual_review_count
              })}
            </Tag>
            <Tag>{t("console.responseGuidance.notExecuted")}</Tag>
            <Tag color="cyan">{t("console.responseGuidance.operatorDecision")}</Tag>
          </div>
          {projection.guidance.length > 0 ? (
            <div className="response-guidance-list">
              {projection.guidance.slice(0, 8).map((item) => (
                <article className="response-guidance-card" key={item.guidance_id}>
                  <div className="response-guidance-card-heading">
                    <div>
                      <Typography.Text strong>
                        {t(
                          ACTION_PRESENTATION[item.action_code]?.title ??
                            "console.responseGuidance.unknownAction"
                        )}
                      </Typography.Text>
                    </div>
                    <Tag color={item.priority === "high" ? "red" : "blue"}>
                      {t(
                        PRIORITY_PRESENTATION[item.priority] ??
                          "console.responseGuidance.priority.unknown"
                      )}
                    </Tag>
                  </div>
                  <Typography.Paragraph className="response-guidance-summary-text">
                    {t(
                      ACTION_PRESENTATION[item.action_code]?.summary ??
                        "console.responseGuidance.unknownActionSummary"
                    )}
                  </Typography.Paragraph>
                  <Typography.Text type="secondary">
                    {t("console.responseGuidance.basis", {
                      claimId: item.claim_id,
                      evidence: item.evidence_ids.join(", ")
                    })}
                  </Typography.Text>
                  <Typography.Text type="secondary">
                    {t("console.responseGuidance.coverage", {
                      targets: item.coverage.targets.join(", "),
                      limitations: item.coverage.known_limitations.join("; ")
                    })}
                  </Typography.Text>
                  <Space wrap size={[4, 4]}>
                    <Tag>{t("console.responseGuidance.advisoryTag")}</Tag>
                    <Tag>{t("console.responseGuidance.confirmedFactTag")}</Tag>
                    {item.preconditions.slice(0, 2).map((precondition) => (
                      <Tag key={precondition}>
                        {t(
                          PRECONDITION_PRESENTATION[precondition] ??
                            "console.responseGuidance.unknownPrecondition"
                        )}
                      </Tag>
                    ))}
                  </Space>
                </article>
              ))}
            </div>
          ) : (
            <Typography.Text type="secondary">
              {t("console.responseGuidance.empty")}
            </Typography.Text>
          )}
          {projection.manual_review.length > 0 && (
            <div className="response-guidance-manual-review">
              <Typography.Text strong>
                {t("console.responseGuidance.manualReview")}
              </Typography.Text>
              {projection.manual_review.slice(0, 8).map((item) => (
                <Typography.Text type="secondary" key={item.claim_id}>
                  {t("console.responseGuidance.manualReviewItem", {
                    claimId: item.claim_id,
                    reason: t(
                      REVIEW_REASON_PRESENTATION[item.reason_code] ??
                        "console.responseGuidance.unknownReason"
                    )
                  })}
                </Typography.Text>
              ))}
            </div>
          )}
        </>
      )}

      {status !== "loading" && (
        <Typography.Text type="secondary" className="response-guidance-boundary">
          {t("console.responseGuidance.boundary")}
        </Typography.Text>
      )}
      {Boolean(error) && status === "error" && (
        <Typography.Text type="secondary">
          {t("console.responseGuidance.errorDetail")}
        </Typography.Text>
      )}
    </section>
  );
}
