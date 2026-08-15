import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Col,
  Divider,
  Empty,
  Input,
  InputNumber,
  List,
  Row,
  Skeleton,
  Space,
  Statistic,
  Tag,
  Typography,
  message
} from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import ArtifactViewerDrawer from "../components/ArtifactViewerDrawer";
import InvestigationHandoffPanel from "../components/InvestigationHandoffPanel";
import {
  createTask,
  getCaseNotebook,
  listCaseEvidenceBundles,
  listCaseArchives,
  linkBlockerRecoveryReply,
  retrieveEvidencePack,
  runLinuxTriageAnalysis,
  runWebLogAnalysis,
  caseEvidenceBundleDownloadUrl,
  caseArchiveDownloadUrl,
  exportCaseArchive,
  saveCaseEvidenceBundle,
  saveCustomerRequestPack,
  saveFinalReportDocx,
  saveFinalReportDraft,
  saveFinalReportPdf,
  saveInvestigationReview,
  type ArtifactViewRequest,
  type AdvisoryTaskDraft,
  type BlockerRecoveryLinkResponse,
  type CaseArchiveDownloadArtifact,
  type CaseArchiveExportResponse,
  type CaseArchiveListResponse,
  type CaseEvidenceBundleDownloadArtifact,
  type CaseEvidenceBundleListResponse,
  type CaseEvidenceBundleResponse,
  type CaseNotebookResponse,
  type CaseTimelineEvent,
  type CommandResult,
  type CustomerRequestPackResponse,
  type EvidencePackResponse,
  type InvestigationReviewResponse,
  type LoadedScenarioEvidence,
  type LinuxTriageAnalysisResponse,
  type ReportVariant,
  type SaveFinalReportDocxResponse,
  type SaveFinalReportDraftResponse,
  type SaveFinalReportPdfResponse,
  type WebLogAnalysisResponse
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import {
  localizedChecklistNextAction,
  localizedChecklistReason,
  localizedChecklistStageLabel,
  localizedChecklistStatus,
  localizedChecklistSummary,
  localizedChecklistTargetLabel,
  localizedGuidanceReason,
  localizedGuidanceTitle,
  localizedNotebookPhase,
  localizedRequiredInputTitle,
  localizedWorkflowSummary
} from "../i18n/notebookPresentation";
import { useCaseContext } from "../state/CaseContext";
import {
  isWorkspaceId,
  useWorkspaceNavigation
} from "../state/WorkspaceContext";

function InvestigationNotebook() {
  const { t } = useI18n();
  const { caseId, setCaseId } = useCaseContext();
  const [notebook, setNotebook] = useState<CaseNotebookResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestRef = useRef(0);

  const loadNotebook = async (targetCaseId = caseId) => {
    const normalizedCaseId = targetCaseId.trim();
    if (!normalizedCaseId) {
      setError(t("notebook.error.caseRequired"));
      setNotebook(null);
      return;
    }

    const requestId = ++requestRef.current;
    setLoading(true);
    setError(null);
    try {
      const payload = await getCaseNotebook(normalizedCaseId);
      if (requestRef.current === requestId) {
        setNotebook(payload);
        setCaseId(normalizedCaseId);
      }
    } catch (currentError) {
      if (requestRef.current === requestId) {
        setNotebook(null);
        setError(
          currentError instanceof Error
            ? currentError.message
            : "case notebook request failed"
        );
      }
    } finally {
      if (requestRef.current === requestId) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    void loadNotebook(caseId);
  }, [caseId]);

  return (
    <section className="page-section" id="investigation-notebook">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Title level={4}>Investigation Notebook</Typography.Title>
          <Typography.Text type="secondary">
            {t("notebook.subtitle")}
          </Typography.Text>
        </div>
        <Button
          icon={<ReloadOutlined />}
          loading={loading}
          onClick={() => void loadNotebook(caseId)}
        >
          {t("notebook.refresh")}
        </Button>
      </div>

      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.boundaryTitle")}
        description={t("notebook.boundaryDescription")}
      />

      {error && (
        <Alert
          type="warning"
          showIcon
          className="workbench-alert"
          message={t("notebook.loadFailed")}
          description={error}
        />
      )}

      {loading ? (
        <div className="panel">
          <Skeleton active paragraph={{ rows: 8 }} />
        </div>
      ) : notebook ? (
        <NotebookBody notebook={notebook} onChanged={() => void loadNotebook(caseId)} />
      ) : (
        <div className="panel">
          <Empty description={t("notebook.empty")} />
        </div>
      )}
    </section>
  );
}

function NotebookBody({
  notebook,
  onChanged
}: {
  notebook: CaseNotebookResponse;
  onChanged: () => void;
}) {
  const { t } = useI18n();
  const counts = notebook.summary_counts;
  const [artifactOpen, setArtifactOpen] = useState(false);
  const [artifactRequest, setArtifactRequest] = useState<ArtifactViewRequest | null>(null);
  const [requestPackSaving, setRequestPackSaving] = useState(false);
  const [requestPackResult, setRequestPackResult] =
    useState<CustomerRequestPackResponse | null>(null);
  const [blockerTaskId, setBlockerTaskId] = useState("");
  const [replyEvidenceId, setReplyEvidenceId] = useState("");
  const [blockerRecoverySaving, setBlockerRecoverySaving] = useState(false);
  const [blockerRecoveryResult, setBlockerRecoveryResult] =
    useState<BlockerRecoveryLinkResponse | null>(null);
  const [webLogAssumeYear, setWebLogAssumeYear] = useState(
    new Date().getUTCFullYear()
  );
  const [webLogAnalysisRunning, setWebLogAnalysisRunning] = useState<
    "preview" | "commit" | null
  >(null);
  const [webLogAnalysisResult, setWebLogAnalysisResult] =
    useState<WebLogAnalysisResponse | null>(null);
  const [linuxTriageAssumeYear, setLinuxTriageAssumeYear] = useState(
    new Date().getUTCFullYear()
  );
  const [linuxTriageAnalysisRunning, setLinuxTriageAnalysisRunning] = useState<
    "preview" | "commit" | null
  >(null);
  const [linuxTriageAnalysisResult, setLinuxTriageAnalysisResult] =
    useState<LinuxTriageAnalysisResponse | null>(null);
  const [evidenceBundleSaving, setEvidenceBundleSaving] = useState(false);
  const [evidenceBundleResult, setEvidenceBundleResult] =
    useState<CaseEvidenceBundleResponse | null>(null);
  const [evidenceBundleListLoading, setEvidenceBundleListLoading] = useState(false);
  const [evidenceBundleList, setEvidenceBundleList] =
    useState<CaseEvidenceBundleListResponse | null>(null);
  const evidenceBundleListRequestRef = useRef(0);
  const evidenceBundleCaseRef = useRef(notebook.case_id);
  evidenceBundleCaseRef.current = notebook.case_id;
  const [caseArchiveExporting, setCaseArchiveExporting] = useState(false);
  const [caseArchiveExportResult, setCaseArchiveExportResult] =
    useState<CaseArchiveExportResponse | null>(null);
  const [caseArchiveListLoading, setCaseArchiveListLoading] = useState(false);
  const [caseArchiveList, setCaseArchiveList] =
    useState<CaseArchiveListResponse | null>(null);
  const [investigationReviewSaving, setInvestigationReviewSaving] = useState(false);
  const [investigationReviewResult, setInvestigationReviewResult] =
    useState<InvestigationReviewResponse | null>(null);
  const [finalReportVariant, setFinalReportVariant] = useState<ReportVariant>("full");
  const [finalReportSaving, setFinalReportSaving] = useState<
    "markdown" | "docx" | "pdf" | null
  >(null);
  const [finalReportResult, setFinalReportResult] = useState<{
    format: "markdown" | "docx" | "pdf";
    payload:
      | SaveFinalReportDraftResponse
      | SaveFinalReportDocxResponse
      | SaveFinalReportPdfResponse;
  } | null>(null);
  const [evidencePackQuery, setEvidencePackQuery] = useState("");
  const [evidencePackLoading, setEvidencePackLoading] = useState(false);
  const [evidencePackResult, setEvidencePackResult] =
    useState<EvidencePackResponse | null>(null);

  const openArtifact = (request: ArtifactViewRequest) => {
    setArtifactRequest(request);
    setArtifactOpen(true);
  };

  const generateRequestPack = async () => {
    setRequestPackSaving(true);
    try {
      const payload = await saveCustomerRequestPack(notebook.case_id);
      setRequestPackResult(payload);
      message.success(t("notebook.requestPackSaved"));
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.requestPackFailed"));
    } finally {
      setRequestPackSaving(false);
    }
  };

  const linkReplyEvidence = async () => {
    const normalizedTaskId = blockerTaskId.trim();
    const normalizedEvidenceId = replyEvidenceId.trim();
    if (!normalizedTaskId || !normalizedEvidenceId) {
      message.warning(t("notebook.recoveryIdsRequired"));
      return;
    }
    const matchingItem = requestPackResult?.pack.items.find(
      (item) => item.task_id === normalizedTaskId || item.source_ref === normalizedTaskId
    );
    setBlockerRecoverySaving(true);
    try {
      const payload = await linkBlockerRecoveryReply(notebook.case_id, {
        task_id: normalizedTaskId,
        evidence_id: normalizedEvidenceId,
        request_pack_rel_path: requestPackResult?.json_rel_path,
        request_item_id: matchingItem?.item_id,
        request_item_source_ref: matchingItem?.source_ref,
        operator_note: "Notebook manual link to customer reply Evidence."
      });
      setBlockerRecoveryResult(payload);
      message.success(t("notebook.recoverySaved"));
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.recoveryFailed"));
    } finally {
      setBlockerRecoverySaving(false);
    }
  };

  const executeWebLogAnalysis = async (commit: boolean) => {
    setWebLogAnalysisRunning(commit ? "commit" : "preview");
    try {
      const payload = await runWebLogAnalysis(notebook.case_id, {
        commit,
        assume_year: webLogAssumeYear || undefined
      });
      setWebLogAnalysisResult(payload);
      message.success(
        commit
          ? t("notebook.webLogCommitted")
          : t("notebook.webLogPreviewed")
      );
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.webLogFailed"));
    } finally {
      setWebLogAnalysisRunning(null);
    }
  };

  const executeLinuxTriageAnalysis = async (commit: boolean) => {
    setLinuxTriageAnalysisRunning(commit ? "commit" : "preview");
    try {
      const payload = await runLinuxTriageAnalysis(notebook.case_id, {
        commit,
        assume_year: linuxTriageAssumeYear || undefined
      });
      setLinuxTriageAnalysisResult(payload);
      message.success(
        commit
          ? t("notebook.linuxCommitted")
          : t("notebook.linuxPreviewed")
      );
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.linuxFailed"));
    } finally {
      setLinuxTriageAnalysisRunning(null);
    }
  };

  const refreshEvidenceBundles = async (targetCaseId = notebook.case_id) => {
    if (evidenceBundleCaseRef.current !== targetCaseId) {
      return;
    }
    const requestId = ++evidenceBundleListRequestRef.current;
    setEvidenceBundleListLoading(true);
    try {
      const payload = await listCaseEvidenceBundles(targetCaseId);
      if (
        evidenceBundleListRequestRef.current !== requestId ||
        evidenceBundleCaseRef.current !== targetCaseId
      ) {
        return;
      }
      setEvidenceBundleList(payload);
    } catch (error) {
      if (
        evidenceBundleListRequestRef.current === requestId &&
        evidenceBundleCaseRef.current === targetCaseId
      ) {
        message.error(
          error instanceof Error ? error.message : t("notebook.bundleListFailed")
        );
      }
    } finally {
      if (
        evidenceBundleListRequestRef.current === requestId &&
        evidenceBundleCaseRef.current === targetCaseId
      ) {
        setEvidenceBundleListLoading(false);
      }
    }
  };

  const exportEvidenceBundle = async () => {
    const targetCaseId = notebook.case_id;
    setEvidenceBundleSaving(true);
    try {
      const payload = await saveCaseEvidenceBundle(targetCaseId);
      if (evidenceBundleCaseRef.current === targetCaseId) {
        setEvidenceBundleResult(payload);
        void refreshEvidenceBundles(targetCaseId);
        message.success(t("notebook.bundleExported"));
      }
    } catch (error) {
      if (evidenceBundleCaseRef.current === targetCaseId) {
        message.error(
          error instanceof Error ? error.message : t("notebook.bundleExportFailed")
        );
      }
    } finally {
      if (evidenceBundleCaseRef.current === targetCaseId) {
        setEvidenceBundleSaving(false);
      }
    }
  };

  const refreshCaseArchives = async () => {
    setCaseArchiveListLoading(true);
    try {
      const payload = await listCaseArchives(notebook.case_id);
      setCaseArchiveList(payload);
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.archiveListFailed"));
    } finally {
      setCaseArchiveListLoading(false);
    }
  };

  useEffect(() => {
    const targetCaseId = notebook.case_id;
    evidenceBundleListRequestRef.current += 1;
    setEvidenceBundleList(null);
    setEvidenceBundleListLoading(false);
    setEvidenceBundleResult(null);
    setEvidenceBundleSaving(false);
    void refreshEvidenceBundles(targetCaseId);
    void refreshCaseArchives();
  }, [notebook.case_id]);

  const exportArchive = async () => {
    setCaseArchiveExporting(true);
    try {
      const payload = await exportCaseArchive(notebook.case_id);
      setCaseArchiveExportResult(payload);
      void refreshCaseArchives();
      message.success(t("notebook.archiveExported"));
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.archiveExportFailed"));
    } finally {
      setCaseArchiveExporting(false);
    }
  };

  const exportInvestigationReview = async () => {
    setInvestigationReviewSaving(true);
    try {
      const payload = await saveInvestigationReview(notebook.case_id);
      setInvestigationReviewResult(payload);
      window.dispatchEvent(
        new CustomEvent("traceusb:review-saved", {
          detail: { caseId: notebook.case_id, reviewId: payload.review_id }
        })
      );
      message.success(t("notebook.reviewGenerated"));
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.reviewFailed"));
    } finally {
      setInvestigationReviewSaving(false);
    }
  };

  const generateFinalReport = async (format: "markdown" | "docx" | "pdf") => {
    setFinalReportSaving(format);
    try {
      const payload =
        format === "markdown"
          ? await saveFinalReportDraft(notebook.case_id, finalReportVariant)
          : format === "docx"
            ? await saveFinalReportDocx(notebook.case_id, finalReportVariant)
            : await saveFinalReportPdf(notebook.case_id, finalReportVariant);
      setFinalReportResult({ format, payload });
      message.success(t("notebook.reportGenerated"));
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.reportFailed"));
    } finally {
      setFinalReportSaving(null);
    }
  };

  const retrieveNotebookEvidencePack = async () => {
    const query = evidencePackQuery.trim();
    if (!query) {
      message.warning(t("notebook.evidencePackQueryRequired"));
      return;
    }
    setEvidencePackLoading(true);
    try {
      const payload = await retrieveEvidencePack(notebook.case_id, {
        query,
        limit: 8,
        snippet_chars: 700
      });
      setEvidencePackResult(payload);
      message.success(t("notebook.evidencePackRetrieved"));
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.evidencePackFailed"));
    } finally {
      setEvidencePackLoading(false);
    }
  };

  return (
    <Space
      direction="vertical"
      size={16}
      className="full-width investigation-notebook-content"
    >
      <div className="panel">
        <Space direction="vertical" size={8} className="full-width">
          <Space wrap>
            <Tag color="blue">{notebook.case_id}</Tag>
            <Tag>{notebook.investigation_state.current_phase}</Tag>
            <Tag color={notebook.investigation_state.has_blockers ? "orange" : "green"}>
              {counts.blockers} blockers
            </Tag>
            <Tag>{notebook.investigation_state.has_progress_note ? "progress note" : "no progress note"}</Tag>
          </Space>
          <Typography.Title level={5}>{notebook.case.name}</Typography.Title>
          <Typography.Text type="secondary">
            {notebook.case.customer_name || t("notebook.customerUnknown")}
          </Typography.Text>
        </Space>
      </div>

      <WorkflowGuidancePanel notebook={notebook} />

      <OperatorWorkflowChecklistPanel notebook={notebook} />

      <Row gutter={[16, 16]} className="overview-grid">
        <NotebookMetric title="Evidence" value={counts.evidence} />
        <NotebookMetric title="Tasks" value={counts.tasks} />
        <NotebookMetric title="Commands" value={counts.commands} />
        <NotebookMetric title="Graph" value={counts.graph_nodes + counts.graph_edges} />
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={10}>
          <CurrentStatePanel notebook={notebook} />
        </Col>
        <Col xs={24} xl={14}>
          <RecentAiContextPanel notebook={notebook} />
        </Col>
      </Row>

      <CustomerRequestPackPanel
        blockerCount={counts.blockers}
        loading={requestPackSaving}
        result={requestPackResult}
        onGenerate={() => void generateRequestPack()}
      />

      <EvidencePackPanel
        query={evidencePackQuery}
        loading={evidencePackLoading}
        result={evidencePackResult}
        onQueryChange={setEvidencePackQuery}
        onRetrieve={() => void retrieveNotebookEvidencePack()}
      />

      <BlockerRecoveryPanel
        blockers={notebook.blockers}
        taskId={blockerTaskId}
        evidenceId={replyEvidenceId}
        loading={blockerRecoverySaving}
        result={blockerRecoveryResult}
        onTaskIdChange={setBlockerTaskId}
        onEvidenceIdChange={setReplyEvidenceId}
        onLink={() => void linkReplyEvidence()}
      />

      <WebLogAnalysisPanel
        assumeYear={webLogAssumeYear}
        running={webLogAnalysisRunning}
        result={webLogAnalysisResult}
        onAssumeYearChange={setWebLogAssumeYear}
        onPreview={() => void executeWebLogAnalysis(false)}
        onCommit={() => void executeWebLogAnalysis(true)}
      />

      <LinuxQuickTriagePanel
        assumeYear={linuxTriageAssumeYear}
        running={linuxTriageAnalysisRunning}
        result={linuxTriageAnalysisResult}
        onAssumeYearChange={setLinuxTriageAssumeYear}
        onPreview={() => void executeLinuxTriageAnalysis(false)}
        onCommit={() => void executeLinuxTriageAnalysis(true)}
      />

      <InvestigationHandoffPanel caseId={notebook.case_id} />

      <CaseEvidenceBundlePanel
        loading={evidenceBundleSaving}
        result={
          evidenceBundleResult?.case_id === notebook.case_id ? evidenceBundleResult : null
        }
        history={
          evidenceBundleList?.case_id === notebook.case_id ? evidenceBundleList : null
        }
        listLoading={evidenceBundleListLoading}
        onExport={() => void exportEvidenceBundle()}
        onRefresh={() => void refreshEvidenceBundles()}
        onArtifact={openArtifact}
      />

      <CaseArchiveExportPanel
        loading={caseArchiveExporting}
        result={caseArchiveExportResult}
        archives={caseArchiveList}
        listLoading={caseArchiveListLoading}
        onExport={() => void exportArchive()}
        onRefresh={() => void refreshCaseArchives()}
      />

      <InvestigationReviewPanel
        loading={investigationReviewSaving}
        result={investigationReviewResult}
        onExport={() => void exportInvestigationReview()}
      />

      <FinalReportDraftPanel
        variant={finalReportVariant}
        saving={finalReportSaving}
        result={finalReportResult}
        onVariantChange={setFinalReportVariant}
        onGenerate={(format) => void generateFinalReport(format)}
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={12}>
          <TimelineHighlightsPanel events={notebook.timeline_highlights} />
        </Col>
        <Col xs={24} xl={12}>
          <AdvisoryTaskDraftPanel
            caseId={notebook.case_id}
            drafts={notebook.advisory_task_drafts}
            onChanged={onChanged}
          />
        </Col>
      </Row>

      <EvidenceCommandsPanel
        evidence={notebook.recent_evidence}
        commands={notebook.recent_commands}
        onArtifact={openArtifact}
      />

      <ArtifactViewerDrawer
        caseId={notebook.case_id}
        open={artifactOpen}
        request={artifactRequest}
        onClose={() => setArtifactOpen(false)}
      />
    </Space>
  );
}

function EvidencePackPanel({
  query,
  loading,
  result,
  onQueryChange,
  onRetrieve
}: {
  query: string;
  loading: boolean;
  result: EvidencePackResponse | null;
  onQueryChange: (value: string) => void;
  onRetrieve: () => void;
}) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.evidencePackTitle")}</Typography.Title>
        <Tag color="gold">advisory / not confirmed</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.evidencePackBoundaryTitle")}
        description={t("notebook.evidencePackBoundaryDescription")}
      />
      <Space direction="vertical" size={12} className="full-width">
        <Space wrap>
          <Input
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            placeholder={t("notebook.evidencePackPlaceholder")}
            style={{ width: 420 }}
          />
          <Button
            type="primary"
            loading={loading}
            disabled={!query.trim()}
            onClick={onRetrieve}
          >
            {t("notebook.evidencePackRetrieve")}
          </Button>
        </Space>
        {result ? (
          <Space direction="vertical" size={8} className="full-width">
            <Space wrap>
              <Tag color="blue">{result.results.length} results</Tag>
              <Tag>{result.schema_version}</Tag>
              <Tag>{result.query}</Tag>
            </Space>
            <List
              size="small"
              dataSource={result.results}
              locale={{ emptyText: t("notebook.evidencePackResultsEmpty") }}
              renderItem={(item) => (
                <List.Item>
                  <Space direction="vertical" size={4} className="full-width">
                    <Space wrap>
                      <Tag color="blue">#{item.rank}</Tag>
                      <Tag>score {item.score}</Tag>
                      <Tag>{item.source_type}</Tag>
                      <Typography.Text copyable>{item.source_ref}</Typography.Text>
                      <Tag>{item.advisory ? "advisory" : "not advisory"}</Tag>
                      <Tag>{item.confirmed_fact ? "confirmed" : "not confirmed"}</Tag>
                    </Space>
                    <Typography.Text copyable className="path-text">
                      {item.rel_path}
                    </Typography.Text>
                    <pre className="command-text-block artifact-content-block">
                      {item.snippet}
                    </pre>
                    <Space wrap>
                      {item.evidence_ids.map((evidenceId) => (
                        <Tag color="blue" key={evidenceId}>
                          {evidenceId}
                        </Tag>
                      ))}
                    </Space>
                  </Space>
                </List.Item>
              )}
            />
          </Space>
        ) : (
          <Empty description={t("notebook.evidencePackEmpty")} />
        )}
      </Space>
    </div>
  );
}

