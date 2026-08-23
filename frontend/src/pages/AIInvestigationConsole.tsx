import { lazy, Suspense, useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Drawer,
  Empty,
  Input,
  List,
  Modal,
  Space,
  Tag,
  Typography,
  message as antdMessage
} from "antd";
import type { TextAreaRef } from "antd/es/input/TextArea";
import {
  CheckOutlined,
  CloseOutlined,
  ReloadOutlined,
  SendOutlined,
  UploadOutlined
} from "@ant-design/icons";
import {
  sendAgentChat,
  cancelAgentRun,
  getCaseDossier,
  getCaseFindings,
  getCaseMission,
  getSystemReadiness,
  getAgentRun,
  listAgentRuns,
  isAgentRunAccepted,
  listActionApprovals,
  listAgentAttachments,
  listAgentConfirmations,
  resolveActionApproval,
  resolveAgentConfirmation,
  uploadBundleEvidence,
  uploadAgentAttachment,
  type ActionApproval,
  type AgentConfirmation,
  type AgentArtifactRef,
  type AgentChatResponse,
  type AgentRunAccepted,
  type AgentRunHistoryResponse,
  type AgentRunStatus,
  type AgentToolCall,
  type ArtifactViewRequest,
  type CaseFinding,
  type CaseDossierResponse,
  type CaseFindingsResponse,
  type CaseMissionResponse,
  type StagedAttachment
} from "../api/client";
import ArtifactViewerDrawer from "../components/ArtifactViewerDrawer";
import AgentConversationTimeline from "../components/AgentConversationTimeline";
import {
  deriveBeginnerMaterialState,
  deriveBeginnerStartMode
} from "../components/beginnerInvestigationState";
import {
  deriveInvestigationNextStep,
  type InvestigationNextStepAction
} from "../components/investigationNextStep";
import InvestigationNextStepStrip from "../components/InvestigationNextStepStrip";
import CaseSituationBar from "../components/CaseSituationBar";
import type {
  AttachmentUploadItem,
  AttachmentUploadMode,
  ZipAttachmentIntent
} from "../components/ConversationAttachmentIntake";
import type { TurnMaterialSelection } from "../components/ConversationMaterialSurfaces";
import RuntimeFailureGuidance from "../components/RuntimeFailureGuidance";
import SafeMarkdown from "../components/SafeMarkdown";
import { useI18n } from "../i18n/I18nContext";
import type { I18nKey } from "../i18n/catalog";
import {
  localizeHandoffAction,
  localizeHandoffReason
} from "../i18n/handoffPresentation";
import { useCaseContext } from "../state/CaseContext";
import {
  getComposerDraft,
  MAX_COMPOSER_DRAFT_LENGTH,
  setComposerDraft
} from "../state/ComposerDraftStore";
import { deriveInvestigationObjectivePrefill } from "../state/investigationObjectivePrefill";
import {
  assertCaseIdentity,
  isCurrentReadFence,
  type AsyncReadFence
} from "../security/caseFencing";

interface ActionApprovalDecisionDraft {
  approval: ActionApproval;
  decision: "approved" | "rejected";
}

function readFence(
  caseId: string,
  lifecycleGeneration: number,
  readGeneration: number
): AsyncReadFence {
  return { caseId, lifecycleGeneration, readGeneration };
}

const MAX_ATTACHMENT_FILES_PER_INTAKE = 8;
const MAX_ATTACHMENT_FILE_BYTES = 100 * 1024 * 1024;
const MAX_ATTACHMENT_INTAKE_BYTES = 256 * 1024 * 1024;
const MAX_CONCURRENT_ATTACHMENT_UPLOADS = 2;

const LazyAttachmentUploadQueue = lazy(() =>
  import("../components/ConversationAttachmentIntake").then((module) => ({
    default: module.AttachmentUploadQueue
  }))
);
const LazyZipAttachmentIntentModal = lazy(() =>
  import("../components/ConversationAttachmentIntake").then((module) => ({
    default: module.ZipAttachmentIntentModal
  }))
);
const LazyCloudEvidenceEgressPanel = lazy(
  () => import("../components/CloudEvidenceEgressPanel")
);
const LazyConversationMaterialSurface = lazy(
  () => import("../components/ConversationMaterialSurfaces")
);
const LazyBeginnerInvestigationStart = lazy(
  () => import("../components/BeginnerInvestigationStart")
);
const ReviewDeliveryTrustPanel = lazy(
  () => import("../components/ReviewDeliveryTrustPanel")
);
const ResponseGuidancePanel = lazy(
  () => import("../components/ResponseGuidancePanel")
);
const FinalReportDeliveryTrustPanel = lazy(
  () => import("../components/FinalReportDeliveryTrustPanel")
);
const InvestigationHandoffPanel = lazy(
  () => import("../components/InvestigationHandoffPanel")
);

function turnGeneratedInvestigationReview(turn: AgentChatResponse | null | undefined) {
  return Boolean(
    turn?.tool_calls.some((call) => call.tool_name === "investigation_review_generate")
  );
}

function assertRunHistoryIdentity(
  history: AgentRunHistoryResponse,
  expectedCaseId: string
): AgentRunHistoryResponse {
  const trustedHistory = assertCaseIdentity(history, expectedCaseId);
  trustedHistory.runs.forEach((run) =>
    assertRunStatusIdentity(run, expectedCaseId)
  );
  return trustedHistory;
}

function assertRunStatusIdentity<T extends AgentRunStatus>(
  status: T,
  expectedCaseId: string
): T {
  const trustedStatus = assertCaseIdentity(status, expectedCaseId);
  if (trustedStatus.result) {
    assertCaseIdentity(trustedStatus.result, expectedCaseId);
  }
  return trustedStatus;
}

function turnMaterialKey(item: { kind: string; id: string }): string {
  return `${item.kind}:${item.id}`;
}

function attachmentTurnMaterial(
  attachment: StagedAttachment
): TurnMaterialSelection {
  return {
    kind: "attachment",
    id: attachment.attachment_id,
    label: attachment.original_filename,
    status: attachment.status
  };
}

function mergeTurnMaterials(
  current: TurnMaterialSelection[],
  additions: TurnMaterialSelection[]
): TurnMaterialSelection[] {
  const merged = [...current];
  for (const addition of additions) {
    const key = turnMaterialKey(addition);
    const existingIndex = merged.findIndex(
      (item) => turnMaterialKey(item) === key
    );
    if (existingIndex >= 0) {
      merged[existingIndex] = addition;
    } else if (merged.length < MAX_ATTACHMENT_FILES_PER_INTAKE) {
      merged.push(addition);
    }
  }
  return merged;
}

