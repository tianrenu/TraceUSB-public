import { useEffect, useRef, useState } from "react";
import { Alert, Button, Space, Tag, Typography } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import {
  ApiRequestError,
  getInvestigationReviewConsumer,
  type InvestigationReviewConsumerResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import { assertCaseIdentity, CaseIdentityMismatchError } from "../security/caseFencing";

export type ReviewDeliveryTrustStatus =
  | "loading"
  | "verified"
  | "not_found"
  | "conflict"
  | "error"
  | "stale";

interface ReviewDeliveryTrustPanelProps {
  caseId: string;
  refreshToken?: number;
}

function errorCode(error: unknown): string | null {
  if (!(error instanceof ApiRequestError)) {
    return null;
  }
  const detail = error.detail;
  if (detail && typeof detail === "object" && "code" in detail) {
    const code = (detail as { code?: unknown }).code;
    return typeof code === "string" ? code : null;
  }
  return null;
}

function statusColor(status: ReviewDeliveryTrustStatus): string {
  if (status === "verified") return "green";
  if (status === "conflict" || status === "error") return "red";
  if (status === "stale") return "orange";
  if (status === "not_found") return "gold";
  return "blue";
}

export default function ReviewDeliveryTrustPanel({
  caseId,
  refreshToken = 0
}: ReviewDeliveryTrustPanelProps) {
  const { t } = useI18n();
  const [status, setStatus] = useState<ReviewDeliveryTrustStatus>("loading");
  const [projection, setProjection] =
    useState<InvestigationReviewConsumerResponse | null>(null);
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

    void getInvestigationReviewConsumer(caseId)
      .then((payload) => {
        if (cancelled || requestGeneration.current !== requestId) return;
        try {
          assertCaseIdentity(payload, caseId);
        } catch (currentError) {
          if (currentError instanceof CaseIdentityMismatchError) {
            setProjection(null);
            setError(new Error(t("report.delivery.authorityMismatch")));
            setStatus("conflict");
            return;
          }
          throw currentError;
        }
        setProjection(payload);
        setStatus("verified");
        setError(null);
      })
      .catch((currentError: unknown) => {
        if (cancelled || requestGeneration.current !== requestId) return;
        const statusCode = currentError instanceof ApiRequestError
          ? currentError.status
          : 0;
        setError(currentError);
        if (statusCode === 404) {
          setProjection(null);
          setStatus("not_found");
        } else if (statusCode === 409) {
          setProjection(null);
          setStatus("conflict");
        } else if (projection && !caseChanged) {
          setStatus("stale");
        } else {
          setStatus("error");
        }
      });

    return () => {
      cancelled = true;
      requestGeneration.current += 1;
    };
  }, [caseId, refreshToken, reloadToken]);

  useEffect(() => {
    const handleReviewSaved = (event: Event) => {
      const detail = (event as CustomEvent<{ caseId?: unknown }>).detail;
      if (detail?.caseId === caseId) {
        setReloadToken((value) => value + 1);
      }
    };
    window.addEventListener("traceusb:review-saved", handleReviewSaved);
    return () => {
      window.removeEventListener("traceusb:review-saved", handleReviewSaved);
    };
  }, [caseId]);

  const statusTitle = {
    loading: "console.reviewTrust.loading",
    verified: "console.reviewTrust.verified",
    not_found: "console.reviewTrust.notFound",
    conflict: "console.reviewTrust.conflict",
    error: "console.reviewTrust.error",
    stale: "console.reviewTrust.stale"
  } as const;

  const statusDescription = {
    loading: "console.reviewTrust.loadingDescription",
    verified: "console.reviewTrust.verifiedDescription",
    not_found: "console.reviewTrust.notFoundDescription",
    conflict: "console.reviewTrust.conflictDescription",
    error: "console.reviewTrust.errorDescription",
    stale: "console.reviewTrust.staleDescription"
  } as const;

  const summary = projection?.summary;
  return (
    <section
      className={`panel review-delivery-trust-panel is-${status}`}
      aria-live="polite"
      aria-label={t("console.reviewTrust.title")}
    >
      <div className="review-delivery-trust-heading">
        <div className="review-delivery-trust-title-block">
          <Typography.Text className="review-delivery-trust-eyebrow">
            {t("console.reviewTrust.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.reviewTrust.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("console.reviewTrust.description")}
          </Typography.Text>
        </div>
        <Space wrap>
          <Tag color={statusColor(status)}>{t(statusTitle[status])}</Tag>
          <Button
            aria-label={t("console.reviewTrust.refresh")}
            icon={<ReloadOutlined />}
            loading={status === "loading"}
            onClick={() => setReloadToken((value) => value + 1)}
          />
        </Space>
      </div>

      <Alert
        type={
          status === "verified"
            ? "success"
            : status === "conflict" || status === "error"
              ? "error"
              : status === "stale"
                ? "warning"
                : "info"
        }
        showIcon
        message={t(statusTitle[status])}
        description={t(statusDescription[status])}
      />

      {status === "verified" && projection && summary && (
        <>
          <div className="review-delivery-trust-authority">
            <Space wrap size={[6, 6]}>
              <Tag color="green">{t("console.reviewTrust.advisoryTag")}</Tag>
              <Tag color="blue">{t("console.reviewTrust.confirmedFactTag")}</Tag>
              <Tag>{projection.review_id}</Tag>
            </Space>
            <Typography.Text type="secondary">
              {t("console.reviewTrust.authority", {
                claims: projection.claim_authority.verified_claim_count,
                evidence: projection.claim_authority.evidence_ids.length
              })}
            </Typography.Text>
          </div>
          <div className="review-delivery-trust-metrics">
            <TrustMetric
              label={t("console.reviewTrust.metric.confirmed", {
                count: summary.confirmed_fact_count
              })}
            />
            <TrustMetric
              label={t("console.reviewTrust.metric.findings", {
                count: summary.finding_count
              })}
            />
            <TrustMetric
              label={t("console.reviewTrust.metric.evidence", {
                count: summary.evidence_ref_count
              })}
            />
            <TrustMetric
              label={t("console.reviewTrust.metric.artifacts", {
                count: summary.artifact_ref_count
              })}
            />
          </div>
          <div className="review-delivery-trust-artifacts">
            <Typography.Text strong>
              {t("console.reviewTrust.artifacts")}
            </Typography.Text>
            {projection.artifact_refs.length > 0 ? (
              <div className="review-delivery-trust-artifact-list">
                {projection.artifact_refs.slice(0, 8).map((artifact) => (
                  <div
                    className="review-delivery-trust-artifact"
                    key={`${artifact.rel_path}:${artifact.sha256}`}
                  >
                    <div className="review-delivery-trust-artifact-heading">
                      <Typography.Text code ellipsis={{ tooltip: artifact.rel_path }}>
                        {artifact.rel_path}
                      </Typography.Text>
                      <Tag>{artifact.category}</Tag>
                    </div>
                    <Typography.Text type="secondary">
                      {t("console.reviewTrust.artifactMeta", {
                        size: artifact.size,
                        sha256: artifact.sha256.slice(0, 16)
                      })}
                    </Typography.Text>
                    <Space wrap size={[4, 4]}>
                      {artifact.evidence_ids.slice(0, 4).map((evidenceId) => (
                        <Tag key={evidenceId}>{evidenceId}</Tag>
                      ))}
                    </Space>
                  </div>
                ))}
              </div>
            ) : (
              <Typography.Text type="secondary">
                {t("console.reviewTrust.noArtifacts")}
              </Typography.Text>
            )}
            {projection.artifact_refs.length > 8 && (
              <Typography.Text type="secondary">
                {t("console.reviewTrust.artifactMore", {
                  count: projection.artifact_refs.length - 8
                })}
              </Typography.Text>
            )}
          </div>
        </>
      )}

      {status === "stale" && projection && (
        <Typography.Text type="secondary">
          {t("console.reviewTrust.staleProjection", {
            reviewId: projection.review_id
          })}
        </Typography.Text>
      )}

      {status !== "loading" && (
        <Typography.Text type="secondary" className="review-delivery-trust-boundary">
          {t("console.reviewTrust.boundary")}
        </Typography.Text>
      )}
      {error instanceof ApiRequestError && status === "error" && (
        <Typography.Text type="secondary">
          {t("console.reviewTrust.errorCode", {
            code: errorCode(error) ?? "request_failed"
          })}
        </Typography.Text>
      )}
    </section>
  );
}

function TrustMetric({ label }: { label: string }) {
  return <div className="review-delivery-trust-metric">{label}</div>;
}
