import { useEffect, useRef, useState } from "react";
import { Alert, Button, Divider, Result, Skeleton, Space, Tag, Typography, message } from "antd";
import {
  AuditOutlined,
  FileDoneOutlined,
  FilePdfOutlined,
  FileWordOutlined,
  ReloadOutlined,
  SaveOutlined
} from "@ant-design/icons";
import {
  getCaseDossier,
  getCaseStatus,
  getSampleProgressNote,
  saveFinalReportDocx,
  saveFinalReportDraft,
  saveFinalReportPdf,
  saveInvestigationReview,
  saveProgressNoteArtifact,
  type CaseDeliveryReadinessAction,
  type CaseDossierResponse,
  type InvestigationReviewResponse
} from "../api/client";
import CaseDeliveryReadinessPanel from "../components/CaseDeliveryReadinessPanel";
import FinalReportDeliveryTrustPanel from "../components/FinalReportDeliveryTrustPanel";
import InvestigationHandoffPanel from "../components/InvestigationHandoffPanel";
import ResponseGuidancePanel from "../components/ResponseGuidancePanel";
import ReviewDeliveryTrustPanel from "../components/ReviewDeliveryTrustPanel";
import { useI18n } from "../i18n/I18nContext";
import {
  assertCaseIdentity,
  assertNestedCaseIdentity,
  CaseIdentityMismatchError,
  resolveHandoffGate
} from "../security/caseFencing";
import { useCaseContext } from "../state/CaseContext";

type ProgressSourceKey =
  | "report.source.sample"
  | "report.source.session"
  | "report.source.case"
  | "report.source.saved";

const HANDOFF_GATE_REASON_KEYS = {
  ready: "handoff.gate.ready",
  loading: "handoff.gate.loading",
  error: "handoff.gate.error",
  case_mismatch: "handoff.gate.caseMismatch",
  active_run: "handoff.waitForRunDescription",
  unknown_authority: "handoff.gate.authorityUnknown"
} as const;