function AIInvestigationConsole() {
  const {
    caseId,
    caseBootstrap,
    pendingInvestigationObjective,
    clearPendingInvestigationObjective
  } = useCaseContext();
  const { t } = useI18n();
  const [messageApi, messageContextHolder] = antdMessage.useMessage();
  const [input, setInput] = useState(() => getComposerDraft(caseId));
  const [turns, setTurns] = useState<AgentChatResponse[]>([]);
  const [selectedTurnId, setSelectedTurnId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [inputRequired, setInputRequired] = useState(false);
  const [composerPlacementNoticeKey, setComposerPlacementNoticeKey] =
    useState<I18nKey | null>(null);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [historySummary, setHistorySummary] = useState<AgentRunHistoryResponse | null>(
    null
  );
  const [mission, setMission] = useState<CaseMissionResponse | null>(null);
  const [missionLoading, setMissionLoading] = useState(true);
  const [missionError, setMissionError] = useState<string | null>(null);
  const [nextStepRefreshing, setNextStepRefreshing] = useState(false);
  const [findings, setFindings] = useState<CaseFindingsResponse | null>(null);
  const [findingsLoading, setFindingsLoading] = useState(true);
  const [findingsError, setFindingsError] = useState<string | null>(null);
  const [dossier, setDossier] = useState<CaseDossierResponse | null>(null);
  const [dossierLoading, setDossierLoading] = useState(true);
  const [dossierError, setDossierError] = useState<string | null>(null);
  const [reviewRefreshToken, setReviewRefreshToken] = useState(0);
  const [responseGuidanceRefreshToken, setResponseGuidanceRefreshToken] = useState(0);
  const [activeRun, setActiveRun] = useState<AgentRunAccepted | AgentRunStatus | null>(
    null
  );
  const [cancelLoading, setCancelLoading] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [attachments, setAttachments] = useState<StagedAttachment[]>([]);
  const [turnMaterials, setTurnMaterials] = useState<TurnMaterialSelection[]>([]);
  const [attachmentLoading, setAttachmentLoading] = useState(false);
  const [attachmentError, setAttachmentError] = useState<string | null>(null);
  const [attachmentIntakeError, setAttachmentIntakeError] = useState<string | null>(
    null
  );
  const [attachmentUploads, setAttachmentUploads] = useState<AttachmentUploadItem[]>(
    []
  );
  const [attachmentDragActive, setAttachmentDragActive] = useState(false);
  const [pendingZipFiles, setPendingZipFiles] = useState<File[]>([]);
  const [zipAttachmentIntent, setZipAttachmentIntent] =
    useState<ZipAttachmentIntent>("archive");
  const [confirmations, setConfirmations] = useState<AgentConfirmation[]>([]);
  const [confirmationLoading, setConfirmationLoading] = useState(false);
  const [confirmationError, setConfirmationError] = useState<string | null>(null);
  const [resolvingConfirmationId, setResolvingConfirmationId] = useState<
    string | null
  >(null);
  const [continuationDraft, setContinuationDraft] = useState<string | null>(null);
  const [actionApprovals, setActionApprovals] = useState<ActionApproval[]>([]);
  const [actionApprovalLoading, setActionApprovalLoading] = useState(false);
  const [actionApprovalError, setActionApprovalError] = useState<string | null>(null);
  const [resolvingActionApprovalId, setResolvingActionApprovalId] = useState<
    string | null
  >(null);
  const [actionDecisionDraft, setActionDecisionDraft] =
    useState<ActionApprovalDecisionDraft | null>(null);
  const [operatorLabel, setOperatorLabel] = useState("");
  const [actionDecisionNote, setActionDecisionNote] = useState("");
  const [actionPolicyProfile, setActionPolicyProfile] = useState("unknown");
  const [taskDrawerOpen, setTaskDrawerOpen] = useState(false);
  const [findingArtifactOpen, setFindingArtifactOpen] = useState(false);
  const [findingArtifactRequest, setFindingArtifactRequest] =
    useState<ArtifactViewRequest | null>(null);
  const requestGeneration = useRef(0);
  const runGeneration = useRef(0);
  const attachmentGeneration = useRef(0);
  const confirmationGeneration = useRef(0);
  const actionApprovalGeneration = useRef(0);
  const nextStepRefreshGeneration = useRef(0);
  const missionReadGeneration = useRef(0);
  const historyReadGeneration = useRef(0);
  const attachmentReadGeneration = useRef(0);
  const confirmationReadGeneration = useRef(0);
  const actionApprovalReadGeneration = useRef(0);
  const composerInputRef = useRef<TextAreaRef>(null);
  const composerPanelRef = useRef<HTMLDivElement>(null);
  const attachmentInputRef = useRef<HTMLInputElement>(null);
  const attachmentUploadQueueRef = useRef<AttachmentUploadItem[]>([]);
  const activeAttachmentUploadCountRef = useRef(0);
  const evidenceBundleUploadActiveRef = useRef(false);
  const attachmentUploadSequenceRef = useRef(0);
  const attachmentDragDepthRef = useRef(0);
  const objectivePrefillCaseRef = useRef<string | null>(null);
  const runStreamRef = useRef<HTMLElement | null>(null);
  const historyLoadGeneration = useRef(0);
  const historyReadyGenerationRef = useRef(0);
  const historyReadyCaseRef = useRef<string | null>(null);
  const activeCaseRef = useRef(caseId);
  activeCaseRef.current = caseId;

  const latestTurn = turns[0] ?? null;
  const selectedTurn =
    turns.find((item) => item.turn_id === selectedTurnId) ?? latestTurn;
  const historyReady =
    !historyLoading &&
    historyReadyCaseRef.current === caseId &&
    historyReadyGenerationRef.current === historyLoadGeneration.current;
  const pendingConfirmations = confirmations.filter(
    (item) => item.status === "pending"
  );
  const pendingActionApprovals = actionApprovals.filter(
    (item) => item.status === "pending"
  );
  const attachmentIntakePending =
    pendingZipFiles.length > 0 ||
    attachmentUploads.some(
      (item) => item.status === "queued" || item.status === "uploading"
    );
  const confirmationAuthorityState = confirmationLoading
    ? "loading"
    : confirmationError
      ? "degraded"
      : "available";
  const actionApprovalAuthorityState = actionApprovalLoading
    ? "loading"
    : actionApprovalError
      ? "degraded"
      : "available";
  const actionPolicyDisplayName =
    actionPolicyProfile === "prototype_full_access"
      ? t("console.policy.prototypeFullAccess")
      : actionPolicyProfile === "commercial_5a"
        ? t("console.policy.commercial5a")
        : t("console.policy.unknown");
  const durableInvestigationObjective =
    caseBootstrap?.case_id === caseId &&
    caseBootstrap.status === "completed" &&
    caseBootstrap.completed
      ? caseBootstrap.bootstrap?.investigation_objective ?? ""
      : "";
  const beginnerStartMode = deriveBeginnerStartMode({
    caseId,
    historyReady,
    historyError: Boolean(historyError),
    turnCount: turns.length,
    activeRunCaseId: activeRun?.case_id ?? null,
    historyCaseId: historySummary?.case_id ?? null,
    historyIntegrityStatus:
      historySummary?.history_integrity_status ?? null,
    runs: historySummary?.runs ?? []
  });
  const beginnerMaterialState = deriveBeginnerMaterialState({
    caseId,
    mission,
    missionLoading,
    missionError: Boolean(missionError),
    attachments,
    attachmentLoading,
    attachmentError: Boolean(attachmentError),
    attachmentIntakePending,
    turnMaterials
  });
  const nextStepModel = deriveInvestigationNextStep({
    caseId,
    refreshing: nextStepRefreshing,
    mission,
    missionLoading,
    missionError: Boolean(missionError),
    history: historySummary,
    historyLoading,
    historyError: Boolean(historyError),
    historyReady,
    activeRun,
    attachments,
    attachmentLoading,
    attachmentError: Boolean(attachmentError),
    attachmentIntakePending,
    pendingConfirmationCount: pendingConfirmations.length,
    confirmationAuthorityState,
    pendingApprovalCount: pendingActionApprovals.length,
    approvalAuthorityState: actionApprovalAuthorityState
  });

  const refreshMission = async (
    generation = requestGeneration.current,
    targetCaseId = caseId
  ) => {
    const readGeneration = missionReadGeneration.current + 1;
    missionReadGeneration.current = readGeneration;
    let payload: CaseMissionResponse;
    try {
      payload = assertCaseIdentity(
        await getCaseMission(targetCaseId),
        targetCaseId
      );
    } catch (currentError) {
      if (
        missionReadGeneration.current !== readGeneration ||
        requestGeneration.current !== generation ||
        activeCaseRef.current !== targetCaseId
      ) {
        return null;
      }
      throw currentError;
    } finally {
      if (
        missionReadGeneration.current === readGeneration &&
        requestGeneration.current === generation &&
        activeCaseRef.current === targetCaseId
      ) {
        setMissionLoading(false);
      }
    }
    if (
      missionReadGeneration.current !== readGeneration ||
      requestGeneration.current !== generation ||
      activeCaseRef.current !== targetCaseId
    ) {
      return null;
    }
    setMission(payload);
    setMissionError(null);
    return payload;
  };

  const refreshFindings = async (
    generation = requestGeneration.current,
    targetCaseId = caseId
  ) => {
    const payload = await getCaseFindings(targetCaseId);
    if (requestGeneration.current !== generation) {
      return null;
    }
    setFindings(payload);
    setFindingsError(null);
    return payload;
  };

  const refreshDossier = async (
    generation = requestGeneration.current,
    targetCaseId = caseId
  ) => {
    const payload = await getCaseDossier(targetCaseId);
    if (requestGeneration.current !== generation) {
      return null;
    }
    setDossier(payload);
    setDossierError(null);
    return payload;
  };

  const openFindingEvidence = (evidenceId: string) => {
    setFindingArtifactRequest({
      ref_type: "evidence",
      ref: evidenceId,
      artifact: "raw"
    });
    setFindingArtifactOpen(true);
  };

  const focusComposer = (noticeKey: I18nKey) => {
    setComposerPlacementNoticeKey(noticeKey);
    window.requestAnimationFrame(() => {
      composerInputRef.current?.focus({ cursor: "end" });
      composerPanelRef.current?.scrollIntoView({
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? "auto"
          : "smooth",
        block: "center"
      });
    });
  };

  const placeInComposer = (suggestion: string) => {
    setInput(suggestion);
    setInputRequired(false);
    focusComposer("console.beginner.composerReady");
  };

  useEffect(() => {
    const hasExistingRun =
      historySummary?.runs.some(
        (item) =>
          !item.terminal ||
          (item.result_status === "available" && Boolean(item.result))
      ) ?? false;
    const decision = deriveInvestigationObjectivePrefill({
      caseId,
      currentInput: input,
      pendingObjective: pendingInvestigationObjective,
      bootstrapObjective: durableInvestigationObjective,
      historyLoading,
      historyError: Boolean(historyError),
      hasExistingRun,
      alreadyHandled: objectivePrefillCaseRef.current === caseId
    });
    if (decision.nextInput !== null) {
      setInput(decision.nextInput);
    }
    if (decision.markHandled) {
      objectivePrefillCaseRef.current = caseId;
    }
    if (decision.consumePending) {
      clearPendingInvestigationObjective(caseId);
    }
  }, [
    caseId,
    clearPendingInvestigationObjective,
    historyError,
    historyLoading,
    historySummary,
    input,
    pendingInvestigationObjective,
    durableInvestigationObjective
  ]);

  const refreshAttachments = async (
    generation = attachmentGeneration.current,
    targetCaseId = caseId
  ) => {
    const readGeneration = attachmentReadGeneration.current + 1;
    attachmentReadGeneration.current = readGeneration;
    let response: Awaited<ReturnType<typeof listAgentAttachments>>;
    try {
      response = await listAgentAttachments(targetCaseId);
      response.attachments.forEach((attachment) =>
        assertCaseIdentity(attachment, targetCaseId)
      );
    } catch (currentError) {
      if (
        attachmentReadGeneration.current !== readGeneration ||
        attachmentGeneration.current !== generation ||
        activeCaseRef.current !== targetCaseId
      ) {
        return null;
      }
      throw currentError;
    } finally {
      if (
        attachmentReadGeneration.current === readGeneration &&
        attachmentGeneration.current === generation &&
        activeCaseRef.current === targetCaseId
      ) {
        setAttachmentLoading(false);
      }
    }
    if (
      attachmentReadGeneration.current === readGeneration &&
      attachmentGeneration.current === generation &&
      activeCaseRef.current === targetCaseId
    ) {
      setAttachments(response.attachments);
      setAttachmentError(null);
      return response;
    }
    return null;
  };

  const addAttachmentToTurn = (attachment: StagedAttachment) => {
    if (
      turnMaterials.some(
        (item) => item.kind === "attachment" && item.id === attachment.attachment_id
      )
    ) {
      return;
    }
    if (turnMaterials.length >= MAX_ATTACHMENT_FILES_PER_INTAKE) {
      messageApi.warning(
        t("console.attachment.turnSelectionFull", {
          max: MAX_ATTACHMENT_FILES_PER_INTAKE
        })
      );
      setAttachmentIntakeError(
        t("console.attachment.turnSelectionFull", {
          max: MAX_ATTACHMENT_FILES_PER_INTAKE
        })
      );
      return;
    }
    setAttachmentIntakeError(null);
    setTurnMaterials((current) =>
      mergeTurnMaterials(current, [attachmentTurnMaterial(attachment)])
    );
  };

  const removeTurnMaterial = (item: TurnMaterialSelection) => {
    const key = turnMaterialKey(item);
    setTurnMaterials((current) =>
      current.filter((candidate) => turnMaterialKey(candidate) !== key)
    );
  };

  const refreshConfirmations = async (
    generation = confirmationGeneration.current,
    targetCaseId = caseId
  ) => {
    const readGeneration = confirmationReadGeneration.current + 1;
    confirmationReadGeneration.current = readGeneration;
    let response: Awaited<ReturnType<typeof listAgentConfirmations>>;
    try {
      response = assertCaseIdentity(
        await listAgentConfirmations(targetCaseId),
        targetCaseId
      );
    } catch (currentError) {
      if (
        confirmationReadGeneration.current !== readGeneration ||
        confirmationGeneration.current !== generation ||
        activeCaseRef.current !== targetCaseId
      ) {
        return null;
      }
      throw currentError;
    } finally {
      if (
        confirmationReadGeneration.current === readGeneration &&
        confirmationGeneration.current === generation &&
        activeCaseRef.current === targetCaseId
      ) {
        setConfirmationLoading(false);
      }
    }
    if (
      confirmationReadGeneration.current === readGeneration &&
      confirmationGeneration.current === generation &&
      activeCaseRef.current === targetCaseId
    ) {
      setConfirmations(response.confirmations);
      setConfirmationError(
        response.invalid_count > 0
          ? t("console.error.confirmationAuthority", {
              count: response.invalid_count
            })
          : null
      );
      return response;
    }
    return null;
  };

  const refreshActionApprovals = async (
    generation = actionApprovalGeneration.current,
    targetCaseId = caseId
  ) => {
    const readGeneration = actionApprovalReadGeneration.current + 1;
    actionApprovalReadGeneration.current = readGeneration;
    let response: Awaited<ReturnType<typeof listActionApprovals>>;
    try {
      response = assertCaseIdentity(
        await listActionApprovals(targetCaseId),
        targetCaseId
      );
      response.approvals.forEach((approval) => {
        if (approval.case_id !== undefined) {
          assertCaseIdentity(approval, targetCaseId);
        }
      });
    } catch (currentError) {
      if (
        actionApprovalReadGeneration.current !== readGeneration ||
        actionApprovalGeneration.current !== generation ||
        activeCaseRef.current !== targetCaseId
      ) {
        return null;
      }
      throw currentError;
    } finally {
      if (
        actionApprovalReadGeneration.current === readGeneration &&
        actionApprovalGeneration.current === generation &&
        activeCaseRef.current === targetCaseId
      ) {
        setActionApprovalLoading(false);
      }
    }
    if (
      actionApprovalReadGeneration.current === readGeneration &&
      actionApprovalGeneration.current === generation &&
      activeCaseRef.current === targetCaseId
    ) {
      setActionApprovals(response.approvals);
      setActionApprovalError(
        response.invalid_count > 0
          ? t("console.error.approvalAuthority", {
              count: response.invalid_count
            })
          : null
      );
      return response;
    }
    return null;
  };

  const refreshHistorySummary = async (
    generation = requestGeneration.current,
    targetCaseId = caseId
  ) => {
    const readGeneration = historyReadGeneration.current + 1;
    historyReadGeneration.current = readGeneration;
    let history: AgentRunHistoryResponse;
    try {
      history = assertRunHistoryIdentity(
        await listAgentRuns(targetCaseId, MAX_CONVERSATION_TIMELINE_TURNS),
        targetCaseId
      );
    } catch (currentError) {
      if (
        historyReadGeneration.current !== readGeneration ||
        requestGeneration.current !== generation ||
        activeCaseRef.current !== targetCaseId
      ) {
        return null;
      }
      throw currentError;
    }
    if (
      historyReadGeneration.current === readGeneration &&
      requestGeneration.current === generation &&
      activeCaseRef.current === targetCaseId
    ) {
      setHistorySummary(history);
      setHistoryError(null);
      return history;
    }
    return null;
  };

  const refreshNextStepProjections = async () => {
    const targetCaseId = caseId;
    const generation = requestGeneration.current;
    const attachmentToken = attachmentGeneration.current;
    const refreshToken = nextStepRefreshGeneration.current + 1;
    nextStepRefreshGeneration.current = refreshToken;
    if (!targetCaseId || activeCaseRef.current !== targetCaseId) {
      return;
    }
    setNextStepRefreshing(true);
    try {
      // Async helpers advance their read epoch synchronously before the first
      // await. Capture each exact epoch so a delayed allSettled consumer cannot
      // commit an older failure after a newer same-Case read succeeds.
      const missionRequest = refreshMission(generation, targetCaseId);
      const missionFence = readFence(
        targetCaseId,
        generation,
        missionReadGeneration.current
      );
      const historyRequest = refreshHistorySummary(generation, targetCaseId);
      const historyFence = readFence(
        targetCaseId,
        generation,
        historyReadGeneration.current
      );
      const attachmentRequest = refreshAttachments(
        attachmentToken,
        targetCaseId
      );
      const attachmentFence = readFence(
        targetCaseId,
        attachmentToken,
        attachmentReadGeneration.current
      );
      const results = await Promise.allSettled([
        missionRequest,
        historyRequest,
        attachmentRequest
      ]);
      if (
        nextStepRefreshGeneration.current !== refreshToken ||
        requestGeneration.current !== generation ||
        attachmentGeneration.current !== attachmentToken ||
        activeCaseRef.current !== targetCaseId
      ) {
        return;
      }
      if (
        results[0].status === "rejected" &&
        isCurrentReadFence(
          missionFence,
          activeCaseRef.current,
          requestGeneration.current,
          missionReadGeneration.current
        )
      ) {
        setMissionError(
          results[0].reason instanceof Error
            ? results[0].reason.message
            : t("console.mission.loadFailed")
        );
      }
      if (
        results[1].status === "rejected" &&
        isCurrentReadFence(
          historyFence,
          activeCaseRef.current,
          requestGeneration.current,
          historyReadGeneration.current
        )
      ) {
        setHistoryError(
          results[1].reason instanceof Error
            ? results[1].reason.message
            : t("console.error.historyRecovery")
        );
      }
      if (
        results[2].status === "rejected" &&
        isCurrentReadFence(
          attachmentFence,
          activeCaseRef.current,
          attachmentGeneration.current,
          attachmentReadGeneration.current
        )
      ) {
        setAttachmentError(
          results[2].reason instanceof Error
            ? results[2].reason.message
            : t("console.attachment.listFailed")
        );
      }
    } finally {
      if (
        nextStepRefreshGeneration.current === refreshToken &&
        activeCaseRef.current === targetCaseId
      ) {
        setNextStepRefreshing(false);
      }
    }
  };

  const refreshHistoryAfterMutation = (
    generation: number,
    targetCaseId: string
  ) => {
    const historyRequest = refreshHistorySummary(generation, targetCaseId);
    const historyFence = readFence(
      targetCaseId,
      generation,
      historyReadGeneration.current
    );
    void historyRequest.catch(() => {
      if (
        isCurrentReadFence(
          historyFence,
          activeCaseRef.current,
          requestGeneration.current,
          historyReadGeneration.current
        )
      ) {
        setHistoryError(t("console.error.historyRecovery"));
      }
    });
  };

  const refreshMissionAfterMutation = (
    generation: number,
    targetCaseId: string
  ) => {
    const missionRequest = refreshMission(generation, targetCaseId);
    const missionFence = readFence(
      targetCaseId,
      generation,
      missionReadGeneration.current
    );
    void missionRequest.catch(() => {
      if (
        isCurrentReadFence(
          missionFence,
          activeCaseRef.current,
          requestGeneration.current,
          missionReadGeneration.current
        )
      ) {
        setMissionError(t("console.mission.refreshFailed"));
      }
    });
  };

  const refreshPostTurnAuthorities = (targetCaseId: string) => {
    const attachmentToken = attachmentGeneration.current;
    const confirmationToken = confirmationGeneration.current;
    const approvalToken = actionApprovalGeneration.current;
    const attachmentRequest = refreshAttachments(attachmentToken, targetCaseId);
    const attachmentFence = readFence(
      targetCaseId,
      attachmentToken,
      attachmentReadGeneration.current
    );
    const confirmationRequest = refreshConfirmations(
      confirmationToken,
      targetCaseId
    );
    const confirmationFence = readFence(
      targetCaseId,
      confirmationToken,
      confirmationReadGeneration.current
    );
    const approvalRequest = refreshActionApprovals(approvalToken, targetCaseId);
    const approvalFence = readFence(
      targetCaseId,
      approvalToken,
      actionApprovalReadGeneration.current
    );
    void attachmentRequest.catch(() => {
      if (
        isCurrentReadFence(
          attachmentFence,
          activeCaseRef.current,
          attachmentGeneration.current,
          attachmentReadGeneration.current
        )
      ) {
        setAttachmentError(t("console.error.attachmentRefreshAfterTurn"));
      }
    });
    void confirmationRequest.catch(() => {
      if (
        isCurrentReadFence(
          confirmationFence,
          activeCaseRef.current,
          confirmationGeneration.current,
          confirmationReadGeneration.current
        )
      ) {
        setConfirmationError(t("console.error.confirmationRefreshAfterTurn"));
      }
    });
    void approvalRequest.catch(() => {
      if (
        isCurrentReadFence(
          approvalFence,
          activeCaseRef.current,
          actionApprovalGeneration.current,
          actionApprovalReadGeneration.current
        )
      ) {
        setActionApprovalError(t("console.error.approvalRefreshAfterTurn"));
      }
    });
  };

  const handleNextStepAction = (action: InvestigationNextStepAction) => {
    const targetCaseId = caseId;
    if (!targetCaseId || activeCaseRef.current !== targetCaseId) {
      return;
    }
    if (action.kind === "none") {
      return;
    }
    if (action.kind === "refresh") {
      void refreshNextStepProjections();
      return;
    }
    if (action.kind === "open_details") {
      setTaskDrawerOpen(true);
      return;
    }
    if (action.kind === "add_materials") {
      attachmentInputRef.current?.click();
      return;
    }
    if (action.kind === "focus_composer") {
      focusComposer("console.nextStep.composerFocused");
      return;
    }
    const trustedRun =
      (activeRun?.case_id === targetCaseId &&
        activeRun.run_id === action.runId) ||
      (historySummary?.case_id === targetCaseId &&
        historySummary.runs.some(
          (run) =>
            run.case_id === targetCaseId && run.run_id === action.runId
        ));
    if (!trustedRun) {
      setTaskDrawerOpen(true);
      return;
    }
    void openMissionRun(action.runId);
  };

  useEffect(() => {
    const generation = requestGeneration.current + 1;
    requestGeneration.current = generation;
    nextStepRefreshGeneration.current += 1;
    missionReadGeneration.current += 1;
    historyReadGeneration.current += 1;
    attachmentReadGeneration.current += 1;
    confirmationReadGeneration.current += 1;
    actionApprovalReadGeneration.current += 1;
    const runToken = runGeneration.current + 1;
    runGeneration.current = runToken;
    const historyGeneration = historyLoadGeneration.current + 1;
    historyLoadGeneration.current = historyGeneration;
    historyReadyGenerationRef.current = 0;
    historyReadyCaseRef.current = null;
    const isCurrentHistoryLoad = () =>
      requestGeneration.current === generation &&
      historyLoadGeneration.current === historyGeneration &&
      activeCaseRef.current === caseId;
    const markHistoryReady = () => {
      if (isCurrentHistoryLoad()) {
        historyReadyCaseRef.current = caseId;
        historyReadyGenerationRef.current = historyGeneration;
        setHistoryLoading(false);
      }
    };
    setTurns([]);
    setSelectedTurnId(null);
    setActiveRun(null);
    setTaskDrawerOpen(false);
    setInput(getComposerDraft(caseId));
    setComposerPlacementNoticeKey(null);
    setLoading(false);
    setError(null);
    setInputRequired(false);
    setHistoryLoading(true);
    setHistoryError(null);
    setHistorySummary(null);
    setMission(null);
    setMissionLoading(true);
    setMissionError(null);
    setNextStepRefreshing(false);
    setFindings(null);
    setFindingsLoading(true);
    setFindingsError(null);
    setDossier(null);
    setDossierLoading(true);
    setDossierError(null);
    const persistedRunId = readActiveRunId(caseId);
    const missionRequest = refreshMission(generation, caseId);
    const missionFence = readFence(
      caseId,
      generation,
      missionReadGeneration.current
    );
    void missionRequest
      .catch((currentError) => {
        if (
          isCurrentReadFence(
            missionFence,
            activeCaseRef.current,
            requestGeneration.current,
            missionReadGeneration.current
          )
        ) {
          setMissionError(
            currentError instanceof Error
              ? currentError.message
              : t("console.mission.loadFailed")
          );
        }
      })
      .finally(() => {
        if (
          isCurrentReadFence(
            missionFence,
            activeCaseRef.current,
            requestGeneration.current,
            missionReadGeneration.current
          )
        ) {
          setMissionLoading(false);
        }
      });
    void refreshFindings(generation, caseId)
      .catch((currentError) => {
        if (requestGeneration.current === generation) {
          setFindingsError(
            currentError instanceof Error
              ? currentError.message
              : t("console.findings.loadFailed")
          );
        }
      })
      .finally(() => {
        if (requestGeneration.current === generation) {
          setFindingsLoading(false);
        }
      });
    void refreshDossier(generation, caseId)
      .catch((currentError) => {
        if (requestGeneration.current === generation) {
          setDossierError(
            currentError instanceof Error
              ? currentError.message
              : t("console.dossier.loadFailed")
          );
        }
      })
      .finally(() => {
        if (requestGeneration.current === generation) {
          setDossierLoading(false);
        }
      });
    void listAgentRuns(caseId, 20)
      .then(async (historyPayload) => {
        const history = assertRunHistoryIdentity(historyPayload, caseId);
        if (isCurrentHistoryLoad()) {
          setHistorySummary(history);
          const restoredTurns = history.runs
              .filter(
                (item) => item.result_status === "available" && Boolean(item.result)
              )
              .map((item) => item.result!)
              .slice(0, MAX_CONVERSATION_TIMELINE_TURNS);
          setTurns((current) => mergeTurns(current, restoredTurns));
          setSelectedTurnId(
            (current) => current ?? restoredTurns[0]?.turn_id ?? null
          );
          // History is now durable and authoritative for this Case. Do not
          // keep the Composer blocked while an unrelated active Run is being
          // recovered/polled below.
          markHistoryReady();
          const persistedItem = persistedRunId
            ? history.runs.find((item) => item.run_id === persistedRunId)
            : undefined;
          if (persistedItem?.terminal) {
            clearActiveRunId(caseId, persistedRunId ?? undefined);
          }
          const durableActive = history.runs.find((item) => !item.terminal);
          const recoveryRunId =
            durableActive?.run_id ??
            (persistedRunId && !persistedItem ? persistedRunId : undefined);
          if (recoveryRunId) {
            persistActiveRunId(caseId, recoveryRunId);
            setLoading(true);
            try {
              await resumeRun(recoveryRunId, generation, runToken);
            } catch (currentError) {
              if (requestGeneration.current === generation) {
                setError(
                  currentError instanceof Error
                    ? currentError.message
                    : t("console.error.runRecovery")
                );
                setLoading(false);
              }
            }
          }
        }
      })
      .catch(async (currentError) => {
        if (!isCurrentHistoryLoad()) {
          return;
        }
        setHistoryError(
          currentError instanceof Error
            ? currentError.message
            : t("console.error.historyRecovery")
        );
        // A failed history read is an explicit degraded state. Allow the
        // operator to continue with an empty server-authoritative context
        // instead of leaving the Composer permanently disabled.
        markHistoryReady();
        if (persistedRunId) {
          setLoading(true);
          try {
            await resumeRun(persistedRunId, generation, runToken);
          } catch (recoveryError) {
            if (requestGeneration.current === generation) {
              setError(
                recoveryError instanceof Error
                  ? recoveryError.message
                  : t("console.error.runRecovery")
              );
              setLoading(false);
            }
          }
        }
      })
      .finally(() => {
        markHistoryReady();
      });

    return () => {
      historyLoadGeneration.current += 1;
      historyReadyGenerationRef.current = 0;
      historyReadyCaseRef.current = null;
    };
  }, [caseId]);

  useEffect(() => {
    if (caseId) {
      setComposerDraft(caseId, input);
    }
  }, [caseId, input]);

  useEffect(() => {
    const generation = confirmationGeneration.current + 1;
    confirmationGeneration.current = generation;
    let cancelled = false;
    setConfirmations([]);
    setContinuationDraft(null);
    setResolvingConfirmationId(null);
    setConfirmationError(null);
    setConfirmationLoading(true);
    const confirmationRequest = refreshConfirmations(generation, caseId);
    const confirmationFence = readFence(
      caseId,
      generation,
      confirmationReadGeneration.current
    );
    void confirmationRequest
      .catch((currentError) => {
        if (
          !cancelled &&
          isCurrentReadFence(
            confirmationFence,
            activeCaseRef.current,
            confirmationGeneration.current,
            confirmationReadGeneration.current
          )
        ) {
          setConfirmationError(
            currentError instanceof Error
              ? currentError.message
              : t("console.confirmation.listFailed")
          );
        }
      })
      .finally(() => {
        if (
          !cancelled &&
          isCurrentReadFence(
            confirmationFence,
            activeCaseRef.current,
            confirmationGeneration.current,
            confirmationReadGeneration.current
          )
        ) {
          setConfirmationLoading(false);
        }
      });
    return () => {
      cancelled = true;
      confirmationGeneration.current += 1;
    };
  }, [caseId]);

  useEffect(() => {
    const generation = actionApprovalGeneration.current + 1;
    actionApprovalGeneration.current = generation;
    let cancelled = false;
    setActionApprovals([]);
    setActionApprovalError(null);
    setResolvingActionApprovalId(null);
    setActionDecisionDraft(null);
    setOperatorLabel("");
    setActionDecisionNote("");
    setActionApprovalLoading(true);
    const approvalRequest = refreshActionApprovals(generation, caseId);
    const approvalFence = readFence(
      caseId,
      generation,
      actionApprovalReadGeneration.current
    );
    void approvalRequest
      .catch((currentError) => {
        if (
          !cancelled &&
          isCurrentReadFence(
            approvalFence,
            activeCaseRef.current,
            actionApprovalGeneration.current,
            actionApprovalReadGeneration.current
          )
        ) {
          setActionApprovalError(
            currentError instanceof Error
              ? currentError.message
              : t("console.approval.listFailed")
          );
        }
      })
      .finally(() => {
        if (
          !cancelled &&
          isCurrentReadFence(
            approvalFence,
            activeCaseRef.current,
            actionApprovalGeneration.current,
            actionApprovalReadGeneration.current
          )
        ) {
          setActionApprovalLoading(false);
        }
      });
    void getSystemReadiness()
      .then((readiness) => {
        if (!cancelled && actionApprovalGeneration.current === generation) {
          setActionPolicyProfile(readiness.action_policy.profile);
        }
      })
      .catch(() => {
        if (!cancelled && actionApprovalGeneration.current === generation) {
          setActionPolicyProfile("unavailable");
        }
      });
    return () => {
      cancelled = true;
      actionApprovalGeneration.current += 1;
    };
  }, [caseId]);

  useEffect(() => {
    const generation = attachmentGeneration.current + 1;
    attachmentGeneration.current = generation;
    let cancelled = false;
    attachmentUploadQueueRef.current = [];
    attachmentDragDepthRef.current = 0;
    setAttachments([]);
    setTurnMaterials([]);
    setAttachmentUploads([]);
    setAttachmentIntakeError(null);
    setAttachmentDragActive(false);
    setPendingZipFiles([]);
    setZipAttachmentIntent("archive");
    setAttachmentError(null);
    setAttachmentLoading(true);
    const attachmentRequest = refreshAttachments(generation, caseId);
    const attachmentFence = readFence(
      caseId,
      generation,
      attachmentReadGeneration.current
    );
    void attachmentRequest
      .then(() => {
        if (
          !cancelled &&
          isCurrentReadFence(
            attachmentFence,
            activeCaseRef.current,
            attachmentGeneration.current,
            attachmentReadGeneration.current
          )
        ) {
          setAttachmentError(null);
        }
      })
      .catch((currentError) => {
        if (
          !cancelled &&
          isCurrentReadFence(
            attachmentFence,
            activeCaseRef.current,
            attachmentGeneration.current,
            attachmentReadGeneration.current
          )
        ) {
          setAttachmentError(
            currentError instanceof Error
              ? currentError.message
              : t("console.attachment.listFailed")
          );
        }
      })
      .finally(() => {
        if (
          !cancelled &&
          isCurrentReadFence(
            attachmentFence,
            activeCaseRef.current,
            attachmentGeneration.current,
            attachmentReadGeneration.current
          )
        ) {
          setAttachmentLoading(false);
        }
      });
    return () => {
      cancelled = true;
      attachmentGeneration.current += 1;
    };
  }, [caseId]);

  useEffect(
    () => () => {
      requestGeneration.current += 1;
      runGeneration.current += 1;
    },
    []
  );

  const pollRun = async (
    accepted: AgentRunAccepted,
    generation: number,
    runToken: number
  ) => {
    let retryAfterMs = boundedRetryAfter(accepted.retry_after_ms);
    while (
      requestGeneration.current === generation &&
      runGeneration.current === runToken
    ) {
      await delay(retryAfterMs);
      if (
        requestGeneration.current !== generation ||
        runGeneration.current !== runToken
      ) {
        return;
      }
      const statusPayload = await getAgentRun(accepted.run_id);
      if (statusPayload.case_id !== accepted.case_id) {
        clearActiveRunId(accepted.case_id, accepted.run_id);
        throw new Error(t("console.error.crossCaseRun"));
      }
      const status = assertRunStatusIdentity(statusPayload, accepted.case_id);
      if (
        requestGeneration.current !== generation ||
        runGeneration.current !== runToken ||
        activeCaseRef.current !== accepted.case_id
      ) {
        return;
      }
      setActiveRun(status);
      if (status.terminal) {
        if (!status.result) {
          if (
            status.result_status === "outcome_unknown" ||
            status.status === "interrupted"
          ) {
            clearActiveRunId(caseId, accepted.run_id);
            setCancelLoading(false);
            setLoading(false);
            messageApi.warning(t("console.runtime.outcomeUnknownToast"));
            return;
          }
          throw new Error(t("console.error.terminalMissing"));
        }
        setTurns((current) => prependUniqueTurn(current, status.result!));
        setSelectedTurnId(status.result.turn_id);
        refreshHistoryAfterMutation(generation, caseId);
        refreshMissionAfterMutation(generation, caseId);
        void refreshFindings(generation, caseId).catch(() => {
          if (requestGeneration.current === generation) {
            setFindingsError(t("console.findings.refreshFailed"));
          }
        });
        void refreshDossier(generation, caseId).catch(() => {
          if (requestGeneration.current === generation) {
            setDossierError(t("console.dossier.refreshFailed"));
          }
        });
        if (turnGeneratedInvestigationReview(status.result)) {
          setReviewRefreshToken((value) => value + 1);
        }
        setResponseGuidanceRefreshToken((value) => value + 1);
        refreshPostTurnAuthorities(accepted.case_id);
        clearActiveRunId(caseId, accepted.run_id);
        setCancelLoading(false);
        setLoading(false);
        if (status.status === "completed") {
          messageApi.success(t("console.run.completed", { id: accepted.run_id }));
        } else {
          messageApi.warning(
            t("console.run.ended", { id: accepted.run_id, status: status.status })
          );
        }
        return;
      }
      retryAfterMs = boundedRetryAfter(status.retry_after_ms);
    }
  };

  const resumeRun = async (
    runId: string,
    generation: number,
    runToken: number
  ) => {
    const targetCaseId = caseId;
    const statusPayload = await getAgentRun(runId);
    if (statusPayload.case_id !== targetCaseId) {
      clearActiveRunId(targetCaseId, runId);
      throw new Error(t("console.error.crossCaseRun"));
    }
    const status = assertRunStatusIdentity(statusPayload, targetCaseId);
    if (
      requestGeneration.current !== generation ||
      runGeneration.current !== runToken ||
      activeCaseRef.current !== targetCaseId
    ) {
      return;
    }
    setActiveRun(status);
    if (status.terminal) {
      if (!status.result) {
        if (
          status.result_status === "outcome_unknown" ||
          status.status === "interrupted"
        ) {
          clearActiveRunId(caseId, runId);
          setCancelLoading(false);
          setLoading(false);
          messageApi.warning(t("console.runtime.outcomeUnknownToast"));
          return;
        }
        throw new Error(t("console.error.terminalMissing"));
      }
      setTurns((current) => prependUniqueTurn(current, status.result!));
      setSelectedTurnId(status.result.turn_id);
      refreshHistoryAfterMutation(generation, caseId);
      refreshMissionAfterMutation(generation, caseId);
      void refreshFindings(generation, caseId).catch(() => {
        if (requestGeneration.current === generation) {
          setFindingsError(t("console.findings.refreshFailed"));
        }
      });
      void refreshDossier(generation, caseId).catch(() => {
        if (requestGeneration.current === generation) {
          setDossierError(t("console.dossier.refreshFailed"));
        }
      });
      if (turnGeneratedInvestigationReview(status.result)) {
        setReviewRefreshToken((value) => value + 1);
      }
      setResponseGuidanceRefreshToken((value) => value + 1);
      refreshPostTurnAuthorities(targetCaseId);
      clearActiveRunId(caseId, runId);
      setCancelLoading(false);
      setLoading(false);
      return;
    }
    await pollRun(
      {
        schema_version: "traceusb.agent_run.v1",
        case_id: status.case_id,
        run_id: status.run_id,
        status: status.status,
        terminal: false,
        poll_url: `/api/agent/runs/${status.run_id}`,
        retry_after_ms: status.retry_after_ms ?? 500
      },
      generation,
      runToken
    );
  };

  const openMissionRun = async (runId: string) => {
    const targetCaseId = caseId;
    const generation = requestGeneration.current;
    runStreamRef.current?.focus({ preventScroll: true });
    runStreamRef.current?.scrollIntoView({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth",
      block: "start"
    });
    if (!activeRun || activeRun.run_id !== runId || activeRun.terminal) {
      const runToken = runGeneration.current + 1;
      runGeneration.current = runToken;
      setLoading(true);
      setError(null);
      try {
        await resumeRun(runId, generation, runToken);
      } catch (currentError) {
        if (
          requestGeneration.current === generation &&
          runGeneration.current === runToken &&
          activeCaseRef.current === targetCaseId
        ) {
          setError(
            currentError instanceof Error
              ? currentError.message
              : t("console.error.runRecovery")
          );
        }
      } finally {
        if (
          requestGeneration.current === generation &&
          runGeneration.current === runToken &&
          activeCaseRef.current === targetCaseId
        ) {
          setLoading(false);
        }
      }
    }
  };

  const submit = async (messageOverride?: string) => {
    if (attachmentIntakePending) {
      setAttachmentIntakeError(t("console.attachment.waitForUploads"));
      return;
    }
    if (
      !historyReady ||
      activeCaseRef.current !== caseId ||
      historyReadyCaseRef.current !== caseId
    ) {
      setError(t("console.timeline.loading"));
      return;
    }
    const trimmedMessage = (messageOverride ?? input).trim();
    if (!trimmedMessage) {
      setError(null);
      setInputRequired(true);
      return;
    }
    const dispatchedContinuation =
      typeof messageOverride === "string" && messageOverride === continuationDraft;
    const dispatchedMaterials = turnMaterials.map(({ kind, id }) => ({ kind, id }));
    const dispatchedMaterialKeys = new Set(
      dispatchedMaterials.map((item) => turnMaterialKey(item))
    );

    setLoading(true);
    setError(null);
    setInputRequired(false);
    const generation = requestGeneration.current;
    const runToken = runGeneration.current + 1;
    runGeneration.current = runToken;
    try {
      const response = assertCaseIdentity(
        await sendAgentChat({
          case_id: caseId,
          message: trimmedMessage,
          conversation_context: turns.slice(0, 3).map((turn) => ({
            turn_id: turn.turn_id
          })),
          material_refs: dispatchedMaterials.length ? dispatchedMaterials : undefined
        }),
        caseId
      );
      if (
        requestGeneration.current !== generation ||
        runGeneration.current !== runToken ||
        activeCaseRef.current !== caseId
      ) {
        return;
      }
      if (isAgentRunAccepted(response)) {
        if (dispatchedContinuation) {
          setContinuationDraft(null);
        }
        setActiveRun(response);
        persistActiveRunId(caseId, response.run_id);
        messageApi.info(t("console.run.accepted", { runId: response.run_id }));
        await pollRun(response, generation, runToken);
        if (
          requestGeneration.current === generation &&
          activeCaseRef.current === caseId
        ) {
          setTurnMaterials((current) =>
            current.filter(
              (item) => !dispatchedMaterialKeys.has(turnMaterialKey(item))
            )
          );
        }
        return;
      }
      if (dispatchedContinuation) {
        setContinuationDraft(null);
      }
      setTurnMaterials((current) =>
        current.filter((item) => !dispatchedMaterialKeys.has(turnMaterialKey(item)))
      );
      setTurns((current) => prependUniqueTurn(current, response));
      setSelectedTurnId(response.turn_id);
      refreshHistoryAfterMutation(generation, caseId);
      refreshMissionAfterMutation(generation, caseId);
      void refreshFindings(generation, caseId).catch(() => {
        if (requestGeneration.current === generation) {
          setFindingsError(t("console.findings.refreshFailed"));
        }
      });
      void refreshDossier(generation, caseId).catch(() => {
        if (requestGeneration.current === generation) {
          setDossierError(t("console.dossier.refreshFailed"));
        }
      });
      if (turnGeneratedInvestigationReview(response)) {
        setReviewRefreshToken((value) => value + 1);
      }
      setResponseGuidanceRefreshToken((value) => value + 1);
      refreshPostTurnAuthorities(caseId);
      setActiveRun(null);
      clearActiveRunId(caseId);
      messageApi.success(t("console.run.completed", { id: response.turn_id }));
    } catch (currentError) {
      if (
        requestGeneration.current === generation &&
        runGeneration.current === runToken &&
        activeCaseRef.current === caseId
      ) {
        setError(
          currentError instanceof Error
            ? currentError.message
            : t("console.error.chatRequest")
        );
      }
    } finally {
      if (
        requestGeneration.current === generation &&
        runGeneration.current === runToken
      ) {
        setLoading(false);
      }
    }
  };

  const resolveConfirmation = async (
    confirmation: AgentConfirmation,
    decision: "approved" | "rejected"
  ) => {
    if (confirmation.status !== "pending" || resolvingConfirmationId) {
      return;
    }
    const targetCaseId = caseId;
    const generation = confirmationGeneration.current;
    const missionGeneration = requestGeneration.current;
    setResolvingConfirmationId(confirmation.confirmation_id);
    setConfirmationError(null);
    try {
      const response = await resolveAgentConfirmation(
        targetCaseId,
        confirmation.confirmation_id,
        decision
      );
      if (
        confirmationGeneration.current !== generation ||
        activeCaseRef.current !== targetCaseId
      ) {
        return;
      }
      confirmationReadGeneration.current += 1;
      // The mutation response is now the newest Confirmation authority. It
      // invalidates any in-flight list read and must also release loading that
      // the invalidated read can no longer clear in its fenced finally block.
      setConfirmationLoading(false);
      setConfirmations((current) => [
        response.confirmation,
        ...current.filter(
          (item) => item.confirmation_id !== response.confirmation.confirmation_id
        )
      ]);
      setContinuationDraft(response.continuation_message);
      refreshMissionAfterMutation(missionGeneration, targetCaseId);
      messageApi.success(
        t("console.confirmation.recorded", {
          id: confirmation.confirmation_id,
          status: response.confirmation.status
        })
      );
    } catch (currentError) {
      if (
        confirmationGeneration.current === generation &&
        activeCaseRef.current === targetCaseId
      ) {
        setConfirmationError(
          currentError instanceof Error
            ? currentError.message
            : t("console.error.confirmationResolve")
        );
        const confirmationRequest = refreshConfirmations(
          generation,
          targetCaseId
        );
        const confirmationFence = readFence(
          targetCaseId,
          generation,
          confirmationReadGeneration.current
        );
        void confirmationRequest.catch(() => {
          if (
            isCurrentReadFence(
              confirmationFence,
              activeCaseRef.current,
              confirmationGeneration.current,
              confirmationReadGeneration.current
            )
          ) {
            setConfirmationError(t("console.error.confirmationRefreshAfterResolve"));
          }
        });
      }
    } finally {
      if (confirmationGeneration.current === generation) {
        setResolvingConfirmationId(null);
      }
    }
  };

  const openActionDecision = (
    approval: ActionApproval,
    decision: "approved" | "rejected"
  ) => {
    if (approval.status !== "pending" || resolvingActionApprovalId) {
      return;
    }
    setActionDecisionDraft({ approval, decision });
    setOperatorLabel("");
    setActionDecisionNote("");
  };

  const submitActionDecision = async () => {
    if (!actionDecisionDraft || resolvingActionApprovalId) {
      return;
    }
    const normalizedOperatorLabel = operatorLabel.trim();
    if (!normalizedOperatorLabel) {
      setActionApprovalError(t("console.error.operatorLabelRequired"));
      return;
    }
    const generation = actionApprovalGeneration.current;
    const missionGeneration = requestGeneration.current;
    const targetCaseId = caseId;
    const { approval, decision } = actionDecisionDraft;
    setResolvingActionApprovalId(approval.approval_id);
    setActionApprovalError(null);
    try {
      const response = await resolveActionApproval(
        targetCaseId,
        approval.approval_id,
        decision,
        normalizedOperatorLabel,
        actionDecisionNote.trim()
      );
      if (response.approval.case_id !== undefined) {
        assertCaseIdentity(response.approval, targetCaseId);
      }
      if (
        actionApprovalGeneration.current !== generation ||
        activeCaseRef.current !== targetCaseId
      ) {
        return;
      }
      actionApprovalReadGeneration.current += 1;
      // As above, the authoritative mutation supersedes any pending list read
      // and takes ownership of completing that read's loading lifecycle.
      setActionApprovalLoading(false);
      setActionApprovals((current) => [
        response.approval,
        ...current.filter(
          (item) => item.approval_id !== response.approval.approval_id
        )
      ]);
      setActionDecisionDraft(null);
      setOperatorLabel("");
      setActionDecisionNote("");
      refreshMissionAfterMutation(missionGeneration, targetCaseId);
      messageApi.success(
        t("console.approval.recorded", {
          id: approval.approval_id,
          status: response.approval.status
        })
      );
    } catch (currentError) {
      if (
        actionApprovalGeneration.current === generation &&
        activeCaseRef.current === targetCaseId
      ) {
        setActionApprovalError(
          currentError instanceof Error
            ? currentError.message
            : t("console.error.approvalResolve")
        );
        const approvalRequest = refreshActionApprovals(
          generation,
          targetCaseId
        );
        const approvalFence = readFence(
          targetCaseId,
          generation,
          actionApprovalReadGeneration.current
        );
        void approvalRequest.catch(() => {
          if (
            isCurrentReadFence(
              approvalFence,
              activeCaseRef.current,
              actionApprovalGeneration.current,
              actionApprovalReadGeneration.current
            )
          ) {
            setActionApprovalError(t("console.error.approvalRefreshAfterResolve"));
          }
        });
      }
    } finally {
      if (actionApprovalGeneration.current === generation) {
        setResolvingActionApprovalId(null);
      }
    }
  };

  const prepareActionRetry = (approval: ActionApproval) => {
    if (approval.status !== "approved") {
      return;
    }
    setInput(
      `Action Approval ${approval.approval_id} is approved. ` +
        "Start a new Run and retry only the exact windows_command_execute action " +
        `with policy_approval_id=${approval.approval_id}. Do not change target, purpose, ` +
        "command, shell, timeout, cwd, Evidence refs, or Task refs."
    );
    messageApi.info(t("console.run.retryPrepared"));
  };

  const appendAttachmentInstruction = (instruction: string) => {
    setInput((current) => {
      const separator = current.trim() ? "\n" : "";
      return `${current}${separator}${instruction}`.slice(0, MAX_COMPOSER_DRAFT_LENGTH);
    });
    setInputRequired(false);
  };

  const pumpAttachmentUploads = () => {
    while (
      activeAttachmentUploadCountRef.current < MAX_CONCURRENT_ATTACHMENT_UPLOADS &&
      attachmentUploadQueueRef.current.length > 0
    ) {
      const candidate = attachmentUploadQueueRef.current[0];
      if (
        evidenceBundleUploadActiveRef.current ||
        (candidate?.mode === "evidence_bundle" &&
          activeAttachmentUploadCountRef.current > 0)
      ) {
        return;
      }
      const item = attachmentUploadQueueRef.current.shift();
      if (!item) {
        return;
      }
      if (item.generation !== attachmentGeneration.current) {
        continue;
      }

      activeAttachmentUploadCountRef.current += 1;
      if (item.mode === "evidence_bundle") {
        evidenceBundleUploadActiveRef.current = true;
      }
      setAttachmentUploads((current) =>
        current.map((candidate) =>
          candidate.id === item.id
            ? { ...candidate, status: "uploading", error: null }
            : candidate
        )
      );

      void (async () => {
        try {
          if (item.mode === "evidence_bundle") {
            const bundle = await uploadBundleEvidence({
              case_id: item.caseId,
              source_type: "generic_log",
              file: item.file
            });
            if (item.generation !== attachmentGeneration.current) {
              return;
            }
            setTurnMaterials((current) =>
              mergeTurnMaterials(
                current,
                bundle.imported.map((entry) => ({
                  kind: "evidence" as const,
                  id: entry.evidence_id,
                  label: entry.zip_entry,
                  status: "evidence" as const
                }))
              )
            );
            appendAttachmentInstruction(
              t("console.attachment.bundleDraft", {
                filename: item.file.name,
                count: bundle.imported.length,
                skipped: bundle.skipped.length
              })
            );
            messageApi.success(
              t("console.attachment.bundleImported", {
                filename: item.file.name,
                count: bundle.imported.length
              })
            );
          } else {
            const staged = await uploadAgentAttachment(item.caseId, item.file);
            if (item.generation !== attachmentGeneration.current) {
              return;
            }
            setAttachments((current) => [
              staged,
              ...current.filter(
                (attachment) => attachment.attachment_id !== staged.attachment_id
              )
            ]);
            setTurnMaterials((current) =>
              mergeTurnMaterials(current, [attachmentTurnMaterial(staged)])
            );
            if (!item.zipIntent) {
              setInput((current) =>
                current.trim() ? current : t("console.attachment.defaultDraft")
              );
              setInputRequired(false);
            }
            if (item.zipIntent === "archive") {
              appendAttachmentInstruction(
                t("console.attachment.zipArchiveDraft", {
                  filename: staged.original_filename
                })
              );
            } else if (item.zipIntent === "yara_ruleset") {
              appendAttachmentInstruction(
                t("console.attachment.zipRulesetDraft", {
                  filename: staged.original_filename
                })
              );
            }
            messageApi.success(
              t("console.attachment.staged", { filename: staged.original_filename })
            );
          }
          setAttachmentUploads((current) =>
            current.filter((candidate) => candidate.id !== item.id)
          );
        } catch (currentError) {
          if (item.generation === attachmentGeneration.current) {
            setAttachmentUploads((current) =>
              current.map((candidate) =>
                candidate.id === item.id
                  ? {
                      ...candidate,
                      status: "error",
                      error:
                        currentError instanceof Error
                          ? currentError.message
                          : t("console.error.attachmentUpload")
                    }
                  : candidate
              )
            );
          }
        } finally {
          if (item.mode === "evidence_bundle") {
            evidenceBundleUploadActiveRef.current = false;
          }
          activeAttachmentUploadCountRef.current = Math.max(
            0,
            activeAttachmentUploadCountRef.current - 1
          );
          pumpAttachmentUploads();
        }
      })();
    }
  };

  const enqueueAttachmentUploads = (
    files: File[],
    mode: AttachmentUploadMode = "staged",
    zipIntent?: Exclude<ZipAttachmentIntent, "evidence_bundle">
  ) => {
    if (!files.length) {
      return;
    }
    const generation = attachmentGeneration.current;
    const queuedItems = files.map((file) => {
      attachmentUploadSequenceRef.current += 1;
      return {
        id: `attachment-upload-${attachmentUploadSequenceRef.current}`,
        caseId,
        generation,
        file,
        mode,
        zipIntent,
        status: "queued" as const,
        error: null
      };
    });
    attachmentUploadQueueRef.current.push(...queuedItems);
    setAttachmentUploads((current) => [...current, ...queuedItems]);
    pumpAttachmentUploads();
  };

  const acceptAttachmentFiles = (incomingFiles: File[]) => {
    setAttachmentIntakeError(null);
    if (!incomingFiles.length) {
      return;
    }
    if (incomingFiles.length > MAX_ATTACHMENT_FILES_PER_INTAKE) {
      setAttachmentIntakeError(
        t("console.attachment.tooMany", {
          max: MAX_ATTACHMENT_FILES_PER_INTAKE,
          count: incomingFiles.length
        })
      );
      return;
    }

    const fingerprints = new Set<string>();
    const uniqueFiles = incomingFiles.filter((file) => {
      const fingerprint = `${file.name}\u0000${file.size}\u0000${file.lastModified}`;
      if (fingerprints.has(fingerprint)) {
        return false;
      }
      fingerprints.add(fingerprint);
      return true;
    });
    if (uniqueFiles.length !== incomingFiles.length) {
      messageApi.warning(
        t("console.attachment.duplicatesSkipped", {
          count: incomingFiles.length - uniqueFiles.length
        })
      );
    }

    const validFiles: File[] = [];
    const rejectedItems: AttachmentUploadItem[] = [];
    for (const file of uniqueFiles) {
      let rejection: string | null = null;
      if (file.size === 0) {
        rejection = t("console.attachment.zeroByte", { filename: file.name });
      } else if (file.size > MAX_ATTACHMENT_FILE_BYTES) {
        rejection = t("console.attachment.fileTooLarge", {
          filename: file.name,
          max: formatBytes(MAX_ATTACHMENT_FILE_BYTES)
        });
      }
      if (!rejection) {
        validFiles.push(file);
        continue;
      }
      attachmentUploadSequenceRef.current += 1;
      rejectedItems.push({
        id: `attachment-upload-${attachmentUploadSequenceRef.current}`,
        caseId,
        generation: attachmentGeneration.current,
        file,
        mode: "staged",
        status: "error",
        error: rejection
      });
    }
    if (rejectedItems.length) {
      setAttachmentUploads((current) => [...current, ...rejectedItems]);
    }
    if (!validFiles.length) {
      return;
    }
    const totalBytes = validFiles.reduce((total, file) => total + file.size, 0);
    if (totalBytes > MAX_ATTACHMENT_INTAKE_BYTES) {
      setAttachmentIntakeError(
        t("console.attachment.batchTooLarge", {
          max: formatBytes(MAX_ATTACHMENT_INTAKE_BYTES),
          size: formatBytes(totalBytes)
        })
      );
      return;
    }

    const zipFiles = validFiles.filter(isZipAttachment);
    const ordinaryFiles = validFiles.filter((file) => !isZipAttachment(file));
    enqueueAttachmentUploads(ordinaryFiles);
    if (zipFiles.length) {
      setPendingZipFiles((current) => [...current, ...zipFiles]);
    }
  };

  const confirmZipAttachmentIntent = () => {
    const file = pendingZipFiles[0];
    if (!file) {
      return;
    }
    if (zipAttachmentIntent === "evidence_bundle") {
      enqueueAttachmentUploads([file], "evidence_bundle");
    } else {
      enqueueAttachmentUploads([file], "staged", zipAttachmentIntent);
    }
    setPendingZipFiles((current) => current.slice(1));
    setZipAttachmentIntent("archive");
  };

  const removeAttachmentUpload = (item: AttachmentUploadItem) => {
    if (item.status === "queued") {
      attachmentUploadQueueRef.current = attachmentUploadQueueRef.current.filter(
        (candidate) => candidate.id !== item.id
      );
    }
    if (item.status !== "uploading") {
      setAttachmentUploads((current) =>
        current.filter((candidate) => candidate.id !== item.id)
      );
    }
  };

  const retryPolling = async () => {
    if (!activeRun || activeRun.terminal) {
      return;
    }
    const generation = requestGeneration.current;
    const runToken = runGeneration.current + 1;
    runGeneration.current = runToken;
    setLoading(true);
    setError(null);
    const accepted: AgentRunAccepted = {
      schema_version: "traceusb.agent_run.v1",
      case_id: activeRun.case_id,
      run_id: activeRun.run_id,
      status: activeRun.status,
      terminal: false,
      poll_url: `/api/agent/runs/${activeRun.run_id}`,
      retry_after_ms: activeRun.retry_after_ms ?? 500
    };
    try {
      await pollRun(accepted, generation, runToken);
    } catch (currentError) {
      setError(
        currentError instanceof Error ? currentError.message : t("console.error.polling")
      );
    } finally {
      if (
        requestGeneration.current === generation &&
        runGeneration.current === runToken
      ) {
        setLoading(false);
      }
    }
  };

  const requestRunCancellation = () => {
    if (!activeRun || activeRun.terminal || cancelLoading) {
      return;
    }
    const run = activeRun;
    Modal.confirm({
      title: t("console.runtime.cancelConfirmTitle"),
      content: t("console.runtime.cancelConfirmDescription"),
      okText: t("console.runtime.cancelConfirmOk"),
      cancelText: t("console.runtime.cancelConfirmDismiss"),
      okButtonProps: { danger: true },
      onOk: async () => {
        const generation = requestGeneration.current;
        setCancelLoading(true);
        setCancelError(null);
        try {
          const response = await cancelAgentRun(run.run_id, caseId);
          if (requestGeneration.current !== generation) {
            return;
          }
          setActiveRun((current) => {
            if (!current || current.run_id !== run.run_id) {
              return current;
            }
            if ("runtime_context" in current) {
              return {
                ...current,
                status: response.status,
                terminal: response.terminal,
                retry_after_ms: response.retry_after_ms,
                cancellation: response.cancellation
              };
            }
            return {
              schema_version: "traceusb.agent_run.v1",
              case_id: current.case_id,
              run_id: current.run_id,
              status: response.status,
              terminal: response.terminal,
              poll_url: response.poll_url ?? current.poll_url,
              retry_after_ms: response.retry_after_ms,
              runtime_context: {
                run_id: current.run_id,
                thread_id: "",
                turn_id: "",
                status: response.status
              },
              cancellation: response.cancellation
            };
          });
          if (response.cancellation.phase === "unavailable") {
            setCancelLoading(false);
            messageApi.warning(t("console.runtime.cancelUnavailable"));
          } else {
            messageApi.info(t("console.runtime.cancelRequested"));
          }
        } catch (currentError) {
          if (requestGeneration.current === generation) {
            setCancelLoading(false);
            setCancelError(
              currentError instanceof Error
                ? currentError.message
                : t("console.runtime.cancelFailed")
            );
          }
        }
      }
    });
  };

  return (
    <section
      className="page-section investigation-console"
      id="ai-investigation-console"
      data-beginner-start={beginnerStartMode.kind === "start"}
    >
      {messageContextHolder}
      <div className="console-chat-header console-chat-toolbar">
        <Space wrap className="console-chat-actions">
          <Tag
            className="console-policy-tag"
            color={actionPolicyProfile === "commercial_5a" ? "gold" : "blue"}
            data-profile={actionPolicyProfile}
          >
            {t("console.policy")}: {actionPolicyDisplayName}
          </Tag>
          <Button
            type={
              pendingActionApprovals.length > 0 || pendingConfirmations.length > 0
                ? "primary"
                : "default"
            }
            ghost={pendingActionApprovals.length > 0 || pendingConfirmations.length > 0}
            onClick={() => setTaskDrawerOpen(true)}
          >
            {pendingActionApprovals.length > 0 || pendingConfirmations.length > 0
              ? `${t("console.chat.openTasks")} · ${
                  pendingActionApprovals.length + pendingConfirmations.length
                }`
              : t("console.chat.openDetails")}
          </Button>
        </Space>
      </div>

      <InvestigationNextStepStrip
        model={nextStepModel}
        onAction={handleNextStepAction}
      />

      <div
        ref={composerPanelRef}
        className="panel console-composer"
        data-drag-active={attachmentDragActive ? "true" : "false"}
        onDragEnter={(event) => {
          if (!Array.from(event.dataTransfer.types).includes("Files")) {
            return;
          }
          event.preventDefault();
          attachmentDragDepthRef.current += 1;
          setAttachmentDragActive(true);
        }}
        onDragOver={(event) => {
          if (!Array.from(event.dataTransfer.types).includes("Files")) {
            return;
          }
          event.preventDefault();
          event.dataTransfer.dropEffect = "copy";
        }}
        onDragLeave={(event) => {
          if (!Array.from(event.dataTransfer.types).includes("Files")) {
            return;
          }
          event.preventDefault();
          attachmentDragDepthRef.current = Math.max(
            0,
            attachmentDragDepthRef.current - 1
          );
          if (attachmentDragDepthRef.current === 0) {
            setAttachmentDragActive(false);
          }
        }}
        onDrop={(event) => {
          if (!Array.from(event.dataTransfer.types).includes("Files")) {
            return;
          }
          event.preventDefault();
          attachmentDragDepthRef.current = 0;
          setAttachmentDragActive(false);
          acceptAttachmentFiles(Array.from(event.dataTransfer.files));
        }}
      >
        {attachmentDragActive && (
          <div className="console-composer-drop-overlay" role="status">
            <UploadOutlined />
            <strong>{t("console.attachment.dropTitle")}</strong>
            <span>{t("console.attachment.dropDescription")}</span>
          </div>
        )}
        <Input.TextArea
          ref={composerInputRef}
          className="console-input"
          autoSize={{ minRows: 2, maxRows: 8 }}
          maxLength={MAX_COMPOSER_DRAFT_LENGTH}
          value={input}
          onChange={(event) => {
            setInput(event.target.value);
            setComposerPlacementNoticeKey(null);
            if (event.target.value.trim()) {
              setInputRequired(false);
            }
          }}
          onPaste={(event) => {
            const files = clipboardAttachmentFiles(event.clipboardData);
            if (!files.length) {
              return;
            }
            event.preventDefault();
            acceptAttachmentFiles(files);
          }}
          onPressEnter={(event) => {
            if (event.shiftKey || event.nativeEvent.isComposing) {
              return;
            }
            event.preventDefault();
            if (!loading && historyReady && !attachmentIntakePending) {
              void submit();
            }
          }}
          placeholder={t("console.composer.placeholder")}
        />
        <span
          className="trace-visually-hidden"
          role="status"
          aria-live="polite"
        >
          {composerPlacementNoticeKey ? t(composerPlacementNoticeKey) : ""}
        </span>
        {(turnMaterials.length > 0 ||
          attachmentUploads.length > 0 ||
          attachmentError ||
          attachmentIntakeError) && (
          <div className="console-composer-attachments" aria-live="polite">
            {attachmentIntakeError && (
              <Alert
                type="warning"
                showIcon
                message={t("console.attachment.intakeError")}
                description={attachmentIntakeError}
                closable
                onClose={() => setAttachmentIntakeError(null)}
              />
            )}
            {attachmentError && (
              <Alert
                type="warning"
                showIcon
                message={t("console.error.attachment")}
                description={attachmentError}
              />
            )}
            {attachmentUploads.length > 0 && (
              <Suspense
                fallback={
                  <Typography.Text type="secondary">
                    {t("console.attachment.controlsLoading")}
                  </Typography.Text>
                }
              >
                <LazyAttachmentUploadQueue
                  items={attachmentUploads}
                  onRemove={removeAttachmentUpload}
                />
              </Suspense>
            )}
            {turnMaterials.length > 0 && (
              <Suspense
                fallback={
                  <Typography.Text type="secondary">
                    {t("console.attachment.controlsLoading")}
                  </Typography.Text>
                }
              >
                <LazyConversationMaterialSurface
                  surface="current-turn"
                  items={turnMaterials}
                  disabled={loading}
                  onRemove={removeTurnMaterial}
                />
              </Suspense>
            )}
          </div>
        )}
        <div className="console-composer-footer">
          <Typography.Text type="secondary" className="console-composer-hint">
            {t("console.composer.hint")}
          </Typography.Text>
          <Space wrap>
            <input
              ref={attachmentInputRef}
              type="file"
              multiple
              hidden
              onChange={(event) => {
                acceptAttachmentFiles(Array.from(event.target.files ?? []));
                event.target.value = "";
              }}
            />
            <Button
              icon={<UploadOutlined />}
              onClick={() => attachmentInputRef.current?.click()}
            >
              {t("console.chat.attachmentButton")}
            </Button>
            <Button
              type="primary"
              icon={<SendOutlined />}
              loading={loading}
              disabled={!historyReady || attachmentIntakePending}
              onClick={() => void submit()}
            >
              {t("console.composer.send")}
            </Button>
          </Space>
        </div>
      </div>

      {(pendingActionApprovals.length > 0 || pendingConfirmations.length > 0) && (
        <Alert
          type="warning"
          showIcon
          className="console-pending-inline"
          message={t("console.chat.tasksTitle")}
          description={t("console.chat.tasksDescription")}
          action={
            <Button size="small" onClick={() => setTaskDrawerOpen(true)}>
              {t("console.chat.openTasks")}
            </Button>
          }
        />
      )}

      <div className="console-workbench-grid">
        <section
          ref={runStreamRef}
          className="console-run-stream"
          aria-label={t("console.workbench.runStream")}
          tabIndex={-1}
        >
          {(latestTurn || activeRun || loading) && (
            <div className="console-workbench-heading console-run-heading">
              <Typography.Text type="secondary">
                {loading
                  ? t("console.chat.assistantProgress")
                  : t("console.workbench.runStream")}
              </Typography.Text>
              {latestTurn?.runtime_context?.status && (
                <Tag color={statusColor(latestTurn.runtime_context.status)}>
                  {latestTurn.runtime_context.status}
                </Tag>
              )}
            </div>
          )}

          {(error || inputRequired) && (
            <Alert
              type="warning"
              showIcon
              className="workbench-alert"
              message={t("console.error.turnFailed")}
              description={
                inputRequired ? t("console.error.inputRequired") : error
              }
            />
          )}

          {activeRun && !taskDrawerOpen && (
            <RuntimeRunPanel
              run={activeRun}
              detailed={false}
              loading={loading}
              cancelLoading={cancelLoading}
              cancelError={cancelError}
              onCancel={requestRunCancellation}
              onRetry={() => void retryPolling()}
            />
          )}

          {continuationDraft && (
            <Alert
              type="success"
              showIcon
              className="workbench-alert console-continuation"
              message={t("console.run.continuationTitle")}
              description={
                <Space direction="vertical" className="full-width" size={6}>
                  <Typography.Text code copyable>
                    {continuationDraft}
                  </Typography.Text>
                  <Typography.Text type="secondary">
                    {t("console.run.continuationDescription")}
                  </Typography.Text>
                </Space>
              }
              action={
                <Button
                  type="primary"
                  icon={<SendOutlined />}
                  loading={loading}
                  disabled={!historyReady}
                  onClick={() => void submit(continuationDraft)}
                >
                  {t("console.run.continue")}
                </Button>
              }
            />
          )}

          <AgentConversationTimeline
            turns={turns}
            confirmations={confirmations}
            actionApprovals={actionApprovals}
            confirmationAuthorityState={confirmationAuthorityState}
            actionApprovalAuthorityState={actionApprovalAuthorityState}
            latestTurnId={latestTurn?.turn_id ?? null}
            activeRun={activeRun}
            historySummary={historySummary}
            historyLoading={historyLoading}
            historyError={historyError}
            onSelectTurn={(turnId) => {
              setSelectedTurnId(turnId);
              setTaskDrawerOpen(true);
            }}
            onSuggestion={placeInComposer}
            emptyContent={
              beginnerStartMode.kind === "start" ? (
                <div className="panel console-empty-state">
                  <Suspense
                    fallback={
                      <div className="console-beginner-loading" role="status">
                        {t("console.beginner.loading")}
                      </div>
                    }
                  >
                    <LazyBeginnerInvestigationStart
                      investigationObjective={durableInvestigationObjective}
                      materialState={beginnerMaterialState}
                      onUseObjective={placeInComposer}
                      onAddMaterials={() => attachmentInputRef.current?.click()}
                      onUsePrompt={placeInComposer}
                    />
                  </Suspense>
                </div>
              ) : null
            }
          />
        </section>

        <Drawer
          className="console-action-drawer"
          placement="right"
          width="min(560px, 100vw)"
          open={taskDrawerOpen}
          onClose={() => setTaskDrawerOpen(false)}
          destroyOnClose={false}
          title={
            <div>
              <Typography.Text className="section-kicker">
                {t("console.chat.openDetails")}
              </Typography.Text>
              <Typography.Title level={4}>{t("console.chat.tasksTitle")}</Typography.Title>
            </div>
          }
        >
          {(pendingActionApprovals.length > 0 || pendingConfirmations.length > 0) && (
            <Alert
              type="warning"
              showIcon
              className="console-drawer-pending-alert"
              message={t("console.chat.tasksTitle")}
              description={t("console.chat.tasksDescription")}
            />
          )}
          {activeRun && (
            <RuntimeRunPanel
              run={activeRun}
              detailed
              loading={loading}
              cancelLoading={cancelLoading}
              cancelError={cancelError}
              onCancel={requestRunCancellation}
              onRetry={() => void retryPolling()}
            />
          )}
          {selectedTurn && (
            <section className="console-drawer-turn-detail" aria-label={t("console.timeline.detailsTitle")}>
              <div className="console-drawer-turn-heading">
                <Typography.Text className="section-kicker">
                  {t("console.timeline.detailsEyebrow")}
                </Typography.Text>
                <Typography.Title level={4}>{t("console.timeline.detailsTitle")}</Typography.Title>
                <Typography.Text type="secondary">
                  {selectedTurn.turn_id === latestTurn?.turn_id
                    ? t("console.timeline.latestDetailsDescription")
                    : t("console.timeline.historicalDetailsDescription")}
                </Typography.Text>
              </div>
              <AgentTurnView
                turn={selectedTurn}
                onSuggestion={setInput}
                suggestionsEnabled={selectedTurn.turn_id === latestTurn?.turn_id}
                confirmations={confirmations}
                resolvingConfirmationId={resolvingConfirmationId}
                onResolveConfirmation={resolveConfirmation}
              />
            </section>
          )}
        <aside
          className="console-action-rail"
          aria-label={t("console.workbench.actionRail")}
        >
          <div className="console-workbench-heading console-rail-heading">
            <div>
              <Typography.Title level={4}>
                {t("console.workbench.actionRail")}
              </Typography.Title>
              <Typography.Text type="secondary">
                {t("console.workbench.actionRailDescription")}
              </Typography.Text>
            </div>
          </div>

          <div className="panel console-rail-panel console-turn-inspector">
            <div className="console-rail-panel-heading">
              <div>
                <Typography.Title level={5}>
                  {t("console.workbench.turnInspector")}
                </Typography.Title>
                <Typography.Text type="secondary">
                  {t("console.workbench.turnInspectorDescription")}
                </Typography.Text>
              </div>
              <Tag>{turns.length}</Tag>
            </div>
            <Alert
              type={
                historyError || historySummary?.history_integrity_status === "degraded"
                  ? "warning"
                  : "info"
              }
              showIcon
              className="console-rail-alert"
              message={t("console.history.title")}
              description={
                historyLoading
                  ? t("console.history.loading")
                  : historyError
                    ? historyError
                    : historySummary?.history_integrity_status === "degraded"
                      ? t("console.history.degraded", {
                          count: turns.length,
                          invalid: historySummary.invalid_count
                        })
                      : t("console.history.recovered", { count: turns.length })
              }
            />
            {turns.length > 0 && (
              <List
                className="console-turn-list"
                size="small"
                dataSource={turns}
                renderItem={(turn) => (
                  <List.Item
                    className={
                      selectedTurn?.turn_id === turn.turn_id
                        ? "console-turn-list-item is-selected"
                        : "console-turn-list-item"
                    }
                    actions={[
                      <Button
                        key={turn.turn_id}
                        size="small"
                        type={selectedTurn?.turn_id === turn.turn_id ? "primary" : "default"}
                        onClick={() => {
                          setSelectedTurnId(turn.turn_id);
                          setTaskDrawerOpen(true);
                        }}
                      >
                        {t("console.history.view")}
                      </Button>
                    ]}
                  >
                    <List.Item.Meta
                      title={
                        <Space wrap size={6}>
                          <Typography.Text code ellipsis={{ tooltip: turn.turn_id }}>
                            {turn.turn_id}
                          </Typography.Text>
                          <Tag color={statusColor(turn.runtime_context?.status ?? "unknown")}>
                            {turn.runtime_context?.status ?? "unknown"}
                          </Tag>
                        </Space>
                      }
                      description={turn.user_message}
                    />
                  </List.Item>
                )}
              />
            )}
          </div>

          <div className="panel console-rail-panel semantic-approval">
            <div className="console-rail-panel-heading">
              <div>
                <Typography.Title level={5}>{t("console.approval.title")}</Typography.Title>
                <Typography.Text type="secondary">
                  {t("console.approval.summary", {
                    count: pendingActionApprovals.length
                  })}
                </Typography.Text>
              </div>
              <Button
                aria-label={t("console.approval.refresh")}
                icon={<ReloadOutlined />}
                loading={actionApprovalLoading}
                onClick={() => {
                  const targetCaseId = caseId;
                  const generation = actionApprovalGeneration.current;
                  setActionApprovalLoading(true);
                  setActionApprovalError(null);
                  const approvalRequest = refreshActionApprovals(
                    generation,
                    targetCaseId
                  );
                  const approvalFence = readFence(
                    targetCaseId,
                    generation,
                    actionApprovalReadGeneration.current
                  );
                  void approvalRequest
                    .catch((currentError) => {
                      if (
                        isCurrentReadFence(
                          approvalFence,
                          activeCaseRef.current,
                          actionApprovalGeneration.current,
                          actionApprovalReadGeneration.current
                        )
                      ) {
                        setActionApprovalError(
                          currentError instanceof Error
                            ? currentError.message
                            : t("console.approval.listFailed")
                        );
                      }
                    })
                    .finally(() => {
                      if (
                        isCurrentReadFence(
                          approvalFence,
                          activeCaseRef.current,
                          actionApprovalGeneration.current,
                          actionApprovalReadGeneration.current
                        )
                      ) {
                        setActionApprovalLoading(false);
                      }
                    });
                }}
              />
            </div>
            {actionApprovalError && (
              <Alert
                type="warning"
                showIcon
                className="console-rail-alert"
                message={t("console.error.actionApproval")}
                description={actionApprovalError}
              />
            )}
            {actionApprovals.length ? (
              <List
                className="console-rail-list"
                dataSource={actionApprovals}
                renderItem={(item) => (
                  <List.Item>
                    <ActionApprovalCard
                      approval={item}
                      resolving={resolvingActionApprovalId === item.approval_id}
                      resolutionBusy={resolvingActionApprovalId !== null}
                      onResolve={openActionDecision}
                      onPrepareRetry={prepareActionRetry}
                    />
                  </List.Item>
                )}
              />
            ) : (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={t("console.approval.empty")}
              />
            )}
          </div>

          <div className="panel console-rail-panel semantic-confirmation">
            <div className="console-rail-panel-heading">
              <div>
                <Typography.Title level={5}>
                  {t("console.confirmation.title")}
                </Typography.Title>
                <Typography.Text type="secondary">
                  {t("console.confirmation.summary", {
                    count: pendingConfirmations.length
                  })}
                </Typography.Text>
              </div>
              <Button
                aria-label={t("console.confirmation.refresh")}
                icon={<ReloadOutlined />}
                loading={confirmationLoading}
                onClick={() => {
                  const targetCaseId = caseId;
                  const generation = confirmationGeneration.current;
                  setConfirmationLoading(true);
                  setConfirmationError(null);
                  const confirmationRequest = refreshConfirmations(
                    generation,
                    targetCaseId
                  );
                  const confirmationFence = readFence(
                    targetCaseId,
                    generation,
                    confirmationReadGeneration.current
                  );
                  void confirmationRequest
                    .catch((currentError) => {
                      if (
                        isCurrentReadFence(
                          confirmationFence,
                          activeCaseRef.current,
                          confirmationGeneration.current,
                          confirmationReadGeneration.current
                        )
                      ) {
                        setConfirmationError(
                          currentError instanceof Error
                            ? currentError.message
                            : t("console.confirmation.listFailed")
                        );
                      }
                    })
                    .finally(() => {
                      if (
                        isCurrentReadFence(
                          confirmationFence,
                          activeCaseRef.current,
                          confirmationGeneration.current,
                          confirmationReadGeneration.current
                        )
                      ) {
                        setConfirmationLoading(false);
                      }
                    });
                }}
              />
            </div>
            {confirmationError && (
              <Alert
                type="warning"
                showIcon
                className="console-rail-alert"
                message={t("console.error.confirmation")}
                description={confirmationError}
              />
            )}
            {confirmations.length ? (
              <List
                className="console-rail-list"
                dataSource={confirmations}
                renderItem={(item) => (
                  <List.Item>
                    <ConfirmationCard
                      confirmation={item}
                      resolving={resolvingConfirmationId === item.confirmation_id}
                      resolutionBusy={resolvingConfirmationId !== null}
                      onResolve={resolveConfirmation}
                    />
                  </List.Item>
                )}
              />
            ) : (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={t("console.confirmation.empty")}
              />
            )}
          </div>

          <div className="panel console-rail-panel semantic-evidence">
            <div className="console-rail-panel-heading">
              <div>
                <Typography.Title level={5}>{t("console.attachment.title")}</Typography.Title>
                <Typography.Text type="secondary">
                  {t("console.attachment.summary")}
                </Typography.Text>
              </div>
            </div>
            <Space wrap className="console-rail-actions">
              <Button
                icon={<ReloadOutlined />}
                disabled={attachmentLoading}
                onClick={() => {
                  const targetCaseId = caseId;
                  const generation = attachmentGeneration.current;
                  setAttachmentLoading(true);
                  setAttachmentError(null);
                  const attachmentRequest = refreshAttachments(
                    generation,
                    targetCaseId
                  );
                  const attachmentFence = readFence(
                    targetCaseId,
                    generation,
                    attachmentReadGeneration.current
                  );
                  void attachmentRequest
                    .catch((currentError) => {
                      if (
                        isCurrentReadFence(
                          attachmentFence,
                          activeCaseRef.current,
                          attachmentGeneration.current,
                          attachmentReadGeneration.current
                        )
                      ) {
                        setAttachmentError(
                          currentError instanceof Error
                            ? currentError.message
                            : t("console.attachment.listFailed")
                        );
                      }
                    })
                    .finally(() => {
                      if (
                        isCurrentReadFence(
                          attachmentFence,
                          activeCaseRef.current,
                          attachmentGeneration.current,
                          attachmentReadGeneration.current
                        )
                      ) {
                        setAttachmentLoading(false);
                      }
                    });
                }}
              >
                {t("console.attachment.refresh")}
              </Button>
            </Space>
            {attachmentError && (
              <Alert
                type="warning"
                showIcon
                className="console-rail-alert"
                message={t("console.error.attachment")}
                description={attachmentError}
              />
            )}
            {attachments.length ? (
              <Suspense
                fallback={
                  <Typography.Text type="secondary">
                    {t("console.attachment.controlsLoading")}
                  </Typography.Text>
                }
              >
                <LazyConversationMaterialSurface
                  surface="case-selector"
                  attachments={attachments}
                  selectedIds={turnMaterials
                    .filter((item) => item.kind === "attachment")
                    .map((item) => item.id)}
                  onSelect={addAttachmentToTurn}
                />
              </Suspense>
            ) : (
              <Typography.Text type="secondary">
                {t("console.attachment.empty")}
              </Typography.Text>
            )}
          </div>

          <Suspense fallback={null}>
            <InvestigationHandoffPanel
              caseId={caseId}
              compact
              disabled={Boolean(activeRun && !activeRun.terminal)}
              disabledReason={t("handoff.waitForRunDescription")}
              onExported={(exportedCaseId) => {
              if (activeCaseRef.current !== exportedCaseId) {
                return;
              }
              const generation = requestGeneration.current;
              setDossierLoading(true);
              void refreshDossier(generation, exportedCaseId)
                .catch((currentError) => {
                  if (requestGeneration.current === generation) {
                    setDossierError(
                      currentError instanceof Error
                        ? currentError.message
                        : t("console.dossier.refreshFailed")
                    );
                  }
                })
                .finally(() => {
                  if (requestGeneration.current === generation) {
                    setDossierLoading(false);
                  }
                });
              }}
            />
          </Suspense>

          {taskDrawerOpen && (
            <Suspense fallback={null}>
              <LazyCloudEvidenceEgressPanel caseId={caseId} />
            </Suspense>
          )}


          <div className="console-deferred-inspectors">
      <Alert
        type="info"
        showIcon
        className="workbench-alert console-principle-alert"
        message={t("console.agentFirst.title")}
        description={t("console.agentFirst.description")}
      />

      <CaseSituationBar
        mission={mission}
        missionLoading={missionLoading}
        missionError={missionError}
        findings={findings}
        findingsLoading={findingsLoading}
        findingsError={findingsError}
        dossier={dossier}
        dossierLoading={dossierLoading}
        dossierError={dossierError}
      />

      <section className="console-supporting-inspectors" aria-label={t("console.supporting.title")}>
        <div className="console-supporting-heading">
          <Typography.Text className="section-kicker">
            {t("console.supporting.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.supporting.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("console.supporting.description")}
          </Typography.Text>
        </div>
        <details className="console-supporting-inspector">
          <summary>{t("console.mission.title")}</summary>
          <div className="console-supporting-inspector-body">
      <MissionControlHeader
        mission={mission}
        loading={missionLoading}
        error={missionError}
        onOpenRun={(runId) => void openMissionRun(runId)}
        onRefresh={() => {
          const targetCaseId = caseId;
          const generation = requestGeneration.current;
          setMissionLoading(true);
          const missionRequest = refreshMission(generation, targetCaseId);
          const missionFence = readFence(
            targetCaseId,
            generation,
            missionReadGeneration.current
          );
          void missionRequest
            .catch((currentError) => {
              if (
                isCurrentReadFence(
                  missionFence,
                  activeCaseRef.current,
                  requestGeneration.current,
                  missionReadGeneration.current
                )
              ) {
                setMissionError(
                  currentError instanceof Error
                    ? currentError.message
                    : t("console.mission.refreshFailed")
                );
              }
            })
            .finally(() => {
              if (
                isCurrentReadFence(
                  missionFence,
                  activeCaseRef.current,
                  requestGeneration.current,
                  missionReadGeneration.current
                )
              ) {
                setMissionLoading(false);
              }
            });
        }}
      />

          </div>
        </details>
        <details className="console-supporting-inspector">
          <summary>{t("console.findings.title")}</summary>
          <div className="console-supporting-inspector-body">
      <CaseFindingsPanel
        findings={findings}
        loading={findingsLoading}
        error={findingsError}
        onRefresh={() => {
          const generation = requestGeneration.current;
          setFindingsLoading(true);
          void refreshFindings(generation, caseId)
            .catch((currentError) => {
              if (requestGeneration.current === generation) {
                setFindingsError(
                  currentError instanceof Error
                    ? currentError.message
                    : t("console.findings.refreshFailed")
                );
              }
            })
            .finally(() => {
              if (requestGeneration.current === generation) {
                setFindingsLoading(false);
              }
            });
        }}
        onOpenEvidence={openFindingEvidence}
      />

          </div>
        </details>
        <details className="console-supporting-inspector">
          <summary>{t("console.dossier.title")}</summary>
          <div className="console-supporting-inspector-body">
      <CaseDossierDeliveryStrip
        dossier={dossier}
        loading={dossierLoading}
        error={dossierError}
        onRefresh={() => {
          const generation = requestGeneration.current;
          setDossierLoading(true);
          void refreshDossier(generation, caseId)
            .catch((currentError) => {
              if (requestGeneration.current === generation) {
                setDossierError(
                  currentError instanceof Error
                    ? currentError.message
                    : t("console.dossier.refreshFailed")
                );
              }
            })
            .finally(() => {
              if (requestGeneration.current === generation) {
                setDossierLoading(false);
              }
            });
        }}
        onOpenRun={(runId) => void openMissionRun(runId)}
      />

          </div>
        </details>
        <details className="console-supporting-inspector">
          <summary>{t("console.reviewTrust.title")}</summary>
          <div className="console-supporting-inspector-body">
            <Suspense
              fallback={
                <Typography.Text type="secondary">
                  {t("console.reviewTrust.loading")}
                </Typography.Text>
              }
            >
              <ReviewDeliveryTrustPanel
                caseId={caseId}
                refreshToken={reviewRefreshToken}
              />
            </Suspense>
          </div>
        </details>
        <details className="console-supporting-inspector">
          <summary>{t("console.responseGuidance.title")}</summary>
          <div className="console-supporting-inspector-body">
            <Suspense
              fallback={
                <Typography.Text type="secondary">
                  {t("console.responseGuidance.loading")}
                </Typography.Text>
              }
            >
              <ResponseGuidancePanel
                caseId={caseId}
                refreshToken={responseGuidanceRefreshToken}
              />
            </Suspense>
          </div>
        </details>
        <details className="console-supporting-inspector">
          <summary>{t("console.finalReportTrust.title")}</summary>
          <div className="console-supporting-inspector-body">
            <Suspense
              fallback={
                <Typography.Text type="secondary">
                  {t("console.finalReportTrust.loading")}
                </Typography.Text>
              }
            >
              <FinalReportDeliveryTrustPanel caseId={caseId} compact />
            </Suspense>
          </div>
        </details>
      </section>
          </div>
        </aside>
        </Drawer>
      </div>

      <Modal
        open={actionDecisionDraft !== null}
        title={
          actionDecisionDraft
            ? t("console.approval.resolveTitle", {
                decision:
                  actionDecisionDraft.decision === "approved"
                    ? t("console.approval.approve")
                    : t("console.approval.reject"),
                id: actionDecisionDraft.approval.approval_id
              })
            : t("console.approval.title")
        }
        okText={
          actionDecisionDraft?.decision === "approved"
            ? t("console.approval.confirmApprove")
            : t("console.approval.confirmReject")
        }
        okButtonProps={{
          danger: actionDecisionDraft?.decision === "rejected",
          disabled: !operatorLabel.trim()
        }}
        confirmLoading={
          Boolean(actionDecisionDraft) &&
          resolvingActionApprovalId === actionDecisionDraft?.approval.approval_id
        }
        onOk={() => void submitActionDecision()}
        onCancel={() => {
          if (!resolvingActionApprovalId) {
            setActionDecisionDraft(null);
            setOperatorLabel("");
            setActionDecisionNote("");
          }
        }}
        maskClosable={!resolvingActionApprovalId}
        closable={!resolvingActionApprovalId}
      >
        <Space direction="vertical" className="full-width" size={12}>
          <Alert
            type={actionDecisionDraft?.decision === "approved" ? "warning" : "info"}
            showIcon
            message={t("console.approval.operatorLabelTitle")}
            description={t("console.approval.operatorLabelDescription")}
          />
          <div>
            <Typography.Text strong>
              {t("console.approval.operatorLabel")}
            </Typography.Text>
            <Input
              value={operatorLabel}
              maxLength={200}
              autoComplete="off"
              onChange={(event) => setOperatorLabel(event.target.value)}
              placeholder={t("console.approval.operatorLabelPlaceholder")}
            />
          </div>
          <div>
            <Typography.Text strong>{t("console.approval.note")}</Typography.Text>
            <Input.TextArea
              value={actionDecisionNote}
              maxLength={2000}
              rows={4}
              onChange={(event) => setActionDecisionNote(event.target.value)}
              placeholder={t("console.approval.notePlaceholder")}
            />
          </div>
        </Space>
      </Modal>

      {pendingZipFiles.length > 0 && (
        <Suspense fallback={null}>
          <LazyZipAttachmentIntentModal
            open
            filename={pendingZipFiles[0]?.name ?? "ZIP"}
            intent={zipAttachmentIntent}
            onIntentChange={setZipAttachmentIntent}
            onConfirm={confirmZipAttachmentIntent}
            onSkip={() => {
              setPendingZipFiles((current) => current.slice(1));
              setZipAttachmentIntent("archive");
            }}
          />
        </Suspense>
      )}

      <ArtifactViewerDrawer
        caseId={caseId}
        open={findingArtifactOpen}
        request={findingArtifactRequest}
        onClose={() => setFindingArtifactOpen(false)}
      />
    </section>
  );
}

function formatBytes(size: number): string {
  if (size < 1024) {
    return `${size} B`;
  }
  if (size < 1024 * 1024) {
    return `${(size / 1024).toFixed(1)} KiB`;
  }
  return `${(size / (1024 * 1024)).toFixed(1)} MiB`;
}

function isZipAttachment(file: File): boolean {
  return file.name.trim().toLowerCase().endsWith(".zip");
}

function clipboardAttachmentFiles(dataTransfer: DataTransfer): File[] {
  const itemFiles = Array.from(dataTransfer.items)
    .filter((item) => item.kind === "file")
    .map((item) => item.getAsFile())
    .filter((file): file is File => Boolean(file));
  const files = itemFiles.length ? itemFiles : Array.from(dataTransfer.files);
  const timestamp = Date.now();
  return files.map((file, index) => {
    if (file.name.trim()) {
      return file;
    }
    const extension = clipboardImageExtension(file.type);
    return new File(
      [file],
      `clipboard-${timestamp}-${index + 1}.${extension}`,
      {
        type: file.type,
        lastModified: timestamp
      }
    );
  });
}

function clipboardImageExtension(contentType: string): string {
  if (contentType === "image/jpeg") {
    return "jpg";
  }
  if (contentType === "image/webp") {
    return "webp";
  }
  if (contentType === "image/gif") {
    return "gif";
  }
  if (contentType === "image/bmp") {
    return "bmp";
  }
  return "png";
}

function ActionApprovalCard({
  approval,
  resolving,
  resolutionBusy,
  onResolve,
  onPrepareRetry
}: {
  approval: ActionApproval;
  resolving: boolean;
  resolutionBusy: boolean;
  onResolve: (
    approval: ActionApproval,
    decision: "approved" | "rejected"
  ) => void;
  onPrepareRetry: (approval: ActionApproval) => void;
}) {
  const { t } = useI18n();
  if (approval.status === "orphaned") {
    return (
      <Card
        size="small"
        title={
          <Space wrap>
            <Tag color="red">orphaned</Tag>
            <Typography.Text copyable>{approval.approval_id}</Typography.Text>
          </Space>
        }
      >
        <Alert
          type="error"
          showIcon
          message={t("console.approval.authorityMissing")}
          description={t("console.approval.orphanedDescription")}
        />
      </Card>
    );
  }

  const commandPreview = approval.action?.command_text
    ? boundedCommandPreview(approval.action.command_text)
    : "";
  return (
    <Card
      size="small"
      title={
        <Space wrap>
          <Tag color={actionApprovalStatusColor(approval.status)}>
            {approval.status}
          </Tag>
          {approval.risk_tier && (
            <Tag color={approval.risk_tier === "critical" ? "red" : "orange"}>
              {approval.risk_tier}
            </Tag>
          )}
          <Typography.Text copyable>{approval.approval_id}</Typography.Text>
        </Space>
      }
    >
      <Space direction="vertical" className="full-width" size={8}>
        <Typography.Text strong>
          {approval.target || t("console.approval.unknownTarget")}
        </Typography.Text>
        {approval.purpose && (
          <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
            {approval.purpose}
          </Typography.Paragraph>
        )}
        <Space wrap>
          <Tag color="gold">{t("console.approval.oneAction")}</Tag>
          <Tag color="gold">{t("console.approval.oneUse")}</Tag>
          <Tag>TTL {approval.ttl_seconds ?? 1800}s</Tag>
          {(approval.risk_categories ?? []).map((item) => (
            <Tag key={item} color="volcano">
              {item}
            </Tag>
          ))}
        </Space>
        {commandPreview && (
          <div>
            <Typography.Text type="secondary">
              {t("console.approval.commandPreview")}
            </Typography.Text>
            <br />
            <Typography.Text code copyable>
              {commandPreview}
            </Typography.Text>
          </div>
        )}
        <Space wrap>
          {(approval.evidence_ids ?? []).map((item) => (
            <Tag key={item} color="blue">
              {item}
            </Tag>
          ))}
          {(approval.task_ids ?? []).map((item) => (
            <Tag key={item} color="purple">
              {item}
            </Tag>
          ))}
        </Space>
        {approval.action_digest && (
          <Typography.Text copyable type="secondary">
            {t("console.approval.actionDigest")}: {approval.action_digest}
          </Typography.Text>
        )}
        {approval.source_run_id && (
          <Typography.Text copyable type="secondary">
            {t("console.approval.sourceRun")}: {approval.source_run_id}
          </Typography.Text>
        )}
        {approval.source_tool_call_id && (
          <Typography.Text copyable type="secondary">
            {t("console.approval.sourceToolCall")}: {approval.source_tool_call_id}
          </Typography.Text>
        )}
        {approval.status === "pending" ? (
          <Space wrap>
            <Button
              type="primary"
              icon={<CheckOutlined />}
              loading={resolving}
              disabled={resolutionBusy}
              onClick={() => onResolve(approval, "approved")}
            >
              {t("console.approval.approve")}
            </Button>
            <Button
              danger
              icon={<CloseOutlined />}
              loading={resolving}
              disabled={resolutionBusy}
              onClick={() => onResolve(approval, "rejected")}
            >
              {t("console.approval.reject")}
            </Button>
          </Space>
        ) : approval.status === "approved" ? (
          <Alert
            type="warning"
            showIcon
            message={t("console.approval.approvedNotExecuted")}
            description={
              <Space direction="vertical" className="full-width" size={6}>
                <Typography.Text>
                  {t("console.approval.expires", {
                    expires:
                      approval.approval_expires_at ||
                      t("console.approval.unknown")
                  })}
                </Typography.Text>
                <Button onClick={() => onPrepareRetry(approval)}>
                  {t("console.approval.prepareRetry")}
                </Button>
              </Space>
            }
          />
        ) : approval.status === "consumed" ? (
          <Alert
            type={
              approval.result_status === "completed"
                ? "success"
                : approval.result_status
                  ? "warning"
                  : "error"
            }
            showIcon
            message={t("console.approval.consumed", {
              status:
                approval.result_status || t("console.approval.resultPending")
            })}
            description={
              <Space direction="vertical" className="full-width" size={4}>
                <Typography.Text copyable>
                  {t("console.approval.command")}:{" "}
                  {approval.result_command_id ||
                    t("console.approval.notRecorded")}
                </Typography.Text>
                <Typography.Text copyable>
                  {t("console.approval.evidence")}:{" "}
                  {approval.result_evidence_id ||
                    t("console.approval.notRecorded")}
                </Typography.Text>
                <Typography.Text copyable type="secondary">
                  {t("console.approval.consumingSource")}:{" "}
                  {approval.consuming_source_ref ||
                    t("console.approval.unknown")}
                </Typography.Text>
              </Space>
            }
          />
        ) : (
          <Alert
            type={approval.status === "rejected" ? "warning" : "error"}
            showIcon
            message={t("console.approval.status", { status: approval.status })}
            description={approval.decision_note || t("console.approval.unusable")}
          />
        )}
        <Space wrap>
          <Tag color="gold">{t("console.approval.workflowState")}</Tag>
          <Tag color="blue">{t("console.approval.notConfirmed")}</Tag>
          <Tag color="default">{t("console.approval.selfDeclared")}</Tag>
        </Space>
      </Space>
    </Card>
  );
}

function boundedCommandPreview(value: string): string {
  return value.length <= 500 ? value : `${value.slice(0, 500)}…`;
}

function actionApprovalStatusColor(status: ActionApproval["status"]): string {
  if (status === "approved") {
    return "green";
  }
  if (status === "consumed") {
    return "blue";
  }
  if (status === "pending") {
    return "gold";
  }
  return "red";
}

function ConfirmationCard({
  confirmation,
  resolving,
  resolutionBusy,
  onResolve
}: {
  confirmation: AgentConfirmation;
  resolving: boolean;
  resolutionBusy: boolean;
  onResolve: (
    confirmation: AgentConfirmation,
    decision: "approved" | "rejected"
  ) => Promise<void>;
}) {
  const { t } = useI18n();
  if (confirmation.status === "orphaned") {
    return (
      <Card
        size="small"
        title={
          <Space wrap>
            <Tag color="red">orphaned</Tag>
            <Typography.Text copyable>{confirmation.confirmation_id}</Typography.Text>
          </Space>
        }
      >
        <Alert
          type="error"
          showIcon
          message={t("console.confirmation.authorityMissing")}
          description={t("console.confirmation.orphanedDescription")}
        />
      </Card>
    );
  }

  return (
    <Card
      size="small"
      title={
        <Space wrap>
          <Tag color={confirmationStatusColor(confirmation.status)}>
            {confirmation.status}
          </Tag>
          <Typography.Text copyable>{confirmation.confirmation_id}</Typography.Text>
        </Space>
      }
    >
      <Space direction="vertical" className="full-width" size={8}>
        <Typography.Text strong>
          {confirmation.question || t("console.confirmation.defaultQuestion")}
        </Typography.Text>
        {confirmation.context && (
          <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
            {confirmation.context}
          </Typography.Paragraph>
        )}
        {confirmation.requested_action && (
          <Alert
            type="info"
            showIcon
            message={t("console.confirmation.requestedAction")}
            description={confirmation.requested_action}
          />
        )}
        <Space wrap>
          <Tag color="gold">{t("console.confirmation.workflowState")}</Tag>
          <Tag color="blue">{t("console.confirmation.notConfirmed")}</Tag>
          {(confirmation.evidence_ids ?? []).map((item) => (
            <Tag key={item}>{item}</Tag>
          ))}
        </Space>
        {confirmation.source_run_id && (
          <Typography.Text copyable type="secondary">
            {t("console.confirmation.sourceRun")}: {confirmation.source_run_id}
          </Typography.Text>
        )}
        {confirmation.source_tool_call_id && (
          <Typography.Text copyable type="secondary">
            {t("console.confirmation.sourceToolCall")}:{" "}
            {confirmation.source_tool_call_id}
          </Typography.Text>
        )}
        {confirmation.status === "pending" ? (
          <Space wrap>
            <Button
              type="primary"
              icon={<CheckOutlined />}
              loading={resolving}
              disabled={resolutionBusy}
              onClick={() => void onResolve(confirmation, "approved")}
            >
              {t("console.approval.approve")}
            </Button>
            <Button
              danger
              icon={<CloseOutlined />}
              loading={resolving}
              disabled={resolutionBusy}
              onClick={() => void onResolve(confirmation, "rejected")}
            >
              {t("console.approval.reject")}
            </Button>
          </Space>
        ) : (
          <Alert
            type={confirmation.status === "approved" ? "success" : "warning"}
            showIcon
            message={t("console.confirmation.immutableDecision", {
              status: confirmation.status
            })}
            description={
              confirmation.decision_note || t("console.confirmation.noNote")
            }
          />
        )}
      </Space>
    </Card>
  );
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

function AgentTurnView({
  turn,
  onSuggestion,
  suggestionsEnabled = true,
  confirmations,
  resolvingConfirmationId,
  onResolveConfirmation
}: {
  turn: AgentChatResponse;
  onSuggestion: (value: string) => void;
  suggestionsEnabled?: boolean;
  confirmations: AgentConfirmation[];
  resolvingConfirmationId: string | null;
  onResolveConfirmation: (
    confirmation: AgentConfirmation,
    decision: "approved" | "rejected"
  ) => Promise<void>;
}) {
  const { t } = useI18n();
  const [artifactOpen, setArtifactOpen] = useState(false);
  const [artifactRequest, setArtifactRequest] = useState<ArtifactViewRequest | null>(
    null
  );
  const openArtifact = (artifact: AgentArtifactRef) => {
    setArtifactRequest({
      ref_type: "rel_path",
      ref: artifact.rel_path,
      artifact: "file"
    });
    setArtifactOpen(true);
  };
  const primaryTurnArtifact = turn.terminal_artifact ?? turn.turn_artifact;
  const hasTurnConfirmation = turn.tool_calls.some(
    (call) => Boolean(call.confirmation_request)
  );

  return (
    <>
      <Space direction="vertical" className="full-width console-turn-view" size={16}>
      <div className="console-message-stack">
        <Space direction="vertical" className="full-width" size={10}>
          <div className="console-user-message">
            <Typography.Text className="console-message-label">
              {t("console.turn.userMessage")}
            </Typography.Text>
            <Typography.Paragraph>{turn.user_message}</Typography.Paragraph>
            {turn.runtime_context?.turn_materials?.refs.length ? (
              <Suspense fallback={null}>
                <LazyConversationMaterialSurface
                  surface="turn-receipt"
                  refs={turn.runtime_context.turn_materials.refs}
                />
              </Suspense>
            ) : null}
          </div>
          <div
            className={`console-assistant-message ${
              turn.confirmed_fact ? "semantic-confirmed" : "semantic-advisory"
            }`}
          >
            <Typography.Text className="console-message-label">
              TraceUSB
            </Typography.Text>
            <SafeMarkdown value={turn.assistant_message} className="console-assistant-markdown" />
            <Space wrap className="console-turn-summary">
              <Tag
                color={turn.confirmed_fact ? "green" : "purple"}
                className="console-turn-trust-label"
              >
                {turn.confirmed_fact
                  ? t("console.chat.evidenceConfirmed")
                  : t("console.chat.advisory")}
              </Tag>
              <Tag color="cyan">
                {t("console.chat.toolsSummary", { count: turn.tool_calls.length })}
              </Tag>
              <Tag color="blue">
                {t("console.chat.evidenceSummary", { count: turn.evidence_refs.length })}
              </Tag>
              {primaryTurnArtifact?.rel_path && (
                <Button size="small" onClick={() => openArtifact(primaryTurnArtifact)}>
                  {t("console.turn.openArtifact")}
                </Button>
              )}
            </Space>
          </div>
        </Space>
      </div>

      {turn.blockers.length > 0 && (
        <div className="console-turn-guidance console-turn-blockers">
          <Typography.Title level={5}>{t("console.turn.blockers")}</Typography.Title>
          <List
            dataSource={turn.blockers}
            renderItem={(item) => (
              <List.Item>
                <Alert
                  type="warning"
                  showIcon
                  className="full-width"
                  message={item.title}
                  description={item.message}
                />
              </List.Item>
            )}
          />
        </div>
      )}

      {turn.next_suggestions.length > 0 && (
        <div className="console-turn-guidance console-turn-suggestions">
          <Space align="baseline" wrap>
            <Typography.Title level={5}>{t("console.turn.suggestions")}</Typography.Title>
            {!suggestionsEnabled && (
              <Typography.Text type="secondary">
                {t("console.timeline.historicalSuggestion")}
              </Typography.Text>
            )}
          </Space>
          <Space wrap>
            {turn.next_suggestions.map((item) => (
              <Button
                key={item}
                disabled={!suggestionsEnabled}
                onClick={() => onSuggestion(item)}
              >
                {item}
              </Button>
            ))}
          </Space>
        </div>
      )}

      <details className="console-turn-details" open={hasTurnConfirmation}>
        <summary>{t("console.chat.showMore")}</summary>
        <div className="console-turn-details-body">
        <Space wrap className="console-turn-technical-meta">
          <Tag color={turn.advisory ? "purple" : "green"}>
            advisory={String(turn.advisory)}
          </Tag>
          <Tag color={turn.confirmed_fact ? "green" : "blue"}>
            confirmed_fact={String(turn.confirmed_fact)}
          </Tag>
          <Tag color={turn.side_effects.executes_commands ? "red" : "green"}>
            executes_commands={String(turn.side_effects.executes_commands)}
          </Tag>
          {turn.runtime_context && (
            <Tag color="cyan">
              Run {turn.runtime_context.run_id} / Thread {turn.runtime_context.thread_id} /
              Turn {turn.runtime_context.turn_id}
            </Tag>
          )}
          {turn.runtime_context?.conversation_context && (
            <Tag color="geekblue">
              {t("console.turn.context", {
                count: turn.runtime_context.conversation_context.count
              })}
            </Tag>
          )}
          {turn.truncated_counts && Object.values(turn.truncated_counts).some(Boolean) && (
            <Tag color="orange">
              {t("console.turn.truncated", {
                counts: JSON.stringify(turn.truncated_counts)
              })}
            </Tag>
          )}
        </Space>

      <div className="panel">
        <Typography.Title level={5}>{t("console.turn.plan")}</Typography.Title>
        <List
          dataSource={turn.plan}
          renderItem={(item) => (
            <List.Item>
              <Space direction="vertical" className="full-width" size={4}>
                <Space wrap>
                  <Tag color={statusColor(item.status)}>{item.status}</Tag>
                  <Typography.Text strong>{item.step}</Typography.Text>
                </Space>
                <Typography.Text type="secondary">{item.tool_name}</Typography.Text>
              </Space>
            </List.Item>
          )}
        />
      </div>

      <div className="panel">
        <Typography.Title level={5}>{t("console.turn.toolCalls")}</Typography.Title>
        <List
          className="console-tool-call-list"
          grid={{ gutter: 12, column: 1 }}
          dataSource={turn.tool_calls}
          renderItem={(item) => (
            <List.Item>
              <ToolCallCard
                call={item}
                onArtifact={openArtifact}
                confirmation={
                  item.confirmation_request
                    ? confirmations.find(
                        (candidate) =>
                          candidate.confirmation_id ===
                          item.confirmation_request?.confirmation_id
                      ) ?? item.confirmation_request
                    : undefined
                }
                resolvingConfirmationId={resolvingConfirmationId}
                onResolveConfirmation={onResolveConfirmation}
              />
            </List.Item>
          )}
        />
      </div>

      <div className="panel semantic-evidence">
        <Typography.Title level={5}>{t("console.turn.evidence")}</Typography.Title>
        {turn.evidence_refs.length ? (
          <Space wrap>
            {turn.evidence_refs.map((item) => (
              <Tag color="cyan" key={item}>
                {item}
              </Tag>
            ))}
          </Space>
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={t("console.turn.evidenceEmpty")}
          />
        )}
      </div>

      <div className="panel">
        <Typography.Title level={5}>{t("console.turn.artifacts")}</Typography.Title>
        <ArtifactTags artifacts={turn.artifact_refs} onOpen={openArtifact} />
      </div>

        </div>
      </details>
      </Space>
      <ArtifactViewerDrawer
        caseId={turn.case_id}
        open={artifactOpen}
        request={artifactRequest}
        onClose={() => setArtifactOpen(false)}
      />
    </>
  );
}

function CaseDossierDeliveryStrip({
  dossier,
  loading,
  error,
  onRefresh,
  onOpenRun
}: {
  dossier: CaseDossierResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenRun: (runId: string) => void;
}) {
  const { t } = useI18n();
  if (!dossier) {
    return (
      <div className="panel console-dossier is-loading">
        <div className="console-dossier-heading">
          <div>
            <Typography.Text className="console-dossier-eyebrow">
              {t("console.dossier.eyebrow")}
            </Typography.Text>
            <Typography.Title level={4}>
              {loading ? t("console.dossier.loading") : t("console.dossier.unavailable")}
            </Typography.Title>
          </div>
          <Button
            type="text"
            icon={<ReloadOutlined />}
            onClick={onRefresh}
            aria-label={t("console.dossier.refresh")}
          />
        </div>
        <Alert
          type={error ? "warning" : "info"}
          showIcon
          message={error ?? t("console.dossier.boundary")}
          description={t("console.dossier.boundary")}
        />
      </div>
    );
  }

  const run = dossier.latest_run;
  const handoff = dossier.latest_handoff;
  const report = dossier.report_review;
  const readiness = dossier.delivery_readiness;
  const warningCount = dossier.warnings.length;
  const runLabel = dossierRunLabel(run.state, t);
  const handoffLabel = dossierHandoffLabel(handoff.continuation_status, t);
  const reportReady = report.review_saved || report.final_draft_saved;
  const refs = dossier.summary.refs;
  const handoffReasons = handoff.reason_codes
    .slice(0, 3)
    .map((reason) => localizeHandoffReason(t, reason));
  const handoffActions = handoff.next_actions
    .slice(0, 3)
    .map((action) => localizeHandoffAction(t, action));
  const handoffRefSummary = [
    handoff.claim_refs.length > 0
      ? t("console.dossier.handoffRefs.claims", {
          refs: handoff.claim_refs.slice(0, 3).join(", ")
        })
      : "",
    handoff.evidence_refs.length > 0
      ? t("console.dossier.handoffRefs.evidence", {
          refs: handoff.evidence_refs.slice(0, 3).join(", ")
        })
      : "",
    handoff.task_refs.length > 0
      ? t("console.dossier.handoffRefs.tasks", {
          refs: handoff.task_refs.slice(0, 3).join(", ")
        })
      : "",
    handoff.audit_refs.length > 0
      ? t("console.dossier.handoffRefs.audit", {
          refs: handoff.audit_refs.slice(0, 3).join(", ")
        })
      : ""
  ]
    .filter(Boolean)
    .join(" · ");
  const runAuthorityDegraded = run.state === "authority_degraded";
  const readinessLabel = deliveryReadinessLabel(readiness.status, t);
  const readinessStages = readiness.stages.slice(0, 5);

  return (
    <div className="panel console-dossier">
      <div className="console-dossier-heading">
        <div className="console-dossier-title-block">
          <Typography.Text className="console-dossier-eyebrow">
            {t("console.dossier.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.dossier.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("console.dossier.description")}
          </Typography.Text>
        </div>
        <Space wrap>
          <Tag color={dossierRunColor(run.state)}>
            {t("console.dossier.latestRun")}: {runLabel}
          </Tag>
          <Tag color={dossierHandoffColor(handoff.continuation_status)}>
            {t("console.dossier.latestHandoff")}: {handoffLabel}
          </Tag>
          <Tag color={deliveryReadinessColor(readiness.status)}>
            {t("console.dossier.readiness.label")}: {readinessLabel}
          </Tag>
          <Button
            type="text"
            icon={<ReloadOutlined />}
            onClick={onRefresh}
            aria-label={t("console.dossier.refresh")}
          />
        </Space>
      </div>

      <div className="console-dossier-metrics">
        <DossierMetric
          label={t("console.dossier.confirmed", {
            count: dossier.summary.confirmed_count
          })}
          tone="confirmed"
        />
        <DossierMetric
          label={t("console.dossier.advisory", {
            count: dossier.summary.advisory_count
          })}
          tone="advisory"
        />
        <DossierMetric
          label={t("console.dossier.hypothesis", {
            count: dossier.summary.hypothesis_count
          })}
          tone="hypothesis"
        />
        <DossierMetric
          label={t("console.dossier.blockers", {
            count: dossier.summary.blocker_count
          })}
          tone={dossier.summary.blocker_count > 0 ? "warning" : "neutral"}
        />
      </div>

      <div className="console-dossier-delivery-grid">
        <div className="console-dossier-delivery-card console-dossier-readiness-card">
          <Typography.Text strong>{t("console.dossier.readiness.title")}</Typography.Text>
          <Typography.Text type="secondary">
            {t("console.dossier.readiness.description")}
          </Typography.Text>
          <Tag color={deliveryReadinessColor(readiness.status)}>{readinessLabel}</Tag>
          <Space wrap size={4}>
            {readinessStages.map((stage) => (
              <Tag key={stage.stage_id} color={deliveryReadinessColor(stage.status)}>
                {deliveryStageLabel(stage.stage_id, t)}: {deliveryReadinessLabel(stage.status, t)}
              </Tag>
            ))}
          </Space>
          {readiness.reason_codes.length > 0 && (
            <Typography.Text type="secondary" ellipsis>
              {t("console.dossier.readiness.reviewReasons", {
                count: readiness.reason_codes.length
              })}
            </Typography.Text>
          )}
          {readiness.next_actions.length > 0 && (
            <Typography.Text type="secondary" ellipsis>
              {t("console.dossier.readiness.nextActionOwner", {
                action: deliveryActionLabel(readiness.next_actions[0].action_code, t),
                owner: deliveryActionOwnerLabel(readiness.next_actions[0].owner, t)
              })}
            </Typography.Text>
          )}
        </div>
        <div className="console-dossier-delivery-card">
          <Typography.Text strong>{t("console.dossier.latestRun")}</Typography.Text>
          <Typography.Text type="secondary">
            {run.run_id || t("console.dossier.run.none")}
          </Typography.Text>
          <Tag color={dossierRunColor(run.state)}>{runLabel}</Tag>
          {run.run_id && (
            <Button
              type="link"
              size="small"
              onClick={() => onOpenRun(run.run_id)}
            >
              {t("console.dossier.openRun")}
            </Button>
          )}
          {runAuthorityDegraded && (
            <Typography.Text type="warning">
              {t("console.dossier.run.authorityDegraded")}
            </Typography.Text>
          )}
        </div>
        <div className="console-dossier-delivery-card">
          <Typography.Text strong>{t("console.dossier.latestHandoff")}</Typography.Text>
          <Typography.Text type="secondary">
            {handoff.handoff_id || t("console.dossier.noHandoff")}
          </Typography.Text>
          <Tag color={dossierHandoffColor(handoff.continuation_status)}>
            {handoffLabel}
          </Tag>
          {handoff.next_actions.length > 0 && (
            <Typography.Text type="secondary" ellipsis>
              {t("console.dossier.handoffNextActions", {
                actions: handoffActions.join(" · ")
              })}
            </Typography.Text>
          )}
          {handoffReasons.length > 0 && (
            <Typography.Text type="secondary" ellipsis>
              {t("console.dossier.handoffReasons", {
                reasons: handoffReasons.join(" · ")
              })}
            </Typography.Text>
          )}
          {handoffRefSummary && (
            <Typography.Text type="secondary" ellipsis>
              {handoffRefSummary}
            </Typography.Text>
          )}
        </div>
        <div className="console-dossier-delivery-card">
          <Typography.Text strong>{t("console.dossier.reportReview")}</Typography.Text>
          <Typography.Text type="secondary">
            {reportReady
              ? t("console.dossier.reportReady")
              : t("console.dossier.reportPending")}
          </Typography.Text>
          <Space wrap size={4}>
            {report.review_saved && (
              <Tag color="green">{t("console.dossier.reviewSaved")}</Tag>
            )}
            {report.final_draft_saved && (
              <Tag color="cyan">
                {t("console.dossier.draftSaved", {
                  count: report.final_draft_count
                })}
              </Tag>
            )}
          </Space>
        </div>
      </div>

      <div className="console-dossier-footer">
        <Typography.Text type="secondary">
          {t("console.dossier.refs", {
            claims: refs.confirmed_claim_ids.length + refs.advisory_claim_ids.length,
            evidence: refs.evidence_ids.length
          })}
        </Typography.Text>
        <Typography.Text type="secondary">
          {warningCount > 0
            ? t("console.dossier.warning", { count: warningCount })
            : t("console.dossier.noWarnings")}
        </Typography.Text>
      </div>

      {(error || warningCount > 0 || run.state === "outcome_unknown" || runAuthorityDegraded) && (
        <Alert
          className="console-dossier-warning"
          type={runAuthorityDegraded || run.state === "outcome_unknown" ? "warning" : "info"}
          showIcon
          message={
            error ??
            (runAuthorityDegraded
              ? t("console.dossier.run.authorityDegraded")
              : warningCount > 0
                ? t("console.dossier.warning", { count: warningCount })
                : t("console.dossier.runBoundary"))
          }
          description={
            runAuthorityDegraded
              ? t("console.dossier.run.authorityDegradedDescription")
              : run.state === "outcome_unknown"
                ? t("console.dossier.runBoundary")
                : t("console.dossier.boundary")
          }
        />
      )}
    </div>
  );
}

function DossierMetric({
  label,
  tone
}: {
  label: string;
  tone: "confirmed" | "advisory" | "hypothesis" | "warning" | "neutral";
}) {
  return (
    <div className={`console-dossier-metric is-${tone}`}>
      <span>{label}</span>
    </div>
  );
}

function dossierRunLabel(
  state: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
) {
  const keys: Record<string, I18nKey> = {
    none: "console.dossier.run.none",
    active: "console.dossier.run.active",
    completed: "console.dossier.run.completed",
    cancelled: "console.dossier.run.cancelled",
    outcome_unknown: "console.dossier.run.outcomeUnknown",
    completed_race: "console.dossier.run.completedRace",
    authority_degraded: "console.dossier.run.authorityDegraded"
  };
  return t(keys[state] ?? "console.dossier.run.unknown");
}

function dossierRunColor(state: string): string {
  if (state === "authority_degraded") return "orange";
  if (state === "outcome_unknown") return "orange";
  if (state === "cancelled") return "default";
  if (state === "completed" || state === "completed_race") return "green";
  if (state === "active") return "blue";
  return "gold";
}

function dossierHandoffLabel(
  status: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
) {
  const keys: Record<string, I18nKey> = {
    ready: "console.dossier.handoff.ready",
    review_required: "console.dossier.handoff.reviewRequired",
    unavailable: "console.dossier.handoff.unavailable"
  };
  return t(keys[status] ?? "console.dossier.handoff.unavailable");
}

function dossierHandoffColor(status: string): string {
  if (status === "ready") return "green";
  if (status === "review_required") return "orange";
  return "red";
}

function deliveryReadinessLabel(
  status: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
) {
  const keys: Record<string, I18nKey> = {
    ready: "console.dossier.readiness.ready",
    review_required: "console.dossier.readiness.reviewRequired",
    unavailable: "console.dossier.readiness.unavailable"
  };
  return t(keys[status] ?? "console.dossier.readiness.unknown", { status });
}

function deliveryReadinessColor(status: string): string {
  if (status === "ready") return "green";
  if (status === "review_required") return "orange";
  return "red";
}

function deliveryStageLabel(
  stageId: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
) {
  const keys: Record<string, I18nKey> = {
    run: "console.dossier.readiness.stage.run",
    review: "console.dossier.readiness.stage.review",
    report: "console.dossier.readiness.stage.report",
    response_guidance: "console.dossier.readiness.stage.responseGuidance",
    handoff: "console.dossier.readiness.stage.handoff"
  };
  return t(keys[stageId] ?? "console.dossier.readiness.stage.unknown", { stageId });
}

function deliveryActionLabel(
  actionCode: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
) {
  const keys: Record<string, I18nKey> = {
    investigation_review_generate: "console.dossier.readiness.action.review",
    final_report_draft_generate: "console.dossier.readiness.action.reportDraft",
    final_report_export: "console.dossier.readiness.action.reportExport",
    export_investigation_handoff: "console.dossier.readiness.action.handoffExport",
    operator_review_delivery: "console.dossier.readiness.action.operatorReview",
    resolve_run_uncertainty: "console.dossier.readiness.action.resolveRun"
  };
  return t(keys[actionCode] ?? "console.dossier.readiness.action.unknown", {
    actionCode
  });
}

function deliveryActionOwnerLabel(
  owner: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
) {
  const keys: Record<string, I18nKey> = {
    agent_existing_tool: "console.dossier.readiness.owner.agentExistingTool",
    operator: "console.dossier.readiness.owner.operator"
  };
  return t(keys[owner] ?? "console.dossier.readiness.owner.unknown", { owner });
}

function CaseFindingsPanel({
  findings,
  loading,
  error,
  onRefresh,
  onOpenEvidence
}: {
  findings: CaseFindingsResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenEvidence: (evidenceId: string) => void;
}) {
  const { t } = useI18n();

  if (!findings) {
    return (
      <div className="panel console-findings is-loading">
        <div className="console-findings-heading">
          <div>
            <Typography.Text className="console-findings-eyebrow">
              {t("console.findings.eyebrow")}
            </Typography.Text>
            <Typography.Title level={4}>
              {t("console.findings.title")}
            </Typography.Title>
          </div>
          <Button
            aria-label={t("console.findings.refresh")}
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
          />
        </div>
        <Alert
          type={error ? "warning" : "info"}
          showIcon
          message={error ?? t("console.findings.loading")}
          description={
            error ? t("console.findings.loadFailed") : t("console.findings.boundary")
          }
        />
      </div>
    );
  }

  const { summary } = findings;
  return (
    <div className="panel console-findings">
      <div className="console-findings-heading">
        <div className="console-findings-title-block">
          <Typography.Text className="console-findings-eyebrow">
            {t("console.findings.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.findings.title")}</Typography.Title>
          <Typography.Text type="secondary">
            {t("console.findings.description")}
          </Typography.Text>
        </div>
        <Space wrap>
          <Tag color="green">
            {t("console.findings.confirmed", { count: summary.confirmed_count })}
          </Tag>
          <Tag color="purple">
            {t("console.findings.advisory", { count: summary.advisory_count })}
          </Tag>
          <Button
            aria-label={t("console.findings.refresh")}
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
          />
        </Space>
      </div>

      {findings.warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          className="console-findings-warning"
          message={t("console.findings.authorityWarning")}
          description={t("console.findings.authorityWarningDescription")}
        />
      )}

      {error && (
        <Alert
          type="warning"
          showIcon
          className="console-findings-refresh-warning"
          message={error}
          description={t("console.findings.refreshFailedDescription")}
        />
      )}

      {findings.findings.length === 0 ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={
            <div>
              <Typography.Text>{t("console.findings.empty")}</Typography.Text>
              <Typography.Paragraph type="secondary">
                {t("console.findings.emptyBoundary")}
              </Typography.Paragraph>
            </div>
          }
        />
      ) : (
        <List
          className="console-findings-list"
          dataSource={findings.findings}
          renderItem={(item) => (
            <List.Item key={item.finding_id}>
              <CaseFindingCard finding={item} onOpenEvidence={onOpenEvidence} />
            </List.Item>
          )}
        />
      )}
    </div>
  );
}

function CaseFindingCard({
  finding,
  onOpenEvidence
}: {
  finding: CaseFinding;
  onOpenEvidence: (evidenceId: string) => void;
}) {
  const { t } = useI18n();
  const semantic = finding.finding;
  const advisoryHypothesis = finding.advisory && !semantic;
  const category =
    semantic?.finding_category ??
    (advisoryHypothesis ? "advisory_hypotheses" : "legacy_confirmed_facts");
  const disposition =
    semantic?.disposition ?? (advisoryHypothesis ? "hypothesis" : "confirmed_fact");
  return (
    <div
      className={`console-finding-card ${
        finding.confirmed_fact ? "is-confirmed" : "is-advisory"
      }`}
    >
      <div className="console-finding-card-heading">
        <Space wrap size={6}>
          <Tag color={finding.confirmed_fact ? "green" : "purple"}>
            {finding.confirmed_fact
              ? t("console.findings.confirmedTag")
              : t("console.findings.advisoryTag")}
          </Tag>
          <Tag>{findingCategoryLabel(category, t)}</Tag>
          <Tag>{findingDispositionLabel(disposition, t)}</Tag>
        </Space>
        <Typography.Text code ellipsis={{ tooltip: finding.claim_id }}>
          {finding.claim_id}
        </Typography.Text>
      </div>
      <Typography.Paragraph className="console-finding-text">
        {finding.text}
      </Typography.Paragraph>
      <div className="console-finding-card-footer">
        <Space wrap size={4}>
          <Typography.Text type="secondary">
            {t("console.findings.evidenceRefs")}
          </Typography.Text>
          {finding.evidence_refs.length ? (
            finding.evidence_refs.map((evidenceId) => (
              <Button
                key={evidenceId}
                type="link"
                size="small"
                onClick={() => onOpenEvidence(evidenceId)}
              >
                {evidenceId}
              </Button>
            ))
          ) : (
            <Typography.Text type="secondary">
              {t("console.findings.noEvidence")}
            </Typography.Text>
          )}
        </Space>
        <Typography.Text type="secondary" className="console-finding-authority">
          {t("console.findings.authorityRef", {
            run: finding.authority.run_id,
            tool: finding.authority.tool_call_id
          })}
        </Typography.Text>
      </div>
    </div>
  );
}

function findingCategoryLabel(
  category: string,
  t: ReturnType<typeof useI18n>["t"]
): string {
  const keys: Record<string, I18nKey> = {
    incident_attribution: "console.findings.category.attribution",
    independent_security_finding: "console.findings.category.independent",
    negative_observation: "console.findings.category.negative",
    control_validation: "console.findings.category.control",
    advisory_hypotheses: "console.findings.category.hypothesis",
    legacy_confirmed_facts: "console.findings.category.legacy"
  };
  return t(keys[category] ?? "console.findings.category.unknown");
}

function findingDispositionLabel(
  disposition: string,
  t: ReturnType<typeof useI18n>["t"]
): string {
  const keys: Record<string, I18nKey> = {
    attributed: "console.findings.disposition.attributed",
    unresolved_due_evidence_gap: "console.findings.disposition.unresolved",
    excluded: "console.findings.disposition.excluded",
    confirmed: "console.findings.disposition.confirmed",
    suspected: "console.findings.disposition.suspected",
    no_hit_observed: "console.findings.disposition.noHit",
    effective_in_test_window: "console.findings.disposition.effective",
    ineffective_in_test_window: "console.findings.disposition.ineffective",
    inconclusive: "console.findings.disposition.inconclusive",
    hypothesis: "console.findings.disposition.hypothesis",
    confirmed_fact: "console.findings.disposition.legacy"
  };
  return t(keys[disposition] ?? "console.findings.disposition.unknown");
}

function MissionControlHeader({
  mission,
  loading,
  error,
  onOpenRun,
  onRefresh
}: {
  mission: CaseMissionResponse | null;
  loading: boolean;
  error: string | null;
  onOpenRun: (runId: string) => void;
  onRefresh: () => void;
}) {
  const { locale, t } = useI18n();

  if (!mission) {
    return (
      <div className="panel console-mission is-loading">
        <div className="console-mission-heading">
          <div>
            <Typography.Text className="console-mission-eyebrow">
              {t("console.mission.eyebrow")}
            </Typography.Text>
            <Typography.Title level={4}>
              {loading ? t("console.mission.loading") : t("console.mission.unavailable")}
            </Typography.Title>
          </div>
          <Button
            aria-label={t("console.mission.refresh")}
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
          />
        </div>
        {error && <Alert type="warning" showIcon message={error} />}
      </div>
    );
  }

  const coverage = mission.coverage;
  const firstAction = mission.next_actions[0];
  const latestRunRef = mission.run_summary.latest_run_ref;
  const missionColor = missionStatusColor(mission.status);
  return (
    <div className="panel console-mission">
      <div className="console-mission-heading">
        <div className="console-mission-title-block">
          <Typography.Text className="console-mission-eyebrow">
            {t("console.mission.eyebrow")}
          </Typography.Text>
          <Typography.Title level={4}>{t("console.mission.title")}</Typography.Title>
          <Typography.Text type="secondary" className="console-mission-objective">
            {mission.objective || t("console.mission.objectivePending")}
          </Typography.Text>
        </div>
        <Space wrap className="console-mission-statuses">
          <Tag color="cyan">{missionPhaseLabel(mission.phase, t)}</Tag>
          <Tag color={missionColor}>{missionStatusLabel(mission.status, t)}</Tag>
          <Button
            aria-label={t("console.mission.refresh")}
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={onRefresh}
          />
        </Space>
      </div>

      <div className="console-mission-metrics">
        <MissionMetric label={t("console.mission.metric.evidence")} value={coverage.evidence_count} />
        <MissionMetric
          label={t("console.mission.metric.claims")}
          value={coverage.verified_claim_count}
        />
        <MissionMetric label={t("console.mission.metric.tasks")} value={coverage.task_count} />
        <MissionMetric label={t("console.mission.metric.commands")} value={coverage.command_count} />
        <MissionMetric
          label={t("console.mission.metric.runs")}
          value={mission.run_summary.total}
        />
        <MissionMetric
          label={t("console.mission.metric.blockers")}
          value={mission.blockers.length}
          tone={mission.blockers.length > 0 ? "warning" : undefined}
        />
      </div>

      <div className="console-mission-footer">
        <div className="console-mission-footer-copy">
          <Typography.Text strong>{t("console.mission.nextAction")}</Typography.Text>
          <Typography.Text type="secondary">
            {firstAction?.title ?? t("console.mission.noNextAction")}
          </Typography.Text>
        </div>
        <Space wrap size={6}>
          {firstAction?.requires_explicit_operator_action && (
            <Tag color="blue">{t("console.mission.operatorAction")}</Tag>
          )}
          {mission.pending_confirmations.count > 0 && (
            <Tag color="gold">
              {t("console.mission.pendingConfirmations", {
                count: mission.pending_confirmations.count
              })}
            </Tag>
          )}
          {mission.pending_approvals.count > 0 && (
            <Tag color="gold">
              {t("console.mission.pendingApprovals", {
                count: mission.pending_approvals.count
              })}
            </Tag>
          )}
          {mission.warnings.length > 0 && (
            <Tag color="orange">
              {t("console.mission.authorityWarnings", {
                count: mission.warnings.length
              })}
            </Tag>
          )}
        </Space>
      </div>

      {latestRunRef && (
        <div className="console-mission-run-ref">
          <Space wrap size={6}>
            <Typography.Text type="secondary">
              {t("console.mission.latestRun")}
            </Typography.Text>
            <Typography.Text code ellipsis={{ tooltip: latestRunRef.run_id }}>
              {latestRunRef.run_id}
            </Typography.Text>
            <Tag color={statusColor(latestRunRef.status)}>
              {runtimeRunStatusLabel(latestRunRef.status, t)}
            </Tag>
            <Typography.Text
              type="secondary"
              title={latestRunRef.updated_at}
            >
              {t("console.mission.latestRunUpdatedAt", {
                value: formatRuntimeRunUpdatedAt(latestRunRef.updated_at, locale)
              })}
            </Typography.Text>
            <Button
              type="link"
              size="small"
              onClick={() => onOpenRun(latestRunRef.run_id)}
            >
              {t("console.mission.openRun")}
            </Button>
          </Space>
        </div>
      )}

      {(mission.status === "degraded" || error) && (
        <Alert
          type="warning"
          showIcon
          className="console-mission-warning"
          message={error ?? t("console.mission.degraded")}
          description={t("console.mission.boundary")}
        />
      )}
    </div>
  );
}

function MissionMetric({
  label,
  value,
  tone
}: {
  label: string;
  value: number;
  tone?: "warning";
}) {
  return (
    <div className={tone === "warning" ? "console-mission-metric is-warning" : "console-mission-metric"}>
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  );
}

function missionPhaseLabel(
  phase: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
): string {
  const keys: Record<string, string> = {
    intake: "console.mission.phase.intake",
    collection: "console.mission.phase.collection",
    correlation: "console.mission.phase.correlation",
    conclusion: "console.mission.phase.conclusion",
    delivery: "console.mission.phase.delivery"
  };
  return t((keys[phase] ?? "console.mission.phase.unknown") as I18nKey);
}

function missionStatusLabel(
  status: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
): string {
  const keys: Record<string, string> = {
    idle: "console.mission.status.idle",
    running: "console.mission.status.running",
    waiting_input: "console.mission.status.waitingInput",
    blocked: "console.mission.status.blocked",
    completed: "console.mission.status.completed",
    degraded: "console.mission.status.degraded"
  };
  return t((keys[status] ?? "console.mission.status.unknown") as I18nKey);
}

function missionStatusColor(status: string): string {
  if (status === "completed") return "green";
  if (status === "running") return "blue";
  if (status === "waiting_input") return "gold";
  if (status === "blocked" || status === "degraded") return "orange";
  return "default";
}

function runtimeRunStatusLabel(
  status: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
): string {
  const keys: Record<string, string> = {
    created: "console.mission.runStatus.created",
    planning: "console.mission.runStatus.planning",
    running: "console.mission.runStatus.running",
    waiting_input: "console.mission.runStatus.waitingInput",
    interrupted: "console.mission.runStatus.interrupted",
    completed: "console.mission.runStatus.completed",
    planning_failed: "console.mission.runStatus.planningFailed",
    max_steps_reached: "console.mission.runStatus.maxStepsReached",
    failed: "console.mission.runStatus.failed",
    cancelled: "console.mission.runStatus.cancelled"
  };
  return t((keys[status] ?? "console.mission.runStatus.unknown") as I18nKey);
}

function cancellationPhaseLabel(
  phase: string,
  t: (key: I18nKey, values?: Record<string, string | number>) => string
): string {
  const keys: Record<string, string> = {
    requested: "console.runtime.phase.requested",
    cancelling: "console.runtime.phase.cancelling",
    cancelled: "console.runtime.phase.cancelled",
    interrupted: "console.runtime.phase.interrupted",
    completed_race: "console.runtime.phase.completedRace",
    unavailable: "console.runtime.phase.unavailable"
  };
  return t((keys[phase] ?? "console.runtime.phase.unknown") as I18nKey);
}

function formatRuntimeRunUpdatedAt(updatedAt: string, locale: string): string {
  const parsed = new Date(updatedAt);
  if (!updatedAt || Number.isNaN(parsed.getTime())) {
    return updatedAt || "—";
  }
  try {
    return new Intl.DateTimeFormat(locale, {
      dateStyle: "short",
      timeStyle: "medium"
    }).format(parsed);
  } catch {
    return updatedAt;
  }
}

function RuntimeRunPanel({
  run,
  detailed = true,
  loading,
  cancelLoading,
  cancelError,
  onCancel,
  onRetry
}: {
  run: AgentRunAccepted | AgentRunStatus;
  detailed?: boolean;
  loading: boolean;
  cancelLoading: boolean;
  cancelError: string | null;
  onCancel: () => void;
  onRetry: () => void;
}) {
  const { t } = useI18n();
  const runtimeContext = "runtime_context" in run ? run.runtime_context : null;
  const cancellationPhase = "cancellation" in run ? run.cancellation?.phase : undefined;
  const outcomeUnknown =
    run.status === "interrupted" ||
    ("result_status" in run && run.result_status === "outcome_unknown") ||
    cancellationPhase === "interrupted";
  const cancelling = cancelLoading || cancellationPhase === "cancelling";
  const terminalCancellationNotice =
    Boolean(cancellationPhase) &&
    (run.terminal || cancellationPhase === "interrupted" || cancellationPhase === "cancelled");
  const terminalFailure =
    run.terminal && ["failed", "planning_failed", "max_steps_reached"].includes(run.status);
  const failureGuidance =
    "failure_guidance" in run
      ? run.failure_guidance ?? run.result?.failure_guidance
      : undefined;
  const showRuntimeAlert =
    outcomeUnknown ||
    cancelling ||
    terminalCancellationNotice ||
    terminalFailure ||
    Boolean(cancelError) ||
    !run.terminal;
  const canCancel =
    !run.terminal &&
    !outcomeUnknown &&
    !cancelling &&
    ["created", "planning", "running", "waiting_input"].includes(run.status);
  if (
    !detailed &&
    run.terminal &&
    !outcomeUnknown &&
    !cancelling &&
    !terminalCancellationNotice &&
    !terminalFailure &&
    !cancelError
  ) {
    return null;
  }
  return (
    <div
      className={`panel console-runtime-panel ${
        detailed ? "" : "console-runtime-panel-compact"
      }`}
    >
      <Space direction="vertical" className="full-width" size={8}>
        <Space wrap>
          {detailed ? (
            <Typography.Title level={5} style={{ margin: 0 }}>
              {t("console.runtime.title")}
            </Typography.Title>
          ) : (
            <Typography.Text strong>{t("console.runtime.compactTitle")}</Typography.Text>
          )}
          <Tag color={statusColor(run.status)}>
            {runtimeRunStatusLabel(run.status, t)}
          </Tag>
          {detailed && (
            <Tag color={run.terminal ? "green" : "processing"}>
              terminal={String(run.terminal)}
            </Tag>
          )}
          {cancellationPhase && (
            <Tag color={outcomeUnknown ? "volcano" : "orange"}>
              {t("console.runtime.cancellationPhase", { phase: cancellationPhaseLabel(cancellationPhase, t) })}
            </Tag>
          )}
        </Space>
        {detailed && (
          <>
            <Typography.Text copyable>
              {t("console.runtime.runId")}: {run.run_id}
            </Typography.Text>
            {runtimeContext?.thread_id && (
              <Typography.Text copyable>
                {t("console.runtime.threadId")}: {runtimeContext.thread_id}
              </Typography.Text>
            )}
            {runtimeContext?.turn_id && (
              <Typography.Text copyable>
                {t("console.runtime.turnId")}: {runtimeContext.turn_id}
              </Typography.Text>
            )}
          </>
        )}
        {showRuntimeAlert && (
          <Alert
            type={
              outcomeUnknown
                ? "warning"
                : terminalFailure
                  ? "error"
                  : terminalCancellationNotice
                    ? "success"
                    : "info"
            }
            showIcon
            message={
              outcomeUnknown
                ? t("console.runtime.outcomeUnknownTitle")
                : cancellationPhase === "cancelled"
                  ? t("console.runtime.cancelledTitle")
                : cancellationPhase === "completed_race"
                    ? t("console.runtime.completedRaceTitle")
                    : terminalFailure
                      ? t("console.runtime.failedTitle")
                      : cancelling
                        ? t("console.runtime.cancelling")
                        : loading
                          ? t("console.runtime.polling")
                          : t("console.runtime.paused")
            }
            description={
              outcomeUnknown
                ? t("console.runtime.outcomeUnknownDescription")
                : cancellationPhase === "cancelled"
                  ? t("console.runtime.cancelledDescription")
                  : cancellationPhase === "completed_race"
                    ? t("console.runtime.completedRaceDescription")
                    : cancellationPhase === "unavailable"
                      ? t("console.runtime.cancelUnavailable")
                      : terminalFailure
                        ? t("console.runtime.failedDescription")
                        : t("console.runtime.description")
            }
            action={
              <Space wrap>
                {canCancel && (
                  <Button danger size="small" onClick={onCancel}>
                    {t("console.runtime.cancel")}
                  </Button>
                )}
                {cancelling && (
                  <Button danger size="small" loading disabled>
                    {t("console.runtime.cancelling")}
                  </Button>
                )}
                {!run.terminal && !outcomeUnknown && !loading && !cancelling && (
                  <Button size="small" onClick={onRetry}>
                    {t("console.runtime.retry")}
                  </Button>
                )}
              </Space>
            }
          />
        )}
        {failureGuidance && <RuntimeFailureGuidance guidance={failureGuidance} />}
        {cancelError && (
          <Alert
            type="error"
            showIcon
            message={t("console.runtime.cancelFailed")}
            description={cancelError}
          />
        )}
      </Space>
    </div>
  );
}

function ToolCallCard({
  call,
  onArtifact,
  confirmation,
  resolvingConfirmationId,
  onResolveConfirmation
}: {
  call: AgentToolCall;
  onArtifact: (artifact: AgentArtifactRef) => void;
  confirmation?: AgentConfirmation;
  resolvingConfirmationId: string | null;
  onResolveConfirmation: (
    confirmation: AgentConfirmation,
    decision: "approved" | "rejected"
  ) => Promise<void>;
}) {
  const { t } = useI18n();
  return (
    <Card
      className={`console-tool-card semantic-${toolCallSemantic(call)}`}
      size="small"
      title={
        <Space wrap>
          <Tag color={statusColor(call.status)}>{call.status}</Tag>
          <span>{call.tool_name}</span>
        </Space>
      }
    >
      <Space direction="vertical" className="full-width" size={8}>
        <Typography.Paragraph>{call.result_summary}</Typography.Paragraph>
        {call.pcap_protocol_result && (
          <PcapProtocolResultPanel result={call.pcap_protocol_result} />
        )}
        {call.windows_host_collection_result && (
          <WindowsHostCollectionResultPanel
            result={call.windows_host_collection_result}
          />
        )}
        {call.windows_persistence_collection_result && (
          <WindowsPersistenceCollectionResultPanel
            result={call.windows_persistence_collection_result}
          />
        )}
        {call.windows_authenticode_result && (
          <WindowsAuthenticodeResultPanel
            result={call.windows_authenticode_result}
          />
        )}
        {call.image_ocr_result && (
          <ImageOcrResultPanel result={call.image_ocr_result} />
        )}
        {call.registry_hive_result && (
          <RegistryHiveResultPanel result={call.registry_hive_result} />
        )}
        {call.yara_x_result && (
          <YaraXResultPanel result={call.yara_x_result} />
        )}
        {call.safe_archive_inventory_result && (
          <SafeArchiveInventoryResultPanel
            result={call.safe_archive_inventory_result}
          />
        )}
        {call.tool_name === "confirmation_request" && confirmation && (
          <ConfirmationCard
            confirmation={confirmation}
            resolving={resolvingConfirmationId === confirmation.confirmation_id}
            resolutionBusy={resolvingConfirmationId !== null}
            onResolve={onResolveConfirmation}
          />
        )}
        {call.tool_name === "task_transition" && (
          <Tag color="blue">{t("console.tool.workflowAdvisory")}</Tag>
        )}
        {call.tool_name === "graph_hypothesis_commit" && (
          <Tag color="gold">{t("console.tool.hypothesisAdvisory")}</Tag>
        )}
        {call.graph_refs && (
          <Space direction="vertical" size={4}>
            <Typography.Text copyable>
              {t("console.tool.graphNode")}: {call.graph_refs.node_id}
            </Typography.Text>
            <Space wrap>
              <Typography.Text type="secondary">
                {t("console.tool.graphEdges")}:
              </Typography.Text>
              {call.graph_refs.edge_ids.map((item) => (
                <Tag color="purple" key={item}>
                  {item}
                </Tag>
              ))}
            </Space>
          </Space>
        )}
        <Typography.Text type="secondary">
          {t("console.tool.arguments")}: {JSON.stringify(call.arguments_summary)}
        </Typography.Text>
        <Space wrap>
          {call.evidence_refs.map((item) => (
            <Tag key={item}>{item}</Tag>
          ))}
        </Space>
        {call.audit_refs.length > 0 && (
          <Space wrap>
            <Typography.Text type="secondary">
              {t("console.tool.audit")}:
            </Typography.Text>
            {call.audit_refs.map((item) => (
              <Tag color="cyan" key={item}>
                {item}
              </Tag>
            ))}
          </Space>
        )}
        {call.blockers.map((item) => (
          <Alert
            key={item.blocker_id}
            type="warning"
            showIcon
            message={item.title}
            description={item.message}
          />
        ))}
        <ArtifactTags artifacts={call.artifact_refs} onOpen={onArtifact} />
      </Space>
    </Card>
  );
}


function PcapProtocolResultPanel({
  result
}: {
  result: NonNullable<AgentToolCall["pcap_protocol_result"]>;
}) {
  const { t } = useI18n();
  const coverage = result.coverage;
  const pageRequest = result.page_request;
  const counts = Object.entries(result.observation_counts);
  const hasCompletedCoverage =
    typeof coverage.page_packet_count === "number" &&
    typeof coverage.page_packet_start === "number" &&
    typeof coverage.page_packet_end === "number";

  return (
    <div className="console-pcap-protocol-result">
      <Space direction="vertical" size={8} className="full-width">
        <Space wrap>
          <Typography.Text strong>
            {t("console.tool.pcapProtocol.title")}
          </Typography.Text>
          <Tag color={statusColor(result.status)}>{result.status}</Tag>
          <Tag color="purple">advisory / not confirmed</Tag>
          {result.error_code && <Tag color="red">{result.error_code}</Tag>}
        </Space>
        {hasCompletedCoverage ? (
          <Typography.Text>
            {t("console.tool.pcapProtocol.coverage", {
              start: coverage.page_packet_start ?? 0,
              end: coverage.page_packet_end ?? 0,
              count: coverage.page_packet_count ?? 0
            })}
          </Typography.Text>
        ) : (
          typeof pageRequest.packet_start === "number" &&
          typeof pageRequest.page_size === "number" && (
            <Typography.Text>
              {t("console.tool.pcapProtocol.request", {
                start: pageRequest.packet_start,
                size: pageRequest.page_size
              })}
            </Typography.Text>
          )
        )}
        <Space wrap>
          {coverage.has_more && (
            <Tag color="blue">{t("console.tool.pcapProtocol.hasMore")}</Tag>
          )}
          {coverage.capture_eof_observed && (
            <Tag color="green">{t("console.tool.pcapProtocol.eof")}</Tag>
          )}
          {coverage.scan_boundary_reached && (
            <Tag color="orange">
              {t("console.tool.pcapProtocol.scanBoundary")}
            </Tag>
          )}
          {typeof coverage.next_packet_start === "number" && (
            <Tag color="cyan">
              {t("console.tool.pcapProtocol.nextPage", {
                start: coverage.next_packet_start
              })}
            </Tag>
          )}
        </Space>
        <Typography.Text type="secondary">
          {t("console.tool.pcapProtocol.counts")}
        </Typography.Text>
        {counts.length > 0 ? (
          <Space wrap>
            {counts.map(([key, value]) => (
              <Tag key={key}>
                {key}={value}
              </Tag>
            ))}
          </Space>
        ) : (
          <Typography.Text type="secondary">
            {t("console.tool.pcapProtocol.noCounts")}
          </Typography.Text>
        )}
        {result.limitations.length > 0 && (
          <>
            <Typography.Text type="secondary">
              {t("console.tool.pcapProtocol.limitations")}
            </Typography.Text>
            <Space wrap>
              {result.limitations.map((item) => (
                <Tag color="orange" key={item}>
                  {item}
                </Tag>
              ))}
            </Space>
          </>
        )}
        <Alert
          type="info"
          showIcon
          message={t("console.tool.pcapProtocol.advisory")}
        />
      </Space>
    </div>
  );
}


function WindowsHostCollectionResultPanel({
  result
}: {
  result: NonNullable<AgentToolCall["windows_host_collection_result"]>;
}) {
  const { t } = useI18n();
  const coverage = result.coverage;
  const hasObservedWindow =
    Boolean(result.observed_start) && Boolean(result.observed_end);
  const sectionLabels = {
    processes: "console.tool.windowsHost.section.processes",
    tcp_connections: "console.tool.windowsHost.section.tcp_connections",
    services: "console.tool.windowsHost.section.services"
  } as const;

  return (
    <div className="console-windows-host-result">
      <Space direction="vertical" size={8} className="full-width">
        <Space wrap>
          <Typography.Text strong>
            {t("console.tool.windowsHost.title")}
          </Typography.Text>
          <Tag color={statusColor(result.status)}>{result.status}</Tag>
          <Tag color={statusColor(result.collection_status)}>
            {result.collection_status}
          </Tag>
          <Tag color="purple">advisory / not confirmed</Tag>
          {result.error_code && <Tag color="red">{result.error_code}</Tag>}
        </Space>
        <Space wrap>
          <Typography.Text>
            {t("console.tool.windowsHost.host")}:{" "}
            {result.host_name || t("console.tool.windowsHost.unknownHost")}
          </Typography.Text>
          <Typography.Text type="secondary" copyable>
            {result.collection_id}
          </Typography.Text>
        </Space>
        <Typography.Text type="secondary">
          {hasObservedWindow
            ? t("console.tool.windowsHost.window", {
                start: result.observed_start,
                end: result.observed_end
              })
            : t("console.tool.windowsHost.noWindow")}
        </Typography.Text>
        <Typography.Text>
          {t("console.tool.windowsHost.coverage", {
            requested: coverage.requested_collectors ?? 0,
            completed: coverage.completed_collectors ?? 0,
            failed: coverage.failed_collectors ?? 0
          })}
        </Typography.Text>
        <Space direction="vertical" size={6} className="full-width">
          {result.sections.map((section) => (
            <Card
              size="small"
              key={section.collector}
              className={`console-host-section semantic-${section.status}`}
            >
              <Space direction="vertical" size={4} className="full-width">
                <Space wrap>
                  <Typography.Text strong>
                    {t(sectionLabels[section.collector])}
                  </Typography.Text>
                  <Tag color={statusColor(section.status)}>
                    {section.status}
                  </Tag>
                  <Typography.Text type="secondary">
                    {t("console.tool.windowsHost.rows", {
                      count: section.row_count,
                      limit: section.row_limit
                    })}
                  </Typography.Text>
                  {section.has_more && (
                    <Tag color="orange">
                      {t("console.tool.windowsHost.hasMore")}
                    </Tag>
                  )}
                  {section.error_code && (
                    <Tag color="red">{section.error_code}</Tag>
                  )}
                </Space>
                <Space wrap>
                  {section.evidence_id && (
                    <Typography.Text copyable>
                      {t("console.tool.windowsHost.evidence")}:{" "}
                      {section.evidence_id}
                    </Typography.Text>
                  )}
                  {section.source_command_id && (
                    <Typography.Text copyable type="secondary">
                      {t("console.tool.windowsHost.command")}:{" "}
                      {section.source_command_id}
                    </Typography.Text>
                  )}
                  {section.source_command_evidence_id && (
                    <Typography.Text copyable type="secondary">
                      {t("console.tool.windowsHost.commandEvidence")}:{" "}
                      {section.source_command_evidence_id}
                    </Typography.Text>
                  )}
                </Space>
              </Space>
            </Card>
          ))}
        </Space>
        {(result.collection_status === "partial" ||
          result.collection_status === "failed") && (
          <Alert
            type="warning"
            showIcon
            message={t("console.tool.windowsHost.partialAdvice")}
          />
        )}
        {result.limitations.length > 0 && (
          <>
            <Typography.Text type="secondary">
              {t("console.tool.windowsHost.limitations")}
            </Typography.Text>
            <Space wrap>
              {result.limitations.map((item) => (
                <Tag color="orange" key={item}>
                  {item}
                </Tag>
              ))}
            </Space>
          </>
        )}
        <Alert
          type="info"
          showIcon
          message={t("console.tool.windowsHost.advisory")}
        />
      </Space>
    </div>
  );
}

function WindowsPersistenceCollectionResultPanel({
  result
}: {
  result: NonNullable<
    AgentToolCall["windows_persistence_collection_result"]
  >;
}) {
  const { t } = useI18n();
  const coverage = result.coverage;
  const hasObservedWindow =
    Boolean(result.observed_start) && Boolean(result.observed_end);
  const sectionLabels = {
    scheduled_tasks:
      "console.tool.windowsPersistence.section.scheduled_tasks",
    startup_commands:
      "console.tool.windowsPersistence.section.startup_commands",
    run_keys: "console.tool.windowsPersistence.section.run_keys",
    wmi_persistence:
      "console.tool.windowsPersistence.section.wmi_persistence"
  } as const;

  return (
    <div className="console-windows-persistence-result">
      <Space direction="vertical" size={8} className="full-width">
        <Space wrap>
          <Typography.Text strong>
            {t("console.tool.windowsPersistence.title")}
          </Typography.Text>
          <Tag color={statusColor(result.status)}>{result.status}</Tag>
          <Tag color={statusColor(result.collection_status)}>
            {result.collection_status}
          </Tag>
          <Tag color="purple">
            {t("console.tool.windowsPersistence.advisoryTag")}
          </Tag>
          {result.adopted && (
            <Tag color="cyan">
              {t("console.tool.windowsPersistence.adopted")}
            </Tag>
          )}
          {result.error_code && <Tag color="red">{result.error_code}</Tag>}
        </Space>
        <Space wrap>
          <Typography.Text>
            {t("console.tool.windowsPersistence.host")}:{" "}
            {result.host_name ||
              t("console.tool.windowsPersistence.unknownHost")}
          </Typography.Text>
          {result.collection_id && (
            <Typography.Text type="secondary" copyable>
              {result.collection_id}
            </Typography.Text>
          )}
          <Tag>{t("console.tool.windowsPersistence.localReadOnly")}</Tag>
        </Space>
        <Typography.Text type="secondary">
          {hasObservedWindow
            ? t("console.tool.windowsPersistence.window", {
                start: result.observed_start,
                end: result.observed_end
              })
            : t("console.tool.windowsPersistence.noWindow")}
        </Typography.Text>
        <Typography.Text>
          {t("console.tool.windowsPersistence.coverage", {
            requested: coverage.requested_collectors ?? 0,
            completed: coverage.completed_collectors ?? 0,
            failed: coverage.failed_collectors ?? 0
          })}
        </Typography.Text>
        <Space wrap>
          {coverage.row_limit_reached && (
            <Tag color="orange">
              {t("console.tool.windowsPersistence.rowLimitReached")}
            </Tag>
          )}
          {coverage.run_keys_loaded_hives_best_effort && (
            <Tag color="gold">
              {t("console.tool.windowsPersistence.loadedHivesBestEffort")}
            </Tag>
          )}
          {coverage.wmi_namespace && (
            <Tag color="blue">
              {t("console.tool.windowsPersistence.wmiNamespace")}:{" "}
              {coverage.wmi_namespace}
            </Tag>
          )}
        </Space>
        {result.sections.length > 0 ? (
          <Space direction="vertical" size={6} className="full-width">
            {result.sections.map((section) => (
              <Card
                size="small"
                key={section.collector}
                className={`console-persistence-section semantic-${section.status}`}
              >
                <Space direction="vertical" size={4} className="full-width">
                  <Space wrap>
                    <Typography.Text strong>
                      {t(sectionLabels[section.collector])}
                    </Typography.Text>
                    <Tag color={statusColor(section.status)}>
                      {section.status}
                    </Tag>
                    <Typography.Text type="secondary">
                      {t("console.tool.windowsPersistence.rows", {
                        count: section.row_count,
                        limit: section.row_limit
                      })}
                    </Typography.Text>
                    {section.has_more && (
                      <Tag color="orange">
                        {t("console.tool.windowsPersistence.hasMore")}
                      </Tag>
                    )}
                    {section.error_code && (
                      <Tag color="red">{section.error_code}</Tag>
                    )}
                  </Space>
                  <Space wrap>
                    {section.source_type && <Tag>{section.source_type}</Tag>}
                    {section.observed_at && (
                      <Typography.Text type="secondary">
                        {t("console.tool.windowsPersistence.observedAt", {
                          value: section.observed_at
                        })}
                      </Typography.Text>
                    )}
                  </Space>
                  <Space wrap>
                    {section.evidence_id && (
                      <Typography.Text copyable>
                        {t("console.tool.windowsPersistence.evidence")}:{" "}
                        {section.evidence_id}
                      </Typography.Text>
                    )}
                    {section.source_command_id && (
                      <Typography.Text copyable type="secondary">
                        {t("console.tool.windowsPersistence.command")}:{" "}
                        {section.source_command_id}
                      </Typography.Text>
                    )}
                    {section.source_command_evidence_id && (
                      <Typography.Text copyable type="secondary">
                        {t(
                          "console.tool.windowsPersistence.commandEvidence"
                        )}
                        : {section.source_command_evidence_id}
                      </Typography.Text>
                    )}
                    {section.command_audit_id && (
                      <Typography.Text copyable type="secondary">
                        {t("console.tool.windowsPersistence.commandAudit")}:{" "}
                        {section.command_audit_id}
                      </Typography.Text>
                    )}
                  </Space>
                </Space>
              </Card>
            ))}
          </Space>
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={t("console.tool.windowsPersistence.noSections")}
          />
        )}
        {(result.collection_status === "partial" ||
          result.collection_status === "failed") && (
          <Alert
            type="warning"
            showIcon
            message={t("console.tool.windowsPersistence.partialAdvice")}
          />
        )}
        {result.limitations.length > 0 && (
          <>
            <Typography.Text type="secondary">
              {t("console.tool.windowsPersistence.limitations")}
            </Typography.Text>
            <Space wrap>
              {result.limitations.map((item) => (
                <Tag color="orange" key={item}>
                  {item}
                </Tag>
              ))}
            </Space>
          </>
        )}
        <Alert
          type="info"
          showIcon
          message={t("console.tool.windowsPersistence.advisory")}
        />
      </Space>
    </div>
  );
}

function WindowsAuthenticodeResultPanel({
  result
}: {
  result: NonNullable<AgentToolCall["windows_authenticode_result"]>;
}) {
  const { t } = useI18n();
  const trust = result.trust;
  const certificate = result.signer_certificate;
  const coverage = result.coverage;
  const trustColor =
    trust?.status === "valid"
      ? "cyan"
      : trust?.status === "not_signed"
        ? "gold"
        : trust?.status === "hash_mismatch"
          ? "orange"
          : trust?.status
            ? "magenta"
            : "default";

  return (
    <div className="console-authenticode-result">
      <Space direction="vertical" size={10} className="full-width">
        <Space wrap>
          <Typography.Text strong>
            {t("console.tool.authenticode.title")}
          </Typography.Text>
          <Tag color={statusColor(result.status)}>{result.status}</Tag>
          {trust?.status && <Tag color={trustColor}>{trust.status}</Tag>}
          <Tag color="purple">
            {t("console.tool.authenticode.advisoryTag")}
          </Tag>
          {result.error_code && <Tag color="red">{result.error_code}</Tag>}
        </Space>

        {trust ? (
          <Card size="small" className="console-authenticode-trust-card">
            <Space direction="vertical" size={6} className="full-width">
              <Space wrap>
                <Typography.Text>
                  {t("console.tool.authenticode.hresult")}:{" "}
                  <Typography.Text code copyable>
                    {trust.hresult || "—"}
                  </Typography.Text>
                </Typography.Text>
                <Tag color={trust.signature_present ? "blue" : "default"}>
                  {trust.signature_present
                    ? t("console.tool.authenticode.signaturePresent")
                    : t("console.tool.authenticode.signatureAbsent")}
                </Tag>
                {trust.signature_integrity_valid === true && (
                  <Tag color="cyan">
                    {t("console.tool.authenticode.integrityMatched")}
                  </Tag>
                )}
                {trust.signature_integrity_valid === false && (
                  <Tag color="orange">
                    {t("console.tool.authenticode.integrityMismatch")}
                  </Tag>
                )}
              </Space>
              <Typography.Text type="secondary">
                {result.observed_at
                  ? t("console.tool.authenticode.observedAt", {
                      value: result.observed_at
                    })
                  : t("console.tool.authenticode.noObservationTime")}
              </Typography.Text>
            </Space>
          </Card>
        ) : (
          <Alert
            type="warning"
            showIcon
            message={t("console.tool.authenticode.noTrustResult")}
          />
        )}

        {certificate ? (
          <Card
            size="small"
            title={t("console.tool.authenticode.signer")}
            className="console-authenticode-certificate-card"
          >
            <Space direction="vertical" size={6} className="full-width">
              <Typography.Text type="secondary">
                {t("console.tool.authenticode.subject")}
              </Typography.Text>
              <Typography.Paragraph
                copyable
                className="console-authenticode-breakable"
              >
                {certificate.subject || "—"}
              </Typography.Paragraph>
              <Typography.Text type="secondary">
                {t("console.tool.authenticode.issuer")}
              </Typography.Text>
              <Typography.Paragraph
                copyable
                className="console-authenticode-breakable"
              >
                {certificate.issuer || "—"}
              </Typography.Paragraph>
              <Typography.Text type="secondary">
                {t("console.tool.authenticode.certificateWindow", {
                  start: certificate.not_before_utc || "—",
                  end: certificate.not_after_utc || "—"
                })}
              </Typography.Text>
              <Typography.Text copyable className="console-authenticode-breakable">
                SHA1: {certificate.thumbprint_sha1 || "—"}
              </Typography.Text>
              <Typography.Text copyable className="console-authenticode-breakable">
                SHA256: {certificate.certificate_sha256 || "—"}
              </Typography.Text>
              <Typography.Text copyable className="console-authenticode-breakable">
                {t("console.tool.authenticode.serial")}:{" "}
                {certificate.serial_number || "—"}
              </Typography.Text>
              <Typography.Text className="console-authenticode-breakable">
                {t("console.tool.authenticode.algorithms")}:{" "}
                {certificate.signature_algorithm_oid || "—"} /{" "}
                {certificate.public_key_algorithm_oid || "—"}
              </Typography.Text>
              <Space wrap>
                {certificate.enhanced_key_usages.length > 0 ? (
                  certificate.enhanced_key_usages.map((usage) => (
                    <Tag
                      color="geekblue"
                      key={`${usage.oid}:${usage.name}`}
                      className="console-authenticode-breakable"
                    >
                      {usage.name ? `${usage.name} · ` : ""}
                      {usage.oid}
                    </Tag>
                  ))
                ) : (
                  <Tag>{t("console.tool.authenticode.noEku")}</Tag>
                )}
              </Space>
            </Space>
          </Card>
        ) : (
          <Typography.Text type="secondary">
            {t("console.tool.authenticode.noSigner")}
          </Typography.Text>
        )}

        <Card size="small" title={t("console.tool.authenticode.coverage")}>
          <Space direction="vertical" size={6} className="full-width">
            <Space wrap>
              <Tag color="blue">
                {t("console.tool.authenticode.embeddedOnly")}
              </Tag>
              <Tag color="cyan">
                {t("console.tool.authenticode.offline")}
              </Tag>
              <Tag color="gold">
                {t("console.tool.authenticode.noRevocation")}
              </Tag>
              <Tag color="gold">
                {t("console.tool.authenticode.noCatalog")}
              </Tag>
              <Tag>{t("console.tool.authenticode.primaryOnly")}</Tag>
              {coverage.source_evidence_verified_before &&
                coverage.source_evidence_verified_after && (
                  <Tag color="blue">
                    {t("console.tool.authenticode.evidenceVerified")}
                  </Tag>
                )}
              {coverage.current_host_trust_store_used && (
                <Tag>{t("console.tool.authenticode.currentHostTrust")}</Tag>
              )}
            </Space>
            <Typography.Text
              type="secondary"
              className="console-authenticode-breakable"
            >
              {t("console.tool.authenticode.engine")}:{" "}
              {result.engine.name || "—"} · PowerShell{" "}
              {result.engine.powershell_version || "—"}
            </Typography.Text>
            {result.engine.script_sha256 && (
              <Typography.Text
                copyable
                type="secondary"
                className="console-authenticode-breakable"
              >
                Script SHA256: {result.engine.script_sha256}
              </Typography.Text>
            )}
          </Space>
        </Card>

        {result.limitations.length > 0 && (
          <>
            <Typography.Text type="secondary">
              {t("console.tool.authenticode.limitations")}
            </Typography.Text>
            <Space wrap>
              {result.limitations.map((item) => (
                <Tag
                  color="orange"
                  key={item}
                  className="console-authenticode-breakable"
                >
                  {item}
                </Tag>
              ))}
            </Space>
          </>
        )}
        <Alert
          type="info"
          showIcon
          message={t("console.tool.authenticode.advisory")}
        />
      </Space>
    </div>
  );
}

function ImageOcrResultPanel({
  result
}: {
  result: NonNullable<AgentToolCall["image_ocr_result"]>;
}) {
  const { t } = useI18n();
  const recognizedText = result.text_chunks.join("");
  const visibleLines = result.lines.slice(0, 12);
  const visibleCandidates = result.ioc_candidates.slice(0, 20);
  const selectedLanguage =
    result.engine.recognizer_language ||
    result.available_recognizer_languages[0] ||
    "";
  const hasObservation = result.status === "completed";
  const hasTruncation =
    result.text_truncated || result.lines_truncated || result.words_truncated;
  const normalizedErrorCode = result.error_code.toLowerCase();
  const noObservationDescription =
    result.status === "blocked" ||
    normalizedErrorCode.includes("language_unavailable") ||
    normalizedErrorCode.includes("engine_unavailable") ||
    normalizedErrorCode.includes("host_unsupported")
      ? result.available_recognizer_languages.length > 0
        ? t("console.tool.imageOcr.availableLanguages", {
            value: result.available_recognizer_languages.join(", ")
          })
        : t("console.tool.imageOcr.languageCapabilityHint")
      : normalizedErrorCode.includes("decode") ||
          normalizedErrorCode.includes("format")
        ? t("console.tool.imageOcr.decodeFailureHint")
        : normalizedErrorCode.includes("resource") ||
            normalizedErrorCode.includes("oversized")
          ? t("console.tool.imageOcr.resourceFailureHint")
          : result.status === "timed_out"
            ? t("console.tool.imageOcr.timeoutHint")
            : result.status === "cancelled"
              ? t("console.tool.imageOcr.cancelledHint")
              : t("console.tool.imageOcr.genericFailureHint");

  return (
    <div className="console-image-ocr-result">
      <Space direction="vertical" size={10} className="full-width">
        <Space wrap>
          <Typography.Text strong>
            {t("console.tool.imageOcr.title")}
          </Typography.Text>
          <Tag color={statusColor(result.status)}>{result.status}</Tag>
          <Tag color="purple">{t("console.tool.imageOcr.advisoryTag")}</Tag>
          {selectedLanguage && <Tag color="blue">{selectedLanguage}</Tag>}
          {result.image && (
            <Tag color="cyan">
              {result.image.format.toUpperCase()} · {result.image.width}×
              {result.image.height}
            </Tag>
          )}
          {hasTruncation && (
            <Tag color="orange">{t("console.tool.imageOcr.truncated")}</Tag>
          )}
          {result.error_code && <Tag color="red">{result.error_code}</Tag>}
        </Space>

        {!hasObservation && (
          <Alert
            type="warning"
            showIcon
            message={t("console.tool.imageOcr.noObservation")}
            description={noObservationDescription}
          />
        )}

        <Card size="small" className="console-image-ocr-engine-card">
          <Space direction="vertical" size={6} className="full-width">
            <Space wrap>
              <Tag color="cyan">{t("console.tool.imageOcr.offline")}</Tag>
              <Tag color="blue">{t("console.tool.imageOcr.pngJpegOnly")}</Tag>
              <Tag>{t("console.tool.imageOcr.currentUserLanguage")}</Tag>
              {result.coverage.source_evidence_verified_before &&
                result.coverage.source_evidence_verified_after && (
                  <Tag color="blue">
                    {t("console.tool.imageOcr.evidenceVerified")}
                  </Tag>
                )}
            </Space>
            <Typography.Text
              type="secondary"
              className="console-image-ocr-breakable"
            >
              {t("console.tool.imageOcr.engine")}:{" "}
              {result.engine.name || "—"} · PowerShell{" "}
              {result.engine.powershell_version || "—"}
            </Typography.Text>
            {result.observed_at && (
              <Typography.Text type="secondary">
                {t("console.tool.imageOcr.observedAt", {
                  value: result.observed_at
                })}
              </Typography.Text>
            )}
            {result.engine.script_sha256 && (
              <Typography.Text
                copyable
                type="secondary"
                className="console-image-ocr-breakable"
              >
                Script SHA256: {result.engine.script_sha256}
              </Typography.Text>
            )}
          </Space>
        </Card>

        {hasObservation && (
          <>
            <Space wrap>
              <Tag color={result.text_observed ? "cyan" : "default"}>
                {t("console.tool.imageOcr.textCharacters")}:{" "}
                {result.returned_text_character_count}/
                {result.text_character_count}
              </Tag>
              <Tag>
                {t("console.tool.imageOcr.lines")}:{" "}
                {result.returned_line_count}/{result.line_count}
              </Tag>
              <Tag>
                {t("console.tool.imageOcr.words")}:{" "}
                {result.returned_word_count}/{result.word_count}
              </Tag>
              {result.text_angle_degrees !== null && (
                <Tag>
                  {t("console.tool.imageOcr.angle")}:{" "}
                  {result.text_angle_degrees.toFixed(1)}°
                </Tag>
              )}
            </Space>

            <Card
              size="small"
              title={t("console.tool.imageOcr.recognizedText")}
              className="console-image-ocr-text-card"
            >
              {recognizedText ? (
                <Typography.Paragraph
                  copyable
                  className="console-image-ocr-text console-image-ocr-breakable"
                >
                  {recognizedText}
                </Typography.Paragraph>
              ) : (
                <Alert
                  type="warning"
                  showIcon
                  message={t("console.tool.imageOcr.zeroText")}
                />
              )}
            </Card>

            <Card
              size="small"
              title={t("console.tool.imageOcr.lineRegions")}
              className="console-image-ocr-lines-card"
            >
              {visibleLines.length > 0 ? (
                <Space direction="vertical" size={8} className="full-width">
                  <Typography.Text type="secondary">
                    {t("console.tool.imageOcr.showingLines", {
                      shown: visibleLines.length,
                      total: result.returned_line_count
                    })}
                  </Typography.Text>
                  {visibleLines.map((line) => (
                    <Card
                      size="small"
                      key={line.line_index}
                      className="console-image-ocr-line"
                    >
                      <Space direction="vertical" size={5} className="full-width">
                        <Space wrap>
                          <Tag>Line {line.line_index + 1}</Tag>
                          <Tag>{formatImageOcrRegion(line.region)}</Tag>
                          {line.text_truncated && (
                            <Tag color="orange">
                              {t("console.tool.imageOcr.truncated")}
                            </Tag>
                          )}
                        </Space>
                        <Typography.Paragraph
                          copyable
                          className="console-image-ocr-breakable"
                        >
                          {line.text || "—"}
                        </Typography.Paragraph>
                        {line.words.length > 0 && (
                          <Space wrap>
                            {line.words.slice(0, 20).map((word) => (
                              <Tag
                                color="geekblue"
                                key={`${line.line_index}:${word.word_index}`}
                                className="console-image-ocr-breakable"
                              >
                                {word.text || "—"} ·{" "}
                                {formatImageOcrRegion(word.region)}
                              </Tag>
                            ))}
                          </Space>
                        )}
                      </Space>
                    </Card>
                  ))}
                </Space>
              ) : (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description={t("console.tool.imageOcr.noLines")}
                />
              )}
            </Card>

            <Card
              size="small"
              title={t("console.tool.imageOcr.iocCandidates")}
              className="console-image-ocr-ioc-card"
            >
              {visibleCandidates.length > 0 ? (
                <List
                  size="small"
                  dataSource={visibleCandidates}
                  renderItem={(candidate) => (
                    <List.Item
                      key={
                        candidate.candidate_id ||
                        `${candidate.kind}:${candidate.value}:${candidate.line_index}`
                      }
                    >
                      <Space
                        direction="vertical"
                        size={3}
                        className="full-width"
                      >
                        <Space wrap>
                          <Tag color="magenta">{candidate.kind}</Tag>
                          <Tag>Line {candidate.line_index + 1}</Tag>
                          <Tag>{formatImageOcrRegion(candidate.region)}</Tag>
                        </Space>
                        <Typography.Text
                          copyable
                          className="console-image-ocr-breakable"
                        >
                          {candidate.value}
                        </Typography.Text>
                      </Space>
                    </List.Item>
                  )}
                />
              ) : (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description={t("console.tool.imageOcr.noIocCandidates")}
                />
              )}
              <Alert
                type="warning"
                showIcon
                message={t("console.tool.imageOcr.iocReviewWarning")}
              />
            </Card>
          </>
        )}

        {result.limitations.length > 0 && (
          <>
            <Typography.Text type="secondary">
              {t("console.tool.imageOcr.limitations")}
            </Typography.Text>
            <Space wrap>
              {result.limitations.map((item) => (
                <Tag
                  color="orange"
                  key={item}
                  className="console-image-ocr-breakable"
                >
                  {item}
                </Tag>
              ))}
            </Space>
          </>
        )}
        <Alert
          type="info"
          showIcon
          message={t("console.tool.imageOcr.advisory")}
        />
      </Space>
    </div>
  );
}

function formatImageOcrRegion(
  region:
    | {
        x: number;
        y: number;
        width: number;
        height: number;
      }
    | null
): string {
  if (!region) {
    return "region —";
  }
  const value = (item: number) =>
    Number.isInteger(item) ? item.toString() : item.toFixed(1);
  return `x=${value(region.x)} y=${value(region.y)} w=${value(
    region.width
  )} h=${value(region.height)}`;
}

function RegistryHiveResultPanel({
  result
}: {
  result: NonNullable<AgentToolCall["registry_hive_result"]>;
}) {
  const { t } = useI18n();
  const hasObservation = result.status === "completed";
  const normalizedErrorCode = result.error_code.toLowerCase();
  const dirtyHive =
    result.hive?.base_hive_may_be_stale_or_inconsistent === true ||
    result.coverage.base_hive_may_be_stale_or_inconsistent === true;
  const hasMissingKey = result.keys.some((item) => !item.found);
  const hasTruncation = result.keys.some(
    (item) =>
      item.subkeys_truncated ||
      item.values_truncated ||
      item.values.some((value) => value.truncated || value.name_truncated)
  );
  const failureHint =
    result.status === "blocked" ||
    normalizedErrorCode.includes("pack_unavailable") ||
    normalizedErrorCode.includes("engine_unavailable")
      ? t("console.tool.registryHive.preparePackHint")
      : normalizedErrorCode.includes("pack_integrity")
        ? t("console.tool.registryHive.repairPackHint")
        : normalizedErrorCode.includes("parse") ||
            normalizedErrorCode.includes("header") ||
            normalizedErrorCode.includes("magic") ||
            normalizedErrorCode.includes("primary")
          ? t("console.tool.registryHive.parseFailureHint")
          : normalizedErrorCode.includes("memory") ||
              normalizedErrorCode.includes("resource") ||
              normalizedErrorCode.includes("oversized")
            ? t("console.tool.registryHive.resourceFailureHint")
            : normalizedErrorCode.includes("output")
              ? t("console.tool.registryHive.outputFailureHint")
              : result.status === "timed_out"
                ? t("console.tool.registryHive.timeoutHint")
                : result.status === "cancelled"
                  ? t("console.tool.registryHive.cancelledHint")
                  : t("console.tool.registryHive.genericFailureHint");

  return (
    <div className="console-registry-hive-result">
      <Space direction="vertical" size={10} className="full-width">
        <Space wrap>
          <Typography.Text strong>
            {t("console.tool.registryHive.title")}
          </Typography.Text>
          <Tag color={statusColor(result.status)}>{result.status}</Tag>
          <Tag color="purple">
            {t("console.tool.registryHive.advisoryTag")}
          </Tag>
          {result.hive?.hive_type && (
            <Tag color="cyan">{result.hive.hive_type}</Tag>
          )}
          {dirtyHive && (
            <Tag color="red">{t("console.tool.registryHive.dirtyTag")}</Tag>
          )}
          {hasTruncation && (
            <Tag color="orange">
              {t("console.tool.registryHive.truncated")}
            </Tag>
          )}
          {result.error_code && <Tag color="red">{result.error_code}</Tag>}
        </Space>

        {!hasObservation && (
          <Alert
            type="warning"
            showIcon
            message={t("console.tool.registryHive.noObservation")}
            description={failureHint}
          />
        )}

        <Card size="small" className="console-registry-hive-engine-card">
          <Space direction="vertical" size={6} className="full-width">
            <Space wrap>
              <Tag color="cyan">
                {t("console.tool.registryHive.offlineReadOnly")}
              </Tag>
              <Tag color="blue">
                {t("console.tool.registryHive.primaryHiveOnly")}
              </Tag>
              <Tag color="orange">
                {t("console.tool.registryHive.noTransactionRecovery")}
              </Tag>
              {result.coverage.source_evidence_verified_before &&
                result.coverage.source_evidence_verified_after && (
                  <Tag color="blue">
                    {t("console.tool.registryHive.evidenceVerified")}
                  </Tag>
                )}
            </Space>
            <Typography.Text
              type="secondary"
              className="console-registry-hive-breakable"
            >
              {t("console.tool.registryHive.engine")}:{" "}
              {result.engine.name || "python-registry"} ·{" "}
              {result.engine.commit || result.engine.engine_commit || "—"}
            </Typography.Text>
            {result.observed_at && (
              <Typography.Text type="secondary">
                {t("console.tool.registryHive.observedAt", {
                  value: result.observed_at
                })}
              </Typography.Text>
            )}
            {result.engine.pack_manifest_sha256 && (
              <Typography.Text
                copyable
                type="secondary"
                className="console-registry-hive-breakable"
              >
                Pack manifest SHA256: {result.engine.pack_manifest_sha256}
              </Typography.Text>
            )}
          </Space>
        </Card>

        {hasObservation && result.hive && (
          <Card
            size="small"
            title={t("console.tool.registryHive.hiveHeader")}
            className="console-registry-hive-header-card"
          >
            <Space direction="vertical" size={6} className="full-width">
              <Space wrap>
                <Tag>
                  REGF {result.hive.format_major ?? "—"}.
                  {result.hive.format_minor ?? "—"}
                </Tag>
                <Tag color={result.hive.checksum_valid ? "green" : "red"}>
                  {result.hive.checksum_valid
                    ? t("console.tool.registryHive.checksumValid")
                    : t("console.tool.registryHive.checksumInvalid")}
                </Tag>
                <Tag
                  color={
                    result.hive.sequence_numbers_match ? "green" : "orange"
                  }
                >
                  {t("console.tool.registryHive.sequence", {
                    first: result.hive.sequence1 ?? "—",
                    second: result.hive.sequence2 ?? "—"
                  })}
                </Tag>
                <Tag color={result.hive.primary_file ? "blue" : "red"}>
                  {result.hive.primary_file
                    ? t("console.tool.registryHive.primaryFile")
                    : t("console.tool.registryHive.nonPrimaryFile")}
                </Tag>
              </Space>
              {result.hive.modification_time_utc && (
                <Typography.Text type="secondary">
                  {t("console.tool.registryHive.modifiedAt", {
                    value: result.hive.modification_time_utc
                  })}
                </Typography.Text>
              )}
              {dirtyHive && (
                <Alert
                  type="error"
                  showIcon
                  message={t("console.tool.registryHive.dirtyWarningTitle")}
                  description={t(
                    "console.tool.registryHive.dirtyWarningDescription"
                  )}
                />
              )}
            </Space>
          </Card>
        )}

        {hasObservation && (
          <Card
            size="small"
            title={t("console.tool.registryHive.requestedKeys")}
            className="console-registry-hive-keys-card"
          >
            {result.keys.length > 0 ? (
              <Space direction="vertical" size={8} className="full-width">
                {result.keys.map((key) => (
                  <Card
                    size="small"
                    key={key.requested_path}
                    className="console-registry-hive-key"
                  >
                    <Space direction="vertical" size={6} className="full-width">
                      <Space wrap>
                        <Tag color={key.found ? "green" : "orange"}>
                          {key.found
                            ? t("console.tool.registryHive.found")
                            : t("console.tool.registryHive.missing")}
                        </Tag>
                        {key.subkeys_truncated || key.values_truncated ? (
                          <Tag color="orange">
                            {t("console.tool.registryHive.truncated")}
                          </Tag>
                        ) : null}
                      </Space>
                      <Typography.Text
                        copyable
                        className="console-registry-hive-breakable"
                      >
                        {key.requested_path}
                      </Typography.Text>
                      {key.last_write_time_utc && (
                        <Typography.Text type="secondary">
                          {t("console.tool.registryHive.lastWrite", {
                            value: key.last_write_time_utc
                          })}
                        </Typography.Text>
                      )}
                      {key.found && (
                        <>
                          <Space wrap>
                            <Tag>
                              {t("console.tool.registryHive.subkeys")}:{" "}
                              {key.returned_subkey_count ?? 0}/
                              {key.total_subkey_count ?? 0}
                            </Tag>
                            <Tag>
                              {t("console.tool.registryHive.values")}:{" "}
                              {key.returned_value_count ?? 0}/
                              {key.total_value_count ?? 0}
                            </Tag>
                          </Space>
                          {key.direct_subkeys.length > 0 && (
                            <Space wrap>
                              {key.direct_subkeys.map((subkey) => (
                                <Tag
                                  key={subkey}
                                  className="console-registry-hive-breakable"
                                >
                                  {subkey}
                                </Tag>
                              ))}
                            </Space>
                          )}
                          {key.values.length > 0 ? (
                            <List
                              size="small"
                              className="console-registry-hive-value-list"
                              dataSource={key.values}
                              renderItem={(value) => (
                                <List.Item key={`${value.name}:${value.type_code}`}>
                                  <Space
                                    direction="vertical"
                                    size={3}
                                    className="full-width"
                                  >
                                    <Space wrap>
                                      <Tag color="geekblue">
                                        {value.type_name || value.kind}
                                      </Tag>
                                      <Typography.Text
                                        strong
                                        className="console-registry-hive-breakable"
                                      >
                                        {value.name ||
                                          t("console.tool.registryHive.defaultValue")}
                                      </Typography.Text>
                                      {value.truncated && (
                                        <Tag color="orange">
                                          {t(
                                            "console.tool.registryHive.truncated"
                                          )}
                                        </Tag>
                                      )}
                                    </Space>
                                    {value.data !== null ? (
                                      <Typography.Text
                                        copyable
                                        className="console-registry-hive-value-data console-registry-hive-breakable"
                                      >
                                        {formatRegistryValueData(value.data)}
                                      </Typography.Text>
                                    ) : (
                                      <Space
                                        direction="vertical"
                                        size={2}
                                        className="full-width"
                                      >
                                        <Typography.Text type="secondary">
                                          {t(
                                            "console.tool.registryHive.binaryMetadata",
                                            { bytes: value.data_length ?? 0 }
                                          )}
                                        </Typography.Text>
                                        {value.data_sha256 && (
                                          <Typography.Text
                                            copyable
                                            className="console-registry-hive-breakable"
                                          >
                                            SHA256: {value.data_sha256}
                                          </Typography.Text>
                                        )}
                                      </Space>
                                    )}
                                  </Space>
                                </List.Item>
                              )}
                            />
                          ) : (
                            <Typography.Text type="secondary">
                              {t("console.tool.registryHive.noReturnedValues")}
                            </Typography.Text>
                          )}
                        </>
                      )}
                    </Space>
                  </Card>
                ))}
              </Space>
            ) : (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={t("console.tool.registryHive.noKeys")}
              />
            )}
            {hasMissingKey && (
              <Alert
                type="warning"
                showIcon
                message={t("console.tool.registryHive.missingKeyWarning")}
                className="console-registry-hive-inline-alert"
              />
            )}
          </Card>
        )}

        {hasObservation && (
          <Card
            size="small"
            title={t("console.tool.registryHive.iocCandidates")}
            className="console-registry-hive-ioc-card"
          >
            {result.ioc_candidates.length > 0 ? (
              <List
                size="small"
                dataSource={result.ioc_candidates}
                renderItem={(candidate) => (
                  <List.Item key={candidate.candidate_id}>
                    <Space
                      direction="vertical"
                      size={3}
                      className="full-width"
                    >
                      <Space wrap>
                        <Tag color="magenta">{candidate.kind}</Tag>
                        <Typography.Text
                          copyable
                          className="console-registry-hive-breakable"
                        >
                          {candidate.value}
                        </Typography.Text>
                      </Space>
                      <Typography.Text
                        type="secondary"
                        className="console-registry-hive-breakable"
                      >
                        {candidate.key_path} · {candidate.value_name}
                      </Typography.Text>
                    </Space>
                  </List.Item>
                )}
              />
            ) : (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={t("console.tool.registryHive.noIocCandidates")}
              />
            )}
            <Alert
              type="warning"
              showIcon
              message={t("console.tool.registryHive.iocReviewWarning")}
              className="console-registry-hive-inline-alert"
            />
          </Card>
        )}

        {[...result.gate_warnings, ...result.limitations].length > 0 && (
          <Space wrap>
            {[...result.gate_warnings, ...result.limitations].map(
              (item, index) => (
                <Tag
                  color="orange"
                  key={`${index}:${item}`}
                  className="console-registry-hive-breakable"
                >
                  {item}
                </Tag>
              )
            )}
          </Space>
        )}
        <Alert
          type="info"
          showIcon
          message={t("console.tool.registryHive.advisory")}
          description={t("console.tool.registryHive.coverageBoundary")}
        />
      </Space>
    </div>
  );
}

function YaraXResultPanel({
  result
}: {
  result: NonNullable<AgentToolCall["yara_x_result"]>;
}) {
  const { t } = useI18n();
  const hasObservation = result.status === "completed";
  const normalizedErrorCode = result.error_code.toLowerCase();
  const noMatch = hasObservation && result.matching_rule_count === 0;
  const failureHint =
    result.status === "blocked" ||
    normalizedErrorCode.includes("tool_pack_unavailable") ||
    normalizedErrorCode.includes("engine_unavailable")
      ? t("console.tool.yaraX.preparePackHint")
      : normalizedErrorCode.includes("tool_pack_integrity")
        ? t("console.tool.yaraX.repairPackHint")
        : normalizedErrorCode.includes("ruleset_pack") ||
            normalizedErrorCode.includes("ruleset_policy")
          ? t("console.tool.yaraX.rulesetFailureHint")
          : normalizedErrorCode.includes("scan_failed")
            ? t("console.tool.yaraX.compileFailureHint")
            : normalizedErrorCode.includes("memory")
              ? t("console.tool.yaraX.memoryFailureHint")
              : normalizedErrorCode.includes("output") ||
                  normalizedErrorCode.includes("result_limit")
                ? t("console.tool.yaraX.outputFailureHint")
                : normalizedErrorCode.includes("evidence")
                  ? t("console.tool.yaraX.evidenceFailureHint")
                  : result.status === "timed_out"
                    ? t("console.tool.yaraX.timeoutHint")
                    : result.status === "cancelled"
                      ? t("console.tool.yaraX.cancelledHint")
                      : t("console.tool.yaraX.genericFailureHint");

  return (
    <div className="console-yara-x-result">
      <Space direction="vertical" size={10} className="full-width">
        <Space wrap>
          <Typography.Text strong>{t("console.tool.yaraX.title")}</Typography.Text>
          <Tag color={statusColor(result.status)}>{result.status}</Tag>
          <Tag color="purple">{t("console.tool.yaraX.advisoryTag")}</Tag>
          {hasObservation && (
            <Tag color={noMatch ? "blue" : "orange"}>
              {noMatch
                ? t("console.tool.yaraX.noMatchTag")
                : t("console.tool.yaraX.matchCount", {
                    count: result.matching_rule_count
                  })}
            </Tag>
          )}
          {result.error_code && <Tag color="red">{result.error_code}</Tag>}
        </Space>

        {!hasObservation && (
          <Alert
            type="warning"
            showIcon
            message={t("console.tool.yaraX.noObservation")}
            description={failureHint}
          />
        )}

        <Card size="small" className="console-yara-x-engine-card">
          <Space direction="vertical" size={6} className="full-width">
            <Space wrap>
              <Tag color="cyan">{t("console.tool.yaraX.offlineStatic")}</Tag>
              <Tag color="blue">{t("console.tool.yaraX.twoEvidenceGate")}</Tag>
              <Tag color="orange">{t("console.tool.yaraX.noMatchedBytes")}</Tag>
              <Tag color="orange">{t("console.tool.yaraX.unsignedEngine")}</Tag>
            </Space>
            <Typography.Text
              type="secondary"
              className="console-yara-x-breakable"
            >
              {t("console.tool.yaraX.engine")}: {result.engine.name || "yara-x"}{" "}
              {result.engine.version || "—"} ·{" "}
              {result.engine.source_commit || "—"}
            </Typography.Text>
            {result.engine.pack_manifest_sha256 && (
              <Typography.Text
                copyable
                type="secondary"
                className="console-yara-x-breakable"
              >
                Pack manifest SHA256: {result.engine.pack_manifest_sha256}
              </Typography.Text>
            )}
          </Space>
        </Card>

        <Card
          size="small"
          title={t("console.tool.yaraX.evidenceAndRuleset")}
          className="console-yara-x-evidence-card"
        >
          <Space direction="vertical" size={8} className="full-width">
            <Space direction="vertical" size={3} className="full-width">
              <Typography.Text type="secondary">
                {t("console.tool.yaraX.sampleEvidence")}
              </Typography.Text>
              <Typography.Text copyable className="console-yara-x-breakable">
                {result.sample?.evidence_id || result.sample_evidence_id || "—"}
              </Typography.Text>
              {result.sample?.sha256 && (
                <Typography.Text
                  copyable
                  type="secondary"
                  className="console-yara-x-breakable"
                >
                  SHA256: {result.sample.sha256} · {result.sample.size} bytes
                </Typography.Text>
              )}
            </Space>
            <Space direction="vertical" size={3} className="full-width">
              <Typography.Text type="secondary">
                {t("console.tool.yaraX.rulesetEvidence")}
              </Typography.Text>
              <Typography.Text copyable className="console-yara-x-breakable">
                {result.ruleset?.evidence_id ||
                  result.ruleset_evidence_id ||
                  "—"}
              </Typography.Text>
              {result.ruleset ? (
                <>
                  <Typography.Text
                    strong
                    className="console-yara-x-breakable"
                  >
                    {result.ruleset.name || "—"} ·{" "}
                    {result.ruleset.version || "—"}
                  </Typography.Text>
                  <Typography.Text
                    type="secondary"
                    className="console-yara-x-breakable"
                  >
                    {t("console.tool.yaraX.rulesetSource", {
                      kind: result.ruleset.source.kind || "—",
                      revision: result.ruleset.source.revision || "—"
                    })}
                  </Typography.Text>
                  {result.ruleset.source.uri && (
                    <Typography.Text
                      copyable
                      type="secondary"
                      className="console-yara-x-breakable"
                    >
                      {result.ruleset.source.uri}
                    </Typography.Text>
                  )}
                  <Space wrap>
                    <Tag color="gold">
                      {t("console.tool.yaraX.license", {
                        value: result.ruleset.license.expression || "—"
                      })}
                    </Tag>
                    <Tag>
                      {t("console.tool.yaraX.ruleFiles", {
                        count: result.ruleset.rule_file_count,
                        bytes: result.ruleset.total_rule_bytes
                      })}
                    </Tag>
                    {result.ruleset.compile_policy.imported_modules.map(
                      (module) => (
                        <Tag key={module} color="cyan">
                          {module}
                        </Tag>
                      )
                    )}
                  </Space>
                  {result.ruleset.pack_sha256 && (
                    <Typography.Text
                      copyable
                      type="secondary"
                      className="console-yara-x-breakable"
                    >
                      Ruleset Pack SHA256: {result.ruleset.pack_sha256}
                    </Typography.Text>
                  )}
                  {result.ruleset.payload_files_manifest_sha256 && (
                    <Typography.Text
                      copyable
                      type="secondary"
                      className="console-yara-x-breakable"
                    >
                      Payload Manifest SHA256:{" "}
                      {result.ruleset.payload_files_manifest_sha256}
                    </Typography.Text>
                  )}
                </>
              ) : (
                result.ruleset_pack_sha256 && (
                  <Typography.Text
                    copyable
                    type="secondary"
                    className="console-yara-x-breakable"
                  >
                    Ruleset Pack SHA256: {result.ruleset_pack_sha256}
                  </Typography.Text>
                )
              )}
            </Space>
            <Alert
              type="warning"
              showIcon
              message={t("console.tool.yaraX.operatorDeclarationTitle")}
              description={t("console.tool.yaraX.operatorDeclarationDescription")}
            />
          </Space>
        </Card>

        {hasObservation && (
          <Card
            size="small"
            title={t("console.tool.yaraX.matches")}
            className="console-yara-x-matches-card"
          >
            {result.matches.length > 0 ? (
              <Space direction="vertical" size={8} className="full-width">
                {result.matches.map((rule) => (
                  <Card
                    size="small"
                    key={`${rule.namespace}:${rule.identifier}`}
                    className="console-yara-x-rule-card"
                  >
                    <Space direction="vertical" size={6} className="full-width">
                      <Space wrap>
                        <Tag color="orange">
                          {t("console.tool.yaraX.ruleMatch")}
                        </Tag>
                        <Typography.Text
                          strong
                          copyable
                          className="console-yara-x-breakable"
                        >
                          {rule.identifier}
                        </Typography.Text>
                        <Tag className="console-yara-x-breakable">
                          {rule.namespace}
                        </Tag>
                        {rule.tags.map((tag) => (
                          <Tag
                            key={tag}
                            color="purple"
                            className="console-yara-x-breakable"
                          >
                            {tag}
                          </Tag>
                        ))}
                      </Space>
                      {rule.meta.length > 0 && (
                        <List
                          size="small"
                          dataSource={rule.meta}
                          renderItem={(item, index) => (
                            <List.Item key={`${item.key}:${index}`}>
                              <Typography.Text className="console-yara-x-breakable">
                                <strong>{item.key}</strong>:{" "}
                                {formatYaraMetaValue(item.value)}
                              </Typography.Text>
                            </List.Item>
                          )}
                        />
                      )}
                      {rule.strings.length > 0 ? (
                        <List
                          size="small"
                          dataSource={rule.strings}
                          renderItem={(occurrence, index) => (
                            <List.Item
                              key={`${occurrence.identifier}:${occurrence.offset}:${index}`}
                            >
                              <Space wrap>
                                <Typography.Text
                                  copyable
                                  className="console-yara-x-breakable"
                                >
                                  {occurrence.identifier}
                                </Typography.Text>
                                <Tag>
                                  {t("console.tool.yaraX.offset", {
                                    value: occurrence.offset
                                  })}
                                </Tag>
                                <Tag>
                                  {t("console.tool.yaraX.length", {
                                    value: occurrence.match_length
                                  })}
                                </Tag>
                              </Space>
                            </List.Item>
                          )}
                        />
                      ) : (
                        <Typography.Text type="secondary">
                          {t("console.tool.yaraX.noStringAnchors")}
                        </Typography.Text>
                      )}
                    </Space>
                  </Card>
                ))}
              </Space>
            ) : (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={t("console.tool.yaraX.noMatches")}
              />
            )}
          </Card>
        )}

        {hasObservation && (
          <Card
            size="small"
            title={t("console.tool.yaraX.coverage")}
            className="console-yara-x-coverage-card"
          >
            <Space direction="vertical" size={6} className="full-width">
              <Space wrap>
                <Tag>
                  {t("console.tool.yaraX.sampleBytes", {
                    value: result.coverage.sample_bytes ?? 0
                  })}
                </Tag>
                <Tag>
                  {t("console.tool.yaraX.ruleFilesCount", {
                    value: result.coverage.rule_source_file_count ?? 0
                  })}
                </Tag>
                <Tag>
                  {t("console.tool.yaraX.stringLimit", {
                    value: result.coverage.string_occurrence_limit ?? 0
                  })}
                </Tag>
                <Tag color="blue">
                  {t("console.tool.yaraX.namespace", {
                    value: result.coverage.namespace || "traceusb_rules"
                  })}
                </Tag>
              </Space>
              <Typography.Text type="secondary">
                {t("console.tool.yaraX.fixedPolicy")}
              </Typography.Text>
            </Space>
          </Card>
        )}

        {[...result.gate_warnings, ...result.limitations].length > 0 && (
          <Space wrap>
            {[...result.gate_warnings, ...result.limitations].map(
              (item, index) => (
                <Tag
                  color="orange"
                  key={`${index}:${item}`}
                  className="console-yara-x-breakable"
                >
                  {item}
                </Tag>
              )
            )}
          </Space>
        )}
        <Alert
          type={noMatch ? "info" : "warning"}
          showIcon
          message={
            noMatch
              ? t("console.tool.yaraX.noMatchBoundaryTitle")
              : t("console.tool.yaraX.matchBoundaryTitle")
          }
          description={
            noMatch
              ? t("console.tool.yaraX.noMatchBoundaryDescription")
              : t("console.tool.yaraX.matchBoundaryDescription")
          }
        />
      </Space>
    </div>
  );
}

function formatRegistryValueData(
  value: string | string[] | number | boolean
): string {
  if (Array.isArray(value)) {
    return value.join(" · ");
  }
  if (typeof value === "boolean") {
    return value ? "true" : "false";
  }
  return String(value);
}

function formatYaraMetaValue(value: string | number | boolean): string {
  return typeof value === "boolean" ? (value ? "true" : "false") : String(value);
}

function SafeArchiveInventoryResultPanel({
  result
}: {
  result: NonNullable<AgentToolCall["safe_archive_inventory_result"]>;
}) {
  const { t } = useI18n();
  const archive = result.archive;
  const coverage = result.coverage;
  const collisions = archive.collision_group_counts ?? {};
  const collisionTotal =
    (collisions.exact_duplicate ?? 0) +
    (collisions.casefold ?? 0) +
    (collisions.unicode_nfc ?? 0);
  const visibleMembers = result.members.slice(0, 12);
  const completed = result.status === "completed";

  const metrics = [
    {
      label: t("console.tool.safeArchive.members"),
      value: archive.member_count ?? coverage.members_total ?? 0
    },
    {
      label: t("console.tool.safeArchive.files"),
      value: archive.file_count ?? 0
    },
    {
      label: t("console.tool.safeArchive.directories"),
      value: archive.directory_count ?? 0
    },
    {
      label: t("console.tool.safeArchive.links"),
      value: archive.link_member_count ?? 0
    },
    {
      label: t("console.tool.safeArchive.encrypted"),
      value: archive.encrypted_member_count ?? 0,
      warning: (archive.encrypted_member_count ?? 0) > 0
    },
    {
      label: t("console.tool.safeArchive.nested"),
      value: archive.nested_archive_candidate_count ?? 0,
      warning: (archive.nested_archive_candidate_count ?? 0) > 0
    },
    {
      label: t("console.tool.safeArchive.unsafePaths"),
      value: archive.unsafe_path_member_count ?? 0,
      danger: (archive.unsafe_path_member_count ?? 0) > 0
    },
    {
      label: t("console.tool.safeArchive.unsupported"),
      value: archive.unsupported_compression_member_count ?? 0,
      danger: (archive.unsupported_compression_member_count ?? 0) > 0
    },
    {
      label: t("console.tool.safeArchive.collisions"),
      value: collisionTotal,
      warning: collisionTotal > 0
    },
    {
      label: t("console.tool.safeArchive.localHeaderIssues"),
      value: archive.local_header_inconsistent_member_count ?? 0,
      danger: (archive.local_header_inconsistent_member_count ?? 0) > 0
    }
  ];

  return (
    <div className="console-safe-archive-result">
      <Space direction="vertical" size={10} className="full-width">
        <Space wrap>
          <Typography.Text strong>
            {t("console.tool.safeArchive.title")}
          </Typography.Text>
          <Tag color={statusColor(result.status)}>{result.status}</Tag>
          <Tag color="purple">{t("console.tool.safeArchive.metadataOnly")}</Tag>
          {archive.format && <Tag>{archive.format.toUpperCase()}</Tag>}
          {archive.zip64 && <Tag color="blue">ZIP64</Tag>}
          {result.error_code && <Tag color="red">{result.error_code}</Tag>}
        </Space>

        {result.evidence_id && (
          <Typography.Text copyable className="console-archive-evidence-id">
            {t("console.tool.safeArchive.evidence")}: {result.evidence_id}
          </Typography.Text>
        )}

        <div className="console-archive-metrics">
          {metrics.map((metric) => (
            <div
              className={`console-archive-metric${
                metric.danger
                  ? " is-danger"
                  : metric.warning
                    ? " is-warning"
                    : ""
              }`}
              key={metric.label}
            >
              <Typography.Text type="secondary">{metric.label}</Typography.Text>
              <Typography.Text strong>{metric.value}</Typography.Text>
            </div>
          ))}
        </div>

        <Space wrap>
          <Tag>
            {t("console.tool.safeArchive.declaredSize", {
              compressed: formatBytes(archive.total_compressed_bytes ?? 0),
              uncompressed: formatBytes(archive.total_uncompressed_bytes ?? 0)
            })}
          </Tag>
          <Tag>
            {t("console.tool.safeArchive.maxRatio", {
              ratio: archive.unbounded_compression_ratio_observed
                ? "∞"
                : (archive.max_compression_ratio ?? 0).toFixed(2)
            })}
          </Tag>
          <Tag color={coverage.central_directory_complete ? "green" : "orange"}>
            {coverage.central_directory_complete
              ? t("console.tool.safeArchive.centralDirectoryComplete")
              : t("console.tool.safeArchive.centralDirectoryIncomplete")}
          </Tag>
          {coverage.local_headers_complete === true && (
            <Tag color={coverage.local_headers_consistent ? "green" : "red"}>
              {coverage.local_headers_consistent
                ? t("console.tool.safeArchive.localHeadersConsistent")
                : t("console.tool.safeArchive.localHeadersInconsistent")}
            </Tag>
          )}
        </Space>

        <Typography.Text>
          {t("console.tool.safeArchive.coverage", {
            returned: coverage.members_returned ?? result.members.length,
            total: coverage.members_total ?? archive.member_count ?? 0,
            shown: visibleMembers.length
          })}
        </Typography.Text>
        {(coverage.members_truncated || result.members.length > visibleMembers.length) && (
          <Tag color="orange">{t("console.tool.safeArchive.truncated")}</Tag>
        )}

        {!completed ? (
          <Alert
            type="warning"
            showIcon
            message={t("console.tool.safeArchive.controlledFailure")}
          />
        ) : result.extraction_policy.blocked ? (
          <Alert
            type="warning"
            showIcon
            message={t("console.tool.safeArchive.extractionBlocked")}
            description={
              result.extraction_policy.reason_codes.length > 0
                ? result.extraction_policy.reason_codes.join(" · ")
                : undefined
            }
          />
        ) : (
          <Alert
            type="info"
            showIcon
            message={t("console.tool.safeArchive.extractionNotConfirmed")}
          />
        )}

        <Typography.Text strong>
          {t("console.tool.safeArchive.memberList")}
        </Typography.Text>
        <List
          className="console-archive-member-list"
          size="small"
          bordered
          dataSource={visibleMembers}
          locale={{ emptyText: t("console.tool.safeArchive.noMembers") }}
          renderItem={(member) => {
            const collisionObserved =
              member.exact_duplicate ||
              member.casefold_collision ||
              member.unicode_nfc_collision;
            return (
              <List.Item key={`${member.index}:${member.normalized_path}`}>
                <Space direction="vertical" size={5} className="full-width">
                  <Typography.Text
                    code
                    copyable
                    className="console-archive-member-path"
                  >
                    {member.normalized_path}
                  </Typography.Text>
                  <Space wrap>
                    <Tag>
                      {t(`console.tool.safeArchive.kind.${member.entry_kind}`)}
                    </Tag>
                    <Tag>
                      {t("console.tool.safeArchive.memberSize", {
                        compressed: formatBytes(member.compressed_size),
                        uncompressed: formatBytes(member.uncompressed_size)
                      })}
                    </Tag>
                    <Tag>
                      {t("console.tool.safeArchive.method", {
                        method:
                          member.compression_method.name ||
                          member.compression_method.code
                      })}
                    </Tag>
                    {member.encrypted && (
                      <Tag color="red">
                        {t("console.tool.safeArchive.flag.encrypted")}
                      </Tag>
                    )}
                    {member.nested_archive_candidate && (
                      <Tag color="blue">
                        {t("console.tool.safeArchive.flag.nested")}
                      </Tag>
                    )}
                    {member.path_issues.length > 0 && (
                      <Tag color="red">
                        {t("console.tool.safeArchive.flag.pathIssue")}:{" "}
                        {member.path_issues.join(", ")}
                      </Tag>
                    )}
                    {collisionObserved && (
                      <Tag color="orange">
                        {t("console.tool.safeArchive.flag.collision")}
                      </Tag>
                    )}
                    {member.local_header.status === "inconsistent" && (
                      <Tag color="red">
                        {t("console.tool.safeArchive.flag.localHeaderIssue")}: {" "}
                        {member.local_header.issues.join(", ")}
                      </Tag>
                    )}
                    {member.local_header.uses_data_descriptor && (
                      <Tag color="orange">
                        {t("console.tool.safeArchive.flag.dataDescriptor")}
                      </Tag>
                    )}
                    {!member.compression_method.supported_by_v1 && (
                      <Tag color="red">
                        {t("console.tool.safeArchive.flag.unsupported")}
                      </Tag>
                    )}
                  </Space>
                </Space>
              </List.Item>
            );
          }}
        />

        {result.limitations.length > 0 && (
          <>
            <Typography.Text type="secondary">
              {t("console.tool.safeArchive.limitations")}
            </Typography.Text>
            <Space wrap>
              {result.limitations.map((item) => (
                <Tag color="orange" key={item}>
                  {item}
                </Tag>
              ))}
            </Space>
          </>
        )}
        <Alert
          type="info"
          showIcon
          message={t("console.tool.safeArchive.advisory")}
        />
      </Space>
    </div>
  );
}


function ArtifactTags({
  artifacts,
  onOpen
}: {
  artifacts: AgentArtifactRef[];
  onOpen: (artifact: AgentArtifactRef) => void;
}) {
  const { t } = useI18n();
  if (!artifacts.length) {
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description={t("console.artifact.empty")}
      />
    );
  }
  return (
    <Space direction="vertical" className="full-width" size={6}>
      {artifacts.map((item) => (
        <Space key={`${item.kind}:${item.rel_path}`} wrap>
          <Tag color="purple">{item.kind}</Tag>
          <Typography.Text copyable className="path-text">
            {item.rel_path}
          </Typography.Text>
          <Button size="small" onClick={() => onOpen(item)}>
            {t("console.artifact.open")}
          </Button>
        </Space>
      ))}
    </Space>
  );
}

function toolCallSemantic(
  call: AgentToolCall
): "approval" | "advisory" | "blocker" | "evidence" | "neutral" | "outcome-unknown" {
  if (call.status === "outcome_unknown") {
    return "outcome-unknown";
  }
  if (call.blockers.length > 0) {
    return "blocker";
  }
  if (call.tool_name === "confirmation_request") {
    return "approval";
  }
  if (
    call.tool_name === "graph_hypothesis_commit" ||
    call.tool_name === "task_transition"
  ) {
    return "advisory";
  }
  if (call.evidence_refs.length > 0) {
    return "evidence";
  }
  return "neutral";
}

function statusColor(status: string): string {
  if (status === "completed") {
    return "green";
  }
  if (status === "failed" || status === "blocked") {
    return "red";
  }
  if (status === "running" || status === "planned" || status === "planning") {
    return "blue";
  }
  if (status === "interrupted" || status === "cancelled") {
    return "orange";
  }
  return "default";
}

function boundedRetryAfter(value: number | undefined): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return 500;
  }
  return Math.min(5000, Math.max(250, Math.trunc(value)));
}

function delay(milliseconds: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

function prependUniqueTurn(
  current: AgentChatResponse[],
  next: AgentChatResponse
): AgentChatResponse[] {
  return mergeTurns([next, ...current], []);
}

function mergeTurns(
  current: AgentChatResponse[],
  restored: AgentChatResponse[]
): AgentChatResponse[] {
  const unique = new Map<string, AgentChatResponse>();
  for (const turn of [...current, ...restored]) {
    if (!unique.has(turn.turn_id)) {
      unique.set(turn.turn_id, turn);
    }
  }
  return Array.from(unique.values()).slice(0, MAX_CONVERSATION_TIMELINE_TURNS);
}

const MAX_CONVERSATION_TIMELINE_TURNS = 20;

function activeRunStorageKey(caseId: string): string {
  return `traceusb.agent.active_run.${caseId}`;
}

function persistActiveRunId(caseId: string, runId: string): void {
  try {
    window.localStorage.setItem(activeRunStorageKey(caseId), runId);
  } catch {
    // Browser storage is optional; polling in the current page remains available.
  }
}

function readActiveRunId(caseId: string): string | null {
  try {
    const value = window.localStorage.getItem(activeRunStorageKey(caseId));
    return value && /^AGRUN-[0-9a-f]{32}$/.test(value) ? value : null;
  } catch {
    return null;
  }
}

function clearActiveRunId(caseId: string, expectedRunId?: string): void {
  try {
    const key = activeRunStorageKey(caseId);
    if (expectedRunId && window.localStorage.getItem(key) !== expectedRunId) {
      return;
    }
    window.localStorage.removeItem(key);
  } catch {
    // Browser storage is optional.
  }
}

export default AIInvestigationConsole;