function CaseEvidenceBundlePanel({
  loading,
  result,
  history,
  listLoading,
  onExport,
  onRefresh,
  onArtifact
}: {
  loading: boolean;
  result: CaseEvidenceBundleResponse | null;
  history: CaseEvidenceBundleListResponse | null;
  listLoading: boolean;
  onExport: () => void;
  onRefresh: () => void;
  onArtifact: (request: ArtifactViewRequest) => void;
}) {
  const { t } = useI18n();
  const downloadHref = (
    bundleId: string,
    artifact: CaseEvidenceBundleDownloadArtifact
  ) => caseEvidenceBundleDownloadUrl(history?.case_id ?? "", bundleId, artifact);

  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.bundleTitle")}</Typography.Title>
        <Tag color="blue">ZIP + manifest</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.bundleBoundaryTitle")}
        description={t("notebook.bundleBoundaryDescription")}
      />
      <Button type="primary" loading={loading} onClick={onExport}>
        {t("notebook.bundleExport")}
      </Button>
      {result && (
        <Space direction="vertical" size={8} className="full-width">
          <Space wrap>
            <Tag color="blue">{result.bundle_id}</Tag>
            <Tag>{result.included_file_count} copied</Tag>
            <Tag>{result.manifest_only_count} manifest_only</Tag>
            <Tag>{result.audit.action_type}</Tag>
          </Space>
          <Typography.Text copyable className="path-text">
            ZIP: {result.zip_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            ZIP SHA256: {result.zip_sha256}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            Manifest JSON: {result.manifest_json_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            Manifest MD: {result.manifest_md_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            Manifest SHA256: {result.manifest_json_sha256}
          </Typography.Text>
          {result.warnings.length > 0 && (
            <Alert
              type="warning"
              showIcon
              message={t("notebook.bundleWarnings")}
              description={result.warnings.join("；")}
            />
          )}
        </Space>
      )}
      <Divider />
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.bundleHistory")}</Typography.Title>
        <Button loading={listLoading} onClick={onRefresh}>
          {t("notebook.refreshAction")}
        </Button>
      </div>
      <Typography.Text type="secondary" className="path-text">
        Root: {history?.bundle_root_rel_path ?? "cases/<case_id>/exports/bundles"}
      </Typography.Text>
      {history && history.bundles.length > 0 ? (
        <List
          size="small"
          dataSource={history.bundles}
          renderItem={(item) => {
            const ready = item.status === "ready";
            return (
              <List.Item>
                <Space direction="vertical" size={4} className="full-width">
                  <Space wrap>
                    <Tag color="blue">{item.bundle_id}</Tag>
                    <Tag color={ready ? "green" : "orange"}>
                      {t("notebook.bundleStatus", { status: item.status })}
                    </Tag>
                    {item.created_at && <Tag>{item.created_at}</Tag>}
                    <Tag>{item.included_file_count} copied</Tag>
                    <Tag>{item.manifest_only_count} manifest_only</Tag>
                    <Tag>
                      download_verifies_sha256={String(item.download_verifies_sha256)}
                    </Tag>
                  </Space>
                  <Typography.Text copyable className="path-text">
                    ZIP: {item.zip_rel_path || "unavailable"}
                  </Typography.Text>
                  <Typography.Text copyable className="path-text">
                    ZIP SHA256: {item.zip_sha256 || "unverified"}
                  </Typography.Text>
                  {item.audit_id && (
                    <Typography.Text copyable className="path-text">
                      Audit: {item.audit_id}
                    </Typography.Text>
                  )}
                  {item.warnings.length > 0 && (
                    <Alert type="warning" showIcon message={item.warnings.join("；")} />
                  )}
                  <Space wrap>
                    <Button
                      disabled={!item.manifest_json_rel_path}
                      onClick={() =>
                        onArtifact({
                          ref_type: "rel_path",
                          ref: item.manifest_json_rel_path,
                          artifact: "file"
                        })
                      }
                    >
                      {t("notebook.previewManifestJson")}
                    </Button>
                    <Button
                      disabled={!item.manifest_md_rel_path}
                      onClick={() =>
                        onArtifact({
                          ref_type: "rel_path",
                          ref: item.manifest_md_rel_path,
                          artifact: "file"
                        })
                      }
                    >
                      {t("notebook.previewManifestMd")}
                    </Button>
                    <Button
                      disabled={!ready}
                      href={downloadHref(item.bundle_id, "manifest_json")}
                      target="_blank"
                    >
                      {t("notebook.downloadManifestJson")}
                    </Button>
                    <Button
                      disabled={!ready}
                      href={downloadHref(item.bundle_id, "manifest_md")}
                      target="_blank"
                    >
                      {t("notebook.downloadManifestMd")}
                    </Button>
                    <Button
                      type="primary"
                      disabled={!ready}
                      href={downloadHref(item.bundle_id, "zip")}
                      target="_blank"
                    >
                      {t("notebook.downloadZip")}
                    </Button>
                  </Space>
                </Space>
              </List.Item>
            );
          }}
        />
      ) : (
        <Empty description={t("notebook.bundleHistoryEmpty")} />
      )}
    </div>
  );
}

function CaseArchiveExportPanel({
  loading,
  result,
  archives,
  listLoading,
  onExport,
  onRefresh
}: {
  loading: boolean;
  result: CaseArchiveExportResponse | null;
  archives: CaseArchiveListResponse | null;
  listLoading: boolean;
  onExport: () => void;
  onRefresh: () => void;
}) {
  const { t } = useI18n();
  const downloadHref = (
    archiveId: string,
    artifact: CaseArchiveDownloadArtifact
  ) => caseArchiveDownloadUrl(archives?.case_id ?? "", archiveId, artifact);

  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.archiveTitle")}</Typography.Title>
        <Tag color="purple">full workspace ZIP</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.archiveBoundaryTitle")}
        description={t("notebook.archiveBoundaryDescription")}
      />
      <Button type="primary" loading={loading} onClick={onExport}>
        {t("notebook.archiveExport")}
      </Button>
      {result ? (
        <Space direction="vertical" size={6} className="full-width result-block">
          <Space wrap>
            <Tag color="purple">{result.archive_id}</Tag>
            <Tag>{result.file_count} files</Tag>
            <Tag>{result.audit.action_type}</Tag>
          </Space>
          <Typography.Text copyable className="path-text">
            ZIP: {result.zip_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            Manifest: {result.manifest_json_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            SHA256: {result.zip_sha256}
          </Typography.Text>
        </Space>
      ) : (
        <Empty description={t("notebook.archiveEmpty")} />
      )}
      <Divider />
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.archiveHistory")}</Typography.Title>
        <Button loading={listLoading} onClick={onRefresh}>
          {t("notebook.refreshAction")}
        </Button>
      </div>
      <Typography.Text type="secondary" className="path-text">
        Root: {archives?.archive_root_rel_path ?? "exports/case-archives"}
      </Typography.Text>
      {archives && archives.archives.length > 0 ? (
        <List
          size="small"
          dataSource={archives.archives}
          renderItem={(item) => (
            <List.Item>
              <Space direction="vertical" size={4} className="full-width">
                <Space wrap>
                  <Tag color="purple">{item.archive_id}</Tag>
                  <Tag color={item.status === "ready" ? "green" : "orange"}>
                    {t("notebook.archiveStatus", { status: item.status })}
                  </Tag>
                  {item.created_at && <Tag>{item.created_at}</Tag>}
                  <Tag>{item.file_count} files</Tag>
                  <Tag>{item.total_bytes} bytes</Tag>
                </Space>
                <Typography.Text copyable className="path-text">
                  ZIP: {item.zip_rel_path}
                </Typography.Text>
                <Typography.Text copyable className="path-text">
                  ZIP SHA256: {item.zip_sha256 || "missing"}
                </Typography.Text>
                <Typography.Text copyable className="path-text">
                  manifest.json: {item.manifest_json_rel_path}
                </Typography.Text>
                <Typography.Text copyable className="path-text">
                  manifest.md: {item.manifest_md_rel_path}
                </Typography.Text>
                {item.warnings.length > 0 && (
                  <Alert type="warning" showIcon message={item.warnings.join("；")} />
                )}
                <Space wrap>
                  <Button href={downloadHref(item.archive_id, "manifest_json")} target="_blank">
                    manifest.json
                  </Button>
                  <Button href={downloadHref(item.archive_id, "manifest_md")} target="_blank">
                    manifest.md
                  </Button>
                  <Button
                    type="primary"
                    href={downloadHref(item.archive_id, "zip")}
                    target="_blank"
                  >
                    {t("notebook.downloadZip")}
                  </Button>
                </Space>
              </Space>
            </List.Item>
          )}
        />
      ) : (
        <Empty description={t("notebook.archiveHistoryEmpty")} />
      )}
    </div>
  );
}

function InvestigationReviewPanel({
  loading,
  result,
  onExport
}: {
  loading: boolean;
  result: InvestigationReviewResponse | null;
  onExport: () => void;
}) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.reviewTitle")}</Typography.Title>
        <Tag color="gold">JSON + Markdown</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.reviewBoundaryTitle")}
        description={t("notebook.reviewBoundaryDescription")}
      />
      <Button type="primary" loading={loading} onClick={onExport}>
        {t("notebook.reviewGenerate")}
      </Button>
      {result && (
        <Space direction="vertical" size={8} className="full-width">
          <Space wrap>
            <Tag color="blue">{result.review_id}</Tag>
            <Tag>{result.summary.trace_path_count} trace paths</Tag>
            <Tag>{result.summary.timeline_highlight_count} timeline</Tag>
            <Tag color="green">{result.summary.confirmed_fact_count} confirmed</Tag>
            <Tag color="gold">{result.summary.hypothesis_count} not confirmed</Tag>
            <Tag>{result.audit.action_type}</Tag>
          </Space>
          <Typography.Text copyable className="path-text">
            JSON: {result.json_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            Markdown: {result.md_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            JSON SHA256: {result.json_sha256}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            Markdown SHA256: {result.md_sha256}
          </Typography.Text>
          <Typography.Text type="secondary">
            {t("notebook.reviewRenderingBoundary")}
          </Typography.Text>
          {result.warnings.length > 0 && (
            <Alert
              type="warning"
              showIcon
              message={t("notebook.reviewWarnings")}
              description={result.warnings.join("；")}
            />
          )}
        </Space>
      )}
    </div>
  );
}

function FinalReportDraftPanel({
  variant,
  saving,
  result,
  onVariantChange,
  onGenerate
}: {
  variant: ReportVariant;
  saving: "markdown" | "docx" | "pdf" | null;
  result: {
    format: "markdown" | "docx" | "pdf";
    payload:
      | SaveFinalReportDraftResponse
      | SaveFinalReportDocxResponse
      | SaveFinalReportPdfResponse;
  } | null;
  onVariantChange: (value: ReportVariant) => void;
  onGenerate: (format: "markdown" | "docx" | "pdf") => void;
}) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.reportTitle")}</Typography.Title>
        <Tag color="blue">{t("notebook.reportDraftTag")}</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.reportBoundaryTitle")}
        description={t("notebook.reportBoundaryDescription")}
      />
      <Space direction="vertical" size={12} className="full-width">
        <Space wrap>
          <Typography.Text strong>{t("notebook.reportTemplate")}</Typography.Text>
          <Button
            type={variant === "full" ? "primary" : "default"}
            onClick={() => onVariantChange("full")}
          >
            Full
          </Button>
          <Button
            type={variant === "brief" ? "primary" : "default"}
            onClick={() => onVariantChange("brief")}
          >
            Brief
          </Button>
          <Button loading={saving === "markdown"} onClick={() => onGenerate("markdown")}>
            {t("notebook.generateMarkdown")}
          </Button>
          <Button loading={saving === "docx"} onClick={() => onGenerate("docx")}>
            {t("notebook.generateDocx")}
          </Button>
          <Button loading={saving === "pdf"} onClick={() => onGenerate("pdf")}>
            {t("notebook.generatePdf")}
          </Button>
        </Space>
        {result ? (
          <Space direction="vertical" size={6} className="full-width">
            <Space wrap>
              <Tag>{result.format}</Tag>
              <Tag>{result.payload.variant}</Tag>
              <Tag>{result.payload.schema_version}</Tag>
              <Tag>{result.payload.audit.action_type}</Tag>
            </Space>
            <Typography.Text copyable>{result.payload.report_id}</Typography.Text>
            <Typography.Text copyable className="path-text">
              {result.payload.rel_path}
            </Typography.Text>
            <Typography.Text copyable className="path-text">
              SHA256: {result.payload.sha256}
            </Typography.Text>
          </Space>
        ) : (
          <Empty description={t("notebook.reportEmpty")} />
        )}
      </Space>
    </div>
  );
}

function CustomerRequestPackPanel({
  blockerCount,
  loading,
  result,
  onGenerate
}: {
  blockerCount: number;
  loading: boolean;
  result: CustomerRequestPackResponse | null;
  onGenerate: () => void;
}) {
  const { t } = useI18n();
  const preview = result?.markdown.split("\n").slice(0, 18).join("\n") ?? "";
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.requestPackTitle")}</Typography.Title>
        <Tag color={blockerCount > 0 ? "orange" : "green"}>{blockerCount} blockers</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.requestPackBoundaryTitle")}
        description={t("notebook.requestPackBoundaryDescription")}
      />
      <Button type="primary" loading={loading} onClick={onGenerate}>
        {t("notebook.requestPackGenerate")}
      </Button>
      {result && (
        <Space direction="vertical" size={8} className="full-width">
          <Space wrap>
            <Tag color="blue">{result.pack.items.length} items</Tag>
            <Tag>{result.audit.action_type}</Tag>
          </Space>
          <Typography.Text copyable className="path-text">
            Markdown: {result.md_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            JSON: {result.json_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            SHA256: {result.md_sha256}
          </Typography.Text>
          <pre className="command-text-block artifact-content-block">{preview}</pre>
        </Space>
      )}
    </div>
  );
}

function BlockerRecoveryPanel({
  blockers,
  taskId,
  evidenceId,
  loading,
  result,
  onTaskIdChange,
  onEvidenceIdChange,
  onLink
}: {
  blockers: CaseNotebookResponse["blockers"];
  taskId: string;
  evidenceId: string;
  loading: boolean;
  result: BlockerRecoveryLinkResponse | null;
  onTaskIdChange: (value: string) => void;
  onEvidenceIdChange: (value: string) => void;
  onLink: () => void;
}) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.recoveryTitle")}</Typography.Title>
        <Tag>{blockers.length} blockers</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.recoveryBoundaryTitle")}
        description={t("notebook.recoveryBoundaryDescription")}
      />
      <Space direction="vertical" size={8} className="full-width">
        <Space wrap>
          <Input
            placeholder={t("notebook.recoveryTaskPlaceholder")}
            value={taskId}
            onChange={(event) => onTaskIdChange(event.target.value)}
            style={{ width: 280 }}
          />
          <Input
            placeholder={t("notebook.recoveryEvidencePlaceholder")}
            value={evidenceId}
            onChange={(event) => onEvidenceIdChange(event.target.value)}
            style={{ width: 280 }}
          />
          <Button type="primary" loading={loading} onClick={onLink}>
            {t("notebook.recoveryLink")}
          </Button>
        </Space>
        {blockers.length > 0 && (
          <Space wrap>
            {blockers.map((blocker) => (
              <Tag
                key={`${blocker.task_id || blocker.type}-${blocker.message}`}
                color="orange"
                onClick={() => blocker.task_id && onTaskIdChange(blocker.task_id)}
              >
                {blocker.task_id || blocker.type}
              </Tag>
            ))}
          </Space>
        )}
        {result && (
          <Space direction="vertical" size={8} className="full-width">
            <Space wrap>
              <Tag color="blue">{result.link.link_id}</Tag>
              <Tag>{result.audit.action_type}</Tag>
              <Tag color={result.link.resume_hint.can_resume ? "green" : "default"}>
                resume={String(result.link.resume_hint.can_resume)}
              </Tag>
            </Space>
            <Typography.Text copyable className="path-text">
              Link: {result.rel_path}
            </Typography.Text>
            <Typography.Text copyable className="path-text">
              SHA256: {result.sha256}
            </Typography.Text>
            <Typography.Text>{result.link.resume_hint.reason}</Typography.Text>
            <pre className="command-text-block artifact-content-block">
              {JSON.stringify(result.link.resume_hint.recommended_payload, null, 2)}
            </pre>
          </Space>
        )}
      </Space>
    </div>
  );
}

