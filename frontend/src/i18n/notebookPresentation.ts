import type {
  CaseNotebookResponse,
  OperatorChecklist,
  OperatorChecklistStage,
  WorkflowGuidanceAction,
  WorkflowGuidanceRef
} from "../api/client";
import type { I18nKey } from "./catalog";

type Translate = (
  key: I18nKey,
  values?: Record<string, string | number>
) => string;

const PHASE_KEYS: Record<string, I18nKey> = {
  empty: "notebook.phase.empty",
  evidence_review: "notebook.phase.evidenceReview",
  active_investigation: "notebook.phase.activeInvestigation",
  blocked: "notebook.phase.blocked"
};

const GUIDANCE_TITLE_KEYS: Record<string, I18nKey> = {
  "GUIDE-BLOCKER-REQUEST-PACK": "notebook.guidance.blockerRequest.title",
  "GUIDE-READY-TASKS": "notebook.guidance.readyTasks.title",
  "GUIDE-RECENT-AI-CONTEXT": "notebook.guidance.recentContext.title",
  "GUIDE-EVIDENCE-REVIEW": "notebook.guidance.evidenceReview.title",
  "GUIDE-IMPORT-EVIDENCE": "notebook.guidance.importEvidence.title",
  "GUIDE-REVIEW-AND-ARCHIVE": "notebook.guidance.reviewArchive.title",
  "GUIDE-COMMAND-OUTPUT-REVIEW": "notebook.guidance.commandReview.title"
};

const STAGE_LABEL_KEYS: Record<string, I18nKey> = {
  first_run_readiness: "notebook.checklist.stage.readiness.label",
  case_started: "notebook.checklist.stage.caseStarted.label",
  evidence_intake: "notebook.checklist.stage.evidenceIntake.label",
  analysis_traceability: "notebook.checklist.stage.analysis.label",
  task_and_blocker_control: "notebook.checklist.stage.taskControl.label",
  customer_request_and_blocker_recovery:
    "notebook.checklist.stage.customerRequest.label",
  ai_context_and_command_review: "notebook.checklist.stage.aiContext.label",
  investigation_review: "notebook.checklist.stage.review.label",
  final_report_draft: "notebook.checklist.stage.finalReport.label",
  archive_handoff: "notebook.checklist.stage.archive.label"
};

const STATUS_KEYS: Record<string, I18nKey> = {
  done: "notebook.checklist.status.done",
  active: "notebook.checklist.status.active",
  pending: "notebook.checklist.status.pending",
  manual_check: "notebook.checklist.status.manualCheck"
};

const TARGET_LABEL_KEYS: Record<string, I18nKey> = {
  settings: "notebook.checklist.target.settings",
  dashboard: "notebook.checklist.target.dashboard",
  "log-import": "notebook.checklist.target.logImport",
  "case-graph": "notebook.checklist.target.graph",
  "command-center": "notebook.checklist.target.command",
  "investigation-notebook": "notebook.checklist.target.notebook"
};

export function localizedNotebookPhase(
  phase: string,
  t: Translate
): string {
  const key = PHASE_KEYS[phase];
  return key ? t(key) : phase;
}

export function localizedWorkflowSummary(
  notebook: CaseNotebookResponse,
  t: Translate
): string {
  return t("notebook.guidance.summary", {
    evidence: notebook.summary_counts.evidence,
    tasks: notebook.summary_counts.tasks,
    commands: notebook.summary_counts.commands,
    blockers: notebook.blockers.length,
    ready: notebook.top_recommended_tasks.length,
    context: notebook.recent_ai_context ? 1 : 0
  });
}

export function localizedGuidanceTitle(
  action: WorkflowGuidanceAction,
  t: Translate
): string {
  const key = GUIDANCE_TITLE_KEYS[action.action_id];
  return key ? t(key) : action.title;
}

