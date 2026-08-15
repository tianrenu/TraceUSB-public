import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Empty,
  List,
  Modal,
  Space,
  Tag,
  Typography,
  message
} from "antd";
import { DownloadOutlined, ReloadOutlined } from "@ant-design/icons";
import {
  exportInvestigationHandoff,
  investigationHandoffDownloadUrl,
  listInvestigationHandoffs,
  type InvestigationHandoffDownloadArtifact,
  type InvestigationHandoffExportResponse,
  type InvestigationHandoffListItem,
  type InvestigationHandoffListResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";
import { assertCaseIdentity, CaseIdentityMismatchError } from "../security/caseFencing";
import {
  localizeHandoffAction,
  localizeHandoffReason,
  localizeHandoffReadiness
} from "../i18n/handoffPresentation";

const HANDOFF_STATUS_KEYS: Record<string, I18nKey> = {
  ready: "handoff.status.ready",
  invalid_path: "handoff.status.invalidPath",
  incomplete: "handoff.status.incomplete",
  invalid_manifest: "handoff.status.invalidManifest",
  unverified_audit: "handoff.status.unverifiedAudit",
  integrity_metadata_mismatch: "handoff.status.integrityMetadataMismatch"
};

const HANDOFF_WARNING_KEYS: Record<string, I18nKey> = {
  handoff_path_invalid: "handoff.warning.handoffPathInvalid",
  manifest_json_missing: "handoff.warning.manifestMissing",
  snapshot_json_missing: "handoff.warning.snapshotMissing",
  readme_zh_missing: "handoff.warning.readmeZhMissing",
  readme_en_missing: "handoff.warning.readmeEnMissing",
  zip_missing: "handoff.warning.zipMissing",
  manifest_json_invalid: "handoff.warning.manifestInvalid",
  audit_authority_missing: "handoff.warning.auditAuthorityMissing",
  audit_authority_ambiguous: "handoff.warning.auditAuthorityAmbiguous",
  audit_authority_invalid: "handoff.warning.auditAuthorityInvalid",
  manifest_sha256_mismatch: "handoff.warning.manifestShaMismatch",
  audit_path_mismatch: "handoff.warning.auditPathMismatch",
  handoff_integrity_verification_failed: "handoff.warning.integrityVerificationFailed"
};

interface InvestigationHandoffPanelProps {
  caseId: string;
  compact?: boolean;
  disabled?: boolean;
  disabledReason?: string;
  /** Opens the existing confirmation dialog; export still requires an explicit second click. */
  openExportRequest?: number;
  /** Notifies the owning workspace after a same-Case export is durably accepted. */
  onExported?: (caseId: string) => void;
}

function InvestigationHandoffPanel({
  caseId,
  compact = false,
  disabled = false,
  disabledReason,
  openExportRequest = 0,
  onExported
}: InvestigationHandoffPanelProps) {
  const { t } = useI18n();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportResult, setExportResult] =
    useState<InvestigationHandoffExportResponse | null>(null);
  const [history, setHistory] = useState<InvestigationHandoffListResponse | null>(
    null
  );
  const [historyLoading, setHistoryLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestGeneration = useRef(0);
  const currentCaseRef = useRef(caseId);
  const consumedOpenRequestRef = useRef(0);
  currentCaseRef.current = caseId;

  const refreshHistory = async (targetCaseId = caseId) => {
    const generation = ++requestGeneration.current;
    setHistoryLoading(true);
    try {
      const payload = await listInvestigationHandoffs(
        targetCaseId,
        compact ? 3 : 20
      );
      assertCaseIdentity(payload, targetCaseId);
      if (
        requestGeneration.current === generation &&
        currentCaseRef.current === targetCaseId
      ) {
        setHistory(payload);
        setError(null);
      }
    } catch (currentError) {
      if (
        requestGeneration.current === generation &&
        currentCaseRef.current === targetCaseId
      ) {
        setHistory(null);
        setError(
          currentError instanceof CaseIdentityMismatchError
            ? t("handoff.caseMismatch")
            : currentError instanceof Error
            ? currentError.message
            : t("handoff.historyFailed")
        );
      }
    } finally {
      if (
        requestGeneration.current === generation &&
        currentCaseRef.current === targetCaseId
      ) {
        setHistoryLoading(false);
      }
    }
  };

  useEffect(() => {
    requestGeneration.current += 1;
    setConfirmOpen(false);
    setExportResult(null);
    setHistory(null);
    setError(null);
    setExporting(false);
    consumedOpenRequestRef.current = openExportRequest;
    if (caseId.trim()) {
      void refreshHistory(caseId);
    }
  }, [caseId, compact]);

  useEffect(() => {
    if (disabled) {
      setConfirmOpen(false);
    }
  }, [disabled]);

  useEffect(() => {
    if (openExportRequest <= 0 || openExportRequest <= consumedOpenRequestRef.current) {
      return;
    }
    consumedOpenRequestRef.current = openExportRequest;
    if (disabled || !caseId.trim()) {
      return;
    }
    setConfirmOpen(true);
  }, [caseId, disabled, openExportRequest]);

  const exportHandoff = async () => {
    if (disabled || !caseId.trim()) {
      setConfirmOpen(false);
      return;
    }
    const targetCaseId = caseId;
    setConfirmOpen(false);
    setExporting(true);
    setError(null);
    try {
      const payload = assertCaseIdentity(
        await exportInvestigationHandoff(targetCaseId),
        targetCaseId
      );
      if (currentCaseRef.current !== targetCaseId) {
        return;
      }
      setExportResult(payload);
      onExported?.(targetCaseId);
      message.success(t("handoff.exported"));
      await refreshHistory(targetCaseId);
    } catch (currentError) {
      if (currentCaseRef.current === targetCaseId) {
        const detail =
          currentError instanceof CaseIdentityMismatchError
            ? t("handoff.caseMismatch")
            : currentError instanceof Error
            ? currentError.message
            : t("handoff.exportFailed");
        setExportResult(null);
        setError(detail);
        message.error(detail);
      }
    } finally {
      if (currentCaseRef.current === targetCaseId) {
        setExporting(false);
      }
    }
  };

  const visibleHistory = compact ? history?.handoffs.slice(0, 1) ?? [] : history?.handoffs ?? [];
  const exportDisabled = disabled || !caseId.trim();

  return (
    <div className={compact ? "console-rail-panel semantic-evidence" : "panel"}>
      <div className={compact ? "console-rail-panel-heading" : "panel-heading"}>
        <div>
          <Typography.Title level={5}>{t("handoff.title")}</Typography.Title>
          {compact && (
            <Typography.Text type="secondary">
              {t("handoff.compactDescription")}
            </Typography.Text>
          )}
        </div>
        <Tag color="cyan">{t("handoff.localNoLlm")}</Tag>
      </div>

      <Alert
        type="warning"
        showIcon
        className={compact ? "console-rail-alert" : "workbench-alert"}
        message={t("handoff.sensitiveTitle")}
        description={t("handoff.sensitiveDescription")}
      />

      {!compact && (
        <Alert
          type="info"
          showIcon
          className="workbench-alert"
          message={t("handoff.boundaryTitle")}
          description={t("handoff.boundaryDescription")}
        />
      )}

      {disabled && disabledReason && (
        <Alert
          type="info"
          showIcon
          className={compact ? "console-rail-alert" : "workbench-alert"}
          message={t("handoff.waitForRunTitle")}
          description={disabledReason}
        />
      )}

      {error && (
        <Alert
          type="error"
          showIcon
          className={compact ? "console-rail-alert" : "workbench-alert"}
          message={t("handoff.operationFailed")}
          description={error}
          action={
            <Button size="small" onClick={() => void refreshHistory()}>
              {t("handoff.retry")}
            </Button>
          }
        />
      )}

      <Space wrap className={compact ? "console-rail-actions" : undefined}>
        <Button
          type="primary"
          loading={exporting}
          disabled={exportDisabled}
          onClick={() => setConfirmOpen(true)}
        >
          {t("handoff.export")}
        </Button>
        <Button
          icon={<ReloadOutlined />}
          loading={historyLoading}
          disabled={!caseId.trim()}
          onClick={() => {
            setError(null);
            void refreshHistory();
          }}
        >
          {t("handoff.refresh")}
        </Button>
      </Space>

      {exportResult && (
        <HandoffResult
          result={exportResult}
          compact={compact}
        />
      )}

      <div className={compact ? "result-block" : undefined}>
        {!compact && (
          <div className="panel-heading">
            <Typography.Title level={5}>{t("handoff.history")}</Typography.Title>
            {history && (
              <Tag>
                {t("handoff.historyCount", {
                  returned: history.returned,
                  total: history.total
                })}
              </Tag>
            )}
          </div>
        )}
        {historyLoading && !history ? (
          <Typography.Text type="secondary">{t("handoff.loading")}</Typography.Text>
        ) : visibleHistory.length > 0 ? (
          <List
            size="small"
            dataSource={visibleHistory}
            renderItem={(item) => (
              <HandoffHistoryItem
                key={item.handoff_id}
                caseId={caseId}
                item={item}
                compact={compact}
              />
            )}
          />
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={t("handoff.empty")}
          />
        )}
        {!compact && history?.truncated && (
          <Typography.Text type="secondary">
            {t("handoff.historyTruncated")}
          </Typography.Text>
        )}
      </div>

      <Modal
        open={confirmOpen}
        title={t("handoff.confirmTitle")}
        okText={t("handoff.confirmAction")}
        cancelText={t("handoff.cancel")}
        confirmLoading={exporting}
        okButtonProps={{ danger: true, disabled: exportDisabled }}
        onOk={() => void exportHandoff()}
        onCancel={() => {
          if (!exporting) {
            setConfirmOpen(false);
          }
        }}
        maskClosable={!exporting}
        closable={!exporting}
      >
        <Space direction="vertical" size={12} className="full-width">
          <Alert
            type="warning"
            showIcon
            message={t("handoff.confirmSensitiveTitle")}
            description={t("handoff.confirmSensitiveDescription")}
          />
          <Typography.Text>
            {t("handoff.confirmCase")}: <code>{caseId}</code>
          </Typography.Text>
          <Typography.Text type="secondary">
            {t("handoff.confirmBoundary")}
          </Typography.Text>
        </Space>
      </Modal>
    </div>
  );
}

function HandoffResult({
  result,
  compact
}: {
  result: InvestigationHandoffExportResponse;
  compact: boolean;
}) {
  const { t } = useI18n();
  return (
    <Alert
      type="success"
      showIcon
      className={compact ? "console-rail-alert result-block" : "workbench-alert result-block"}
      message={t("handoff.exported")}
      description={
        <Space direction="vertical" size={4} className="full-width">
          <Space wrap>
            <Tag color="cyan">{result.handoff_id}</Tag>
            <Tag>{formatBytes(result.zip_size)}</Tag>
            <Tag>
              {t("handoff.fileCount", {
                count: result.case_archive.file_count
              })}
            </Tag>
          </Space>
          <Typography.Text copyable className="path-text">
            {result.zip_rel_path}
          </Typography.Text>
          {!compact && (
            <Typography.Text copyable className="path-text">
              {t("handoff.sha256", { hash: result.zip_sha256 })}
            </Typography.Text>
          )}
        </Space>
      }
    />
  );
}

function HandoffHistoryItem({
  caseId,
  item,
  compact
}: {
  caseId: string;
  item: InvestigationHandoffListItem;
  compact: boolean;
}) {
  const { t } = useI18n();
  const readiness = item.continuation_readiness;
  const readinessStatus = readiness?.status ??
    (item.status === "ready" ? "review_required" : "unavailable");
  const downloadable = item.status === "ready" && readinessStatus !== "unavailable";
  const localizedReadiness = localizeHandoffReadiness(t, readinessStatus);
  const localizedStatus = t(
    HANDOFF_STATUS_KEYS[item.status] ?? "handoff.status.unknown",
    { status: item.status }
  );
  const localizedWarnings = item.warnings.map((warning) =>
    t(HANDOFF_WARNING_KEYS[warning] ?? "handoff.warning.unknown", {
      code: warning
    })
  );
  const downloadHref = (artifact: InvestigationHandoffDownloadArtifact) =>
    investigationHandoffDownloadUrl(caseId, item.handoff_id, artifact);
  return (
    <List.Item>
      <Space direction="vertical" size={5} className="full-width">
        <Space wrap>
          <Tag color="cyan">{item.handoff_id}</Tag>
          <Tag color={item.status === "ready" ? "green" : "orange"}>
            {t("handoff.status", { status: localizedStatus })}
          </Tag>
          <Tag color={
            readinessStatus === "ready"
              ? "green"
              : readinessStatus === "review_required"
                ? "orange"
                : "red"
          }>
            {t("handoff.readiness", { status: localizedReadiness })}
          </Tag>
          {item.created_at && <Tag>{item.created_at}</Tag>}
          <Tag>{formatBytes(item.zip_size)}</Tag>
        </Space>
        {!compact && (
          <>
            <Typography.Text copyable className="path-text">
              {item.zip_rel_path}
            </Typography.Text>
            <Typography.Text copyable className="path-text">
              {t("handoff.sha256", {
                hash: item.zip_sha256 || t("handoff.missing")
              })}
            </Typography.Text>
            <Typography.Text type="secondary">
              {t("handoff.snapshotCounts", {
                evidence: item.open_snapshot_summary.evidence_count ?? 0,
                tasks: item.open_snapshot_summary.task_count ?? 0,
                commands: item.open_snapshot_summary.command_count ?? 0,
                claims: item.open_snapshot_summary.verified_claim_count ?? 0
              })}
            </Typography.Text>
          </>
        )}
        {localizedWarnings.length > 0 && (
          <Alert
            type="warning"
            showIcon
            message={t("handoff.validationWarningTitle")}
            description={
              <ul className="handoff-warning-list">
                {localizedWarnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            }
          />
        )}
        {readiness && readiness.reason_codes.length > 0 && (
          <Alert
            type={readinessStatus === "unavailable" ? "error" : "warning"}
            showIcon
            message={t("handoff.readiness.title")}
            description={
              <Space direction="vertical" size={4} className="full-width">
                <ul className="handoff-warning-list">
                  {readiness.reason_codes.map((reason) => (
                    <li key={reason}>
                      {localizeHandoffReason(t, reason)}
                    </li>
                  ))}
                </ul>
                {readiness.next_actions.length > 0 && (
                  <Typography.Text type="secondary">
                    {t("handoff.readiness.nextActions", {
                      actions: readiness.next_actions
                        .map((action) =>
                          localizeHandoffAction(t, action)
                        )
                        .join("；")
                    })}
                  </Typography.Text>
                )}
              </Space>
            }
          />
        )}
        {readiness && !compact && (readiness.claim_refs.length > 0 || readiness.evidence_refs.length > 0) && (
          <Typography.Text type="secondary">
            {t("handoff.readiness.refs", {
              claims: readiness.claim_refs.join(", ") || t("handoff.missing"),
              evidence: readiness.evidence_refs.join(", ") || t("handoff.missing")
            })}
          </Typography.Text>
        )}
        <Space wrap>
          <Button
            type="primary"
            icon={<DownloadOutlined />}
            disabled={!downloadable}
            href={downloadHref("zip")}
            target="_blank"
          >
            {t("handoff.downloadZip")}
          </Button>
          {!compact && (
            <>
              <Button
                disabled={!downloadable}
                href={downloadHref("snapshot_json")}
                target="_blank"
              >
                {t("handoff.downloadSnapshot")}
              </Button>
              <Button
                disabled={!downloadable}
                href={downloadHref("readme_zh")}
                target="_blank"
              >
                {t("handoff.downloadReadmeZh")}
              </Button>
              <Button
                disabled={!downloadable}
                href={downloadHref("readme_en")}
                target="_blank"
              >
                {t("handoff.downloadReadmeEn")}
              </Button>
              <Button
                disabled={!downloadable}
                href={downloadHref("manifest_json")}
                target="_blank"
              >
                {t("handoff.downloadManifest")}
              </Button>
            </>
          )}
        </Space>
      </Space>
    </List.Item>
  );
}

function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value <= 0) {
    return "0 B";
  }
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let size = value;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  return `${size >= 10 || index === 0 ? size.toFixed(0) : size.toFixed(1)} ${units[index]}`;
}

export default InvestigationHandoffPanel;