function WebLogAnalysisPanel({
  assumeYear,
  running,
  result,
  onAssumeYearChange,
  onPreview,
  onCommit
}: {
  assumeYear: number;
  running: "preview" | "commit" | null;
  result: WebLogAnalysisResponse | null;
  onAssumeYearChange: (value: number) => void;
  onPreview: () => void;
  onCommit: () => void;
}) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.webLogTitle")}</Typography.Title>
        <Tag color="gold">advisory / not confirmed</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.webLogBoundaryTitle")}
        description={t("notebook.webLogBoundaryDescription")}
      />
      <Space direction="vertical" size={12} className="full-width">
        <Space wrap>
          <Space.Compact>
            <Input
              value="assume_year"
              readOnly
              tabIndex={-1}
              aria-hidden="true"
              style={{ width: 112 }}
            />
            <InputNumber
              min={1970}
              max={2100}
              value={assumeYear}
              aria-label="assume_year"
              onChange={(value) =>
                onAssumeYearChange(Number(value || new Date().getUTCFullYear()))
              }
              style={{ width: 112 }}
            />
          </Space.Compact>
          <Button
            loading={running === "preview"}
            disabled={running !== null}
            onClick={onPreview}
          >
            {t("notebook.webLogPreview")}
          </Button>
          <Button
            type="primary"
            loading={running === "commit"}
            disabled={running !== null}
            onClick={onCommit}
          >
            {t("notebook.webLogCommit")}
          </Button>
        </Space>

        {result ? (
          <Space direction="vertical" size={10} className="full-width">
            <Space wrap>
              <Tag color="blue">{result.summary.web_event_count} Web events</Tag>
              <Tag color="blue">{result.summary.auth_event_count} Auth events</Tag>
              <Tag color="orange">{result.summary.finding_count} findings</Tag>
              <Tag color="purple">{result.summary.correlation_count} correlations</Tag>
              <Tag>{result.commit ? "committed" : "preview"}</Tag>
            </Space>
            {result.artifact && (
              <Space direction="vertical" size={4} className="full-width">
                <Typography.Text copyable className="path-text">
                  Artifact: {result.artifact.rel_path}
                </Typography.Text>
                <Typography.Text copyable className="path-text">
                  SHA256: {result.artifact.sha256}
                </Typography.Text>
              </Space>
            )}
            <List
              size="small"
              dataSource={result.findings}
              locale={{ emptyText: t("notebook.findingEmpty") }}
              renderItem={(finding) => (
                <List.Item>
                  <Space direction="vertical" size={4} className="full-width">
                    <Space wrap>
                      <Tag color="orange">{finding.kind}</Tag>
                      <Tag>{finding.source_ip}</Tag>
                      <Tag>{finding.severity}</Tag>
                      <Tag>{finding.advisory ? "advisory" : "fact"}</Tag>
                      <Tag>{finding.confirmed_fact ? "confirmed" : "not confirmed"}</Tag>
                    </Space>
                    <Typography.Text>{finding.reason}</Typography.Text>
                    <Space wrap>
                      {finding.evidence_ids.map((evidenceId) => (
                        <Tag color="blue" key={evidenceId}>
                          {evidenceId}
                        </Tag>
                      ))}
                    </Space>
                  </Space>
                </List.Item>
              )}
            />
            <List
              size="small"
              dataSource={result.correlations}
              locale={{ emptyText: t("notebook.correlationEmpty") }}
              renderItem={(correlation) => (
                <List.Item>
                  <Space direction="vertical" size={4} className="full-width">
                    <Space wrap>
                      <Tag color="purple">{correlation.hypothesis_type}</Tag>
                      <Tag>{correlation.source_ip}</Tag>
                      <Tag>{correlation.confirmed_fact ? "confirmed" : "not confirmed"}</Tag>
                    </Space>
                    <Typography.Text>{correlation.reason}</Typography.Text>
                    <Space wrap>
                      {correlation.evidence_ids.map((evidenceId) => (
                        <Tag color="blue" key={evidenceId}>
                          {evidenceId}
                        </Tag>
                      ))}
                    </Space>
                  </Space>
                </List.Item>
              )}
            />
          </Space>
        ) : (
          <Empty description={t("notebook.webLogEmpty")} />
        )}
      </Space>
    </div>
  );
}