export function localizedGuidanceReason(
  action: WorkflowGuidanceAction,
  notebook: CaseNotebookResponse,
  t: Translate
): string {
  switch (action.action_id) {
    case "GUIDE-BLOCKER-REQUEST-PACK":
      return t("notebook.guidance.blockerRequest.reason", {
        count: notebook.blockers.length
      });
    case "GUIDE-READY-TASKS":
      return t("notebook.guidance.readyTasks.reason", {
        count: notebook.top_recommended_tasks.length
      });
    case "GUIDE-RECENT-AI-CONTEXT":
      return t("notebook.guidance.recentContext.reason");
    case "GUIDE-EVIDENCE-REVIEW":
      return t("notebook.guidance.evidenceReview.reason");
    case "GUIDE-IMPORT-EVIDENCE":
      return t("notebook.guidance.importEvidence.reason");
    case "GUIDE-REVIEW-AND-ARCHIVE":
      return t("notebook.guidance.reviewArchive.reason");
    case "GUIDE-COMMAND-OUTPUT-REVIEW":
      return t("notebook.guidance.commandReview.reason", {
        count: notebook.recent_commands.length
      });
    default:
      return action.reason;
  }
}

export function localizedRequiredInputTitle(
  item: WorkflowGuidanceRef,
  t: Translate
): string {
  return item.input_id === "INPUT-INITIAL-EVIDENCE"
    ? t("notebook.guidance.initialEvidenceInput")
    : item.title;
}

export function localizedChecklistSummary(
  checklist: OperatorChecklist,
  t: Translate
): string {
  const counts = {
    done: 0,
    active: 0,
    pending: 0,
    manual_check: 0
  };
  for (const stage of checklist.stages) {
    if (stage.status in counts) {
      counts[stage.status as keyof typeof counts] += 1;
    }
  }
  return t("notebook.checklist.summary", {
    done: counts.done,
    active: counts.active,
    pending: counts.pending,
    manual: counts.manual_check
  });
}

export function localizedChecklistStageLabel(
  stage: OperatorChecklistStage,
  t: Translate
): string {
  const key = STAGE_LABEL_KEYS[stage.stage_id];
  return key ? t(key) : stage.label;
}

export function localizedChecklistStatus(
  status: string,
  t: Translate
): string {
  const key = STATUS_KEYS[status];
  return key ? t(key) : status;
}

export function localizedChecklistTargetLabel(
  stage: OperatorChecklistStage,
  t: Translate
): string {
  const key = TARGET_LABEL_KEYS[stage.target_section];
  return key ? t(key) : stage.target_label;
}

