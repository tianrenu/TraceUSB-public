import { useEffect, useRef, useState } from "react";
import { Alert, Button, Space, Tag, Typography } from "antd";
import { DownloadOutlined, ReloadOutlined } from "@ant-design/icons";
import {
  ApiRequestError,
  finalReportDeliveryDownloadUrl,
  getFinalReportDelivery,
  type FinalReportDeliveryArtifact,
  type FinalReportDeliveryResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";

export type FinalReportDeliveryTrustStatus =
  | "loading"
  | "verified"
  | "not_found"
  | "stale"
  | "conflict"
  | "error";

interface FinalReportDeliveryTrustPanelProps {
  caseId: string;
  refreshToken?: number;
  compact?: boolean;
}

function resolveStatus(value: string): Exclude<FinalReportDeliveryTrustStatus, "loading" | "error" | "not_found"> {
  switch (value) {
    case "verified":
      return "verified";
    case "stale":
      return "stale";
    default:
      return "conflict";
  }
}

function artifactStatus(value: string): "verified" | "stale" | "conflict" {
  if (value === "verified" || value === "stale") return value;
  return "conflict";
}

function statusColor(status: FinalReportDeliveryTrustStatus): string {
  if (status === "verified") return "green";
  if (status === "stale") return "orange";
  if (status === "conflict" || status === "error") return "red";
  if (status === "not_found") return "gold";
  return "blue";
}

function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value < 0) return "—";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KiB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MiB`;
}

export default function FinalReportDeliveryTrustPanel({
  caseId,
  refreshToken = 0,
  compact = false
}: FinalReportDeliveryTrustPanelProps) {
  const { t } = useI18n();
  const [status, setStatus] = useState<FinalReportDeliveryTrustStatus>("loading");
  const [projection, setProjection] = useState<FinalReportDeliveryResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const requestGeneration = useRef(0);
  const previousCaseRef = useRef<string | null>(null);

  useEffect(() => {
    const requestId = ++requestGeneration.current;
    const caseChanged = previousCaseRef.current !== caseId;
    previousCaseRef.current = caseId;
    if (caseChanged) setProjection(null);
    setStatus("loading");
    setError(null);
    let cancelled = false;

    void getFinalReportDelivery(caseId)
      .then((payload) => {
        if (cancelled || requestGeneration.current !== requestId) return;
        if (payload.case_id !== caseId) {
          setProjection(null);
          setStatus("conflict");
          return;
        }
        setProjection(payload);
        setStatus(resolveStatus(payload.status));
        setError(null);
      })
      .catch((currentError: unknown) => {
        if (cancelled || requestGeneration.current !== requestId) return;
        setError(currentError);
        const statusCode = currentError instanceof ApiRequestError
          ? currentError.status
          : 0;
        if (statusCode === 404) {
          setProjection(null);
          setStatus("not_found");
        } else if (projection && !caseChanged) {
          setStatus("stale");
        } else {
          setProjection(null);
          setStatus("error");
        }
      });

    return () => {
      cancelled = true;
      requestGeneration.current += 1;
    };
  }, [caseId, refreshToken, reloadToken]);

  useEffect(() => {
    const handleReportSaved = (event: Event) => {
      const detail = (event as CustomEvent<{ caseId?: unknown }>).detail;
      if (detail?.caseId === caseId) setReloadToken((value) => value + 1);
    };
    window.addEventListener("traceusb:final-report-saved", handleReportSaved);
    return () => {
      window.removeEventListener("traceusb:final-report-saved", handleReportSaved);
    };
  }, [caseId]);

  const titleKey = {
    loading: "console.finalReportTrust.loading",
    verified: "console.finalReportTrust.verified",
    not_found: "console.finalReportTrust.notFound",
    stale: "console.finalReportTrust.stale",
    conflict: "console.finalReportTrust.conflict",
    error: "console.finalReportTrust.error"
  } as const;
  const descriptionKey = {
    loading: "console.finalReportTrust.loadingDescription",
    verified: "console.finalReportTrust.verifiedDescription",
    not_found: "console.finalReportTrust.notFoundDescription",
    stale: "console.finalReportTrust.staleDescription",
    conflict: "console.finalReportTrust.conflictDescription",
    error: "console.finalReportTrust.errorDescription"
  } as const;
  const summary = projection?.summary;
  const visibleArtifacts = compact
    ? projection?.artifacts.slice(0, 4) ?? []
    : projection?.artifacts.slice(0, 12) ?? [];

  return (
    <section
      className={`panel final-report-delivery-trust-panel is-${status}${compact ? " is-compact" : ""}`}
      aria-live="polite"
      aria-label={t("console.finalReportTrust.title")}
    >
      <div className="final-report-delivery-trust-heading">
        <div className="final-report-delivery-trust-title-block">
          <Typography.Text className="final-report-delivery-trust-eyebrow">
            {t("console.finalReportTrust.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.finalReportTrust.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("console.finalReportTrust.description")}
          </Typography.Text>
        </div>
        <Space wrap>
          <Tag color={statusColor(status)}>{t(titleKey[status])}</Tag>
          <Button
            aria-label={t("console.finalReportTrust.refresh")}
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
            : status === "stale"
              ? "warning"
              : status === "conflict" || status === "error"
                ? "error"
                : "info"
        }
        showIcon
        message={t(titleKey[status])}
        description={t(descriptionKey[status])}
      />

      {projection?.case_id === caseId && summary && status !== "error" && (
        <>
          <div className="final-report-delivery-trust-summary">
            <Tag color="blue">
              {t("console.finalReportTrust.summary", {
                total: summary.artifact_count,
                verified: summary.verified_count,
                conflict: summary.conflict_count
              })}
            </Tag>
            <Tag>
              {t("console.finalReportTrust.authority", {
                claims: projection.current_claim_authority.verified_claim_count,
                evidence: projection.current_claim_authority.evidence_ref_count
              })}
            </Tag>
            <Tag>{t("console.finalReportTrust.notApproval")}</Tag>
          </div>
          {!compact && visibleArtifacts.length > 0 && (
            <div className="final-report-delivery-trust-artifacts">
              {visibleArtifacts.map((item) => (
                <FinalReportDeliveryArtifactRow
                  key={`${item.report_id}:${item.format}:${item.audit_id}`}
                  caseId={caseId}
                  item={item}
                />
              ))}
            </div>
          )}
          {!compact && visibleArtifacts.length === 0 && (
            <Typography.Text type="secondary">
              {t("console.finalReportTrust.noArtifacts")}
            </Typography.Text>
          )}
        </>
      )}

      {status !== "loading" && (
        <Typography.Text type="secondary" className="final-report-delivery-trust-boundary">
          {t("console.finalReportTrust.boundary")}
        </Typography.Text>
      )}
      {error instanceof ApiRequestError && status === "error" && (
        <Typography.Text type="secondary">
          {t("console.finalReportTrust.errorCode", { code: error.status })}
        </Typography.Text>
      )}
    </section>
  );
}

function FinalReportDeliveryArtifactRow({
  caseId,
  item
}: {
  caseId: string;
  item: FinalReportDeliveryArtifact;
}) {
  const { t } = useI18n();
  const status = artifactStatus(item.status);
  return (
    <article className={`final-report-delivery-trust-artifact is-${status}`}>
      <div className="final-report-delivery-trust-artifact-heading">
        <Space wrap size={[4, 4]}>
          <Tag color={status === "verified" ? "green" : status === "stale" ? "orange" : "red"}>
            {t(`console.finalReportTrust.artifactStatus.${status}` as I18nKey)}
          </Tag>
          <Tag>{item.format.toUpperCase()}</Tag>
          <Tag>{item.variant}</Tag>
        </Space>
        {status === "verified" && item.can_download && (
          <Button
            type="link"
            icon={<DownloadOutlined />}
            href={finalReportDeliveryDownloadUrl(caseId, item.report_id)}
            target="_blank"
            rel="noreferrer"
          >
            {t("console.finalReportTrust.download")}
          </Button>
        )}
      </div>
      <Typography.Text code ellipsis={{ tooltip: item.rel_path }}>
        {item.rel_path}
      </Typography.Text>
      <Typography.Text type="secondary">
        {t("console.finalReportTrust.artifactMeta", {
          size: formatBytes(item.size),
          sha256: item.sha256.slice(0, 16),
          claims: item.authority.verified_claim_count,
          evidence: item.authority.evidence_ref_count
        })}
      </Typography.Text>
    </article>
  );
}