function LinuxQuickTriagePanel({
  assumeYear,
  running,
  result,
  onAssumeYearChange,
  onPreview,
  onCommit
}: {
  assumeYear: number;
  running: "preview" | "commit" | null;
  result: LinuxTriageAnalysisResponse | null;
  onAssumeYearChange: (value: number) => void;
  onPreview: () => void;
  onCommit: () => void;
}) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.linuxTitle")}</Typography.Title>
        <Tag color="gold">advisory / not confirmed</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.linuxBoundaryTitle")}
        description={t("notebook.linuxBoundaryDescription")}
      />
      <Space direction="vertical" size={12} className="full-width">
        <Space wrap>
          <Space.Compact>
            <Input
              value="assume_year"
              readOnly
              tabIndex={-1}
              aria-hidden="true"
              style={{ width: 112 }}
            />
            <InputNumber
              min={1970}
              max={2100}
              value={assumeYear}
              aria-label="assume_year"
              onChange={(value) =>
                onAssumeYearChange(Number(value || new Date().getUTCFullYear()))
              }
              style={{ width: 112 }}
            />
          </Space.Compact>
          <Button
            loading={running === "preview"}
            disabled={running !== null}
            onClick={onPreview}
          >
            {t("notebook.linuxPreview")}
          </Button>
          <Button
            type="primary"
            loading={running === "commit"}
            disabled={running !== null}
            onClick={onCommit}
          >
            {t("notebook.linuxCommit")}
          </Button>
        </Space>

        {result ? (
          <Space direction="vertical" size={10} className="full-width">
            <Space wrap>
              <Tag color="blue">{result.summary.process_count} processes</Tag>
              <Tag color="blue">
                {result.summary.network_connection_count} network
              </Tag>
              <Tag color="blue">{result.summary.cron_entry_count} cron</Tag>
              <Tag color="blue">{result.summary.systemd_unit_count} systemd</Tag>
              <Tag color="blue">{result.summary.auth_event_count} auth</Tag>
              <Tag color="orange">{result.summary.finding_count} findings</Tag>
              <Tag color="purple">
                {result.summary.hypothesis_count} hypotheses
              </Tag>
              <Tag>{result.commit ? "committed" : "preview"}</Tag>
            </Space>
            {result.audit && (
              <Space wrap>
                <Tag>{result.audit.action_type}</Tag>
                {result.audit.audit_id && <Tag>{result.audit.audit_id}</Tag>}
              </Space>
            )}
            {result.artifact && (
              <Space direction="vertical" size={4} className="full-width">
                <Typography.Text copyable className="path-text">
                  Artifact: {result.artifact.rel_path}
                </Typography.Text>
                <Typography.Text copyable className="path-text">
                  SHA256: {result.artifact.sha256}
                </Typography.Text>
              </Space>
            )}
            {result.warnings.length > 0 && (
              <Alert
                type="warning"
                showIcon
                message={t("notebook.linuxWarnings")}
                description={result.warnings.join("；")}
              />
            )}
            <List
              size="small"
              dataSource={result.findings}
              locale={{ emptyText: t("notebook.linuxFindingEmpty") }}
              renderItem={(finding) => (
                <List.Item>
                  <Space direction="vertical" size={4} className="full-width">
                    <Space wrap>
                      <Tag color="orange">{finding.kind}</Tag>
                      <Tag>{finding.severity}</Tag>
                      <Tag>{finding.advisory ? "advisory" : "fact"}</Tag>
                      <Tag>{finding.confirmed_fact ? "confirmed" : "not confirmed"}</Tag>
                    </Space>
                    <Typography.Text>{finding.reason}</Typography.Text>
                    <Space wrap>
                      {finding.evidence_ids.map((evidenceId) => (
                        <Tag color="blue" key={evidenceId}>
                          {evidenceId}
                        </Tag>
                      ))}
                    </Space>
                  </Space>
                </List.Item>
              )}
            />
            <List
              size="small"
              dataSource={result.hypotheses}
              locale={{ emptyText: t("notebook.linuxHypothesisEmpty") }}
              renderItem={(hypothesis) => (
                <List.Item>
                  <Space direction="vertical" size={4} className="full-width">
                    <Space wrap>
                      <Tag color="purple">{hypothesis.hypothesis_type}</Tag>
                      <Tag>{hypothesis.confirmed_fact ? "confirmed" : "not confirmed"}</Tag>
                    </Space>
                    <Typography.Text>{hypothesis.reason}</Typography.Text>
                    <Space wrap>
                      {hypothesis.evidence_ids.map((evidenceId) => (
                        <Tag color="blue" key={evidenceId}>
                          {evidenceId}
                        </Tag>
                      ))}
                    </Space>
                  </Space>
                </List.Item>
              )}
            />
          </Space>
        ) : (
          <Empty description={t("notebook.linuxEmpty")} />
        )}
      </Space>
    </div>
  );
}