export function localizedChecklistReason(
  stage: OperatorChecklistStage,
  notebook: CaseNotebookResponse,
  t: Translate
): string {
  const counts = notebook.summary_counts;
  const blockerCount = notebook.blockers.length;
  const readyCount = notebook.top_recommended_tasks.length;
  switch (stage.stage_id) {
    case "first_run_readiness":
      return t("notebook.checklist.stage.readiness.reason");
    case "case_started":
      return t("notebook.checklist.stage.caseStarted.reason", {
        caseId: notebook.case_id
      });
    case "evidence_intake":
      return counts.evidence > 0
        ? t("notebook.checklist.stage.evidenceIntake.reasonReady", {
            count: counts.evidence
          })
        : t("notebook.checklist.stage.evidenceIntake.reasonEmpty");
    case "analysis_traceability":
      return stage.status === "done"
        ? t("notebook.checklist.stage.analysis.reasonDone")
        : stage.status === "active"
          ? t("notebook.checklist.stage.analysis.reasonActive")
          : t("notebook.checklist.stage.analysis.reasonPending");
    case "task_and_blocker_control":
      if (blockerCount > 0 && readyCount > 0) {
        return t("notebook.checklist.stage.taskControl.reasonBoth", {
          blockers: blockerCount,
          ready: readyCount
        });
      }
      if (blockerCount > 0) {
        return t("notebook.checklist.stage.taskControl.reasonBlocked", {
          count: blockerCount
        });
      }
      if (readyCount > 0) {
        return t("notebook.checklist.stage.taskControl.reasonReady", {
          count: readyCount
        });
      }
      return counts.tasks > 0
        ? t("notebook.checklist.stage.taskControl.reasonDone")
        : t("notebook.checklist.stage.taskControl.reasonEmpty");
    case "customer_request_and_blocker_recovery":
      if (
        blockerCount > 0 &&
        stage.audit_actions.includes("report.request_pack.saved")
      ) {
        return t("notebook.checklist.stage.customerRequest.reasonWaiting");
      }
      if (blockerCount > 0) {
        return t("notebook.checklist.stage.customerRequest.reasonBlocked");
      }
      return stage.audit_actions.includes("blocker.recovery.linked")
        ? t("notebook.checklist.stage.customerRequest.reasonRecovered")
        : t("notebook.checklist.stage.customerRequest.reasonIdle");
    case "ai_context_and_command_review":
      if (notebook.recent_ai_context) {
        return t("notebook.checklist.stage.aiContext.reasonContext", {
          contextId: notebook.recent_ai_context.context_id
        });
      }
      return notebook.recent_commands.length > 0
        ? t("notebook.checklist.stage.aiContext.reasonCommands", {
            count: notebook.recent_commands.length
          })
        : t("notebook.checklist.stage.aiContext.reasonEmpty");
    case "investigation_review":
      return stage.status === "done"
        ? t("notebook.checklist.stage.review.reasonDone")
        : t("notebook.checklist.stage.review.reasonPending");
    case "final_report_draft":
      return stage.status === "done"
        ? t("notebook.checklist.stage.finalReport.reasonDone")
        : t("notebook.checklist.stage.finalReport.reasonPending");
    case "archive_handoff":
      return stage.status === "done"
        ? t("notebook.checklist.stage.archive.reasonDone")
        : stage.status === "active"
          ? t("notebook.checklist.stage.archive.reasonActive")
          : t("notebook.checklist.stage.archive.reasonPending");
    default:
      return stage.reason;
  }
}

export function localizedChecklistNextAction(
  stage: OperatorChecklistStage,
  notebook: CaseNotebookResponse,
  t: Translate
): string {
  switch (stage.stage_id) {
    case "first_run_readiness":
      return t("notebook.checklist.stage.readiness.next");
    case "case_started":
      return t("notebook.checklist.stage.caseStarted.next");
    case "evidence_intake":
      return notebook.summary_counts.evidence > 0
        ? t("notebook.checklist.stage.evidenceIntake.nextReview")
        : t("notebook.checklist.stage.evidenceIntake.nextImport");
    case "analysis_traceability":
      return stage.status === "done"
        ? t("notebook.checklist.stage.analysis.nextReview")
        : t("notebook.checklist.stage.analysis.nextRun");
    case "task_and_blocker_control":
      if (notebook.blockers.length > 0) {
        return t("notebook.checklist.stage.taskControl.nextBlocked");
      }
      if (notebook.top_recommended_tasks.length > 0) {
        return t("notebook.checklist.stage.taskControl.nextReady");
      }
      return t("notebook.checklist.stage.taskControl.nextIdle");
    case "customer_request_and_blocker_recovery":
      return notebook.blockers.length > 0
        ? t("notebook.checklist.stage.customerRequest.nextBlocked")
        : t("notebook.checklist.stage.customerRequest.nextIdle");
    case "ai_context_and_command_review":
      return notebook.recent_ai_context
        ? t("notebook.checklist.stage.aiContext.nextReview")
        : t("notebook.checklist.stage.aiContext.nextCollect");
    case "investigation_review":
      return stage.status === "done"
        ? t("notebook.checklist.stage.review.nextDone")
        : t("notebook.checklist.stage.review.nextCreate");
    case "final_report_draft":
      return stage.status === "done"
        ? t("notebook.checklist.stage.finalReport.nextDone")
        : t("notebook.checklist.stage.finalReport.nextCreate");
    case "archive_handoff":
      return stage.status === "done"
        ? t("notebook.checklist.stage.archive.nextDone")
        : t("notebook.checklist.stage.archive.nextCreate");
    default:
      return stage.next_action;
  }
}
