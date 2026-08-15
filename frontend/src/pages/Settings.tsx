import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Descriptions,
  Result,
  Select,
  Skeleton,
  Space,
  Tag,
  Typography,
  Upload,
  message
} from "antd";
import { DownloadOutlined, ReloadOutlined, SaveOutlined, UploadOutlined } from "@ant-design/icons";
import type { UploadFile as AntUploadFile } from "antd/es/upload/interface";
import {
  ApiRequestError,
  getSystemReadiness,
  getSettings,
  restoreCaseArchive,
  restoreInvestigationHandoff,
  saveAuditLogExport,
  setActiveCase,
  type CaseArchiveRestoreResponse,
  type InvestigationHandoffRestoreResponse,
  type RuntimeSettings,
  type SystemReadinessResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import {
  localizedReadinessCheckLabel,
  localizedReadinessGuidanceAction,
  localizedReadinessGuidanceTitle
} from "../i18n/readinessPresentation";
import { localizedRuntimeSettingsWarning } from "../i18n/runtimeSettingsPresentation";
import { useCaseContext } from "../state/CaseContext";

function Settings() {
  const { caseId, setCaseId, refreshRuntimeSettings } = useCaseContext();
  const { t } = useI18n();
  const [settings, setSettings] = useState<RuntimeSettings | null>(null);
  const [selectedCaseId, setSelectedCaseId] = useState(caseId);
  const [loading, setLoading] = useState(true);
  const [readiness, setReadiness] = useState<SystemReadinessResponse | null>(null);
  const [readinessLoading, setReadinessLoading] = useState(true);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [auditExporting, setAuditExporting] = useState(false);
  const [auditExportRelPaths, setAuditExportRelPaths] = useState<{
    json: string;
    markdown: string;
  } | null>(null);
  const [selectedArchiveFile, setSelectedArchiveFile] = useState<File | null>(null);
  const [caseArchiveRestoring, setCaseArchiveRestoring] = useState(false);
  const [caseArchiveRestoreResult, setCaseArchiveRestoreResult] =
    useState<CaseArchiveRestoreResponse | null>(null);
  const [selectedHandoffFile, setSelectedHandoffFile] = useState<File | null>(null);
  const [handoffRestoring, setHandoffRestoring] = useState(false);
  const [handoffRestoreResult, setHandoffRestoreResult] =
    useState<InvestigationHandoffRestoreResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const settingsMountedRef = useRef(false);
  const settingsRequestRef = useRef(0);
  const readinessRequestRef = useRef(0);
  const settingsSaveRequestRef = useRef(0);
  const settingsAuditExportRequestRef = useRef(0);

  const applySettingsPayload = (payload: RuntimeSettings) => {
    setSettings(payload);
    setSelectedCaseId(payload.active_case_id || caseId || "");
  };

  const loadSettings = async () => {
    const requestId = ++settingsRequestRef.current;
    setLoading(true);
    setError(null);
    try {
      const payload = await getSettings();
      if (!settingsMountedRef.current || requestId !== settingsRequestRef.current) {
        return;
      }
      applySettingsPayload(payload);
    } catch (currentError) {
      if (!settingsMountedRef.current || requestId !== settingsRequestRef.current) {
        return;
      }
      setError(
        currentError instanceof Error
          ? currentError.message
          : t("settings.requestFailed")
      );
    } finally {
      if (!settingsMountedRef.current || requestId !== settingsRequestRef.current) {
        return;
      }
      setLoading(false);
    }
  };

  const loadReadiness = async () => {
    const requestId = ++readinessRequestRef.current;
    setReadinessLoading(true);
    setReadinessError(null);
    try {
      const payload = await getSystemReadiness();
      if (!settingsMountedRef.current || requestId !== readinessRequestRef.current) {
        return;
      }
      setReadiness(payload);
    } catch (currentError) {
      if (!settingsMountedRef.current || requestId !== readinessRequestRef.current) {
        return;
      }
      setReadinessError(
        currentError instanceof Error
          ? currentError.message
          : t("settings.readinessRequestFailed")
      );
    } finally {
      if (settingsMountedRef.current && requestId === readinessRequestRef.current) {
        setReadinessLoading(false);
      }
    }
  };

  const saveActiveCase = async () => {
    if (!selectedCaseAvailable) {
      return;
    }
    const requestId = ++settingsRequestRef.current;
    const saveRequestId = ++settingsSaveRequestRef.current;
    setSaving(true);
    try {
      const payload = await setActiveCase(selectedCaseId);
      if (!settingsMountedRef.current || requestId !== settingsRequestRef.current) {
        return;
      }
      applySettingsPayload(payload);
      setAuditExportRelPaths(null);
      if (payload.active_case_id) {
        setCaseId(payload.active_case_id);
      }
      await refreshRuntimeSettings();
      if (!settingsMountedRef.current || requestId !== settingsRequestRef.current) {
        return;
      }
      message.success(t("settings.activeCaseSaved"));
    } catch (currentError) {
      if (!settingsMountedRef.current || requestId !== settingsRequestRef.current) {
        return;
      }
      message.error(
        currentError instanceof Error
          ? currentError.message
          : t("settings.activeCaseSaveFailed")
      );
    } finally {
      if (
        settingsMountedRef.current &&
        saveRequestId === settingsSaveRequestRef.current
      ) {
        setSaving(false);
      }
    }
  };

  const exportAuditLog = async () => {
    if (!auditExportCaseAvailable) {
      return;
    }
    const exportRequestId = ++settingsAuditExportRequestRef.current;
    setAuditExporting(true);
    setAuditExportRelPaths(null);
    try {
      const payload = await saveAuditLogExport(auditExportCaseId);
      if (
        !settingsMountedRef.current ||
        exportRequestId !== settingsAuditExportRequestRef.current
      ) {
        return;
      }
      setAuditExportRelPaths({
        json: payload.json_rel_path,
        markdown: payload.md_rel_path
      });
      message.success(t("settings.auditExportSuccess", { count: payload.count }));
    } catch (currentError) {
      if (
        !settingsMountedRef.current ||
        exportRequestId !== settingsAuditExportRequestRef.current
      ) {
        return;
      }
      message.error(
        currentError instanceof Error
          ? currentError.message
          : t("settings.auditExportFailed")
      );
    } finally {
      if (
        settingsMountedRef.current &&
        exportRequestId === settingsAuditExportRequestRef.current
      ) {
        setAuditExporting(false);
      }
    }
  };

  const restoreArchive = async () => {
    if (!selectedArchiveFile) {
      message.warning(t("settings.archiveRequired"));
      return;
    }
    setCaseArchiveRestoring(true);
    setCaseArchiveRestoreResult(null);
    try {
      const payload = await restoreCaseArchive(selectedArchiveFile);
      setCaseArchiveRestoreResult(payload);
      setSelectedArchiveFile(null);
      await loadSettings();
      await refreshRuntimeSettings();
      message.success(t("settings.archiveRestoredSelectCase"));
    } catch (currentError) {
      message.error(
        currentError instanceof Error
          ? currentError.message
          : t("settings.archiveRestoreFailed")
      );
    } finally {
      setCaseArchiveRestoring(false);
    }
  };

  const restoreHandoff = async () => {
    if (!selectedHandoffFile) {
      message.warning(t("settings.handoffRequired"));
      return;
    }
    setHandoffRestoring(true);
    setHandoffRestoreResult(null);
    try {
      const payload = await restoreInvestigationHandoff(selectedHandoffFile);
      setHandoffRestoreResult(payload);
      setSelectedHandoffFile(null);
      await loadSettings();
      await refreshRuntimeSettings();
      message.success(t("settings.handoffRestoredSelectCase"));
    } catch (currentError) {
      if (currentError instanceof ApiRequestError && currentError.status === 409) {
        message.error(t("settings.handoffRestoreConflict"));
      } else if (
        currentError instanceof ApiRequestError &&
        currentError.status === 400
      ) {
        message.error(t("settings.handoffRestoreInvalid"));
      } else {
        message.error(t("settings.handoffRestoreFailed"));
      }
    } finally {
      setHandoffRestoring(false);
    }
  };

  useEffect(() => {
    settingsMountedRef.current = true;
    void loadSettings();
    void loadReadiness();
    return () => {
      settingsMountedRef.current = false;
      settingsRequestRef.current += 1;
      readinessRequestRef.current += 1;
    };
  }, []);

  const activeCaseMissing =
    settings !== null &&
    settings.active_case_id !== null &&
    !settings.available_cases.some((item) => item.case_id === settings.active_case_id);
  const selectedCaseAvailable =
    settings !== null &&
    settings.available_cases.some((item) => item.case_id === selectedCaseId);
  const auditExportCaseId = settings?.active_case_id || caseId;
  const auditExportCaseAvailable =
    settings !== null &&
    settings.available_cases.some((item) => item.case_id === auditExportCaseId);
  const casesRoot = settings?.cases_root_abs ?? settings?.default_cases_root_abs ?? "";

  return (
    <section className="page-section" id="settings">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>{t("settings.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("settings.subtitle")}
          </Typography.Text>
        </div>
        <Button
          icon={<ReloadOutlined />}
          disabled={saving}
          onClick={() => {
            void loadSettings();
            void loadReadiness();
          }}
        >
          {t("settings.refresh")}
        </Button>
      </div>

      {loading ? (
        <div className="panel">
          <Skeleton active paragraph={{ rows: 6 }} />
        </div>
      ) : error ? (
        <Result
          status="warning"
          title={t("settings.loadFailed")}
          subTitle={error}
          extra={
            <Button type="primary" onClick={loadSettings}>
              {t("settings.retry")}
            </Button>
          }
        />
      ) : settings ? (
        <div className="panel">
          {!settings.admin.is_admin && (
            <Alert
              type="warning"
              showIcon
              message={t("settings.nonAdmin")}
              description={t("settings.nonAdminDescription")}
              className="settings-alert"
            />
          )}

          {settings.warnings.length > 0 && (
            <Alert
              type="warning"
              showIcon
              message={t("settings.runtimeWarning")}
              description={
                <Space direction="vertical" size={4}>
                  {settings.warnings.map((warning) => (
                    <Typography.Text key={warning}>
                      {localizedRuntimeSettingsWarning(warning, t)}
                    </Typography.Text>
                  ))}
                </Space>
              }
              className="settings-alert"
            />
          )}

          {activeCaseMissing && (
            <Alert
              type="warning"
              showIcon
              message={t("settings.activeCaseMissing")}
              description={t("settings.activeCaseMissingDescription")}
              className="settings-alert"
            />
          )}

          <Descriptions bordered column={1} size="middle">
            <Descriptions.Item label={t("settings.readinessTitle")}>
              <FirstRunReadinessPanel
                readiness={readiness}
                loading={readinessLoading}
                error={readinessError}
                onRefresh={() => void loadReadiness()}
              />
            </Descriptions.Item>
            <Descriptions.Item label={t("settings.activeCaseLabel")}>
              <Space wrap>
                <Tag color={settings.active_case_id ? "blue" : "orange"}>
                  {settings.active_case_id || t("settings.notSet")}
                </Tag>
                <Select
                  className="settings-case-select"
                  placeholder={t("settings.selectActiveCase")}
                  value={selectedCaseId || undefined}
                  onChange={(value) => setSelectedCaseId(value)}
                  options={settings.available_cases.map((item) => ({
                    value: item.case_id,
                    label: `${item.case_id} · ${item.name || t("settings.unnamedCase")}`
                  }))}
                  showSearch
                  optionFilterProp="label"
                />
                <Button
                  type="primary"
                  icon={<SaveOutlined />}
                  loading={saving}
                  disabled={!selectedCaseAvailable}
                  onClick={saveActiveCase}
                >
                  {t("settings.saveActiveCase")}
                </Button>
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="MiniMax">
              <Space wrap>
                <Tag color={settings.minimax.configured ? "green" : "red"}>
                  {settings.minimax.configured
                    ? t("settings.configured")
                    : t("settings.notConfigured")}
                </Tag>
                <Typography.Text type="secondary">
                  {t("settings.secretBoundary")}
                </Typography.Text>
                {settings.minimax.model && <Tag>{settings.minimax.model}</Tag>}
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="TRACEUSB_HOME">
              <Typography.Text copyable>{settings.traceusb_home_abs}</Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label={t("settings.casesDirectory")}>
              <Typography.Text copyable>{casesRoot}</Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label={t("settings.adminStatus")}>
              <Tag color={settings.admin.is_admin ? "green" : "orange"}>
                {settings.admin.is_admin
                  ? t("settings.admin")
                  : t("settings.standardUser")}
              </Tag>
            </Descriptions.Item>
            <Descriptions.Item label={t("settings.maxSteps")}>
              {settings.agent_loop_max_steps}
            </Descriptions.Item>
            <Descriptions.Item label={t("settings.recentCasesLabel")}>
              {settings.recent_case_ids.length > 0 ? (
                <Space wrap>
                  {settings.recent_case_ids.map((recentCaseId) => (
                    <Tag key={recentCaseId}>{recentCaseId}</Tag>
                  ))}
                </Space>
              ) : (
                <Typography.Text type="secondary">
                  {t("settings.recentCasesEmpty")}
                </Typography.Text>
              )}
            </Descriptions.Item>
            <Descriptions.Item label={t("settings.auditLogExportLabel")}>
              <Space direction="vertical" size={8}>
                <Space wrap>
                  <Tag color={auditExportCaseAvailable ? "blue" : "orange"}>
                    {auditExportCaseId || t("settings.activeCaseNotSet")}
                  </Tag>
                  <Button
                    icon={<DownloadOutlined />}
                    loading={auditExporting}
                    disabled={!auditExportCaseAvailable}
                    onClick={exportAuditLog}
                  >
                    {t("settings.exportAudit")}
                  </Button>
                </Space>
                {auditExportRelPaths && (
                  <Alert
                    type="success"
                    showIcon
                    message={t("settings.auditExportSaved")}
                    description={
                      <Space direction="vertical" size={4}>
                        <Typography.Text copyable>
                          JSON: {auditExportRelPaths.json}
                        </Typography.Text>
                        <Typography.Text copyable>
                          Markdown: {auditExportRelPaths.markdown}
                        </Typography.Text>
                      </Space>
                    }
                  />
                )}
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label={t("settings.handoffRestoreLabel")}>
              <Space direction="vertical" size={8} className="full-width">
                <Alert
                  type="warning"
                  showIcon
                  message={t("settings.handoffOverwriteDenied")}
                  description={t("settings.handoffBoundary")}
                />
                <Space wrap>
                  <Upload
                    accept=".zip,application/zip"
                    beforeUpload={(file) => {
                      setSelectedHandoffFile(file);
                      setHandoffRestoreResult(null);
                      return false;
                    }}
                    onRemove={() => {
                      setSelectedHandoffFile(null);
                      return true;
                    }}
                    fileList={
                      selectedHandoffFile
                        ? ([
                            {
                              uid: selectedHandoffFile.name,
                              name: selectedHandoffFile.name
                            }
                          ] as AntUploadFile[])
                        : []
                    }
                    maxCount={1}
                  >
                    <Button icon={<UploadOutlined />}>
                      {t("settings.selectHandoff")}
                    </Button>
                  </Upload>
                  <Button
                    type="primary"
                    icon={<UploadOutlined />}
                    loading={handoffRestoring}
                    disabled={!selectedHandoffFile}
                    onClick={() => void restoreHandoff()}
                  >
                    {t("settings.restoreHandoff")}
                  </Button>
                </Space>
                {handoffRestoreResult && (
                  <Alert
                    type="success"
                    showIcon
                    message={t("settings.handoffRestored")}
                    description={
                      <Space direction="vertical" size={4}>
                        <Typography.Text copyable>
                          Case: {handoffRestoreResult.case_id}
                        </Typography.Text>
                        <Typography.Text copyable>
                          Handoff: {handoffRestoreResult.handoff_id}
                        </Typography.Text>
                        <Typography.Text copyable>
                          Path: {handoffRestoreResult.restored_case_dir_rel}
                        </Typography.Text>
                        <Typography.Text>
                          {t("settings.handoffVerifiedFiles", {
                            count: handoffRestoreResult.verified_file_count
                          })}
                        </Typography.Text>
                        <Typography.Text>
                          {t("settings.handoffRewrittenPaths", {
                            cases: handoffRestoreResult.path_rewrite_counts.cases,
                            evidence:
                              handoffRestoreResult.path_rewrite_counts.evidence,
                            commands:
                              handoffRestoreResult.path_rewrite_counts.commands
                          })}
                        </Typography.Text>
                        <Typography.Text>
                          Audit: {handoffRestoreResult.audit.action_type}
                        </Typography.Text>
                      </Space>
                    }
                  />
                )}
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="Case Archive Restore">
              <Space direction="vertical" size={8} className="full-width">
                <Alert
                  type="warning"
                  showIcon
                  message={t("settings.archiveOverwriteDenied")}
                  description={t("settings.archiveBoundary")}
                />
                <Space wrap>
                  <Upload
                    beforeUpload={(file) => {
                      setSelectedArchiveFile(file);
                      setCaseArchiveRestoreResult(null);
                      return false;
                    }}
                    onRemove={() => {
                      setSelectedArchiveFile(null);
                      return true;
                    }}
                    fileList={
                      selectedArchiveFile
                        ? ([
                            {
                              uid: selectedArchiveFile.name,
                              name: selectedArchiveFile.name
                            }
                          ] as AntUploadFile[])
                        : []
                    }
                    maxCount={1}
                  >
                    <Button icon={<UploadOutlined />}>
                      {t("settings.selectArchive")}
                    </Button>
                  </Upload>
                  <Button
                    type="primary"
                    icon={<UploadOutlined />}
                    loading={caseArchiveRestoring}
                    disabled={!selectedArchiveFile}
                    onClick={() => void restoreArchive()}
                  >
                    {t("settings.restoreArchive")}
                  </Button>
                </Space>
                {caseArchiveRestoreResult && (
                  <Alert
                    type="success"
                    showIcon
                    message={t("settings.archiveRestored")}
                    description={
                      <Space direction="vertical" size={4}>
                        <Typography.Text copyable>
                          Case: {caseArchiveRestoreResult.case_id}
                        </Typography.Text>
                        <Typography.Text copyable>
                          Path: {caseArchiveRestoreResult.restored_case_dir_rel}
                        </Typography.Text>
                        <Typography.Text>
                          Verified files: {caseArchiveRestoreResult.verified_file_count}
                        </Typography.Text>
                        <Typography.Text>
                          Rewritten paths: cases{" "}
                          {caseArchiveRestoreResult.path_rewrite_counts.cases},
                          evidence{" "}
                          {caseArchiveRestoreResult.path_rewrite_counts.evidence},
                          commands {caseArchiveRestoreResult.path_rewrite_counts.commands}
                        </Typography.Text>
                        <Typography.Text>
                          Audit: {caseArchiveRestoreResult.audit.action_type}
                        </Typography.Text>
                      </Space>
                    }
                  />
                )}
              </Space>
            </Descriptions.Item>
          </Descriptions>
        </div>
      ) : null}
    </section>
  );
}

function statusColor(status: string): string {
  if (status === "pass" || status === "ready") {
    return "green";
  }
  if (status === "error" || status === "invalid") {
    return "red";
  }
  if (
    status === "warning" ||
    status === "manual_check" ||
    status === "missing" ||
    status === "unsupported"
  ) {
    return "orange";
  }
  return "blue";
}

function FirstRunReadinessPanel({
  readiness,
  loading,
  error,
  onRefresh
}: {
  readiness: SystemReadinessResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}) {
  const { t } = useI18n();
  if (loading) {
    return <Skeleton active paragraph={{ rows: 3 }} />;
  }
  if (error) {
    return (
      <Alert
        type="warning"
        showIcon
        message={t("settings.readinessFailed")}
        description={error}
        action={<Button onClick={onRefresh}>{t("settings.retry")}</Button>}
      />
    );
  }
  if (!readiness) {
    return (
      <Typography.Text type="secondary">
        {t("settings.readinessEmpty")}
      </Typography.Text>
    );
  }
  const pcap = readiness.tshark_protocol_analysis;
  const pcapTitle =
    pcap.status === "ready"
      ? t("settings.readinessPcapReadyTitle")
      : pcap.status === "invalid"
        ? t("settings.readinessPcapInvalidTitle")
        : pcap.status === "unsupported"
          ? t("settings.readinessPcapUnsupportedTitle")
          : t("settings.readinessPcapMissingTitle");
  const pcapDescription =
    pcap.status === "ready"
      ? t("settings.readinessPcapReadyDescription")
      : pcap.status === "invalid"
        ? t("settings.readinessPcapInvalidDescription")
        : pcap.status === "unsupported"
          ? t("settings.readinessPcapUnsupportedDescription")
          : t("settings.readinessPcapMissingDescription");
  const registry = readiness.registry_hive_analysis;
  const registryTitle =
    registry.status === "ready"
      ? t("settings.readinessRegistryReadyTitle")
      : registry.status === "invalid"
        ? t("settings.readinessRegistryInvalidTitle")
        : registry.status === "unsupported"
          ? t("settings.readinessRegistryUnsupportedTitle")
          : t("settings.readinessRegistryMissingTitle");
  const registryDescription =
    registry.status === "ready"
      ? t("settings.readinessRegistryReadyDescription")
      : registry.status === "invalid"
        ? t("settings.readinessRegistryInvalidDescription")
        : registry.status === "unsupported"
          ? t("settings.readinessRegistryUnsupportedDescription")
          : t("settings.readinessRegistryMissingDescription");
  const yaraX = readiness.yara_x_scan;
  const yaraXTitle =
    yaraX.status === "ready"
      ? t("settings.readinessYaraXReadyTitle")
      : yaraX.status === "invalid"
        ? t("settings.readinessYaraXInvalidTitle")
        : yaraX.status === "unsupported"
          ? t("settings.readinessYaraXUnsupportedTitle")
          : t("settings.readinessYaraXMissingTitle");
  const yaraXDescription =
    yaraX.status === "ready"
      ? t("settings.readinessYaraXReadyDescription")
      : yaraX.status === "invalid"
        ? t("settings.readinessYaraXInvalidDescription")
        : yaraX.status === "unsupported"
          ? t("settings.readinessYaraXUnsupportedDescription")
          : t("settings.readinessYaraXMissingDescription");
  return (
    <Space direction="vertical" size={10} className="full-width readiness-panel">
      <Space wrap>
        <Typography.Title level={5}>
          {t("settings.readinessTitle")}
        </Typography.Title>
        <Tag color={statusColor(readiness.overall_status)}>
          {readiness.overall_status}
        </Tag>
        <Button size="small" onClick={onRefresh}>
          {t("settings.refresh")}
        </Button>
      </Space>
      <Space wrap>
        <Tag color={statusColor(readiness.runtime.status)}>
          {t("settings.readinessRuntimeKind", {
            kind: readiness.runtime.runtime_kind
          })}
        </Tag>
        <Tag color={statusColor(readiness.manifest.status)}>
          {t("settings.readinessPackageManifest", {
            status: readiness.manifest.verified
              ? t("settings.manifestVerified")
              : readiness.manifest.status
          })}
        </Tag>
        <Tag color={statusColor(readiness.config.status)}>
          {t("settings.readinessConfigHygiene", {
            status: readiness.config.status
          })}
        </Tag>
        <Tag color="blue">{t("settings.noKeyLeak")}</Tag>
        <Tag color={readiness.action_policy.commercial_5a_enabled ? "gold" : "blue"}>
          {t("settings.readinessActionPolicy", {
            profile: readiness.action_policy.profile
          })}
        </Tag>
      </Space>
      <Typography.Text copyable className="path-text">
        TRACEUSB_HOME: {readiness.traceusb_home_abs}
      </Typography.Text>
      <Typography.Text copyable className="path-text">
        Cases: {readiness.cases_root_abs}
      </Typography.Text>
      <Descriptions bordered size="small" column={1}>
        <Descriptions.Item label={t("settings.readinessManifestLabel")}>
          {t("settings.readinessManifestCounts", {
            files: readiness.manifest.file_count,
            missing: readiness.manifest.missing_count,
            mismatch: readiness.manifest.mismatch_count,
            unexpected: readiness.manifest.unexpected_count
          })}
        </Descriptions.Item>
        <Descriptions.Item label={t("settings.readinessConfigFilesLabel")}>
          {readiness.config.file_names.length > 0
            ? readiness.config.file_names.join(", ")
            : t("settings.none")}
        </Descriptions.Item>
        <Descriptions.Item label={t("settings.readinessPcapLabel")}>
          <Space direction="vertical" size={8} className="full-width">
            <Space wrap>
              <Tag color="green">
                {t("settings.readinessPcapHeader")}
              </Tag>
              <Tag color={statusColor(pcap.status)}>
                {t("settings.readinessPcapDeep", { status: pcap.status })}
              </Tag>
              {pcap.deep_protocol_analysis_available && (
                <Tag color="cyan">
                  {t("settings.readinessPcapEngine", {
                    version: pcap.engine_version,
                    files: pcap.file_count,
                    bytes: pcap.total_bytes
                  })}
                </Tag>
              )}
            </Space>
            <Alert
              type={
                pcap.status === "ready"
                  ? "success"
                  : pcap.status === "invalid"
                    ? "error"
                    : "warning"
              }
              showIcon
              message={pcapTitle}
              description={
                <Space direction="vertical" size={4}>
                  <Typography.Text>{pcapDescription}</Typography.Text>
                  {pcap.reason_code && (
                    <Typography.Text type="secondary">
                      {t("settings.readinessPcapReason", {
                        reason: pcap.reason_code
                      })}
                    </Typography.Text>
                  )}
                  {(pcap.status === "missing" || pcap.status === "invalid") && (
                    <>
                      <Typography.Text strong>
                        {t("settings.readinessPcapPrepareLabel")}
                      </Typography.Text>
                      <Typography.Text code copyable>
                        {
                          "scripts\\prepare_tshark_toolpack.ps1 -SourceDirectory <Wireshark-4.6.7-x64-dir> -TraceUsbHome <TraceUSB-root>"
                        }
                      </Typography.Text>
                    </>
                  )}
                </Space>
              }
            />
          </Space>
        </Descriptions.Item>
        <Descriptions.Item label={t("settings.readinessRegistryLabel")}>
          <Space direction="vertical" size={8} className="full-width">
            <Space wrap>
              <Tag color={statusColor(registry.status)}>
                {t("settings.readinessRegistryStatus", {
                  status: registry.status
                })}
              </Tag>
              {registry.analysis_available && (
                <Tag color="cyan">
                  {t("settings.readinessRegistryEngine", {
                    commit: registry.expected_commit.slice(0, 8),
                    files: registry.file_count,
                    bytes: registry.total_bytes
                  })}
                </Tag>
              )}
              <Tag color="blue">
                {t("settings.readinessRegistryOffline")}
              </Tag>
              <Tag color="orange">
                {t("settings.readinessRegistryNoRecovery")}
              </Tag>
            </Space>
            <Alert
              type={
                registry.status === "ready"
                  ? "success"
                  : registry.status === "invalid"
                    ? "error"
                    : "warning"
              }
              showIcon
              message={registryTitle}
              description={
                <Space direction="vertical" size={4}>
                  <Typography.Text>{registryDescription}</Typography.Text>
                  {registry.reason_code && (
                    <Typography.Text type="secondary">
                      {t("settings.readinessRegistryReason", {
                        reason: registry.reason_code
                      })}
                    </Typography.Text>
                  )}
                  {(registry.status === "missing" ||
                    registry.status === "invalid") && (
                    <>
                      <Typography.Text strong>
                        {t("settings.readinessRegistryPrepareLabel")}
                      </Typography.Text>
                      <Typography.Text code copyable>
                        {
                          "scripts\\prepare_registry_toolpack.ps1 -SourceRepository <python-registry-e649a288-repository> -TraceUsbHome <TraceUSB-root>"
                        }
                      </Typography.Text>
                    </>
                  )}
                </Space>
              }
            />
          </Space>
        </Descriptions.Item>
        <Descriptions.Item label={t("settings.readinessYaraXLabel")}>
          <Space direction="vertical" size={8} className="full-width">
            <Space wrap>
              <Tag color={statusColor(yaraX.status)}>
                {t("settings.readinessYaraXStatus", {
                  status: yaraX.status
                })}
              </Tag>
              {yaraX.analysis_available && (
                <Tag color="cyan">
                  {t("settings.readinessYaraXEngine", {
                    version: yaraX.engine_version,
                    commit: yaraX.source_commit.slice(0, 8),
                    files: yaraX.file_count,
                    bytes: yaraX.total_bytes
                  })}
                </Tag>
              )}
              <Tag color="blue">{t("settings.readinessYaraXOffline")}</Tag>
              <Tag color="orange">
                {t("settings.readinessYaraXUnsigned")}
              </Tag>
              <Tag color="orange">
                {t("settings.readinessYaraXSourceOnly")}
              </Tag>
            </Space>
            <Alert
              type={
                yaraX.status === "ready"
                  ? "success"
                  : yaraX.status === "invalid"
                    ? "error"
                    : "warning"
              }
              showIcon
              message={yaraXTitle}
              description={
                <Space direction="vertical" size={4} className="full-width">
                  <Typography.Text>{yaraXDescription}</Typography.Text>
                  {yaraX.reason_code && (
                    <Typography.Text type="secondary">
                      {t("settings.readinessYaraXReason", {
                        reason: yaraX.reason_code
                      })}
                    </Typography.Text>
                  )}
                  <Typography.Text type="secondary">
                    {t("settings.readinessYaraXLicenseBoundary")}
                  </Typography.Text>
                  {(yaraX.status === "missing" ||
                    yaraX.status === "invalid") && (
                    <>
                      <Typography.Text strong>
                        {t("settings.readinessYaraXPrepareLabel")}
                      </Typography.Text>
                      <Typography.Text
                        code
                        copyable
                        className="path-text"
                      >
                        {
                          "scripts\\prepare_yara_x_toolpack.ps1 -TraceUsbHome <TraceUSB-root>"
                        }
                      </Typography.Text>
                    </>
                  )}
                </Space>
              }
            />
          </Space>
        </Descriptions.Item>
        <Descriptions.Item label={t("settings.readinessChecklistLabel")}>
          <Space wrap>
            {readiness.checklist.map((item) => (
              <Tag key={item.id} color={statusColor(item.status)}>
                {localizedReadinessCheckLabel(item, t)}
              </Tag>
            ))}
          </Space>
        </Descriptions.Item>
        <Descriptions.Item label={t("settings.readinessGuidanceLabel")}>
          <Space direction="vertical" size={6}>
            <Typography.Text type="secondary">
              {t("settings.readinessRealSsdChecklist")}
            </Typography.Text>
            {readiness.operator_guidance.map((item) => (
              <Space key={item.id} direction="vertical" size={2}>
                <Space wrap>
                  <Tag color={statusColor(item.status)}>{item.status}</Tag>
                  <Typography.Text strong>
                    {localizedReadinessGuidanceTitle(item, t)}
                  </Typography.Text>
                  <Typography.Text type="secondary">
                    {item.evidence_key}
                  </Typography.Text>
                </Space>
                <Typography.Text>
                  {localizedReadinessGuidanceAction(item, readiness, t)}
                </Typography.Text>
              </Space>
            ))}
          </Space>
        </Descriptions.Item>
      </Descriptions>
    </Space>
  );
}

export default Settings;