function NotebookMetric({ title, value }: { title: string; value: number }) {
  return (
    <Col xs={24} sm={12} xl={6}>
      <div className="metric-card">
        <Statistic title={title} value={value} />
      </div>
    </Col>
  );
}

function WorkflowGuidancePanel({ notebook }: { notebook: CaseNotebookResponse }) {
  const { t } = useI18n();
  const guidance = notebook.workflow_guidance;
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.guidanceTitle")}</Typography.Title>
        <Space wrap>
          <Tag color="blue">
            {localizedNotebookPhase(guidance.current_phase, t)}
          </Tag>
          <Tag color="gold">advisory / not confirmed</Tag>
          <Tag>{guidance.schema_version}</Tag>
        </Space>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.guidanceBoundaryTitle")}
        description={t("notebook.guidanceBoundaryDescription")}
      />
      <Space direction="vertical" size={12} className="full-width">
        <Typography.Text>{localizedWorkflowSummary(notebook, t)}</Typography.Text>
        {guidance.required_inputs.length > 0 && (
          <Space wrap>
            <Typography.Text strong>{t("notebook.requiredInputs")}</Typography.Text>
            {guidance.required_inputs.map((item) => (
              <Tag color="orange" key={item.input_id ?? item.task_id}>
                {localizedRequiredInputTitle(item, t)}
              </Tag>
            ))}
          </Space>
        )}
        <List
          size="small"
          dataSource={guidance.recommended_next_actions}
          locale={{ emptyText: t("notebook.guidanceEmpty") }}
          renderItem={(action) => (
            <List.Item>
              <Space direction="vertical" size={4} className="full-width">
                <Space wrap>
                  <Tag color="blue">{action.action_type}</Tag>
                  <Tag>priority {action.priority}</Tag>
                  <Tag>{action.requires_explicit_operator_action ? "manual action" : "automatic"}</Tag>
                  <Tag>{action.advisory ? "advisory" : "not advisory"}</Tag>
                  <Tag>{action.confirmed_fact ? "confirmed" : "not confirmed"}</Tag>
                </Space>
                <Typography.Text strong>
                  {localizedGuidanceTitle(action, t)}
                </Typography.Text>
                <Typography.Text type="secondary">
                  {localizedGuidanceReason(action, notebook, t)}
                </Typography.Text>
                <Space wrap>
                  {action.task_refs.map((taskId) => (
                    <Tag key={taskId}>{taskId}</Tag>
                  ))}
                  {action.evidence_refs.map((evidenceId) => (
                    <Tag color="blue" key={evidenceId}>
                      {evidenceId}
                    </Tag>
                  ))}
                  {action.context_refs.map((contextId) => (
                    <Tag color="purple" key={contextId}>
                      {contextId}
                    </Tag>
                  ))}
                </Space>
                {action.artifact_refs.length > 0 && (
                  <Space direction="vertical" size={2} className="full-width">
                    {action.artifact_refs.map((artifact) => (
                      <Typography.Text
                        copyable
                        className="path-text"
                        key={`${action.action_id}-${artifact.kind}-${artifact.rel_path}`}
                      >
                        {artifact.kind}: {artifact.rel_path}
                      </Typography.Text>
                    ))}
                  </Space>
                )}
              </Space>
            </List.Item>
          )}
        />
      </Space>
    </div>
  );
}