function AiProgress() {
  const { caseId, latestProgressNote } = useCaseContext();
  const { t } = useI18n();
  const [markdown, setMarkdown] = useState("");
  const [sourceLabelKey, setSourceLabelKey] = useState<ProgressSourceKey>(
    "report.source.sample"
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dossier, setDossier] = useState<CaseDossierResponse | null>(null);
  const [dossierLoading, setDossierLoading] = useState(true);
  const [dossierError, setDossierError] = useState<string | null>(null);
  const [deliveryRefreshToken, setDeliveryRefreshToken] = useState(0);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [handoffOpenRequest, setHandoffOpenRequest] = useState(0);
  const [saving, setSaving] = useState(false);
  const [savedRelPath, setSavedRelPath] = useState("");
  const [reviewSaving, setReviewSaving] = useState(false);
  const [reviewResult, setReviewResult] = useState<InvestigationReviewResponse | null>(null);
  const [finalDraftSaving, setFinalDraftSaving] = useState(false);
  const [finalDraftRelPath, setFinalDraftRelPath] = useState("");
  const [finalDraftMarkdown, setFinalDraftMarkdown] = useState("");
  const [docxExporting, setDocxExporting] = useState(false);
  const [docxRelPath, setDocxRelPath] = useState("");
  const [docxSha256, setDocxSha256] = useState("");
  const [pdfExporting, setPdfExporting] = useState(false);
  const [pdfRelPath, setPdfRelPath] = useState("");
  const [pdfSha256, setPdfSha256] = useState("");
  const activeCaseRef = useRef(caseId);
  const progressRequestGeneration = useRef(0);
  const dossierRequestGeneration = useRef(0);
  activeCaseRef.current = caseId;

  const loadProgressNote = async (preferSessionNote = true) => {
    const targetCaseId = caseId;
    const requestId = ++progressRequestGeneration.current;
    const sessionNote =
      latestProgressNote?.caseId === targetCaseId
        ? latestProgressNote.markdown
        : "";
    if (preferSessionNote && sessionNote) {
      setMarkdown(sessionNote);
      setSourceLabelKey("report.source.session");
      setLoading(false);
      setError(null);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const status = assertNestedCaseIdentity(
        await getCaseStatus(targetCaseId),
        targetCaseId
      );
      if (
        progressRequestGeneration.current !== requestId ||
        activeCaseRef.current !== targetCaseId
      ) {
        return;
      }
      setMarkdown(status.progress_note_markdown);
      setSourceLabelKey("report.source.case");
    } catch (currentError) {
      if (
        progressRequestGeneration.current !== requestId ||
        activeCaseRef.current !== targetCaseId
      ) {
        return;
      }
      if (currentError instanceof CaseIdentityMismatchError) {
        setMarkdown("");
        setSourceLabelKey("report.source.case");
        setError(t("report.delivery.authorityMismatch"));
        setLoading(false);
        return;
      }
      try {
        const payload = await getSampleProgressNote();
        if (
          progressRequestGeneration.current !== requestId ||
          activeCaseRef.current !== targetCaseId
        ) {
          return;
        }
        setMarkdown(payload.markdown);
        setSourceLabelKey("report.source.sample");
      } catch {
        setError(
          currentError instanceof Error
            ? currentError.message
            : t("report.progressRequestFailed")
        );
      }
    } finally {
      if (
        progressRequestGeneration.current === requestId &&
        activeCaseRef.current === targetCaseId
      ) {
        setLoading(false);
      }
    }
  };

  const refreshDossier = async (targetCaseId = caseId) => {
    const requestId = ++dossierRequestGeneration.current;
    setDossierLoading(true);
    setDossierError(null);
    if (!targetCaseId.trim()) {
      setDossier(null);
      setDossierLoading(false);
      return;
    }
    try {
      const payload = await getCaseDossier(targetCaseId);
      if (
        dossierRequestGeneration.current !== requestId ||
        activeCaseRef.current !== targetCaseId
      ) {
        return;
      }
      if (payload.case_id !== targetCaseId) {
        throw new Error("Case delivery response does not match the Active Case.");
      }
      setDossier(payload);
    } catch (currentError) {
      if (
        dossierRequestGeneration.current !== requestId ||
        activeCaseRef.current !== targetCaseId
      ) {
        return;
      }
      setDossier(null);
      setDossierError(
        currentError instanceof Error
          ? currentError.message
          : t("report.delivery.unavailable")
      );
    } finally {
      if (
        dossierRequestGeneration.current === requestId &&
        activeCaseRef.current === targetCaseId
      ) {
        setDossierLoading(false);
      }
    }
  };

  useEffect(() => {
    progressRequestGeneration.current += 1;
    dossierRequestGeneration.current += 1;
    setMarkdown("");
    setSourceLabelKey("report.source.case");
    setError(null);
    setDossier(null);
    setDossierError(null);
    setDossierLoading(Boolean(caseId));
    setSavedRelPath("");
    setReviewResult(null);
    setFinalDraftRelPath("");
    setFinalDraftMarkdown("");
    setDocxRelPath("");
    setDocxSha256("");
    setPdfRelPath("");
    setPdfSha256("");
    setSaving(false);
    setReviewSaving(false);
    setFinalDraftSaving(false);
    setDocxExporting(false);
    setPdfExporting(false);
    setActionLoading(null);
    setHandoffOpenRequest(0);
    void loadProgressNote();
    void refreshDossier(caseId);
  }, [caseId, latestProgressNote]);

  const saveArtifact = async () => {
    const targetCaseId = caseId;
    setSaving(true);
    try {
      const result = assertCaseIdentity(
        await saveProgressNoteArtifact(targetCaseId),
        targetCaseId
      );
      if (activeCaseRef.current !== targetCaseId) return;
      setMarkdown(result.markdown);
      setSourceLabelKey("report.source.saved");
      setSavedRelPath(result.rel_path);
      message.success(t("report.progressSaveSuccess"));
    } catch (currentError) {
      if (activeCaseRef.current === targetCaseId) {
        message.error(
          currentError instanceof Error
            ? currentError.message
            : t("report.progressSaveFailed")
        );
      }
    } finally {
      if (activeCaseRef.current === targetCaseId) setSaving(false);
    }
  };

  const generateReview = async () => {
    const targetCaseId = caseId;
    setReviewSaving(true);
    setActionLoading("investigation_review_generate");
    try {
      const result = assertCaseIdentity(
        await saveInvestigationReview(targetCaseId),
        targetCaseId
      );
      if (activeCaseRef.current !== targetCaseId) return;
      setReviewResult(result);
      window.dispatchEvent(
        new CustomEvent("traceusb:review-saved", {
          detail: { caseId: targetCaseId, reviewId: result.review_id }
        })
      );
      setDeliveryRefreshToken((value) => value + 1);
      await refreshDossier(targetCaseId);
      message.success(t("notebook.reviewGenerated"));
    } catch (currentError) {
      if (activeCaseRef.current === targetCaseId) {
        message.error(
          currentError instanceof Error
            ? currentError.message
            : t("notebook.reviewFailed")
        );
      }
    } finally {
      if (activeCaseRef.current === targetCaseId) {
        setReviewSaving(false);
        setActionLoading(null);
      }
    }
  };

  const generateFinalDraft = async () => {
    const targetCaseId = caseId;
    setFinalDraftSaving(true);
    setActionLoading("final_report_draft_generate");
    try {
      const result = assertCaseIdentity(
        await saveFinalReportDraft(targetCaseId),
        targetCaseId
      );
      if (activeCaseRef.current !== targetCaseId) return;
      setFinalDraftMarkdown(result.markdown);
      setFinalDraftRelPath(result.rel_path);
      window.dispatchEvent(
        new CustomEvent("traceusb:final-report-saved", { detail: { caseId: targetCaseId } })
      );
      setDeliveryRefreshToken((value) => value + 1);
      await refreshDossier(targetCaseId);
      message.success(t("report.draftGenerateSuccess"));
    } catch (currentError) {
      if (activeCaseRef.current === targetCaseId) {
        message.error(
          currentError instanceof Error
            ? currentError.message
            : t("report.draftSaveFailed")
        );
      }
    } finally {
      if (activeCaseRef.current === targetCaseId) {
        setFinalDraftSaving(false);
        setActionLoading(null);
      }
    }
  };

  const exportFinalDraftDocx = async () => {
    const targetCaseId = caseId;
    setDocxExporting(true);
    setActionLoading("final_report_export");
    try {
      const result = assertCaseIdentity(
        await saveFinalReportDocx(targetCaseId),
        targetCaseId
      );
      if (activeCaseRef.current !== targetCaseId) return;
      setDocxRelPath(result.rel_path);
      setDocxSha256(result.sha256);
      window.dispatchEvent(
        new CustomEvent("traceusb:final-report-saved", { detail: { caseId: targetCaseId } })
      );
      setDeliveryRefreshToken((value) => value + 1);
      await refreshDossier(targetCaseId);
      message.success(t("report.docxSaved"));
    } catch (currentError) {
      if (activeCaseRef.current === targetCaseId) {
        message.error(
          currentError instanceof Error
            ? currentError.message
            : t("report.docxExportFailed")
        );
      }
    } finally {
      if (activeCaseRef.current === targetCaseId) {
        setDocxExporting(false);
        setActionLoading(null);
      }
    }
  };

  const exportFinalDraftPdf = async () => {
    const targetCaseId = caseId;
    setPdfExporting(true);
    setActionLoading("final_report_export");
    try {
      const result = assertCaseIdentity(
        await saveFinalReportPdf(targetCaseId),
        targetCaseId
      );
      if (activeCaseRef.current !== targetCaseId) return;
      setPdfRelPath(result.rel_path);
      setPdfSha256(result.sha256);
      window.dispatchEvent(
        new CustomEvent("traceusb:final-report-saved", { detail: { caseId: targetCaseId } })
      );
      setDeliveryRefreshToken((value) => value + 1);
      await refreshDossier(targetCaseId);
      message.success(t("report.pdfSaved"));
    } catch (currentError) {
      if (activeCaseRef.current === targetCaseId) {
        message.error(
          currentError instanceof Error
            ? currentError.message
            : t("report.pdfExportFailed")
        );
      }
    } finally {
      if (activeCaseRef.current === targetCaseId) {
        setPdfExporting(false);
        setActionLoading(null);
      }
    }
  };

  const handleDeliveryAction = (action: CaseDeliveryReadinessAction) => {
    switch (action.action_code) {
      case "investigation_review_generate":
        void generateReview();
        return;
      case "final_report_draft_generate":
        void generateFinalDraft();
        return;
      case "final_report_export":
        message.info(t("report.delivery.chooseFormat"));
        return;
      case "export_investigation_handoff":
        setHandoffOpenRequest((value) => value + 1);
        return;
      case "resolve_run_uncertainty":
      case "operator_review_delivery":
      default:
        message.info(t("report.delivery.operatorReview"));
    }
  };

  const handoffGate = resolveHandoffGate(
    dossier,
    caseId,
    dossierLoading,
    dossierError
  );

  const handleHandoffExported = (exportedCaseId: string) => {
    if (activeCaseRef.current !== exportedCaseId) {
      return;
    }
    setDeliveryRefreshToken((value) => value + 1);
    void refreshDossier(exportedCaseId);
  };

  return (
    <section className="page-section case-delivery-page" id="ai-progress">
      <div className="section-heading settings-heading">
        <div>
          <Typography.Text className="case-delivery-page-eyebrow">
            {t("report.delivery.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("report.delivery.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("report.delivery.subtitle")}
          </Typography.Text>
        </div>
        <Button
          icon={<ReloadOutlined />}
          loading={loading || dossierLoading}
          onClick={() => {
            void loadProgressNote(false);
            void refreshDossier();
          }}
        >
          {t("report.delivery.refresh")}
        </Button>
      </div>

      <Alert
        type="info"
        showIcon
        className="workbench-alert case-delivery-page-boundary"
        message={t(sourceLabelKey)}
        description={t("report.boundary", { caseId })}
      />

      <CaseDeliveryReadinessPanel
        caseId={caseId}
        dossier={dossier}
        loading={dossierLoading}
        error={dossierError}
        actionLoading={actionLoading}
        onRefresh={() => void refreshDossier()}
        onAction={handleDeliveryAction}
      />

      <div className="case-delivery-action-grid">
        <section className="panel case-delivery-actions" aria-label={t("report.delivery.actionsTitle")}>
          <div className="panel-heading">
            <div>
              <Typography.Title level={5}>{t("report.delivery.actionsTitle")}</Typography.Title>
              <Typography.Text type="secondary">
                {t("report.delivery.actionsDescription")}
              </Typography.Text>
            </div>
            <Tag color="blue">{t("report.delivery.explicitActions")}</Tag>
          </div>
          <Space wrap>
            <Button
              type="primary"
              icon={<AuditOutlined />}
              loading={reviewSaving}
              disabled={Boolean(actionLoading)}
              onClick={() => void generateReview()}
            >
              {t("console.dossier.readiness.action.review")}
            </Button>
            <Button
              icon={<FileDoneOutlined />}
              loading={finalDraftSaving}
              disabled={Boolean(actionLoading)}
              onClick={() => void generateFinalDraft()}
            >
              {t("report.generateDraft")}
            </Button>
            <Button
              icon={<FileWordOutlined />}
              loading={docxExporting}
              disabled={Boolean(actionLoading)}
              onClick={() => void exportFinalDraftDocx()}
            >
              {t("report.exportDocx")}
            </Button>
            <Button
              icon={<FilePdfOutlined />}
              loading={pdfExporting}
              disabled={Boolean(actionLoading)}
              onClick={() => void exportFinalDraftPdf()}
            >
              {t("report.exportPdf")}
            </Button>
            <Button
              icon={<SaveOutlined />}
              loading={saving}
              disabled={Boolean(actionLoading)}
              onClick={() => void saveArtifact()}
            >
              {t("report.saveArtifact")}
            </Button>
          </Space>
          <Alert
            type="warning"
            showIcon
            className="workbench-alert"
            message={t("report.delivery.notExecuted")}
            description={t("report.delivery.notExecutedDescription")}
          />
          {reviewResult && (
            <Alert
              type="success"
              showIcon
              message={t("notebook.reviewGenerated")}
              description={
                <Space direction="vertical" size={4}>
                  <Tag color="green">{reviewResult.review_id}</Tag>
                  <Typography.Text copyable className="path-text">
                    {reviewResult.json_rel_path}
                  </Typography.Text>
                  <Typography.Text copyable className="path-text">
                    {reviewResult.md_rel_path}
                  </Typography.Text>
                </Space>
              }
            />
          )}
          {savedRelPath && (
            <Alert
              type="success"
              showIcon
              message={t("report.progressSaved")}
              description={<Tag color="blue">{savedRelPath}</Tag>}
            />
          )}
          {finalDraftRelPath && (
            <Alert
              type="success"
              showIcon
              message={t("report.draftSaved")}
              description={<Tag color="green">{finalDraftRelPath}</Tag>}
            />
          )}
          {(docxRelPath || pdfRelPath) && (
            <Space direction="vertical" size={4} className="full-width">
              {docxRelPath && (
                <Typography.Text copyable className="path-text">
                  DOCX: {docxRelPath} · SHA256: {docxSha256}
                </Typography.Text>
              )}
              {pdfRelPath && (
                <Typography.Text copyable className="path-text">
                  PDF: {pdfRelPath} · SHA256: {pdfSha256}
                </Typography.Text>
              )}
            </Space>
          )}
        </section>

        <FinalReportDeliveryTrustPanel
          caseId={caseId}
          refreshToken={deliveryRefreshToken}
          compact
        />
      </div>

      <div className="case-delivery-trust-grid">
        <ReviewDeliveryTrustPanel caseId={caseId} refreshToken={deliveryRefreshToken} />
        <ResponseGuidancePanel caseId={caseId} refreshToken={deliveryRefreshToken} />
      </div>

      <div id="case-delivery-handoff">
        <InvestigationHandoffPanel
          caseId={caseId}
          openExportRequest={handoffOpenRequest}
          disabled={!handoffGate.enabled}
          disabledReason={t(HANDOFF_GATE_REASON_KEYS[handoffGate.reason])}
          onExported={handleHandoffExported}
        />
      </div>

      <div className="case-delivery-context-grid">
        <details className="panel case-delivery-details">
          <summary>{t("report.delivery.contextTitle")}</summary>
          {loading ? (
            <Skeleton active paragraph={{ rows: 7 }} />
          ) : error ? (
            <Result
              status="warning"
              title={t("report.loadFailed")}
              subTitle={error}
              extra={
                <Button type="primary" onClick={() => void loadProgressNote(false)}>
                  {t("report.retry")}
                </Button>
              }
            />
          ) : (
            <pre className="markdown-preview">{markdown}</pre>
          )}
        </details>
        {finalDraftMarkdown && (
          <details className="panel case-delivery-details" open>
            <summary>{t("report.draftPreview")}</summary>
            <pre className="markdown-preview">{finalDraftMarkdown}</pre>
          </details>
        )}
      </div>
      <Divider />
    </section>
  );
}

export default AiProgress;