const CHECKLIST_STATUS_COLORS: Record<string, string> = {
  done: "green",
  active: "blue",
  pending: "default",
  manual_check: "gold"
};

function OperatorWorkflowChecklistPanel({
  notebook
}: {
  notebook: CaseNotebookResponse;
}) {
  const { t } = useI18n();
  const { openWorkspace } = useWorkspaceNavigation();
  const checklist = notebook.operator_checklist;
  const openChecklistTarget = (targetSection: string) => {
    if (isWorkspaceId(targetSection)) {
      openWorkspace(targetSection);
    }
  };

  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.checklistTitle")}</Typography.Title>
        <Space wrap>
          <Tag color="blue">{checklist.current_phase}</Tag>
          <Tag color="gold">advisory / not confirmed</Tag>
          <Tag>{checklist.schema_version}</Tag>
        </Space>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.checklistBoundaryTitle")}
        description={t("notebook.checklistBoundaryDescription")}
      />
      <Space direction="vertical" size={12} className="full-width">
        <Typography.Text>
          {localizedChecklistSummary(checklist, t)}
        </Typography.Text>
        <List
          size="small"
          dataSource={checklist.stages}
          locale={{ emptyText: t("notebook.checklistEmpty") }}
          renderItem={(stage) => (
            <List.Item>
              <Space direction="vertical" size={4} className="full-width">
                <Space wrap>
                  <Tag color={CHECKLIST_STATUS_COLORS[stage.status] ?? "default"}>
                    {localizedChecklistStatus(stage.status, t)}
                  </Tag>
                  <Typography.Text strong>
                    {localizedChecklistStageLabel(stage, t)}
                  </Typography.Text>
                  {stage.requires_operator_check && (
                    <Tag color="gold">
                      {t("notebook.checklist.manualCheck")}
                    </Tag>
                  )}
                  <Tag>
                    {stage.advisory
                      ? t("notebook.checklist.advisory")
                      : t("notebook.checklist.notAdvisory")}
                  </Tag>
                  <Tag>
                    {stage.confirmed_fact
                      ? t("notebook.checklist.confirmed")
                      : t("notebook.checklist.notConfirmed")}
                  </Tag>
                  {stage.target_panel && <Tag color="purple">{stage.target_panel}</Tag>}
                </Space>
                <Typography.Text type="secondary">
                  {localizedChecklistReason(stage, notebook, t)}
                </Typography.Text>
                <Typography.Text>
                  {localizedChecklistNextAction(stage, notebook, t)}
                </Typography.Text>
                <div>
                  <Button
                    size="small"
                    disabled={!isWorkspaceId(stage.target_section)}
                    onClick={() => openChecklistTarget(stage.target_section)}
                  >
                    {t("notebook.openWorkbench", {
                      label: localizedChecklistTargetLabel(stage, t)
                    })}
                  </Button>
                </div>
                <Space wrap>
                  {stage.task_refs.map((taskId) => (
                    <Tag key={`${stage.stage_id}-${taskId}`}>{taskId}</Tag>
                  ))}
                  {stage.evidence_refs.map((evidenceId) => (
                    <Tag color="blue" key={`${stage.stage_id}-${evidenceId}`}>
                      {evidenceId}
                    </Tag>
                  ))}
                  {stage.context_refs.map((contextId) => (
                    <Tag color="purple" key={`${stage.stage_id}-${contextId}`}>
                      {contextId}
                    </Tag>
                  ))}
                  {stage.audit_actions.map((action) => (
                    <Tag color="cyan" key={`${stage.stage_id}-${action}`}>
                      {action}
                    </Tag>
                  ))}
                </Space>
              </Space>
            </List.Item>
          )}
        />
      </Space>
    </div>
  );
}

function CurrentStatePanel({ notebook }: { notebook: CaseNotebookResponse }) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.currentState")}</Typography.Title>
        <Badge
          status="processing"
          text={t("notebook.nextTasks", {
            count: notebook.top_recommended_tasks.length
          })}
        />
      </div>
      <List
        size="small"
        dataSource={notebook.blockers}
        locale={{ emptyText: t("notebook.blockerEmpty") }}
        renderItem={(blocker) => (
          <List.Item>
            <Space direction="vertical" size={4} className="full-width">
              <Space wrap>
                <Tag color="orange">{blocker.severity}</Tag>
                {blocker.task_id && <Typography.Text strong>{blocker.task_id}</Typography.Text>}
              </Space>
              <Typography.Text>{blocker.message}</Typography.Text>
              {blocker.evidence_ids.length > 0 && (
                <Space wrap>
                  {blocker.evidence_ids.map((evidenceId) => (
                    <Tag color="blue" key={evidenceId}>
                      {evidenceId}
                    </Tag>
                  ))}
                </Space>
              )}
            </Space>
          </List.Item>
        )}
      />
      <List
        size="small"
        dataSource={notebook.top_recommended_tasks}
        locale={{ emptyText: t("notebook.readyTaskEmpty") }}
        renderItem={(task) => (
          <List.Item>
            <Space direction="vertical" size={4} className="full-width">
              <Space wrap>
                <Tag>{task.status}</Tag>
                <Tag>{task.priority}</Tag>
                <Typography.Text strong>{task.task_id}</Typography.Text>
              </Space>
              <Typography.Text>{task.title}</Typography.Text>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

function RecentAiContextPanel({ notebook }: { notebook: CaseNotebookResponse }) {
  const { t } = useI18n();
  const context = notebook.recent_ai_context;
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.recentAiContext")}</Typography.Title>
        {context && <Tag>{context.status}</Tag>}
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message={t("notebook.aiContextBoundaryTitle")}
        description={t("notebook.aiContextBoundaryDescription")}
      />
      {context ? (
        <Space direction="vertical" size={6} className="full-width">
          <Typography.Text copyable>{context.context_id}</Typography.Text>
          <Typography.Text>{context.objective}</Typography.Text>
          {context.stop_summary && (
            <Typography.Text type="secondary">{context.stop_summary}</Typography.Text>
          )}
          <Typography.Text copyable className="path-text">
            {context.rel_path}
          </Typography.Text>
          <Space wrap>
            {context.advisory_fields.map((field) => (
              <Tag color="gold" key={field}>
                {field}
              </Tag>
            ))}
            {context.evidence_ids.map((evidenceId) => (
              <Tag color="blue" key={evidenceId}>
                {evidenceId}
              </Tag>
            ))}
          </Space>
        </Space>
      ) : (
        <Empty description={t("notebook.aiContextEmpty")} />
      )}
    </div>
  );
}

function TimelineHighlightsPanel({ events }: { events: CaseTimelineEvent[] }) {
  const { t } = useI18n();
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.timelineTitle")}</Typography.Title>
        <Tag>{events.length}</Tag>
      </div>
      <List
        size="small"
        dataSource={events}
        locale={{ emptyText: t("notebook.timelineEmpty") }}
        renderItem={(event) => (
          <List.Item>
            <Space direction="vertical" size={4} className="full-width">
              <Space wrap>
                <Tag>{event.kind}</Tag>
                <Typography.Text strong>{event.ref_id}</Typography.Text>
                {event.ts && <Typography.Text type="secondary">{event.ts}</Typography.Text>}
              </Space>
              <Typography.Text>{event.title}</Typography.Text>
              <Space wrap>
                {event.evidence_ids.map((evidenceId) => (
                  <Tag color="blue" key={evidenceId}>
                    {evidenceId}
                  </Tag>
                ))}
              </Space>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

function AdvisoryTaskDraftPanel({
  caseId,
  drafts,
  onChanged
}: {
  caseId: string;
  drafts: AdvisoryTaskDraft[];
  onChanged: () => void;
}) {
  const { t } = useI18n();
  const [creatingDraftId, setCreatingDraftId] = useState<string | null>(null);

  const submitDraft = async (draft: AdvisoryTaskDraft) => {
    setCreatingDraftId(draft.draft_id);
    try {
      await createTask(caseId, draft.create_payload);
      message.success(t("notebook.taskCreated"));
      onChanged();
    } catch (error) {
      message.error(error instanceof Error ? error.message : t("notebook.taskCreateFailed"));
    } finally {
      setCreatingDraftId(null);
    }
  };

  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>{t("notebook.taskDraftsTitle")}</Typography.Title>
        <Tag>{drafts.length}</Tag>
      </div>
      <Alert
        type="warning"
        showIcon
        className="workbench-alert"
        message={t("notebook.taskDraftBoundaryTitle")}
        description={t("notebook.taskDraftBoundaryDescription")}
      />
      <List
        size="small"
        dataSource={drafts}
        locale={{ emptyText: t("notebook.taskDraftEmpty") }}
        renderItem={(draft) => (
          <List.Item
            actions={[
              <Button
                key="create"
                size="small"
                type="primary"
                loading={creatingDraftId === draft.draft_id}
                onClick={() => void submitDraft(draft)}
              >
                {t("notebook.taskCreate")}
              </Button>
            ]}
          >
            <Space direction="vertical" size={4} className="full-width">
              <Typography.Text strong>{draft.title}</Typography.Text>
              <Space wrap>
                <Tag>{draft.source}</Tag>
                <Tag>{draft.source_ref}</Tag>
                <Tag>{String(draft.requires_explicit_create)}</Tag>
                {draft.evidence_ids.map((evidenceId) => (
                  <Tag color="blue" key={evidenceId}>
                    {evidenceId}
                  </Tag>
                ))}
              </Space>
            </Space>
          </List.Item>
        )}
      />
    </div>
  );
}

function EvidenceCommandsPanel({
  evidence,
  commands,
  onArtifact
}: {
  evidence: LoadedScenarioEvidence[];
  commands: CommandResult[];
  onArtifact: (request: ArtifactViewRequest) => void;
}) {
  const { t } = useI18n();
  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} xl={12}>
        <div className="panel">
          <div className="panel-heading">
            <Typography.Title level={5}>{t("notebook.evidenceAndCommands")}</Typography.Title>
            <Tag>{evidence.length} Evidence</Tag>
          </div>
          <List
            size="small"
            dataSource={evidence}
            locale={{ emptyText: t("notebook.recentEvidenceEmpty") }}
            renderItem={(item) => (
              <List.Item
                className="notebook-artifact-list-item"
                actions={[
                  <Button
                    key="raw"
                    size="small"
                    onClick={() =>
                      onArtifact({
                        ref_type: "evidence",
                        ref: item.evidence_id,
                        artifact: "raw"
                      })
                    }
                  >
                    {t("notebook.openRawEvidence")}
                  </Button>
                ]}
              >
                <Space direction="vertical" size={4} className="full-width">
                  <Space wrap>
                    <Tag color="blue">{item.evidence_id}</Tag>
                    <Tag>{item.source_type}</Tag>
                  </Space>
                  <Typography.Text className="path-text">
                    {item.stored_rel_path}
                  </Typography.Text>
                </Space>
              </List.Item>
            )}
          />
        </div>
      </Col>
      <Col xs={24} xl={12}>
        <div className="panel">
          <div className="panel-heading">
            <Typography.Title level={5}>{t("notebook.recentCommands")}</Typography.Title>
            <Tag>{commands.length}</Tag>
          </div>
          <List
            size="small"
            dataSource={commands}
            locale={{ emptyText: t("notebook.recentCommandEmpty") }}
            renderItem={(item) => (
              <List.Item
                className="notebook-artifact-list-item"
                actions={[
                  <Button
                    key="stdout"
                    size="small"
                    onClick={() =>
                      onArtifact({
                        ref_type: "command",
                        ref: item.command_id,
                        artifact: "stdout"
                      })
                    }
                  >
                    {t("notebook.openStdout")}
                  </Button>,
                  <Button
                    key="stderr"
                    size="small"
                    onClick={() =>
                      onArtifact({
                        ref_type: "command",
                        ref: item.command_id,
                        artifact: "stderr"
                      })
                    }
                  >
                    {t("notebook.openStderr")}
                  </Button>
                ]}
              >
                <Space direction="vertical" size={4} className="full-width">
                  <Space wrap>
                    <Tag color={item.exit_code === 0 ? "green" : "red"}>
                      exit {item.exit_code ?? "-"}
                    </Tag>
                    <Typography.Text strong>{item.command_id}</Typography.Text>
                    {item.evidence_id && <Tag color="blue">{item.evidence_id}</Tag>}
                  </Space>
                  <Typography.Text className="command-text-block">
                    {item.command_text}
                  </Typography.Text>
                  {item.stdout_rel_path && (
                    <Typography.Text copyable className="path-text">
                      stdout: {item.stdout_rel_path}
                    </Typography.Text>
                  )}
                </Space>
              </List.Item>
            )}
          />
        </div>
      </Col>
    </Row>
  );
}

export default InvestigationNotebook;
